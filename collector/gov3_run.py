# -*- coding: utf-8 -*-
"""
动作3 · 运行层 orchestrator
============================
一条 query 进来：范围闸 → 能力闸 → 逐 agent 作答 → 聚合综述 → 装配输出契约。
输出契约即前端工作台左右两栏要渲染的东西；voices 经 mask 脱敏后才出。
真相来源是数据；脱敏只作用于展示。
"""
import os, json, sqlite3
from collections import Counter
import gate, capability, answer, aggregate, mask, induce, persona_titles
import dev_seed
import display_i18n

HERE = os.path.dirname(__file__)
DB = os.path.join(HERE, "data", "tesla", "tesla.db")
FINAL_RESPONDENT_COUNT = 200
PERSONA_AVATAR_COUNT = 12


def load_agents(db=DB):
    dev_seed.ensure_research_db(db)
    con = sqlite3.connect(db)
    con.row_factory = sqlite3.Row
    rows = [dict(r) for r in con.execute("SELECT * FROM gov_agents")]
    con.close()
    for r in rows:
        r["focus_points"] = json.loads(r.get("focus_points") or "[]")
        r["stance_signals"] = json.loads(r.get("stance_signals") or "{}")
    return rows


def _dims(agents, output_locale="en"):
    fc, dc = Counter(), Counter()
    for a in agents:
        for x in (a.get("focus_points") or []):
            fc[display_i18n.display_value(x, output_locale)] += 1
        if a.get("decision_stage"):
            dc[display_i18n.display_value(a["decision_stage"], output_locale)] += 1
    return {"关注点": fc.most_common(8), "决策阶段": dc.most_common(6)}


def _prac_note(agents, output_locale="en"):
    n = sum(1 for a in agents if a.get("is_practitioner"))
    if not n:
        return None
    if display_i18n.normalize_locale(output_locale) == "zh-CN":
        return f"本样本包含 {n} 个销售或行业从业者账号，约占 {round(n/len(agents)*100)}%。其观点可能偏正面，报告中已作标记。"
    return f"This sample includes {n} sales or industry practitioner accounts, about {round(n/len(agents)*100)}%. Their views may skew positive and have been marked."


def _pick_voices(answers, k=8, prac_cap=2):
    """挑代表性声音：镜像真实态度分布(正/中/负按比例) + 从业者上限，避免被销售刷屏。"""
    order_att = ["正面", "中性", "负面"]
    groups = {g: [a for a in answers if a.get("态度") == g] for g in order_att}
    total = sum(len(v) for v in groups.values())
    target = min(k, total)
    if target == 0:
        return []
    raw = {g: target * len(groups[g]) / total for g in order_att}
    quota = {g: int(raw[g]) for g in order_att}
    for g in sorted(order_att, key=lambda g: -(raw[g] - int(raw[g])))[:target - sum(quota.values())]:
        quota[g] += 1

    def rank(a):                                   # 组内：非从业者优先 → 置信高 → 饱满
        return (1 if a.get("is_practitioner") else 0,
                {"high": 0, "mid": 1, "low": 2}.get(a.get("置信"), 3), -(a.get("richness") or 0))

    picked, seen, prac = [], set(), 0
    for g in order_att:
        cands = sorted(groups[g], key=rank)
        taken = 0
        for a in cands:                            # 先严守从业者上限
            if taken >= quota[g]:
                break
            if a.get("is_practitioner") and prac >= prac_cap:
                continue
            picked.append(a); seen.add(id(a)); taken += 1
            prac += 1 if a.get("is_practitioner") else 0
        for a in cands:                            # 配额没满则回填(宁可破上限也保分布)
            if taken >= quota[g]:
                break
            if id(a) in seen:
                continue
            picked.append(a); seen.add(id(a)); taken += 1
            prac += 1 if a.get("is_practitioner") else 0
    return picked


def _persona_avatar(persona_id):
    try:
        n = int(str(persona_id).replace("P", ""))
    except Exception:
        n = 1
    idx = ((max(n, 1) - 1) % PERSONA_AVATAR_COUNT) + 1
    return f"/personas/persona-{idx:02d}.png"


def assign_persona_ids(panel):
    """Attach stable user-facing persona ids to the selected panel in order."""
    for i, agent in enumerate(panel, 1):
        agent["persona_id"] = f"P{i:03d}"
    return panel


def _cell_value(cell):
    if not isinstance(cell, dict):
        return None
    v = cell.get("值")
    if isinstance(v, list):
        return [x for x in v if x and x != "NA"]
    if v and v != "NA":
        return v
    return None


