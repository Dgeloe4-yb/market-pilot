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

_PHONE = re.compile(r"1[3-9]\d{9}")
_MONEY_UNIT = re.compile(r"\d+(?:\.\d+)?\s*多?\s*[wW万元]")  # 5.59w / 26.35w / 24.27W / 30多万
_PRICE_EQ = re.compile(r"\d+(?:\.\d+)?(?:\s*[-+*×xX=]\s*\d+(?:\.\d+)?)+")  # 裸价算式 26.3-2+0.8=25.1
_MONEY_LABEL = re.compile(r"(月供|手付|首付|定金|落地价|落地|总价|售价|裸车价?)\s*[:：]?\s*\d+(?:\.\d+)?")
# 无单位的促销金额：靠"省/补/减/礼遇/立减…"等折扣标记定位（高精度，不误杀续航/秒破百等规格数字）
_MONEY_PROMO = re.compile(r"(省|补贴?|减|优惠|礼遇|立省|立减|直减|返现?|红包|差价|定金|订金)\s*[:：]?\s*\d+(?:\.\d+)?")
# 区间上界：已掩 XXX 后接 "-数字"（如 补贴 2000-12000，下界已掩、补上界）
_RANGE_HI = re.compile(r"XXX\s*([-~–—])\s*\d+(?:\.\d+)?")
_CONTACT_TOKENS = ["微信", "weixin", "vx", "wx", "扫码", "二维码", "私信", "手机号", "电话"]


def mask_text(text, nick=None):
    """原话按敏感类别定向掩：手机号/金额/联系方式→XXX；公开规格不动；自称名打断。"""
    if not text:
        return text or ""
    t = _PHONE.sub(RED, text)                 # 手机号
    t = _MONEY_UNIT.sub(RED, t)               # 带单位金额（5.59w → XXX）
    t = _MONEY_LABEL.sub(lambda m: m.group(1) + RED, t)   # 月供2691 → 月供XXX
    t = _MONEY_PROMO.sub(lambda m: m.group(1) + RED, t)   # 礼遇：8000 → 礼遇XXX
    t = _RANGE_HI.sub(lambda m: RED + m.group(1) + RED, t)  # XXX-12000 → XXX-XXX
    t = _PRICE_EQ.sub(RED, t)                 # 裸价算式 26.3-2+0.8=25.1 → XXX
    for tok in _CONTACT_TOKENS:               # 联系方式 token
        t = t.replace(tok, RED)
    if nick:                                  # 自称名打断（全名 + ASCII/中文词干）
        for stem in sorted(_name_stems(nick), key=len, reverse=True):
            t = t.replace(stem, RED)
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
    prac = bool(agent.get("is_practitioner"))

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
        evidence = mask_text(cell.get("证据", ""), nick)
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
        "ip": ip,
        "is_practitioner": prac,
        "richness": agent.get("richness", 0),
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
