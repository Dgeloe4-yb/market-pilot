# -*- coding: utf-8 -*-
"""邮箱登录全链路测试（TDD）。运行：python test_auth.py
用临时 APP_DB，绝不碰真库。"""
import os, sys, tempfile

# 测试用临时库（必须在 import api.db 之前设好环境变量）
_TMP = os.path.join(tempfile.gettempdir(), "mp_auth_test.db")
if os.path.exists(_TMP):
    os.remove(_TMP)
os.environ["APP_DB"] = _TMP

from api import db

_res = []
def check(name, got, want):
    ok = got == want
    print(f"{'PASS' if ok else 'FAIL'}  {name}")
    if not ok:
        print(f"      got : {got!r}")
        print(f"      want: {want!r}")
    _res.append(ok)

db.init_db()

# ---- db 层 ----
uid = db.create_user("a@x.com", "hash1", "2026-06-23T00:00:00")
check("create_user 返回 id", isinstance(uid, int), True)
check("按邮箱查到用户", db.get_user_by_email("a@x.com")["id"], uid)
check("新用户未验证", db.get_user_by_email("a@x.com")["is_verified"], 0)
db.set_verified(uid)
check("置验证后 is_verified=1", db.get_user_by_id(uid)["is_verified"], 1)

from api import security as sec

# ---- 验证码数据层(OTP) ----
db.create_code(uid, "123456", "verify", sec.future_iso(1))
_c = db.get_active_code(uid, "verify")
check("取到有效码", _c["token"], "123456")
check("新码 attempts=0", _c["attempts"], 0)
db.incr_code_attempt(_c["id"])
check("attempts 自增", db.get_active_code(uid, "verify")["attempts"], 1)
db.create_code(uid, "654321", "verify", sec.future_iso(1))
check("发新码作废旧码(只剩最新)", db.get_active_code(uid, "verify")["token"], "654321")
db.use_code(db.get_active_code(uid, "verify")["id"], sec.now_iso())
check("用过后无有效码", db.get_active_code(uid, "verify"), None)

# ---- security 层 ----
h = sec.hash_password("secret123")
check("哈希不等于明文", h != "secret123", True)
check("正确密码校验通过", sec.verify_password("secret123", h), True)
check("错误密码校验失败", sec.verify_password("wrong", h), False)
check("邮箱归一为小写去空格", sec.normalize_email("  A@X.com "), "a@x.com")
check("未过期判断", sec.is_expired(sec.future_iso(1)), False)
check("已过期判断", sec.is_expired(sec.future_iso(-1)), True)
check("两次 token 不同", sec.new_token() != sec.new_token(), True)
_codes_seen = {sec.gen_code() for _ in range(50)}
check("验证码是 6 位数字", all(len(c) == 6 and c.isdigit() for c in _codes_seen), True)

from api import mailer

# ---- mailer 层（注入假发信，不真发）----
_sent = []
mailer.set_sender(lambda to, subj, html: _sent.append((to, subj, html)))
mailer.send_verify("a@x.com", "http://localhost/verify?token=T1")
check("verify 邮件发给正确收件人", _sent[-1][0], "a@x.com")
check("verify 邮件含链接", "token=T1" in _sent[-1][2], True)
mailer.send_reset("a@x.com", "http://localhost/reset?token=T2")
check("reset 邮件含链接", "token=T2" in _sent[-1][2], True)

from fastapi.testclient import TestClient
from api import app as app_mod

# 测试中拦截发信，捕获链接
_links = {}
def _capture(to, subj, html):
    import re
    m = re.search(r'token=([\w\-]+)', html)
    _links[to] = m.group(1) if m else None
mailer.set_sender(_capture)

client = TestClient(app_mod.app)

