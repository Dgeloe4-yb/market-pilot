# -*- coding: utf-8 -*-
"""auth 路由 —— 邮箱验证码(OTP)体系。
登录=邮箱+密码;验证码只用于注册激活与改密;旧链接流已移除。"""
import os
from fastapi import APIRouter, Response, HTTPException, Depends, Request
from api import db, security as sec, mailer, models, ratelimit
from api.deps import current_user, COOKIE_NAME

router = APIRouter(prefix="/api/auth")

LOGIN_MAX, LOGIN_WINDOW = 10, 5 * 60          # 登录:每 IP/每邮箱 5 分钟 10 次
SENDCODE_MAX, SENDCODE_WINDOW = 5, 60 * 60    # 发码:每 IP/每邮箱 1 小时 5 次
VERIFYCODE_MAX, VERIFYCODE_WINDOW = 10, 5 * 60  # 验码:每 IP/每邮箱 5 分钟 10 次
CODE_COOLDOWN = 60        # 同邮箱+用途 60 秒重发冷却
CODE_TTL_MIN = 10         # 验证码有效期(分钟)
CODE_MAX_ATTEMPTS = 5     # 单码最多错 5 次
RATE_LIMIT_MSG = "Too many attempts. Please try again later."

SESSION_DAYS = 30
COOKIE_SECURE = os.environ.get("COOKIE_SECURE", "0") == "1"

def _set_session_cookie(resp: Response, user_id: int):
    token = sec.new_token()
    db.create_session(token, user_id, sec.now_iso(), sec.future_iso(SESSION_DAYS * 24))
    resp.set_cookie(COOKIE_NAME, token, httponly=True, samesite="lax",
                    secure=COOKIE_SECURE, max_age=SESSION_DAYS * 24 * 3600)

def _check_send_limits(email: str, ip: str, purpose: str):
    """发码前的限流 + 冷却检查（命中即 429）。不写库、不发信。"""
    if not (ratelimit.check(f"send:ip:{ip}", SENDCODE_MAX, SENDCODE_WINDOW)
            and ratelimit.check(f"send:email:{email}", SENDCODE_MAX, SENDCODE_WINDOW)):
        raise HTTPException(status_code=429, detail=RATE_LIMIT_MSG)
    if not ratelimit.check(f"cd:{email}:{purpose}", 1, CODE_COOLDOWN):
        raise HTTPException(status_code=429, detail="A code was just sent. Please wait before requesting another one.")

def _issue_code(email: str, user_id: int, purpose: str, locale: str = "en"):
    """生成码 → 作废旧码存新码 → 发邮件。调用前应已过 _check_send_limits。"""
    code = sec.gen_code()
    db.create_code(user_id, code, purpose, sec.future_iso(CODE_TTL_MIN / 60.0), locale)
    (mailer.send_verify if purpose == "verify" else mailer.send_reset)(email, code, locale)

def _check_code(user_id: int, code: str, purpose: str):
    """返回 (ok, errmsg)。"""
    row = db.get_active_code(user_id, purpose)
    if not row or sec.is_expired(row["expires_at"]):
        return False, "The code is invalid or has expired"
    if row["attempts"] >= CODE_MAX_ATTEMPTS:
        db.use_code(row["id"], sec.now_iso())
        return False, "Too many incorrect attempts. Please request a new code."
    if row["token"] != code:
        db.incr_code_attempt(row["id"])
        return False, "Incorrect code"
    db.use_code(row["id"], sec.now_iso())
    return True, ""

@router.post("/register")
def register(body: models.RegisterIn, request: Request):
    ip = ratelimit.client_ip(request)
    email = sec.normalize_email(body.email)
    u = db.get_user_by_email(email)
    if u and u["is_verified"]:
        raise HTTPException(status_code=409, detail="This email is already registered")
    _check_send_limits(email, ip, "verify")  # 限流前置，防止僵尸账号
    if u:
        uid = u["id"]
        db.update_password(uid, sec.hash_password(body.password))  # 未激活账号允许重注册覆盖密码
    else:
        uid = db.create_user(email, sec.hash_password(body.password), sec.now_iso())
    _issue_code(email, uid, "verify", body.locale)
    return {"ok": True, "needCode": True, "message": "Code sent. Please check your email."}

