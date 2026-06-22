# -*- coding: utf-8 -*-
"""
动作1 抽取层（治理 L2）—— 把"人"抽成 (值, 置信度, 证据) 三元组
================================================================
血缘纪律（和你对齐过的）：
  · 评论文本  → 走【动作0 产物】 gov_comments(status='kept')   ← 递进，不吃原始评论
  · 基础资料  → 走 L0 users 表（动作0 没碰过 profile）
  · 帖子/笔记 → 走 L0 notes 表（动作0 没碰过帖子）
抽取单位 = 人（作者/评论者/两者），一人一份画像。
原表 notes/users/gov_comments 全只读；结果写【新表 gov_profiles】。

测试模式（默认）：挑 2富作者+4中评论者+3裸词评论者 共9人，× 4配置 = 36次并行调用。
  python gov1_extract.py            # 跑测试样本(9人×4配置)
  python gov1_extract.py --all      # 全量(270+人，慎用)
"""
import os, re, sys, json, sqlite3, datetime, threading
from concurrent.futures import ThreadPoolExecutor, as_completed
import urllib.request

TOPIC = "tesla"
HERE = os.path.dirname(__file__)
DB = os.path.join(HERE, "data", TOPIC, f"{TOPIC}.db")
LOG = os.path.join(HERE, "data", TOPIC, "gov.log")
from ds_key import load_ds_key
DS_KEY = load_ds_key()
DS_URL = "https://api.deepseek.com/chat/completions"

# 四配置：模型 × 思考。pro/flash × 思考/非思考，2×2 全跑
CONFIGS = [
    ("flash_nothink", "deepseek-v4-flash", False),
    ("flash_think",   "deepseek-v4-flash", True),
    ("pro_nothink",   "deepseek-v4-pro",   False),
    ("pro_think",     "deepseek-v4-pro",   True),
]
# 官网价（美元/百万token，缓存未命中输入 / 输出）
PRICE = {"deepseek-v4-flash": (0.14, 0.28), "deepseek-v4-pro": (0.435, 0.87)}

# ---------- 基础层：代码直接 copy（不经过 LLM）----------
PROVINCE = {
    "Guangdong":"广东","Jiangsu":"江苏","Zhejiang":"浙江","Shanghai":"上海","Beijing":"北京",
    "Sichuan":"四川","Shandong":"山东","Fujian":"福建","Anhui":"安徽","Hunan":"湖南",
    "Henan":"河南","Chongqing":"重庆","Liaoning":"辽宁","Guangxi":"广西","Tianjin":"天津",
    "Shaanxi":"陕西","Jiangxi":"江西","Hebei":"河北","Hubei":"湖北","Inner Mongolia":"内蒙古",
    "Shanxi":"山西","Yunnan":"云南","Xinjiang":"新疆","Ningxia":"宁夏","Hainan":"海南",
    "Guizhou":"贵州","Tibet":"西藏","Heilongjiang":"黑龙江","Gansu":"甘肃","Jilin":"吉林",
    "Qinghai":"青海","Hong Kong, China":"中国香港","Macao, China":"中国澳门","Taiwan, China":"中国台湾",
}
OVERSEAS = {"United States":"美国","Canada":"加拿大","Singapore":"新加坡","Japan":"日本",
            "United Kingdom":"英国","Australia":"澳大利亚","Germany":"德国","France":"法国"}

def map_ip(ip):
    """英文属地 → 国内省中文 / 海外·国家 / NA。返回 (展示值, 是否海外)"""
    if not ip:
        return "NA", False
    if ip in PROVINCE:
        return PROVINCE[ip], False
    if ip in OVERSEAS:
        return f"海外·{OVERSEAS[ip]}", True
    return f"海外·{ip}", True            # 没在表里的外国名，原样挂"海外·"

def gender_txt(g):
    return {1: "女", 2: "男"}.get(g, "未知")

def account_type(role):
    return "创作者" if role == 6 else "普通"   # user_role_type: 0普通 / 6创作者（已验证）

