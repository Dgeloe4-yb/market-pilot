import json
import tempfile
from pathlib import Path

from research.config import ConfigNotCalibrated, PipelineConfig, PipelineConfigError


V1_PATH = Path(__file__).parent / "config" / "realtime_pipeline.v1.json"
V2_PATH = Path(__file__).parent / "config" / "realtime_pipeline.v2.json"
V3_PATH = Path(__file__).parent / "config" / "realtime_pipeline.v3.json"
V5_PATH = Path(__file__).parent / "config" / "realtime_pipeline.v5.json"
CANDIDATE_PATH = V1_PATH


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


def loads_runtime_modified(mutator):
    payload = json.loads(CANDIDATE_PATH.read_text(encoding="utf-8"))
    mutator(payload)
    with tempfile.NamedTemporaryFile(mode="w", suffix=".json", encoding="utf-8", delete=False) as handle:
        json.dump(payload, handle)
        path = Path(handle.name)
    try:
        return PipelineConfig.load_runtime({"MP_RESEARCH_CONFIG_PATH": str(path)})
    finally:
        path.unlink()


def make_calibrated(data):
    data.update(
        calibration_status="calibrated",
        config_version="realtime-pipeline-v1-calibrated-test",
        calibrated_from_run_id="run-real-001",
        metrics_sha256="a" * 64,
        labels_sha256="b" * 64,
        generated_at="2026-07-24T01:02:03.456789Z",
    )


cfg = PipelineConfig.load(str(CANDIDATE_PATH))
try:
    v2_cfg = PipelineConfig.load(str(V2_PATH))
except PipelineConfigError:
    v2_cfg = None
try:
    v3_cfg = PipelineConfig.load(str(V3_PATH))
except PipelineConfigError:
    v3_cfg = None
try:
    v5_cfg = PipelineConfig.load(str(V5_PATH))
except (OSError, PipelineConfigError):
    v5_cfg = None
