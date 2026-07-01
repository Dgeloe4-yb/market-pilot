# -*- coding: utf-8 -*-
"""受访者标题归一化。

事实仍来自画像字段；这里仅把展示标题压缩成抽象角色名。
"""
import json
import re
import urllib.request

DS_URL = "https://api.deepseek.com/chat/completions"
MODEL = "deepseek-v4-flash"
MAX_TITLE_LEN = 12
BAD_SUFFIXES = ("用户", "关注者", "人群", "样本")
ACTION_WORDS = ("解释", "分享", "评价", "反驳", "指出", "认为", "提供", "询问", "表达", "讨论", "吐槽")

SYS = """你是市场调研产品的信息架构师。请把受访者素材压缩成短角色标题。

规则：
1. 标题必须是抽象角色，不复述具体行为句。
2. 6-10 个中文字符优先，最多 12 个中文字符。
3. 不要出现"用户"、"关注者"、"人群"、"样本"。
4. 不要编造输入里没有的身份、经历、职业。
5. 优先采用"关注点 + 角色"结构，例如"价格敏感准买家"。
6. 如果信息很弱，用"话题观察者"、"经验分享者"、"选择比较者"等泛化表达。
7. 输出严格 JSON：{"titles":[{"persona_id":"P001","title":"短标题"}]}。

Few-shot:
- 解释Cybertruck在上海中环行驶的不合法性用户 -> 规则风险提醒者
- 分享个人购买二手特斯拉的经历，为原帖楼主提供决策参考关注者 -> 二手经验分享者
- 评价他人购车选择，指出版本问题关注者 -> 版本选择观察者
- 反驳原帖关于特斯拉天窗晒伤的说法，分享自己的测试结果关注者 -> 真实体验反馈者
- 产品经理用户 -> 产品经理观察者
"""

TOPIC_RULES = [
    ("规则风险", ("违法", "不合法", "合法", "限行", "规则", "政策", "风险")),
    ("二手经验", ("二手", "置换", "卖车", "保值", "残值")),
    ("版本选择", ("版本", "配置", "车型", "标续", "长续", "高配", "低配")),
    ("价格敏感", ("价格", "补贴", "成本", "优惠", "便宜", "贵", "落地", "预算")),
    ("真实体验", ("体验", "测试", "实测", "使用", "晒", "天窗", "用车")),
    ("外观审美", ("外观", "颜值", "颜色", "内饰", "好看")),
    ("智驾观望", ("FSD", "fsd", "智驾", "自动驾驶", "辅助驾驶")),
    ("空间实用", ("空间", "实用", "家用", "通勤", "后排", "储物")),
    ("选择比较", ("对比", "选择", "纠结", "推荐", "比较")),
    ("经验分享", ("分享", "经历", "经验", "车主")),
]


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


def _role_for(topic, material):
    text = _first_text(material)
    stage = str(material.get("decision_stage") or "")
    occupation = str(material.get("occupation") or "")
    if topic == "规则风险":
        return "规则风险提醒者"
    if topic == "二手经验":
        return "二手经验分享者"
    if topic == "版本选择":
        return "版本选择观察者"
    if topic == "真实体验":
        return "真实体验反馈者"
    if topic == "价格敏感":
        return "价格敏感准买家" if any(x in stage + text for x in ("准", "想买", "观望", "纠结")) else "价格敏感决策者"
    if topic == "外观审美":
        return "外观审美派"
    if topic == "智驾观望":
        return "智驾观望者"
    if topic == "空间实用":
        return "空间实用派"
    if topic == "选择比较":
        return "选择比较者"
    if topic == "经验分享":
        return "经验分享者"
    if occupation and len(occupation) <= 6:
        return f"{occupation}观察者"
    return "话题观察者"


def _clean_title(title):
    title = re.sub(r"\s+", "", str(title or ""))
    title = re.sub(r"[，。！？,.!?:：；;、]+", "", title)
    for suffix in BAD_SUFFIXES:
        if title.endswith(suffix) and len(title) > len(suffix) + 2:
            title = title[:-len(suffix)]
    return title[:MAX_TITLE_LEN] if len(title) > MAX_TITLE_LEN else title


def rule_title(material):
    text = _first_text(material)
    title = _role_for(_topic(text), material)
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
    if len(tags) < 2 and title in ("真实虚拟用户", "话题观察者"):
        return True
    return False


def _messages(materials):
    payload = []
    for m in materials:
        payload.append({
            "persona_id": m.get("persona_id"),
            "title_raw": m.get("title_raw") or m.get("title"),
            "tags": m.get("tags") or [],
            "decision_stage": m.get("decision_stage") or "",
            "occupation": m.get("occupation") or "",
            "rule_title": rule_title(m),
        })
    return [{"role": "system", "content": SYS},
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


def normalize_titles(cards, call_fn=None):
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
        fallback = rule_title(material)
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

    titles = _parse((call_fn or _call_ds)(_messages(dirty)))
    for card in out:
        title = titles.get(card.get("persona_id"))
        if title and not needs_llm_title(title, card.get("tags")):
            card["title"] = title
            card["title_source"] = "llm_normalized"
    return out
