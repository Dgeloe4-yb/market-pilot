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

def _summary():
    print(f"\n{sum(_res)}/{len(_res)} passed")
    sys.exit(0 if all(_res) else 1)

if __name__ == "__main__":
    _summary()
