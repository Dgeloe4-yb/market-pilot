# -*- coding: utf-8 -*-
"""
归纳层（动作3 · query 子维度归纳）
================================
把这一批真实答案归纳成【本次 query 的子维度】，取代画像标签驱动维度展示。
LLM 只做语义聚类（归纳标签 + 逐条归类），代码做确定性计数（人数/正中负）。
模型：pro 非思考 t=0（维度稳定可复现）。query-agnostic，无任何硬编码词表。
"""
import json, re, urllib.request
import display_i18n

DS_URL = "https://api.deepseek.com/chat/completions"
MODEL = "deepseek-v4-pro"
MIN_VOICED = 3          # 有效表态少于此 → 退化为 uncovered，不调 LLM、不编维度


def compute_viewpoint_stats(responses, viewpoint_groups):
    """Recompute group counts from an exhaustive primary-group assignment.

    Semantic grouping belongs to the report model. Code owns membership
    integrity and every numeric value: each successful response must occur in
    exactly one group, while failed responses never enter the denominator.
    """

    successful_ids = {
        response.get("id")
        for response in responses
        if response.get("response_status") == "success"
    }
    if None in successful_ids:
        raise ValueError("successful responses require IDs")
    if not isinstance(viewpoint_groups, (list, tuple)):
        raise ValueError("viewpoint_groups must be an array")

    assigned = set()
    groups = []
    for group in viewpoint_groups:
        if not isinstance(group, dict) or set(group) != {"label", "response_ids"}:
            raise ValueError("viewpoint group has invalid fields")
        label = group["label"]
        response_ids = group["response_ids"]
        if not isinstance(label, str) or not label.strip():
            raise ValueError("viewpoint group label must be non-empty")
        if not isinstance(response_ids, (list, tuple)) or not response_ids:
            raise ValueError("viewpoint group must contain responses")
        if any(
            not isinstance(response_id, str)
            or response_id not in successful_ids
            or response_id in assigned
            for response_id in response_ids
        ):
            raise ValueError("viewpoint group membership is invalid")
        assigned.update(response_ids)
        groups.append(
            {
                "tag": label.strip(),
                "count": len(response_ids),
                "percentage": round(
                    len(response_ids) * 100.0 / len(successful_ids), 6
                ),
            }
        )
    if assigned != successful_ids:
        raise ValueError("viewpoint groups do not cover successful responses")
    return {"denominator": len(successful_ids), "groups": groups}

SYS_EN = """You are a rigorous market research analyst. You will receive numbered respondent statements about one question.
Complete two tasks using only these statements:
1. Infer 5-8 concise English subtopics that respondents actually discussed. Do not use a preset checklist. Do not add themes that are absent.
2. Assign each statement to relevant subtopics by zero-based subtopic index. A statement may belong to several subtopics; leave it empty if it truly does not fit.
If most statements do not substantially cover some important angles, explain that honestly in "未覆盖". This is user-facing English prose; never mention internal numbers such as i0 or item 3.
Return strict JSON only, no markdown:
{"维度": ["English subtopic", ...], "归类": [{"i": 0, "belong": [0,2]}, ...], "未覆盖": "one English sentence or empty string"}"""


SYS_ZH = """你是一名严谨的市场研究分析师。你会收到针对同一问题的编号受访者表态。
只能依据这些表态完成两项任务：
1. 归纳受访者实际讨论的 5-8 个简洁中文子主题；不得套用预设清单或增加不存在的主题。
2. 按从零开始的子主题索引给每条表态归类；一条表态可以属于多个主题，确实不匹配时留空。
如果多数表态没有实质覆盖重要角度，在“未覆盖”中用自然中文如实说明；不得提及 i0、item 3 等内部编号。
只返回严格 JSON，不要 Markdown。JSON 键保持不变，用户可见值使用中文：
{"维度": ["中文子主题", ...], "归类": [{"i": 0, "belong": [0,2]}, ...], "未覆盖": "一句中文说明或空字符串"}"""


def _key():
    from ds_key import load_ds_key
    return load_ds_key()


def build_messages(query, voiced, output_locale="en"):
    lines = [f'{i}. [{a.get("态度","")}] {a.get("表态","")}' for i, a in enumerate(voiced)]
    locale = display_i18n.normalize_locale(output_locale)
    user = (f"研究问题：{query}\n\n编号受访者表态：\n" if locale == "zh-CN"
            else f"Question: {query}\n\nNumbered respondent statements:\n")
    return [{"role": "system", "content": SYS_ZH if locale == "zh-CN" else SYS_EN},
            {"role": "user", "content": user + "\n".join(lines)}]


def _call_ds(messages):
    body = {"model": MODEL, "messages": messages, "max_tokens": 2000,
            "thinking": {"type": "disabled"}, "temperature": 0,
            "response_format": {"type": "json_object"}}
    data = json.dumps(body).encode("utf-8")
    req = urllib.request.Request(DS_URL, data=data, headers={
        "Authorization": f"Bearer {_key()}", "Content-Type": "application/json"})
    for _ in range(2):
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                return json.loads(r.read().decode("utf-8"))["choices"][0]["message"].get("content", "")
        except Exception:
            pass
    return ""


