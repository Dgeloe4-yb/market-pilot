# -*- coding: utf-8 -*-
"""M2 collecting/screening handlers and production-path E2E tests.

Run with: python test_research_m2_e2e.py
"""

from __future__ import annotations

import gc
import copy
import hashlib
import json
import os
import sqlite3
import tempfile
import unittest
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import httpx

from research.collector_service import (
    CollectionCheckpoint,
    CollectionResult,
    RealtimeCollector,
)
from research.budget_authority import BudgetAuthority
from research.config import PipelineConfig
from research.evidence import EvidenceService
from research.errors import ProviderError
from research.handlers import (
    HandlerDependencies,
    _restore_planner_retry_checkpoint,
    build_handlers,
)
from research.model_client import ModelClient
from research.personas import PersonaService
from research.pipeline import (
    StepActionRequired,
    StepContext,
    StepFailure,
    StepRetry,
)
from research.query_planner import (
    PersonaDimension,
    PlannerOutputInvalid,
    QueryPlan,
    QueryPlanner,
    RequestedSource,
    SearchDirection,
)
from research.rednote_client import REDnoteClient
from research.repository import FrozenPlanMismatch, StudyRepository
from research.resilience import closed_circuit
from research.schema import apply_research_migrations
from research.worker import ResearchWorker, _load_handler_registry


NOW = "2026-07-23T08:00:00Z"
QUESTION = "研究咖啡订阅用户体验"
PLAN = {
    "research_question": QUESTION,
    "output_locale": "zh-CN",
    "config_version": "realtime-pipeline-v3-continuous-run-1",
}


class FixedClock:
    def __init__(self, value=NOW):
        self.value = value

    def now(self):
        return self.value


class PlannerRetryCheckpointTests(unittest.TestCase):
    def test_cached_initial_cycle_is_a_valid_recovery_checkpoint(self):
        retry_cycle = _restore_planner_retry_checkpoint(
            {
                "schema_version": 1,
                "kind": "query_planner_retry",
                "retry_cycle": 0,
                "validation_codes": ["invalid_field_type"] * 3,
            }
        )

        self.assertEqual(retry_cycle, 0)


class CountingPlanner:
    def __init__(self):
        self.calls = 0

    def plan(self, query, output_locale):
        self.calls += 1
        if (query, output_locale) != (QUESTION, "zh-CN"):
            raise AssertionError("planner received an unfrozen plan")
        return QueryPlan(
            research_question=QUESTION,
            requested_sources=(RequestedSource("rednote", True),),
            target_constraints=(),
            persona_dimension_schema=(
                PersonaDimension(
                    "usage_context",
                    "使用情境",
                    "本人在什么情境下使用",
                    "short_text",
                    "只依据本人公开表达",
                    True,
                ),
            ),
            search_directions=(
                SearchDirection(
                    "direction-1",
                    "咖啡 订阅体验",
                    "寻找订阅用户体验",
                    "体验、问题和选择理由",
                    1,
                ),
            ),
        )

    def expand(self, *_args, **_kwargs):
        return ()


class MalformedPlanner(CountingPlanner):
    def plan(self, query, output_locale):
        self.calls += 1
        return QueryPlan(
            research_question=QUESTION,
            requested_sources=(RequestedSource("rednote", True),),
            target_constraints=(),
            persona_dimension_schema=(),
            search_directions=(
                SearchDirection(
                    "direction-1",
                    "coffee subscription",
                    "bad",
                    "bad",
                    1,
                ),
            ),
        )


class RepairingInitialPlanner(CountingPlanner):
    def __init__(self):
        super().__init__()
        self.retry_cycles = []

    def plan(self, query, output_locale, retry_cycle=0):
        self.calls += 1
        self.retry_cycles.append(retry_cycle)
        if retry_cycle == 0:
            raise PlannerOutputInvalid(
                3,
                ("invalid_field_type",) * 3,
            )
        self.calls -= 1
        return super().plan(query, output_locale)


class RecordingCollector:
    def __init__(self, final_checkpoint):
        self.final_checkpoint = final_checkpoint
        self.seen_checkpoints = []

    def collect(self, ctx):
        persisted = ctx.repo.get_step(ctx.run["id"], "collecting")
        if persisted is None:
            raise AssertionError("query plan was not saved before collection")
        self.seen_checkpoints.append(ctx.run["step"]["checkpoint"])
        ctx.repo.save_step_checkpoint(
            ctx.run["id"],
            "collecting",
            self.final_checkpoint.to_dict(),
            NOW,
        )
        return CollectionResult(
            self.final_checkpoint.stop_reason,
            self.final_checkpoint,
        )


class InterruptAfterFirstSearch:
    def __init__(self, client, control):
        self.client = client
        self.control = control

    def __getattr__(self, name):
        return getattr(self.client, name)

    def search_posts(self, direction, cursor, call_key):
        result = self.client.search_posts(direction, cursor, call_key)
        if self.control["interrupt"]:
            self.control["interrupt"] = False
            raise KeyboardInterrupt("synthetic interruption after durable search")
        return result


class CheckpointThenRetryCollector:
    def collect(self, ctx):
        checkpoint = initial_checkpoint()
        checkpoint = CollectionCheckpoint(
            **{
                **checkpoint.__dict__,
                "rounds": 1,
            }
        )
        ctx.repo.save_step_checkpoint(
            ctx.run["id"], "collecting", checkpoint.to_dict(), NOW
        )
        raise ProviderError("timeout", True, "timeout")


class CheckpointThenProviderLeakCollector:
    def collect(self, ctx):
        checkpoint = replace(
            initial_checkpoint(),
            model_calls_made=1,
        )
        ctx.repo.save_step_checkpoint(
            ctx.run["id"], "collecting", checkpoint.to_dict(), NOW
        )
        raise ProviderError(
            "provider_unavailable", True, "provider_unavailable"
        )


class PausingCollector:
    def __init__(
        self,
        disposition,
        action_code="provider_payment_required",
    ):
        self.disposition = disposition
        self.action_code = action_code

    def collect(self, ctx):
        checkpoint = initial_checkpoint()
        ctx.repo.save_step_checkpoint(
            ctx.run["id"], "collecting", checkpoint.to_dict(), NOW
        )
        if self.disposition == "retry_later":
            return CollectionResult(
                "retry_later",
                checkpoint,
                available_at="2026-07-23T08:00:30Z",
                public_code="source_temporarily_unavailable",
            )
        return CollectionResult(
            "action_required",
            checkpoint,
            public_code=self.action_code,
        )


