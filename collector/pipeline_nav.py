# -*- coding: utf-8 -*-
"""
数据治理流水线 · 统一步骤条（串联 4 个看板）
=============================================
由 serve.py 在出口处注入到每个看板页的 <body> 之后，把割裂的 4 页串成一条可走的旅程：
  爬取 → 动作0 去噪 → 动作1 抽取 → 动作3 虚拟用户底座
当前步高亮、之前步打勾、可点跳转；每步带真实数据漏斗数字。
（动作2 分群聚合被 mentor 砍掉，按用户决定：不出现在链路里。）

注入式设计：view 文件一行不动；CSS 里顺手把旧顶栏的 sticky 解掉，避免两条栏重叠。
"""

# (key, href, 标签, 漏斗数字)
STEPS = [
    ("crawl",  "/",           "爬取 · 数据看板",  "27 帖 · 271 评论入库"),
    ("gov0",   "/gov",        "动作0 · 去噪",     "271 → 269 保留"),
    ("gov1",   "/gov1",       "动作1 · 抽取画像", "293 人 · 293 画像"),
    ("base",   "/gov_agents", "动作3 · 底座",     "205 可用 agent"),
    ("result", "/gov3",       "动作3 · 结果",     "query → 脱敏洞察"),
]

CSS = """
<style>
.pipenav{position:sticky;top:0;z-index:30;display:flex;align-items:center;gap:2px;
  background:#fff;border-bottom:1px solid #e6ebf2;padding:9px 16px;overflow-x:auto;
  box-shadow:0 1px 0 rgba(15,23,41,.02);
  font-family:-apple-system,"Segoe UI","Microsoft YaHei",system-ui,sans-serif}
.pipenav .pbrand{display:flex;align-items:center;gap:8px;font-weight:800;font-size:13.5px;
  color:#0f1729;margin-right:14px;white-space:nowrap}
.pipenav .pbrand .pdot{width:8px;height:8px;border-radius:50%;background:#0066FF}
.pipenav .pstep{display:flex;align-items:center;gap:9px;text-decoration:none;
  padding:5px 12px;border-radius:10px;white-space:nowrap}
.pipenav .pstep:hover{background:#f1f5fb}
.pipenav .pstep.active{background:#eef4ff}
.pipenav .pnum{display:grid;place-items:center;width:21px;height:21px;border-radius:50%;
  font-size:11.5px;font-weight:800;background:#e6ebf2;color:#64748b;flex:none}
.pipenav .pstep.active .pnum{background:#0066FF;color:#fff}
.pipenav .pstep.done .pnum{background:#0a9d6e;color:#fff}
.pipenav .pmeta{display:flex;flex-direction:column;line-height:1.2}
.pipenav .plabel{font-size:12.5px;font-weight:700;color:#475569}
.pipenav .pstep.active .plabel{color:#0066FF}
.pipenav .pstep.done .plabel{color:#334155}
.pipenav .pmetric{font-size:10.5px;color:#94a3b8;margin-top:1px}
.pipenav .parrow{color:#cbd5e1;font-size:13px;padding:0 1px;flex:none}
/* 解掉各看板旧顶栏的 sticky，避免与步骤条重叠（旧栏降为普通标题行，随页滚走） */
.top{position:static !important;top:auto !important;backdrop-filter:none !important;z-index:1 !important}
</style>
"""


def block(active):
    """返回可直接插入 <body> 的步骤条（含 CSS）。active ∈ {crawl,gov0,gov1,base}。"""
    idx = next((i for i, s in enumerate(STEPS) if s[0] == active), -1)
    parts = ['<div class="pbrand"><span class="pdot"></span>Market Pilot · 数据治理流水线</div>']
    for i, (key, href, label, metric) in enumerate(STEPS):
        if i > 0:
            parts.append('<span class="parrow">→</span>')
        cls = "active" if i == idx else ("done" if (idx >= 0 and i < idx) else "")
        num = "✓" if cls == "done" else str(i + 1)
        parts.append(
            f'<a class="pstep {cls}" href="{href}">'
            f'<span class="pnum">{num}</span>'
            f'<span class="pmeta"><span class="plabel">{label}</span>'
            f'<span class="pmetric">{metric}</span></span></a>')
    return CSS + '<nav class="pipenav">' + "".join(parts) + "</nav>"


def inject(html, active):
    """把步骤条插到页面 <body> 之后。只插一次，错误兜底页（<body style=...>）不受影响。"""
    return html.replace("<body>", "<body>" + block(active), 1)