# ================== 最终定稿 Prompt（你审过的版本）==================
SYSTEM_PROMPT = r"""# 角色
你是一名严谨的用户画像分析师。你的天职是"有几分证据说几分话"——宁可标 NA，绝不为了把表格填满而编造。

# 分析原则（铁律，违反任一条即判失败）
1. 逐项分析输入，不遗漏。
2. 缺失数据一律标 NA——"缺失"不等于"该信息不存在"。
3. 不靠先验臆断：不能仅凭年龄/性别推断婚否、子女、职业。
4. 证据阈值：任一推断必须有【可引用原文】支撑；仅单条模糊线索时降 low 或判 NA。
5. 角色多义：一句话可能多解（"提车"也可能帮人提；一句"成都"可能只是报城市），不确定就降置信度。
6. 区分需求与噪声：真实诉求 vs 顺带一提/复读/玩梗，分开。
7. 严格拒答：不输出 low 以下的猜测；无法确定→NA；多个可能→只返回最有把握的那个。
8. 一致性自检：画像内部逻辑要自洽（如：在校学生通常未全职就业）。
9. 自报核验：性别/IP是平台自报值，评论证据与之明显矛盾时在"自报核验"指出，但不擅自改写。
10.【评论的语境来源】评论是评论者对所在帖子的回应，必须结合帖子内容才能正确理解评论的指代与省略
   （例：帖子讲"保值率暴跌"，评论"确实"=认同保值率暴跌）。但评论者的观点以评论本身为准，
   绝不把帖子作者的立场算到评论者头上。

# 置信度（三选一，否则 NA）
- high：用户明确直接说出（强证据）
- mid ：无直接陈述但有合理可推（间接线索）
- low ：仅单一模糊信号、不确定大（弱线索）
- NA  ：证据不足，不填值、不给置信度

# 待输出属性
## 基础层（从【基础资料】原样复制，禁止推断）
用户名 / 性别 / IP属地 / 账号类型
## 推断层（每项给 值+置信度+证据 三元组）
- 年龄：[18以下/18-23/24-30/31-40/41-50/50以上] 或 NA
- 人生阶段：[学生/单身/恋爱中/已婚无孩/育儿中/其他] 或 NA
- 职业：自由填写（含商家/销售/从业者，如"特斯拉销售""地理教师""宠物博主"；从简介/内容找明确证据）或 NA
- 决策阶段：[观望/种草/准买纠结/已购/劝退他人] 或 NA
- 核心关注点：最多3个，优先从 [续航/保值率/做工/智驾FSD/充电/价格/空间/服务/品牌/外观] 选；
  若有真实关注点不在表中，填 "其他:具体内容"；都没有则 NA
- 具体意图：此刻ta想达成的具体诉求（一句话）或 NA
- 潜在需求：意图背后更深的需求（一句话）或 NA

# 分析逻辑
- 作者：用【资料 + ta写的整篇笔记】分析（信息最丰富，重点挖）。
- 评论者：用【资料 + ta的评论(主信号) + 评论所回应的帖子(语境来源)】分析；帖子用于"读懂评论"，不是"评论者的观点"。
- 两者：两类材料都用。

# 输出格式（严格 JSON，先推理后填表）
{
  "推理": "逐属性简述：每个非NA结论引用了哪句原文；哪些因证据不足判NA",
  "基础层": {"用户名":"", "性别":"", "IP属地":"", "账号类型":""},
  "推断层": {
    "年龄":{"值":"","置信度":"","证据":""},
    "人生阶段":{"值":"","置信度":"","证据":""},
    "职业":{"值":"","置信度":"","证据":""},
    "决策阶段":{"值":"","置信度":"","证据":""},
    "核心关注点":{"值":[],"置信度":"","证据":""},
    "具体意图":{"值":"","置信度":"","证据":""},
    "潜在需求":{"值":"","置信度":"","证据":""}
  },
  "一致性自检":"通过 / 矛盾:___",
  "自报核验":"一致 / 性别存疑:___ / IP存疑:___"
}
只输出上述 JSON 对象本身，不要任何前后缀文字、不要 markdown 代码块包裹。

# 示例A（信息稀薄的评论者——学它"敢判NA"）
输入：
【身份】评论者
【基础资料】用户名:阿成 ｜ 自报性别:未知 ｜ IP属地:四川 ｜ 简介:(空) ｜ 账号类型:普通
【评论】"成都"（赞12）——对《Model Y焕新版提车作业》的回应
  └ 帖子正文：博主分享焕新Y提车体验…
输出：
{"推理":"该用户仅一条评论'成都'，是对提车帖的回应，极可能在报城市/表达本地关注，但无任何购车/用车/态度信号。除地域外一切推断证据不足，按铁律2/7全判NA。","基础层":{"用户名":"阿成","性别":"NA","IP属地":"四川","账号类型":"普通"},"推断层":{"年龄":{"值":"NA","置信度":"NA","证据":""},"人生阶段":{"值":"NA","置信度":"NA","证据":""},"职业":{"值":"NA","置信度":"NA","证据":""},"决策阶段":{"值":"NA","置信度":"NA","证据":""},"核心关注点":{"值":[],"置信度":"NA","证据":""},"具体意图":{"值":"NA","置信度":"NA","证据":""},"潜在需求":{"值":"NA","置信度":"NA","证据":""}},"一致性自检":"通过","自报核验":"一致"}

# 示例B（信息丰富的作者——学它"有证据敢填、没证据仍判NA"）
输入：
【身份】作者
【基础资料】用户名:Haha同学在特斯拉 ｜ 自报性别:未知 ｜ IP属地:广东 ｜ 简介:🍧00后｜红薯养成系销冠 记录成为特斯拉员工&车主的日子 ｜ 账号类型:创作者
【笔记】标题《焕新Model Y提车一个月，续航做工真实反馈》正文：开了一个月，城区续航比标称少15%，做工比老款好很多，可惜FSD国内还不能用。话题：#特斯拉 #ModelY #提车
输出：
{"推理":"简介明示'00后'→年龄18-23；'特斯拉员工&车主'+笔记是提车一个月反馈→已购、职业为特斯拉销售/员工；笔记主谈续航/做工/FSD→核心关注点。无婚育/学生证据，人生阶段判NA（不因00后臆断为学生）。","基础层":{"用户名":"Haha同学在特斯拉","性别":"NA","IP属地":"广东","账号类型":"创作者"},"推断层":{"年龄":{"值":"18-23","置信度":"high","证据":"简介'00后'"},"人生阶段":{"值":"NA","置信度":"NA","证据":""},"职业":{"值":"特斯拉销售/员工","置信度":"high","证据":"'特斯拉员工&车主''红薯养成系销冠'"},"决策阶段":{"值":"已购","置信度":"high","证据":"'提车一个月''车主'"},"核心关注点":{"值":["续航","做工","智驾FSD"],"置信度":"high","证据":"'续航比标称少15%''做工比老款好''FSD还不能用'"},"具体意图":{"值":"分享提车一个月的真实用车反馈","置信度":"high","证据":"笔记主旨"},"潜在需求":{"值":"以真实测评建立专业可信的车主/从业者形象","置信度":"mid","证据":"销冠身份+测评内容"}},"一致性自检":"通过","自报核验":"一致"}
"""

