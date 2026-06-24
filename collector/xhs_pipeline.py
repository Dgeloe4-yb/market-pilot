"""
小红书「作品—作者—评论」单文档链式采集器  (Market Pilot · MVP)
====================================================================
MVP 范围：只采【图文笔记】(type=normal)，不碰视频、不做 ASR。
核心思想：以一篇笔记为单位，靠 note_id / user_id 透传，一口气把
          作品 + 作者 + 评论 装进同一个文档；不做事后 JOIN，呼应靠采集顺序焊死。
字段路径全部来自 2026-06-16 对 api.tikhub.io 的真实联调（四接口均 200）。
"""

import os                                                  # 读环境变量（API Key 不写死在代码里）
import io                                                   # 图片字节流喂 PIL
import time                                                # 限速计时 / 时间戳
import json                                                # 序列化 pipeline 文档
import sqlite3                                             # MVP 默认存储：本地 SQLite（可替换）
import logging                                             # 运行日志
import requests                                            # HTTP 客户端（pip install requests）
from PIL import Image                                      # 采完即下图：统一转 JPEG

# ===================== 配置 =====================
BASE = "https://api.tikhub.io"                             # TikHub API 根地址
KEY = os.environ.get("TIKHUB_KEY", "")                     # 从环境变量读 Key（爬取必须设；只测 DeepSeek 时可空）
HEADERS = {"Authorization": f"Bearer {KEY}"}               # 鉴权头：Bearer <key>
RATE = 10                                                  # 官方限速：10 请求/秒（截图确认）
COST_PER_REQ = 0.01                                        # 每个 TikHub 请求 $0.01
STATS = {"requests": 0}                                    # TikHub 请求计数
DS_STATS = {"calls": 0}                                    # DeepSeek 调用计数（另一笔账）
DS_COST_PER_CALL = 0.0002                                  # DeepSeek 每次约 $0.0002（粗估）

# ===================== 受限速 + 重试的 GET =====================
_last = [0.0]                                              # 上次请求时刻（用 list 做可变闭包）


def _get(path, params, retries=3):                         # 所有接口走这一个出口
    gap = 1.0 / RATE - (time.time() - _last[0])            # 距上次请求还差多久才满足 10/s
    if gap > 0:                                            # 太快了
        time.sleep(gap)                                    # 主动等一下，别触发风控
    for attempt in range(retries):                         # 失败重试
        r = requests.get(BASE + path, headers=HEADERS,     # 发请求
                         params=params, timeout=30)
        _last[0] = time.time()                             # 记录本次请求时刻
        STATS["requests"] += 1                             # 计费请求 +1
        if r.status_code == 200:                           # 成功
            j = r.json()                                   # 解析外层信封
            return j.get("data", {})                       # 返回 TikHub 第一层 data（含 search_id 等）；各 wrapper 再取 ["data"]
        if r.status_code in (429, 500, 502, 503):          # 限速 / 服务端抖动
            time.sleep(2 ** attempt)                       # 指数退避后重试
            continue
        r.raise_for_status()                               # 其它错误直接抛出
    raise RuntimeError(f"GET {path} failed after {retries} tries")  # 重试用尽


# ===================== 四个接口封装（① 发现 → ② 作品+作者 → ③ 评论 → ④ 用户） =====================

def search_notes(keyword, page=1, sort="comment_descending",
                 time_filter="半年内", search_id="", search_session_id=""):  # ① 发现
    params = {
        "keyword": keyword,                                # 搜索词（特斯拉 / Tesla / Model Y …）
        "page": page,                                      # 页码，从 1 开始
        "sort_type": sort,                                 # 排序：comment_descending=评论最多
        "note_type": "普通笔记",                            # 只要图文，排除视频/直播
        "time_filter": time_filter,                        # 发布时间：半年内
        "source": "explore_feed",                          # 来源：发现流（默认）
        "ai_mode": 0,                                      # 关 AI 模式，要原生帖不要 AI 重排
    }
    if search_id:                                          # 翻页才带（首次请求不带）
        params["search_id"] = search_id                   # 上次返回的 search_id
        params["search_session_id"] = search_session_id   # 上次返回的会话 id
    d = _get("/api/v1/xiaohongshu/app_v2/search_notes", params)
    items = (d.get("data") or {}).get("items", [])         # 笔记列表，每个 item.note.id 即 note_id
    return items, d.get("search_id", ""), d.get("search_session_id", "")  # 连翻页令牌一起返回


