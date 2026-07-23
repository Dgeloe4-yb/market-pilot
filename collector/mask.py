# -*- coding: utf-8 -*-
"""
掩码层（动作3 · 用户面脱敏）
============================
同一份真实数据两个出口：内部板块二看原始，用户面经过这里脱敏。
策略（与用户对齐）：按"暴露了什么"定向掩，不按"几个字"掩；视觉统一用 ●/XXX。
"""

import re
import json
import display_i18n

MASK_CHAR = "●"
RED = "XXX"

_PHONE = re.compile(r"(?<!\d)(?:\+?86[\s-]*)?1[3-9](?:[\s-]*\d){9}(?!\d)")
_EMAIL = re.compile(r"(?i)(?<![\w.+-])[\w.+-]+@[A-Z0-9.-]+\.[A-Z]{2,}(?![\w.-])")
_URL = re.compile(
    r"(?i)(?:[A-Z][A-Z0-9+.-]*://|www\.)[^\s，。；、]+|"
    r"(?:xiaohongshu\.com|xhslink\.com)(?:/[^\s，。；、]*)?"
)
_WECHAT_HANDLE = re.compile(
    r"(?i)(?:微信|weixin|vx|wx)\s*[:：=]?\s*[A-Z][A-Z0-9_.-]{2,}"
)
_LABELED_ID = re.compile(
    r"(?i)(?:账号(?:\s*ID)?|account\s*ID|REDnote\s*(?:ID|账号)|小红书号)"
    r"\s*[:：=]?\s*[A-Z0-9][A-Z0-9_.-]{2,}"
)
_STABLE_SOURCE_ID = re.compile(
    r"(?i)(?<![\w.-])(?:account|acct|note|post|rednote|xhs)[_-]"
    r"[A-Z0-9][A-Z0-9_.-]{2,}(?![\w.-])"
)
_PHONE_LIKE_MONEY = re.compile(
    r"(?i)(?P<prefix>(?:(?:(?:收入|薪资|报价|金额|总价|价格|售价|价位|价款|车价|"
    r"落地价|裸车价|单价|成交价|预算|购买预算|租赁预算|成本|花费|费用|支出|"
    r"首付|手付|月供|月租|租金|贷款|定金|订金|优惠|折扣|补贴|国补|返现)|"
    r"\b(?:purchase\s+budget|lease\s+budget|monthly\s+payment|down\s+payment|"
    r"budget|cost|price|quote|amount|income|salary|expense|spend(?:ing)?|"
    r"discount|subsidy|rebate|rent|lease)\b)\s*[:：=]?\s*(?:¥|￥|\$)?|"
    r"(?:¥|￥|\$))\s*)(?P<amount>\d{11})"
    r"(?P<suffix>\s*(?:元|块|人民币|美元|美金|RMB|CNY|USD)?)|"
    r"(?P<amount_before_unit>\d{11})"
    r"(?P<unit>\s*(?:元|块|人民币|美元|美金|RMB|CNY|USD|¥|￥|\$))"
)
_CONTACT_TOKENS = [
    "微信",
    "weixin",
    "vx",
    "wx",
    "扫码",
    "二维码",
    "私信",
    "手机号",
    "电话",
    "邮箱",
    "e-mail",
    "email",
]


def mask_text(text, nick=None, sensitive_values=()):
    """Mask identity/navigation/contact data while preserving all money values."""
    if not text:
        return text or ""
    t = str(text)
    protected_money = []

    def protect_phone_like_money(match):
        amount = match.group("amount") or match.group("amount_before_unit")
        token = f"__MP_MONEY_{len(protected_money)}__"
        protected_money.append((token, amount))
        return match.group(0).replace(amount, token, 1)

    t = _PHONE_LIKE_MONEY.sub(protect_phone_like_money, t)
    t = _PHONE.sub(RED, t)
    t = _WECHAT_HANDLE.sub(RED, t)
    t = _LABELED_ID.sub(RED, t)
    t = _STABLE_SOURCE_ID.sub(RED, t)
    t = _EMAIL.sub(RED, t)
    t = _URL.sub(RED, t)
    for tok in _CONTACT_TOKENS:               # 联系方式 token
        if tok.isascii():
            t = re.sub(re.escape(tok), RED, t, flags=re.IGNORECASE)
        else:
            t = t.replace(tok, RED)
    for value in sorted(
        {
            str(value).strip()
            for value in sensitive_values
            if value is not None and len(str(value).strip()) >= 2
        },
        key=len,
        reverse=True,
    ):
        t = t.replace(value, RED)
    if nick:                                  # 自称名打断（全名 + ASCII/中文词干）
        for stem in sorted(_name_stems(nick), key=len, reverse=True):
            t = t.replace(stem, RED)
    for token, amount in protected_money:
        t = t.replace(token, amount)
    return t


