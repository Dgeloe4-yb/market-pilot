# -*- coding: utf-8 -*-
"""受访者标题归一化。

事实仍来自画像字段；这里仅把展示标题压缩成抽象角色名。
"""
import json
import re
import urllib.request
import display_i18n

DS_URL = "https://api.deepseek.com/chat/completions"
MODEL = "deepseek-v4-flash"
MAX_TITLE_LEN = 28
BAD_SUFFIXES = ("用户", "关注者", "人群", "样本", "user", "follower", "sample")
ACTION_WORDS = ("解释", "分享", "评价", "反驳", "指出", "认为", "提供", "询问", "表达", "讨论", "吐槽")

SYS_EN = """You are an information architect for a market research product. Compress respondent material into short English role titles.

Rules:
1. The title must be an abstract role, not a restatement of a specific action.
2. Prefer 2-4 English words, maximum 28 characters.
3. Do not use "user", "follower", "sample", or "persona".
4. Do not invent an identity, job, life stage, or experience that is not supported by the input.
5. Prefer a "concern + role" structure, such as "Price-Sensitive Buyer".
6. If the information is weak, use broad titles such as "Topic Observer", "Experience Sharer", or "Choice Comparer".
7. Return strict JSON only: {"titles":[{"persona_id":"P001","title":"Short Title"}]}.

Few-shot:
- 解释Cybertruck在上海中环行驶的不合法性用户 -> Rules Risk Watcher
- 分享个人购买二手特斯拉的经历，为原帖楼主提供决策参考关注者 -> Used-Car Experience Sharer
- 评价他人购车选择，指出版本问题关注者 -> Trim Choice Observer
- 反驳原帖关于特斯拉天窗晒伤的说法，分享自己的测试结果关注者 -> Real-Use Feedback Giver
- 产品经理用户 -> Product-Led Observer
"""


SYS_ZH = """你是市场研究产品的信息架构师。把受访者材料压缩成简短的中文角色标题。

规则：
1. 标题必须是抽象角色，不得复述某个具体动作。
2. 优先 4-8 个汉字，最长 14 个汉字。
3. 不使用“用户”“关注者”“人群”“样本”或“画像”。
4. 不得编造输入没有支持的身份、职业、人生阶段或经历。
5. 优先使用“关注点 + 角色”结构，例如“价格敏感决策者”。
6. 信息较弱时使用“话题观察者”“经验分享者”或“选择比较者”等宽泛标题。
7. 只返回严格 JSON：{"titles":[{"persona_id":"P001","title":"简短中文标题"}]}。
"""

TOPIC_RULES = [
    ("Rules risk", ("违法", "不合法", "合法", "限行", "规则", "政策", "风险")),
    ("Used-car experience", ("二手", "置换", "卖车", "保值", "残值")),
    ("Trim choice", ("版本", "配置", "车型", "标续", "长续", "高配", "低配")),
    ("Price sensitivity", ("价格", "补贴", "成本", "优惠", "便宜", "贵", "落地", "预算")),
    ("Real-use feedback", ("体验", "测试", "实测", "使用", "晒", "天窗", "用车")),
    ("Design taste", ("外观", "颜值", "颜色", "内饰", "好看")),
    ("Driver-assist caution", ("FSD", "fsd", "智驾", "自动驾驶", "辅助驾驶")),
    ("Practicality", ("空间", "实用", "家用", "通勤", "后排", "储物")),
    ("Choice comparison", ("对比", "选择", "纠结", "推荐", "比较")),
    ("Experience sharing", ("分享", "经历", "经验", "车主")),
]


ZH_TOPIC_ROLES = {
    "Rules risk": "规则风险观察者",
    "Used-car experience": "二手车经验分享者",
    "Trim choice": "车型选择观察者",
    "Price sensitivity": "价格敏感决策者",
    "Real-use feedback": "真实体验分享者",
    "Design taste": "设计导向买家",
    "Driver-assist caution": "智驾谨慎观察者",
    "Practicality": "实用需求关注者",
    "Choice comparison": "选择比较者",
    "Experience sharing": "经验分享者",
}


def _key():
    from ds_key import load_ds_key
    return load_ds_key()


def _first_text(material):
    texts = []
    for key in ("title_raw", "title", "decision_stage", "occupation"):
        if material.get(key):
            texts.append(str(material[key]))
    for tag in material.get("tags") or []:
        texts.append(str(tag))
    return " ".join(texts)


def _topic(text):
    for name, kws in TOPIC_RULES:
        if any(kw in text for kw in kws):
            return name
    return ""


