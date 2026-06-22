# -*- coding: utf-8 -*-
"""
动作3 结果预览页（/gov3）—— 把引擎跑出的【脱敏契约】渲染成能看的页面。
读 data/<topic>/gov3_sample.json（gov3_run 跑一次会写这个文件）。
这是"先让你看见"的预览页；最终产品形态是接进 React 工作台（板块一）。
配色沿用：浅色 + 数字蓝 #0066FF。
"""
import os, json
import html as _h

def esc(x): return _h.escape(str(x if x is not None else ""))

def _bar(tally):
    total = sum(tally.values()) or 1
    seg = [("正面", tally.get("正面", 0), "#0a9d6e"), ("中性", tally.get("中性", 0), "#94a3b8"),
           ("负面", tally.get("负面", 0), "#d6455d"), ("无相关经验", tally.get("无相关经验", 0), "#e2e8f0")]
    bars = "".join(f'<span style="width:{v/total*100:.1f}%;background:{c}" title="{k} {v}"></span>'
                   for k, v, c in seg if v)
    legend = "　".join(f'<span class="dot" style="background:{c}"></span>{k} <b>{v}</b>' for k, v, c in seg)
    return f'<div class="bar">{bars}</div><div class="legend">{legend}</div>'

def render(topic="tesla", live=False):
    base = os.path.join(os.path.dirname(__file__), "data", topic)
    fp = os.path.join(base, "gov3_sample.json")
    if not os.path.exists(fp):
        return ("<body style='font-family:sans-serif;padding:40px'><h2>还没有结果</h2>"
                "<p>先跑 <code>python gov3_run.py</code> 生成 gov3_sample.json</p></body>")
    r = json.load(open(fp, encoding="utf-8"))

    if not r.get("in_scope"):
        body = (f'<div class="card reject"><div class="rh">超出范围</div>'
                f'<p>{esc(r.get("message",""))}</p></div>')
        return TEMPLATE.replace("{{QUERY}}", "（域外 query）").replace("{{BODY}}", body)

    p = r["provenance"]
    funnel = (f'{p["corpus"]["notes"]}帖 / {p["corpus"]["comments"]}评'
              f' <span class="ar">→</span> 去噪{p["denoised"]}'
              f' <span class="ar">→</span> 池{p["agent_pool"]}'
              f' <span class="ar">→</span> 相关{p["relevant"]}'
              f' <span class="ar">→</span> 作答{p["answered"]}'
              f' <span class="cov">覆盖 {esc(p["coverage"])}</span>')

    dim = r["dimensions"]
    focus = "".join(f'<span class="chip">{esc(d["name"])} <b>{d["count"]}</b></span>'
                    for d in dim.get("关注点", [])[:8])
    stage = "".join(f'<span class="chip ds">{esc(d["name"])} <b>{d["count"]}</b></span>'
                    for d in dim.get("决策阶段", [])[:6])

    voices = ""
    for v in r.get("voices", []):
        pr = '<span class="tag prac">从业者</span>' if v.get("is_practitioner") else ""
        att = {"正面": "a-pos", "负面": "a-neg", "中性": "a-mid"}.get(v.get("态度"), "a-na")
        fchips = "".join(f'<span class="fchip">{esc(x)}</span>' for x in (v.get("focus_points") or []))
        voices += (
            f'<div class="voice"><div class="vh">'
            f'<span class="att {att}">{esc(v.get("态度"))}</span>{pr}'
            f'<b>{esc(v.get("label"))}</b><span class="mn">{esc(v.get("masked_nick"))}</span>'
            f'<span class="muted"> · {esc(v.get("置信"))}</span></div>'
            f'<div class="say">{esc(v.get("表态"))}</div>'
            f'<div class="ev">证据：{esc(v.get("证据"))}</div>'
            f'<div class="fchips">{fchips}</div></div>')

    allv = ""
    for v in r.get("all_voices", []):
        pr = '<span class="tag prac">从业者</span>' if v.get("is_practitioner") else ""
        att = {"正面": "a-pos", "负面": "a-neg", "中性": "a-mid"}.get(v.get("态度"), "a-na")
        say = f'<div class="say">{esc(v.get("表态"))}</div>' if v.get("表态") else ""
        ev = f'<div class="ev">证据：{esc(v.get("证据"))}</div>' if v.get("证据") else ""
        allv += (f'<div class="voice"><div class="vh">'
                 f'<span class="att {att}">{esc(v.get("态度"))}</span>{pr}'
                 f'<b>{esc(v.get("label"))}</b><span class="mn">{esc(v.get("masked_nick"))}</span>'
                 f'<span class="muted"> · {esc(v.get("置信"))}</span></div>{say}{ev}</div>')
    n_all = len(r.get("all_voices", []))

    note = (f'<div class="pnote">⚠ {esc(r["practitioner_note"])}</div>' if r.get("practitioner_note") else "")
    hon = (f'<div class="hnote">诚实提示：{esc(r["honesty"])}</div>' if r.get("honesty") else "")

    body = f"""
    <div class="prov">{funnel}</div>
    <div class="card">
      <div class="lbl">宏观综述</div>
      <p class="summary">{esc(r["summary"])}</p>
      {note}{hon}
    </div>
    <div class="grid2">
      <div class="card"><div class="lbl">整体倾向</div>{_bar(dim["倾向"])}</div>
      <div class="card"><div class="lbl">核心关注点</div><div class="row">{focus}</div>
        <div class="lbl" style="margin-top:12px">决策阶段</div><div class="row">{stage}</div></div>
    </div>
    <div class="card">
      <div class="lbl">代表性声音（已脱敏）
        <span class="muted">· 已镜像真实倾向分布(正/中/负)，从业者≤2，避免被销售刷屏（给产品页用）</span></div>
      {voices}
    </div>
    <div class="card">
      <div class="lbl">全部 {n_all} 位虚拟用户作答（脱敏 · 我的数据看板全量）
        <span class="muted">· 按 正面→中性→负面→无相关经验 排序</span></div>
      {allv}
    </div>"""
    return TEMPLATE.replace("{{QUERY}}", esc(r.get("query", ""))).replace("{{BODY}}", body)

