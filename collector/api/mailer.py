# -*- coding: utf-8 -*-
"""发信适配器：默认走 Resend；无 key 时把链接打到控制台（开发用）。
测试通过 set_sender 注入假发信，不真发。"""
import os
import httpx

_BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FROM_ADDR = os.environ.get("MAIL_FROM", "noreply@marketpilot.worldon.ai")

def _read_key():
    env = os.environ.get("RESEND_API_KEY")
    if env:
        return env.strip()
    path = os.path.join(_BASE, "resend_key.txt")
    if os.path.exists(path):
        return open(path, encoding="utf-8").read().strip()
    return None

def _resend_send(to, subject, html):
    key = _read_key()
    if not key:
        print(f"[mailer:dev] (无 RESEND key) 发往 {to} | {subject}\n{html}")
        return
    r = httpx.post("https://api.resend.com/emails",
                   headers={"Authorization": f"Bearer {key}"},
                   json={"from": FROM_ADDR, "to": [to], "subject": subject, "html": html},
                   timeout=15)
    r.raise_for_status()

# 可被测试替换的发信函数
_sender = _resend_send

def set_sender(fn):
    """测试用：注入假发信，记录调用。"""
    global _sender
    _sender = fn

def send_verify(to, code, locale="en"):
    if locale == "zh-CN":
        _sender(to, "您的 Market Pilot 验证码",
                f'<p>您的验证码是 <b style="font-size:20px;letter-spacing:3px">{code}</b></p>'
                '<p>验证码将在 10 分钟后失效。如果不是您本人操作，请忽略此邮件。</p>')
        return
    _sender(to, "Your Market Pilot verification code",
            f'<p>Your verification code is <b style="font-size:20px;letter-spacing:3px">{code}</b></p>'
            '<p>This code expires in 10 minutes. If you did not request it, you can ignore this email.</p>')

def send_reset(to, code, locale="en"):
    if locale == "zh-CN":
        _sender(to, "您的 Market Pilot 密码重置验证码",
                f'<p>您的密码重置验证码是 <b style="font-size:20px;letter-spacing:3px">{code}</b></p>'
                '<p>验证码将在 10 分钟后失效。如果不是您本人操作，请忽略此邮件。</p>')
        return
    _sender(to, "Your Market Pilot password reset code",
            f'<p>Your password reset code is <b style="font-size:20px;letter-spacing:3px">{code}</b></p>'
            '<p>This code expires in 10 minutes. If you did not request it, you can ignore this email.</p>')
