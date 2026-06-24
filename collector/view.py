"""
把 early_test.db 渲染成一个干净的本地网页（viewer.html）——给人看的，不是给机器看的。
用法：  python view.py
然后双击生成的 collector/viewer.html，浏览器打开即可。离线、零依赖、不联网。
"""

import json                                                # 解析 doc 列
import sqlite3                                             # 读库
import html as _h                                          # 转义，防止内容里的 < > 破坏页面
import webbrowser                                          # 生成后自动打开
import os                                                  # 路径

IMG_BASE = "imgs"                                          # 图片目录（存在性检查用，load() 时按 topic 改）


def esc(x):                                                # 安全转义 + None 兜底
    return _h.escape(str(x if x is not None else ""))


def num(n):                                                # 数字好看点：12000 -> 1.2万
    try:
        n = int(n)
    except Exception:
        return esc(n)
    if n >= 10000:
        return f"{n/10000:.1f}万"
    return str(n)


def gender(g):                                             # 性别码 -> 文字（小红书：0未知/1女?/2男? 仅展示）
    return {0: "—", 1: "♀", 2: "♂"}.get(g, "—")


def card(doc):                                             # 把一条 pipeline 渲染成一张卡片
    c = doc.get("content", {})                             # 作品
    a = doc.get("author", {})                              # 作者
    st = c.get("stats", {})                                # 互动
    profs = doc.get("commenter_profiles", {})              # 评论者画像 dict: uid -> profile
    # 兼容两种历史结构：comments 或 comments_sample
    comments = doc.get("comments") or doc.get("comments_sample") or []

    # ----- 评论行（内联评论者画像）-----
    rows = ""
    for i, cm in enumerate(comments, 1):
        uid = cm.get("commenter_id") or cm.get("by_id")    # 评论者 id
        p = profs.get(uid, {}) if isinstance(profs, dict) else {}  # 查到画像就内联
        nick = cm.get("commenter_nick") or cm.get("by") or p.get("nickname") or "—"
        bio = p.get("desc") or ""                          # 评论者简介
        meta = f"{num(p.get('fans'))}粉 · {esc(p.get('ip_location') or '—')} {gender(p.get('gender'))}" if p else "（未取画像）"
        rows += f"""<tr>
          <td class="rk">{i}</td>
          <td class="lk">♥ {num(cm.get('like') or 0)}</td>
          <td class="txt">{esc(cm.get('text') or cm.get('content') or '')}</td>
          <td class="who"><b>{esc(nick)}</b><span>{meta}</span>{('<i>'+esc(bio)+'</i>') if bio else ''}</td>
        </tr>"""

    n_comments = len(comments)
    n_profiles = len(profs) if isinstance(profs, dict) else 0
    total = doc.get("comments_total") or st.get("comments") or "?"

    # ----- 原图缩略图带：本地有就引本地（防签名 URL 过期），否则回退远程 -----
    imgs = c.get("images")
    nid = doc.get("note_id", "")
    strip = ""
    if isinstance(imgs, list) and imgs:
        thumbs = ""
        for i, u in enumerate(imgs):
            if not u:
                continue
            fs = os.path.join(IMG_BASE, nid, f"{i}.jpg")    # 文件系统检查路径
            src = f"imgs/{nid}/{i}.jpg" if os.path.exists(fs) else u  # 有本地引相对 imgs/，否则回退远程
            thumbs += f'<a href="{esc(src)}" target="_blank"><img loading="lazy" src="{esc(src)}" alt=""></a>'
        strip = f'<div class="imgs">{thumbs}</div>'

    return f"""<article class="card" data-search="{esc((c.get('title','')+' '+c.get('desc','')).lower())}">
      <header>
        <span class="badge">{esc(c.get('type') or 'note')}</span>
        <h2>{esc(c.get('title') or '（无标题）')}</h2>
      </header>
      <p class="desc">{esc(c.get('desc') or '')}</p>
      {strip}
      <div class="stats">
        <span>♥ <b>{num(st.get('liked'))}</b> 赞</span>
        <span>☆ <b>{num(st.get('collected'))}</b> 藏</span>
        <span>💬 <b>{num(st.get('comments'))}</b> 评</span>
        <span class="muted">🖼 {len(c.get('images') or []) if isinstance(c.get('images'), list) else (c.get('images') or 0)} 图 · {esc(c.get('ip_location') or '—')}</span>
      </div>
      <div class="author">
        <div class="ava">{esc((a.get('nickname') or '?')[:1])}</div>
        <div>
          <b>{esc(a.get('nickname') or '—')}</b> <span class="muted">@{esc(a.get('red_id') or '')}</span>
          <div class="amuted">{num(a.get('fans'))} 粉 · {num(a.get('follows'))} 关注 · {gender(a.get('gender'))}
            · 发文 {esc((a.get('note_stat') or {}).get('posted'))}</div>
          {('<div class="abio">'+esc(a.get('desc'))+'</div>') if a.get('desc') else ''}
        </div>
      </div>
      <details>
        <summary>高赞评论 {n_comments} 条 · 评论者画像 {n_profiles} 人 <span class="muted">（全帖共 {num(total)} 评，抽样高赞）</span></summary>
        <table>{rows or '<tr><td class="muted" colspan=4>无评论</td></tr>'}</table>
      </details>
    </article>"""


