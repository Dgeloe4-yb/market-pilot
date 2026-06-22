# -*- coding: utf-8 -*-
"""
动作3 · 虚拟用户底座看板（/gov_agents）—— 逐人核验 205 个 agent 的真实性。
读 gov_agents 表。配色沿用主看板：浅色 + 数字蓝 #0066FF。
顶部 KPI 顺手亮出"宏观骨架"（关注点/决策阶段分布）= Phase③ 聚合的预览。
被 serve.py 的 /gov_agents 路由调用，也可单独导出。
"""
import os, json, sqlite3
import html as _h
from collections import Counter

def esc(x): return _h.escape(str(x if x is not None else ""))

INF_ORDER = ["年龄", "人生阶段", "职业", "决策阶段", "核心关注点", "具体意图", "潜在需求"]

def conf_badge(c):
    c = (c or "").lower()
    cls = {"high": "c-hi", "mid": "c-mid", "low": "c-lo"}.get(c, "c-na")
    return f'<span class="cb {cls}">{esc(c or "NA")}</span>'

def load(topic="tesla"):
    base = os.path.join(os.path.dirname(__file__), "data", topic)
    db = sqlite3.connect(os.path.join(base, f"{topic}.db"))
    has = db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='gov_agents'").fetchone()
    if not has:
        db.close(); return None
    rows = list(db.execute(
        "SELECT user_id,role,nickname,gender,ip,account,richness,is_practitioner,"
        "occupation,focus_points,decision_stage,stance_signals,grounding FROM gov_agents"))
    db.close()
    cols = ["uid","role","nick","gender","ip","account","r","prac",
            "occ","focus","dstage","stance","grounding"]
    return [dict(zip(cols, x)) for x in rows]

def sig_row(label, cell):
    """渲染一条 stance signal：值[置信] + 证据小字。"""
    val = cell.get("值")
    if isinstance(val, list):
        val = "、".join(val) if val else None
    if val in (None, "", "NA"):
        return ""
    ev = cell.get("证据")
    ev_html = f'<div class="ev">{esc(ev)}</div>' if ev else ""
    return (f'<tr><td class="ak">{esc(label)}</td>'
            f'<td><b>{esc(val)}</b> {conf_badge(cell.get("置信度"))}{ev_html}</td></tr>')

def render(topic="tesla", live=False):
    rows = load(topic)
    if rows is None:
        return ("<body style='font-family:sans-serif;padding:40px'><h2>还没建底座</h2>"
                "<p>先执行 <code>python gov3_personas.py</code></p></body>")

    n = len(rows)
    rich = sum(1 for r in rows if r["r"] >= 4)
    thin = n - rich
    prac = sum(1 for r in rows if r["prac"])
    fc = Counter()
    for r in rows:
        for x in json.loads(r["focus"] or "[]"):
            fc[x] += 1
    ds = Counter(r["dstage"] for r in rows if r["dstage"])

    top_focus = "".join(
        f'<span class="chip">{esc(k)} <b>{v}</b></span>' for k, v in fc.most_common(8))
    top_ds = "".join(
        f'<span class="chip ds">{esc(k)} <b>{v}</b></span>' for k, v in ds.most_common(6))

    # 卡片：富(>=4) 在前，组内从业者优先、再按饱满度
    rows.sort(key=lambda r: (-(r["r"] >= 4), -r["prac"], -r["r"], r["nick"]))
    cards = ""
    for r in rows:
        stance = json.loads(r["stance"] or "{}")
        sig_html = "".join(sig_row(k, stance[k]) for k in INF_ORDER if k in stance)
        prac_badge = '<span class="tag prac">从业者</span>' if r["prac"] else ""
        rl = "rrich" if r["r"] >= 4 else "rthin"
        focus = json.loads(r["focus"] or "[]")
        chips = "".join(f'<span class="fchip">{esc(x)}</span>' for x in focus)
        dstage = f'<span class="fchip ds">{esc(r["dstage"])}</span>' if r["dstage"] else ""
        ground = (f'<details class="inp"><summary>查看真实原话（证据来源）</summary>'
                  f'<pre>{esc(r["grounding"])}</pre></details>') if r["grounding"] else ""
        head = (f'<div class="ph"><span class="rb {rl}">信号{r["r"]}/7</span>'
                f'{prac_badge}<b>{esc(r["nick"])}</b>'
                f'<span class="muted"> · {esc(r["role"])} · '
                f'{esc(r["gender"])}/{esc(r["ip"])}/{esc(r["account"])}</span></div>')
        meta = f'<div class="chips">{chips}{dstage}</div>' if (focus or r["dstage"]) else ""
        tbl = f'<table class="sig">{sig_html}</table>' if sig_html else ""
        cards += f'<article class="card">{head}{meta}{tbl}{ground}</article>'

    poll = ""  # 底座是静态的，建一次就定，无需轮询
    return (TEMPLATE.replace("{{REFRESH}}", poll)
            .replace("{{N}}", str(n)).replace("{{RICH}}", str(rich))
            .replace("{{THIN}}", str(thin)).replace("{{PRAC}}", str(prac))
            .replace("{{TOPFOCUS}}", top_focus).replace("{{TOPDS}}", top_ds)
            .replace("{{CARDS}}", cards))

