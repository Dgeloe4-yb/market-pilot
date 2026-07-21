# -*- coding: utf-8 -*-
"""
聚合器（动作3 · 宏观综述）
==========================
把逐 agent 的态度聚合成宏观结论。模型：flash 思考（综合需推理；且它只基于已聚合的事实，编不起来）。
诚实空结论落地在这里：覆盖不足/多数无经验 → 如实说，绝不硬凑。
"""
import os, json, urllib.error, urllib.request
import mask
import display_i18n

HERE = os.path.dirname(__file__)
DS_URL = "https://api.deepseek.com/chat/completions"
MODEL = "deepseek-v4-flash"
_SENT = ["正面", "负面", "中性", "无相关经验"]


class DeepSeekAPIError(RuntimeError):
    def __init__(self, status_code):
        self.status_code = status_code
        hint = " Check API balance or billing." if status_code == 402 else ""
        super().__init__(f"DeepSeek API request failed (HTTP {status_code}).{hint}")


def tally_sentiment(answers):
    t = {k: 0 for k in _SENT}
    for a in answers:
        s = a.get("态度")
        if s in t:
            t[s] += 1
    return t


def honesty_note(coverage, n_relevant, n_total, n_no_exp):
    """诚实空结论。覆盖不足/多数无经验 → 返回提示语；否则 None。"""
    if coverage == "none":
        return "No one in the sample discussed this specific question."
    if n_relevant and n_no_exp > n_relevant / 2:
        return "Most respondents had no direct experience with this topic, so the conclusion is based on the smaller group with relevant evidence."
    return None


def build_summary_prompt(query, tally, sample_answers, dims):
    voiced = [a for a in sample_answers if a.get("态度") != "无相关经验"]
    lines = []
    for a in voiced[:30]:
        if a.get("表态"):
            lines.append(f'- [{a.get("态度","")}] {a["表态"]} (evidence: {a.get("证据","")})')
    dim_txt = "; ".join(f"{k}: " + ", ".join(f"{n}({c})" for n, c in v[:6]) for k, v in (dims or {}).items())
    sys_p = ("You are a rigorous market research analyst. Only use the statistics and respondent statements provided below. "
             "Do not introduce unsupported facts, numbers, or claims. If many respondents lack direct experience, say so. "
             "Write one restrained English summary under 90 words.")
    user_p = (f"Question: {query}\n\n"
              f"Attitude distribution: positive {tally['正面']} / negative {tally['负面']} / neutral {tally['中性']} / no relevant experience {tally['无相关经验']}\n"
              f"Dimension distribution: {dim_txt}\n\n"
              f"Representative respondent statements:\n" + "\n".join(lines))
    return [{"role": "system", "content": sys_p}, {"role": "user", "content": user_p}]


def _key():
    from ds_key import load_ds_key
    return load_ds_key()


def _call_ds(messages):
    body = {"model": MODEL, "messages": messages, "max_tokens": 600,
            "thinking": {"type": "enabled"}, "reasoning_effort": "high"}
    data = json.dumps(body).encode("utf-8")
    req = urllib.request.Request(DS_URL, data=data, headers={
        "Authorization": f"Bearer {_key()}", "Content-Type": "application/json"})
    for _ in range(2):
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                j = json.loads(r.read().decode("utf-8"))
            return j["choices"][0]["message"].get("content", "").strip()
        except Exception:
            pass
    return ""


REPORT_MODEL = "deepseek-v4-pro"     # 报告生成：pro 非思考（实测最厚 8 维度 + 20s，料足不编；pro思考反而慢且少）
REPORT_THINK = False


def build_report_prompt(query, tally, dims, sample_answers):
    voiced = [a for a in sample_answers if a.get("态度") != "无相关经验"]
    lines = [f'- [{a.get("态度","")}] {a["表态"]} (evidence: {a.get("证据","")})' for a in voiced[:24] if a.get("表态")]
    dim_txt = "; ".join(f"{k}: " + ", ".join(f"{n}({c})" for n, c in v[:8]) for k, v in (dims or {}).items())
    sys_p = ("You are a rigorous market research analyst. Write a structured English research report using only the statistics and respondent statements provided below. "
             "Do not invent unsupported facts, numbers, or claims. If evidence is thin, say so. Recommendations and tensions must be data-backed; otherwise write \"Insufficient evidence\".\n"
             "Make the report useful but restrained: cover the main dimensions, write 2-3 concise sentences per dimension, and include up to 4 representative English source lines per dimension.\n"
             "Return strict JSON only, no markdown. Keep the JSON keys exactly as shown, but write all values in English:\n"
             '{"执行摘要":"2-3 sentence core conclusion in English",'
             '"关键发现":["3-5 most important findings, one sentence each in English"],'
             '"维度深挖":[{"维度":"English dimension name","解读":"2-3 sentence interpretation in English","正负":{"正":0,"负":0,"中":0},"代表原话":["English source line","","",""]}],'
             '"分群解读":[{"群体":"English segment name such as Owners / Wait-and-see / Price-sensitive buyers","n":0,"解读":"English segment interpretation"}],'
             '"共识与争议":{"共识":"English consensus","争议":"English tension"},'
             '"机会与风险":{"机会":["English opportunities"],"风险":["English risks"]},'
             '"建议":["actionable English marketing or product implications"],'
             '"局限":"English honesty boundary about sample size, coverage, or practitioner bias"}')
    user_p = (f"Question: {query}\n\n"
              f"Attitude distribution: positive {tally['正面']} / negative {tally['负面']} / neutral {tally['中性']} / no relevant experience {tally['无相关经验']}\n"
              f"Dimension distribution: {dim_txt}\n\nRepresentative respondent statements:\n" + "\n".join(lines))
    return [{"role": "system", "content": sys_p}, {"role": "user", "content": user_p}]


