# -*- coding: utf-8 -*-
"""User-facing English labels for grounded Chinese research data.

The source database remains Chinese and untouched. This module only translates
compact display values that appear in the English launch UI.
"""
import re


FIELD_LABELS = {
    "年龄": "Age",
    "人生阶段": "Life stage",
    "职业": "Occupation",
    "决策阶段": "Decision stage",
    "核心关注点": "Core focus",
    "具体意图": "Intent",
    "潜在需求": "Latent need",
}


ZH_VALUE_MAP = {
    "Author": "作者",
    "Commenter": "评论者",
    "Regular user": "普通用户",
    "Creator": "创作者",
    "Owner": "已购",
    "Shortlisting": "准买纠结",
    "Wait-and-see": "观望",
    "Interested": "种草",
    "Researching": "关注/了解中",
    "Practitioner": "从业者",
    "Respondent": "受访者",
    "default_keep": "一般相关性",
    "general relevance": "一般相关性",
    "noise": "噪声",
    "zero_info": "零信息",
}


CONFIDENCE_MAP_ZH = {"high": "高", "mid": "中", "low": "低"}


VALUE_MAP = {
    "作者": "Author",
    "评论者": "Commenter",
    "普通用户": "Regular user",
    "创作者": "Creator",
    "职场博主/创业者": "Career creator / founder",
    "特斯拉销售": "Tesla sales",
    "特斯拉销售/员工": "Tesla sales or staff",
    "特斯拉销售/相关从业者": "Tesla-related practitioner",
    "训犬师": "Dog trainer",
    "已购": "Owner",
    "准买纠结": "Shortlisting",
    "观望": "Wait-and-see",
    "种草": "Interested",
    "劝退他人": "Dissuading others",
    "已购（劝退他人）": "Owner, dissuading others",
    "关注/了解中": "Researching",
    "价格": "Price",
    "价格/补贴": "Price and incentives",
    "价格补贴": "Price and incentives",
    "车型选择": "Model choice",
    "补贴政策": "Incentive policy",
    "外观": "Exterior design",
    "安全": "Safety",
    "品牌": "Brand trust",
    "续航": "Range",
    "保值率": "Resale value",
    "服务": "Service",
    "智驾FSD": "FSD",
    "智驾": "Driver assistance",
    "充电": "Charging",
    "内饰": "Interior",
    "使用成本": "Ownership cost",
    "用车成本": "Ownership cost",
    "做工": "Build quality",
    "空间": "Space",
    "音响": "Audio",
    "动力/操控": "Power and handling",
    "操控": "Handling",
    "配置": "Configuration",
    "提车条件": "Delivery terms",
    "车机": "Infotainment",
    "保养": "Maintenance",
    "解锁稳定性": "Unlock reliability",
    "手机兼容": "Phone compatibility",
    "驾驶体验/单踏板": "Driving feel and one-pedal mode",
    "充电费用": "Charging cost",
    "经济性/省钱": "Cost saving",
    "安全性/省命": "Safety",
    "费用/电费": "Electricity cost",
    "配置/性价比": "Configuration value",
    "电池续航": "Battery range",
    "视野": "Visibility",
    "技术": "Technology",
    "性能": "Performance",
    "环保": "Sustainability",
    "驾驶感受": "Driving feel",
    "费用": "Cost",
    "可靠性/耐久性": "Reliability and durability",
    "成本": "Cost",
    "转弯半径": "Turning radius",
    "default_keep": "general relevance",
    "noise": "noise",
    "zero_info": "zero information",
}


OTHER_MAP = {
    "转弯半径": "Turning radius",
    "补贴政策": "Incentive policy",
    "天窗防晒": "Glass-roof sun protection",
    "隔热/防晒": "Heat and sun protection",
    "隔热": "Heat insulation",
    "天窗防晒/紫外线": "Glass-roof UV protection",
    "自动泊车": "Autopark",
    "安全": "Safety",
    "操控": "Handling",
    "车况": "Vehicle condition",
    "停车费": "Parking cost",
    "设计缺陷/做工": "Design flaws and build quality",
    "设计缺陷": "Design flaws",
    "功能更新": "Feature updates",
    "空气净化": "Air purification",
    "驾驶舒适性": "Driving comfort",
    "用车成本": "Ownership cost",
    "养车成本": "Ownership cost",
    "车型年份": "Model year",
    "车况（原漆、一手、里程）": "Vehicle condition",
    "转弯半径/停车便利性": "Turning radius and parking",
    "延保": "Extended warranty",
    "新手友好度": "Beginner friendliness",
    "操作交互": "Interaction design",
    "可靠性": "Reliability",
    "行车安全": "Driving safety",
    "座椅通风": "Seat ventilation",
    "停车费成本": "Parking cost",
    "消费合理性": "Purchase rationality",
    "长期持有成本(保费)": "Long-term insurance cost",
    "电池寿命": "Battery life",
    "补贴/价格": "Incentives and price",
    "天窗隔热": "Glass-roof heat insulation",
    "全景天幕隔热": "Panoramic roof heat insulation",
    "屏幕换挡操作": "Screen-based shifting",
    "换挡设计": "Shift control design",
    "品质/可靠性": "Quality and reliability",
    "质保": "Warranty",
    "音质": "Audio quality",
    "装备": "Equipment",
    "驾驶感受": "Driving feel",
    "配置": "Configuration",
    "安全性": "Safety",
    "操控性能": "Handling performance",
    "解锁便捷性": "Unlock convenience",
    "补贴": "Incentives",
    "二手保险": "Used-car insurance",
    "天窗晒黑": "Glass-roof sun exposure",
    "人机交互": "Human-machine interaction",
    "产品适配性": "Product fit",
    "政策补贴": "Policy incentives",
    "动力操控": "Power and handling",
    "性价比": "Value for money",
    "上牌政策": "License-plate policy",
    "保养费用": "Maintenance cost",
    "座椅舒适度": "Seat comfort",
}


