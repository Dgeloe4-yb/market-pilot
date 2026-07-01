# -*- coding: utf-8 -*-
"""
能力闸（动作3 · 第二道闸：域内但数据够不够答?）
=================================================
范围闸放行后，再判：手里 205 个真实用户的信号，够不够答【这个具体问题】。
  · 宽问题（没点具体维度，如"总体反响"）→ 全员相关、full。
  · 窄问题（点了某维度，如"FSD"）→ 只有画像/原话命中该维度的人相关；
      命中 0 → none（如实说"样本中没人谈过X"）；少量 → partial（"只有N人谈及"）；够多 → full。
诚实空结论就落在这里：答不了的部分，闸自己先知道。
"""

# 维度词表：规范名 → 同义触发词（query 命中即视为涉及该维度）
ASPECTS = {
    "价格": ["价格", "多少钱", "贵", "便宜", "降价", "落地", "补贴", "优惠", "性价比", "划算",
           "price", "pricing", "discount", "discounts", "incentive", "incentives", "subsidy", "rebate", "cost", "cheap", "expensive"],
    "续航": ["续航", "跑多远", "里程", "掉电", "电耗", "range", "mileage", "battery drain", "energy use"],
    "智驾FSD": ["fsd", "智驾", "自动驾驶", "辅助驾驶", "autopilot", "智能驾驶", "领航", "self driving", "driver assistance"],
    "充电": ["充电", "快充", "超充", "补能", "家充", "charging", "supercharging", "charger", "home charging"],
    "做工": ["做工", "装配", "异响", "用料质量", "build quality", "fit and finish", "rattle"],
    "保值率": ["保值", "二手", "残值", "resale", "used", "second-hand", "depreciation"],
    "外观": ["外观", "颜值", "好看", "造型", "设计", "丑", "exterior", "looks", "design", "aesthetic", "styling"],
    "空间": ["空间", "座椅", "后备箱", "乘坐", "腿部", "space", "seats", "trunk", "legroom", "practicality"],
    "安全": ["安全", "刹车", "事故", "碰撞", "刹不住", "safety", "braking", "crash", "accident", "trust"],
    "服务": ["服务", "售后", "客服", "交付", "service", "after-sales", "delivery", "support"],
    "品牌": ["品牌", "口碑", "牌子", "brand", "reputation", "word of mouth"],
    "内饰": ["内饰", "中控", "屏幕", "interior", "screen", "cabin"],
}

FULL_MIN = 8        # 相关 agent ≥ 此数视为覆盖充分
BROAD_ASPECTS = {"品牌"}   # 整体情感/口碑/喜爱度 → 人人可答，按宽问题处理（不窄筛）


def detect_aspects(query):
    """从 query 抽出涉及的关注维度（按词表顺序）。无 → 宽问题。"""
    q = (query or "").lower()
    return [asp for asp, kws in ASPECTS.items() if any(kw in q for kw in kws)]


def _relevant(agent, aspects):
    if not aspects:                                   # 宽问题：人人可谈总体看法
        return True
    fp = set(agent.get("focus_points") or [])
    g = (agent.get("grounding") or "").lower()
    for asp in aspects:
        if asp in fp:                                 # 画像关注点直接命中
            return True
        if any(kw in g for kw in ASPECTS[asp]):       # 真实原话里谈过
            return True
    return False


def capability_gate(query, agents):
    """域内覆盖度判定。返回 {aspects, relevant, n_relevant, n_total, coverage}。"""
    aspects = detect_aspects(query)
    narrow = [a for a in aspects if a not in BROAD_ASPECTS]   # 品牌/情感不窄筛
    relevant = [a for a in agents if _relevant(a, narrow)]
    n = len(relevant)
    if not narrow:
        coverage = "full"
    elif n == 0:
        coverage = "none"
    elif n < FULL_MIN:
        coverage = "partial"
    else:
        coverage = "full"
    return {"aspects": aspects, "relevant": relevant,
            "n_relevant": n, "n_total": len(agents), "coverage": coverage}