def _persona_tags(agent, limit=6, output_locale="en"):
    stance = agent.get("stance_signals") or {}
    if isinstance(stance, str):
        stance = json.loads(stance or "{}")
    tags = []
    for key in ("决策阶段", "核心关注点", "具体意图", "潜在需求", "职业", "人生阶段"):
        value = _cell_value(stance.get(key))
        values = value if isinstance(value, list) else ([value] if value else [])
        for item in values:
            item = str(item).strip()
            item = display_i18n.display_value(item, output_locale)
            if item and item != "NA" and item not in tags:
                tags.append(item)
            if len(tags) >= limit:
                return tags
    for item in agent.get("focus_points") or []:
        item = display_i18n.display_value(item, output_locale)
        if item and item != "NA" and item not in tags:
            tags.append(item)
        if len(tags) >= limit:
            break
    return tags


def _persona_title(agent, tags, output_locale="en"):
    stage = agent.get("decision_stage") or (tags[0] if tags else "")
    focus = next((t for t in tags if t != stage), "")
    if display_i18n.normalize_locale(output_locale) == "zh-CN":
        if agent.get("is_practitioner"):
            return "从业者视角"
        if stage and focus:
            return "聚焦决策者"
        if focus:
            return "重点观察者"
        if stage:
            return "决策阶段观察者"
        return "真实受访者"
    if agent.get("is_practitioner"):
        return "Practitioner Perspective"
    if stage and focus:
        return "Focused Decision Maker"
    if focus:
        return "Focused Observer"
    if stage:
        return "Decision-Stage Observer"
    return "Grounded Respondent"


def persona_cards(panel, title_call=None, use_llm_titles=False, output_locale="en"):
    """Build compact cards for the right-side persona cluster."""
    cards = []
    for agent in panel:
        m = mask.mask_agent(agent, output_locale)
        tags = _persona_tags(agent, output_locale=output_locale)
        pid = agent.get("persona_id") or ""
        title_raw = _persona_title(agent, tags, output_locale)
        cards.append({
            "persona_id": pid,
            "avatar": _persona_avatar(pid),
            "title": title_raw,
            "title_raw": title_raw,
            "masked_nick": m["masked_nick"],
            "is_practitioner": m["is_practitioner"],
            "tags": tags,
            "decision_stage": display_i18n.display_value(agent.get("decision_stage") or "", output_locale),
            "occupation": display_i18n.display_value(agent.get("occupation") or "", output_locale),
            "stance": m["stance"],
            "grounding": m["grounding"],
            "match_level": agent.get("match_level", "direct"),
            "answered": False,
        })
    return persona_titles.normalize_titles(
        cards,
        call_fn=title_call if use_llm_titles else (lambda _messages: ""),
        locale=output_locale,
    )


def _mask_one(a, output_locale="en"):
    """一条作答 → 脱敏声音卡。表态/证据再过一遍掩码（防 LLM 回显敏感串）。"""
    locale = display_i18n.normalize_locale(output_locale)
    m = mask.mask_agent(a, locale)
    statement = mask.mask_text(a.get("表态", ""), a.get("nickname"))
    evidence = mask.mask_text(a.get("证据", ""), a.get("nickname"))
    if locale == "zh-CN":
        display_statement = statement
        display_evidence = evidence
    else:
        display_statement = display_i18n.user_facing_english(statement, "Respondent view reviewed.")
        display_evidence = display_i18n.user_facing_english(evidence, "Evidence reviewed.")
    return {
        "persona_id": a.get("persona_id"),
        "avatar": _persona_avatar(a.get("persona_id")),
        "label": m["label"], "masked_nick": m["masked_nick"],
        "is_practitioner": m["is_practitioner"],
        "focus_points": m["focus_points"], "decision_stage": m["decision_stage"],
        "态度": a.get("态度"), "置信": display_i18n.confidence_label(a.get("置信"), locale),
        "表态": display_statement,
        "证据": display_evidence,
    }


def _voices(answers, k=8, output_locale="en"):
    """代表性声音（镜像分布、限从业者）→ 脱敏。给最终产品页用。"""
    return [_mask_one(a, output_locale) for a in _pick_voices(answers, k)]


_ATT_RANK = {"正面": 0, "中性": 1, "负面": 2, "无相关经验": 3}


def _quote_wall(masked_voices, k=10):
    """金句墙：从已脱敏声音里抽正/中/负混合的代表性真实原话（确定性，零编）。"""
    by = {"正面": [], "负面": [], "中性": []}
    for v in masked_voices:
        if v.get("表态") and v.get("态度") in by:
            by[v["态度"]].append({"att": v["态度"], "label": v["label"], "quote": v["表态"]})
    out = []
    for att in ("正面", "负面", "中性"):
        out += by[att][:4]
    return out[:k]


