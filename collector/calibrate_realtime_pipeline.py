"""Generate one audited calibrated config from a completed real research run."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from research.calibration import (
    CalibrationError,
    calibrate,
    load_run_metrics,
    validate_review_labels,
)
from research.config import PipelineConfig, PipelineConfigError


_ROOT = Path(__file__).resolve().parent
_CANDIDATE_PATH = _ROOT / "config" / "realtime_pipeline.v2.json"


def _reject_constant(value: str):
    raise CalibrationError(f"non-finite JSON value is forbidden: {value}")


def _strict_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise CalibrationError("duplicate JSON keys are forbidden")
        result[key] = value
    return result


def _load_json(path: Path, kind: str):
    try:
        raw = path.read_bytes()
        return json.loads(
            raw.decode("utf-8"),
            parse_constant=_reject_constant,
            object_pairs_hook=_strict_object,
        ), raw
    except OSError as exc:
        raise CalibrationError(f"{kind} file is missing or unreadable") from exc
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise CalibrationError(f"{kind} file is not valid JSON") from exc


def _path_identity(path: Path) -> str:
    return os.path.normcase(os.path.abspath(str(path.resolve(strict=False))))


def _paths_alias(first: Path, second: Path) -> bool:
    if _path_identity(first) == _path_identity(second):
        return True
    if first.exists() and second.exists():
        try:
            return os.path.samefile(first, second)
        except OSError:
            return False
    return False


def _reject_output_collisions(output: Path, inputs: tuple[Path, ...]) -> None:
    if any(_paths_alias(output, source) for source in inputs):
        raise CalibrationError("output path must not alias any calibration input")


def _generated_at(clock: Callable[[], datetime]) -> str:
    value = clock()
    if value.tzinfo is None or value.utcoffset() is None:
        raise CalibrationError("calibration clock must return an aware datetime")
    return value.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def write_calibrated_config(
    *,
    db_path: str | Path,
    run_id: str,
    labels_path: str | Path,
    out_path: str | Path,
    candidate_path: str | Path = _CANDIDATE_PATH,
    clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
) -> Path:
    """Validate all inputs, then atomically publish one loadable config file."""

    labels_source = Path(labels_path)
    output = Path(out_path)
    candidate_source = Path(candidate_path)
    metrics_source = labels_source.parent / "calibration-metrics.json"
    _reject_output_collisions(
        output,
        (Path(db_path), labels_source, candidate_source, metrics_source),
    )
    if not isinstance(run_id, str) or not run_id.strip():
        raise CalibrationError("run id must be non-empty")
    if not output.parent.is_dir():
        raise CalibrationError("output directory must already exist")
    candidate, _candidate_bytes = _load_json(candidate_source, "candidate config")
    labels, labels_bytes = _load_json(labels_source, "labels")
    machine_metrics, _metrics_bytes = _load_json(
        metrics_source, "machine calibration metrics"
    )
    candidate_config = PipelineConfig._from_payload(candidate)
    if candidate_config.calibration_status != "candidate":
        raise CalibrationError("calibration requires a candidate config")
    validate_review_labels(db_path, run_id, labels)
    metrics = load_run_metrics(db_path, run_id, candidate, machine_metrics)
    calibrated = calibrate(
        metrics,
        labels,
        candidate,
        generated_at=_generated_at(clock),
        labels_sha256=hashlib.sha256(labels_bytes).hexdigest(),
    )

    temporary_path = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            suffix=".json",
            prefix=f".{output.name}.",
            dir=output.parent,
            delete=False,
        ) as handle:
            temporary_path = Path(handle.name)
            json.dump(calibrated, handle, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        PipelineConfig.load(str(temporary_path))
        os.replace(temporary_path, output)
        temporary_path = None
        return output
    finally:
        if temporary_path is not None and temporary_path.exists():
            temporary_path.unlink()


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--labels", required=True)
    parser.add_argument("--out", required=True)
    return parser


def main(argv=None) -> int:
    args = _parser().parse_args(argv)
    db_path = os.environ.get("APP_DB", str(_ROOT / "data" / "app.db"))
    try:
        output = write_calibrated_config(
            db_path=db_path,
            run_id=args.run_id,
            labels_path=args.labels,
            out_path=args.out,
        )
    except (CalibrationError, PipelineConfigError, OSError) as exc:
        print(f"calibration failed: {exc}", file=sys.stderr)
        return 2
    print(f"calibrated config written: {output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
