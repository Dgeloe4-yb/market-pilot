# -*- coding: utf-8 -*-
"""auth 路由。"""
import os
from fastapi import APIRouter, Response, HTTPException, Depends, Request
from api import db, security as sec, mailer, models
from api.deps import current_user, COOKIE_NAME

router = APIRouter(prefix="/api/auth")

FRONTEND_BASE = os.environ.get("FRONTEND_BASE", "http://localhost:5173")
SESSION_DAYS = 30
COOKIE_SECURE = os.environ.get("COOKIE_SECURE", "0") == "1"

def _set_session_cookie(resp: Response, user_id: int):
    token = sec.new_token()
    db.create_session(token, user_id, sec.now_iso(), sec.future_iso(SESSION_DAYS * 24))
    resp.set_cookie(COOKIE_NAME, token, httponly=True, samesite="lax",
                    secure=COOKIE_SECURE, max_age=SESSION_DAYS * 24 * 3600)

@router.post("/register")
def register(body: models.RegisterIn):
    email = sec.normalize_email(body.email)
    if db.get_user_by_email(email):
        raise HTTPException(status_code=409, detail="该邮箱已注册")
    uid = db.create_user(email, sec.hash_password(body.password), sec.now_iso())
    token = sec.new_token()
    db.create_token(uid, token, "verify", sec.future_iso(24))
    mailer.send_verify(email, f"{FRONTEND_BASE}/verify?token={token}")
    return {"ok": True, "message": "验证邮件已发送，请查收"}

@router.get("/verify")
def verify(token: str):
    row = db.get_token(token, "verify")
    if not row or row["used_at"] or sec.is_expired(row["expires_at"]):
        raise HTTPException(status_code=400, detail="验证链接无效或已过期")
    db.set_verified(row["user_id"])
    db.mark_token_used(token, sec.now_iso())
    return {"ok": True, "message": "邮箱验证成功，请登录"}

@router.post("/login")
def login(body: models.LoginIn, resp: Response):
    email = sec.normalize_email(body.email)
    user = db.get_user_by_email(email)
    if not user or not sec.verify_password(body.password, user["password_hash"]):
        raise HTTPException(status_code=401, detail="邮箱或密码错误")
    if not user["is_verified"]:
        raise HTTPException(status_code=403, detail="请先完成邮箱验证")
    _set_session_cookie(resp, user["id"])
    return {"ok": True, "email": email}

@router.post("/logout")
def logout(request: Request, resp: Response):
    token = request.cookies.get(COOKIE_NAME)
    if token:
        db.delete_session(token)
    resp.delete_cookie(COOKIE_NAME)
    return {"ok": True}

@router.get("/me")
def me(user=Depends(current_user)):
    return {"email": user["email"], "is_verified": bool(user["is_verified"])}