PHRASE_RULES = [
    (("Cybertruck", "不合法"), "Questions Cybertruck road legality"),
    (("Cybertruck", "外观", "不满"), "Dissatisfied with Cybertruck styling"),
    (("特斯拉", "安全性", "认可"), "Trusts Tesla safety"),
    (("安全", "可靠"), "Seeks safer and more reliable cars"),
    (("中国", "FSD"), "Questions FSD availability in China"),
    (("品牌", "认可"), "Recognizes Tesla's brand"),
    (("品牌", "优势"), "Values Tesla's brand advantage"),
    (("二手", "经历"), "Shares used-Tesla buying experience"),
    (("补贴",), "Tracks incentives"),
    (("价格",), "Price-sensitive"),
    (("外观",), "Design-focused"),
    (("安全",), "Safety-focused"),
    (("FSD",), "FSD-focused"),
    (("智驾",), "Driver-assistance focused"),
]


def has_cjk(text):
    return bool(re.search(r"[\u3400-\u9fff]", str(text or "")))


def normalize_locale(locale):
    return "zh-CN" if locale == "zh-CN" else "en"


def field_label(key, locale="en"):
    if normalize_locale(locale) == "zh-CN":
        return str(key or "")
    return FIELD_LABELS.get(key, translate_value(key))


def display_value(value, locale="en"):
    if normalize_locale(locale) == "en":
        return translate_value(value)
    if isinstance(value, list):
        return [display_value(item, locale) for item in value]
    if value is None:
        return value
    text = str(value).strip()
    if not text or text == "NA":
        return text
    return ZH_VALUE_MAP.get(text, text)


def display_values(values, locale="en"):
    out = []
    for value in values or []:
        displayed = display_value(value, locale)
        if displayed and displayed != "NA" and displayed not in out:
            out.append(displayed)
    return out


def confidence_label(value, locale="en"):
    text = str(value or "").strip()
    if normalize_locale(locale) == "zh-CN":
        return CONFIDENCE_MAP_ZH.get(text, text)
    return text


def user_facing_english(text, fallback="Evidence reviewed."):
    """Return English-only display text for user-facing surfaces.

    Prompts ask the LLM for English, but source evidence is Chinese. This is a
    final guardrail so accidental source-language echoes never reach the UI.
    """
    if text is None:
        return ""
    value = str(text).strip()
    if not value:
        return ""
    return fallback if has_cjk(value) else value


def translate_value(value):
    if isinstance(value, list):
        return [translate_value(v) for v in value]
    if value is None:
        return value
    text = str(value).strip()
    if not text or text == "NA":
        return text
    if text in VALUE_MAP:
        return VALUE_MAP[text]
    if text.startswith("其他:"):
        tail = text.split(":", 1)[1].strip()
        return OTHER_MAP.get(tail, f"Other: {translate_value(tail)}")
    for needles, label in PHRASE_RULES:
        if all(n in text for n in needles):
            return label
    return "Relevant signal" if has_cjk(text) else text


def translate_values(values):
    out = []
    for value in values or []:
        translated = translate_value(value)
        if translated and translated != "NA" and translated not in out:
            out.append(translated)
    return out


def evidence_label(text, locale="en"):
    if not text:
        return ""
    return "证据已复核" if normalize_locale(locale) == "zh-CN" else "Evidence reviewed"


def source_basis_from_stance(stance, locale="en"):
    phrases = []
    if not isinstance(stance, dict):
        return ""
    for key in ("决策阶段", "核心关注点", "具体意图", "潜在需求", "职业", "人生阶段"):
        cell = stance.get(key)
        if not isinstance(cell, dict):
            continue
        value = display_value(cell.get("值"), locale)
        values = value if isinstance(value, list) else ([value] if value else [])
        for item in values:
            if item and item != "NA" and item not in phrases:
                phrases.append(item)
        if len(phrases) >= 4:
            break
    if not phrases:
        return "已有相关证据。" if normalize_locale(locale) == "zh-CN" else "Relevant evidence is available."
    if normalize_locale(locale) == "zh-CN":
        return "相关信号：" + "；".join(phrases[:4]) + "。"
    return "Relevant signals: " + "; ".join(phrases[:4]) + "."


def source_comment_label(rule=None):
    rule_label = translate_value(rule)
    if rule_label and rule_label != "NA" and not has_cjk(rule_label):
        return f"Relevant comment found. Signal: {rule_label}."
    return "Relevant comment found."
