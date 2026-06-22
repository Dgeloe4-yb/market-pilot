# -*- coding: utf-8 -*-
"""
治理看板（动作0 去噪结果）—— 给人肉眼审用，不是给机器看。
实时读 gov_comments 表，列出：保留/删除、命中规则、带情绪、裸城市等。
被 serve.py 的 /gov 路由调用，也可单独 python gov_view.py 导出静态页。
配色沿用主看板：浅色 + 数字蓝 #0066FF，系统字体，不联网。
"""
import os, json, sqlite3
import html as _h

def esc(x): return _h.escape(str(x if x is not None else ""))

def load(topic="tesla"):
    base = os.path.join(os.path.dirname(__file__), "data", topic)
    db = sqlite3.connect(os.path.join(base, f"{topic}.db"))
    has = db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='gov_comments'").fetchone()
    if not has:
        db.close()
        return None, None
    rows = list(db.execute(
        "SELECT comment_id,note_id,commenter_id,commenter_nick,text,likes,"
        "status,drop_reason,matched_rule,has_sentiment FROM gov_comments"))
    db.close()
    cols = ["comment_id","note_id","commenter_id","nick","text","likes",
            "status","reason","rule","sentiment"]
    return [dict(zip(cols, r)) for r in rows], base

def render(topic="tesla", live=False):
    rows, base = load(topic)
    if rows is None:
        return "<body style='font-family:sans-serif;padding:40px'><h2>还没跑动作0</h2>" \
               "<p>先执行 <code>python gov0_denoise.py %s</code></p></body>" % topic

    total = len(rows)
    kept = sum(1 for r in rows if r["status"] == "kept")
    dropped = total - kept
    sent = sum(1 for r in rows if r["sentiment"] == 1)
    by_reason = {}
    for r in rows:
        if r["status"] == "dropped":
            by_reason[r["reason"]] = by_reason.get(r["reason"], 0) + 1
    # 被删光评论的用户
    u_total, u_kept = {}, {}
    for r in rows:
        u_total[r["commenter_id"]] = u_total.get(r["commenter_id"], 0) + 1
        if r["status"] == "kept":
            u_kept[r["commenter_id"]] = u_kept.get(r["commenter_id"], 0) + 1
    users = len(u_total)
    wiped = sum(1 for u in u_total if u_kept.get(u, 0) == 0)

    # 表格行：dropped 置灰、删除线；sentiment 打标；按 status(删的排前面便于审) + 字符数
    rows_sorted = sorted(rows, key=lambda r: (r["status"] == "kept", len(r["text"])))
    trs = ""
    for r in rows_sorted:
        cls = "drop" if r["status"] == "dropped" else "keep"
        badge = ('<span class="b-drop">删·%s</span>' % esc(r["reason"])) if r["status"] == "dropped" \
                else '<span class="b-keep">留</span>'
        trs += f"""<tr class="{cls}" data-s="{r['status']}" data-search="{esc(r['text'].lower())}">
          <td class="st">{badge}</td>
          <td class="lk">♥{esc(r['likes'])}</td>
          <td class="tx">{esc(r['text']) or '<i class=muted>（空）</i>'}</td>
          <td class="who muted">{esc(r['nick'])}</td>
          <td class="ru muted">{esc(r['rule'])}</td>
        </tr>"""

    reason_str = " · ".join(f"{k} {v}" for k, v in by_reason.items()) or "无"
    poll = ""
    if live:
        poll = ("<script>setInterval(function(){fetch('/gov_count').then(r=>r.text())"
                ".then(function(n){if(n.trim()!=='%d')location.reload();}).catch(function(){});},3000);</script>") % total

    return TEMPLATE.replace("{{REFRESH}}", poll) \
        .replace("{{TOTAL}}", str(total)).replace("{{KEPT}}", str(kept)) \
        .replace("{{DROP}}", str(dropped)).replace("{{SENT}}", str(sent)) \
        .replace("{{USERS}}", str(users)).replace("{{WIPED}}", str(wiped)) \
        .replace("{{REASON}}", esc(reason_str)).replace("{{ROWS}}", trs)