def load(topic="tesla"):                                   # 读某 topic 的库 → (docs, 用户数, 目录)
    global IMG_BASE
    base = os.path.join(os.path.dirname(__file__), "data", topic)  # data/<topic>/
    IMG_BASE = os.path.join(base, "imgs")                  # 存在性检查指向该 topic 的图片目录
    db = sqlite3.connect(os.path.join(base, f"{topic}.db"))
    docs = [json.loads(r[0]) for r in db.execute(
        "SELECT doc FROM notes ORDER BY fetched_at DESC")]  # 最新采的在前
    has_users = db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='users'").fetchone()
    n_users = db.execute("SELECT COUNT(*) FROM users").fetchone()[0] if has_users else 0
    db.close()
    return docs, n_users, base


def render(docs, n_users, live=False):                     # live=True 时智能轮询：只在行数变了才刷新（不闪屏）
    cards = "\n".join(card(d) for d in docs)               # 所有卡片
    poll = ""                                              # 默认静态，不刷新
    if live:                                               # 实时模式：轮询 /count，变了才 reload
        poll = ("<script>setInterval(function(){fetch('/count')"
                ".then(r=>r.text()).then(function(n){if(n.trim()!=='%d')location.reload();})"
                ".catch(function(){});},3000);</script>") % len(docs)
    return TEMPLATE.replace("{{REFRESH}}", poll) \
                   .replace("{{CARDS}}", cards) \
                   .replace("{{NOTES}}", str(len(docs))) \
                   .replace("{{USERS}}", str(n_users))


def main(topic="tesla"):                                   # 静态导出：生成 data/<topic>/viewer.html
    docs, n_users, base = load(topic)
    out = os.path.join(base, "viewer.html")
    open(out, "w", encoding="utf-8").write(render(docs, n_users))
    print(f"生成 -> {out}  （{len(docs)} 篇 / 缓存用户 {n_users}）")
    webbrowser.open("file://" + os.path.abspath(out))      # 自动打开


