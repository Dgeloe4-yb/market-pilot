# -*- coding: utf-8 -*-
"""Panel selection and immutable snapshot contract tests.

Run with: python test_panel_builder.py
"""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from types import MappingProxyType
from unittest.mock import patch

from research.collector_service import CollectionCheckpoint
from research.config import ConfigSection, PipelineConfig
from research.model_client import ModelResult
from research.panel import (
    NoValidPersona,
    PanelConfigurationMismatch,
    PanelBuilder,
    RequiredPersonaLimitExceeded,
    RequiredPersonaUnavailable,
    quote_fts_phrase,
)
from research.repository import StudyRepository
from research.schema import apply_research_migrations
from research.work_keys import safe_fragment


NOW = "2026-07-23T09:00:00Z"


class FixedClock:
    def now(self):
        return NOW


class FakeRelevanceModel:
    def __init__(self, run_id, *, relevant=True):
        self.study_run_id = run_id
        self.stage = "building_panel"
        self.relevant = relevant
        self.requests = []
        self._lock = threading.Lock()

    def generate_json(self, request):
        with self._lock:
            self.requests.append(request)
        return ModelResult(
            {"relevant": self.relevant, "score": 0.75}, 10, 3, "call-fixture"
        )


class BudgetExhaustedRelevanceModel(FakeRelevanceModel):
    def generate_json(self, request):
        raise AssertionError("a full clear panel must not spend fuzzy relevance budget")