def create_database(path):
    con = sqlite3.connect(path)
    try:
        con.execute("PRAGMA foreign_keys=ON")
        con.execute(
            "CREATE TABLE app_users("
            "id INTEGER PRIMARY KEY,email TEXT UNIQUE NOT NULL,"
            "password_hash TEXT NOT NULL,is_verified INTEGER NOT NULL DEFAULT 0,"
            "created_at TEXT NOT NULL)"
        )
        con.execute(
            "INSERT INTO app_users(id,email,password_hash,is_verified,created_at) "
            "VALUES(1,'m2@example.invalid','fixture',1,?)",
            (NOW,),
        )
        con.commit()
        apply_research_migrations(con)
        resolved = Path(path).resolve()
        canonical_path_digest = hashlib.sha256(
            os.path.normcase(str(resolved)).encode("utf-8")
        ).hexdigest()
        con.execute(
            "INSERT INTO run_database_metadata("
            "singleton,database_instance_id,canonical_path_digest,"
            "schema_contract_version,created_at) VALUES(1,?,?,5,?)",
            (
                "m2-run-db-" + canonical_path_digest[:32],
                canonical_path_digest,
                NOW,
            ),
        )
        con.commit()
    finally:
        con.close()


def ready_production_run(
    repo, idempotency_key, plan=PLAN, *, execution_mode="production"
):
    draft = repo.create_draft(1, QUESTION, NOW)
    ready = repo.complete_preflight(
        1,
        draft["id"],
        "plan_ready",
        plan,
        None,
        NOW,
    )
    if ready is None:
        raise AssertionError("preflight did not freeze the M2 draft")
    if execution_mode == "fixture":
        return repo.confirm_draft(
            1, draft["id"], plan, idempotency_key, execution_mode, NOW
        )

    config_snapshot = {
        "config_version": plan["config_version"],
        "pipeline_schema_version": 5,
        "panel_target_size": 200,
        "provider_spend_guard_mode": "certified_request_maximum",
        "tikhub_hard_cap_microusd": 7_000_000,
    }

    def digest(value):
        payload = json.dumps(
            value,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        )
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()

    with tempfile.TemporaryDirectory() as authority_root:
        authority_now = "2026-07-23T08:00:00.000000Z"
        authority_path = Path(authority_root, "live-budget-authority.sqlite")
        manifest = {
            "database_instance_id": "m2-authority-" + digest(idempotency_key)[:24],
            "live_budget_scope_id": "m2-scope-" + digest(idempotency_key)[:24],
            "canonical_database_path": str(authority_path.resolve()),
            "hard_tikhub_cost_microusd": 7_000_000,
            "currency": "USD",
            "provider_spend_guard_mode": "certified_request_maximum",
        }
        authority = BudgetAuthority.open_verified(manifest, authority_now)
        pricing_version_id = "m2-pricing-" + digest(idempotency_key)[:24]
        con = sqlite3.connect(authority_path)
        try:
            con.execute(
                "INSERT INTO pricing_versions("
                "pricing_version_id,scope_id,artifact_digest,captured_at,valid_until,"
                "billing_account_id,plan_id,credential_fingerprint,"
                "provider_spend_guard_mode,created_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
                (
                    pricing_version_id,
                    manifest["live_budget_scope_id"],
                    digest({"pricing": pricing_version_id}),
                    authority_now,
                    "2026-07-23T10:00:00.000000Z",
                    "m2-billing",
                    "m2-plan",
                    digest({"credential": "m2"}),
                    "certified_request_maximum",
                    authority_now,
                ),
            )
            for operation in ("fetch_comments", "fetch_post", "search_posts"):
                con.execute(
                    "INSERT INTO pricing_operation_registrations("
                    "pricing_version_id,operation,http_method,endpoint,billing_sku,"
                    "request_shape_digest,certified_request_maximum_microusd) "
                    "VALUES(?,?,?,?,?,?,?)",
                    (
                        pricing_version_id,
                        operation,
                        "GET",
                        f"/m2/{operation}",
                        f"m2-{operation}",
                        digest({"operation": operation}),
                        1000,
                    ),
                )
            con.commit()
        finally:
            con.close()
        registration_id = authority.register_run_database_preflight(
            Path(repo.db_path).resolve(),
            digest(config_snapshot),
            pricing_version_id,
            authority_now,
        )
        intent_id = repo.prepare_study_creation_intent(
            user_id=1,
            draft_id=draft["id"],
            plan=plan,
            idempotency_key=idempotency_key,
            execution_mode=execution_mode,
            config_snapshot=config_snapshot,
            preflight_registration_id=registration_id,
            now=NOW,
            required_persona_ids=[],
            required_persona_limit=200,
            run_target_size=200,
        )
        receipt = authority.activate_run(intent_id, authority_now)
        return repo.promote_activated_study(
            intent_id,
            receipt["activation_receipt_id"],
            authority_now,
        )


