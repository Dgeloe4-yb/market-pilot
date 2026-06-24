# -*- coding: utf-8 -*-
"""auth 路由。"""
import os
from fastapi import APIRouter, Response, HTTPException, Depends, Request
from api import db, security as sec, mailer, models, ratelimit
from api.deps import current_user, COOKIE_NAME

router = APIRouter(prefix="/api/auth")

# 限流常量（单进程内存固定窗口）
LOGIN_MAX, LOGIN_WINDOW = 10, 5 * 60        # 每 IP / 每邮箱 5 分钟 10 次
REGISTER_MAX, REGISTER_WINDOW = 5, 60 * 60  # 每 IP 1 小时 5 次
FORGOT_MAX, FORGOT_WINDOW = 5, 60 * 60      # 每 IP / 每邮箱 1 小时 5 次
RATE_LIMIT_MSG = "尝试过于频繁，请稍后再试"

FRONTEND_BASE = os.environ.get("FRONTEND_BASE", "http://localhost:5173")
SESSION_DAYS = 30
COOKIE_SECURE = os.environ.get("COOKIE_SECURE", "0") == "1"

def _set_session_cookie(resp: Response, user_id: int):
    token = sec.new_token()
    db.create_session(token, user_id, sec.now_iso(), sec.future_iso(SESSION_DAYS * 24))
    resp.set_cookie(COOKIE_NAME, token, httponly=True, samesite="lax",
                    secure=COOKIE_SECURE, max_age=SESSION_DAYS * 24 * 3600)

@router.post("/register")
def register(body: models.RegisterIn, request: Request):
    ip = ratelimit.client_ip(request)
    if not ratelimit.check(f"register:ip:{ip}", REGISTER_MAX, REGISTER_WINDOW):
        raise HTTPException(status_code=429, detail=RATE_LIMIT_MSG)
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
def login(body: models.LoginIn, resp: Response, request: Request):
    email = sec.normalize_email(body.email)
    ip = ratelimit.client_ip(request)
    ip_ok = ratelimit.check(f"login:ip:{ip}", LOGIN_MAX, LOGIN_WINDOW)
    email_ok = ratelimit.check(f"login:email:{email}", LOGIN_MAX, LOGIN_WINDOW)
    if not (ip_ok and email_ok):
        raise HTTPException(status_code=429, detail=RATE_LIMIT_MSG)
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
    return {"email": user["email"], "is_verified": bool(user["is_verified"]), "created_at": user["created_at"]}

@router.post("/forgot")
def forgot(body: models.ForgotIn, request: Request):
    email = sec.normalize_email(body.email)
    ip = ratelimit.client_ip(request)
    ip_ok = ratelimit.check(f"forgot:ip:{ip}", FORGOT_MAX, FORGOT_WINDOW)
    email_ok = ratelimit.check(f"forgot:email:{email}", FORGOT_MAX, FORGOT_WINDOW)
    if not (ip_ok and email_ok):
        raise HTTPException(status_code=429, detail=RATE_LIMIT_MSG)
    user = db.get_user_by_email(email)
    if user:  # 邮箱不存在也返回相同提示，防枚举
        token = sec.new_token()
        db.create_token(user["id"], token, "reset", sec.future_iso(1))
        mailer.send_reset(email, f"{FRONTEND_BASE}/reset?token={token}")
    return {"ok": True, "message": "若该邮箱已注册，重置邮件已发送"}

@router.post("/reset")
def reset(body: models.ResetIn):
    row = db.get_token(body.token, "reset")
    if not row or row["used_at"] or sec.is_expired(row["expires_at"]):
        raise HTTPException(status_code=400, detail="重置链接无效或已过期")
    db.update_password(row["user_id"], sec.hash_password(body.password))
    db.mark_token_used(body.token, sec.now_iso())
    db.delete_user_sessions(row["user_id"])  # 改密后所有旧登录失效
    return {"ok": True, "message": "密码已重置，请用新密码登录"}

@router.post("/change-password")
def change_password(body: models.ChangePasswordIn, user=Depends(current_user)):
    if not sec.verify_password(body.current_password, user["password_hash"]):
        raise HTTPException(status_code=400, detail="当前密码错误")
    db.update_password(user["id"], sec.hash_password(body.new_password))
    db.delete_user_sessions(user["id"])  # 改密后踢掉所有会话（含当前）
    return {"ok": True, "message": "密码已修改，请重新登录"}