checks = [
    check("version is candidate 3", cfg.config_version, "realtime-pipeline-v1-candidate-3"),
    check("v1 remains readable", cfg.schema_version, 1),
    check("v2 config loads", v2_cfg is not None, True),
    check(
        "v2 failure-boundary config has a new claim version",
        getattr(v2_cfg, "config_version", None),
        "realtime-pipeline-v2-candidate-2",
    ),
    check(
        "v2 direction limit",
        getattr(getattr(v2_cfg, "query_planner", None), "max_directions", None),
        5,
    ),
    check(
        "v2 dimension limit",
        getattr(
            getattr(v2_cfg, "query_planner", None),
            "max_persona_dimensions",
            None,
        ),
        8,
    ),
    check(
        "v2 profile batch limit",
        getattr(
            getattr(v2_cfg, "candidate_profile", None),
            "max_candidates_per_batch",
            None,
        ),
        8,
    ),
    check(
        "v2 breadth posts",
        getattr(
            getattr(v2_cfg, "scheduler", None),
            "initial_posts_per_direction",
            None,
        ),
        2,
    ),
    check(
        "v2 post target",
        getattr(getattr(v2_cfg, "scheduler", None), "post_probe_target", None),
        10,
    ),
    check(
        "v2 initial comment pages",
        getattr(
            getattr(v2_cfg, "scheduler", None),
            "max_initial_comment_pages_per_post",
            None,
        ),
        3,
    ),
    check(
        "v2 total comment pages",
        getattr(
            getattr(v2_cfg, "scheduler", None),
            "max_comment_pages_per_post",
            None,
        ),
        5,
    ),
    check(
        "v2 run post cap",
        getattr(getattr(v2_cfg, "scheduler", None), "max_posts_per_run", None),
        30,
    ),
    check("target is 200", cfg.panel.target_size, 200),
    check("query planner max tokens is versioned", cfg.query_planner.max_tokens, 1800),
    check("collection time limit is versioned", cfg.collection.time_limit_seconds, 1800),
    check("low-yield floor is versioned", cfg.collection.minimum_new_personas_per_round, 1),
    check("relevance max tokens is versioned", cfg.collection.relevance_max_tokens, 160),
    check("committed valid Persona limit is 200", cfg.collection.valid_persona_limit, 200),
    check("effective committed Persona limit is 200", cfg.valid_persona_limit, 200),
    check(
        "local valid Persona limit 10 is accepted",
        loads_modified(
            lambda data: data["collection"].update(valid_persona_limit=10)
        ).valid_persona_limit,
        10,
    ),
    check(
        "valid Persona limit above panel maximum is rejected",
        raises(
            PipelineConfigError,
            lambda: loads_modified(
                lambda data: data["collection"].update(valid_persona_limit=201)
            ),
        ),
        True,
    ),
    check(
        "runtime config uses explicit path",
        loads_runtime_modified(
            lambda data: data.update(config_version="local-ten-test")
        ).config_version,
        "local-ten-test",
    ),
    check(
        "v3 config loads",
        v3_cfg is not None,
        True,
    ),
    check(
        "v3 bounded-frontier config has a new claim version",
        getattr(v3_cfg, "config_version", None),
        "realtime-pipeline-v3-bounded-frontier-1",
    ),
    check(
        "v3 first pass fetches one comment page",
        getattr(
            getattr(v3_cfg, "scheduler", None),
            "max_initial_comment_pages_per_post",
            None,
        ),
        1,
    ),
    check(
        "v3 rednote has no in-client retry setting",
        hasattr(getattr(v3_cfg, "rednote", None), "max_retries"),
        False,
    ),
    check(
        "v3 keeps model retries for non-collecting stages",
        getattr(getattr(v3_cfg, "model", None), "max_retries", None),
        2,
    ),
    check(
        "v3 initial backoff",
        getattr(getattr(v3_cfg, "resilience", None), "initial_backoff_seconds", None),
        30,
    ),
    check(
        "v3 maximum backoff",
        getattr(getattr(v3_cfg, "resilience", None), "max_backoff_seconds", None),
        600,
    ),
    check(
        "v3 circuit threshold",
        getattr(getattr(v3_cfg, "resilience", None), "circuit_failure_threshold", None),
        3,
    ),
    check(
        "v3 circuit window",
        getattr(getattr(v3_cfg, "resilience", None), "circuit_window_seconds", None),
        60,
    ),
    check(
        "v3 retry-after ceiling",
        getattr(getattr(v3_cfg, "resilience", None), "max_retry_after_seconds", None),
        600,
    ),
    check(
        "ordinary runtime remains v3 until the v5 runtime is complete",
        PipelineConfig.load_runtime({}).config_version,
        getattr(v3_cfg, "config_version", "missing-v3"),
    ),
    check("v5 config loads", v5_cfg is not None, True),
    check("v5 schema version", getattr(v5_cfg, "schema_version", None), 5),
    check(
        "v5 tikhub hard cost is seven dollars in microusd",
        getattr(getattr(v5_cfg, "live_budget", None), "hard_tikhub_cost_microusd", None),
        7_000_000,
    ),
    check(
        "v5 cost currency is USD",
        getattr(getattr(v5_cfg, "live_budget", None), "currency", None),
        "USD",
    ),
    check(
        "v5 requires certified request maximums",
        getattr(getattr(v5_cfg, "live_budget", None), "provider_spend_guard_mode", None),
        "certified_request_maximum",
    ),
    check(
        "v5 post threshold is explicitly soft",
        getattr(getattr(v5_cfg, "scheduler", None), "soft_posts_per_run", None),
        30,
    ),
    check(
        "v5 time threshold is explicitly soft",
        getattr(getattr(v5_cfg, "collection", None), "soft_time_limit_seconds", None),
        1800,
    ),
    check(
        "v5 has no tikhub call-count hard stop",
        hasattr(getattr(v5_cfg, "budget", None), "hard_provider_calls"),
        False,
    ),
    check(
        "v5 has no deepseek call-count hard stop",
        hasattr(getattr(v5_cfg, "budget", None), "hard_model_calls"),
        False,
    ),
    check(
        "v5 has no deepseek input-token run hard stop",
        hasattr(getattr(v5_cfg, "budget", None), "hard_input_tokens"),
        False,
    ),
    check(
        "v5 has no deepseek output-token run hard stop",
        hasattr(getattr(v5_cfg, "budget", None), "hard_output_tokens"),
        False,
    ),
    check("response max tokens is versioned", cfg.model.response_max_tokens, 700),
    check("response temperature is versioned", cfg.model.response_temperature, 0.2),
    check("report max tokens is versioned", cfg.model.report_max_tokens, 4000),
    check("report temperature is versioned", cfg.model.report_temperature, 0.2),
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
    check("missing schema version is a config error", raises(PipelineConfigError, lambda: loads_modified(lambda data: data.pop("schema_version"))), True),
    check("missing calibration status is a config error", raises(PipelineConfigError, lambda: loads_modified(lambda data: data.pop("calibration_status"))), True),
    check("unknown calibration status is a config error", raises(PipelineConfigError, lambda: loads_modified(lambda data: data.update(calibration_status="reviewed"))), True),
    check("NaN quality score is rejected", raises(PipelineConfigError, lambda: loads_modified(lambda data: data["quality"].update(minimum_score=float("nan")))), True),
    check("infinite quality score is rejected", raises(PipelineConfigError, lambda: loads_modified(lambda data: data["quality"].update(minimum_score=float("inf")))), True),
    check("zero response temperature is rejected", raises(PipelineConfigError, lambda: loads_modified(lambda data: data["model"].update(response_temperature=0))), True),
    check("valid calibrated audit loads", loads_modified(make_calibrated).calibrated_from_run_id, "run-real-001"),
    check("calibrated metrics digest loads", loads_modified(make_calibrated).metrics_sha256, "a" * 64),
    check("calibrated labels digest loads", loads_modified(make_calibrated).labels_sha256, "b" * 64),
    check("calibrated UTC timestamp loads", loads_modified(make_calibrated).generated_at, "2026-07-24T01:02:03.456789Z"),
    check("calibrated requires every audit field", raises(PipelineConfigError, lambda: loads_modified(lambda data: (make_calibrated(data), data.pop("labels_sha256")))), True),
    check("calibrated rejects bad metrics digest", raises(PipelineConfigError, lambda: loads_modified(lambda data: (make_calibrated(data), data.update(metrics_sha256="A" * 64)))), True),
    check("calibrated rejects blank run id", raises(PipelineConfigError, lambda: loads_modified(lambda data: (make_calibrated(data), data.update(calibrated_from_run_id=" ")))), True),
    check("calibrated rejects non-UTC timestamp", raises(PipelineConfigError, lambda: loads_modified(lambda data: (make_calibrated(data), data.update(generated_at="2026-07-24T09:02:03+08:00")))), True),
    check("candidate rejects calibration audit", raises(PipelineConfigError, lambda: loads_modified(lambda data: data.update(calibrated_from_run_id="run-real-001", metrics_sha256="a" * 64, labels_sha256="b" * 64, generated_at="2026-07-24T01:02:03Z"))), True),
    check("calibrated richness zero is accepted", loads_modified(lambda data: (make_calibrated(data), data["quality"].update(richness_weight=0))).quality.richness_weight, 0),
    check("candidate richness zero is accepted", loads_modified(lambda data: data["quality"].update(richness_weight=0)).quality.richness_weight, 0),
    check("only richness may be zero", raises(PipelineConfigError, lambda: loads_modified(lambda data: data["quality"].update(expression_weight=0))), True),
]

raise SystemExit(0 if all(checks) else 1)