# ---------------- 组装：人 → 输入料 ----------------

def load_people(db):
    """返回 {user_id: bundle}。bundle 含 role / profile / authored_notes / commented。"""
    # L0 notes：作者 + 帖子上下文
    notes = {}
    authors = {}
    for (d,) in db.execute("SELECT doc FROM notes"):
        doc = json.loads(d)
        nid = doc["note_id"]
        notes[nid] = doc["content"]                       # 帖子上下文（语境来源）
        a = doc.get("author", {})
        auid = a.get("user_id")
        if auid:
            authors.setdefault(auid, []).append(doc["content"])

    # L1 gov_comments(kept)：评论（递进，不吃原始评论）
    commented = {}
    for cid, nid, uid, nick, text, like in db.execute(
        "SELECT comment_id,note_id,commenter_id,commenter_nick,text,likes "
        "FROM gov_comments WHERE status='kept'"):
        if not uid:
            continue
        commented.setdefault(uid, []).append(
            {"text": text, "like": like, "note_id": nid, "nick": nick})

    # L0 users：基础资料
    # ⚠ join key 必须用【表列 user_id】（= 评论/帖子里的 commenter_id/author id），
    #   不能用 doc 内部的 'userid' 字段——两者 307 个里有 277 个不一致！
    profiles = {}
    for uid, d in db.execute("SELECT user_id, doc FROM users"):
        profiles[uid] = json.loads(d)

    people = {}
    for uid in set(authors) | set(commented):
        is_a, is_c = uid in authors, uid in commented
        role = "两者" if (is_a and is_c) else ("作者" if is_a else "评论者")
        p = profiles.get(uid, {})
        ip_disp, oversea = map_ip(p.get("ip_location"))
        people[uid] = {
            "user_id": uid, "role": role,
            "nickname": p.get("nickname") or (commented.get(uid, [{}])[0].get("nick")) or "NA",
            "gender": gender_txt(p.get("gender")),
            "ip": ip_disp, "oversea": oversea,
            "desc": (p.get("desc") or "").strip(),
            "account": account_type(p.get("user_role_type")),
            "authored": authors.get(uid, []),
            "commented": commented.get(uid, []),
        }
    return people, notes