@router.post("/send-code")
def send_code(body: models.SendCodeIn, request: Request):
    ip = ratelimit.client_ip(request)
    email = sec.normalize_email(body.email)
    if body.purpose not in ("verify", "reset"):
        raise HTTPException(status_code=400, detail="Invalid code purpose")
    u = db.get_user_by_email(email)
    if not u:
        raise HTTPException(status_code=404, detail="This email is not registered")
    if body.purpose == "verify" and u["is_verified"]:
        raise HTTPException(status_code=409, detail="This email is already verified. Please sign in.")
    _check_send_limits(email, ip, body.purpose)
    _issue_code(email, u["id"], body.purpose, body.locale)
    return {"ok": True, "message": "Code sent"}

@router.post("/verify-code")
def verify_code(body: models.VerifyCodeIn, resp: Response, request: Request):
    ip = ratelimit.client_ip(request)
    email = sec.normalize_email(body.email)
    if not (ratelimit.check(f"vc:ip:{ip}", VERIFYCODE_MAX, VERIFYCODE_WINDOW)
            and ratelimit.check(f"vc:email:{email}", VERIFYCODE_MAX, VERIFYCODE_WINDOW)):
        raise HTTPException(status_code=429, detail=RATE_LIMIT_MSG)
    u = db.get_user_by_email(email)
    if not u:
        raise HTTPException(status_code=404, detail="This email is not registered")
    ok, err = _check_code(u["id"], body.code, "verify")
    if not ok:
        raise HTTPException(status_code=400, detail=err)
    db.set_verified(u["id"])
    _set_session_cookie(resp, u["id"])   # 激活即登录
    return {"ok": True, "email": email}

@router.post("/login")
def login(body: models.LoginIn, resp: Response, request: Request):
    email = sec.normalize_email(body.email)
    ip = ratelimit.client_ip(request)
    if not (ratelimit.check(f"login:ip:{ip}", LOGIN_MAX, LOGIN_WINDOW)
            and ratelimit.check(f"login:email:{email}", LOGIN_MAX, LOGIN_WINDOW)):
        raise HTTPException(status_code=429, detail=RATE_LIMIT_MSG)
    user = db.get_user_by_email(email)
    if not user:
        raise HTTPException(status_code=401, detail="This email is not registered")
    if not sec.verify_password(body.password, user["password_hash"]):
        raise HTTPException(status_code=401, detail="Incorrect password")
    if not user["is_verified"]:
        try:
            _check_send_limits(email, ip, "verify")
            _issue_code(email, user["id"], "verify", body.locale)
        except HTTPException:
            pass  # 近期已发码/限流：仍引导用户去输码（旧码可能仍有效）
        return {"ok": True, "needCode": True, "message": "Account not activated. Enter the code to activate it."}
    _set_session_cookie(resp, user["id"])
    return {"ok": True, "email": email}

@router.post("/reset")
def reset(body: models.ResetIn, request: Request):
    ip = ratelimit.client_ip(request)
    email = sec.normalize_email(body.email)
    if not (ratelimit.check(f"vc:ip:{ip}", VERIFYCODE_MAX, VERIFYCODE_WINDOW)
            and ratelimit.check(f"vc:email:{email}", VERIFYCODE_MAX, VERIFYCODE_WINDOW)):
        raise HTTPException(status_code=429, detail=RATE_LIMIT_MSG)
    u = db.get_user_by_email(email)
    if not u:
        raise HTTPException(status_code=404, detail="This email is not registered")
    ok, err = _check_code(u["id"], body.code, "reset")
    if not ok:
        raise HTTPException(status_code=400, detail=err)
    db.update_password(u["id"], sec.hash_password(body.password))
    db.delete_user_sessions(u["id"])
    return {"ok": True, "message": "Password reset. Please sign in with your new password."}

@router.post("/logout")
def logout(request: Request, resp: Response):
    token = request.cookies.get(COOKIE_NAME)
    if token:
        db.delete_session(token)
    resp.delete_cookie(COOKIE_NAME)
    return {"ok": True}

@router.get("/me")
def me(user=Depends(current_user)):
    return {"email": user["email"], "is_verified": bool(user["is_verified"]), "created_at": user["created_at"], "preferred_locale": user["preferred_locale"]}

@router.put('/locale')
def update_locale(body: models.LocaleIn, user=Depends(current_user)):
    db.update_preferred_locale(user['id'], body.locale)
    return {'locale': body.locale}

@router.post("/change-password")
def change_password(body: models.ChangePasswordIn, user=Depends(current_user)):
    if not sec.verify_password(body.current_password, user["password_hash"]):
        raise HTTPException(status_code=400, detail="Current password is incorrect")
    db.update_password(user["id"], sec.hash_password(body.new_password))
    db.delete_user_sessions(user["id"])
    return {"ok": True, "message": "Password updated. Please sign in again."}
