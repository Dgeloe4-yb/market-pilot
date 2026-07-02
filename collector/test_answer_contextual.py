import answer


def check(name, cond):
    ok = bool(cond)
    print(f"{'PASS' if ok else 'FAIL'}  {name}")
    return ok


agent = {
    "nickname": "context user",
    "focus_points": ["brand"],
    "stance_signals": {},
    "grounding": "talked about brand image, not this exact query",
    "match_level": "contextual",
}

msgs = answer.build_messages(agent, "price cuts?")
checks = [
    check("contextual prompt marker", "match_level=contextual" in msgs[0]["content"]),
    check("contextual prompt inference mode", "low-confidence inference" in msgs[0]["content"]),
    check("contextual prompt requires query answer", "answer the user's query directly" in msgs[0]["content"]),
    check("contextual prompt bans no-interest escape", "do not say" in msgs[0]["content"] and "I have not paid attention" in msgs[0]["content"]),
]

raise SystemExit(0 if all(checks) else 1)
