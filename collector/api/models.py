# -*- coding: utf-8 -*-
"""auth 接口的请求体模型（含校验）。"""
from pydantic import BaseModel, EmailStr, constr

class RegisterIn(BaseModel):
    email: EmailStr
    password: constr(min_length=8)

class LoginIn(BaseModel):
    email: EmailStr
    password: str

class ForgotIn(BaseModel):
    email: EmailStr

class ResetIn(BaseModel):
    token: str
    password: constr(min_length=8)

class ChangePasswordIn(BaseModel):
    current_password: str
    new_password: constr(min_length=8)
