# -*- coding: utf-8 -*-
"""M2 collecting/screening handlers and production-path E2E tests.

Run with: python test_research_m2_e2e.py
"""

from __future__ import annotations

import gc
import copy
import json
import os
import sqlite3
import tempfile
import unittest
from dataclasses import replace
from datetime import datetime, timezone
from types import SimpleNamespace

import httpx

from research.collector_service import CollectionCheckpoint, RealtimeCollector
from research.config import PipelineConfig
from research.evidence import EvidenceService
from research.errors import ProviderError
from research.handlers import HandlerDependencies, build_handlers
from research.model_client import ModelClient
from research.personas import PersonaService
from research.pipeline import StepContext
from research.query_planner import (
    QueryPlan,
    QueryPlanner,
    RequestedSource,
    SearchDirection,
)
from research.rednote_client import REDnoteClient
from research.repository import StudyRepository
from research.schema import apply_research_migrations
from research.worker import ResearchWorker, _load_handler_registry


NOW = "2026-07-23T08:00:00Z"
QUESTION = "研究咖啡订阅用户体验"
PLAN = {
    "research_question": QUESTION,
    "output_locale": "zh-CN",
    "config_version": "realtime-pipeline-v1-candidate-3",
}


class FixedClock:
    def __init__(self, value=NOW):
        self.value = value

    def now(self):
        return self.value


class CountingPlanner:
    def __init__(self):
        self.calls = 0

    def plan(self, query, output_locale):
        self.calls += 1
        if (query, output_locale) != (QUESTION, "zh-CN"):
            raise AssertionError("planner received an unfrozen plan")
        return QueryPlan(
            QUESTION,
            (RequestedSource("rednote", True),),
            (),
            (
                SearchDirection(
                    "direction-1",
                    "咖啡订阅用户体验 ［冻结原题：研究咖啡订阅用户体验］",
                    "测试方向",
                ),
            ),
        )

    def expand(self, *_args, **_kwargs):
        return ()


class MalformedPlanner(CountingPlanner):
    def plan(self, query, output_locale):
        self.calls += 1
        return QueryPlan(
            QUESTION,
            (RequestedSource("rednote", True),),
            (),
            (SearchDirection("direction-1", "coffee subscription", "bad"),),
        )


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
        return self.final_checkpoint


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
    finally:
        con.close()


def ready_production_run(repo, idempotency_key, plan=PLAN):
    draft = repo.create_draft(1, QUESTION, NOW)
    con = sqlite3.connect(repo.db_path)
    try:
        con.execute(
            "UPDATE study_drafts SET status='plan_ready',plan_json=?,updated_at=? "
            "WHERE id=?",
            (
                json.dumps(plan, ensure_ascii=False, sort_keys=True, separators=(",", ":")),
                NOW,
                draft["id"],
            ),
        )
        con.commit()
    finally:
        con.close()
    return repo.confirm_draft(
        1, draft["id"], plan, idempotency_key, "production", NOW
    )


def initial_checkpoint(*, stop_reason=None):
    return CollectionCheckpoint(
        direction_cursors={"direction-1": None},
        direction_pages={"direction-1": 0},
        exhausted_direction_ids=(),
        expanded_directions=(),
        observations=(),
        valid_persona_ids=(),
        accepted_account_ids=(),
        rounds=0,
        expansion_rounds=0,
        stop_reason=stop_reason,
        used_mock=False,
        provider_calls_made=0,
        model_calls_made=0,
        ambiguous_model_calls=0,
        consecutive_low_yield_rounds=0,
        started_at=NOW,
    )


def context(repo, run, config, checkpoint=None, plan=PLAN):
    current = dict(run)
    current["step"] = {"checkpoint": checkpoint}
    return StepContext(current, plan, config, repo, "worker-m2")


