import json
import tempfile
from pathlib import Path

from research.config import ConfigNotCalibrated, PipelineConfig, PipelineConfigError


CANDIDATE_PATH = Path(__file__).parent / "config" / "realtime_pipeline.v1.json"


def check(name, got, want):
    ok = got == want
    print(f"{'PASS' if ok else 'FAIL'}  {name}")
    if not ok:
        print(f"      got : {got!r}")
        print(f"      want: {want!r}")
    return ok


def raises(error_type, action):
    try:
        action()
    except error_type:
        return True
    return False


def loads_modified(mutator):
    payload = json.loads(CANDIDATE_PATH.read_text(encoding="utf-8"))
    mutator(payload)
    with tempfile.NamedTemporaryFile(mode="w", suffix=".json", encoding="utf-8", delete=False) as handle:
        json.dump(payload, handle)
        path = Path(handle.name)
    try:
        return PipelineConfig.load(str(path))
    finally:
        path.unlink()


cfg = PipelineConfig.load(str(CANDIDATE_PATH))
checks = [
    check("version is candidate 1", cfg.config_version, "realtime-pipeline-v1-candidate-1"),
    check("target is 200", cfg.panel.target_size, 200),
    check("no pause state", "paused" in cfg.allowed_statuses, False),
    check("production rejects candidate", raises(ConfigNotCalibrated, lambda: cfg.assert_mode_allowed("production")), True),
    check("fixture accepts candidate", cfg.assert_mode_allowed("fixture"), None),
    check("integration accepts candidate", cfg.assert_mode_allowed("integration"), None),
    check("all tunables come from one file", cfg.raw_magic_number_paths(), []),
    check("unknown top-level key is rejected", raises(PipelineConfigError, lambda: loads_modified(lambda data: data.update(extra=True))), True),
    check("non-positive budget is rejected", raises(PipelineConfigError, lambda: loads_modified(lambda data: data["budget"].update(hard_model_calls=0))), True),
    check("wrong target size is rejected", raises(PipelineConfigError, lambda: loads_modified(lambda data: data["panel"].update(target_size=199))), True),
    check("duplicate status is rejected", raises(PipelineConfigError, lambda: loads_modified(lambda data: data.update(allowed_statuses=data["allowed_statuses"] + ["queued"]))), True),
    check("paused status is rejected", raises(PipelineConfigError, lambda: loads_modified(lambda data: data.update(allowed_statuses=data["allowed_statuses"] + ["paused"]))), True),
    check("boolean schema version is rejected", raises(PipelineConfigError, lambda: loads_modified(lambda data: data.update(schema_version=True))), True),
    check("NaN quality score is rejected", raises(PipelineConfigError, lambda: loads_modified(lambda data: data["quality"].update(minimum_score=float("nan")))), True),
    check("infinite quality score is rejected", raises(PipelineConfigError, lambda: loads_modified(lambda data: data["quality"].update(minimum_score=float("inf")))), True),
]

raise SystemExit(0 if all(checks) else 1)