def get_note_detail(note_id):                              # ② 作品 + 作者（同一次详情里都有）
    d = _get("/api/v1/xiaohongshu/app/get_note_info",
             {"note_id": note_id})                         # 透传 ① 给的 note_id
    card = d["data"][0]                                     # 详情在 data 列表里，取第 0 个
    note = card["note_list"][0]                             # 真正的笔记体（标题/正文/图/互动）
    return note, card["user"]                               # 返回 (笔记, 作者对象)


def get_comments(note_id, max_pages=3):                    # ③ 评论：按「最热」拉主评论（翻页）
    out = []                                               # 累积评论
    cursor, index, page_area = "", 0, "UNFOLDED"           # 翻页三件套：首次 cursor 空 / index 0
    for _ in range(max_pages):                             # 最多翻 max_pages 页（≈10 条/页）
        inner = _get("/api/v1/xiaohongshu/app_v2/get_note_comments", {
            "note_id": note_id,                            # 透传 note_id
            "sort_strategy": "like_count",                 # ★按点赞排序：API 直接给全局最热，不靠本地排
            "cursor": cursor,                              # 上页返回的游标
            "index": index,                                # 上页返回的索引
            "pageArea": page_area,                         # 上页返回的折叠区（默认 UNFOLDED）
        })["data"]                                         # _get 返回第一层，评论体在 ["data"]
        out += inner.get("comments", [])                   # 累加本页评论
        if not inner.get("has_more"):                      # 没有更多了
            break                                          # 停止翻页
        nxt = inner.get("cursor", "")                      # 返回的 cursor 是个打包 JSON 串
        try:                                               # 解包出真正的 cursor/index/pageArea
            o = json.loads(nxt)                            # 反序列化
            cursor = o.get("cursor", "")                   # 内层游标
            index = o.get("index", 0)                      # 内层索引
            page_area = o.get("pageArea", "UNFOLDED")      # 内层折叠区
        except Exception:                                  # 兜底：拿不动就当普通游标用
            cursor = nxt
    return out                                             # 已按点赞降序，每条带评论者 user_id


def cached_user(user_id, ttl=30 * 86400):                  # ④ 用户：带缓存，跨笔记只付一次费
    hit = STORE.user_get(user_id, ttl)                     # 先查本地用户缓存
    if hit is not None:                                    # 命中（30 天内拉过）
        return hit                                         # 直接用，不再请求 API
    try:                                                   # 个别坏 user_id 会 400，别让它拖垮整条 note
        prof = _get("/api/v1/xiaohongshu/app_v2/get_user_info",
                    {"user_id": user_id})["data"]          # 未命中才真请求（计费）；画像在 ["data"]
    except Exception as e:                                 # 拉不到
        logging.warning("user fail %s: %s", user_id, str(e)[:50])
        return {}                                          # 给空画像，跳过这个人（不缓存，下次可重试）
    STORE.user_put(user_id, prof)                          # 存进缓存，供后续笔记复用
    return prof                                            # 返回画像


# ===================== 相关性闸门：Tier1 规则（免费） + Tier2 DeepSeek（语义） =====================
# 关键词命中 ≠ 主题相关。闸门卡在「详情之后、评论之前」：刷掉的最多浪费 $0.01，省下 $0.09。
TESLA_TERMS = ["特斯拉", "tesla", "model 3", "model3", "model y", "modely",
               "model s", "model x", "cybertruck", "赛博皮卡", "毛豆",
               "焕新", "fsd", "超充", "马斯克", "model"]   # 特斯拉相关词（Tier1 用）