# ===== 页面模板：浅色 + 数字蓝(#0066FF)，系统字体(不联网)，克制留白 =====
TEMPLATE = """<!doctype html><html lang="zh"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Market Pilot · 数据看板</title>{{REFRESH}}
<style>
  :root{--blue:#0066FF;--ink:#0f1729;--muted:#64748b;--line:#e6ebf2;--bg:#f7f9fc;--card:#fff}
  *{box-sizing:border-box}
  body{margin:0;background:var(--bg);color:var(--ink);
    font-family:-apple-system,"Segoe UI","Microsoft YaHei",system-ui,sans-serif;line-height:1.55}
  .top{position:sticky;top:0;background:rgba(247,249,252,.86);backdrop-filter:blur(8px);
    border-bottom:1px solid var(--line);padding:14px 24px;display:flex;align-items:center;gap:16px;z-index:5}
  .top h1{font-size:16px;margin:0;font-weight:700}
  .top .dot{width:8px;height:8px;border-radius:50%;background:var(--blue)}
  .top .meta{color:var(--muted);font-size:13px}
  .top input{margin-left:auto;width:260px;padding:8px 12px;border:1px solid var(--line);
    border-radius:9px;font-size:13px;outline:none;background:#fff}
  .top input:focus{border-color:var(--blue)}
  .wrap{max-width:920px;margin:22px auto;padding:0 20px;display:flex;flex-direction:column;gap:16px}
  .card{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:18px 20px;
    box-shadow:0 1px 2px rgba(15,23,41,.03)}
  .card header{display:flex;align-items:center;gap:10px}
  .badge{font-size:11px;color:var(--blue);background:#eaf1ff;border:1px solid #d6e4ff;
    padding:1px 8px;border-radius:999px;font-weight:600}
  .card h2{font-size:16px;margin:0;font-weight:700}
  .desc{color:#334155;font-size:14px;margin:10px 0 12px;white-space:pre-wrap}
  .imgs{display:flex;gap:8px;overflow-x:auto;padding-bottom:10px;margin-bottom:6px}
  .imgs img{height:150px;width:auto;border-radius:9px;border:1px solid var(--line);
    object-fit:cover;flex:none;background:#eef2f7}
  .imgs a{flex:none;line-height:0}
  .stats{display:flex;gap:16px;font-size:13px;color:#334155;flex-wrap:wrap;
    padding-bottom:12px;border-bottom:1px dashed var(--line)}
  .stats b{color:var(--ink)}
  .muted{color:var(--muted)}
  .author{display:flex;gap:11px;align-items:flex-start;margin:12px 0}
  .ava{width:34px;height:34px;border-radius:50%;background:var(--blue);color:#fff;flex:none;
    display:flex;align-items:center;justify-content:center;font-weight:700}
  .amuted{color:var(--muted);font-size:12.5px;margin-top:1px}
  .abio{color:#475569;font-size:12.5px;margin-top:3px}
  details{margin-top:6px}
  summary{cursor:pointer;font-size:13px;color:var(--blue);font-weight:600;padding:6px 0;user-select:none}
  table{width:100%;border-collapse:collapse;margin-top:8px;font-size:13px}
  td{border-top:1px solid var(--line);padding:8px 8px;vertical-align:top}
  .rk{color:var(--muted);width:24px}
  .lk{color:#e0245e;white-space:nowrap;width:64px}
  .txt{color:#1f2937}
  .who{width:200px}
  .who b{display:block}
  .who span{color:var(--muted);font-size:12px}
  .who i{display:block;color:#94a3b8;font-size:12px;font-style:normal;margin-top:2px}
</style></head><body>
<div class="top">
  <span class="dot"></span><h1>Market Pilot · 数据看板</h1>
  <span class="meta">{{NOTES}} 篇 pipeline · 缓存用户 {{USERS}}</span>
  <input id="q" placeholder="搜标题 / 正文…" oninput="filt()">
</div>
<div class="wrap" id="wrap">
{{CARDS}}
</div>
<script>
function filt(){var q=document.getElementById('q').value.toLowerCase();
  document.querySelectorAll('.card').forEach(function(c){
    c.style.display=c.dataset.search.includes(q)?'':'none';});}
</script>
</body></html>"""


if __name__ == "__main__":
    import sys
    main(sys.argv[1] if len(sys.argv) > 1 else "tesla")    # python view.py [topic]