_BRANDS_IN_NAME = ["特斯拉", "tesla", "model", "毛豆"]


def _name_stems(nick):
    """从昵称提取可能在原话里自称的名字片段：全名 + ASCII词干 + 中文首段(及剥离品牌前缀后的核心名)。"""
    stems = [nick]
    m = re.match(r"[A-Za-z][A-Za-z0-9_]+", nick)
    if m:
        stems.append(m.group(0))
    hm = re.match(r"[一-鿿]{2,}", nick)        # 开头的中文连续段（到分隔符/括号止）
    if hm:
        run = hm.group(0)
        stems.append(run)
        low = run.lower()
        for bw in _BRANDS_IN_NAME:                     # 剥掉品牌前缀，留核心名（特斯拉洋子→洋子）
            if low.startswith(bw) and len(run) - len(bw) >= 2:
                stems.append(run[len(bw):])
                break
    return [s for s in stems if len(s) >= 2]


def mask_agent(agent, locale="en"):
    """把一条 gov_agents 记录转成用户面脱敏卡。
    维度（值）全保留——它们是"总结"，安全；证据与原话掩码；身份用去标识描述符 + 掩码昵称。
    agent: dict，键同 gov_agents 列；stance_signals/focus_points 可为已解析对象或 JSON 串。
    """
    nick = agent.get("nickname") or ""
    ip = agent.get("ip") or "NA"
    decision = agent.get("decision_stage") or ""
    practitioner_value = agent.get("is_practitioner")
    prac = (
        practitioner_value
        if type(practitioner_value) is bool
        else bool(practitioner_value)
        if type(practitioner_value) is int and practitioner_value in {0, 1}
        else False
    )
    richness_value = agent.get("richness", 0)
    richness = (
        richness_value
        if type(richness_value) is int and richness_value >= 0
        else 0
    )

    stance = agent.get("stance_signals") or {}
    if isinstance(stance, str):
        stance = json.loads(stance or "{}")
    focus = agent.get("focus_points") or []
    if isinstance(focus, str):
        focus = json.loads(focus or "[]")

    locale = display_i18n.normalize_locale(locale)
    masked_stance = {}                         # 维度值保留，逐条证据掩码
    source_evidence = []
    for k, cell in stance.items():
        evidence = mask_text(cell.get("证据", ""), nick, (ip,))
        if locale == "zh-CN" and evidence and evidence not in source_evidence:
            source_evidence.append(evidence)
        display_key = display_i18n.field_label(k, locale)
        masked_stance[display_key] = {
            "value": display_i18n.display_value(cell.get("值"), locale),
            "confidence": display_i18n.confidence_label(cell.get("置信度", ""), locale),
            "evidence": evidence if locale == "zh-CN" else display_i18n.evidence_label(evidence, locale),
        }

    return {
        "label": deident_label(ip, decision, prac, locale),   # 用户面主身份
        "masked_nick": mask_nickname(nick),            # 质感点缀
        "role": display_i18n.display_value(agent.get("role", ""), locale),
        "is_practitioner": prac,
        "richness": richness,
        "focus_points": display_i18n.display_values(focus, locale),  # 维度·全展
        "decision_stage": display_i18n.display_value(decision, locale),  # 维度·全展
        "stance": masked_stance,                       # 维度值全展，证据已掩
        "grounding": ("；".join(source_evidence[:4]) if source_evidence else display_i18n.source_basis_from_stance(stance, locale))
        if locale == "zh-CN" else display_i18n.source_basis_from_stance(stance, locale),
    }


def deident_label(ip, decision_stage, is_practitioner, locale="en"):
    """User-facing identity label: no region/IP, projected to the run locale."""
    parts = []
    if decision_stage and decision_stage != "NA":
        parts.append(display_i18n.display_value(decision_stage, locale))
    if is_practitioner:
        parts.append("从业者" if display_i18n.normalize_locale(locale) == "zh-CN" else "Practitioner")
    fallback = "受访者" if display_i18n.normalize_locale(locale) == "zh-CN" else "Respondent"
    return " · ".join([p for p in parts if p and p != "NA"]) or fallback


def mask_nickname(nick):
    """身份是最敏感字段 → 英文首字可保留；中文/非 ASCII 首字不外露。"""
    if not nick:
        return ""
    if len(nick) == 1:
        return MASK_CHAR
    head = nick[0] if nick[0].isascii() and nick[0].isalnum() else "u"
    return head + MASK_CHAR * (len(nick) - 1)
