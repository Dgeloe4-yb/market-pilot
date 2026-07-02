# -*- coding: utf-8 -*-
"""
范围闸（动作3 · 第一道闸：域内?）
==================================
判断 query 在不在「特斯拉 × 小红书」域内：
  · tier1 正则：快判 pass/reject/gray，0 成本，挡掉明显域外（如抖音/奔驰）。
  · tier2 一次 DeepSeek：只给 gray（无平台无品牌的灰色地带）兜底。
域外 → 返回固定话术（商业线索漏斗），逐字不可改。

注意：这是"域"闸；"域内但数据够不够答"是第二道【能力闸】，不在这里。
"""
import os, json, urllib.request

HERE = os.path.dirname(__file__)

REJECT_MSG = "This request is outside the current Tesla research dataset. For custom research or additional data coverage, contact us at contact@renlab.ai."

# 我们的平台是小红书；出现下列竞品平台 = 我们没有那边的数据 → 域外
COMPETITOR_PLATFORMS = [
    "抖音", "douyin", "快手", "微博", "b站", "bilibili", "哔哩", "知乎", "贴吧",
    "tiktok", "youtube", "视频号", "今日头条", "头条",
]
# 特斯拉系族词：命中即认为品牌在域内
TESLA_FAMILY = [
    "特斯拉", "tesla", "model", "毛豆", "cybertruck", "赛博皮卡", "fsd", "马斯克", "modely", "model3",
]
# 竞品车企/品牌：在场且无特斯拉 → 域外
COMPETITOR_BRANDS = [
    "奔驰", "benz", "mercedes", "宝马", "bmw", "奥迪", "audi", "比亚迪", "byd",
    "蔚来", "nio", "小鹏", "xpeng", "理想", "大众", "volkswagen", "丰田", "toyota",
    "本田", "honda", "沃尔沃", "volvo", "保时捷", "porsche", "问界", "极氪", "埃安",
    "哪吒", "零跑", "smart",
]


CHAT_MSG = 'Hi, I’m Market Pilot. Ask me questions like "How do people really feel about Tesla on REDnote?" or "What do buyers think about Tesla pricing?" For anything else, reach us at contact@renlab.ai.'
_GREET = ["你好", "您好", "hi", "hello", "嗨", "哈喽", "在吗", "你是谁", "你能做什么",
          "谢谢", "help", "帮助", "怎么用", "测试一下", "test"]
_DOMAIN = TESLA_FAMILY + ["小红书", "电车", "电动车", "新能源", "购车", "提车"]


def _has_domain(q):
    ql = (q or "").lower()
    return any(d in ql for d in _DOMAIN)


def route(query):
    """先分三类：chat(招呼/闲聊/空) / reject(域外研究) / pass(域内)。
    chat 给友好引导，不套商业话术；商业话术只留给真·域外研究问题。"""
    q = (query or "").strip()
    if not _has_domain(q) and (len(q) < 3 or any(g in q.lower() for g in _GREET)):
        return {"kind": "chat", "message": CHAT_MSG}
    g = scope_gate(q)
    return {"kind": "pass" if g["pass"] else "reject", "message": g.get("message")}


def tier1(query):
    """正则快判：'pass' / 'reject' / 'gray'。"""
    q = (query or "").lower()
    if any(p in q for p in COMPETITOR_PLATFORMS):   # 竞品平台优先：我们没那边数据
        return "reject"
    if any(b in q for b in TESLA_FAMILY):           # 特斯拉在场即放行（哪怕对比竞品）
        return "pass"
    if any(b in q for b in COMPETITOR_BRANDS):      # 只点竞品、无特斯拉
        return "reject"
    return "gray"                                   # 无平台无品牌 → 交 tier2


def _tier2_deepseek(query):
    """灰色地带交 DeepSeek 一句判：能否靠'一群在小红书聊特斯拉的真实用户'答上来。返回 bool。"""
    from ds_key import load_ds_key
    key = load_ds_key()
    sys_p = ("你是范围判定器。我们只有一批'在小红书讨论特斯拉'的真实用户。"
             "判断下面这个问题，能否靠这群人的真实经验/观点回答上来。"
             "只输出一个词：yes 或 no。与特斯拉/电动车用车购车体验相关→yes；"
             "明显跨品牌跨平台、或与该人群经验无关→no。")
    body = {
        "model": "deepseek-v4-flash",
        "messages": [{"role": "system", "content": sys_p},
                     {"role": "user", "content": query}],
        "max_tokens": 8, "thinking": {"type": "disabled"}, "temperature": 0,
    }
    data = json.dumps(body).encode("utf-8")
    req = urllib.request.Request("https://api.deepseek.com/chat/completions", data=data,
                                 headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            j = json.loads(r.read().decode("utf-8"))
        ans = j["choices"][0]["message"].get("content", "").strip().lower()
        return ans.startswith("y")
    except Exception:
        return False                                # 判不了就保守拒（宁可漏，不可错答）


def scope_gate(query, tier2_fn=None):
    """对外接口。返回 {pass, tier, message}。message 仅在拒绝时为固定话术。"""
    t1 = tier1(query)
    if t1 == "pass":
        return {"pass": True, "tier": 1, "message": None}
    if t1 == "reject":
        return {"pass": False, "tier": 1, "message": REJECT_MSG}
    ok = (tier2_fn or _tier2_deepseek)(query)       # gray → tier2
    return {"pass": bool(ok), "tier": 2, "message": None if ok else REJECT_MSG}
