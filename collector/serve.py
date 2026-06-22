"""
实时看板：起一个本地小服务，每次刷新都现读 data/<topic>/<topic>.db（永远最新）。
用法：python serve.py [topic]     然后浏览器开 http://localhost:8000
爬虫边跑、卡片边冒；页面每 3 秒自动刷新。Ctrl+C 停。
"""

import os                                                  # 路径
import sys                                                 # 命令行参数
import http.server                                         # 内置 HTTP 服务
import socketserver                                        # TCP 容器
import webbrowser                                          # 自动打开
import urllib.parse                                        # 解析 URL
import view                                                # 复用 view.py 的卡片渲染
import gov_view                                            # 治理看板（动作0 去噪）
import gov1_view                                           # 抽取对比看板（动作1）
import gov_agents_view                                     # 虚拟用户底座看板（动作3 Phase②）
import pipeline_nav                                        # 数据治理流水线 · 统一步骤条（串联4页）
import gov3_view                                           # 动作3 结果预览页
import gate                                                # 范围闸 + route 分类
import gov3_run                                            # 动作3 运行层（逐 query 真跑）
import json                                                # API JSON
import threading, uuid, time                               # 后台跑 + job id + 限流计时
import sqlite3                                             # /gov_count 轻量计数

JOBS = {}                                                  # job_id -> {status, progress, result}

TOPIC = sys.argv[1] if len(sys.argv) > 1 else "tesla"      # 看哪个 topic
PORT = 8000                                                # 本地端口
BASE = os.path.join(os.path.dirname(__file__), "data", TOPIC)  # data/<topic>/

# ── 公开上线模式（设环境变量 MP_PUBLIC=1 开启）──
# 本地不设 = 行为完全不变（看板照看、不限流、自动开浏览器）。
# 服务器设 1 = 只放行 /api/*、绑回环只让 nginx 访问、关浏览器、按 IP 限流。
PUBLIC = os.environ.get("MP_PUBLIC") == "1"
RATE_MAX = int(os.environ.get("MP_RATE_MAX", "5"))         # 每 IP 每窗口最多次数
RATE_WIN = int(os.environ.get("MP_RATE_WIN", "60"))        # 窗口秒数
_RATE = {}                                                 # ip -> [最近请求时间戳]


def _rate_ok(ip):                                          # 简单滑动窗口限流（仅公开模式用）
    now = time.time()
    hits = [t for t in _RATE.get(ip, []) if now - t < RATE_WIN]
    if len(hits) >= RATE_MAX:
        _RATE[ip] = hits
        return False
    hits.append(now)
    _RATE[ip] = hits
    return True


