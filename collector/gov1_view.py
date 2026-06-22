# -*- coding: utf-8 -*-
"""
动作1 抽取对比看板（/gov1）—— 同一个人 × 四配置 并排，给人肉眼判质量。
读 gov_profiles 表。配色沿用主看板：浅色 + 数字蓝 #0066FF。
被 serve.py 的 /gov1 路由调用，也可单独导出。
"""
import os, json, sqlite3
import html as _h

def esc(x): return _h.escape(str(x if x is not None else ""))

CONFIG_ORDER = ["flash_nothink", "flash_think", "pro_nothink", "pro_think"]
CONFIG_LABEL = {"flash_nothink": "flash·非思考", "flash_think": "flash·思考",
                "pro_nothink": "pro·非思考", "pro_think": "pro·思考"}
PRICE = {"deepseek-v4-flash": (0.14, 0.28), "deepseek-v4-pro": (0.435, 0.87)}
ATTRS = ["年龄", "人生阶段", "职业", "决策阶段", "核心关注点", "具体意图", "潜在需求"]
TAG_ORDER = {"富作者": 0, "中评论者": 1, "裸词评论者": 2, "全量": 3}

def load(topic="tesla"):
    base = os.path.join(os.path.dirname(__file__), "data", topic)
    db = sqlite3.connect(os.path.join(base, f"{topic}.db"))
    has = db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='gov_profiles'").fetchone()
    if not has:
        db.close(); return None
    rows = list(db.execute(
        "SELECT user_id,config,sample_tag,role,nickname,input_text,profile_json,"
        "reasoning,model,thinking,ok,err,in_tok,out_tok FROM gov_profiles"))
    db.close()
    cols = ["user_id","config","tag","role","nick","input","pjson","reasoning",
            "model","thinking","ok","err","itok","otok"]
    return [dict(zip(cols, r)) for r in rows]

def conf_badge(c):
    c = (c or "").lower()
    cls = {"high": "c-hi", "mid": "c-mid", "low": "c-lo"}.get(c, "c-na")
    return f'<span class="cb {cls}">{esc(c or "NA")}</span>'

def cell(prof, attr):
    """渲染一个属性在某配置下的单元格：值[置信度] + 证据小字。"""
    if not prof:
        return '<td class="na">解析失败</td>'
    inf = prof.get("推断层", {}).get(attr, {})
    val = inf.get("值"); conf = inf.get("置信度"); ev = inf.get("证据")
    if isinstance(val, list):
        val = "、".join(val) if val else None
    if val in (None, "", "NA") or conf in (None, "", "NA"):
        return '<td class="na">NA</td>'
    ev_html = f'<div class="ev">{esc(ev)}</div>' if ev else ""
    return f'<td><b>{esc(val)}</b> {conf_badge(conf)}{ev_html}</td>'

def render(topic="tesla", live=False):
    rows = load(topic)
    if rows is None:
        return "<body style='font-family:sans-serif;padding:40px'><h2>还没跑动作1</h2>" \
               "<p>先执行 <code>python gov1_extract.py</code></p></body>"

    # 列自适应：只显示库里实际存在的配置（测试=4列对比；全量=单列画像）
    present = set(r["config"] for r in rows)
    cfg_order = [c for c in CONFIG_ORDER if c in present]
    single = len(cfg_order) == 1

    # 成本结算 + 全量外推
    n_people = len(set(r["user_id"] for r in rows))
    cost = {}
    for r in rows:
        pin, pout = PRICE.get(r["model"], (0, 0))
        usd = r["itok"]/1e6*pin + r["otok"]/1e6*pout
        cost.setdefault(r["config"], [0, 0, 0.0])
        cost[r["config"]][0] += r["itok"]; cost[r["config"]][1] += r["otok"]; cost[r["config"]][2] += usd
    kpi_cost = ""
    for cfg in cfg_order:
        if cfg in cost:
            c = cost[cfg]
            extra = "" if n_people >= 293 else f"<br>全量约¥{c[2]/n_people*293*7.2:.1f}"
            kpi_cost += (f'<div class="kpi"><div class="n">¥{c[2]*7.2:.2f}</div>'
                         f'<div class="l">{CONFIG_LABEL[cfg]}{extra}</div></div>')

    # 按人分组（一人一卡，四配置并排）
    by_user = {}
    for r in rows:
        by_user.setdefault(r["user_id"], []).append(r)
    order = sorted(by_user.values(),
                   key=lambda rs: (TAG_ORDER.get(rs[0]["tag"], 9), rs[0]["nick"]))

    cards = ""
    for rs in order:
        cfgmap = {r["config"]: r for r in rs}
        any_r = rs[0]
        # 基础层（四配置应一致，取第一个有的）
        base = {}
        for r in rs:
            if r["pjson"]:
                base = json.loads(r["pjson"]).get("基础层", {}); break
        tag = any_r["tag"]
        head = (f'<div class="ph"><span class="tag t{TAG_ORDER.get(tag,9)}">{esc(tag)}</span>'
                f'<b>{esc(any_r["nick"])}</b><span class="muted"> · {esc(any_r["role"])} · '
                f'{esc(base.get("性别","?"))}/{esc(base.get("IP属地","?"))}/{esc(base.get("账号类型","?"))}</span></div>')

        # 输入料（折叠）
        inp = f'<details class="inp"><summary>查看喂给模型的输入料</summary><pre>{esc(any_r["input"])}</pre></details>'

        # 表头（只列实际存在的配置）
        ths = "".join(f'<th>{CONFIG_LABEL[c]}</th>' for c in cfg_order)
        # 属性行
        trs = ""
        for attr in ATTRS:
            tds = "".join(cell(json.loads(cfgmap[c]["pjson"]) if cfgmap.get(c) and cfgmap[c]["pjson"] else None, attr)
                          for c in cfg_order)
            trs += f'<tr><td class="ak">{attr}</td>{tds}</tr>'
        # 推理行
        rea = ""
        for c in cfg_order:
            r = cfgmap.get(c)
            txt = (json.loads(r["pjson"]).get("推理","") if (r and r["pjson"]) else "")
            rea += f'<td class="rea">{esc(txt)}</td>'
        trs += f'<tr><td class="ak">推理</td>{rea}</tr>'
        # token 行
        tok = ""
        for c in cfg_order:
            r = cfgmap.get(c)
            tok += f'<td class="muted tk">in{r["itok"]}/out{r["otok"]}</td>' if r else "<td>-</td>"
        trs += f'<tr><td class="ak muted">tokens</td>{tok}</tr>'

        cards += (f'<article class="card">{head}{inp}'
                  f'<table class="cmp"><tr><th class="ak">属性</th>{ths}</tr>{trs}</table></article>')

    if single:
        note = ('全量画像（单配置 flash·思考）。置信度色：<span class="cb c-hi">high</span> 强证据 · '
                '<span class="cb c-mid">mid</span> 间接 · <span class="cb c-lo">low</span> 弱 · '
                '<span class="cb c-na">NA</span> 没证据。满屏 NA 是诚实——稀薄的人本就推不出，不编。')
    else:
        note = ('同一个人多配置并排。置信度色：<span class="cb c-hi">high</span> 强证据 · '
                '<span class="cb c-mid">mid</span> 间接 · <span class="cb c-lo">low</span> 弱 · '
                '<span class="cb c-na">NA</span> 没证据。重点看：① 裸词的人是否都敢判NA ② 富信息证据准不准 ③ 配置差异。')

    poll = ""
    if live:
        poll = ("<script>setInterval(function(){fetch('/gov1_count').then(r=>r.text())"
                ".then(function(n){if(n.trim()!=='%d')location.reload();}).catch(function(){});},4000);</script>") % len(rows)

    return TEMPLATE.replace("{{REFRESH}}", poll).replace("{{NP}}", str(n_people))\
        .replace("{{KPICOST}}", kpi_cost).replace("{{NOTE}}", note).replace("{{CARDS}}", cards)

