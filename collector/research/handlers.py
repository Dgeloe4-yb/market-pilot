"""Production step handlers for the realtime research pipeline."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import json
import sqlite3
from typing import Any, Callable

from .collector_service import (
    COLLECTING_ENVELOPE_SCHEMA_VERSION,
    CollectionCheckpoint,
    CollectionResult,
    RealtimeCollector,
)
from .evidence import EvidenceService
from .model_client import ModelClient
from .panel import (
    NoValidPersona,
    PanelBuilder,
    PanelConfigurationMismatch,
    RequiredPersonaUnavailable,
)
from .personas import PersonaService, load_identity_projection_context
from .pipeline import (
    StepActionRequired,
    StepContext,
    StepFailure,
    StepHandler,
    StepResult,
    StepRetry,
)
from .projection import project_report
from .query_planner import (
    PLANNER_VALIDATION_CODES,
    PlannerOutputInvalid,
    QueryPlan,
    QueryPlanner,
    restore_query_plan,
)
from .rednote_client import REDnoteClient
from .repository import FrozenPlanMismatch
from .resilience import closed_circuit, next_retry_at
from .reporting import (
    ReportComposer,
    _synthesis_checkpoint,
    persist_report_version,
)
from .responses import ResponseService


_ENVELOPE_FIELDS = {
    "schema_version",
    "query_plan",
    "collection_checkpoint",
}
_PLAN_FIELDS = {
    "research_question",
    "requested_sources",
    "target_constraints",
    "persona_dimension_schema",
    "search_directions",
}
_PLANNER_RETRY_FIELDS = {
    "schema_version",
    "kind",
    "retry_cycle",
    "validation_codes",
}


def _planner_retry_checkpoint(error: PlannerOutputInvalid) -> dict[str, Any]:
    return {
        "schema_version": 1,
        "kind": "query_planner_retry",
        "retry_cycle": error.next_retry_cycle,
        "validation_codes": list(error.validation_codes),
    }


def _restore_planner_retry_checkpoint(value: Any) -> int:
    if not isinstance(value, dict) or set(value) != _PLANNER_RETRY_FIELDS:
        raise ValueError("planner retry checkpoint fields are invalid")
    if value["schema_version"] != 1 or type(value["schema_version"]) is not int:
        raise ValueError("planner retry checkpoint schema is invalid")
    if value["kind"] != "query_planner_retry":
        raise ValueError("planner retry checkpoint kind is invalid")
    retry_cycle = value["retry_cycle"]
    codes = value["validation_codes"]
    if type(retry_cycle) is not int or retry_cycle < 0:
        raise ValueError("planner retry cycle is invalid")
    if (
        not isinstance(codes, list)
        or len(codes) != 3
        or any(code not in PLANNER_VALIDATION_CODES for code in codes)
    ):
        raise ValueError("planner validation codes are invalid")
    return retry_cycle


@dataclass(frozen=True)
class HandlerDependencies:
    repository: Any
    clock: Any
    model_client_factory: Callable[[str, str], Any]
    rednote_client_factory: Callable[[str, str], Any]
    query_planner_factory: Callable[[Any, str], Any]
    evidence_service_factory: Callable[[], Any]
    persona_service_factory: Callable[[], Any]
    collector_factory: Callable[..., Any]
    enable_m3: bool = False

    def __post_init__(self) -> None:
        factories = (
            self.model_client_factory,
            self.rednote_client_factory,
            self.query_planner_factory,
            self.evidence_service_factory,
            self.persona_service_factory,
            self.collector_factory,
        )
        if self.repository is None or self.clock is None:
            raise ValueError("handler repository and clock are required")
        if any(not callable(factory) for factory in factories):
            raise TypeError("handler dependency factories must be callable")
        if type(self.enable_m3) is not bool:
            raise TypeError("enable_m3 must be a bool")


def build_default_dependencies(repo, config, clock) -> HandlerDependencies:
    """Build lazy production dependencies without performing provider I/O."""

    def model_client(run_id, stage):
        return ModelClient(
            repository=repo,
            config=config,
            study_run_id=run_id,
            stage=stage,
            now=clock.now,
        )

    def rednote_client(run_id, stage):
        return REDnoteClient(
            repository=repo,
            config=config,
            study_run_id=run_id,
            stage=stage,
            now=clock.now,
        )

    def query_planner(model, run_id):
        return QueryPlanner(
            model,
            study_run_id=run_id,
            max_directions=config.query_planner.max_directions,
            max_persona_dimensions=(
                config.query_planner.max_persona_dimensions
            ),
            max_tokens=config.query_planner.max_tokens,
        )

    return HandlerDependencies(
        repository=repo,
        clock=clock,
        model_client_factory=model_client,
        rednote_client_factory=rednote_client,
        query_planner_factory=query_planner,
        evidence_service_factory=lambda: EvidenceService(repo.db_path),
        persona_service_factory=lambda: PersonaService(repo.db_path),
        collector_factory=lambda **kwargs: RealtimeCollector(**kwargs),
        enable_m3=True,
    )


def _required_text(value: Any, field_name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field_name} must be a non-empty string")
    return value.strip()


def _canonical_time(value: Any) -> str:
    if isinstance(value, datetime):
        parsed = value
    elif isinstance(value, str):
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    else:
        raise ValueError("handler clock must return an aware ISO value")
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError("handler clock must include a timezone")
    return parsed.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _serialize_plan(plan: QueryPlan) -> dict[str, Any]:
    if not isinstance(plan, QueryPlan):
        raise TypeError("query planner must return QueryPlan")
    return {
        "research_question": plan.research_question,
        "requested_sources": [
            {
                "platform": source.platform,
                "is_evidence_source": source.is_evidence_source,
            }
            for source in plan.requested_sources
        ],
        "target_constraints": [
            {
                "field": constraint.field,
                "operator": constraint.operator,
                "value": constraint.value,
            }
            for constraint in plan.target_constraints
        ],
        "persona_dimension_schema": [
            {
                "key": dimension.key,
                "label": dimension.label,
                "description": dimension.description,
                "value_type": dimension.value_type,
                "evidence_rule": dimension.evidence_rule,
                "allow_na": dimension.allow_na,
            }
            for dimension in plan.persona_dimension_schema
        ],
        "search_directions": [
            {
                "direction_id": direction.direction_id,
                "keyword": direction.keyword,
                "intent_internal": direction.intent_internal,
                "expected_signal_internal": (
                    direction.expected_signal_internal
                ),
                "initial_priority": direction.initial_priority,
            }
            for direction in plan.search_directions
        ],
    }


def _deserialize_plan(
    payload: Any,
    frozen_plan: dict,
    max_directions: int,
    max_persona_dimensions: int,
) -> QueryPlan:
    if not isinstance(payload, dict) or set(payload) != _PLAN_FIELDS:
        raise ValueError("query plan fields do not match the v2 contract")
    return restore_query_plan(
        payload,
        _required_text(
            frozen_plan.get("research_question"), "frozen research question"
        ),
        max_directions,
        max_persona_dimensions,
    )


def _envelope(plan: QueryPlan, checkpoint: CollectionCheckpoint) -> dict:
    return {
        "schema_version": COLLECTING_ENVELOPE_SCHEMA_VERSION,
        "query_plan": _serialize_plan(plan),
        "collection_checkpoint": checkpoint.to_dict(),
    }


def _restore_envelope(
    payload: Any,
    frozen_plan: dict,
    max_directions: int,
    max_persona_dimensions: int,
):
    if not isinstance(payload, dict) or set(payload) != _ENVELOPE_FIELDS:
        raise ValueError("collecting checkpoint envelope fields do not match v3")
    if (
        type(payload["schema_version"]) is not int
        or payload["schema_version"] != COLLECTING_ENVELOPE_SCHEMA_VERSION
    ):
        raise ValueError("unsupported collecting checkpoint schema version")
    plan = _deserialize_plan(
        payload["query_plan"],
        frozen_plan,
        max_directions,
        max_persona_dimensions,
    )
    checkpoint = CollectionCheckpoint.from_dict(
        payload["collection_checkpoint"],
    )
    planned_ids = {direction.direction_id for direction in plan.search_directions}
    history_ids = {
        item["direction_id"] for item in checkpoint.direction_history
    }
    if checkpoint.schema_version != 4 or not planned_ids <= history_ids:
        raise ValueError(
            "collecting checkpoint is not compatible with the frozen plan"
        )
    return plan, checkpoint


def _initial_checkpoint(plan: QueryPlan, now: Any) -> CollectionCheckpoint:
    direction_ids = [direction.direction_id for direction in plan.search_directions]
    return CollectionCheckpoint(
        schema_version=4,
        direction_state={
            direction_id: {
                "search_cursor": None,
                "search_pages": 0,
                "discovered_post_ids": [],
                "attempted_post_ids": [],
                "processed_post_ids": [],
                "frontier_post_ids": [],
                "frontier_has_more": False,
                "provider_calls": 0,
                "usable_unique_personas": 0,
                "source_exhausted": False,
            }
            for direction_id in direction_ids
        },
        post_state={},
        observed_account_ids=(),
        candidate_profile_state={},
        provisional_persona_ids=(),
        processed_post_count=0,
        comment_page_count=0,
        provider_calls_made=0,
        model_calls_made=0,
        recoverable_content_failure_count=0,
        safe_source_observation_count=0,
        stop_reason=None,
        started_at=_canonical_time(now),
        direction_history=tuple(
            {
                "direction_id": direction.direction_id,
                "keyword": direction.keyword,
                "priority": direction.initial_priority,
                "status": "active",
            }
            for direction in plan.search_directions
        ),
        work_unit_state={
            f"search:{direction.direction_id}:0": {
                "kind": "search",
                "status": "ready",
                "retry_cycle": 0,
                "transient_failure_count": 0,
                "next_retry_at": None,
                "last_safe_failure_class": None,
            }
            for direction in plan.search_directions
        },
        provider_circuit_state={
            "tikhub": closed_circuit(),
            "deepseek": closed_circuit(),
        },
        expansion_round=0,
        planner_exhausted=False,
    )


def _assert_config_version(ctx: StepContext) -> None:
    plan_version = ctx.plan.get("config_version")
    run_version = ctx.run.get("config_version")
    config_version = getattr(ctx.config, "config_version", None)
    if (
        not isinstance(plan_version, str)
        or not plan_version
        or plan_version != run_version
        or plan_version != config_version
    ):
        raise ValueError(
            "run, frozen plan, and active pipeline config versions must match"
        )


def _completed_checkpoint(repo, run_id: str, step_name: str) -> dict[str, Any]:
    step = repo.get_step(run_id, step_name)
    if step is None or step.get("status") != "completed":
        raise ValueError(f"{step_name} requires its preceding completed assets")
    checkpoint = step.get("checkpoint")
    if not isinstance(checkpoint, dict):
        raise ValueError(f"{step_name} checkpoint must be an object")
    return checkpoint


def _identifier_list(value: Any, field_name: str) -> list[str]:
    if not isinstance(value, list):
        raise ValueError(f"{field_name} must be a list")
    result = []
    for item in value:
        if not isinstance(item, str) or not item.strip():
            raise ValueError(f"{field_name} must contain non-empty strings")
        result.append(item)
    if len(result) != len(set(result)):
        raise ValueError(f"{field_name} must not contain duplicates")
    return result


def _panel_checkpoint(snapshot) -> dict[str, Any]:
    return {
        "schema_version": 1,
        "panel_snapshot_id": snapshot.id,
        "target_size": snapshot.target_size,
        "actual_size": snapshot.actual_size,
        "config_version": snapshot.config_version,
    }


def _panel_failure_checkpoint() -> dict[str, Any]:
    return {
        "schema_version": 1,
        "source_step": "screening",
    }


def _response_checkpoint(summary) -> dict[str, Any]:
    return {
        "schema_version": 1,
        "panel_snapshot_id": summary.panel_snapshot_id,
        "total_count": summary.total_count,
        "success_count": summary.success_count,
        "technical_failure_count": summary.technical_failure_count,
        "pending_count": summary.pending_count,
        "successful_response_ids": list(summary.successful_response_ids),
        "failed_response_ids": list(summary.failed_response_ids),
    }


def _report_sensitive_context(db_path: str, panel_snapshot_id: str) -> dict[str, Any]:
    con = sqlite3.connect(db_path)
    con.row_factory = sqlite3.Row
    try:
        rows = con.execute(
            "SELECT m.persona_version_id,m.persona_type,p.source_platform,"
            "p.source_account_id,v.profile_json FROM study_panel_members m "
            "JOIN personas p ON p.id=m.persona_id "
            "JOIN persona_versions v ON v.id=m.persona_version_id "
            "WHERE m.panel_snapshot_id=? ORDER BY m.panel_member_id",
            (panel_snapshot_id,),
        ).fetchall()
        accounts = []
        for row in rows:
            try:
                profile = json.loads(row["profile_json"])
            except (TypeError, json.JSONDecodeError):
                profile = {}
            accounts.append(
                {
                    "source_account_id": row["source_account_id"],
                    "profile": profile if isinstance(profile, dict) else {},
                }
            )
            identity_context = load_identity_projection_context(
                con,
                persona_version_id=row["persona_version_id"],
                persona_type=row["persona_type"],
                source_platform=row["source_platform"],
                source_account_id=row["source_account_id"],
            )
            for account in identity_context.get("accounts", []):
                if account not in accounts:
                    accounts.append(account)
    finally:
        con.close()
    return {"accounts": accounts}


class _EnvelopeRepository:
    """Wrap collector checkpoint writes without exposing SQLite to handlers."""

    def __init__(self, repo, plan):
        self._repo = repo
        self._plan = plan

    def __getattr__(self, name):
        return getattr(self._repo, name)

    def save_step_checkpoint(self, run_id, step_name, checkpoint, now):
        if step_name != "collecting":
            raise ValueError("M2 collector may only checkpoint collecting")
        collection = CollectionCheckpoint.from_dict(checkpoint)
        return self._repo.save_step_checkpoint(
            run_id, step_name, _envelope(self._plan, collection), now
        )


def build_handlers(deps: HandlerDependencies) -> dict[str, StepHandler]:
    if not isinstance(deps, HandlerDependencies):
        raise TypeError("deps must be HandlerDependencies")

    def collecting(ctx: StepContext) -> StepResult:
        if ctx.config.schema_version not in {3, 5}:
            raise FrozenPlanMismatch(
                "unsupported realtime schema is read-only and cannot use the scheduler"
            )
        _assert_config_version(ctx)
        if ctx.repo is not deps.repository:
            raise ValueError("handler repository differs from worker repository")
        if (
            ctx.run.get("status") != "collecting"
            or ctx.run.get("current_step") != "collecting"
            or ctx.run.get("execution_mode") not in {"production", "integration"}
        ):
            raise ValueError("collecting handler requires a real collecting run")
        raw_checkpoint = ((ctx.run.get("step") or {}).get("checkpoint"))
        planner_retry = (
            isinstance(raw_checkpoint, dict)
            and raw_checkpoint.get("kind") == "query_planner_retry"
        )
        if raw_checkpoint and not planner_retry:
            plan, checkpoint = _restore_envelope(
                raw_checkpoint,
                ctx.plan,
                ctx.config.query_planner.max_directions,
                ctx.config.query_planner.max_persona_dimensions,
            )
            deps.repository.save_persona_dimension_schema(
                ctx.run["id"],
                _serialize_plan(plan)["persona_dimension_schema"],
                deps.clock.now(),
            )
            model = None
        else:
            model = deps.model_client_factory(ctx.run["id"], "collecting")
            planner = deps.query_planner_factory(model, ctx.run["id"])
            retry_cycle = (
                _restore_planner_retry_checkpoint(raw_checkpoint)
                if planner_retry
                else 0
            )
            try:
                if retry_cycle:
                    plan = planner.plan(
                        ctx.plan["research_question"],
                        ctx.plan["output_locale"],
                        retry_cycle=retry_cycle,
                    )
                else:
                    plan = planner.plan(
                        ctx.plan["research_question"],
                        ctx.plan["output_locale"],
                    )
            except PlannerOutputInvalid as error:
                raise StepActionRequired(
                    "planner_output_invalid",
                    _planner_retry_checkpoint(error),
                ) from None
            plan = _deserialize_plan(
                _serialize_plan(plan),
                ctx.plan,
                ctx.config.query_planner.max_directions,
                ctx.config.query_planner.max_persona_dimensions,
            )
            checkpoint = _initial_checkpoint(plan, deps.clock.now())
            deps.repository.save_persona_dimension_schema(
                ctx.run["id"],
                _serialize_plan(plan)["persona_dimension_schema"],
                deps.clock.now(),
            )
            deps.repository.save_step_checkpoint(
                ctx.run["id"],
                "collecting",
                _envelope(plan, checkpoint),
                deps.clock.now(),
            )

        if model is None:
            model = deps.model_client_factory(ctx.run["id"], "collecting")
        planner = deps.query_planner_factory(model, ctx.run["id"])
        proxy = _EnvelopeRepository(deps.repository, plan)
        run = dict(ctx.run)
        run["step"] = dict(run.get("step") or {})
        run["step"]["checkpoint"] = checkpoint.to_dict()
        collection_context = StepContext(
            run=run,
            plan=ctx.plan,
            config=ctx.config,
            repo=proxy,
            worker_id=ctx.worker_id,
        )
        collector = deps.collector_factory(
            rednote_client=deps.rednote_client_factory(
                ctx.run["id"], "collecting"
            ),
            model_client=model,
            evidence_service=deps.evidence_service_factory(),
            persona_service=deps.persona_service_factory(),
            query_plan=plan,
            clock=deps.clock,
            feedback_planner=planner,
        )
        collection_result = collector.collect(collection_context)
        if not isinstance(collection_result, CollectionResult):
            raise TypeError("v3 collector must return CollectionResult")
        final_checkpoint = collection_result.checkpoint
        final_envelope = _envelope(plan, final_checkpoint)
        if collection_result.disposition == "retry_later":
            raise StepRetry(
                collection_result.public_code,
                final_envelope,
                collection_result.available_at,
            )
        if collection_result.disposition == "action_required":
            raise StepActionRequired(
                collection_result.public_code,
                final_envelope,
            )
        if final_checkpoint.stop_reason is None:
            raise ValueError("completed collection requires a stop reason")
        if collection_result.disposition not in {
            "target_reached",
            "evidence_exhausted",
        }:
            raise ValueError("collector returned an invalid completed disposition")
        return StepResult(final_envelope, "screening")

    def screening(ctx: StepContext) -> StepResult:
        if ctx.config.schema_version not in {3, 5}:
            raise FrozenPlanMismatch(
                "unsupported realtime schema is read-only and cannot use the scheduler"
            )
        _assert_config_version(ctx)
        if ctx.repo is not deps.repository:
            raise ValueError("handler repository differs from worker repository")
        if (
            ctx.run.get("status") != "screening"
            or ctx.run.get("current_step") != "screening"
            or ctx.run.get("execution_mode") not in {"production", "integration"}
        ):
            raise ValueError("screening handler requires a real screening run")
        collecting_step = deps.repository.get_step(ctx.run["id"], "collecting")
        if collecting_step is None or collecting_step.get("status") != "completed":
            raise ValueError("screening requires completed collecting assets")
        plan, checkpoint = _restore_envelope(
            collecting_step.get("checkpoint"),
            ctx.plan,
            ctx.config.query_planner.max_directions,
            ctx.config.query_planner.max_persona_dimensions,
        )
        if checkpoint.stop_reason is None:
            raise ValueError("screening requires a completed collection checkpoint")
        durable_assets = deps.repository.list_collection_asset_ids(
            ctx.run["id"]
        )
        validated = deps.repository.validate_collection_assets(
            ctx.run["id"],
            durable_assets["observation_ids"],
            durable_assets["persona_ids"],
            deps.clock.now(),
        )
        return StepResult(
            {
                "schema_version": 1,
                "source_step": "collecting",
                "collection_stop_reason": checkpoint.stop_reason,
                "query_plan": _serialize_plan(plan),
                "observation_ids": validated["observation_ids"],
                "persona_ids": validated["persona_ids"],
                "observation_count": validated["observation_count"],
                "persona_count": validated["persona_count"],
                "used_mock": False,
            },
            "building_panel",
        )

    handlers: dict[str, StepHandler] = {
        "collecting": collecting,
        "screening": screening,
    }
    if not deps.enable_m3:
        return handlers

    def building_panel(ctx: StepContext) -> StepResult:
        _assert_config_version(ctx)
        if ctx.repo is not deps.repository:
            raise ValueError("handler repository differs from worker repository")
        if (
            ctx.run.get("status") != "building_panel"
            or ctx.run.get("current_step") != "building_panel"
            or ctx.run.get("execution_mode") not in {"production", "integration"}
        ):
            raise ValueError(
                "building_panel handler requires a real building_panel run"
            )
        screening_checkpoint = _completed_checkpoint(
            deps.repository, ctx.run["id"], "screening"
        )
        if screening_checkpoint.get("used_mock") is not False:
            raise ValueError("formal panel input must explicitly exclude Mock data")
        discovered_persona_ids = _identifier_list(
            screening_checkpoint.get("persona_ids"), "screening persona_ids"
        )
        builder = PanelBuilder(
            deps.repository,
            ctx.config,
            clock=deps.clock,
            model_client=deps.model_client_factory(
                ctx.run["id"], "building_panel"
            ),
        )
        try:
            snapshot = builder.build(
                ctx.run["id"], ctx.plan, discovered_persona_ids
            )
        except NoValidPersona as failure:
            raise StepFailure(
                "no_valid_persona", _panel_checkpoint(failure.snapshot)
            ) from None
        except RequiredPersonaUnavailable:
            raise StepFailure(
                "required_persona_unavailable",
                _panel_failure_checkpoint(),
            ) from None
        except PanelConfigurationMismatch:
            raise StepFailure(
                "panel_configuration_mismatch",
                _panel_failure_checkpoint(),
            ) from None
        return StepResult(_panel_checkpoint(snapshot), "answering")

    def answering(ctx: StepContext) -> StepResult:
        _assert_config_version(ctx)
        if ctx.repo is not deps.repository:
            raise ValueError("handler repository differs from worker repository")
        if (
            ctx.run.get("status") != "answering"
            or ctx.run.get("current_step") != "answering"
            or ctx.run.get("execution_mode") not in {"production", "integration"}
        ):
            raise ValueError("answering handler requires a real answering run")
        panel_checkpoint = _completed_checkpoint(
            deps.repository, ctx.run["id"], "building_panel"
        )
        panel_snapshot_id = _required_text(
            panel_checkpoint.get("panel_snapshot_id"), "panel snapshot id"
        )
        service = ResponseService(
            deps.model_client_factory(ctx.run["id"], "answering"),
            now=deps.clock.now,
        )
        summary = service.answer_panel(ctx, panel_snapshot_id)
        checkpoint = _response_checkpoint(summary)
        if summary.pending_count:
            if deps.repository.is_cancel_requested(ctx.run["id"]):
                return StepResult(checkpoint, "synthesizing")
            step = ctx.run.get("step") or {}
            attempt_count = step.get("attempt_count", 0)
            if type(attempt_count) is not int or attempt_count < 0:
                raise ValueError("answering attempt count is invalid")
            raise StepRetry(
                "source_temporarily_unavailable",
                checkpoint,
                next_retry_at(
                    deps.clock.now(),
                    attempt_count + 1,
                    None,
                    ctx.config.resilience,
                ),
            )
        if summary.success_count == 0:
            raise StepFailure("no_successful_response", checkpoint)
        return StepResult(checkpoint, "synthesizing")

    def synthesizing(ctx: StepContext) -> StepResult:
        _assert_config_version(ctx)
        if ctx.repo is not deps.repository:
            raise ValueError("handler repository differs from worker repository")
        if (
            ctx.run.get("status") != "synthesizing"
            or ctx.run.get("current_step") != "synthesizing"
            or ctx.run.get("execution_mode") not in {"production", "integration"}
        ):
            raise ValueError(
                "synthesizing handler requires a real synthesizing run"
            )
        response_checkpoint = _completed_checkpoint(
            deps.repository, ctx.run["id"], "answering"
        )
        panel_snapshot_id = _required_text(
            response_checkpoint.get("panel_snapshot_id"), "panel snapshot id"
        )
        durable_responses = ReportComposer._load_durable_responses(
            deps.repository.db_path, ctx.run["id"], panel_snapshot_id
        )
        successful_responses = [
            response
            for response in durable_responses
            if response.get("response_status") == "success"
        ]
        technical_failure_count = sum(
            response.get("response_status") == "technical_failure"
            for response in durable_responses
        )
        if not successful_responses:
            raise StepFailure(
                "no_successful_response",
                {
                    "schema_version": 1,
                    "panel_snapshot_id": panel_snapshot_id,
                    "total_count": len(durable_responses),
                    "success_count": 0,
                    "technical_failure_count": technical_failure_count,
                    "pending_count": 0,
                    "successful_response_ids": [],
                    "failed_response_ids": [
                        response["id"]
                        for response in durable_responses
                        if response.get("response_status") == "technical_failure"
                    ],
                },
            )
        composer = ReportComposer(
            deps.model_client_factory(ctx.run["id"], "synthesizing")
        )
        report = composer.compose(ctx, successful_responses)
        projection = project_report(
            report.to_content(),
            ctx.plan["output_locale"],
            sensitive_context=_report_sensitive_context(
                deps.repository.db_path, panel_snapshot_id
            ),
        )
        report_id, report_version_id = persist_report_version(
            ctx, report, projection, now=deps.clock.now()
        )
        checkpoint = _synthesis_checkpoint(
            panel_snapshot_id=panel_snapshot_id,
            report_id=report_id,
            report_version_id=report_version_id,
            success_count=len(successful_responses),
            technical_failure_count=technical_failure_count,
        )
        return StepResult(checkpoint, "report_ready")

    handlers.update(
        {
            "building_panel": building_panel,
            "answering": answering,
            "synthesizing": synthesizing,
        }
    )
    return handlers