# 注册
r = client.post("/api/auth/register", json={"email": "u@test.com", "password": "pw12345678"})
check("注册成功", r.status_code, 200)
r2 = client.post("/api/auth/register", json={"email": "u@test.com", "password": "pw12345678"})
check("重复邮箱 409", r2.status_code, 409)
r3 = client.post("/api/auth/register", json={"email": "bad", "password": "pw12345678"})
check("邮箱格式非法 422", r3.status_code, 422)
r4 = client.post("/api/auth/register", json={"email": "w@test.com", "password": "short"})
check("弱密码 422", r4.status_code, 422)

# 未验证不能登录
r = client.post("/api/auth/login", json={"email": "u@test.com", "password": "pw12345678"})
check("未验证登录 403", r.status_code, 403)

# 验证邮箱
tok = _links["u@test.com"]
r = client.get(f"/api/auth/verify?token={tok}")
check("验证成功", r.status_code, 200)
r = client.get(f"/api/auth/verify?token={tok}")
check("token 用过再验 400", r.status_code, 400)

# 登录（成功后带 cookie）
r = client.post("/api/auth/login", json={"email": "u@test.com", "password": "pw12345678"})
check("验证后登录成功", r.status_code, 200)
check("登录设了 session cookie", "mp_session" in r.cookies, True)

# /me（TestClient 自动保留 cookie）
r = client.get("/api/auth/me")
check("me 返回当前用户", r.json()["email"], "u@test.com")

# 密码错
r = client.post("/api/auth/login", json={"email": "u@test.com", "password": "wrongpass1"})
check("密码错 401", r.status_code, 401)

# 登出后 me 401
client.post("/api/auth/logout")
r = client.get("/api/auth/me")
check("登出后 me 401", r.status_code, 401)

# 找回密码
r = client.post("/api/auth/forgot", json={"email": "u@test.com"})
check("forgot 已注册邮箱 200", r.status_code, 200)
r = client.post("/api/auth/forgot", json={"email": "nobody@test.com"})
check("forgot 不存在邮箱也 200(防枚举)", r.status_code, 200)
check("forgot 不存在邮箱不发信", "nobody@test.com" in _links, False)

# 重置
rtok = _links["u@test.com"]
r = client.post("/api/auth/reset", json={"token": rtok, "password": "newpass1234"})
check("重置成功", r.status_code, 200)
r = client.post("/api/auth/reset", json={"token": rtok, "password": "newpass1234"})
check("重置 token 用过再用 400", r.status_code, 400)
r = client.post("/api/auth/login", json={"email": "u@test.com", "password": "newpass1234"})
check("新密码可登录", r.status_code, 200)
r = client.post("/api/auth/login", json={"email": "u@test.com", "password": "pw12345678"})
check("旧密码失效 401", r.status_code, 401)

import gov3_run, gate
# 打桩：route 直接放行 + run 立即返回假报告（不调 LLM）
gate.route = lambda q: {"kind": "pass", "message": ""}
gov3_run.run_with_progress = lambda q, progress=None: {"执行摘要": "假报告", "query": q}

# 未登录调 run → 401
fresh = TestClient(app_mod.app)
r = fresh.get("/api/run?q=特斯拉反响")
check("未登录调 run 401", r.status_code, 401)

# 登录后调 run
client.post("/api/auth/login", json={"email": "u@test.com", "password": "newpass1234"})
r = client.get("/api/run?q=特斯拉反响")
check("登录后 run 返回 job_id", "job_id" in r.json(), True)
jid = r.json()["job_id"]

# 轮询 job 到 done
import time
for _ in range(50):
    jr = client.get(f"/api/job?id={jid}").json()
    if jr["status"] == "done":
        break
    time.sleep(0.05)
check("job 完成", jr["status"], "done")

# 报告已落库且属于该用户
r = client.get("/api/reports")
check("历史报告列表非空", len(r.json()["reports"]) >= 1, True)
rid = r.json()["reports"][0]["id"]
r = client.get(f"/api/reports/{rid}")
check("报告详情含内容", r.json()["report"]["执行摘要"], "假报告")