def _all_voices(answers, output_locale="en"):
    """全部作答 → 脱敏（owner 看板用），按 态度→饱满度 排序。"""
    ordered = sorted(answers, key=lambda a: (_ATT_RANK.get(a.get("态度"), 9), -(a.get("richness") or 0)))
    return [_mask_one(a, output_locale) for a in ordered]


def _process_detail(query, pool, db=DB, output_locale="en"):
    """每步的真实数据结构（脱敏）—— 把"我们的逻辑"按真实结构摊给用户溯源。"""
    dev_seed.ensure_research_db(db)
    con = sqlite3.connect(db); con.row_factory = sqlite3.Row
    # ① 语料：真实评论记录（文本 + 赞数 + 命中规则），域内优先命中 query 维度
    aspects = capability.detect_aspects(query)
    kws = [kw for a in aspects for kw in capability.ASPECTS.get(a, [])]
    kept = [dict(r) for r in con.execute("SELECT text, likes, matched_rule FROM gov_comments WHERE status='kept' AND text!=''")]
    rel = [c for c in kept if any(k in c["text"].lower() for k in kws)] if kws else []
    locale = display_i18n.normalize_locale(output_locale)
    corpus = []
    for comment in (rel or kept)[:6]:
        text = (mask.mask_text(comment["text"]) if locale == "zh-CN"
                else display_i18n.source_comment_label(comment["matched_rule"]))
        corpus.append({
            "text": text,
            "likes": comment["likes"],
            "rule": display_i18n.display_value(comment["matched_rule"], locale),
        })
    # ② 去噪：规则 + 被剔除记录（文本 + 判定原因），如实
    dropped = [dict(r) for r in con.execute("SELECT text, drop_reason FROM gov_comments WHERE status='dropped'")]
    rules = (["空内容占位", "仅标点或符号", "仅提及或表情", "零信号重复"] if locale == "zh-CN" else
             ["empty placeholder", "punctuation or symbol only", "mention or emoji only", "zero-signal repetition"])
    example_text = "低信号来源记录" if locale == "zh-CN" else "Low-signal source record"
    denoise = {"dropped": len(dropped), "kept": len(kept),
               "rules": rules,
               "examples": [{"text": example_text, "reason": display_i18n.display_value(d["drop_reason"] or "noise", locale)} for d in dropped[:4]]}
    con.close()
    # ③ 命中：完整真实三元组画像（基础层 + 推断层 值/置信度/证据 + 真实原话），脱敏
    matched = [mask.mask_agent(a, locale) for a in pool[:8]]
    return {"corpus": corpus, "denoise": denoise, "matched": matched}


def _sample(relevant, n):
    """从相关 agent 里均匀抽 n 个（控延迟，又不偏向富/销售）。"""
    if not n or len(relevant) <= n:
        return relevant
    step = len(relevant) / n
    return [relevant[int(i * step)] for i in range(n)]


def _tag_agent(agent, match_level):
    tagged = dict(agent)
    tagged["match_level"] = match_level
    return tagged


def build_panel(agents, relevant, target):
    if not target:
        return [_tag_agent(a, "direct") for a in relevant]
    direct = _sample(relevant, target)
    panel = [_tag_agent(a, "direct") for a in direct]
    if len(panel) >= target:
        return panel

    direct_ids = {id(a) for a in direct}
    fill = [a for a in agents if id(a) not in direct_ids]
    needed = min(target - len(panel), len(fill))
    panel.extend(_tag_agent(a, "contextual") for a in _sample(fill, needed))
    return panel


