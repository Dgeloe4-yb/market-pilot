# -*- coding: utf-8 -*-
"""auth 接口的请求体模型（含校验）。"""
from typing import Literal
from pydantic import BaseModel, ConfigDict, EmailStr, constr

class RegisterIn(BaseModel):
    email: EmailStr
    password: constr(min_length=8)
    locale: Literal['en', 'zh-CN'] = 'en'

class LoginIn(BaseModel):
    email: EmailStr
    password: str
    locale: Literal['en', 'zh-CN'] = 'en'

class SendCodeIn(BaseModel):
    email: EmailStr
    purpose: Literal["verify", "reset"]
    locale: Literal['en', 'zh-CN'] = 'en'

class VerifyCodeIn(BaseModel):
    email: EmailStr
    code: constr(pattern=r"^\d{6}$")

class ResetIn(BaseModel):
    email: EmailStr
    code: constr(pattern=r"^\d{6}$")
    password: constr(min_length=8)

class ChangePasswordIn(BaseModel):
    current_password: str
    new_password: constr(min_length=8)

class LocaleIn(BaseModel):
    locale: Literal['en', 'zh-CN']


class ConfirmStudyIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    idempotency_key: constr(min_length=16, max_length=128)
    execution_mode: Literal["fixture", "integration", "production"] = "production"
