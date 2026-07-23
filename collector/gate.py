# -*- coding: utf-8 -*-
"""Legacy routing compatibility for the 3.0 study preflight.

This module no longer decides which research topics, brands, categories, or
platforms are allowed. New research questions proceed to the authenticated
study preflight, where source intent is handled without an external call.
"""

import re


CHAT_MSG = (
    "Hi, I’m Market Pilot. Ask a research question to create a study plan, "
    "or contact us at contact@renlab.ai."
)
_GREETINGS = frozenset(
    {
        "你好",
        "您好",
        "hi",
        "hello",
        "嗨",
        "哈喽",
        "在吗",
        "你是谁",
        "你能做什么",
        "谢谢",
        "help",
        "帮助",
        "怎么用",
        "测试一下",
        "test",
    }
)


def _normalized_chat_text(query):
    return re.sub(r"[\s!！?？,.，。]+", "", (query or "").strip().casefold())


def _is_chat(query):
    normalized = _normalized_chat_text(query)
    if not normalized:
        return True
    return normalized in {
        re.sub(r"[\s!！?？,.，。]+", "", greeting.casefold())
        for greeting in _GREETINGS
    }


def route(query):
    """Route only greetings to chat; every research query needs a plan."""

    if _is_chat(query):
        return {"kind": "chat", "message": CHAT_MSG}
    return {"kind": "plan_required", "message": None}


def tier1(query):
    """Legacy compatibility: no research subject is rejected."""

    del query
    return "pass"


def scope_gate(query, tier2_fn=None):
    """Legacy compatibility that never calls the historical provider gate."""

    del query, tier2_fn
    return {"pass": True, "tier": 1, "message": None}