TEMPLATE = """<!doctype html><html lang="zh"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Market Pilot · 虚拟用户底座</title>{{REFRESH}}
<style>
  :root{--blue:#0066FF;--ink:#0f1729;--muted:#64748b;--line:#e6ebf2;--bg:#f7f9fc;--card:#fff;
    --hi:#0066FF;--mid:#c77700;--lo:#94a3b8;--green:#0a9d6e}
  *{box-sizing:border-box}
  body{margin:0;background:var(--bg);color:var(--ink);
    font-family:-apple-system,"Segoe UI","Microsoft YaHei",system-ui,sans-serif;line-height:1.5}
  .top{position:sticky;top:0;background:rgba(247,249,252,.9);backdrop-filter:blur(8px);
    border-bottom:1px solid var(--line);padding:13px 24px;display:flex;align-items:center;gap:14px;z-index:5}
  .top .dot{width:8px;height:8px;border-radius:50%;background:var(--blue)}
  .top h1{font-size:16px;margin:0;font-weight:700}
  .top a{margin-left:auto;font-size:13px;color:var(--blue);text-decoration:none}
  .top a+a{margin-left:14px}
  .wrap{max-width:1180px;margin:20px auto;padding:0 20px}
  .kpis{display:flex;gap:10px;flex-wrap:wrap;margin-bottom:14px}
  .kpi{background:var(--card);border:1px solid var(--line);border-radius:11px;padding:10px 14px;min-width:104px}
  .kpi .n{font-size:20px;font-weight:800}
  .kpi .l{font-size:11.5px;color:var(--muted);margin-top:2px;line-height:1.35}
  .macro{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:12px 14px;margin-bottom:14px}
  .macro h3{font-size:12.5px;margin:0 0 8px;color:#334155;font-weight:700}
  .macro h3+.row{margin-bottom:10px}
  .row{display:flex;gap:7px;flex-wrap:wrap}
  .chip{font-size:12px;background:#eef4ff;color:#0b3aa3;border:1px solid #d6e4ff;border-radius:999px;padding:2px 10px}
  .chip.ds{background:#f0fdf8;color:#0a7a57;border-color:#cdeede}
  .chip b{font-weight:800}
  .note{font-size:12.5px;color:var(--muted);margin:0 2px 16px}
  .card{background:var(--card);border:1px solid var(--line);border-radius:13px;padding:13px 15px;margin-bottom:12px}
  .ph{display:flex;align-items:center;gap:9px;flex-wrap:wrap}
  .ph b{font-size:15px}
  .muted{color:var(--muted)}
  .rb{font-size:11px;padding:1px 9px;border-radius:999px;font-weight:700;color:#fff}
  .rrich{background:#0066FF}.rthin{background:#94a3b8}
  .tag{font-size:11px;padding:1px 9px;border-radius:999px;font-weight:700;color:#fff}
  .prac{background:#0a9d6e}
  .chips{display:flex;gap:6px;flex-wrap:wrap;margin:8px 0 2px}
  .fchip{font-size:11.5px;background:#f1f5fb;color:#334155;border:1px solid var(--line);border-radius:7px;padding:1px 8px}
  .fchip.ds{background:#fff7ed;color:#9a5b00;border-color:#fde6c8}
  table.sig{width:100%;border-collapse:collapse;font-size:12.5px;table-layout:fixed;margin-top:9px}
  table.sig td{border:1px solid var(--line);padding:6px 8px;vertical-align:top;word-break:break-word}
  .ak{width:78px;background:#f7f9fc;font-weight:600;color:#334155}
  td b{color:var(--ink)}
  .ev{color:var(--muted);font-size:11px;margin-top:3px;line-height:1.35}
  .cb{font-size:10px;padding:0 6px;border-radius:999px;font-weight:700;vertical-align:middle}
  .c-hi{color:#fff;background:var(--hi)}.c-mid{color:#fff;background:var(--mid)}
  .c-lo{color:#fff;background:var(--lo)}.c-na{color:var(--muted);background:#eef2f7}
  .inp{margin-top:9px}
  .inp summary{cursor:pointer;font-size:12px;color:var(--blue);user-select:none}
  .inp pre{white-space:pre-wrap;font-size:12px;background:#f7f9fc;border:1px solid var(--line);
    border-radius:8px;padding:10px;margin:6px 0;max-height:260px;overflow:auto;color:#334155}
</style></head><body>
<div class="top"><span class="dot"></span><h1>动作3 · 虚拟用户底座（205 可用 agent）</h1></div>
<div class="wrap">
  <div class="kpis">
    <div class="kpi"><div class="n">{{N}}</div><div class="l">可用虚拟用户<br>(信号≥1)</div></div>
    <div class="kpi"><div class="n">{{RICH}}</div><div class="l">富(≥4信号)<br>好 agent</div></div>
    <div class="kpi"><div class="n">{{THIN}}</div><div class="l">薄(1-3信号)<br>基础 agent</div></div>
    <div class="kpi"><div class="n">{{PRAC}}</div><div class="l">从业者<br>(销售/员工)</div></div>
    <div class="kpi"><div class="n">88</div><div class="l">空画像<br>已硬排除</div></div>
  </div>
  <div class="macro">
    <h3>宏观骨架 · 核心关注点分布（Phase③ 聚合预览）</h3>
    <div class="row">{{TOPFOCUS}}</div>
    <h3>决策阶段分布</h3>
    <div class="row">{{TOPDS}}</div>
  </div>
  <div class="note">这 205 个就是回答 query 时的全部"真实虚拟用户"。88 个零信号空画像已被物理排除——
    它们没有可回链的真实原话，留着只会编。每个 agent 的每条推断都带【证据=真实原话】，点开"真实原话"可回溯。</div>
  {{CARDS}}
</div>
</body></html>"""

if __name__ == "__main__":
    import sys, webbrowser
    topic = sys.argv[1] if len(sys.argv) > 1 else "tesla"
    out = os.path.join(os.path.dirname(__file__), "data", topic, "gov_agents_view.html")
    open(out, "w", encoding="utf-8").write(render(topic))
    print("生成 ->", out)
    webbrowser.open("file://" + os.path.abspath(out))
