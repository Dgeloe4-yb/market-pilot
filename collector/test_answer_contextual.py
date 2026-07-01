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
]

raise SystemExit(0 if all(checks) else 1)