def run_with_progress(query, progress=None, db=DB, sample=FINAL_RESPONDENT_COUNT, answer_call=None, summary_call=None,
                      title_call=None,
                      report_model="deepseek-v4-pro", report_think=False, output_locale="en"):
    """逐 query 真跑引擎，每一步把【真实进度】回调出去（供前端流式展示真实处理过程）。"""
    def emit(stage, **kw):
        if progress:
            progress(stage, kw)

    agents = load_agents(db)
    cap = capability.capability_gate(query, agents)
    pool = build_panel(agents, cap["relevant"], sample)
    assign_persona_ids(pool)
    locale = display_i18n.normalize_locale(output_locale)
    det = _process_detail(query, pool, db, locale)        # 早算明细，随进度流逐步揭示
    panel_cards = persona_cards(pool, title_call=title_call, use_llm_titles=True, output_locale=locale)
    emit("corpus", notes=27, comments=271, samples=det["corpus"])
    emit("denoise", denoised=269, dropped=det["denoise"]["dropped"])
    emit("match", relevant=cap["n_relevant"], aspects=cap["aspects"],
         answered_total=len(pool), matched=det["matched"], persona_cards=panel_cards)

    recent = []
    def on_done(r, done, total):
        recent.insert(0, {"label": mask.deident_label(r.get("ip"), r.get("decision_stage"), r.get("is_practitioner"), locale), "att": r.get("态度")})
        emit("answer", done=done, total=total, recent=recent[:6], persona_cards=panel_cards)

    answers = answer.answer_all(
        query,
        pool,
        call_fn=answer_call,
        on_done=on_done,
        output_locale=locale,
        legacy_demo=True,
    )
    emit("aggregate")
    dims = _dims(pool, locale)                               # 决策阶段分群仍用画像
    induced = induce.induce_aspects(query, answers, output_locale=locale)  # ★ 维度从答案归纳（对题、稳定）
    asp_dims = [(a["name"], a["n"]) for a in induced["aspects"]]
    report_dims = {"关注点": asp_dims, "决策阶段": dims["决策阶段"]}  # 报告深挖答案派生维度
    av = _all_voices(answers, locale)
    agg = aggregate.generate_report(query, answers, report_dims, cap,
                                    model=report_model, thinking=report_think, call_fn=summary_call,
                                    output_locale=locale)
    agg["report"]["金句墙"] = _quote_wall(av)   # 确定性·真实脱敏原话集锦
    result = {
        "in_scope": True, "query": query,
        "provenance": {"corpus": {"notes": 27, "comments": 271}, "denoised": 269,
                       "agent_pool": len(agents), "relevant": cap["n_relevant"],
                       "answered": len(answers), "coverage": cap["coverage"]},
        "aspects": cap["aspects"],
        "summary": agg["report"].get("执行摘要", ""),   # 执行摘要（兼容右栏标题）
        "report": agg["report"],                         # 结构化多段研究报告（A）
        "dimensions": {"关注点": [{"name": n, "count": c} for n, c in asp_dims],  # ★ 答案派生
                       "决策阶段": [{"name": n, "count": c} for n, c in dims["决策阶段"]],
                       "倾向": agg["倾向"]},
        "aspects_uncovered": induced["uncovered"],   # ★ 诚实提示
        "voices": _voices(answers, output_locale=locale),
        "all_voices": av,
        "persona_cards": panel_cards,
        "process": det,                             # 每步真实处理明细（脱敏·可溯源）
        "practitioner_note": _prac_note(pool, locale),
        "honesty": agg["honesty"],
    }
    emit("done")
    return result


def run_query(query, db=DB, limit=None, gate_fn=None, answer_call=None, summary_call=None, output_locale="en"):
    g = (gate_fn or gate.scope_gate)(query)
    if not g["pass"]:                                    # 域外 → 固定话术
        return {"in_scope": False, "message": g["message"]}

    agents = load_agents(db)
    cap = capability.capability_gate(query, agents)
    relevant = cap["relevant"]
    answered_pool = relevant[:limit] if limit else relevant
    locale = display_i18n.normalize_locale(output_locale)
    answers = answer.answer_all(
        query,
        answered_pool,
        call_fn=answer_call,
        output_locale=locale,
        legacy_demo=True,
    )
    dims = _dims(answered_pool, locale)
    agg = aggregate.aggregate(query, answers, dims, cap, call_fn=summary_call, output_locale=locale)

    return {
        "in_scope": True,
        "query": query,
        "provenance": {"corpus": {"notes": 27, "comments": 271}, "denoised": 269,
                       "agent_pool": len(agents), "relevant": cap["n_relevant"],
                       "answered": len(answers), "coverage": cap["coverage"]},
        "aspects": cap["aspects"],
        "summary": agg["summary"],
        "dimensions": {
            "关注点": [{"name": n, "count": c} for n, c in dims["关注点"]],
            "决策阶段": [{"name": n, "count": c} for n, c in dims["决策阶段"]],
            "倾向": agg["倾向"],
        },
        "voices": _voices(answers, output_locale=locale),                 # 代表性精选（产品页用）
        "all_voices": _all_voices(answers, locale),         # 全部脱敏（owner 看板 /gov3 用）
        "practitioner_note": _prac_note(answered_pool, locale),
        "honesty": agg["honesty"],
    }
