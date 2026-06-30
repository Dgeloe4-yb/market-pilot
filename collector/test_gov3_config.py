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
checks = [
    check("final respondent count", gov3_run.FINAL_RESPONDENT_COUNT, 200),
    check("run_with_progress default sample", sig.parameters["sample"].default, 200),
]

raise SystemExit(0 if all(checks) else 1)