class HandlerContractTests(unittest.TestCase):
    def setUp(self):
        descriptor, self.path = tempfile.mkstemp(suffix=".db")
        os.close(descriptor)
        create_database(self.path)
        self.repo = StudyRepository(self.path)
        self.config = PipelineConfig.load()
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

    def test_collecting_saves_versioned_plan_before_collection_and_restores_it(self):
        planner = CountingPlanner()
        final = initial_checkpoint(stop_reason="low_yield")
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

        restored = handlers["collecting"](
            context(self.repo, self.run, self.config, result.checkpoint)
        )
        self.assertEqual(planner.calls, 1)
        self.assertEqual(restored.checkpoint, result.checkpoint)
        self.assertEqual(collector.seen_checkpoints[1], final.to_dict())

    def test_collecting_validates_initial_planner_output_before_checkpointing(self):
        planner = MalformedPlanner()
        collector = RecordingCollector(
            initial_checkpoint(stop_reason="low_yield")
        )
        handlers = build_handlers(self.dependencies(planner, collector))
        with self.assertRaises(ValueError):
            handlers["collecting"](
                context(self.repo, self.run, self.config)
            )
        self.assertEqual(planner.calls, 1)
        self.assertEqual(collector.seen_checkpoints, [])
        self.assertIsNone(self.repo.get_step(self.run["id"], "collecting"))

    def test_collecting_rejects_a_malformed_checkpoint_before_factories(self):
        seed_planner = CountingPlanner()
        seed_collector = RecordingCollector(
            initial_checkpoint(stop_reason="low_yield")
        )
        valid = build_handlers(
            self.dependencies(seed_planner, seed_collector)
        )["collecting"](
            context(self.repo, self.run, self.config)
        ).checkpoint
        invalid_envelopes = []
        missing_field = {"schema_version": 1, "query_plan": {}}
        invalid_envelopes.append(missing_field)
        invented_target = copy.deepcopy(valid)
        invented_target["query_plan"]["target_constraints"].append(
            {"field": "mood", "operator": "near", "value": "invented"}
        )
        invalid_envelopes.append(invented_target)
        missing_anchor = copy.deepcopy(valid)
        missing_anchor["query_plan"]["search_directions"][0]["query_zh"] = (
            "咖啡订阅用户体验"
        )
        invalid_envelopes.append(missing_anchor)
        ghost_direction = copy.deepcopy(valid)
        ghost_direction["collection_checkpoint"]["direction_cursors"][
            "ghost-direction"
        ] = None
        ghost_direction["collection_checkpoint"]["direction_pages"][
            "ghost-direction"
        ] = 0
        invalid_envelopes.append(ghost_direction)
        for field in (
            "observations",
            "valid_persona_ids",
            "accepted_account_ids",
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
                initial_checkpoint(stop_reason="low_yield")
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
                RecordingCollector(initial_checkpoint(stop_reason="low_yield")),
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
        self.current_config = PipelineConfig.load()
        self.old_plan = {
            **PLAN,
            "config_version": "realtime-pipeline-v1-candidate-1",
        }
        self.old_config = replace(
            self.current_config,
            config_version=self.old_plan["config_version"],
        )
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
                RecordingCollector(initial_checkpoint(stop_reason="low_yield")),
            )
        )
        before_assets = self.asset_counts()
        with self.assertRaises(ValueError):
            handlers["collecting"](
                context(
                    self.repo,
                    self.run,
                    self.current_config,
                    plan=self.old_plan,
                )
            )
        self.assertEqual(counters, self.empty_counters())
        self.assertIsNone(self.repo.get_step(self.run["id"], "collecting"))
        self.assertEqual(self.asset_counts(), before_assets)

        seed_counters = self.empty_counters()
        seed_handlers = build_handlers(
            self.dependencies(
                seed_counters,
                RecordingCollector(initial_checkpoint(stop_reason="low_yield")),
            )
        )
        seeded = seed_handlers["collecting"](
            context(
                self.repo,
                self.run,
                self.old_config,
                plan=self.old_plan,
            )
        ).checkpoint
        persisted_before = copy.deepcopy(
            self.repo.get_step(self.run["id"], "collecting")["checkpoint"]
        )

        resume_counters = self.empty_counters()
        resume_handlers = build_handlers(
            self.dependencies(
                resume_counters,
                RecordingCollector(initial_checkpoint(stop_reason="low_yield")),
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


class ProductionPipelineE2ETests(unittest.TestCase):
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
        if path.endswith("get_note_info"):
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