def _note_text(note):                                      # 把一篇笔记可判的文本拼起来
    title = note.get("title") or ""                        # 标题
    desc = note.get("desc") or ""                          # 正文
    tags = " ".join((t.get("name") or "") for t in (note.get("topics") or []))  # 标签
    return f"{title}\n{desc}\n{tags}".strip()              # 标题+正文+标签


def tier1_pass(text):                                      # Tier1：纯规则匹配，零成本，粗筛
    t = text.lower()                                       # 统一小写
    return any(w in t for w in TESLA_TERMS)                # 连一个特斯拉词都没有 → 直接丢，不喂 LLM


from ds_key import load_ds_key
_DS_KEY = load_ds_key()                                    # 读 DeepSeek key（环境变量优先，不外显、不进代码）


def tier2_pass(text):                                      # Tier2：DeepSeek 判主题（语义，识破"开特斯拉吃火锅"）
    body = {
        "model": "deepseek-chat",                          # DeepSeek 通用对话模型
        "messages": [{"role": "user",
            "content": "下面是一篇小红书笔记的标题/正文/标签。它的主题/核心内容是不是特斯拉汽车本身"
                       "（购车/用车/评测/对比/FSD/充电/保值率等），而不是只是顺带提到（如开特斯拉去吃饭）？"
                       "只回 yes 或 no。\n\n" + text[:1500]}],
        "temperature": 0,                                  # 要稳定判定，不发散
        "max_tokens": 4,                                   # 只回 yes/no，省钱
    }
    r = requests.post("https://api.deepseek.com/chat/completions",
                      headers={"Authorization": "Bearer " + _DS_KEY,
                               "Content-Type": "application/json"},
                      json=body, timeout=30)               # OpenAI 兼容接口
    DS_STATS["calls"] += 1                                 # 计一次 DeepSeek（成本统计）
    ans = r.json()["choices"][0]["message"]["content"].strip().lower()  # 取回答
    return ans.startswith("y")                             # yes → 通过


# ===================== 把一篇笔记装成「一条 pipeline」=====================

def build_pipeline(note_id, commenter_top=10):             # 便捷入口：详情 + 装配一条龙（不含闸门）
    note, author = get_note_detail(note_id)                # ② 作品 + 作者
    return assemble(note_id, note, author, commenter_top)  # 交给装配


