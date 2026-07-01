import inspect

import gov3_run


def check(name, got, want):
    ok = got == want
    print(f"{'PASS' if ok else 'FAIL'}  {name}")
    if not ok:
        print(f"      got : {got!r}")
        print(f"      want: {want!r}")
    return ok


sig = inspect.signature(gov3_run.run_with_progress)
agents = [{"user_id": f"u{i}", "nickname": f"n{i}"} for i in range(5)]
direct = [agents[1], agents[3]]
panel = gov3_run.build_panel(agents, direct, 4)
checks = [
    check("final respondent count", gov3_run.FINAL_RESPONDENT_COUNT, 200),
    check("run_with_progress default sample", sig.parameters["sample"].default, 200),
    check("build_panel fills to target", len(panel), 4),
    check("build_panel keeps direct first", [a["user_id"] for a in panel[:2]], ["u1", "u3"]),
    check("build_panel labels direct", [a["match_level"] for a in panel[:2]], ["direct", "direct"]),
    check("build_panel labels contextual fill", [a["match_level"] for a in panel[2:]], ["contextual", "contextual"]),
]

raise SystemExit(0 if all(checks) else 1)
