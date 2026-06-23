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

# ---- security 层 ----
h = sec.hash_password("secret123")
check("哈希不等于明文", h != "secret123", True)
check("正确密码校验通过", sec.verify_password("secret123", h), True)
check("错误密码校验失败", sec.verify_password("wrong", h), False)
check("邮箱归一为小写去空格", sec.normalize_email("  A@X.com "), "a@x.com")
check("未过期判断", sec.is_expired(sec.future_iso(1)), False)
check("已过期判断", sec.is_expired(sec.future_iso(-1)), True)
check("两次 token 不同", sec.new_token() != sec.new_token(), True)

from api import mailer

# ---- mailer 层（注入假发信，不真发）----
_sent = []
mailer.set_sender(lambda to, subj, html: _sent.append((to, subj, html)))
mailer.send_verify("a@x.com", "http://localhost/verify?token=T1")
check("verify 邮件发给正确收件人", _sent[-1][0], "a@x.com")
check("verify 邮件含链接", "token=T1" in _sent[-1][2], True)
mailer.send_reset("a@x.com", "http://localhost/reset?token=T2")
check("reset 邮件含链接", "token=T2" in _sent[-1][2], True)

def _summary():
    print(f"\n{sum(_res)}/{len(_res)} passed")
    sys.exit(0 if all(_res) else 1)

if __name__ == "__main__":
    _summary()