def render_input(b, notes):
    """把一个人的料渲染成 prompt 的【输入格式】文本。"""
    L = []
    L.append(f"【身份】{b['role']}")
    L.append("【基础资料】")
    L.append(f"  用户名 = {b['nickname']}")
    L.append(f"  自报性别 = {b['gender']}")
    L.append(f"  IP属地 = {b['ip']}")
    L.append(f"  个人简介 = {b['desc'] or '(空)'}")
    L.append(f"  账号类型 = {b['account']}")
    if b["authored"]:
        L.append("【ta 发布的笔记】")
        for c in b["authored"]:
            topics = "、".join(c.get("topics") or []) if isinstance(c.get("topics"), list) else (c.get("topics") or "")
            L.append(f"  标题：{c.get('title') or '(无)'}")
            L.append(f"  正文：{(c.get('desc') or '')[:600]}")
            if topics:
                L.append(f"  话题标签：{topics}")
    if b["commented"]:
        L.append("【ta 的评论 + 评论的语境来源】")
        for i, cm in enumerate(b["commented"], 1):
            ctx = notes.get(cm["note_id"], {})
            L.append(f'  评论{i}："{cm["text"]}"（赞{cm["like"]}）——对下面这篇帖子的回应')
            L.append(f'    └ 帖子《{ctx.get("title") or "(无标题)"}》｜正文：{(ctx.get("desc") or "")[:200]}')
    return "\n".join(L)

# ---------------- 调 DeepSeek ----------------

def call_ds(user_text, model, thinking, retries=2):
    body = {
        "model": model,
        "messages": [{"role": "system", "content": SYSTEM_PROMPT},
                     {"role": "user", "content": user_text}],
        "max_tokens": 4000,
    }
    body["response_format"] = {"type": "json_object"}   # 思考/非思考都强制JSON（实测兼容，避免坏JSON）
    if thinking:
        body["thinking"] = {"type": "enabled"}
        body["reasoning_effort"] = "high"
    else:
        body["thinking"] = {"type": "disabled"}
        body["temperature"] = 0.2
    data = json.dumps(body).encode("utf-8")
    req = urllib.request.Request(DS_URL, data=data, headers={
        "Authorization": f"Bearer {DS_KEY}", "Content-Type": "application/json"})
    last = None
    for _ in range(retries + 1):
        try:
            with urllib.request.urlopen(req, timeout=180) as r:
                j = json.loads(r.read().decode("utf-8"))
            msg = j["choices"][0]["message"]
            usage = j.get("usage", {})
            return (msg.get("content", ""), msg.get("reasoning_content", ""),
                    usage.get("prompt_tokens", 0), usage.get("completion_tokens", 0), None)
        except Exception as e:
            last = str(e)[:200]
    return "", "", 0, 0, last

def parse_json(content):
    """从 content 里抠出 JSON 对象（容错 markdown 包裹/前后缀）。"""
    if not content:
        return None
    s = content.find("{"); e = content.rfind("}")
    if s < 0 or e < 0:
        return None
    try:
        return json.loads(content[s:e+1])
    except Exception:
        return None

# ---------------- 选样：富作者 / 中评论者 / 裸词评论者 ----------------

def pick_sample(people):
    authors = [b for b in people.values() if "作者" in b["role"]]
    commenters = [b for b in people.values() if b["role"] == "评论者"]
    # 富作者：笔记正文最长的
    authors.sort(key=lambda b: -sum(len(c.get("desc") or "") for c in b["authored"]))
    rich = authors[:2]
    # 评论者按最长单条评论
    def maxlen(b): return max((len(c["text"]) for c in b["commented"]), default=0)
    mid = [b for b in commenters if 12 <= maxlen(b) <= 80]
    mid.sort(key=lambda b: -maxlen(b))
    mid = mid[:4]
    bare = [b for b in commenters if maxlen(b) <= 4]
    bare = bare[:3]
    picked = rich + mid + bare
    tags = (["富作者"]*len(rich)) + (["中评论者"]*len(mid)) + (["裸词评论者"]*len(bare))
    return list(zip(picked, tags))

# ---------------- 主流程 ----------------

def log(msg, fh=None):
    line = f"[{datetime.datetime.now():%Y-%m-%d %H:%M:%S}] {msg}"
    print(line)
    if fh: fh.write(line + "\n")

