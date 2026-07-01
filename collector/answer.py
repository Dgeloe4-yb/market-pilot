# -*- coding: utf-8 -*-
"""
作答（动作3 · 逐 agent 推态度）
================================
每个相关 agent 基于自己的【真实画像 + 真实原话】，对 query 给出态度。
模型：flash 非思考（角色扮演要克制/自然，越克制越不编——实测）。
命根子三焊点（写进 system prompt）：
  1. 只推演态度/立场（活的），不编造没说过的具体事实（死的）。
  2. 证据必须引用自己真实原话；引不出 → 该结论无依据。
  3. 没相关经验/画像太薄 → 老实说"无相关经验"，绝不硬凑。

注意：作答拿的是【真实未掩码】数据（推理需要真数据）；掩码只作用于最终给用户的展示。
"""
import os, json, urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed

HERE = os.path.dirname(__file__)
DS_URL = "https://api.deepseek.com/chat/completions"
MODEL = "deepseek-v4-flash"


def _key():
    from ds_key import load_ds_key
    return load_ds_key()


PERSONA_SYS = """You are the real REDnote user described below. Answer as this person, using only their profile, stance, and source language.

# Who you are
{card}

# Your real source language. This is the boundary of what you know.
{grounding}

# Rules
1. Infer attitude only from the profile and source language above.
2. Never invent concrete facts that are not present, such as income, family status, ownership history, or budget.
3. The evidence field must be grounded in the source language. Translate or summarize the evidence in natural English for the user-facing output.
3a. Never output Chinese characters in 表态 or 证据. If the source evidence is Chinese, translate its meaning into English.
4. If the profile is too thin or truly unrelated, set 态度 to 无相关经验 and keep the answer brief.
5. Write the 表态 field in natural English, as a concise social-media style opinion. No corporate tone, no AI tone.

# Output strict JSON only. Keep the JSON keys exactly as written.
{{"态度":"正面/负面/中性/无相关经验","表态":"one concise English first-person opinion","证据":"English evidence phrase grounded in the source language, or empty string","置信":"high/mid/low"}}"""


CONTEXTUAL_SYS_SUFFIX = """

# Panel fill mode
match_level=contextual
This user is part of the 200-person panel, but did not directly match this exact query.
Use low-confidence inference from the user's real profile, historical wording, focus points, and decision stage.
Always answer the user's query directly with a plausible concrete opinion in the user's voice.
For contextual panel-fill users, do not say "I have not paid attention", "no relevant experience", "I do not know much", or similar no-interest escape lines.
Do not invent new life facts. The evidence field should summarize the real profile/history basis used for the inference.
Prefer a concrete stance when the profile gives enough signal; use low confidence when the signal is weak.
"""


def _render_card(agent):
    """Render a private profile card for the LLM."""
    L = [f"Nickname: {agent.get('nickname','')}",
         f"Gender: {agent.get('gender','NA')}  Location/IP region: {agent.get('ip','NA')}  Account: {agent.get('account','NA')}"]
    if agent.get("occupation"):
        L.append(f"Occupation: {agent['occupation']}")
    stance = agent.get("stance_signals") or {}
    if isinstance(stance, str):
        stance = json.loads(stance or "{}")
    for k, cell in stance.items():
        v = cell.get("值")
        if isinstance(v, list):
            v = "、".join(v) if v else None
        if v and v != "NA":
            ev = cell.get("证据", "")
            L.append(f"{k}: {v}" + (f" (source evidence: {ev})" if ev else ""))
    return "\n".join(L)


def build_messages(agent, query):
    grounding = agent.get("grounding") or "(none)"
    sys_p = PERSONA_SYS.format(card=_render_card(agent), grounding=grounding[:1200])
    if agent.get("match_level") == "contextual":
        sys_p += CONTEXTUAL_SYS_SUFFIX
    user_p = f"A researcher wants a real consumer perspective. Answer in your own voice, in English: {query}"
    return [{"role": "system", "content": sys_p}, {"role": "user", "content": user_p}]


def parse_answer(content):
    """容错抠 JSON，归一化 4 个字段。失败→None。"""
    if not content:
        return None
    s, e = content.find("{"), content.rfind("}")
    if s < 0 or e < 0:
        return None
    try:
        d = json.loads(content[s:e + 1])
    except Exception:
        return None
    if not isinstance(d, dict) or "态度" not in d:
        return None
    return {"态度": d.get("态度", "无相关经验"), "表态": d.get("表态", ""),
            "证据": d.get("证据", ""), "置信": d.get("置信", "NA")}


def _call_ds(messages):
    body = {"model": MODEL, "messages": messages, "max_tokens": 500,
            "thinking": {"type": "disabled"}, "temperature": 0.6,
            "response_format": {"type": "json_object"}}
    data = json.dumps(body).encode("utf-8")
    req = urllib.request.Request(DS_URL, data=data, headers={
        "Authorization": f"Bearer {_key()}", "Content-Type": "application/json"})
    last = None
    for _ in range(2):
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                j = json.loads(r.read().decode("utf-8"))
            return j["choices"][0]["message"].get("content", "")
        except Exception as ex:
            last = str(ex)[:120]
    return ""


_IDENTITY = ("user_id", "nickname", "gender", "ip", "account", "occupation",
             "is_practitioner", "focus_points", "decision_stage", "richness", "match_level", "persona_id")


def answer_one(agent, query, call_fn=None):
    """单个 agent 作答。call_fn 可注入（测试用）。返回 态度/表态/证据/置信 + 透传身份字段。"""
    content = (call_fn or _call_ds)(build_messages(agent, query))
    parsed = parse_answer(content) or {"态度": "无相关经验", "表态": "", "证据": "", "置信": "NA"}
    out = {k: agent.get(k) for k in _IDENTITY if k in agent}
    out.update(parsed)
    return out


def answer_all(query, agents, max_workers=12, call_fn=None, on_done=None):
    """并行作答（复用动作1 写法：worker 纯函数、主线程收集）。
    on_done(result, done_count, total) 每答完一个回调一次，供前端流式看真实作答。"""
    results = []
    total = len(agents)
    with ThreadPoolExecutor(max_workers=max_workers) as ex:
        futs = [ex.submit(answer_one, a, query, call_fn) for a in agents]
        for fut in as_completed(futs):
            r = fut.result()
            results.append(r)
            if on_done:
                on_done(r, len(results), total)
    return results