def assemble(note_id, note, author, commenter_top=10):     # 详情已拿到 → 装配 评论 + 评论者 + 文档
    author_id = author.get("userid") or author.get("id")   # 作者 user_id
    author_profile = cached_user(author_id)                # ④ 作者画像（走缓存）

    # 评论翻够页：每页≈10 条，多翻 1 页留余量，封顶 6 页
    pages = min(6, commenter_top // 10 + 2)                # 想要 N 个评论者 → 翻几页评论
    comments = get_comments(note_id, max_pages=pages)      # ③ 本作品的评论（天然归属本 note）

    # === 高赞优先 + 评论与画像严格对应 ===
    # 按点赞从高到低走，留下的评论 = 给它作者配了画像的那些；凑够 commenter_top 个评论者就停。
    # 保证：kept_comments 里每一条的 commenter_id，都能在 commenter_profiles 里找到人。
    ranked = sorted(comments, key=lambda c: c.get("like_count", 0), reverse=True)  # 高→低
    kept_comments = []                                     # 真正留存的评论（与画像对应）
    commenter_profiles = {}                                # 评论者 user_id -> 画像
    for c in ranked:                                       # 从最高赞的评论开始
        uid = (c.get("user") or {}).get("userid")          # 评论者 user_id
        if not uid:                                        # 匿名/异常评论
            continue                                       # 跳过（配不上人就不留）
        if uid not in commenter_profiles:                  # 新评论者
            if len(commenter_profiles) >= commenter_top:   # 已经凑够 N 个不同的人
                break                                      # 停止
            prof = cached_user(uid)                        # ④ 补这个人的画像（走缓存复用）
            if not prof:                                   # 画像拉不到（坏 id）
                continue                                   # 跳过这个人，换下一条高赞评论（守住"评论↔画像对应"）
            commenter_profiles[uid] = prof                 # 存画像
        kept_comments.append(c)                            # 留下这条评论（它作者一定有画像了）

    return {                                               # ===== 一条 pipeline 文档（note_id 为主键）=====
        "note_id": note_id,                                # 主键
        "fetched_at": int(time.time()),                    # 采集时刻（两速刷新 / 幂等用）
        "content": {                                       # —— 作品（图 + 文字）
            "title": note.get("title", ""),                # 标题
            "desc": note.get("desc", ""),                  # 正文（作品文字）
            "type": note.get("type"),                      # normal=图文
            "images": [im.get("url_size_large") or im.get("url")  # 图片地址列表（封面/配图）
                       for im in note.get("images_list", [])],
            "topics": [t.get("name") for t in note.get("topics", [])],  # 话题标签
            "ip_location": note.get("ip_location"),        # IP 属地（弱地域信号）
            "post_time": note.get("time") or note.get("last_update_time"),  # 发布时间
            "stats": {                                     # 互动数（= 预测器要拟合的「效果」标签）
                "liked": note.get("liked_count"),          # 点赞
                "collected": note.get("collected_count"),  # 收藏
                "comments": note.get("comments_count"),    # 评论数
            },
        },
        "author": {                                        # —— 作者
            "user_id": author_id,                          # 作者 id（与 content 焊死）
            "red_id": author_profile.get("red_id"),        # 小红书号
            "nickname": author_profile.get("nickname"),    # 昵称
            "fans": author_profile.get("fans"),            # 粉丝数
            "follows": author_profile.get("follows"),      # 关注数
            "gender": author_profile.get("gender"),        # 性别（0/1）
            "desc": author_profile.get("desc"),            # 个人简介
            "note_stat": author_profile.get("note_num_stat"),  # 发文/获赞/收藏统计
        },
        "comments": [                                      # —— 留存评论：每条都和下面的画像对应得上
            {
                "comment_id": c.get("id"),                 # 评论 id
                "text": c.get("content"),                  # 评论文本（JTBD / 情绪语料）
                "like": c.get("like_count"),               # 评论点赞
                "commenter_id": (c.get("user") or {}).get("userid"),    # 评论者 id → 必在 commenter_profiles 里
                "commenter_nick": (c.get("user") or {}).get("nickname"),  # 评论者昵称
            } for c in kept_comments                       # 注意：只存 kept_comments，不存全部噪音评论
        ],
        "comments_total": note.get("comments_count"),      # 该帖真实总评论数（留个底，知道我们抽了多少）
        "commenter_profiles": commenter_profiles,          # 与上面 comments 严格一一对应的评论者画像
        "_provenance": {                                   # 留痕：每块谁供的数（可审计）
            "content": "get_note_info",
            "comments": "get_note_comments",
            "author": "get_user_info",
        },
    }


# ===================== 存储层（接口 + SQLite 实现，预留迁移）=====================
# 采集逻辑只依赖下面两个方法 has() / put()；正式上 Postgres 时只换一个实现类，
# crawl/build_pipeline 一行都不用改。

class Storage:                                             # 存储接口（约定）
    def has(self, note_id, ttl):                           # 近 ttl 秒内是否已采过（幂等/缓存）
        raise NotImplementedError
    def put(self, doc):                                    # 事务式落库一条 pipeline
        raise NotImplementedError
    def user_get(self, user_id, ttl):                      # 取缓存的用户画像（命中返回 doc，否则 None）
        raise NotImplementedError
    def user_put(self, user_id, prof):                     # 存用户画像进缓存
        raise NotImplementedError


class SQLiteStorage(Storage):                              # MVP 默认实现：单文件，零运维
    def __init__(self, path="early_test.db"):              # 库文件路径（早期遗留小库）
        self.db = sqlite3.connect(path)                    # 连接
        self.db.execute("""CREATE TABLE IF NOT EXISTS notes(
            note_id    TEXT PRIMARY KEY,                   -- 幂等键：同一篇只存一份
            fetched_at INTEGER,                            -- 采集时刻
            doc        TEXT                                -- 完整 pipeline 文档(JSON)
        )""")                                              # 笔记表（幂等建表）
        self.db.execute("""CREATE TABLE IF NOT EXISTS users(
            user_id    TEXT PRIMARY KEY,                   -- 用户主键：同一人只存一份 → 跨笔记复用
            fetched_at INTEGER,                            -- 采集时刻
            doc        TEXT                                -- 用户画像(JSON)
        )""")                                              # 用户缓存表（去重省钱的关键）

    def has(self, note_id, ttl=7 * 86400):                 # 7 天内采过就算命中
        row = self.db.execute("SELECT fetched_at FROM notes WHERE note_id=?",
                              (note_id,)).fetchone()        # 查这条
        return bool(row) and (time.time() - row[0] < ttl)  # 存在且未过期

    def put(self, doc):                                    # 落库（INSERT OR REPLACE = 幂等覆盖）
        self.db.execute("INSERT OR REPLACE INTO notes VALUES(?,?,?)",
                        (doc["note_id"], doc["fetched_at"],
                         json.dumps(doc, ensure_ascii=False)))  # 中文不转义
        self.db.commit()                                   # 提交

    def user_get(self, user_id, ttl=30 * 86400):           # 用户画像 30 天内拉过就复用
        row = self.db.execute("SELECT fetched_at, doc FROM users WHERE user_id=?",
                              (user_id,)).fetchone()        # 查缓存
        if row and (time.time() - row[0] < ttl):           # 命中且未过期
            return json.loads(row[1])                      # 反序列化返回
        return None                                        # 未命中 → 让上层去请求 API

    def user_put(self, user_id, prof):                     # 写入用户缓存
        self.db.execute("INSERT OR REPLACE INTO users VALUES(?,?,?)",
                        (user_id, int(time.time()),
                         json.dumps(prof, ensure_ascii=False)))  # 存画像
        self.db.commit()                                   # 提交

# 将来迁移：写一个 PostgresStorage(Storage)，把 setup() 里那行换掉即可，采集代码不动。
STORE = None                                               # 当前 topic 的存储（setup 时设）
IMG_DIR = None                                             # 当前 topic 的图片目录（setup 时设）


def setup(topic):
    """按 topic 切到独立目录 data/<topic>/：库、图片、日志全分开（特斯拉 ≠ 测试库）。"""
    global STORE, IMG_DIR
    base = os.path.join(os.path.dirname(__file__), "data", topic)   # data/<topic>/
    os.makedirs(os.path.join(base, "imgs"), exist_ok=True)          # 建图片目录
    STORE = SQLiteStorage(os.path.join(base, f"{topic}.db"))        # 独立库：data/<topic>/<topic>.db
    IMG_DIR = os.path.join(base, "imgs")                            # 独立图片目录
    fh = logging.FileHandler(os.path.join(base, "crawl.log"), encoding="utf-8")  # 日志文件
    fh.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    logging.getLogger().addHandler(fh)                             # 控制台 + 文件双写
    return base


def _save_images(note_id, urls):
    """采完即下图：趁签名新鲜下载并转 JPEG 到 IMG_DIR/<note_id>/<i>.jpg（根治过期裂图）。"""
    if not IMG_DIR or not isinstance(urls, list):          # 没配目录 / 不是列表 → 跳过
        return
    for i, u in enumerate(urls):                           # 逐张
        if not u:
            continue
        path = os.path.join(IMG_DIR, note_id, f"{i}.jpg")  # 落点
        if os.path.exists(path):                           # 下过就不重下
            continue
        try:
            data = requests.get(u, headers={"User-Agent": "Mozilla/5.0"}, timeout=30).content
            im = Image.open(io.BytesIO(data)).convert("RGB")   # 解码 → RGB
            os.makedirs(os.path.dirname(path), exist_ok=True)
            im.save(path, "JPEG", quality=85)              # 转标准 JPEG
        except Exception as e:                             # 单张失败不影响其它
            logging.warning("img fail %s[%d]: %s", note_id, i, str(e)[:50])


# ===================== 主流程 =====================

def crawl(keywords, topic="tesla", n_notes=30, commenter_top=10, max_candidates=80):
    # 目标 = 入库 n_notes 条净数据（过了闸门的）；捞到够为止，但候选最多看 max_candidates 篇兜底。
    setup(topic)                                           # 切到 data/<topic>/：独立库/图片/日志
    got = seen = rejected = 0                              # 入库 / 看过的候选 / 被闸门刷掉
    for kw in keywords:                                    # 关键词集轮搜
        if got >= n_notes or seen >= max_candidates:       # 够了或到候选上限
            break
        sid, ssid, page = "", "", 1                        # 每个关键词重开翻页
        while got < n_notes and seen < max_candidates:     # 翻页直到够 / 到顶
            try:
                items, sid, ssid = search_notes(kw, page, search_id=sid, search_session_id=ssid)  # ① 发现
            except Exception as e:                         # 余额耗尽(402)/网络等 → 干净收尾，别崩
                logging.warning("search stop kw=%s: %s", kw, str(e)[:60])
                break
            if not items:                                  # 这个词没更多了
                break
            for it in items:                               # 逐条
                if got >= n_notes or seen >= max_candidates:
                    break
                nid = it["note"].get("id") or it["note"].get("note_id")  # note_id
                if not nid or STORE.has(nid):              # 空 / 已采（跨关键词去重免费）→ 跳过
                    continue
                seen += 1                                  # 算一个新候选
                try:
                    note, author = get_note_detail(nid)    # ② 详情 $0.01（拿完整正文才能判主题）
                except Exception as e:
                    logging.warning("detail fail %s: %s", nid, e)
                    continue
                text = _note_text(note)                    # 标题+正文+标签
                if not tier1_pass(text):                   # Tier1 免费粗筛：没特斯拉词直接丢
                    rejected += 1
                    logging.info("✗T1 %s", nid)
                    continue
                if not tier2_pass(text):                   # Tier2 DeepSeek：主题真不真
                    rejected += 1
                    logging.info("✗T2 %s", nid)
                    continue
                try:
                    doc = assemble(nid, note, author, commenter_top)  # ③④ 评论+评论者 $0.09
                    doc["_meta"] = {                       # 留有信息量的来源（不存"过没过"那种废字段）
                        "found_by_keyword": kw,            # 被哪个关键词搜到的
                        "tier1_terms": [w for w in TESLA_TERMS if w in text.lower()],  # 命中了哪些特斯拉词
                    }
                    STORE.put(doc)                         # 入库
                    _save_images(nid, doc["content"]["images"])  # 采完即下图（趁签名新鲜）
                    got += 1                               # 计数
                    logging.info("✓ saved %s  (%d/%d)  kw=%s", nid, got, n_notes, kw)
                except Exception as e:
                    logging.warning("assemble fail %s: %s", nid, e)
            page += 1                                      # 翻下一页（带 sid/ssid 续传）
    cost = STATS["requests"] * COST_PER_REQ                # TikHub 花费
    ds = DS_STATS["calls"]                                 # DeepSeek 次数
    logging.info("DONE: 入库 %d / 看了 %d 候选 / 闸门刷掉 %d | TikHub %d 请求 ~$%.2f | DeepSeek %d 次 ~$%.4f",
                 got, seen, rejected, STATS["requests"], cost, ds, ds * DS_COST_PER_CALL)


# 特斯拉关键词集（轮流搜，跨词去重免费）
TESLA_KEYWORDS = ["特斯拉", "Tesla", "Model Y", "Model 3", "Cybertruck",
                  "特斯拉提车", "特斯拉充电", "特斯拉续航", "特斯拉FSD", "特斯拉保值率"]

if __name__ == "__main__":                                 # 命令行入口
    logging.basicConfig(level=logging.INFO,                # 打印进度
                        format="%(asctime)s %(levelname)s %(message)s")
    crawl(TESLA_KEYWORDS, topic="tesla", n_notes=30, commenter_top=10)  # 特斯拉 30 条净数据，每篇高赞 Top10 评论者
