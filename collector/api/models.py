# -*- coding: utf-8 -*-
"""auth 接口的请求体模型（含校验）。"""
from typing import Literal
from pydantic import BaseModel, EmailStr, constr

class RegisterIn(BaseModel):
    email: EmailStr
    password: constr(min_length=8)

class LoginIn(BaseModel):
    email: EmailStr
    password: str

class SendCodeIn(BaseModel):
    email: EmailStr
    purpose: Literal["verify", "reset"]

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