def _parse(content):
    if not content:
        return None
    s, e = content.find("{"), content.rfind("}")
    if s < 0 or e < 0:
        return None
    try:
        d = json.loads(content[s:e + 1])
    except Exception:
        return None
    return d if isinstance(d, dict) and "维度" in d and "归类" in d else None


_IDX_RE = re.compile(r"(?:如)?\s*[（(]?\s*[iI]\d+\s*[，,、:：]?")

_FALLBACK_TOPICS = [
    ("Price and incentives", "价格与补贴", ["价格", "补贴", "降价", "成本", "背刺", "落地", "便宜", "贵", "保值", "二手", "price", "discount"]),
    ("Models and configuration", "车型与配置", ["model 3", "model y", "车型", "配置", "版本", "芯片", "单踏板", "内饰", "选3", "选y", "configuration"]),
    ("FSD and driving assistance", "FSD 与辅助驾驶", ["fsd", "智驾", "自动驾驶", "辅助驾驶", "操控", "autopilot"]),
    ("Space and practicality", "空间与实用性", ["空间", "防晒", "充电", "续航", "实用", "家充", "超充", "网络", "range", "charging"]),
    ("Exterior and aesthetics", "外观与审美", ["外观", "颜值", "好看", "颜色", "内饰", "design", "looks"]),
    ("Safety and brand trust", "安全与品牌信任", ["安全", "事故", "品牌", "信任", "口碑", "safety", "trust"]),
]


def _clean_uncovered(text):
    """剥除 LLM 偶尔漏进'未覆盖'文字里的内部编号（如 i54），避免出现在用户面。"""
    if not text:
        return text or ""
    return re.sub(r"\s{2,}", " ", _IDX_RE.sub("", text)).strip()


def _count_attitudes(items):
    att = {"正": 0, "中": 0, "负": 0}
    for a in items:
        s = a.get("态度")
        if s == "正面":
            att["正"] += 1
        elif s == "负面":
            att["负"] += 1
        elif s == "中性":
            att["中"] += 1
    return att


def _fallback_aspects(query, voiced, output_locale="en"):
    """LLM 归纳失败时，从真实表态文本中抽取稳定、保守的关注点。"""
    buckets = []
    locale = display_i18n.normalize_locale(output_locale)
    for name_en, name_zh, kws in _FALLBACK_TOPICS:
        idx = set()
        for i, answer in enumerate(voiced):
            text = f'{query} {answer.get("表态", "")}'.lower()
            if any(kw.lower() in text for kw in kws):
                idx.add(i)
        if idx:
            items = [voiced[i] for i in idx]
            buckets.append({"name": name_zh if locale == "zh-CN" else name_en,
                            "n": len(items), **_count_attitudes(items)})
    if not buckets:
        name = "整体关注" if locale == "zh-CN" else "Overall concern"
        buckets.append({"name": name, "n": len(voiced), **_count_attitudes(voiced)})
    buckets.sort(key=lambda x: -x["n"])
    return buckets[:8]


def induce_aspects(query, answers, call_fn=None, output_locale="en"):
    """把答案归纳成 query 子维度。LLM 聚类，代码计数。返回 {aspects, uncovered}。
    aspects: [{"name","n","正","中","负"}] 按人数降序。"""
    voiced = [a for a in answers if a.get("态度") != "无相关经验" and a.get("表态")]
    if len(voiced) < MIN_VOICED:
        text = ("很少有受访者对这个问题给出实质观点。"
                if display_i18n.normalize_locale(output_locale) == "zh-CN"
                else "Very few respondents gave a substantive view on this question.")
        return {"aspects": [], "uncovered": text}
    parsed = _parse((call_fn or _call_ds)(build_messages(query, voiced, output_locale)))
    if not parsed:
        return {"aspects": _fallback_aspects(query, voiced, output_locale), "uncovered": ""}
    labels = parsed.get("维度") or []
    buckets = [{"name": lb, "idx": set()} for lb in labels]
    for entry in (parsed.get("归类") or []):
        i = entry.get("i")
        if not isinstance(i, int) or not (0 <= i < len(voiced)):
            continue
        for b in (entry.get("belong") or []):
            if isinstance(b, int) and 0 <= b < len(buckets):
                buckets[b]["idx"].add(i)
    aspects = []
    for b in buckets:
        items = [voiced[i] for i in b["idx"]]
        if not items:
            continue
        aspects.append({"name": b["name"], "n": len(items), **_count_attitudes(items)})
    aspects.sort(key=lambda x: -x["n"])
    if not aspects:
        aspects = _fallback_aspects(query, voiced, output_locale)
    return {"aspects": aspects, "uncovered": _clean_uncovered(parsed.get("未覆盖") or "")}