class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        path = urllib.parse.urlparse(self.path).path       # 去掉 query
        if not path.startswith("/imgs/"):                  # 容错：去掉末尾斜杠（/gov_agents/ 也能开）
            path = path.rstrip("/") or "/"
        if PUBLIC and not path.startswith("/api/"):        # 公开模式：只放行 API，看板/原始数据一律 404
            return self.send_error(404)
        if path in ("/", ""):                              # 首页 → 现读库渲染
            try:
                docs, n_users, _ = view.load(TOPIC)        # 实时读 data/<topic>/<topic>.db
                html = view.render(docs, n_users, live=True)  # 智能轮询：变了才刷新，不闪屏
            except Exception as e:                         # 还没建库 / 读失败
                html = f"<body style='font-family:sans-serif;padding:40px'><h2>暂无数据（{TOPIC}）</h2><p>{e}</p></body>"
            html = pipeline_nav.inject(html, "crawl")      # 注入流水线步骤条
            self._send(html.encode("utf-8"), "text/html; charset=utf-8")
        elif path == "/count":                             # 轻量计数端点（前端轮询用）
            try:
                docs, _, _ = view.load(TOPIC)
                body = str(len(docs)).encode()
            except Exception:
                body = b"0"
            self._send(body, "text/plain; charset=utf-8")
        elif path == "/gov":                               # 治理看板（动作0 去噪结果）
            try:
                html = gov_view.render(TOPIC, live=True)
            except Exception as e:
                html = f"<body style='font-family:sans-serif;padding:40px'><h2>治理看板出错</h2><p>{e}</p></body>"
            html = pipeline_nav.inject(html, "gov0")       # 注入流水线步骤条
            self._send(html.encode("utf-8"), "text/html; charset=utf-8")
        elif path == "/gov_count":                         # 治理表行数（前端轮询用）
            try:
                db = sqlite3.connect(os.path.join(BASE, f"{TOPIC}.db"))
                n = db.execute("SELECT COUNT(*) FROM gov_comments").fetchone()[0]
                db.close()
                body = str(n).encode()
            except Exception:
                body = b"0"
            self._send(body, "text/plain; charset=utf-8")
        elif path == "/gov1":                              # 动作1 四配置抽取对比
            try:
                html = gov1_view.render(TOPIC, live=True)
            except Exception as e:
                html = f"<body style='font-family:sans-serif;padding:40px'><h2>抽取看板出错</h2><p>{e}</p></body>"
            html = pipeline_nav.inject(html, "gov1")       # 注入流水线步骤条
            self._send(html.encode("utf-8"), "text/html; charset=utf-8")
        elif path == "/gov1_count":                        # 抽取表行数（轮询用）
            try:
                db = sqlite3.connect(os.path.join(BASE, f"{TOPIC}.db"))
                n = db.execute("SELECT COUNT(*) FROM gov_profiles").fetchone()[0]
                db.close()
                body = str(n).encode()
            except Exception:
                body = b"0"
            self._send(body, "text/plain; charset=utf-8")
        elif path == "/gov_agents":                        # 动作3 Phase② 虚拟用户底座
            try:
                html = gov_agents_view.render(TOPIC, live=True)
            except Exception as e:
                html = f"<body style='font-family:sans-serif;padding:40px'><h2>底座看板出错</h2><p>{e}</p></body>"
            html = pipeline_nav.inject(html, "base")       # 注入流水线步骤条
            self._send(html.encode("utf-8"), "text/html; charset=utf-8")
        elif path == "/gov3":                              # 动作3 结果预览
            try:
                html = gov3_view.render(TOPIC, live=True)
            except Exception as e:
                html = f"<body style='font-family:sans-serif;padding:40px'><h2>结果页出错</h2><p>{e}</p></body>"
            html = pipeline_nav.inject(html, "result")     # 注入流水线步骤条（串联）
            self._send(html.encode("utf-8"), "text/html; charset=utf-8")
        elif path == "/api/query":                         # 产品页 API：query → 脱敏契约 JSON
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query).get("q", [""])[0]
            g = gate.scope_gate(q)
            if not g["pass"]:                              # 域外 → 固定话术（瞬时）
                body = json.dumps({"in_scope": False, "message": g["message"]}, ensure_ascii=False)
            else:                                          # MVP：域内返回已算好的 canonical 结果
                try:
                    body = open(os.path.join(BASE, "gov3_sample.json"), encoding="utf-8").read()
                except Exception as e:
                    body = json.dumps({"in_scope": True, "error": str(e)}, ensure_ascii=False)
            self._send(body.encode("utf-8"), "application/json; charset=utf-8")
        elif path == "/api/run":                           # 启动一次真跑（后台线程），返回 job_id
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query).get("q", [""])[0]
            if PUBLIC:                                     # 公开模式按 IP 限流（真实 IP 取 nginx 转发头）
                ip = self.headers.get("X-Forwarded-For", self.client_address[0]).split(",")[0].strip()
                if not _rate_ok(ip):
                    body = json.dumps({"kind": "chat", "message": "请求有点频繁，请稍等一会儿再试~"}, ensure_ascii=False)
                    self._send(body.encode("utf-8"), "application/json; charset=utf-8")
                    return
            r = gate.route(q)
            if r["kind"] != "pass":                        # chat / reject 直接返回，不开 job
                body = json.dumps({"kind": r["kind"], "message": r["message"]}, ensure_ascii=False)
            else:
                jid = uuid.uuid4().hex[:12]
                JOBS[jid] = {"status": "running", "progress": {"stage": "start"}}
                def work(jid=jid, q=q):
                    state = {"stage": "start"}
                    def prog(stage, kw):
                        state.update(kw); state["stage"] = stage
                        JOBS[jid]["progress"] = dict(state)
                    try:
                        res = gov3_run.run_with_progress(q, progress=prog)
                        JOBS[jid] = {"status": "done", "result": res}
                    except Exception as e:
                        JOBS[jid] = {"status": "error", "error": str(e)[:200]}
                threading.Thread(target=work, daemon=True).start()
                body = json.dumps({"kind": "pass", "job_id": jid}, ensure_ascii=False)
            self._send(body.encode("utf-8"), "application/json; charset=utf-8")
        elif path == "/api/job":                           # 轮询 job 进度 / 结果
            jid = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query).get("id", [""])[0]
            body = json.dumps(JOBS.get(jid, {"status": "unknown"}), ensure_ascii=False)
            self._send(body.encode("utf-8"), "application/json; charset=utf-8")
        elif path.startswith("/imgs/"):                    # 图片 → 从本地 imgs 目录托管
            fpath = os.path.join(BASE, urllib.parse.unquote(path.lstrip("/")))
            if os.path.isfile(fpath):
                with open(fpath, "rb") as f:
                    self._send(f.read(), "image/jpeg")
            else:
                self.send_error(404)
        else:
            self.send_error(404)

    def _send(self, body, ctype):                          # 统一发响应
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")   # 让 React(:5173) 跨端口调
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):                             # 静音访问日志，别刷屏
        pass


if __name__ == "__main__":
    os.makedirs(BASE, exist_ok=True)                       # 确保目录在
    url = f"http://localhost:{PORT}"
    HOST = "127.0.0.1" if PUBLIC else ""                   # 公开模式只绑回环，让 nginx 代理；本地绑全部
    print(f"实时看板 ({TOPIC}) → {url}  [{'PUBLIC' if PUBLIC else 'LOCAL'}]  (Ctrl+C 停)")
    if not PUBLIC:
        webbrowser.open(url)                               # 仅本地自动打开（服务器无桌面，跳过）
    socketserver.ThreadingTCPServer.allow_reuse_address = True   # 重启不报端口占用
    socketserver.ThreadingTCPServer.daemon_threads = True        # 线程化：跑 job 时轮询不阻塞
    with socketserver.ThreadingTCPServer((HOST, PORT), H) as httpd:
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            print("\n停止")