def parse_report(content):
    if not content:
        return None
    s, e = content.find("{"), content.rfind("}")
    if s < 0 or e < 0:
        return None
    try:
        d = json.loads(content[s:e + 1])
    except Exception:
        return None
    return d if isinstance(d, dict) and "执行摘要" in d else None


def _call_report(messages, model, thinking):
    # 思考模式下 reasoning 也吃 max_tokens，必须给足，否则推理吃光、JSON 内容为空（finish_reason=length）
    body = {"model": model, "messages": messages, "max_tokens": 8000,
            "response_format": {"type": "json_object"}}
    if thinking:
        body["thinking"] = {"type": "enabled"}; body["reasoning_effort"] = "high"
    else:
        body["thinking"] = {"type": "disabled"}; body["temperature"] = 0.3
    data = json.dumps(body).encode("utf-8")
    req = urllib.request.Request(DS_URL, data=data, headers={
        "Authorization": f"Bearer {_key()}", "Content-Type": "application/json"})
    for _ in range(2):
        try:
            with urllib.request.urlopen(req, timeout=180) as r:
                j = json.loads(r.read().decode("utf-8"))
            return j["choices"][0]["message"].get("content", "")
        except urllib.error.HTTPError as exc:
            raise DeepSeekAPIError(exc.code) from exc
        except Exception:
            pass
    return ""


def mask_report(rep):
    """报告输出统一脱敏（防 LLM 把原始敏感数据抄进报告）。维度名等结构字段保留。"""
    if not isinstance(rep, dict):
        return rep
    def m(s):
        if not isinstance(s, str):
            return s
        return display_i18n.user_facing_english(mask.mask_text(s), "Finding reviewed.")
    ca = rep.get("共识与争议") or {}
    mr = rep.get("机会与风险") or {}
    out = {
        "执行摘要": m(rep.get("执行摘要", "")),
        "关键发现": [m(s) for s in (rep.get("关键发现") or [])],
        "维度深挖": [{**d, "维度": m(d.get("维度", "")), "解读": m(d.get("解读", "")), "代表原话": [m(q) for q in (d.get("代表原话") or [])]}
                     for d in (rep.get("维度深挖") or [])],
        "分群解读": [{**g, "群体": m(g.get("群体", "")), "解读": m(g.get("解读", ""))} for g in (rep.get("分群解读") or [])],
        "共识与争议": {"共识": m(ca.get("共识", "")), "争议": m(ca.get("争议", ""))},
        "机会与风险": {"机会": [m(s) for s in (mr.get("机会") or [])], "风险": [m(s) for s in (mr.get("风险") or [])]},
        "建议": [m(s) for s in (rep.get("建议") or [])],
        "局限": m(rep.get("局限", "")),
    }
    return out


def generate_report(query, answers, dims, coverage_info, model=REPORT_MODEL, thinking=REPORT_THINK, call_fn=None):
    """结构化研究报告（A）。report 走 LLM（默认 pro 思考）；倾向/honesty 确定性。"""
    tally = tally_sentiment(answers)
    note = honesty_note(coverage_info.get("coverage"), coverage_info.get("n_relevant", 0),
                        coverage_info.get("n_total", 0), tally["无相关经验"])
    content = (call_fn or (lambda m: _call_report(m, model, thinking)))(build_report_prompt(query, tally, dims, answers))
    report = parse_report(content)
    if not report:                       # 兜底：LLM 坏 JSON 时退回最小报告（不崩）
        report = {"执行摘要": "Report generation failed. Showing statistical fallback only.", "维度深挖": [], "分群解读": [],
                  "共识与争议": {"共识": "", "争议": ""}, "局限": "Report generation failed.", "建议": []}
    return {"report": mask_report(report), "倾向": tally, "honesty": note}


def aggregate(query, answers, dims, coverage_info, call_fn=None):
    """装配宏观结论：综述(LLM) + 倾向(确定性) + 诚实note(确定性)。"""
    tally = tally_sentiment(answers)
    note = honesty_note(coverage_info.get("coverage"), coverage_info.get("n_relevant", 0),
                        coverage_info.get("n_total", 0), tally["无相关经验"])
    summary = (call_fn or _call_ds)(build_summary_prompt(query, tally, answers, dims))
    return {"summary": summary, "倾向": tally, "honesty": note}