TEMPLATE = """<!doctype html><html lang="zh"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Market Pilot · 动作1 抽取对比</title>{{REFRESH}}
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
  .wrap{max-width:1180px;margin:20px auto;padding:0 20px}
  .kpis{display:flex;gap:10px;flex-wrap:wrap;margin-bottom:18px}
  .kpi{background:var(--card);border:1px solid var(--line);border-radius:11px;padding:10px 14px;min-width:120px}
  .kpi .n{font-size:20px;font-weight:800}
  .kpi .l{font-size:11.5px;color:var(--muted);margin-top:2px;line-height:1.35}
  .note{font-size:12.5px;color:var(--muted);margin:-8px 2px 16px}
  .card{background:var(--card);border:1px solid var(--line);border-radius:13px;padding:14px 16px;margin-bottom:16px}
  .ph{display:flex;align-items:center;gap:9px;margin-bottom:8px;flex-wrap:wrap}
  .ph b{font-size:15px}
  .tag{font-size:11px;padding:1px 9px;border-radius:999px;font-weight:700;color:#fff}
  .t0{background:#0066FF}.t1{background:#0a9d6e}.t2{background:#94a3b8}.t3{background:#64748b}
  .muted{color:var(--muted)}
  .inp{margin:4px 0 10px}
  .inp summary{cursor:pointer;font-size:12px;color:var(--blue);user-select:none}
  .inp pre{white-space:pre-wrap;font-size:12px;background:#f7f9fc;border:1px solid var(--line);
    border-radius:8px;padding:10px;margin:6px 0;max-height:260px;overflow:auto;color:#334155}
  table.cmp{width:100%;border-collapse:collapse;font-size:12.5px;table-layout:fixed}
  table.cmp th,table.cmp td{border:1px solid var(--line);padding:7px 8px;vertical-align:top;word-break:break-word}
  table.cmp th{background:#f1f5fb;font-weight:700;font-size:12px}
  .ak{width:74px;background:#f7f9fc;font-weight:600;color:#334155}
  td.na{color:#b6c0cc;text-align:center}
  td b{color:var(--ink)}
  .ev{color:var(--muted);font-size:11px;margin-top:3px;line-height:1.35}
  .cb{font-size:10px;padding:0 6px;border-radius:999px;font-weight:700;vertical-align:middle}
  .c-hi{color:#fff;background:var(--hi)} .c-mid{color:#fff;background:var(--mid)}
  .c-lo{color:#fff;background:var(--lo)} .c-na{color:var(--muted);background:#eef2f7}
  .rea{font-size:11.5px;color:#475569;line-height:1.4}
  .tk{font-size:11px}
</style></head><body>
<div class="top"><span class="dot"></span><h1>动作1 抽取 · 四配置对比</h1></div>
<div class="wrap">
  <div class="kpis">
    <div class="kpi"><div class="n">{{NP}}</div><div class="l">测试人数<br>×4配置</div></div>
    {{KPICOST}}
  </div>
  <div class="note">{{NOTE}}</div>
  {{CARDS}}
</div>
</body></html>"""

if __name__ == "__main__":
    import sys, webbrowser
    topic = sys.argv[1] if len(sys.argv) > 1 else "tesla"
    out = os.path.join(os.path.dirname(__file__), "data", topic, "gov1_view.html")
    open(out, "w", encoding="utf-8").write(render(topic))
    print("生成 ->", out)
    webbrowser.open("file://" + os.path.abspath(out))
