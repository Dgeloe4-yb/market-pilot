# -*- coding: utf-8 -*-
"""
动作0：去噪（denoise）—— 治理第一层 L1
================================================
原则（和你逐条对齐过的）：
  · 只读 L0（notes 原表），结论写进【新表 gov_comments】，原表一个字不动。
  · 逻辑删除：status='dropped' 只是打标记，原文照样留在表里，可审计、可回滚、可对比。
  · 删"零信息"，不删"安静的人"：只剔除占位/灌水(沙发/1/?/纯emoji/纯笑声)。
  · "短但带情绪"(绝了/真香/劝退/太贵了…)一律保留，并打 has_sentiment=1，留给动作1抽情绪。
  · 纯本地正则，不用 LLM、不花钱、毫秒级、确定性100%。
用法： python gov0_denoise.py [topic]      默认 topic=tesla
"""

import os, re, sys, json, sqlite3, datetime

TOPIC = sys.argv[1] if len(sys.argv) > 1 else "tesla"
DB = os.path.join(os.path.dirname(__file__), "data", TOPIC, f"{TOPIC}.db")
LOG = os.path.join(os.path.dirname(__file__), "data", TOPIC, "gov.log")

# ---------- 规则区（想增删规则只改这里） ----------

# 占位/灌水词：整条评论"基本就是这个词"时判 dropped。用 fullmatch 思路，避免误伤"沙发我也想要"。
PLACEHOLDER = [
    "沙发", "板凳", "前排", "前排围观", "占楼", "占座", "坐等", "蹲", "蹲一个", "蹲个",
    "马克", "mark", "up", "顶", "顶顶", "顶起", "第一", "二楼", "路过", "围观", "打卡",
    "收藏了", "收藏", "学习", "学习了", "已阅", "同上", "+1", "1", "11", "111",
    "哈喽", "在吗", "来了", "到此一游", "签到",
]
PLACEHOLDER_SET = set(PLACEHOLDER)

# "短但带情绪"词典：命中即保留并标 has_sentiment=1（哪怕很短）。
SENTIMENT = [
    "绝了", "绝绝子", "真香", "香", "好看", "帅", "帅气", "丑", "难看", "喜欢", "爱了", "爱了爱了",
    "想要", "想买", "心动", "种草", "拔草", "劝退", "踩雷", "后悔", "值", "值得", "不值",
    "太贵", "贵", "便宜", "划算", "肉疼", "离谱", "牛", "牛逼", "厉害", "可以的", "不错",
    "失望", "无语", "醒醒", "醉了", "笑死", "好家伙", "顶不住", "心疼", "羡慕", "嫉妒",
]
SENTIMENT_RE = re.compile("|".join(re.escape(w) for w in SENTIMENT))

# 纯笑声/语气词：整条只有这些字符（含重复）时判 dropped（哈哈哈/啊啊/嗯嗯/233…）。
PURE_FILLER_RE = re.compile(r"^[哈呵嘿嘻嘿哦噢喔嗯额呃唉哎啊呀哇咦诶6oO0\s]+$")
PURE_NUM_LAUGH_RE = re.compile(r"^[23]+$")          # 233 / 2333 这种笑

# emoji + 标点 + 空白：用于剥出"实义内核"，剥完为空 => 纯符号 => dropped。
_EMOJI = (
    "\U0001F300-\U0001FAFF\U00002600-\U000027BF\U0001F000-\U0001F0FF"
    "\U00002190-\U000021FF\U00002B00-\U00002BFF︀-️‍"
)
NON_CORE_RE = re.compile(
    rf"[{_EMOJI}\s\W_]", flags=re.UNICODE
)  # 去掉 emoji、空白、所有非字母数字符号，剩下的算"内核"

def core_of(text):
    """剥掉 emoji/标点/空白后剩下的实义字符。全没了=纯符号。"""
    return NON_CORE_RE.sub("", text)

# ---------- 判定主函数 ----------