TEMPLATE = """<!doctype html><html lang="zh"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Market Pilot · 治理看板 · 动作0 去噪</title>{{REFRESH}}
<style>
  :root{--blue:#0066FF;--ink:#0f1729;--muted:#64748b;--line:#e6ebf2;--bg:#f7f9fc;--card:#fff;
    --red:#e0245e;--green:#0a9d6e}
  *{box-sizing:border-box}
  body{margin:0;background:var(--bg);color:var(--ink);
    font-family:-apple-system,"Segoe UI","Microsoft YaHei",system-ui,sans-serif;line-height:1.55}
  .top{position:sticky;top:0;background:rgba(247,249,252,.86);backdrop-filter:blur(8px);
    border-bottom:1px solid var(--line);padding:14px 24px;display:flex;align-items:center;gap:14px;z-index:5}
  .top .dot{width:8px;height:8px;border-radius:50%;background:var(--blue)}
  .top h1{font-size:16px;margin:0;font-weight:700}
  .top a{margin-left:auto;font-size:13px;color:var(--blue);text-decoration:none}
  .wrap{max-width:920px;margin:22px auto;padding:0 20px}
  .kpis{display:flex;gap:12px;flex-wrap:wrap;margin-bottom:8px}
  .kpi{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:12px 16px;flex:1;min-width:120px}
  .kpi .n{font-size:24px;font-weight:800}
  .kpi .l{font-size:12px;color:var(--muted);margin-top:2px}
  .kpi.k .n{color:var(--green)} .kpi.d .n{color:var(--red)} .kpi.s .n{color:var(--blue)}
  .note{font-size:12.5px;color:var(--muted);margin:6px 2px 16px}
  .bar{display:flex;align-items:center;gap:12px;margin:6px 0 16px}
  .bar input{width:240px;padding:8px 12px;border:1px solid var(--line);border-radius:9px;font-size:13px;outline:none;background:#fff}
  .bar input:focus{border-color:var(--blue)}
  .bar button{padding:7px 12px;border:1px solid var(--line);background:#fff;border-radius:9px;cursor:pointer;font-size:13px;color:var(--muted)}
  .bar button.on{border-color:var(--blue);color:var(--blue);font-weight:600}
  table{width:100%;border-collapse:collapse;background:var(--card);border:1px solid var(--line);border-radius:12px;overflow:hidden;font-size:13px}
  td{border-top:1px solid var(--line);padding:9px 10px;vertical-align:top}
  tr:first-child td{border-top:none}
  tr.drop{background:#fff7f9} tr.drop .tx{text-decoration:line-through;color:#94a3b8}
  .st{width:90px} .lk{width:54px;color:var(--red);white-space:nowrap} .who{width:140px} .ru{width:120px;font-size:11.5px}
  .tx{color:#1f2937} .muted{color:var(--muted)}
  .b-keep{font-size:11px;color:var(--green);background:#e7f7f0;border:1px solid #bfe9d8;padding:1px 7px;border-radius:999px}
  .b-sent{font-size:11px;color:var(--blue);background:#eaf1ff;border:1px solid #d6e4ff;padding:1px 7px;border-radius:999px}
  .b-drop{font-size:11px;color:var(--red);background:#fde8ee;border:1px solid #f7c6d5;padding:1px 7px;border-radius:999px}
</style></head><body>
<div class="top"><span class="dot"></span><h1>治理看板 · 动作0 去噪</h1></div>
<div class="wrap">
  <div class="kpis">
    <div class="kpi"><div class="n">{{TOTAL}}</div><div class="l">评论总数</div></div>
    <div class="kpi k"><div class="n">{{KEPT}}</div><div class="l">保留 kept</div></div>
    <div class="kpi d"><div class="n">{{DROP}}</div><div class="l">删除 dropped</div></div>
    <div class="kpi"><div class="n">{{USERS}}</div><div class="l">涉及用户</div></div>
    <div class="kpi"><div class="n">{{WIPED}}</div><div class="l">评论被删光</div></div>
  </div>
  <div class="note">删除原因分布：{{REASON}} ｜ 逻辑删除（打标记不物理删，原文照留，notes 原表未动）。被删光评论的用户退回"只有 profile 无评论证据"。</div>
  <div class="bar">
    <input id="q" placeholder="搜评论内容…" oninput="filt()">
    <button class="on" data-f="all" onclick="setf(this)">全部</button>
    <button data-f="dropped" onclick="setf(this)">只看删除</button>
    <button data-f="kept" onclick="setf(this)">只看保留</button>
  </div>
  <table><tbody id="tb">{{ROWS}}</tbody></table>
</div>
<script>
var F="all";
function apply(){var q=document.getElementById('q').value.toLowerCase();
  document.querySelectorAll('#tb tr').forEach(function(t){
    var okF=(F==='all')||(t.dataset.s===F);
    var okQ=t.dataset.search.includes(q);
    t.style.display=(okF&&okQ)?'':'none';});}
function filt(){apply();}
function setf(b){F=b.dataset.f;document.querySelectorAll('.bar button').forEach(x=>x.classList.remove('on'));
  b.classList.add('on');apply();}
</script>
</body></html>"""

if __name__ == "__main__":
    import sys, webbrowser
    topic = sys.argv[1] if len(sys.argv) > 1 else "tesla"
    out = os.path.join(os.path.dirname(__file__), "data", topic, "gov_view.html")
    open(out, "w", encoding="utf-8").write(render(topic))
    print("生成 ->", out)
    webbrowser.open("file://" + os.path.abspath(out))