# 第二个用户不能读第一个用户的 job（IDOR 防护）
client2 = TestClient(app_mod.app)
client2.post("/api/auth/register", json={"email": "u2@test.com", "password": "pw12345678"})
tok2 = _links["u2@test.com"]
client2.get(f"/api/auth/verify?token={tok2}")
client2.post("/api/auth/login", json={"email": "u2@test.com", "password": "pw12345678"})
r = client2.get(f"/api/job?id={jid}")
check("第二用户读他人 job 404", r.status_code, 404)

# ---- 限流（ratelimit）----
from api import ratelimit, auth as auth_mod
ratelimit.reset()  # 清掉前面 auth 测试积累的计数，避免污染

# 单元：窗口内放行到上限，超限拒绝
ratelimit.reset()
allowed = [ratelimit.check("k", 3, 60) for _ in range(3)]
check("窗口内未超限全放行", allowed, [True, True, True])
check("超限被拒", ratelimit.check("k", 3, 60), False)

# monkeypatch _now 推进过窗口 → 重新放行
_base = ratelimit._now()
ratelimit._now = lambda: _base + 61
check("过窗口后重新放行", ratelimit.check("k", 3, 60), True)
ratelimit._now = lambda: _base  # 还原可控时间
import time as _t
ratelimit._now = _t.time

# reset 清空状态
ratelimit.reset()
check("reset 后重新放行", ratelimit.check("k", 1, 60), True)

# client_ip 优先级
class _FakeReq:
    def __init__(self, headers, host):
        self.headers = headers
        self.client = type("C", (), {"host": host})()
check("XFF 取首个", ratelimit.client_ip(_FakeReq({"x-forwarded-for": "127.0.0.1, 0.0.0.0"}, "0.0.0.0")), "127.0.0.1")
check("无 XFF 用 X-Real-IP", ratelimit.client_ip(_FakeReq({"x-real-ip": "127.0.0.1"}, "0.0.0.0")), "127.0.0.1")
check("都无则用 client.host", ratelimit.client_ip(_FakeReq({}, "127.0.0.1")), "127.0.0.1")

# 端点 429：超过 LOGIN_MAX 次错误登录后出现 429
ratelimit.reset()
rl_client = TestClient(app_mod.app)
saw_429 = False
for _ in range(auth_mod.LOGIN_MAX + 2):
    rr = rl_client.post("/api/auth/login", json={"email": "rl@test.com", "password": "wrongpass1"})
    if rr.status_code == 429:
        saw_429 = True
        break
check("登录超限触发 429", saw_429, True)
ratelimit.reset()  # 清掉，避免影响后续

# ---- /me 含 created_at ----
import api.ratelimit as _rl
_rl.reset()
client.post("/api/auth/login", json={"email": "u@test.com", "password": "newpass1234"})
_me = client.get("/api/auth/me").json()
check("me 返回含 created_at", "created_at" in _me and bool(_me["created_at"]), True)

# ---- change-password ----
# 未登录 401
_fresh = TestClient(app_mod.app)
_r = _fresh.post("/api/auth/change-password", json={"current_password": "newpass1234", "new_password": "changed12345"})
check("未登录改密 401", _r.status_code, 401)
# 当前密码错 400
_r = client.post("/api/auth/change-password", json={"current_password": "WRONGpw", "new_password": "changed12345"})
check("当前密码错改密 400", _r.status_code, 400)
# 正确改密成功
_r = client.post("/api/auth/change-password", json={"current_password": "newpass1234", "new_password": "changed12345"})
check("正确改密成功", _r.status_code, 200)
# 改后旧会话失效（同一 client 的 cookie 已被踢）
check("改密后旧会话失效(me 401)", client.get("/api/auth/me").status_code, 401)
# 新密码可登录
_rl.reset()
check("新密码可登录", client.post("/api/auth/login", json={"email": "u@test.com", "password": "changed12345"}).status_code, 200)

def _summary():
    print(f"\n{sum(_res)}/{len(_res)} passed")
    sys.exit(0 if all(_res) else 1)

if __name__ == "__main__":
    _summary()
