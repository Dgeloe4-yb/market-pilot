# -*- coding: utf-8 -*-
"""密码哈希、随机 token、时间过期判断。"""
import secrets
from datetime import datetime, timedelta
import bcrypt

def hash_password(pw: str) -> str:
    return bcrypt.hashpw(pw.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")

def verify_password(pw: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(pw.encode("utf-8"), hashed.encode("utf-8"))
    except ValueError:
        return False

def new_token() -> str:
    return secrets.token_urlsafe(32)

def gen_code() -> str:
    """6 位数字验证码(允许前导 0)。"""
    return f"{secrets.randbelow(1000000):06d}"

def now_iso() -> str:
    return datetime.utcnow().isoformat()

def future_iso(hours: float) -> str:
    return (datetime.utcnow() + timedelta(hours=hours)).isoformat()

def is_expired(expires_at_iso: str) -> bool:
    return datetime.utcnow() > datetime.fromisoformat(expires_at_iso)

def normalize_email(email: str) -> str:
    return email.strip().lower()