def initial_checkpoint(*, stop_reason=None):
    return CollectionCheckpoint(
        schema_version=4,
        direction_state={
            "direction-1": {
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
        stop_reason=stop_reason,
        started_at=NOW,
        direction_history=(
            {
                "direction_id": "direction-1",
                "keyword": "鍜栧暋 璁㈤槄浣撻獙",
                "priority": 1,
                "status": "active",
            },
        ),
        work_unit_state={
            "search:direction-1:0": {
                "kind": "search",
                "status": "ready",
                "retry_cycle": 0,
                "transient_failure_count": 0,
                "next_retry_at": None,
                "last_safe_failure_class": None,
            }
        },
        provider_circuit_state={
            "tikhub": closed_circuit(),
            "deepseek": closed_circuit(),
        },
        expansion_round=0,
        planner_exhausted=False,
    )


def context(repo, run, config, checkpoint=None, plan=PLAN):
    current = dict(run)
    current["step"] = {"checkpoint": checkpoint}
    return StepContext(current, plan, config, repo, "worker-m2")


class V5HandlerCompatibilityTests(unittest.TestCase):
    def test_v5_runtime_can_collect_and_continue_to_screening(self):
        class FakeRepository:
            def __init__(self):
                self.steps = {}

            def save_persona_dimension_schema(self, *_args):
                return None

            def save_step_checkpoint(
                self, _run_id, step_name, checkpoint, _now
            ):
                self.steps[step_name] = {
                    "status": "in_progress",
                    "checkpoint": checkpoint,
                }

            def get_step(self, _run_id, step_name):
                return self.steps.get(step_name)

            def list_collection_asset_ids(self, _run_id):
                return {"observation_ids": [], "persona_ids": []}

            def validate_collection_assets(
                self, _run_id, observation_ids, persona_ids, _now
            ):
                return {
                    "observation_ids": observation_ids,
                    "persona_ids": persona_ids,
                    "observation_count": len(observation_ids),
                    "persona_count": len(persona_ids),
                }

        config = replace(PipelineConfig.load(), schema_version=5)
        repo = FakeRepository()
        planner = CountingPlanner()
        final = initial_checkpoint(stop_reason="evidence_exhausted")
        handlers = build_handlers(
            HandlerDependencies(
                repository=repo,
                clock=FixedClock(),
                model_client_factory=lambda _run_id, _stage: object(),
                rednote_client_factory=lambda _run_id, _stage: object(),
                query_planner_factory=lambda _model, _run_id: planner,
                evidence_service_factory=lambda: object(),
                persona_service_factory=lambda: object(),
                collector_factory=lambda **_kwargs: RecordingCollector(final),
            )
        )
        run = {
            "id": "v5-handler-run",
            "status": "collecting",
            "current_step": "collecting",
            "execution_mode": "integration",
            "config_version": config.config_version,
        }

        collected = handlers["collecting"](
            context(repo, run, config)
        )
        self.assertEqual(collected.next_status, "screening")
        repo.steps["collecting"] = {
            "status": "completed",
            "checkpoint": collected.checkpoint,
        }
        screening_run = {
            **run,
            "status": "screening",
            "current_step": "screening",
        }

        screened = handlers["screening"](
            context(repo, screening_run, config)
        )
        self.assertEqual(screened.next_status, "building_panel")


class HandlerContractTests(unittest.TestCase):
    def setUp(self):
        descriptor, self.path = tempfile.mkstemp(suffix=".db")
        os.close(descriptor)
        create_database(self.path)
        self.repo = StudyRepository(self.path)
        self.config = PipelineConfig.load(
            os.path.join(
                os.path.dirname(__file__),
                "config",
                "realtime_pipeline.v3.json",
            )
        )
        self.clock = FixedClock()
        self.run = ready_production_run(self.repo, "handler-contract")
        self.run = self.repo.claim_next("worker-m2", NOW, 60)

    def tearDown(self):
        gc.collect()
        for suffix in ("", "-wal", "-shm"):
            candidate = self.path + suffix
            if os.path.exists(candidate):
                os.remove(candidate)

    def dependencies(self, planner, collector):
        return HandlerDependencies(
            repository=self.repo,
            clock=self.clock,
            model_client_factory=lambda _run_id, _stage: object(),
            rednote_client_factory=lambda _run_id, _stage: object(),
            query_planner_factory=lambda _model, _run_id: planner,
            evidence_service_factory=lambda: object(),
            persona_service_factory=lambda: object(),
            collector_factory=lambda **_kwargs: collector,
        )

    def test_dimension_schema_is_idempotent_and_immutable(self):
        dimensions = ({
            "key": "usage_context",
            "label": "使用情境",
            "description": "本人在什么情境下使用",
            "value_type": "short_text",
            "evidence_rule": "只依据本人公开表达",
            "allow_na": True,
        },)

        first = self.repo.save_persona_dimension_schema(
            self.run["id"], dimensions, NOW
        )
        replayed = self.repo.save_persona_dimension_schema(
            self.run["id"], dimensions, NOW
        )

        self.assertEqual(first, replayed)
        changed = ({**dimensions[0], "label": "购买情境"},)
        with self.assertRaises(FrozenPlanMismatch):
            self.repo.save_persona_dimension_schema(
                self.run["id"], changed, NOW
            )

    def test_study_profile_is_separate_and_evidence_is_candidate_scoped(self):
        dimensions = ({
            "key": "usage_context",
            "label": "使用情境",
            "description": "本人在什么情境下使用",
            "value_type": "short_text",
            "evidence_rule": "只依据本人公开表达",
            "allow_na": True,
        },)
        self.repo.save_persona_dimension_schema(
            self.run["id"], dimensions, NOW
        )
        con = sqlite3.connect(self.path)
        try:
            con.execute(
                "INSERT INTO personas("
                "id,persona_type,source_platform,source_account_id,"
                "source_origin,availability_status,created_at,updated_at"
                ") VALUES('persona-profile','real','rednote','acct-profile',"
                "'realtime','active',?,?)",
                (NOW, NOW),
            )
            con.execute(
                "INSERT INTO persona_versions("
                "id,persona_id,version_no,profile_json,evidence_digest,"
                "quality_json,created_reason,created_at"
                ") VALUES('version-profile','persona-profile',1,'{\"stable_fields\":{"
                "\"source_platform\":\"rednote\"}}',?,'{}','real_evidence',?)",
                ("0" * 64, NOW),
            )
            con.commit()
        finally:
            con.close()
        self.repo.record_study_candidate(
            self.run["id"],
            "acct-profile",
            None,
            "accepted",
            "authentic_expression",
            {"allowed_evidence_refs": ["ev-own"]},
            None,
            "persona-profile",
            self.config,
            NOW,
        )
        values = ({
            "dimension_key": "usage_context",
            "value": "家里",
            "status": "evidenced",
            "confidence": "medium",
            "evidence_refs": ["ev-own"],
        },)

        profile = self.repo.upsert_study_persona_profile(
            self.run["id"],
            "acct-profile",
            "persona-profile",
            "version-profile",
            1,
            "thin",
            "unknown",
            values,
            ("ev-own",),
            NOW,
        )

        self.assertEqual(
            profile["dimension_values"][0]["dimension_key"],
            "usage_context",
        )
        self.assertEqual(
            self.repo.list_provisional_panel_members(
                self.run["id"], 200
            )[0]["persona_id"],
            "persona-profile",
        )
        with self.assertRaises(ValueError):
            self.repo.upsert_study_persona_profile(
                self.run["id"],
                "acct-profile",
                "persona-profile",
                "version-profile",
                1,
                "thin",
                "unknown",
                ({
                    **values[0],
                    "evidence_refs": ["ev-foreign"],
                },),
                ("ev-foreign",),
                NOW,
            )

    def test_collection_assets_accept_expression_only_persona(self):
        con = sqlite3.connect(self.path)
        try:
            con.execute("PRAGMA foreign_keys=ON")
            request_json = (
                '{"note_kind":"image","post_id":"post-expression"}'
            )
            response_json = '{"synthetic":true}'
            con.execute(
                "INSERT INTO provider_cache("
                "cache_key,provider,operation,request_json,response_json,"
                "fetched_at,expires_at,byte_count"
                ") VALUES('cache-expression','tikhub','fetch_post',?,?,?,?,?)",
                (
                    request_json,
                    response_json,
                    NOW,
                    "2026-07-30T08:00:00Z",
                    len(response_json.encode("utf-8")),
                ),
            )
            con.execute(
                "INSERT INTO provider_calls("
                "id,study_run_id,idempotency_key,stage,provider,operation,"
                "request_hash,status,attempt_count,response_ref_type,"
                "response_ref_id,started_at,completed_at"
                ") VALUES('call-expression',?,'call-expression','collection',"
                "'tikhub','fetch_post',?,'succeeded',1,'provider_cache',"
                "'cache-expression',?,?)",
                (self.run["id"], "4" * 64, NOW, NOW),
            )
            con.execute(
                "INSERT INTO source_snapshots("
                "id,source_platform,source_type,source_object_id,"
                "author_source_account_id,content_text,structured_json,"
                "content_hash,fetched_at,provider_call_id"
                ") VALUES('src-expression','rednote','post','post-expression',"
                "'acct-expression','真实帖子表达','{}',?,?,'call-expression')",
                ("1" * 64, NOW),
            )
            con.execute(
                "INSERT INTO study_source_observations("
                "id,study_run_id,source_snapshot_id,direction_id,fetched_at,"
                "provider_call_id"
                ") VALUES('obs-expression',?,'src-expression','direction-1',?,"
                "'call-expression')",
                (self.run["id"], NOW),
            )
            con.execute(
                "INSERT INTO evidence_items("
                "id,evidence_type,source_snapshot_id,"
                "attributed_source_account_id,text,content_hash,created_at"
                ") VALUES('ev-expression','person_expression',"
                "'src-expression','acct-expression','真实帖子表达',?,?)",
                ("2" * 64, NOW),
            )
            con.execute(
                "INSERT INTO personas("
                "id,persona_type,source_platform,source_account_id,"
                "source_origin,availability_status,created_at,updated_at"
                ") VALUES('persona-expression','real','rednote',"
                "'acct-expression','realtime','active',?,?)",
                (NOW, NOW),
            )
            con.execute(
                "INSERT INTO persona_versions("
                "id,persona_id,version_no,profile_json,evidence_digest,"
                "quality_json,created_reason,created_at"
                ") VALUES('version-expression','persona-expression',1,"
                "'{\"stable_fields\":{\"source_platform\":\"rednote\"}}',"
                "?,'{}','real_evidence',?)",
                ("3" * 64, NOW),
            )
            con.execute(
                "INSERT INTO persona_version_evidence("
                "persona_version_id,evidence_id,evidence_role"
                ") VALUES('version-expression','ev-expression','expression')"
            )
            con.commit()
        finally:
            con.close()
        self.repo.record_study_candidate(
            self.run["id"],
            "acct-expression",
            None,
            "accepted",
            "authentic_expression",
            {"allowed_evidence_refs": ["ev-expression"]},
            None,
            "persona-expression",
            self.config,
            NOW,
        )
        self.repo.complete_step(
            self.run["id"],
            "collecting",
            {"done": True},
            "screening",
            NOW,
        )
        screening_run = self.repo.claim_next("worker-m2", NOW, 60)
        self.assertEqual(screening_run["status"], "screening")

        validated = self.repo.validate_collection_assets(
            self.run["id"],
            ["obs-expression"],
            ["persona-expression"],
            NOW,
        )

        self.assertEqual(
            validated["persona_ids"], ["persona-expression"]
        )

    def test_collecting_saves_versioned_plan_before_collection_and_restores_it(self):
        planner = CountingPlanner()
        final = initial_checkpoint(stop_reason="evidence_exhausted")
        collector = RecordingCollector(final)
        handlers = build_handlers(self.dependencies(planner, collector))

        result = handlers["collecting"](
            context(self.repo, self.run, self.config)
        )
        persisted = self.repo.get_step(self.run["id"], "collecting")
        self.assertEqual(planner.calls, 1)
        self.assertEqual(result.next_status, "screening")
        self.assertEqual(persisted["checkpoint"], result.checkpoint)
        self.assertEqual(set(result.checkpoint), {
            "schema_version", "query_plan", "collection_checkpoint"
        })
        con = sqlite3.connect(self.path)
        try:
            dimensions_json = con.execute(
                "SELECT dimensions_json FROM study_persona_dimension_schemas "
                "WHERE study_run_id=?",
                (self.run["id"],),
            ).fetchone()[0]
        finally:
            con.close()
        self.assertEqual(
            json.loads(dimensions_json)[0]["key"],
            "usage_context",
        )

        restored = handlers["collecting"](
            context(self.repo, self.run, self.config, result.checkpoint)
        )
        self.assertEqual(planner.calls, 1)
        self.assertEqual(restored.checkpoint, result.checkpoint)
        self.assertEqual(collector.seen_checkpoints[1], final.to_dict())

    def test_collecting_action_required_does_not_advance_to_screening(self):
        planner = CountingPlanner()
        collector = PausingCollector("action_required")
        handlers = build_handlers(self.dependencies(planner, collector))

        with self.assertRaises(StepActionRequired) as raised:
            handlers["collecting"](
                context(self.repo, self.run, self.config)
            )

        self.assertEqual(
            raised.exception.public_code,
            "provider_payment_required",
        )
        self.assertEqual(
            raised.exception.checkpoint["collection_checkpoint"]["stop_reason"],
            None,
        )
        self.assertEqual(
            raised.exception.checkpoint["query_plan"]["research_question"],
            QUESTION,
        )
        self.assertIsNone(self.repo.get_step(self.run["id"], "screening"))

    def test_planner_contract_pause_keeps_internal_code_at_handler_boundary(self):
        planner = CountingPlanner()
        collector = PausingCollector(
            "action_required",
            action_code="planner_output_invalid",
        )
        handlers = build_handlers(self.dependencies(planner, collector))

        with self.assertRaises(StepActionRequired) as raised:
            handlers["collecting"](
                context(self.repo, self.run, self.config)
            )

        self.assertEqual(
            raised.exception.public_code,
            "planner_output_invalid",
        )
        self.assertIsNone(self.repo.get_step(self.run["id"], "screening"))

    def test_collecting_retry_uses_latest_durable_v4_checkpoint(self):
        planner = CountingPlanner()
        collector = PausingCollector("retry_later")
        handlers = build_handlers(self.dependencies(planner, collector))

        with self.assertRaises(StepRetry) as raised:
            handlers["collecting"](
                context(self.repo, self.run, self.config)
            )

        self.assertEqual(
            raised.exception.public_code,
            "source_temporarily_unavailable",
        )
        self.assertEqual(
            raised.exception.available_at,
            "2026-07-23T08:00:30Z",
        )
        self.assertEqual(
            raised.exception.checkpoint["collection_checkpoint"][
                "schema_version"
            ],
            4,
        )
        self.assertIsNone(self.repo.get_step(self.run["id"], "screening"))

    def test_collecting_rethrown_provider_error_remains_internal(self):
        planner = CountingPlanner()
        collector = CheckpointThenProviderLeakCollector()
        handlers = build_handlers(self.dependencies(planner, collector))

        with self.assertRaises(ProviderError):
            handlers["collecting"](
                context(self.repo, self.run, self.config)
            )

        durable = self.repo.get_step(self.run["id"], "collecting")["checkpoint"]
        self.assertEqual(
            durable["collection_checkpoint"]["stop_reason"],
            None,
        )
        self.assertEqual(durable["collection_checkpoint"]["model_calls_made"], 1)
        self.assertIsNone(self.repo.get_step(self.run["id"], "screening"))

    def test_collecting_validates_initial_planner_output_before_checkpointing(self):
        planner = MalformedPlanner()
        collector = RecordingCollector(
            initial_checkpoint(stop_reason="evidence_exhausted")
        )
        handlers = build_handlers(self.dependencies(planner, collector))
        with self.assertRaises(ValueError):
            handlers["collecting"](
                context(self.repo, self.run, self.config)
            )
        self.assertEqual(planner.calls, 1)
        self.assertEqual(collector.seen_checkpoints, [])
        self.assertIsNone(self.repo.get_step(self.run["id"], "collecting"))

    def test_initial_planner_contract_failure_is_owner_resumable(self):
        planner = RepairingInitialPlanner()
        collector = RecordingCollector(
            initial_checkpoint(stop_reason="evidence_exhausted")
        )
        handler = build_handlers(self.dependencies(planner, collector))["collecting"]

        with self.assertRaises(StepActionRequired) as raised:
            handler(context(self.repo, self.run, self.config))

        self.assertEqual(raised.exception.public_code, "planner_output_invalid")
        self.assertEqual(
            raised.exception.checkpoint,
            {
                "schema_version": 1,
                "kind": "query_planner_retry",
                "retry_cycle": 3,
                "validation_codes": ["invalid_field_type"] * 3,
            },
        )
        resumed = handler(
            context(
                self.repo,
                self.run,
                self.config,
                checkpoint=raised.exception.checkpoint,
            )
        )
        self.assertEqual(planner.retry_cycles, [0, 3])
        self.assertEqual(resumed.next_status, "screening")

    def test_collecting_rejects_a_malformed_checkpoint_before_factories(self):
        seed_planner = CountingPlanner()
        seed_collector = RecordingCollector(
            initial_checkpoint(stop_reason="evidence_exhausted")
        )
        valid = build_handlers(
            self.dependencies(seed_planner, seed_collector)
        )["collecting"](
            context(self.repo, self.run, self.config)
        ).checkpoint
        invalid_envelopes = []
        missing_field = {"schema_version": 2, "query_plan": {}}
        invalid_envelopes.append(missing_field)
        boolean_schema_version = copy.deepcopy(valid)
        boolean_schema_version["schema_version"] = True
        invalid_envelopes.append(boolean_schema_version)
        invented_target = copy.deepcopy(valid)
        invented_target["query_plan"]["target_constraints"].append(
            {"field": "mood", "operator": "near", "value": "invented"}
        )
        invalid_envelopes.append(invented_target)
        polluted_keyword = copy.deepcopy(valid)
        polluted_keyword["query_plan"]["search_directions"][0]["keyword"] = (
            "冻结原题 咖啡订阅"
        )
        invalid_envelopes.append(polluted_keyword)
        ghost_direction = copy.deepcopy(valid)
        ghost_direction["collection_checkpoint"]["direction_state"][
            "ghost-direction"
        ] = copy.deepcopy(
            ghost_direction["collection_checkpoint"]["direction_state"][
                "direction-1"
            ]
        )
        invalid_envelopes.append(ghost_direction)
        for field in (
            "observed_account_ids",
            "provisional_persona_ids",
        ):
            duplicate_ids = copy.deepcopy(valid)
            duplicate_ids["collection_checkpoint"][field] = [
                "duplicate-id",
                "duplicate-id",
            ]
            invalid_envelopes.append(duplicate_ids)

        for invalid in invalid_envelopes:
            planner = CountingPlanner()
            collector = RecordingCollector(
                initial_checkpoint(stop_reason="evidence_exhausted")
            )
            handlers = build_handlers(self.dependencies(planner, collector))
            with self.assertRaises((TypeError, ValueError)):
                handlers["collecting"](
                    context(self.repo, self.run, self.config, invalid)
                )
            self.assertEqual(planner.calls, 0)
            self.assertEqual(collector.seen_checkpoints, [])

    def test_explicit_m2_dependencies_stay_narrow_and_default_registry_is_complete(self):
        handlers = build_handlers(
            self.dependencies(
                CountingPlanner(),
                RecordingCollector(
                    initial_checkpoint(stop_reason="evidence_exhausted")
                ),
            )
        )
        self.assertEqual(set(handlers), {"collecting", "screening"})
        self.assertIsNone(_load_handler_registry(self.config))
        self.assertEqual(
            set(
                _load_handler_registry(
                    self.config, repo=self.repo, clock=self.clock
                )
            ),
            {
                "collecting",
                "screening",
                "building_panel",
                "answering",
                "synthesizing",
            },
        )


class ConfigVersionBoundaryTests(unittest.TestCase):
    def setUp(self):
        descriptor, self.path = tempfile.mkstemp(suffix=".db")
        os.close(descriptor)
        create_database(self.path)
        self.repo = StudyRepository(self.path)
        self.current_config = PipelineConfig.load(
            os.path.join(
                os.path.dirname(__file__),
                "config",
                "realtime_pipeline.v3.json",
            )
        )
        self.old_config = PipelineConfig.load(
            os.path.join(
                os.path.dirname(__file__),
                "config",
                "realtime_pipeline.v1.json",
            )
        )
        self.old_plan = {
            **PLAN,
            "config_version": self.old_config.config_version,
        }
        self.run = ready_production_run(
            self.repo, "old-config-run", self.old_plan
        )
        self.run = self.repo.claim_next("worker-m2", NOW, 60)
        self.clock = FixedClock()

    def tearDown(self):
        gc.collect()
        for suffix in ("", "-wal", "-shm"):
            candidate = self.path + suffix
            if os.path.exists(candidate):
                os.remove(candidate)

    def dependencies(self, counters, collector):
        planner = CountingPlanner()

        def counted(name, value):
            def factory(*_args, **_kwargs):
                counters[name] += 1
                return value

            return factory

        return HandlerDependencies(
            repository=self.repo,
            clock=self.clock,
            model_client_factory=counted("model", object()),
            rednote_client_factory=counted("rednote", object()),
            query_planner_factory=counted("planner", planner),
            evidence_service_factory=counted("evidence", object()),
            persona_service_factory=counted("persona", object()),
            collector_factory=counted("collector", collector),
        )

    @staticmethod
    def empty_counters():
        return {
            "model": 0,
            "rednote": 0,
            "planner": 0,
            "evidence": 0,
            "persona": 0,
            "collector": 0,
        }

    def asset_counts(self):
        con = sqlite3.connect(self.path)
        try:
            return tuple(
                con.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
                for table in (
                    "provider_calls",
                    "source_snapshots",
                    "study_source_observations",
                    "evidence_items",
                    "personas",
                    "persona_versions",
                )
            )
        finally:
            con.close()

    def test_old_run_is_rejected_before_factories_writes_and_assets(self):
        counters = self.empty_counters()
        handlers = build_handlers(
            self.dependencies(
                counters,
                RecordingCollector(
                    initial_checkpoint(stop_reason="evidence_exhausted")
                ),
            )
        )
        before_assets = self.asset_counts()
        with self.assertRaises(ValueError):
            handlers["collecting"](
                context(
                    self.repo,
                    self.run,
                    self.old_config,
                    plan=self.old_plan,
                )
            )
        self.assertEqual(counters, self.empty_counters())
        self.assertIsNone(self.repo.get_step(self.run["id"], "collecting"))
        self.assertEqual(self.asset_counts(), before_assets)

        seeded = {
            "schema_version": 1,
            "query_plan": {},
            "collection_checkpoint": initial_checkpoint(
                stop_reason="evidence_exhausted"
            ).to_dict(),
        }
        self.repo.save_step_checkpoint(
            self.run["id"], "collecting", seeded, NOW
        )
        persisted_before = copy.deepcopy(
            self.repo.get_step(self.run["id"], "collecting")["checkpoint"]
        )

        resume_counters = self.empty_counters()
        resume_handlers = build_handlers(
            self.dependencies(
                resume_counters,
                RecordingCollector(
                    initial_checkpoint(stop_reason="evidence_exhausted")
                ),
            )
        )
        with self.assertRaises(ValueError):
            resume_handlers["collecting"](
                context(
                    self.repo,
                    self.run,
                    self.current_config,
                    seeded,
                    self.old_plan,
                )
            )
        self.assertEqual(resume_counters, self.empty_counters())
        self.assertEqual(
            self.repo.get_step(self.run["id"], "collecting")["checkpoint"],
            persisted_before,
        )
        self.assertEqual(self.asset_counts(), before_assets)

        self.repo.complete_step(
            self.run["id"],
            "collecting",
            seeded,
            "screening",
            NOW,
        )
        screening_run = self.repo.claim_next("worker-m2", NOW, 60)
        with self.assertRaises(ValueError):
            resume_handlers["screening"](
                context(
                    self.repo,
                    screening_run,
                    self.current_config,
                    plan=self.old_plan,
                )
            )
        self.assertIsNone(self.repo.get_step(self.run["id"], "screening"))
        self.assertEqual(self.asset_counts(), before_assets)


class IntegrationModeBoundaryTests(unittest.TestCase):
    def setUp(self):
        descriptor, self.path = tempfile.mkstemp(suffix=".db")
        os.close(descriptor)
        create_database(self.path)
        self.repo = StudyRepository(self.path)
        self.config = PipelineConfig.load(
            os.path.join(
                os.path.dirname(__file__),
                "config",
                "realtime_pipeline.v3.json",
            )
        )
        self.clock = FixedClock()

    def tearDown(self):
        gc.collect()
        for suffix in ("", "-wal", "-shm"):
            candidate = self.path + suffix
            if os.path.exists(candidate):
                os.remove(candidate)

    def _dependencies(self, collector):
        return HandlerDependencies(
            repository=self.repo,
            clock=self.clock,
            model_client_factory=lambda _run_id, _stage: object(),
            rednote_client_factory=lambda _run_id, _stage: object(),
            query_planner_factory=lambda _model, _run_id: CountingPlanner(),
            evidence_service_factory=lambda: object(),
            persona_service_factory=lambda: object(),
            collector_factory=lambda **_kwargs: collector,
        )

    def test_candidate_integration_runs_formal_collecting_and_asset_validation(self):
        self.config.assert_mode_allowed("integration")
        run = ready_production_run(
            self.repo,
            "integration-mode-boundary",
            execution_mode="integration",
        )
        worker = ResearchWorker(
            self.repo,
            self.config,
            build_handlers(
                self._dependencies(
                    RecordingCollector(
                        initial_checkpoint(
                            stop_reason="evidence_exhausted"
                        )
                    )
                )
            ),
            "integration-mode-worker",
            self.clock,
        )
        self.assertEqual(worker.run_once(), "completed")
        self.assertEqual(worker.run_once(), "completed")
        current = self.repo.get_run_for_user(1, run["id"])
        self.assertEqual(current["execution_mode"], "integration")
        self.assertEqual(current["status"], "building_panel")
        screening = self.repo.get_step(run["id"], "screening")
        self.assertEqual(screening["checkpoint"]["observation_count"], 0)
        self.assertEqual(screening["checkpoint"]["persona_count"], 0)

    def test_realtime_collector_accepts_integration_and_rejects_fixture(self):
        query_plan = QueryPlan(
            QUESTION,
            (RequestedSource("rednote", True),),
            (),
            (
                SearchDirection(
                    "direction-1",
                    "咖啡订阅用户体验 ［冻结原题：研究咖啡订阅用户体验］",
                    "mode boundary",
                ),
            ),
        )
        exhausted_payload = initial_checkpoint(stop_reason=None).to_dict()
        exhausted_payload["direction_state"]["direction-1"][
            "source_exhausted"
        ] = True
        exhausted_payload["direction_history"][0]["status"] = "exhausted"
        exhausted_payload["work_unit_state"]["search:direction-1:0"][
            "status"
        ] = "exhausted"
        exhausted_payload["planner_exhausted"] = True
        exhausted = CollectionCheckpoint.from_dict(exhausted_payload)
        collector = RealtimeCollector(
            rednote_client=object(),
            model_client=object(),
            evidence_service=object(),
            persona_service=object(),
            query_plan=query_plan,
            clock=self.clock,
        )
        ready_production_run(
            self.repo,
            "collector-integration-mode",
            execution_mode="integration",
        )
        claimed = self.repo.claim_next("collector-integration-worker", NOW, 60)
        result = collector.collect(
            context(self.repo, claimed, self.config, checkpoint=exhausted.to_dict())
        )
        self.assertEqual(result.disposition, "evidence_exhausted")
        self.assertEqual(
            result.checkpoint.stop_reason, "evidence_exhausted"
        )

        other_path = self.path + ".fixture.db"
        create_database(other_path)
        try:
            fixture_repo = StudyRepository(other_path)
            ready_production_run(
                fixture_repo,
                "collector-fixture-mode",
                execution_mode="fixture",
            )
            fixture_run = fixture_repo.claim_next("collector-fixture-worker", NOW, 60)
            with self.assertRaisesRegex(ValueError, "real collection mode"):
                collector.collect(
                    context(
                        fixture_repo,
                        fixture_run,
                        self.config,
                        checkpoint=exhausted.to_dict(),
                    )
                )
        finally:
            gc.collect()
            for suffix in ("", "-wal", "-shm"):
                candidate = other_path + suffix
                if os.path.exists(candidate):
                    os.remove(candidate)

    def test_candidate_production_remains_rejected(self):
        with self.assertRaisesRegex(
            Exception, "production requires calibration_status=calibrated"
        ):
            self.config.assert_mode_allowed("production")


class LegacyV1ProductionPipelineE2E:
    def setUp(self):
        descriptor, self.path = tempfile.mkstemp(suffix=".db")
        os.close(descriptor)
        create_database(self.path)
        self.repo = StudyRepository(self.path)
        self.config = PipelineConfig.load()
        self.clock = FixedClock()
        self.run = ready_production_run(self.repo, "production-e2e")
        self.model_requests = []
        self.rednote_requests = []

    def tearDown(self):
        gc.collect()
        for suffix in ("", "-wal", "-shm"):
            candidate = self.path + suffix
            if os.path.exists(candidate):
                os.remove(candidate)

    @staticmethod
    def _post_payload(post_id, account_id, text):
        return {
            "id": post_id,
            "title": "咖啡订阅" if text else "",
            "desc": text,
            "topics": [],
            "create_time": 1784534400,
            "user": {"userid": account_id, "nickname": f"用户{account_id}"},
        }

    def _model_transport(self, request):
        self.model_requests.append(request)
        payload = {
            "research_question": QUESTION,
            "requested_sources": [
                {"platform": "rednote", "is_evidence_source": True}
            ],
            "target_constraints": [],
            "search_directions": [
                {
                    "direction_id": "direction-1",
                    "query_zh": "咖啡订阅用户体验",
                    "rationale_internal": "覆盖实际体验",
                }
            ],
        }
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": json.dumps(payload, ensure_ascii=False)}}],
                "usage": {"prompt_tokens": 11, "completion_tokens": 7},
            },
        )

    def _rednote_transport(self, request):
        self.rednote_requests.append(request)
        path = request.url.path
        appearances = [
            ("post-1", "account-1", "咖啡订阅用户体验很好"),
            ("post-2", "account-1", "咖啡订阅用户体验稳定"),
            ("post-3", "account-basic", ""),
            ("post-4", "account-2", "咖啡订阅用户体验方便"),
            ("post-5", "account-3", "咖啡订阅用户体验清晰"),
            ("post-6", "account-4", "咖啡订阅用户体验省心"),
            ("post-7", "account-5", "咖啡订阅用户体验可靠"),
        ]
        if path.endswith("search_notes"):
            items = [
                {"note": self._post_payload(post_id, account_id, text)}
                for post_id, account_id, text in appearances
            ]
            return httpx.Response(
                200,
                json={
                    "code": 200,
                    "message": "synthetic",
                    "data": {
                        "search_id": "search-1",
                        "search_session_id": "session-1",
                        "has_more": False,
                        "data": {"items": items},
                    },
                },
            )
        if path.endswith(("get_image_note_detail", "get_video_note_detail")):
            post_id = request.url.params["note_id"]
            match = next(item for item in appearances if item[0] == post_id)
            post_id, account_id, text = match
            return httpx.Response(
                200,
                json={
                    "code": 200,
                    "message": "synthetic",
                    "data": {
                        "data": [{
                            "note_list": [self._post_payload(post_id, account_id, text)],
                            "user": {
                                "userid": account_id,
                                "nickname": f"用户{account_id}",
                                "desc": "公开基础资料",
                                "fans": 10,
                                "follows": 3,
                                "liked_count": 20,
                            },
                        }]
                    },
                },
            )
        if path.endswith("get_note_comments"):
            return httpx.Response(
                200,
                json={
                    "code": 200,
                    "message": "synthetic",
                    "data": {"data": {"comments": [], "cursor": None, "has_more": False}},
                },
            )
        raise AssertionError(f"unexpected REDnote request: {path}")

    def test_retry_keeps_the_latest_collector_checkpoint(self):
        planner = CountingPlanner()
        deps = HandlerDependencies(
            repository=self.repo,
            clock=self.clock,
            model_client_factory=lambda _run_id, _stage: object(),
            rednote_client_factory=lambda _run_id, _stage: object(),
            query_planner_factory=lambda _model, _run_id: planner,
            evidence_service_factory=lambda: object(),
            persona_service_factory=lambda: object(),
            collector_factory=lambda **_kwargs: CheckpointThenRetryCollector(),
        )
        worker = ResearchWorker(
            self.repo,
            self.config,
            build_handlers(deps),
            "worker-retry-checkpoint",
            self.clock,
        )
        self.assertEqual(worker.run_once(), "retry_wait")
        checkpoint = self.repo.get_step(
            self.run["id"], "collecting"
        )["checkpoint"]
        self.assertEqual(checkpoint["collection_checkpoint"]["rounds"], 1)

    def test_seven_appearances_produce_five_formal_personas_then_stop_before_panel(self):
        model_http = httpx.Client(transport=httpx.MockTransport(self._model_transport))
        rednote_http = httpx.Client(transport=httpx.MockTransport(self._rednote_transport))
        interrupt_control = {"interrupt": True}

        def dependencies(repo, clock, *, interrupt_search):
            def model_factory(run_id, stage):
                return ModelClient(
                    repository=repo,
                    config=self.config,
                    study_run_id=run_id,
                    stage=stage,
                    http_client=model_http,
                    api_key="synthetic-model-key",
                    now=clock.now,
                )

            def rednote_factory(run_id, stage):
                client = REDnoteClient(
                    repository=repo,
                    config=self.config,
                    study_run_id=run_id,
                    stage=stage,
                    http_client=rednote_http,
                    api_key="synthetic-rednote-key",
                    now=clock.now,
                )
                if interrupt_search:
                    return InterruptAfterFirstSearch(client, interrupt_control)
                return client

            return HandlerDependencies(
                repository=repo,
                clock=clock,
                model_client_factory=model_factory,
                rednote_client_factory=rednote_factory,
                query_planner_factory=lambda model, run_id: QueryPlanner(
                    model,
                    study_run_id=run_id,
                    max_directions=self.config.query_planner.max_directions,
                    max_tokens=self.config.query_planner.max_tokens,
                ),
                evidence_service_factory=lambda: EvidenceService(self.path),
                persona_service_factory=lambda: PersonaService(self.path),
                collector_factory=lambda **kwargs: RealtimeCollector(**kwargs),
            )

        first_handlers = build_handlers(
            dependencies(self.repo, self.clock, interrupt_search=True)
        )
        first_worker = ResearchWorker(
            self.repo,
            self.config,
            first_handlers,
            "worker-e2e-first",
            self.clock,
        )
        with self.assertRaises(KeyboardInterrupt):
            first_worker.run_once()
        initial = self.repo.get_step(self.run["id"], "collecting")["checkpoint"]
        initial_usage = self.repo.get_usage_totals(self.run["id"])
        self.assertEqual(initial["collection_checkpoint"]["rounds"], 0)
        self.assertEqual(initial_usage["provider_calls_made"], 1)
        self.assertEqual(initial_usage["model_calls_made"], 1)
        self.assertEqual(len(self.rednote_requests), 1)
        self.assertEqual(len(self.model_requests), 1)

        recovered_repo = StudyRepository(self.path)
        recovered_clock = FixedClock("2026-07-23T08:02:00Z")
        recovered_handlers = build_handlers(
            dependencies(recovered_repo, recovered_clock, interrupt_search=False)
        )
        recovered_worker = ResearchWorker(
            recovered_repo,
            self.config,
            recovered_handlers,
            "worker-e2e-recovered",
            recovered_clock,
        )
        self.assertEqual(recovered_worker.run_once(), "completed")
        self.assertEqual(recovered_worker.run_once(), "completed")

        run = recovered_repo.get_run_for_user(1, self.run["id"])
        checkpoint = recovered_repo.get_step(
            self.run["id"], "collecting"
        )["checkpoint"]
        usage = recovered_repo.get_usage_totals(self.run["id"])
        con = sqlite3.connect(self.path)
        try:
            persona_count = con.execute("SELECT COUNT(*) FROM personas").fetchone()[0]
            version_count = con.execute("SELECT COUNT(*) FROM persona_versions").fetchone()[0]
            observation_count = con.execute(
                "SELECT COUNT(*) FROM study_source_observations WHERE study_run_id=?",
                (self.run["id"],),
            ).fetchone()[0]
        finally:
            con.close()

        self.assertEqual(run["status"], "building_panel")
        self.assertNotIn("building_panel", recovered_handlers)
        self.assertEqual(persona_count, 5)
        self.assertEqual(version_count, 5)
        self.assertGreater(observation_count, 0)
        self.assertFalse(checkpoint["collection_checkpoint"]["used_mock"])
        self.assertGreater(checkpoint["collection_checkpoint"]["rounds"], 0)
        self.assertEqual(
            len(checkpoint["collection_checkpoint"]["valid_persona_ids"]), 5
        )
        self.assertEqual(usage["provider_calls_made"], len(self.rednote_requests))
        self.assertEqual(usage["model_calls_made"], len(self.model_requests))
        self.assertEqual(len(self.model_requests), 1)
        self.assertEqual(len(self.rednote_requests), 15)

    def test_soft_provider_budget_blocks_new_http_and_allows_zero_cost_search_replay(self):
        soft_config = replace(
            self.config,
            budget=SimpleNamespace(
                soft_provider_calls=1,
                hard_provider_calls=self.config.budget.hard_provider_calls,
                soft_model_calls=self.config.budget.soft_model_calls,
                hard_model_calls=self.config.budget.hard_model_calls,
                hard_input_tokens=self.config.budget.hard_input_tokens,
                hard_output_tokens=self.config.budget.hard_output_tokens,
            ),
        )
        claimed = self.repo.claim_next("worker-soft-budget", NOW, 60)
        query_plan = QueryPlan(
            QUESTION,
            (RequestedSource("rednote", True),),
            (),
            (
                SearchDirection(
                    "direction-1",
                    "咖啡订阅用户体验 ［冻结原题：研究咖啡订阅用户体验］",
                    "测试 soft provider budget",
                ),
            ),
        )
        rednote_http = httpx.Client(
            transport=httpx.MockTransport(self._rednote_transport)
        )
        try:
            client = REDnoteClient(
                repository=self.repo,
                config=soft_config,
                study_run_id=self.run["id"],
                stage="collecting",
                http_client=rednote_http,
                api_key="synthetic-rednote-key",
                now=self.clock.now,
            )
            collector = RealtimeCollector(
                rednote_client=client,
                model_client=object(),
                evidence_service=EvidenceService(self.path),
                persona_service=PersonaService(self.path),
                query_plan=query_plan,
                clock=self.clock,
            )
            first = collector.collect(context(self.repo, claimed, soft_config))
            self.assertEqual(first.stop_reason, "soft_budget")
            self.assertEqual(first.direction_pages["direction-1"], 0)
            self.assertEqual(len(self.rednote_requests), 1)
            self.assertEqual(
                self.repo.get_usage_totals(self.run["id"])["provider_calls_made"],
                1,
            )
            self.assertEqual(self.repo.count_provider_calls(self.run["id"]), 1)

            persisted = self.repo.get_step(
                self.run["id"], "collecting"
            )["checkpoint"]
            replayed = collector.collect(
                context(self.repo, claimed, soft_config, checkpoint=persisted)
            )
            self.assertEqual(replayed.stop_reason, "soft_budget")
            self.assertEqual(replayed.direction_pages["direction-1"], 0)
            self.assertEqual(len(self.rednote_requests), 1)
            self.assertEqual(
                self.repo.get_usage_totals(self.run["id"])["provider_calls_made"],
                1,
            )
            self.assertEqual(self.repo.count_provider_calls(self.run["id"]), 1)
        finally:
            rednote_http.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