def judge(text):
    """
    返回 (status, drop_reason, has_sentiment, matched_rule)
    status: 'kept' / 'dropped'
    存疑一律 kept —— 宁可留弱信号让动作1判NA，也不误删。
    """
    t = (text or "").strip()
    has_sent = 1 if SENTIMENT_RE.search(t) else 0

    # 1) 空 / 纯空白
    if not t:
        return "dropped", "zero_info", 0, "empty"

    # 2) 带情绪的，直接保留（哪怕短）——优先级高于占位/笑声判定
    if has_sent:
        return "kept", None, 1, "sentiment_keep"

    # 3) 剥掉符号后为空 => 纯 emoji / 纯标点
    core = core_of(t)
    if not core:
        return "dropped", "placeholder", 0, "pure_symbol"

    # 4) 占位/灌水词（整条≈这个词）
    if core in PLACEHOLDER_SET or t in PLACEHOLDER_SET:
        return "dropped", "placeholder", 0, "placeholder_word"

    # 5) 纯笑声 / 纯语气词 / 233
    if PURE_FILLER_RE.match(t) or PURE_NUM_LAUGH_RE.match(t):
        return "dropped", "zero_info", 0, "pure_filler"

    # 6) 内核太短且无实义（1个字且是常见占位单字）
    if len(core) == 1 and core in set("好哦嗯啊哈顶赞行对是嗯"):
        return "dropped", "zero_info", 0, "single_char"

    # 其余一律保留
    return "kept", None, has_sent, "default_keep"

# ---------- 跑批 + 建表 + 报告 ----------

def log(msg, fh):
    line = f"[{datetime.datetime.now():%Y-%m-%d %H:%M:%S}] {msg}"
    print(line)
    fh.write(line + "\n")

def run():
    db = sqlite3.connect(DB)
    fh = open(LOG, "a", encoding="utf-8")
    log(f"=== 动作0 去噪 开始 (topic={TOPIC}) ===", fh)

    # 重建 L1 表（幂等：每次重跑都是干净的一版，源表 notes 永不动）
    db.execute("DROP TABLE IF EXISTS gov_comments")
    db.execute("""
        CREATE TABLE gov_comments (
            comment_id    TEXT PRIMARY KEY,
            note_id       TEXT,
            commenter_id  TEXT,
            commenter_nick TEXT,
            text          TEXT,
            likes         INTEGER,
            status        TEXT,      -- kept / dropped
            drop_reason   TEXT,      -- placeholder / zero_info / NULL
            matched_rule  TEXT,      -- 命中哪条规则
            has_sentiment INTEGER    -- 0/1
        )
    """)

    rows, seen = [], set()
    for (doc_s,) in db.execute("SELECT doc FROM notes"):   # 只读 L0
        doc = json.loads(doc_s)
        nid = doc["note_id"]
        for c in doc.get("comments", []):
            cid = c.get("comment_id")
            if not cid or cid in seen:      # 跨笔记去重，主键唯一
                continue
            seen.add(cid)
            st, reason, sent, rule = judge(c.get("text", ""))
            rows.append((cid, nid, c.get("commenter_id"), c.get("commenter_nick"),
                         c.get("text", ""), c.get("like", 0), st, reason, rule, sent))

    db.executemany(
        "INSERT INTO gov_comments VALUES (?,?,?,?,?,?,?,?,?,?)", rows)
    db.commit()

    # ---------- 报告 ----------
    total = len(rows)
    kept = sum(1 for r in rows if r[6] == "kept")
    dropped = total - kept
    sent = sum(1 for r in rows if r[9] == 1)
    by_reason = {}
    for r in rows:
        if r[6] == "dropped":
            by_reason[r[7]] = by_reason.get(r[7], 0) + 1

    # 评论↔用户 对应重新对齐：谁的评论被删光了
    by_user_total, by_user_kept = {}, {}
    for r in rows:
        u = r[2]
        by_user_total[u] = by_user_total.get(u, 0) + 1
        if r[6] == "kept":
            by_user_kept[u] = by_user_kept.get(u, 0) + 1
    users_all = set(by_user_total)
    users_wiped = {u for u in users_all if by_user_kept.get(u, 0) == 0}

    log(f"评论总数 {total} | 保留 {kept} | 删除 {dropped} | 其中带情绪保留 {sent}", fh)
    log(f"删除原因分布: {by_reason}", fh)
    log(f"涉及用户 {len(users_all)} 人 | 评论被删光的用户 {len(users_wiped)} 人"
        f"（这些人退回'只有profile无评论证据'）", fh)
    log(f"=== 动作0 完成，结果写入 gov_comments 表（notes 原表未改动）===", fh)
    fh.close()
    db.close()

    # 给前端/复盘留一份机读摘要
    rep = dict(topic=TOPIC, total=total, kept=kept, dropped=dropped,
               sentiment_kept=sent, by_reason=by_reason,
               users=len(users_all), users_wiped=len(users_wiped))
    with open(os.path.join(os.path.dirname(__file__), "data", TOPIC, "gov0_report.json"),
              "w", encoding="utf-8") as f:
        json.dump(rep, f, ensure_ascii=False, indent=2)
    return rep

if __name__ == "__main__":
    run()