def _role_for(topic, material, locale="en"):
    text = _first_text(material)
    stage = str(material.get("decision_stage") or "")
    occupation = str(material.get("occupation") or "")
    if display_i18n.normalize_locale(locale) == "zh-CN":
        if topic in ZH_TOPIC_ROLES:
            return ZH_TOPIC_ROLES[topic]
        occupation = display_i18n.display_value(occupation, locale)
        if occupation and len(occupation) <= 6:
            return f"{occupation}观察者"
        return "话题观察者"
    if topic == "Rules risk":
        return "Rules Risk Watcher"
    if topic == "Used-car experience":
        return "Used-Car Sharer"
    if topic == "Trim choice":
        return "Trim Choice Observer"
    if topic == "Real-use feedback":
        return "Real-Use Feedback"
    if topic == "Price sensitivity":
        return "Price-Sensitive Buyer" if any(x in stage + text for x in ("准", "想买", "观望", "纠结")) else "Price-Sensitive Decider"
    if topic == "Design taste":
        return "Design-Led Buyer"
    if topic == "Driver-assist caution":
        return "Driver-Assist Watcher"
    if topic == "Practicality":
        return "Practicality Seeker"
    if topic == "Choice comparison":
        return "Choice Comparer"
    if topic == "Experience sharing":
        return "Experience Sharer"
    if occupation and len(occupation) <= 6:
        return f"{occupation} Observer"
    return "Topic Observer"


def _clean_title(title):
    title = re.sub(r"\s+", " ", str(title or "")).strip()
    title = re.sub(r"[，。！？,.!?:：；;、]+", "", title)
    for suffix in BAD_SUFFIXES:
        if title.endswith(suffix) and len(title) > len(suffix) + 2:
            title = title[:-len(suffix)]
    return title[:MAX_TITLE_LEN] if len(title) > MAX_TITLE_LEN else title


def rule_title(material, locale="en"):
    text = _first_text(material)
    title = _role_for(_topic(text), material, locale)
    return _clean_title(title)


def needs_llm_title(title, tags=None):
    title = str(title or "")
    tags = tags or []
    if len(title) > MAX_TITLE_LEN:
        return True
    if any(title.endswith(s) for s in BAD_SUFFIXES):
        return True
    if any(w in title for w in ACTION_WORDS):
        return True
    if len(tags) < 2 and title in ("真实虚拟用户", "话题观察者", "Topic Observer"):
        return True
    return False


def _messages(materials, locale="en"):
    payload = []
    for m in materials:
        payload.append({
            "persona_id": m.get("persona_id"),
            "title_raw": m.get("title_raw") or m.get("title"),
            "tags": m.get("tags") or [],
            "decision_stage": m.get("decision_stage") or "",
            "occupation": m.get("occupation") or "",
            "rule_title": rule_title(m, locale),
        })
    system = SYS_ZH if display_i18n.normalize_locale(locale) == "zh-CN" else SYS_EN
    return [{"role": "system", "content": system},
            {"role": "user", "content": json.dumps({"items": payload}, ensure_ascii=False)}]


def _call_ds(messages):
    body = {"model": MODEL, "messages": messages, "max_tokens": 1600,
            "thinking": {"type": "disabled"}, "temperature": 0.2,
            "response_format": {"type": "json_object"}}
    data = json.dumps(body).encode("utf-8")
    req = urllib.request.Request(DS_URL, data=data, headers={
        "Authorization": f"Bearer {_key()}", "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.loads(r.read().decode("utf-8"))["choices"][0]["message"].get("content", "")
    except Exception:
        return ""


def _parse(content):
    if not content:
        return {}
    s, e = content.find("{"), content.rfind("}")
    if s < 0 or e < 0:
        return {}
    try:
        data = json.loads(content[s:e + 1])
    except Exception:
        return {}
    out = {}
    for item in data.get("titles") or []:
        pid = item.get("persona_id")
        title = _clean_title(item.get("title"))
        if pid and title:
            out[pid] = title
    return out


def normalize_titles(cards, call_fn=None, locale="en"):
    """Return copied cards with normalized display titles.

    LLM only handles ugly titles. Rule fallback always gives a usable title.
    """
    out = []
    dirty = []
    for card in cards:
        next_card = dict(card)
        material = {
            "persona_id": next_card.get("persona_id"),
            "title_raw": next_card.get("title"),
            "tags": next_card.get("tags") or [],
            "decision_stage": next_card.get("decision_stage") or "",
            "occupation": next_card.get("occupation") or "",
        }
        fallback = rule_title(material, locale)
        if needs_llm_title(next_card.get("title"), next_card.get("tags")):
            next_card["title"] = fallback
            next_card["title_source"] = "rule_fallback"
            dirty.append(material)
        else:
            next_card["title"] = _clean_title(next_card.get("title")) or fallback
            next_card["title_source"] = "rule"
        out.append(next_card)

    if not dirty:
        return out

    titles = _parse((call_fn or _call_ds)(_messages(dirty, locale)))
    for card in out:
        title = titles.get(card.get("persona_id"))
        if title and not needs_llm_title(title, card.get("tags")):
            card["title"] = title
            card["title_source"] = "llm_normalized"
    return out