def ensure_table(db):
    db.execute("""CREATE TABLE IF NOT EXISTS gov_profiles (
        user_id TEXT, config TEXT, sample_tag TEXT, role TEXT, nickname TEXT,
        input_text TEXT, profile_json TEXT, reasoning TEXT, raw TEXT,
        model TEXT, thinking INT, ok INT, err TEXT, in_tok INT, out_tok INT,
        PRIMARY KEY (user_id, config))""")

def main():
    full = "--all" in sys.argv
    db = sqlite3.connect(DB)
    fh = open(LOG, "a", encoding="utf-8")
    log(f"=== 动作1 抽取 开始 ({'全量' if full else '测试样本'}) ===", fh)
    ensure_table(db)

    people, notes = load_people(db)
    log(f"组装完成：共 {len(people)} 人（作者+有效评论者）", fh)

    db.execute("DELETE FROM gov_profiles")          # 干净一版（不动 notes/users/gov_comments）
    if full:
        targets = [(b, "全量") for b in people.values()]
        use_configs = [c for c in CONFIGS if c[0] == "flash_think"]   # 选型已定：全量只用 flash 思考
        log(f"全量模式：{len(targets)} 人 × 配置 {[c[0] for c in use_configs]}", fh)
    else:
        targets = pick_sample(people)
        use_configs = CONFIGS                       # 测试：四配置对比
        names = " / ".join(f"{t}:{b['nickname'][:8]}" for b, t in targets)
        log(f"选样 {len(targets)} 人 → {names}", fh)

    # 预渲染输入（同一个人各配置共用一份输入）
    jobs = []
    for b, tag in targets:
        utext = render_input(b, notes)
        for cfg_name, model, thinking in use_configs:
            jobs.append((b, tag, utext, cfg_name, model, thinking))
    log(f"共 {len(jobs)} 个调用（{len(targets)}人 × {len(use_configs)}配置），并行跑…", fh)

    cost = {c[0]: [0, 0] for c in CONFIGS}        # config -> [in_tok, out_tok]

    def work(job):
        # 纯函数：只调 API、返回结果，绝不碰 DB（SQLite 不能跨线程）
        b, tag, utext, cfg_name, model, thinking = job
        content, reasoning, itok, otok, err = call_ds(utext, model, thinking)
        prof = parse_json(content)
        return dict(b=b, tag=tag, utext=utext, cfg=cfg_name, model=model, thinking=thinking,
                    content=content, reasoning=reasoning, prof=prof,
                    ok=1 if prof else 0, err=err, itok=itok, otok=otok)

    results = []
    with ThreadPoolExecutor(max_workers=6) as ex:
        futs = [ex.submit(work, j) for j in jobs]
        for i, fut in enumerate(as_completed(futs), 1):
            r = fut.result()                       # 取 result()，异常不再被吞
            results.append(r)
            log(f"  [{i}/{len(jobs)}] {r['cfg']:14s} {r['b']['nickname'][:10]:10s} "
                f"{'OK' if r['ok'] else 'FAIL:'+str(r['err'])} (in{r['itok']}/out{r['otok']})", fh)

    # 主线程统一写库
    for r in results:
        b = r["b"]
        db.execute("INSERT OR REPLACE INTO gov_profiles VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                   (b["user_id"], r["cfg"], r["tag"], b["role"], b["nickname"], r["utext"],
                    json.dumps(r["prof"], ensure_ascii=False) if r["prof"] else None,
                    r["reasoning"], r["content"], r["model"], int(r["thinking"]),
                    r["ok"], r["err"], r["itok"], r["otok"]))
        cost[r["cfg"]][0] += r["itok"]; cost[r["cfg"]][1] += r["otok"]
    db.commit()

    # 成本结算
    log("=== 各配置成本 ===", fh)
    total = 0.0
    for cfg_name, model, _ in CONFIGS:
        itok, otok = cost[cfg_name]
        pin, pout = PRICE[model]
        usd = itok/1e6*pin + otok/1e6*pout
        total += usd
        log(f"  {cfg_name:14s} in {itok:6d} / out {otok:6d} ≈ ${usd:.4f}", fh)
    log(f"测试总花费 ≈ ${total:.4f} (约¥{total*7.2:.2f})", fh)
    log("=== 动作1 抽取 完成，结果写入 gov_profiles 表 ===", fh)
    fh.close(); db.close()

if __name__ == "__main__":
    main()
