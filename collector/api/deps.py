# -*- coding: utf-8 -*-
"""鉴权依赖：读 Cookie 里的 session token → 查 session 未过期 → 返回用户。"""
from fastapi import Request, HTTPException
from api import db, security

COOKIE_NAME = "mp_session"

def current_user(request: Request):
    token = request.cookies.get(COOKIE_NAME)
    if not token:
        raise HTTPException(status_code=401, detail="Not signed in")
    sess = db.get_session(token)
    if not sess:
        raise HTTPException(status_code=401, detail="Invalid session")
    if security.is_expired(sess["expires_at"]):
        db.delete_session(token)
        raise HTTPException(status_code=401, detail="Session expired")
    user = db.get_user_by_id(sess["user_id"])
    if not user:
        raise HTTPException(status_code=401, detail="User not found")
    return user