class PanelBuilderTests(unittest.TestCase):
    def setUp(self):
        repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        temp_root = os.path.join(repo_root, ".local")
        os.makedirs(temp_root, exist_ok=True)
        handle, self.db_path = tempfile.mkstemp(
            prefix="panel-builder-", suffix=".db", dir=temp_root
        )
        os.close(handle)
        self.config = PipelineConfig.load()
        self.repo = StudyRepository(self.db_path)
        self.builder = PanelBuilder(self.repo, self.config, clock=FixedClock())
        self._create_database()
        self.run_counter = 0

    def tearDown(self):
        try:
            os.remove(self.db_path)
        except PermissionError:
            pass

    def _connect(self):
        con = sqlite3.connect(self.db_path)
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA foreign_keys=ON")
        return con

    def _create_database(self):
        con = self._connect()
        try:
            con.execute(
                "CREATE TABLE app_users("
                "id INTEGER PRIMARY KEY,email TEXT UNIQUE NOT NULL,"
                "password_hash TEXT NOT NULL,is_verified INTEGER NOT NULL DEFAULT 0,"
                "created_at TEXT NOT NULL)"
            )
            con.executemany(
                "INSERT INTO app_users(id,email,password_hash,is_verified,created_at) "
                "VALUES(?,?,'fixture',1,?)",
                ((1, "panel@example.invalid", NOW), (2, "other@example.invalid", NOW)),
            )
            con.commit()
            apply_research_migrations(con)
        finally:
            con.close()

    def _create_run(self, *, user_id=1, question="coffee subscription", plan=None):
        self.run_counter += 1
        run_id = f"run_{self.run_counter:03d}"
        draft_id = f"draft_{self.run_counter:03d}"
        plan = plan or self._plan(question=question)
        question = plan["research_question"]
        encoded = json.dumps(plan, ensure_ascii=False, sort_keys=True)
        con = self._connect()
        try:
            con.execute(
                "INSERT INTO study_drafts(id,user_id,status,query,plan_json,created_at,updated_at) "
                "VALUES(?,?,'confirmed',?,?,?,?)",
                (draft_id, user_id, question, encoded, NOW, NOW),
            )
            con.execute(
                "INSERT INTO study_runs(id,user_id,draft_id,idempotency_key,status,"
                "plan_json,config_version,execution_mode,created_at,updated_at) "
                "VALUES(?,?,?,?,'building_panel',?,?,'fixture',?,?)",
                (
                    run_id,
                    user_id,
                    draft_id,
                    f"idem-{self.run_counter}",
                    encoded,
                    self.config.config_version,
                    NOW,
                    NOW,
                ),
            )
            con.commit()
        finally:
            con.close()
        return run_id

    def _accept_discovered(self, run_id, *persona_ids):
        con = self._connect()
        try:
            for persona_id in persona_ids:
                row = con.execute(
                    "SELECT source_account_id FROM personas WHERE id=?", (persona_id,)
                ).fetchone()
                evidence_refs = [
                    evidence[0]
                    for evidence in con.execute(
                        "SELECT link.evidence_id FROM persona_version_evidence link "
                        "WHERE link.persona_version_id=? ORDER BY link.evidence_id",
                        (f"ver_{persona_id}",),
                    )
                ]
                con.execute(
                    "INSERT INTO study_candidates(id,study_run_id,source_platform,"
                    "source_account_id,filter_status,audit_json,accepted_persona_id,expires_at) "
                    "VALUES(?,?,'rednote',?,'accepted',?,?,"
                    "'2026-07-30T00:00:00Z')",
                    (
                        f"candidate_{run_id}_{persona_id}",
                        run_id,
                        row[0],
                        json.dumps(
                            {
                                "accepted_persona_version_id": (
                                    f"ver_{persona_id}"
                                ),
                                "verified_constraints": [],
                                "allowed_evidence_refs": evidence_refs,
                            },
                            sort_keys=True,
                        ),
                        persona_id,
                    ),
                )
            con.commit()
        finally:
            con.close()

    def _plan(self, *, question="coffee subscription", constraints=(), required=()):
        return {
            "research_question": question,
            "target_constraints": list(constraints),
            "required_persona_ids": list(required),
            "config_version": self.config.config_version,
        }

    def _complete_screening(
        self,
        run_id,
        plan,
        persona_ids=(),
        *,
        dynamic_directions=(),
        initial_history_keyword=None,
        initial_history_status="exhausted",
    ):
        persona_ids = list(persona_ids)
        query_plan = self._query_plan_payload(
            plan["research_question"],
            plan.get("target_constraints", []),
        )
        initial_keyword = query_plan["search_directions"][0]["keyword"]
        history = [
            {
                "direction_id": "direction-1",
                "keyword": initial_history_keyword or initial_keyword,
                "priority": 1,
                "status": initial_history_status,
            },
            *[dict(item) for item in dynamic_directions],
        ]
        direction_state = {
            item["direction_id"]: {
                "search_cursor": None,
                "search_pages": 0 if item["status"] == "active" else 1,
                "discovered_post_ids": [],
                "attempted_post_ids": [],
                "processed_post_ids": [],
                "frontier_post_ids": [],
                "frontier_has_more": False,
                "provider_calls": 0,
                "usable_unique_personas": (
                    len(persona_ids)
                    if item["direction_id"] == "direction-1"
                    else 0
                ),
                "source_exhausted": item["status"] != "active",
            }
            for item in history
        }
        work_unit_state = {
            f"search:{item['direction_id']}:0": {
                "kind": "search",
                "status": (
                    "ready" if item["status"] == "active" else "exhausted"
                ),
                "retry_cycle": 0,
                "transient_failure_count": 0,
                "next_retry_at": None,
                "last_safe_failure_class": None,
            }
            for item in history
        }
        closed_circuit = {
            "state": "closed",
            "open_round": 0,
            "next_probe_at": None,
            "probe_work_unit_hash": None,
            "transient_events": [],
        }
        checkpoint = CollectionCheckpoint(
            schema_version=4,
            direction_state=direction_state,
            post_state={},
            observed_account_ids=tuple(
                f"acct_{persona_id}" for persona_id in persona_ids
            ),
            candidate_profile_state={},
            provisional_persona_ids=tuple(persona_ids),
            processed_post_count=0,
            comment_page_count=0,
            provider_calls_made=0,
            model_calls_made=0,
            recoverable_content_failure_count=0,
            safe_source_observation_count=len(persona_ids),
            stop_reason="evidence_exhausted",
            started_at=NOW,
            direction_history=tuple(history),
            work_unit_state=work_unit_state,
            provider_circuit_state={
                "tikhub": dict(closed_circuit),
                "deepseek": dict(closed_circuit),
            },
            expansion_round=len(dynamic_directions),
            planner_exhausted=True,
        ).to_dict()
        collecting = {
            "schema_version": 3,
            "query_plan": query_plan,
            "collection_checkpoint": checkpoint,
        }
        screening = {
            "schema_version": 1,
            "source_step": "collecting",
            "collection_stop_reason": "evidence_exhausted",
            "query_plan": query_plan,
            "observation_ids": [],
            "persona_ids": persona_ids,
            "observation_count": 0,
            "persona_count": len(persona_ids),
            "used_mock": False,
        }
        con = self._connect()
        try:
            con.execute(
                "UPDATE study_runs SET execution_mode='integration' "
                "WHERE id=?",
                (run_id,),
            )
            for step_name, payload in (
                ("collecting", collecting),
                ("screening", screening),
            ):
                con.execute(
                    "INSERT INTO study_steps("
                    "id,study_run_id,step_name,status,idempotency_key,"
                    "checkpoint_json,attempt_count,created_at,updated_at"
                    ") VALUES(?,?,?,'completed',?,?,1,?,?)",
                    (
                        f"step-{run_id}-{step_name}",
                        run_id,
                        step_name,
                        f"{run_id}:{step_name}",
                        json.dumps(payload, ensure_ascii=False, sort_keys=True),
                        NOW,
                        NOW,
                    ),
                )
            con.commit()
        finally:
            con.close()

    @staticmethod
    def _query_plan_payload(question, constraints):
        return {
            "research_question": question,
            "requested_sources": [
                {"platform": "rednote", "is_evidence_source": True}
            ],
            "target_constraints": list(constraints),
            "search_directions": [
                {
                    "direction_id": "direction-1",
                    "query_zh": f"养猫 功能性零食 ［冻结原题：{question}］",
                    "rationale_internal": "覆盖冻结目标人群",
                }
            ],
        }

    @staticmethod
    def _query_plan_payload(question, constraints):
        return {
            "research_question": question,
            "requested_sources": [
                {"platform": "rednote", "is_evidence_source": True}
            ],
            "target_constraints": list(constraints),
            "persona_dimension_schema": [
                {
                    "key": "usage_context",
                    "label": "使用情境",
                    "description": "本人公开表达的使用情境",
                    "value_type": "short_text",
                    "evidence_rule": "只依据本人公开表达",
                    "allow_na": True,
                }
            ],
            "search_directions": [
                {
                    "direction_id": "direction-1",
                    "keyword": "养猫 零食",
                    "intent_internal": "覆盖目标人群",
                    "expected_signal_internal": "本人使用与购买表达",
                    "initial_priority": 1,
                }
            ],
        }

    def _seed_persona(
        self,
        persona_id,
        *,
        origin="realtime",
        owner_user_id=None,
        profile=None,
        quality=0.7,
        evidence_texts=(),
        evidence_role="experience",
        run_id=None,
    ):
        persona_type = "custom" if origin == "custom" else "real"
        source_platform = None if persona_type == "custom" else "rednote"
        source_account_id = None if persona_type == "custom" else f"acct_{persona_id}"
        version_id = f"ver_{persona_id}"
        profile = profile or {
            "stable_fields": {"nickname": persona_id},
            "experience_signals": [],
            "interest_signals": ["coffee subscription"],
            "evidence_refs": [],
        }
        con = self._connect()
        try:
            original_execution_mode = None
            if run_id is not None:
                original_execution_mode = con.execute(
                    "SELECT execution_mode FROM study_runs WHERE id=?", (run_id,)
                ).fetchone()[0]
            if origin in {"mock", "dev_seed"}:
                con.execute("PRAGMA ignore_check_constraints=ON")
            con.execute(
                "INSERT INTO personas(id,persona_type,owner_user_id,source_platform,"
                "source_account_id,source_origin,availability_status,created_at,updated_at) "
                "VALUES(?,?,?,?,?,?,'active',?,?)",
                (
                    persona_id,
                    persona_type,
                    owner_user_id,
                    source_platform,
                    source_account_id,
                    origin,
                    NOW,
                    NOW,
                ),
            )
            digest = hashlib.sha256(persona_id.encode()).hexdigest()
            con.execute(
                "INSERT INTO persona_versions(id,persona_id,version_no,profile_json,"
                "evidence_digest,quality_json,created_reason,created_at) "
                "VALUES(?,?,1,?,?,?,'fixture',?)",
                (
                    version_id,
                    persona_id,
                    json.dumps(profile, ensure_ascii=False, sort_keys=True),
                    digest,
                    json.dumps({"score": quality}),
                    NOW,
                ),
            )
            for index, text in enumerate(evidence_texts, start=1):
                if run_id is None:
                    raise AssertionError("evidence fixtures require a run")
                call_id = f"call_{persona_id}_{index}"
                cache_key = f"cache_{persona_id}_{index}"
                snapshot_id = f"snap_{persona_id}_{index}"
                evidence_id = f"ev_{persona_id}_{index}"
                content_hash = hashlib.sha256(text.encode()).hexdigest()
                con.execute(
                    "UPDATE study_runs SET execution_mode='integration' WHERE id=?",
                    (run_id,),
                )
                con.execute(
                    "INSERT INTO provider_cache(cache_key,provider,operation,request_json,"
                    "response_json,fetched_at,expires_at,byte_count) "
                    "VALUES(?,'tikhub','fetch_post','{}','{}',?,'2026-07-24T09:00:00Z',2)",
                    (cache_key, NOW),
                )
                con.execute(
                    "INSERT INTO provider_calls(id,study_run_id,idempotency_key,stage,provider,"
                    "operation,request_hash,status,response_ref_type,response_ref_id,started_at,"
                    "completed_at) VALUES(?,?,?,'collecting','tikhub','fetch_post',?,'succeeded',"
                    "'provider_cache',?,?,?)",
                    (
                        call_id,
                        run_id,
                        f"idem-{call_id}",
                        content_hash,
                        cache_key,
                        NOW,
                        NOW,
                    ),
                )
                con.execute(
                    "INSERT INTO source_snapshots(id,source_platform,source_type,source_object_id,"
                    "author_source_account_id,content_text,structured_json,content_hash,fetched_at,"
                    "provider_call_id) VALUES(?,'rednote','post',?,?,?,'{}',?,?,?)",
                    (
                        snapshot_id,
                        f"post_{persona_id}_{index}",
                        source_account_id,
                        text,
                        content_hash,
                        NOW,
                        call_id,
                    ),
                )
                con.execute(
                    "INSERT INTO evidence_items(id,evidence_type,source_snapshot_id,"
                    "attributed_source_account_id,text,content_hash,created_at) "
                    "VALUES(?,'person_expression',?,?,?,?,?)",
                    (
                        evidence_id,
                        snapshot_id,
                        source_account_id,
                        text,
                        content_hash,
                        NOW,
                    ),
                )
                con.execute(
                    "INSERT INTO persona_version_evidence(persona_version_id,evidence_id,evidence_role) "
                    "VALUES(?,?,?)",
                    (version_id, evidence_id, evidence_role),
                )
                con.execute(
                    "INSERT INTO study_source_observations("
                    "id,study_run_id,source_snapshot_id,direction_id,fetched_at,"
                    "provider_call_id) VALUES(?,?,?,?,?,?)",
                    (
                        f"obs_{persona_id}_{index}",
                        run_id,
                        snapshot_id,
                        "direction-1",
                        NOW,
                        call_id,
                    ),
                )
            if original_execution_mode == "fixture":
                con.execute(
                    "UPDATE study_runs SET execution_mode='fixture' WHERE id=?",
                    (run_id,),
                )
            con.commit()
        finally:
            con.close()
        return persona_id

    def _insert_study_profile(
        self,
        run_id,
        persona_id,
        *,
        sequence=1,
        persona_version_id=None,
        source_account_id=None,
        evidence_depth="thin",
        cohort_eligibility="unknown",
        dimension_values=None,
        allowed_evidence_refs=None,
    ):
        persona_version_id = persona_version_id or f"ver_{persona_id}"
        source_account_id = source_account_id or f"acct_{persona_id}"
        con = self._connect()
        try:
            if allowed_evidence_refs is None:
                allowed_evidence_refs = [
                    row[0]
                    for row in con.execute(
                        "SELECT evidence_id FROM persona_version_evidence "
                        "WHERE persona_version_id=? ORDER BY evidence_id",
                        (persona_version_id,),
                    )
                ]
            if dimension_values is None:
                dimension_values = [
                    {
                        "dimension_key": "usage_context",
                        "value": "direct expression",
                        "status": "evidenced",
                        "confidence": "medium",
                        "evidence_refs": list(allowed_evidence_refs),
                    }
                ]
            con.execute(
                "INSERT INTO study_persona_profiles("
                "id,study_run_id,source_account_id,persona_id,"
                "persona_version_id,discovered_sequence,evidence_depth,"
                "cohort_eligibility,dimension_values_json,"
                "allowed_evidence_refs_json,created_at,updated_at"
                ") VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    f"profile_{run_id}_{persona_id}",
                    run_id,
                    source_account_id,
                    persona_id,
                    persona_version_id,
                    sequence,
                    evidence_depth,
                    cohort_eligibility,
                    json.dumps(dimension_values, ensure_ascii=False),
                    json.dumps(allowed_evidence_refs, ensure_ascii=False),
                    NOW,
                    NOW,
                ),
            )
            con.commit()
        finally:
            con.close()

    def _favorite(self, persona_id, *, owner_user_id=1):
        con = self._connect()
        try:
            con.execute(
                "INSERT INTO persona_library_memberships(owner_user_id,persona_id,created_at,updated_at) "
                "VALUES(?,?,?,?)",
                (owner_user_id, persona_id, NOW, NOW),
            )
            con.commit()
        finally:
            con.close()

    def _link_first_evidence(self, target_persona_id, source_persona_id):
        con = self._connect()
        try:
            target_version = con.execute(
                "SELECT id FROM persona_versions WHERE persona_id=?", (target_persona_id,)
            ).fetchone()[0]
            evidence_id = con.execute(
                "SELECT link.evidence_id FROM persona_version_evidence link "
                "JOIN persona_versions version ON version.id=link.persona_version_id "
                "WHERE version.persona_id=? ORDER BY link.evidence_id LIMIT 1",
                (source_persona_id,),
            ).fetchone()[0]
            con.execute(
                "INSERT INTO persona_version_evidence(persona_version_id,evidence_id,evidence_role) "
                "VALUES(?,?,'interest')",
                (target_version, evidence_id),
            )
            con.commit()
        finally:
            con.close()

    def _config_with_candidate_limit(self, limit):
        values = dict(self.config.retrieval.values)
        values["candidate_limit"] = limit
        return replace(
            self.config,
            retrieval=ConfigSection(MappingProxyType(values)),
        )

    def _config_with_persona_limit(self, limit):
        values = dict(self.config.collection.values)
        values["valid_persona_limit"] = limit
        return replace(
            self.config,
            collection=ConfigSection(MappingProxyType(values)),
        )

    def test_quote_fts_phrase_escapes_embedded_double_quotes(self):
        self.assertEqual(quote_fts_phrase('coffee "trial"'), '"coffee ""trial"""')

    def test_hard_constraints_require_matching_profile_and_linked_evidence(self):
        plan = self._plan(
            constraints=({"field": "age", "operator": "equals", "value": "31-40"},)
        )
        run_id = self._create_run(plan=plan)
        matching = self._seed_persona(
            "per_match",
            profile={
                "stable_fields": {
                    "age": {
                        "value": "31-40",
                        "evidence_refs": ["ev_per_match_1"],
                    }
                }
            },
            evidence_texts=("本人年龄 31-40",),
            evidence_role="identity",
            run_id=run_id,
        )
        self._seed_persona(
            "per_na",
            profile={"stable_fields": {"age": "NA"}},
            evidence_texts=("年龄未知",),
            run_id=run_id,
        )
        self._seed_persona(
            "per_wrong",
            profile={"stable_fields": {"age": "18-24"}},
            evidence_texts=("本人年龄 18-24",),
            run_id=run_id,
        )
        self._seed_persona(
            "per_model_guess",
            profile={"stable_fields": {"age": "31-40"}},
        )
        self._accept_discovered(run_id, matching)
        panel = self.builder.build(
            run_id, plan, ["per_match", "per_na", "per_wrong", "per_model_guess"]
        )

        self.assertEqual([member.persona_id for member in panel.members], [matching])
        self.assertEqual(panel.actual_size, 1)

    def test_screening_constraints_use_run_scoped_qualification_for_discovered_only(self):
        plan = self._plan(
            question="本研究仅限养猫人群的功能性零食需求"
        )
        run_id = self._create_run(plan=plan)
        qualified = self._seed_persona(
            "per_qualified",
            profile={
                "stable_fields": {},
                "experience_signals": [],
                "interest_signals": ["猫咪功能性零食"],
                "evidence_refs": ["ev_per_qualified_1"],
            },
            evidence_texts=("我家猫会吃功能性零食。",),
            evidence_role="expression",
            run_id=run_id,
        )
        tampered = self._seed_persona(
            "per_tampered",
            profile={
                "stable_fields": {},
                "experience_signals": [],
                "interest_signals": ["猫咪功能性零食"],
                "evidence_refs": ["ev_per_tampered_1"],
            },
            evidence_texts=("我家猫会吃功能性零食。",),
            evidence_role="expression",
            run_id=run_id,
        )
        malformed = self._seed_persona(
            "per_malformed",
            profile={
                "stable_fields": {},
                "experience_signals": [],
                "interest_signals": ["猫咪功能性零食"],
                "evidence_refs": ["ev_per_malformed_1"],
            },
            evidence_texts=("我家猫会吃功能性零食。",),
            evidence_role="expression",
            run_id=run_id,
        )
        self._seed_persona(
            "per_unrelated_platform",
            profile={
                "stable_fields": {},
                "experience_signals": [],
                "interest_signals": ["猫咪功能性零食"],
                "evidence_refs": [],
            },
        )
        self._accept_discovered(run_id, qualified)
        self._accept_discovered(run_id, tampered)
        self._accept_discovered(run_id, malformed)
        constraint = {
            "field": "experience",
            "operator": "contains",
            "value": "养猫人群",
        }
        qualification = {
            **constraint,
            "evidence_refs": ["ev_per_qualified_1"],
        }
        query_plan = self._query_plan_payload(
            plan["research_question"], [constraint]
        )
        closed_circuit = {
            "state": "closed",
            "open_round": 0,
            "next_probe_at": None,
            "probe_work_unit_hash": None,
            "transient_events": [],
        }
        collection_checkpoint = CollectionCheckpoint(
            schema_version=4,
            direction_state={
                "direction-1": {
                    "search_cursor": None,
                    "search_pages": 1,
                    "discovered_post_ids": [],
                    "attempted_post_ids": [],
                    "processed_post_ids": [],
                    "frontier_post_ids": [],
                    "frontier_has_more": False,
                    "provider_calls": 1,
                    "usable_unique_personas": 3,
                    "source_exhausted": True,
                }
            },
            post_state={},
            observed_account_ids=(
                "acct_per_qualified",
                "acct_per_tampered",
                "acct_per_malformed",
            ),
            candidate_profile_state={},
            provisional_persona_ids=(
                qualified,
                tampered,
                malformed,
            ),
            processed_post_count=0,
            comment_page_count=0,
            provider_calls_made=1,
            model_calls_made=0,
            recoverable_content_failure_count=0,
            safe_source_observation_count=0,
            stop_reason="target_reached",
            started_at=NOW,
            direction_history=(
                {
                    "direction_id": "direction-1",
                    "keyword": query_plan["search_directions"][0]["keyword"],
                    "priority": 1,
                    "status": "exhausted",
                },
            ),
            work_unit_state={
                "search:direction-1:0": {
                    "kind": "search",
                    "status": "exhausted",
                    "retry_cycle": 0,
                    "transient_failure_count": 0,
                    "next_retry_at": None,
                    "last_safe_failure_class": None,
                }
            },
            provider_circuit_state={
                "tikhub": dict(closed_circuit),
                "deepseek": dict(closed_circuit),
            },
            planner_exhausted=True,
        ).to_dict()
        screening_checkpoint = {
            "schema_version": 1,
            "source_step": "collecting",
            "collection_stop_reason": "target_reached",
            "query_plan": query_plan,
            "observation_ids": ["obs-qualified"],
            "persona_ids": [qualified, tampered, malformed],
            "observation_count": 1,
            "persona_count": 3,
            "used_mock": False,
        }
        con = self._connect()
        try:
            con.execute(
                "UPDATE study_runs SET execution_mode='integration' WHERE id=?",
                (run_id,),
            )
            con.execute(
                "UPDATE study_candidates SET audit_json=? "
                "WHERE study_run_id=? AND accepted_persona_id=?",
                (
                    json.dumps(
                        {
                            "accepted_persona_version_id": "ver_per_qualified",
                            "verified_constraints": [qualification],
                        }
                    ),
                    run_id,
                    qualified,
                ),
            )
            con.execute(
                "UPDATE study_candidates SET audit_json=? "
                "WHERE study_run_id=? AND accepted_persona_id=?",
                (
                    json.dumps(
                        {
                            "accepted_persona_version_id": "ver_per_malformed",
                            "verified_constraints": [
                                {
                                    **qualification,
                                    "field": ["experience"],
                                    "evidence_refs": ["ev_per_malformed_1"],
                                }
                            ],
                        }
                    ),
                    run_id,
                    malformed,
                ),
            )
            con.execute(
                "UPDATE study_candidates SET audit_json=? "
                "WHERE study_run_id=? AND accepted_persona_id=?",
                (
                    json.dumps(
                        {
                            "accepted_persona_version_id": "ver_per_tampered",
                            "verified_constraints": [qualification],
                        }
                    ),
                    run_id,
                    tampered,
                ),
            )
            for sequence, persona_id in enumerate(
                (qualified, tampered, malformed),
                start=1,
            ):
                con.execute(
                    "INSERT INTO study_persona_profiles("
                    "id,study_run_id,source_account_id,persona_id,"
                    "persona_version_id,discovered_sequence,evidence_depth,"
                    "cohort_eligibility,dimension_values_json,"
                    "allowed_evidence_refs_json,created_at,updated_at"
                    ") VALUES(?,?,?,?,?,?,'thin','evidenced',?,?,?,?)",
                    (
                        f"profile_{run_id}_{persona_id}",
                        run_id,
                        f"acct_{persona_id}",
                        persona_id,
                        f"ver_{persona_id}",
                        sequence,
                        json.dumps(
                            [
                                {
                                    "dimension_key": "usage_context",
                                    "value": "direct expression",
                                    "status": "evidenced",
                                    "confidence": "medium",
                                    "evidence_refs": [
                                        f"ev_{persona_id}_1"
                                    ],
                                }
                            ]
                        ),
                        json.dumps([f"ev_{persona_id}_1"]),
                        NOW,
                        NOW,
                    ),
                )
            con.execute(
                "INSERT INTO study_steps(id,study_run_id,step_name,status,idempotency_key,"
                "checkpoint_json,attempt_count,created_at,updated_at) "
                "VALUES(?,?, 'collecting','completed',?,?,1,?,?)",
                (
                    f"step-{run_id}-collecting",
                    run_id,
                    f"{run_id}:collecting",
                    json.dumps(
                        {
                            "schema_version": 3,
                            "query_plan": query_plan,
                            "collection_checkpoint": collection_checkpoint,
                        },
                        ensure_ascii=False,
                        sort_keys=True,
                    ),
                    NOW,
                    NOW,
                ),
            )
            con.execute(
                "INSERT INTO study_steps(id,study_run_id,step_name,status,idempotency_key,"
                "checkpoint_json,attempt_count,created_at,updated_at) "
                "VALUES(?,?, 'screening','completed',?,?,1,?,?)",
                (
                    f"step-{run_id}-screening",
                    run_id,
                    f"{run_id}:screening",
                    json.dumps(screening_checkpoint, ensure_ascii=False, sort_keys=True),
                    NOW,
                    NOW,
                ),
            )
            con.execute(
                "INSERT INTO persona_versions(id,persona_id,version_no,profile_json,"
                "evidence_digest,quality_json,created_reason,created_at) "
                "VALUES('ver_per_qualified_new','per_qualified',2,'{}',"
                "'0000000000000000000000000000000000000000000000000000000000000000',"
                "'{\"score\":0.9}','later-study',?)",
                (NOW,),
            )
            con.commit()
        finally:
            con.close()

        panel = self.builder.build(
            run_id, plan, [qualified, tampered, malformed]
        )

        self.assertEqual([member.persona_id for member in panel.members], [qualified])
        self.assertEqual(panel.members[0].persona_version_id, "ver_per_qualified")

    def test_completed_screening_without_canonical_collecting_plan_fails_closed(self):
        plan = self._plan(question="养猫人群的功能性零食需求")
        run_id = self._create_run(plan=plan)
        con = self._connect()
        try:
            con.execute(
                "UPDATE study_runs SET execution_mode='integration' WHERE id=?",
                (run_id,),
            )
            con.execute(
                "INSERT INTO study_steps(id,study_run_id,step_name,status,idempotency_key,"
                "checkpoint_json,attempt_count,created_at,updated_at) "
                "VALUES(?,?, 'screening','completed',?,?,1,?,?)",
                (
                    f"step-{run_id}-screening",
                    run_id,
                    f"{run_id}:screening",
                    json.dumps({"schema_version": 1, "used_mock": False}),
                    NOW,
                    NOW,
                ),
            )
            con.commit()
        finally:
            con.close()

        with self.assertRaises(PanelConfigurationMismatch):
            self.builder.build(run_id, plan, [])

    def test_real_panel_without_completed_screening_fails_closed(self):
        plan = self._plan(question="养猫人群的功能性零食需求")
        run_id = self._create_run(plan=plan)
        con = self._connect()
        try:
            con.execute(
                "UPDATE study_runs SET execution_mode='integration' WHERE id=?",
                (run_id,),
            )
            con.commit()
        finally:
            con.close()

        with self.assertRaises(PanelConfigurationMismatch):
            self.builder.build(run_id, plan, [])

    def test_panel_accepts_canonical_checkpoint_with_dynamic_direction(self):
        persona_id = "per_dynamic_contract"
        plan = self._plan()
        run_id = self._create_run(plan=plan)
        self._seed_persona(
            persona_id,
            evidence_texts=("direct dynamic-direction expression",),
            run_id=run_id,
        )
        self._accept_discovered(run_id, persona_id)
        self._complete_screening(
            run_id,
            plan,
            (persona_id,),
            dynamic_directions=(
                {
                    "direction_id": "direction-2",
                    "keyword": "猫咪软便",
                    "priority": 2,
                    "status": "exhausted",
                },
            ),
        )
        self._insert_study_profile(run_id, persona_id, sequence=1)

        panel = self.builder.build(run_id, plan, (persona_id,))

        self.assertEqual(panel.actual_size, 1)
        self.assertEqual(panel.members[0].persona_id, persona_id)

    def test_panel_rejects_soft_paused_direction_with_open_search_source(self):
        persona_id = "per_soft_paused_contract"
        plan = self._plan()
        run_id = self._create_run(plan=plan)
        self._seed_persona(
            persona_id,
            evidence_texts=("direct soft-paused expression",),
            run_id=run_id,
        )
        self._accept_discovered(run_id, persona_id)
        self._complete_screening(run_id, plan, (persona_id,))
        self._insert_study_profile(run_id, persona_id, sequence=1)
        con = self._connect()
        try:
            rows = {
                row["step_name"]: row
                for row in con.execute(
                    "SELECT step_name,checkpoint_json FROM study_steps "
                    "WHERE study_run_id=? AND step_name IN ('collecting','screening')",
                    (run_id,),
                )
            }
            collecting = json.loads(rows["collecting"]["checkpoint_json"])
            checkpoint = collecting["collection_checkpoint"]
            checkpoint["stop_reason"] = "target_reached"
            checkpoint["direction_history"][0]["status"] = "soft_paused"
            checkpoint["direction_state"]["direction-1"].update(
                {
                    "discovered_post_ids": ["post-1"],
                    "attempted_post_ids": ["post-1"],
                    "processed_post_ids": ["post-1"],
                    "source_exhausted": False,
                }
            )
            checkpoint["post_state"]["post-1"] = {
                "direction_id": "direction-1",
                "comment_cursor": "page-6",
                "comment_pages": 5,
                "usable_unique_personas": 1,
                "last_page_gain": 1,
                "has_more": True,
                "detail_status": "processed",
                "settled_comment_pages": 5,
            }
            checkpoint["processed_post_count"] = 1
            checkpoint["comment_page_count"] = 5
            checkpoint["work_unit_state"][
                "comments:direction-1:post-1:5"
            ] = {
                "kind": "comments",
                "status": "soft_paused",
                "retry_cycle": 0,
                "transient_failure_count": 0,
                "next_retry_at": None,
                "last_safe_failure_class": None,
            }
            screening = json.loads(rows["screening"]["checkpoint_json"])
            screening["collection_stop_reason"] = "target_reached"
            con.execute(
                "UPDATE study_steps SET checkpoint_json=? "
                "WHERE study_run_id=? AND step_name='collecting'",
                (
                    json.dumps(collecting, ensure_ascii=False, sort_keys=True),
                    run_id,
                ),
            )
            con.execute(
                "UPDATE study_steps SET checkpoint_json=? "
                "WHERE study_run_id=? AND step_name='screening'",
                (
                    json.dumps(screening, ensure_ascii=False, sort_keys=True),
                    run_id,
                ),
            )
            con.commit()
        finally:
            con.close()

        with self.assertRaises(PanelConfigurationMismatch):
            self.builder.build(run_id, plan, (persona_id,))

        checkpoint["direction_state"]["direction-1"][
            "source_exhausted"
        ] = True
        con = self._connect()
        try:
            con.execute(
                "UPDATE study_steps SET checkpoint_json=? "
                "WHERE study_run_id=? AND step_name='collecting'",
                (
                    json.dumps(collecting, ensure_ascii=False, sort_keys=True),
                    run_id,
                ),
            )
            con.commit()
        finally:
            con.close()

        panel = self.builder.build(run_id, plan, (persona_id,))

        self.assertEqual(panel.actual_size, 1)

    def test_panel_rejects_six_active_collecting_directions(self):
        plan = self._plan()
        run_id = self._create_run(plan=plan)
        self._complete_screening(
            run_id,
            plan,
            initial_history_status="active",
            dynamic_directions=tuple(
                {
                    "direction_id": f"direction-{index}",
                    "keyword": f"dynamic-keyword-{index}",
                    "priority": index,
                    "status": "active",
                }
                for index in range(2, 7)
            ),
        )

        with self.assertRaises(PanelConfigurationMismatch):
            self.builder.build(run_id, plan, ())

    def test_panel_rejects_noncanonical_candidate_pending_graph(self):
        plan = self._plan()
        run_id = self._create_run(plan=plan)
        self._complete_screening(
            run_id,
            plan,
            initial_history_status="active",
        )
        candidate_work_id = (
            f"candidate-profile:{safe_fragment('acct-1')}:1"
        )
        con = self._connect()
        try:
            row = con.execute(
                "SELECT checkpoint_json FROM study_steps "
                "WHERE study_run_id=? AND step_name='collecting'",
                (run_id,),
            ).fetchone()
            collecting = json.loads(row["checkpoint_json"])
            checkpoint = collecting["collection_checkpoint"]
            checkpoint["direction_state"]["direction-1"][
                "processed_post_ids"
            ] = ["post-1"]
            checkpoint["post_state"]["post-1"] = {
                "direction_id": "direction-1",
                "comment_cursor": "page-2",
                "comment_pages": 1,
                "usable_unique_personas": 0,
                "last_page_gain": 0,
                "has_more": True,
            }
            checkpoint["processed_post_count"] = 1
            checkpoint["comment_page_count"] = 1
            pending = {
                "work_unit_id": candidate_work_id,
                "direction_id": "direction-1",
                "post_id": "post-1",
                "candidate_id": "candidate:acct-1:comment-1",
                "display_name": "用户acct-1",
                "post_evidence_ref": "src:post:post-1",
                "expression_context_refs": {
                    "ev:comment:comment-1": ["src:post:post-1"]
                },
                "allowed_evidence_refs": [
                    "ev:comment:comment-1",
                    "src:post:post-1",
                ],
                "account_snapshot_id": None,
                "account_evidence_id": None,
                "source_kind": "comment_page",
                "comment_page_no": 0,
            }
            checkpoint["candidate_profile_state"] = {
                "acct-1": {"pending_profile": pending},
                "acct-2": {"pending_profile": dict(pending)},
            }
            checkpoint["work_unit_state"][candidate_work_id] = {
                "kind": "candidate_profile",
                "status": "ready",
                "retry_cycle": 0,
                "transient_failure_count": 0,
                "next_retry_at": None,
                "last_safe_failure_class": None,
            }
            con.execute(
                "UPDATE study_steps SET checkpoint_json=? "
                "WHERE study_run_id=? AND step_name='collecting'",
                (
                    json.dumps(collecting, ensure_ascii=False, sort_keys=True),
                    run_id,
                ),
            )
            con.commit()
        finally:
            con.close()

        with self.assertRaises(PanelConfigurationMismatch):
            self.builder.build(run_id, plan, ())

        con = self._connect()
        try:
            counts = tuple(
                con.execute(
                    f"SELECT COUNT(*) FROM {table} WHERE study_run_id=?",
                    (run_id,),
                ).fetchone()[0]
                for table in (
                    "study_panel_snapshots",
                    "persona_responses",
                    "report_versions",
                )
            )
        finally:
            con.close()
        self.assertEqual(counts, (0, 0, 0))

    def test_panel_rejects_mutated_initial_direction_history(self):
        persona_id = "per_mutated_initial_direction"
        plan = self._plan()
        run_id = self._create_run(plan=plan)
        self._seed_persona(
            persona_id,
            evidence_texts=("direct initial-direction expression",),
            run_id=run_id,
        )
        self._accept_discovered(run_id, persona_id)
        self._complete_screening(
            run_id,
            plan,
            (persona_id,),
            initial_history_keyword="tampered keyword",
        )
        self._insert_study_profile(run_id, persona_id, sequence=1)

        with self.assertRaises(PanelConfigurationMismatch):
            self.builder.build(run_id, plan, (persona_id,))

    def test_panel_rejects_noncanonical_collecting_envelope_version(self):
        plan = self._plan()
        run_id = self._create_run(plan=plan)
        self._complete_screening(run_id, plan)
        con = self._connect()
        try:
            row = con.execute(
                "SELECT checkpoint_json FROM study_steps "
                "WHERE study_run_id=? AND step_name='collecting'",
                (run_id,),
            ).fetchone()
            checkpoint = json.loads(row["checkpoint_json"])
            checkpoint["schema_version"] = 2
            con.execute(
                "UPDATE study_steps SET checkpoint_json=? "
                "WHERE study_run_id=? AND step_name='collecting'",
                (
                    json.dumps(checkpoint, ensure_ascii=False, sort_keys=True),
                    run_id,
                ),
            )
            con.commit()
        finally:
            con.close()

        with self.assertRaises(PanelConfigurationMismatch):
            self.builder.build(run_id, plan, ())

    def test_zero_candidates_freezes_empty_snapshot_then_signals_no_valid_persona(self):
        run_id = self._create_run()

        with self.assertRaises(NoValidPersona) as raised:
            self.builder.build(run_id, self._plan(), [])

        self.assertEqual(raised.exception.code, "no_valid_persona")
        self.assertEqual(raised.exception.snapshot.actual_size, 0)
        con = self._connect()
        try:
            snapshot = con.execute(
                "SELECT target_size,actual_size FROM study_panel_snapshots WHERE study_run_id=?",
                (run_id,),
            ).fetchone()
            report_count = con.execute(
                "SELECT COUNT(*) FROM report_versions WHERE study_run_id=?", (run_id,)
            ).fetchone()[0]
            status = con.execute(
                "SELECT status,error_code FROM study_runs WHERE id=?", (run_id,)
            ).fetchone()
        finally:
            con.close()
        self.assertEqual(tuple(snapshot), (200, 0))
        self.assertEqual(report_count, 0)
        self.assertEqual(tuple(status), ("building_panel", None))

        with self.assertRaises(NoValidPersona) as retried:
            self.builder.build(run_id, self._plan(), [])
        self.assertEqual(retried.exception.snapshot.id, raised.exception.snapshot.id)
        con = self._connect()
        try:
            snapshot_count = con.execute(
                "SELECT COUNT(*) FROM study_panel_snapshots WHERE study_run_id=?",
                (run_id,),
            ).fetchone()[0]
        finally:
            con.close()
        self.assertEqual(snapshot_count, 1)

    def test_panel_sizes_are_exact_for_37_200_and_205_candidates(self):
        for candidate_count, expected in ((37, 37), (200, 200), (205, 200)):
            with self.subTest(candidate_count=candidate_count):
                plan = self._plan(question=f"topic {candidate_count}")
                run_id = self._create_run(plan=plan)
                ids = [
                    self._seed_persona(
                        f"per_{candidate_count}_{index:03d}",
                        profile={
                            "stable_fields": {"nickname": f"fixture {index}"},
                            "interest_signals": [f"topic {candidate_count}"],
                        },
                    )
                    for index in range(candidate_count)
                ]
                panel = self.builder.build(run_id, plan, ids)
                self.assertEqual(panel.actual_size, expected)
                self.assertEqual(len({member.persona_id for member in panel.members}), expected)

    def test_local_valid_persona_limit_caps_frozen_membership(self):
        plan = self._plan(question="local ten Persona study")
        run_id = self._create_run(plan=plan)
        ids = [
            self._seed_persona(
                f"per_local_{index:02d}",
                profile={
                    "stable_fields": {"nickname": f"fixture {index}"},
                    "interest_signals": ["local ten Persona study"],
                },
            )
            for index in range(12)
        ]
        builder = PanelBuilder(
            self.repo,
            self._config_with_persona_limit(10),
            clock=FixedClock(),
        )

        panel = builder.build(run_id, plan, ids)

        self.assertEqual(panel.target_size, 200)
        self.assertEqual(panel.actual_size, 10)
        self.assertEqual(len(panel.members), 10)

    def test_accepted_candidate_without_study_profile_is_not_frozen(self):
        plan = self._plan(question="run scoped profile")
        run_id = self._create_run(plan=plan)
        persona_id = self._seed_persona(
            "per_missing_profile",
            evidence_texts=("direct expression",),
            run_id=run_id,
        )
        self._accept_discovered(run_id, persona_id)
        self._complete_screening(run_id, plan, (persona_id,))

        with self.assertRaises(NoValidPersona) as caught:
            self.builder.build(run_id, plan, (persona_id,))

        self.assertEqual(caught.exception.snapshot.actual_size, 0)
        con = self._connect()
        try:
            row = con.execute(
                "SELECT actual_size FROM study_panel_snapshots WHERE study_run_id=?",
                (run_id,),
            ).fetchone()
        finally:
            con.close()
        self.assertEqual(row[0], 0)

    def test_profile_version_mismatch_is_not_frozen(self):
        plan = self._plan(question="version closure")
        run_id = self._create_run(plan=plan)
        persona_id = self._seed_persona(
            "per_profile_version",
            evidence_texts=("accepted version expression",),
            run_id=run_id,
        )
        other_id = self._seed_persona(
            "per_other_version",
            evidence_texts=("other expression",),
            run_id=run_id,
        )
        self._accept_discovered(run_id, persona_id)
        self._complete_screening(run_id, plan, (persona_id,))
        self._insert_study_profile(
            run_id,
            persona_id,
            persona_version_id=f"ver_{other_id}",
            source_account_id=f"acct_{persona_id}",
        )

        with self.assertRaises(NoValidPersona):
            self.builder.build(run_id, plan, (persona_id,))

    def test_profile_evidence_must_be_persona_and_run_closed(self):
        cases = ("wrong_version", "wrong_account", "not_observed")
        for case in cases:
            with self.subTest(case=case):
                plan = self._plan(question=f"evidence closure {case}")
                run_id = self._create_run(plan=plan)
                persona_id = self._seed_persona(
                    f"per_{case}",
                    evidence_texts=("candidate expression",),
                    run_id=run_id,
                )
                evidence_id = f"ev_{persona_id}_1"
                if case == "wrong_version":
                    other_id = self._seed_persona(
                        f"per_{case}_other",
                        evidence_texts=("other expression",),
                        run_id=run_id,
                    )
                    evidence_id = f"ev_{other_id}_1"
                self._accept_discovered(run_id, persona_id)
                self._complete_screening(run_id, plan, (persona_id,))
                self._insert_study_profile(
                    run_id,
                    persona_id,
                    source_account_id=(
                        "acct_wrong"
                        if case == "wrong_account"
                        else f"acct_{persona_id}"
                    ),
                    allowed_evidence_refs=[evidence_id],
                )
                con = self._connect()
                try:
                    if case == "not_observed":
                        con.execute(
                            "DELETE FROM study_source_observations "
                            "WHERE study_run_id=? AND source_snapshot_id=?",
                            (run_id, f"snap_{persona_id}_1"),
                        )
                    con.commit()
                finally:
                    con.close()

                with self.assertRaises(NoValidPersona):
                    self.builder.build(run_id, plan, (persona_id,))

    def test_malformed_profile_evidence_refs_are_not_frozen(self):
        for case in ("empty", "duplicate", "blank", "dimension_not_array"):
            with self.subTest(case=case):
                plan = self._plan(question=f"profile shape {case}")
                run_id = self._create_run(plan=plan)
                persona_id = self._seed_persona(
                    f"per_shape_{case}",
                    evidence_texts=("shape expression",),
                    run_id=run_id,
                )
                evidence_id = f"ev_{persona_id}_1"
                refs = {
                    "empty": [],
                    "duplicate": [evidence_id, evidence_id],
                    "blank": [""],
                    "dimension_not_array": [evidence_id],
                }[case]
                self._accept_discovered(run_id, persona_id)
                self._complete_screening(run_id, plan, (persona_id,))
                self._insert_study_profile(
                    run_id,
                    persona_id,
                    allowed_evidence_refs=refs,
                )
                if case == "dimension_not_array":
                    con = self._connect()
                    try:
                        con.execute("PRAGMA ignore_check_constraints=ON")
                        con.execute(
                            "UPDATE study_persona_profiles "
                            "SET dimension_values_json='{}' "
                            "WHERE study_run_id=? AND persona_id=?",
                            (run_id, persona_id),
                        )
                        con.commit()
                    finally:
                        con.close()

                with self.assertRaises(NoValidPersona):
                    self.builder.build(run_id, plan, (persona_id,))

    def test_unknown_thin_profile_can_enter_without_hard_constraints(self):
        plan = self._plan(question="thin but directly evidenced")
        run_id = self._create_run(plan=plan)
        persona_id = self._seed_persona(
            "per_unknown_thin",
            evidence_texts=("one meaningful direct expression",),
            run_id=run_id,
        )
        self._accept_discovered(run_id, persona_id)
        self._complete_screening(run_id, plan, (persona_id,))
        self._insert_study_profile(
            run_id,
            persona_id,
            evidence_depth="thin",
            cohort_eligibility="unknown",
        )

        panel = self.builder.build(run_id, plan, (persona_id,))

        self.assertEqual([member.persona_id for member in panel.members], [persona_id])

    def test_required_real_without_same_run_profile_is_unavailable(self):
        required = "per_required_without_profile"
        plan = self._plan(question="required run closure", required=(required,))
        run_id = self._create_run(plan=plan)
        self._seed_persona(
            required,
            evidence_texts=("required expression",),
            run_id=run_id,
        )
        self._favorite(required)
        self._complete_screening(run_id, plan, ())

        with self.assertRaises(RequiredPersonaUnavailable):
            self.builder.build(run_id, plan, ())

    def test_freeze_transaction_rolls_back_profile_drift(self):
        plan = self._plan(question="freeze transaction revalidation")
        run_id = self._create_run(plan=plan)
        persona_id = self._seed_persona(
            "per_profile_drift",
            evidence_texts=("stable expression before freeze",),
            run_id=run_id,
        )
        self._accept_discovered(run_id, persona_id)
        self._complete_screening(run_id, plan, (persona_id,))
        self._insert_study_profile(run_id, persona_id)
        original_connect = self.builder._connect
        call_count = 0

        def connect_with_drift():
            nonlocal call_count
            call_count += 1
            if call_count == 2:
                mutation = original_connect()
                try:
                    mutation.execute(
                        "UPDATE study_persona_profiles "
                        "SET allowed_evidence_refs_json='[]' "
                        "WHERE study_run_id=? AND persona_id=?",
                        (run_id, persona_id),
                    )
                    mutation.commit()
                finally:
                    mutation.close()
            return original_connect()

        with patch.object(
            self.builder, "_connect", side_effect=connect_with_drift
        ):
            with self.assertRaises(PanelConfigurationMismatch):
                self.builder.build(run_id, plan, (persona_id,))

        con = self._connect()
        try:
            snapshot_count = con.execute(
                "SELECT COUNT(*) FROM study_panel_snapshots WHERE study_run_id=?",
                (run_id,),
            ).fetchone()[0]
            member_count = con.execute(
                "SELECT COUNT(*) FROM study_panel_members member "
                "JOIN study_panel_snapshots snapshot "
                "ON snapshot.id=member.panel_snapshot_id "
                "WHERE snapshot.study_run_id=?",
                (run_id,),
            ).fetchone()[0]
        finally:
            con.close()
        self.assertEqual((snapshot_count, member_count), (0, 0))

    def test_v2_panel_uses_discovery_sequence_and_does_not_fill_from_library(self):
        required = "per_required_v2"
        discovered = ("per_v2_a", "per_v2_b", "per_v2_c")
        unrelated = "per_unrelated_v2"
        plan = self._plan(required=(required,))
        run_id = self._create_run(plan=plan)
        self._seed_persona(
            required,
            origin="historical_import",
            quality=0.01,
            evidence_texts=("required direct expression",),
            run_id=run_id,
        )
        self._favorite(required)
        for persona_id in discovered:
            self._seed_persona(
                persona_id,
                quality=0.99,
                evidence_texts=(f"{persona_id} direct expression",),
                run_id=run_id,
            )
        self._seed_persona(unrelated, quality=0.99)
        self._accept_discovered(run_id, *discovered)
        self._complete_screening(run_id, plan, discovered)
        for sequence, persona_id in (
            (2, "per_v2_a"),
            (1, "per_v2_b"),
            (3, "per_v2_c"),
            (4, required),
        ):
            self._insert_study_profile(
                run_id,
                persona_id,
                sequence=sequence,
            )

        panel = self.builder.build(
            run_id,
            plan,
            ("per_v2_c", "per_v2_a", "per_v2_b"),
        )

        self.assertEqual(
            [member.persona_id for member in panel.members],
            [required, "per_v2_b", "per_v2_a", "per_v2_c"],
        )
        self.assertNotIn(
            unrelated, [member.persona_id for member in panel.members]
        )
        self.assertEqual(
            [
                member.selection_reason
                for member in panel.members
                if member.persona_id != required
            ],
            ["realtime_discovery"] * len(discovered),
        )
        self.assertNotIn(
            "platform_library_reuse",
            [member.selection_reason for member in panel.members],
        )

    def test_v2_empty_discovery_never_reuses_relevant_global_library(self):
        plan = self._plan(question="cat sensitive stomach snack")
        run_id = self._create_run(plan=plan)
        self._complete_screening(run_id, plan, ())
        self._seed_persona(
            "per_global_related",
            profile={
                "stable_fields": {"nickname": "global related"},
                "interest_signals": ["cat sensitive stomach snack"],
            },
        )
        model = FakeRelevanceModel(run_id)
        builder = PanelBuilder(
            self.repo,
            self.config,
            clock=FixedClock(),
            model_client=model,
        )

        with self.assertRaises(NoValidPersona) as raised:
            builder.build(run_id, plan, [])

        self.assertEqual(raised.exception.snapshot.actual_size, 0)
        self.assertEqual(model.requests, [])
        con = self._connect()
        try:
            reasons = con.execute(
                "SELECT selection_reason FROM study_panel_members "
                "WHERE panel_snapshot_id=?",
                (raised.exception.snapshot.id,),
            ).fetchall()
        finally:
            con.close()
        self.assertEqual(reasons, [])

    def test_required_persona_takes_a_slot_and_more_than_200_is_rejected(self):
        required = "per_required"
        plan = self._plan(required=(required,))
        run_id = self._create_run(plan=plan)
        ordinary = [self._seed_persona(f"per_ordinary_{index:03d}", quality=1.0) for index in range(200)]
        self._seed_persona(required, origin="historical_import", quality=0.01)
        self._favorite(required)
        panel = self.builder.build(
            run_id,
            plan,
            ordinary,
        )
        self.assertEqual(panel.actual_size, 200)
        self.assertIn(required, [member.persona_id for member in panel.members])
        required_member = next(m for m in panel.members if m.persona_id == required)
        self.assertEqual(required_member.selection_reason, "required_personal")
        self.assertEqual(required_member.source_origin, "historical_import")

        too_many_plan = self._plan(
            required=tuple(f"per_required_{i}" for i in range(201))
        )
        too_many_run = self._create_run(plan=too_many_plan)
        with self.assertRaises(RequiredPersonaLimitExceeded) as raised:
            self.builder.build(
                too_many_run,
                too_many_plan,
                [],
            )
        self.assertEqual(raised.exception.code, "required_persona_limit_exceeded")

    def test_required_persona_that_fails_hard_constraints_is_not_silently_dropped(self):
        required = "per_required_na"
        plan = self._plan(
            constraints=({"field": "age", "operator": "equals", "value": "31-40"},),
            required=(required,),
        )
        run_id = self._create_run(plan=plan)
        self._seed_persona(
            required,
            profile={"stable_fields": {"age": "NA"}},
        )
        self._favorite(required)
        self._seed_persona(
            "per_ordinary_match",
            profile={"stable_fields": {"age": "31-40"}},
            evidence_texts=("本人年龄 31-40",),
            run_id=run_id,
        )
        with self.assertRaises(RequiredPersonaUnavailable) as raised:
            self.builder.build(run_id, plan, ["per_ordinary_match"])

        self.assertEqual(raised.exception.code, "required_persona_unavailable")
        con = self._connect()
        try:
            count = con.execute(
                "SELECT COUNT(*) FROM study_panel_snapshots WHERE study_run_id=?",
                (run_id,),
            ).fetchone()[0]
        finally:
            con.close()
        self.assertEqual(count, 0)

    def test_new_snapshot_requires_run_plan_and_current_config_versions_to_match(self):
        stale_plan_run = self._create_run()
        persona_id = self._seed_persona("per_config")
        stale_plan = self._plan()
        stale_plan["config_version"] = "stale-plan-config"
        with self.assertRaises(PanelConfigurationMismatch) as stale_plan_error:
            self.builder.build(stale_plan_run, stale_plan, [persona_id])
        self.assertEqual(
            stale_plan_error.exception.code,
            "panel_configuration_mismatch",
        )

        stale_runtime_run = self._create_run()
        stale_runtime = replace(self.config, config_version="stale-runtime-config")
        stale_builder = PanelBuilder(self.repo, stale_runtime, clock=FixedClock())
        with self.assertRaises(PanelConfigurationMismatch):
            stale_builder.build(stale_runtime_run, self._plan(), [persona_id])

        frozen_run = self._create_run()
        frozen = self.builder.build(frozen_run, self._plan(), [persona_id])
        recovered = stale_builder.build(
            frozen_run,
            {**self._plan(), "config_version": "another-config"},
            [],
        )
        self.assertEqual(recovered.id, frozen.id)

    def test_new_snapshot_requires_the_complete_canonical_frozen_plan(self):
        frozen_plan = {
            **self._plan(),
            "output_locale": "en",
            "requested_sources": [{"platform": "rednote", "is_evidence_source": True}],
            "nested_policy": {"mode": "strict", "labels": ["a", "b"]},
        }
        run_id = self._create_run(plan=frozen_plan)
        persona_id = self._seed_persona("per_full_plan")
        changed = json.loads(json.dumps(frozen_plan))
        changed["nested_policy"]["labels"] = ["a", "changed"]

        with self.assertRaises(PanelConfigurationMismatch):
            self.builder.build(run_id, changed, [persona_id])

        con = self._connect()
        try:
            count = con.execute(
                "SELECT COUNT(*) FROM study_panel_snapshots WHERE study_run_id=?", (run_id,)
            ).fetchone()[0]
        finally:
            con.close()
        self.assertEqual(count, 0)

    def test_typed_hard_facts_do_not_leak_fields_and_range_grounds_actual_value(self):
        plan = self._plan(
            question="age research",
            constraints=({"field": "age", "operator": "range", "value": "31-40"},),
        )
        run_id = self._create_run(plan=plan)
        real_id = self._seed_persona(
            "per_age_35",
            profile={
                "stable_fields": {
                    "age": {
                        "value": "35",
                        "evidence_refs": ["ev_per_age_35_1"],
                    }
                },
                "interest_signals": ["age research"],
            },
            evidence_texts=("我今年35岁",),
            evidence_role="identity",
            run_id=run_id,
        )
        self._seed_persona(
            "per_fact_leak",
            origin="custom",
            owner_user_id=1,
            profile={"facts": ["35"], "interest_signals": ["age research"]},
        )

        panel = self.builder.build(run_id, plan, [real_id, "per_fact_leak"])

        self.assertEqual([member.persona_id for member in panel.members], [real_id])

    def test_same_value_in_unreferenced_evidence_cannot_satisfy_hard_constraint(self):
        plan = self._plan(
            question="age research",
            constraints=({"field": "age", "operator": "range", "value": "31-40"},),
        )
        run_id = self._create_run(plan=plan)
        persona_id = self._seed_persona(
            "per_age_cross_field",
            profile={
                "stable_fields": {
                    "age": {
                        "value": "35",
                        "evidence_refs": ["ev_per_age_cross_field_1"],
                    }
                },
                "interest_signals": ["age research"],
            },
            evidence_texts=("年龄未公开", "商品价格35元，并未说明年龄"),
            evidence_role="identity",
            run_id=run_id,
        )
        self._accept_discovered(run_id, persona_id)

        with self.assertRaises(NoValidPersona):
            self.builder.build(run_id, plan, [persona_id])

    def test_real_hard_constraints_require_the_field_specific_evidence_role(self):
        age_plan = self._plan(
            question="age research",
            constraints=({"field": "age", "operator": "range", "value": "31-40"},),
        )
        age_run = self._create_run(plan=age_plan)
        price_only = self._seed_persona(
            "per_interest_price_35",
            profile={
                "stable_fields": {
                    "age": {
                        "value": "35",
                        "evidence_refs": ["ev_per_interest_price_35_1"],
                    }
                },
                "interest_signals": ["age research"],
            },
            evidence_texts=("商品价格35元，并未说明年龄",),
            evidence_role="interest",
            run_id=age_run,
        )
        self._accept_discovered(age_run, price_only)

        with self.assertRaises(NoValidPersona):
            self.builder.build(age_run, age_plan, [price_only])

        experience_plan = self._plan(
            question="露营经验",
            constraints=(
                {"field": "experience", "operator": "equals", "value": "露营"},
            ),
        )
        experience_run = self._create_run(plan=experience_plan)
        correctly_grounded = self._seed_persona(
            "per_experience_role",
            profile={
                "experience_signals": [
                    {
                        "value": "露营",
                        "evidence_refs": ["ev_per_experience_role_1"],
                    }
                ]
            },
            evidence_texts=("有露营经验",),
            evidence_role="experience",
            run_id=experience_run,
        )
        wrong_role = self._seed_persona(
            "per_identity_role_for_experience",
            profile={
                "experience_signals": [
                    {
                        "value": "露营",
                        "evidence_refs": ["ev_per_identity_role_for_experience_1"],
                    }
                ]
            },
            evidence_texts=("有露营经验",),
            evidence_role="identity",
            run_id=experience_run,
        )
        self._accept_discovered(experience_run, correctly_grounded, wrong_role)

        panel = self.builder.build(
            experience_run, experience_plan, [correctly_grounded, wrong_role]
        )

        self.assertEqual(
            [member.persona_id for member in panel.members], [correctly_grounded]
        )

    def test_real_hard_constraint_without_field_evidence_refs_fails_closed(self):
        plan = self._plan(
            question="age research",
            constraints=({"field": "age", "operator": "range", "value": "31-40"},),
        )
        run_id = self._create_run(plan=plan)
        persona_id = self._seed_persona(
            "per_age_without_refs",
            profile={
                "stable_fields": {"age": "35"},
                "interest_signals": ["age research"],
            },
            evidence_texts=("我今年35岁",),
            evidence_role="identity",
            run_id=run_id,
        )
        self._accept_discovered(run_id, persona_id)

        with self.assertRaises(NoValidPersona):
            self.builder.build(run_id, plan, [persona_id])

    def test_real_fts_match_handles_quotes_and_stronger_bm25_ranks_first(self):
        plan = self._plan(question='coffee "trial"')
        run_id = self._create_run(plan=plan)
        strong = self._seed_persona(
            "per_fts_strong",
            profile={"interest_signals": ['coffee "trial"'] * 8},
            quality=0.7,
        )
        weak = self._seed_persona(
            "per_fts_weak",
            profile={"interest_signals": ['coffee "trial"']},
            quality=0.7,
        )

        panel = self.builder.build(run_id, plan, [weak, strong])

        self.assertEqual([member.persona_id for member in panel.members], [strong, weak])
        self.assertGreater(panel.members[0].rank["fts_relevance"], panel.members[1].rank["fts_relevance"])

    def test_fts_recalls_short_chinese_and_natural_questions_without_broad_queries(self):
        cases = (
            ("价格", "关注价格透明", "short_chinese"),
            ("消费者怎么看价格透明度", "关注价格透明度", "chinese_question"),
            (
                "what drives trust in price",
                "trust and price transparency",
                "english_question",
            ),
            ("price", "trust and price transparency", "english_word"),
        )
        for question, text, suffix in cases:
            with self.subTest(question=question):
                plan = self._plan(question=question)
                run_id = self._create_run(plan=plan)
                persona_id = self._seed_persona(
                    f"per_fts_{suffix}", profile={"interest_signals": [text]}
                )

                panel = self.builder.build(run_id, plan, [persona_id])

                selected = {member.persona_id: member for member in panel.members}
                self.assertIn(persona_id, selected)
                self.assertGreater(selected[persona_id].rank["fts_relevance"], 0)

        empty_plan = self._plan(question="  \"\" -- OR  ")
        empty_run = self._create_run(plan=empty_plan)
        unrelated = self._seed_persona(
            "per_fts_empty_guard", profile={"interest_signals": ["unrelated"]}
        )
        with self.assertRaises(NoValidPersona):
            self.builder.build(empty_run, empty_plan, [unrelated])

    def test_discovered_relevance_requires_an_accepted_candidate_and_custom_reason_is_personal(self):
        ignored_plan = self._plan(question="unmatched discovery")
        ignored_run = self._create_run(plan=ignored_plan)
        persona_id = self._seed_persona(
            "per_unaccepted", profile={"stable_fields": {"nickname": "no match"}}
        )
        with self.assertRaises(NoValidPersona):
            self.builder.build(ignored_run, ignored_plan, [persona_id])

        accepted_plan = self._plan(question="another unmatched discovery")
        accepted_run = self._create_run(plan=accepted_plan)
        self._accept_discovered(accepted_run, persona_id)
        accepted = self.builder.build(accepted_run, accepted_plan, [persona_id])
        self.assertEqual(accepted.members[0].selection_reason, "realtime_discovery")

        custom_plan = self._plan(question="custom relevant topic")
        custom_run = self._create_run(plan=custom_plan)
        custom_id = self._seed_persona(
            "per_custom_personal",
            origin="custom",
            owner_user_id=1,
            profile={"interest_signals": ["custom relevant topic"]},
        )
        custom = self.builder.build(custom_run, custom_plan, [custom_id])
        self.assertEqual(custom.members[0].selection_reason, "personal_library_reuse")

    def test_source_entry_breadth_is_applied_before_candidate_limit(self):
        plan = self._plan(question="coverage topic")
        run_id = self._create_run(plan=plan)
        profile = {"interest_signals": ["coverage topic"]}
        first = self._seed_persona(
            "per_breadth_a", profile=profile, evidence_texts=("entry one",), run_id=run_id
        )
        same_entry = self._seed_persona("per_breadth_b", profile=profile)
        diverse = self._seed_persona(
            "per_breadth_c", profile=profile, evidence_texts=("entry two",), run_id=run_id
        )
        self._link_first_evidence(same_entry, first)
        limited_builder = PanelBuilder(
            self.repo,
            self._config_with_candidate_limit(2),
            clock=FixedClock(),
        )

        panel = limited_builder.build(run_id, plan, [first, same_entry, diverse])

        self.assertEqual(
            [member.persona_id for member in panel.members], [first, diverse]
        )
        self.assertEqual(panel.members[1].rank["source_breadth_gain"], 1)

    def test_candidate_limit_applies_only_to_ordinary_candidates(self):
        required_ids = ("per_required_a", "per_required_b", "per_required_c")
        plan = self._plan(required=required_ids)
        run_id = self._create_run(plan=plan)
        for persona_id in required_ids:
            self._seed_persona(persona_id)
            self._favorite(persona_id)
        ordinary_ids = tuple(
            self._seed_persona(f"per_limited_{index}") for index in range(4)
        )
        limited_builder = PanelBuilder(
            self.repo,
            self._config_with_candidate_limit(2),
            clock=FixedClock(),
        )

        panel = limited_builder.build(run_id, plan, ordinary_ids)

        selected_ids = [member.persona_id for member in panel.members]
        self.assertEqual(panel.actual_size, 5)
        self.assertEqual(selected_ids[:3], list(required_ids))
        self.assertEqual(set(selected_ids[3:]), set(ordinary_ids[:2]))

    def test_optional_run_bound_model_filters_at_most_ambiguous_limit_with_stable_keys(self):
        without_model_plan = self._plan(question="no lexical overlap")
        without_model_run = self._create_run(plan=without_model_plan)
        ids = [
            self._seed_persona(
                f"per_ambiguous_{index:03d}",
                origin="historical_import",
                profile={"stable_fields": {"nickname": f"candidate {index}"}},
            )
            for index in range(105)
        ]
        with self.assertRaises(NoValidPersona):
            self.builder.build(without_model_run, without_model_plan, ids)

        model_plan = self._plan(question="still no lexical overlap")
        model_run = self._create_run(plan=model_plan)
        model = FakeRelevanceModel(model_run)
        model_builder = PanelBuilder(
            self.repo, self.config, clock=FixedClock(), model_client=model
        )
        panel = model_builder.build(model_run, model_plan, ids)

        self.assertEqual(panel.actual_size, self.config.retrieval.ambiguous_llm_limit)
        self.assertEqual(len(model.requests), self.config.retrieval.ambiguous_llm_limit)
        self.assertTrue(all(request.operation == "panel_relevance" for request in model.requests))
        self.assertTrue(
            all(
                request.max_tokens == self.config.model.response_max_tokens
                for request in model.requests
            )
        )
        self.assertEqual(
            {request.call_key for request in model.requests},
            {
                f"{model_run}:panel_relevance:{persona_id}:ver_{persona_id}"
                for persona_id in sorted(ids)[: self.config.retrieval.ambiguous_llm_limit]
            },
        )

    def test_full_clear_panel_never_calls_the_ambiguous_model(self):
        plan = self._plan(question="clear capacity topic")
        run_id = self._create_run(plan=plan)
        clear_ids = [
            self._seed_persona(
                f"per_clear_capacity_{index:03d}",
                profile={"interest_signals": ["clear capacity topic"]},
            )
            for index in range(200)
        ]
        ambiguous_id = self._seed_persona(
            "per_clear_capacity_ambiguous",
            profile={"interest_signals": ["unrelated profile"]},
        )
        model = BudgetExhaustedRelevanceModel(run_id)
        builder = PanelBuilder(
            self.repo, self.config, clock=FixedClock(), model_client=model
        )

        panel = builder.build(run_id, plan, [*clear_ids, ambiguous_id])

        self.assertEqual(panel.actual_size, 200)
        self.assertEqual(
            {member.persona_id for member in panel.members}, set(clear_ids)
        )

    def test_ambiguous_model_stops_after_filling_only_the_remaining_slots(self):
        plan = self._plan(question="nearly full clear panel")
        run_id = self._create_run(plan=plan)
        clear_ids = [
            self._seed_persona(
                f"per_nearly_full_clear_{index:03d}",
                profile={"interest_signals": ["nearly full clear panel"]},
            )
            for index in range(198)
        ]
        ambiguous_ids = [
            self._seed_persona(
                f"per_nearly_full_ambiguous_{index:03d}",
                profile={"interest_signals": ["unrelated profile"]},
            )
            for index in range(5)
        ]
        model = FakeRelevanceModel(run_id)
        builder = PanelBuilder(
            self.repo, self.config, clock=FixedClock(), model_client=model
        )

        panel = builder.build(run_id, plan, [*clear_ids, *ambiguous_ids])

        selected_ids = {member.persona_id for member in panel.members}
        selected_ambiguous = selected_ids & set(ambiguous_ids)
        self.assertEqual(panel.actual_size, 200)
        self.assertEqual(len(model.requests), 2)
        self.assertEqual(selected_ambiguous, set(ambiguous_ids[:2]))

    def test_two_connections_freeze_one_snapshot_without_replacement(self):
        plan = self._plan(question="concurrent topic")
        run_id = self._create_run(plan=plan)
        ids = [
            self._seed_persona(
                f"per_concurrent_{index}",
                profile={"interest_signals": ["concurrent topic"]},
            )
            for index in range(3)
        ]
        builders = (
            PanelBuilder(self.db_path, self.config, clock=FixedClock()),
            PanelBuilder(self.db_path, self.config, clock=FixedClock()),
        )
        with ThreadPoolExecutor(max_workers=2) as executor:
            snapshots = list(
                executor.map(lambda builder: builder.build(run_id, plan, ids), builders)
            )

        self.assertEqual(snapshots[0].id, snapshots[1].id)
        self.assertEqual(
            [member.persona_id for member in snapshots[0].members],
            [member.persona_id for member in snapshots[1].members],
        )
        con = self._connect()
        try:
            count = con.execute(
                "SELECT COUNT(*) FROM study_panel_snapshots WHERE study_run_id=?", (run_id,)
            ).fetchone()[0]
        finally:
            con.close()
        self.assertEqual(count, 1)

    def test_prohibited_origins_are_excluded_and_similar_nicknames_do_not_merge(self):
        run_id = self._create_run()
        profile = {"stable_fields": {"nickname": "同名用户"}}
        first = self._seed_persona("per_same_a", profile=profile)
        second = self._seed_persona("per_same_b", profile=profile)
        self._seed_persona("per_mock", origin="mock", profile=profile)
        self._seed_persona("per_seed", origin="dev_seed", profile=profile)
        self._accept_discovered(
            run_id, first, second, "per_mock", "per_seed"
        )

        panel = self.builder.build(
            run_id,
            self._plan(),
            [first, second, "per_mock", "per_seed"],
        )

        self.assertEqual({member.persona_id for member in panel.members}, {first, second})
        self.assertEqual(
            {member.source_origin for member in panel.members}, {"realtime"}
        )

    def test_ranking_is_stable_and_snapshot_retry_never_replaces_members(self):
        first_run = self._create_run(question="coffee")
        ids = [self._seed_persona(f"per_stable_{index:03d}") for index in range(205)]
        first = self.builder.build(first_run, self._plan(question="coffee"), list(reversed(ids)))

        second_run = self._create_run(question="coffee")
        second = self.builder.build(second_run, self._plan(question="coffee"), ids)
        self.assertEqual(
            [member.persona_id for member in first.members],
            [member.persona_id for member in second.members],
        )
        self.assertEqual(
            [member.panel_member_id for member in first.members],
            [f"P{index:03d}" for index in range(1, 201)],
        )

        replacement = self._seed_persona("per_late_replacement", quality=1.0)
        retried = self.builder.build(
            first_run,
            self._plan(question="different plan is ignored after freeze"),
            [replacement],
        )
        self.assertEqual(retried.id, first.id)
        self.assertEqual(
            [member.persona_id for member in retried.members],
            [member.persona_id for member in first.members],
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