TEMPLATE = """<!doctype html><html lang="zh"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Market Pilot · 动作3 结果</title>
<style>
  :root{--blue:#0066FF;--ink:#0f1729;--muted:#64748b;--line:#e6ebf2;--bg:#f7f9fc;--card:#fff}
  *{box-sizing:border-box}
  body{margin:0;background:var(--bg);color:var(--ink);
    font-family:-apple-system,"Segoe UI","Microsoft YaHei",system-ui,sans-serif;line-height:1.55}
  .top{position:sticky;top:0;background:rgba(247,249,252,.92);backdrop-filter:blur(8px);
    border-bottom:1px solid var(--line);padding:13px 24px;display:flex;align-items:center;gap:12px;z-index:5}
  .top .dot{width:8px;height:8px;border-radius:50%;background:var(--blue)}
  .top h1{font-size:15px;margin:0;font-weight:700}
  .top .q{font-size:13px;color:var(--muted);margin-left:8px}
  .top a{margin-left:auto;font-size:13px;color:var(--blue);text-decoration:none}
  .wrap{max-width:1080px;margin:18px auto;padding:0 20px}
  .prov{font-size:13px;color:#334155;background:#eef4ff;border:1px solid #d6e4ff;border-radius:10px;
    padding:9px 14px;margin-bottom:14px}
  .prov .ar{color:#9bb6e8;margin:0 2px}
  .prov .cov{margin-left:8px;background:#0a9d6e;color:#fff;border-radius:999px;padding:1px 9px;font-size:11.5px}
  .card{background:var(--card);border:1px solid var(--line);border-radius:13px;padding:15px 17px;margin-bottom:14px}
  .lbl{font-size:12px;font-weight:700;color:#334155;margin-bottom:8px}
  .warn{color:#b06b00;font-weight:600}
  .summary{font-size:15px;line-height:1.7;margin:2px 0 0}
  .pnote{margin-top:10px;font-size:12.5px;color:#9a5b00;background:#fff7ed;border:1px solid #fde6c8;
    border-radius:8px;padding:8px 11px}
  .hnote{margin-top:8px;font-size:12.5px;color:#475569}
  .grid2{display:grid;grid-template-columns:1fr 1fr;gap:14px}
  @media(max-width:760px){.grid2{grid-template-columns:1fr}}
  .bar{display:flex;height:14px;border-radius:7px;overflow:hidden;background:#eef2f7}
  .bar span{display:block;height:100%}
  .legend{margin-top:9px;font-size:12.5px;color:#475569}
  .legend .dot{display:inline-block;width:9px;height:9px;border-radius:50%;margin-right:4px;vertical-align:middle}
  .row{display:flex;gap:7px;flex-wrap:wrap}
  .chip{font-size:12px;background:#eef4ff;color:#0b3aa3;border:1px solid #d6e4ff;border-radius:999px;padding:2px 10px}
  .chip.ds{background:#f0fdf8;color:#0a7a57;border-color:#cdeede}
  .voice{border:1px solid var(--line);border-radius:11px;padding:11px 13px;margin-top:10px}
  .vh{display:flex;align-items:center;gap:8px;flex-wrap:wrap}
  .vh b{font-size:13.5px}
  .mn{font-size:12px;color:#94a3b8;font-family:monospace}
  .att{font-size:11px;font-weight:700;color:#fff;border-radius:999px;padding:1px 9px}
  .a-pos{background:#0a9d6e}.a-neg{background:#d6455d}.a-mid{background:#94a3b8}.a-na{background:#cbd5e1}
  .tag.prac{font-size:11px;font-weight:700;color:#fff;background:#0a9d6e;border-radius:999px;padding:1px 9px}
  .say{font-size:14px;margin:7px 0 5px;color:var(--ink)}
  .ev{font-size:12px;color:var(--muted);line-height:1.5}
  .fchips{margin-top:6px;display:flex;gap:6px;flex-wrap:wrap}
  .fchip{font-size:11px;background:#f1f5fb;color:#334155;border:1px solid var(--line);border-radius:6px;padding:1px 7px}
  .muted{color:var(--muted)}
  .reject .rh{font-weight:700;color:#b06b00;margin-bottom:6px}
</style></head><body>
<div class="top"><span class="dot"></span><h1>动作3 · 研究结果</h1>
  <span class="q">「{{QUERY}}」</span></div>
<div class="wrap">{{BODY}}</div>
</body></html>"""

if __name__ == "__main__":
    import sys
    topic = sys.argv[1] if len(sys.argv) > 1 else "tesla"
    out = os.path.join(os.path.dirname(__file__), "data", topic, "gov3_view.html")
    open(out, "w", encoding="utf-8").write(render(topic))
    print("生成 ->", out)
