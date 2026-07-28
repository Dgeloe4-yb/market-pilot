"""Internal CLI for resuming one durable action-required research run."""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone

from api.db import DB_PATH
from research.recovery import InternalStudyRecovery
from research.repository import StudyRepository


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Resume one internally recoverable research run"
    )
    parser.add_argument("--run-id", required=True)
    return parser


def _now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def main(argv: list[str] | None = None) -> dict:
    args = _parser().parse_args(argv)
    result = InternalStudyRecovery(StudyRepository(DB_PATH)).resume(
        args.run_id,
        _now(),
    )
    return {
        "resumed": result is not None,
        "run_id": args.run_id,
        "status": result["status"] if result is not None else None,
    }


if __name__ == "__main__":
    print(json.dumps(main(), ensure_ascii=False, separators=(",", ":")))
