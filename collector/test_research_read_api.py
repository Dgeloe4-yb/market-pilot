# -*- coding: utf-8 -*-
"""Authenticated M3 research read API contracts.

Run with: python test_research_read_api.py
"""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
import unittest
import uuid
from unittest.mock import patch

from fastapi.testclient import TestClient

from api import app as app_mod
from api import db, product, security
from api.report_localization import TRANSLATOR_VERSION, build_localization_dto
from api.report_localization import apply_translations
from research.projection import project_report
from research.handlers import _report_sensitive_context
from research.reporting import persist_report_version
from test_report_composer import ReportFixture


NOW = "2026-07-23T00:00:00+00:00"
CONFIG_VERSION = "realtime-pipeline-v1-candidate-3"
IDENTITY_NICKNAME = "\u6d0b\u5b50"
IDENTITY_IP_REGION = "\u5e7f\u4e1c"
IDENTITY_PROSE = "\u6d0b\u5b50\u6765\u81ea\u5e7f\u4e1c\uff0c\u6708\u4f9b2691"


def _digest(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


class ResearchReadApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        handle = tempfile.NamedTemporaryFile(
            prefix="mp-research-read-api-", suffix=".db", delete=False
        )
        handle.close()
        cls._db_path = handle.name
        cls._original_db_path = db.DB_PATH
        db.DB_PATH = cls._db_path
        db.init_db()

    @classmethod
    def tearDownClass(cls):
        db.DB_PATH = cls._original_db_path
        for suffix in ("", "-wal", "-shm"):
            path = cls._db_path + suffix
            if os.path.exists(path):
                os.remove(path)

    def _user_client(self):
        token = uuid.uuid4().hex
        user_id = db.create_user(
            f"read-{token}@example.test", "fixture", security.now_iso()
        )
        session = f"session-{token}"
        db.create_session(session, user_id, security.now_iso(), security.future_iso(1))
        client = TestClient(app_mod.app)
        client.cookies.set("mp_session", session)
        return user_id, client

    def _seed_run(
        self,
        user_id: int,
        *,
        foreign_custom_owner_id: int | None = None,
        first_profile_value=None,
        structured_value=None,
        identity_snapshot_sensitive: bool = False,
        expression_link_indices: set[int] | None = None,
        expression_matches_first_persona: bool = False,
    ) -> dict:
        suffix = uuid.uuid4().hex[:12]
        draft_id = f"draft-{suffix}"
        run_id = f"run-{suffix}"
        panel_id = f"panel-{suffix}"
        provider_call_id = f"call-{suffix}"
        source_snapshot_id = f"source-{suffix}"
        evidence_id = f"ev-{suffix}"
        source_account_id = f"rnsensitive{suffix}"
        expression_account_id = (
            f"{source_account_id}-000"
            if identity_snapshot_sensitive or expression_matches_first_persona
            else source_account_id
        )
        plan = {
            "research_question": "How do buyers evaluate the offer?",
            "output_locale": "en",
            "config_version": CONFIG_VERSION,
        }
        con = db.connect()
        try:
            con.execute(
                "INSERT INTO study_drafts("
                "id,user_id,status,query,plan_json,created_at,updated_at"
                ") VALUES(?,?, 'confirmed', ?,?,?,?)",
                (
                    draft_id,
                    user_id,
                    plan["research_question"],
                    json.dumps(plan, separators=(",", ":")),
                    NOW,
                    NOW,
                ),
            )
            con.execute(
                "INSERT INTO study_runs("
                "id,user_id,draft_id,idempotency_key,status,current_step,plan_json,"
                "config_version,execution_mode,created_at,updated_at,completed_at"
                ") VALUES(?,?,?,?, 'report_ready','report_ready',?,?, 'integration',?,?,?)",
                (
                    run_id,
                    user_id,
                    draft_id,
                    f"idempotency-{suffix}",
                    json.dumps(plan, separators=(",", ":")),
                    CONFIG_VERSION,
                    NOW,
                    NOW,
                    NOW,
                ),
            )
            cache_key = f"cache-{suffix}"
            con.execute(
                "INSERT INTO provider_cache("
                "cache_key,provider,operation,request_json,response_json,fetched_at,"
                "expires_at,byte_count"
                ") VALUES(?,'tikhub','fetch_post','{}','{}',?,'2026-07-24T00:00:00+00:00',2)",
                (cache_key, NOW),
            )
            con.execute(
                "INSERT INTO provider_calls("
                "id,study_run_id,idempotency_key,stage,provider,operation,request_hash,"
                "status,attempt_count,response_ref_type,response_ref_id,started_at,completed_at"
                ") VALUES(?,?,?,?,?,?,?,'succeeded',1,'provider_cache',?,?,?)",
                (
                    provider_call_id,
                    run_id,
                    f"provider-{suffix}",
                    "collecting",
                    "tikhub",
                    "fetch_post",
                    _digest(f"request-{suffix}"),
                    cache_key,
                    NOW,
                    NOW,
                ),
            )
            source_context = (
                {
                    "published_at": "2026-07-01T12:00:00+00:00",
                    "nickname": "洋子",
                    "ip": "广东",
                    "source_account_id": source_account_id,
                }
                if structured_value is None
                else structured_value
            )
            con.execute(
                "INSERT INTO source_snapshots("
                "id,source_platform,source_type,source_object_id,"
                "author_source_account_id,content_text,structured_json,content_hash,"
                "fetched_at,provider_call_id,internal_url"
                ") VALUES(?,'rednote','post',?,?,?,?,?,?,?,?)",
                (
                    source_snapshot_id,
                    f"post-{suffix}",
                    expression_account_id,
                    "洋子来自广东，主页 https://www.xiaohongshu.com/user/profile/secret；月供2691。",
                    json.dumps(source_context, ensure_ascii=False, separators=(",", ":")),
                    _digest(f"source-{suffix}"),
                    NOW,
                    provider_call_id,
                    f"https://www.xiaohongshu.com/explore/{suffix}",
                ),
            )
            con.execute(
                "INSERT INTO study_source_observations("
                "id,study_run_id,source_snapshot_id,direction_id,fetched_at,provider_call_id"
                ") VALUES(?,?,?,?,?,?)",
                (
                    f"observation-{suffix}",
                    run_id,
                    source_snapshot_id,
                    "direction-1",
                    NOW,
                    provider_call_id,
                ),
            )
            con.execute(
                "INSERT INTO evidence_items("
                "id,evidence_type,source_snapshot_id,attributed_source_account_id,"
                "text,content_hash,created_at"
                ") VALUES(?,'person_expression',?,?,?,?,?)",
                (
                    evidence_id,
                    source_snapshot_id,
                    expression_account_id,
                    "洋子来自广东，主页 https://www.xiaohongshu.com/user/profile/secret；月供2691。",
                    _digest(f"evidence-{suffix}"),
                    NOW,
                ),
            )
            con.execute(
                "INSERT INTO study_panel_snapshots("
                "id,study_run_id,target_size,actual_size,config_version,frozen_at"
                ") VALUES(?,?,200,28,?,?)",
                (panel_id, run_id, CONFIG_VERSION, NOW),
            )

            response_ids = []
            for index in range(28):
                persona_id = f"persona-{suffix}-{index:03d}"
                version_one = f"version-{suffix}-{index:03d}-v1"
                version_two = f"version-{suffix}-{index:03d}-v2"
                panel_member_id = f"P{index + 1:03d}"
                account_id = f"{source_account_id}-{index:03d}"
                is_foreign_custom = (
                    index == 0 and foreign_custom_owner_id is not None
                )
                persona_type = "custom" if is_foreign_custom else "real"
                source_origin = "custom" if is_foreign_custom else "realtime"
                if is_foreign_custom:
                    con.execute(
                        "INSERT INTO personas("
                        "id,persona_type,owner_user_id,source_origin,availability_status,"
                        "created_at,updated_at"
                        ") VALUES(?,'custom',?,'custom','active',?,?)",
                        (persona_id, foreign_custom_owner_id, NOW, NOW),
                    )
                else:
                    con.execute(
                        "INSERT INTO personas("
                        "id,persona_type,source_platform,source_account_id,source_origin,"
                        "availability_status,created_at,updated_at"
                        ") VALUES(?,'real','rednote',?,'realtime','active',?,?)",
                        (persona_id, account_id, NOW, NOW),
                    )
                frozen_profile = {
                    "nickname": "洋子",
                    "ip": "广东",
                    "summary": f"Frozen profile {index}",
                    "experience_signals": [
                        f"{account_id} 的洋子来自广东，月供2691。"
                    ],
                    "expression_style": [],
                    "interest_signals": [],
                    "evidence_refs": [evidence_id],
                    "stable_fields": {},
                }
                if is_foreign_custom:
                    frozen_profile = {
                        "name": "Private custom persona",
                        "description": "Belongs to another user",
                        "facts": ["private fact"],
                        "traits": [],
                    }
                if identity_snapshot_sensitive:
                    frozen_profile = {
                        "summary": (
                            IDENTITY_PROSE
                            if index == 0
                            else f"Frozen profile {index}"
                        ),
                        "experience_signals": (
                            [IDENTITY_PROSE] if index == 0 else ["Needs proof"]
                        ),
                        "expression_style": [],
                        "interest_signals": [],
                        "evidence_refs": [evidence_id],
                        "stable_fields": {},
                    }
                if index == 0 and first_profile_value is not None:
                    frozen_profile = first_profile_value
                latest_profile = {
                    "summary": f"Newer profile {index}",
                    "stable_fields": {},
                }
                con.execute(
                    "INSERT INTO persona_versions("
                    "id,persona_id,version_no,profile_json,evidence_digest,quality_json,"
                    "created_reason,created_at"
                    ") VALUES(?,?,1,?,?,?,'fixture',?)",
                    (
                        version_one,
                        persona_id,
                        json.dumps(frozen_profile, ensure_ascii=False, separators=(",", ":")),
                        _digest(version_one),
                        '{"score":1}',
                        NOW,
                    ),
                )
                con.execute(
                    "INSERT INTO persona_versions("
                    "id,persona_id,version_no,profile_json,evidence_digest,quality_json,"
                    "created_reason,created_at"
                    ") VALUES(?,?,2,?,?,?,'fixture-update',?)",
                    (
                        version_two,
                        persona_id,
                        json.dumps(latest_profile, separators=(",", ":")),
                        _digest(version_two),
                        '{"score":1}',
                        NOW,
                    ),
                )
                if not is_foreign_custom and (
                    expression_link_indices is None
                    or index in expression_link_indices
                ):
                    con.execute(
                        "INSERT INTO persona_version_evidence("
                        "persona_version_id,evidence_id,evidence_role"
                        ") VALUES(?,?,'expression')",
                        (version_one, evidence_id),
                    )
                if index == 0 and identity_snapshot_sensitive:
                    identity_snapshot_id = f"identity-source-{suffix}"
                    identity_evidence_id = f"identity-evidence-{suffix}"
                    identity_context = {
                        "source_account_id": account_id,
                        "source_platform": "rednote",
                        "source_type": "account",
                        "nickname": IDENTITY_NICKNAME,
                        "ip_location": IDENTITY_IP_REGION,
                    }
                    con.execute(
                        "INSERT INTO source_snapshots("
                        "id,source_platform,source_type,source_object_id,"
                        "author_source_account_id,content_text,structured_json,content_hash,"
                        "fetched_at,provider_call_id,internal_url"
                        ") VALUES(?,'rednote','account',?,?,?,?,?,?,?,?)",
                        (
                            identity_snapshot_id,
                            account_id,
                            account_id,
                            IDENTITY_PROSE,
                            json.dumps(identity_context, ensure_ascii=False),
                            _digest(identity_snapshot_id),
                            NOW,
                            provider_call_id,
                            f"https://www.xiaohongshu.com/user/profile/{account_id}",
                        ),
                    )
                    con.execute(
                        "INSERT INTO evidence_items("
                        "id,evidence_type,source_snapshot_id,attributed_source_account_id,"
                        "text,content_hash,created_at"
                        ") VALUES(?,'account_metadata',?,?,?,?,?)",
                        (
                            identity_evidence_id,
                            identity_snapshot_id,
                            account_id,
                            IDENTITY_PROSE,
                            _digest(identity_evidence_id),
                            NOW,
                        ),
                    )
                    con.execute(
                        "INSERT INTO persona_version_evidence("
                        "persona_version_id,evidence_id,evidence_role"
                        ") VALUES(?,?,'identity')",
                        (version_one, identity_evidence_id),
                    )
                con.execute(
                    "INSERT INTO study_panel_members("
                    "id,panel_snapshot_id,panel_member_id,persona_id,persona_version_id,"
                    "persona_type,source_origin,selection_reason,rank_json"
                    ") VALUES(?,?,?,?,?,?,?,'realtime_discovery','{}')",
                    (
                        f"member-{suffix}-{index:03d}",
                        panel_id,
                        panel_member_id,
                        persona_id,
                        version_one,
                        persona_type,
                        source_origin,
                    ),
                )
                response_id = f"response-{suffix}-{index:03d}"
                response_ids.append(response_id)
                status = "success" if index < 27 else "technical_failure"
                response_text = (
                    f"Answer {index}: 洋子在广东，月供2691。"
                    if status == "success"
                    else "technical failure must never be returned"
                )
                con.execute(
                    "INSERT INTO persona_responses("
                    "id,study_run_id,panel_snapshot_id,panel_member_id,persona_id,"
                    "persona_version_id,persona_type,response_status,response_text,confidence,"
                    "evidence_refs_json,uncertainty,dynamic_viewpoint_tags_json,attempt_count,"
                    "error_code,created_at,updated_at"
                    ") VALUES(?,?,?,?,?,?,?,?,?,?,?,'none',?,1,?,?,?)",
                    (
                        response_id,
                        run_id,
                        panel_id,
                        panel_member_id,
                        persona_id,
                        version_one,
                        persona_type,
                        status,
                        response_text,
                        "medium" if status == "success" else None,
                        json.dumps(
                            []
                            if is_foreign_custom
                            or (index == 0 and identity_snapshot_sensitive)
                            else [evidence_id]
                        ),
                        json.dumps(["needs proof"]),
                        None if status == "success" else "timeout",
                        NOW,
                        NOW,
                    ),
                )
            con.commit()
        finally:
            con.close()

        report = {
            "core_judgment": "Buyers need proof before committing.",
            "findings": [
                {
                    "finding_id": f"finding-{suffix}",
                    "finding_kind": "real_user_finding",
                    "content_label": "Finding",
                    "statement": "Buyers ask for verifiable claims.",
                    "business_implication": "Put proof beside each claim.",
                    "evidence_status": "supported",
                    "scope_text": "Based on 27 successful simulated responses.",
                    "persona_type_breakdown": {"real": 27, "custom": 0},
                    "response_ids": response_ids[:2],
                    "evidence_ids": [evidence_id],
                }
            ],
            "viewpoint_stats": {
                "denominator": 27,
                "groups": [{"tag": "needs proof", "count": 27, "percentage": 100.0}],
            },
            "recommended_actions": ["Show verifiable proof."],
            "research_boundaries": ["One technical failure is excluded."],
            "representative_simulated_responses": [
                {
                    "is_simulated": True,
                    "content_label": "Persona-simulated response",
                    "persona_type": "real",
                    "persona_type_label": "Real persona",
                    "panel_member_id": "P001",
                    "response_text": "I need verifiable proof.",
                    "confidence": "medium",
                    "uncertainty": "none",
                    "dynamic_viewpoint_tags": ["needs proof"],
                    "evidence_ids": [evidence_id],
                }
            ],
        }
        report_id = db.save_report(
            user_id,
            plan["research_question"],
            json.dumps(report, ensure_ascii=False, sort_keys=True, separators=(",", ":")),
            "en",
            NOW,
        )
        con = db.connect()
        try:
            con.execute(
                "INSERT INTO report_versions("
                "id,report_id,version_no,study_run_id,panel_snapshot_id,source_locale,"
                "content_json,source_hash,created_at"
                ") VALUES(?,?,1,?,?, 'en',?,?,?)",
                (
                    f"report-version-{suffix}",
                    report_id,
                    run_id,
                    panel_id,
                    json.dumps(report, ensure_ascii=False, sort_keys=True, separators=(",", ":")),
                    db.get_report(report_id, user_id)["source_hash"],
                    NOW,
                ),
            )
            con.execute(
                "UPDATE study_runs SET report_id=? WHERE id=?", (report_id, run_id)
            )
            con.commit()
        finally:
            con.close()
        return {
            "run_id": run_id,
            "panel_id": panel_id,
            "evidence_id": evidence_id,
            "report_id": report_id,
            "report": report,
            "first_version_id": f"version-{suffix}-000-v1",
            "second_version_id": f"version-{suffix}-000-v2",
            "response_ids": response_ids,
        }

    def test_owner_reads_frozen_panel_and_other_user_gets_uniform_404(self):
        owner_id, owner = self._user_client()
        _other_id, other = self._user_client()
        seeded = self._seed_run(owner_id)

        panel = owner.get(f"/api/studies/{seeded['run_id']}/panel")
        self.assertEqual(panel.status_code, 200)
        payload = panel.json()
        self.assertEqual(payload["panel_snapshot_id"], seeded["panel_id"])
        self.assertEqual((payload["target_size"], payload["actual_size"]), (200, 28))
        self.assertEqual(payload["answered_count"], 27)
        self.assertEqual(payload["config_version"], CONFIG_VERSION)
        self.assertEqual(
            payload["members"][0]["display_name"],
            "Anonymous respondent P001",
        )
        zh_payload = owner.get(
            f"/api/studies/{seeded['run_id']}/panel",
            headers={"accept-language": "zh-CN"},
        ).json()
        self.assertEqual(
            zh_payload["members"][0]["display_name"],
            "匿名受访者 P001",
        )
        self.assertNotIn("persona_id", payload["members"][0])
        self.assertNotIn("persona_version_id", payload["members"][0])
        self.assertNotIn("rank_json", json.dumps(payload))
        self.assertNotIn("rnsensitive", json.dumps(payload, ensure_ascii=False))

        paths = (
            f"/api/studies/{seeded['run_id']}/panel",
            f"/api/studies/{seeded['run_id']}/responses?limit=25",
            f"/api/studies/{seeded['run_id']}/report?locale=en",
            f"/api/studies/{seeded['run_id']}/evidence/{seeded['evidence_id']}",
        )
        self.assertEqual([other.get(path).status_code for path in paths], [404] * 4)
        anonymous = TestClient(app_mod.app)
        self.assertEqual([anonymous.get(path).status_code for path in paths], [401] * 4)

    def test_panel_exposes_frozen_dimension_schema_and_study_values(self):
        owner_id, owner = self._user_client()
        seeded = self._seed_run(
            owner_id,
            identity_snapshot_sensitive=True,
            expression_matches_first_persona=True,
        )
        dimensions = [
            {
                "key": "decision_trigger",
                "label": "Decision trigger",
                "description": "What changes the decision",
                "value_type": "short_text",
                "evidence_rule": "Direct expression only",
                "allow_na": True,
            },
            {
                "key": "experience_labels",
                "label": "Experience labels",
                "description": "Directly evidenced experience labels",
                "value_type": "multi_label",
                "evidence_rule": "Direct expression only",
                "allow_na": True,
            },
        ]
        con = db.connect()
        try:
            con.execute(
                "INSERT INTO study_persona_dimension_schemas("
                "study_run_id,schema_version,dimensions_json,schema_hash,created_at"
                ") VALUES(?,1,?,?,?)",
                (
                    seeded["run_id"],
                    json.dumps(dimensions),
                    "a" * 64,
                    NOW,
                ),
            )
            rows = con.execute(
                "SELECT pm.persona_id,pm.persona_version_id,p.source_account_id "
                "FROM study_panel_members pm JOIN personas p ON p.id=pm.persona_id "
                "WHERE pm.panel_snapshot_id=? AND pm.persona_type='real' "
                "ORDER BY pm.panel_member_id",
                (seeded["panel_id"],),
            ).fetchall()
            for sequence, row in enumerate(rows, start=1):
                values = [
                    {
                        "dimension_key": "decision_trigger",
                        "value": (
                            (
                                f"{IDENTITY_PROSE}; "
                                "phone 13800138000; "
                                "https://example.test/private"
                            )
                            if sequence == 1
                            else None
                        ),
                        "status": "evidenced" if sequence == 1 else "NA",
                        "confidence": "medium" if sequence == 1 else "low",
                        "evidence_refs": (
                            [seeded["evidence_id"]] if sequence == 1 else []
                        ),
                    },
                    {
                        "dimension_key": "experience_labels",
                        "value": (
                            [IDENTITY_PROSE, "monthly payment 2691"]
                            if sequence == 1
                            else None
                        ),
                        "status": "evidenced" if sequence == 1 else "NA",
                        "confidence": "medium" if sequence == 1 else "low",
                        "evidence_refs": (
                            [seeded["evidence_id"]] if sequence == 1 else []
                        ),
                    },
                ]
                con.execute(
                    "INSERT INTO study_persona_profiles("
                    "id,study_run_id,source_account_id,persona_id,persona_version_id,"
                    "discovered_sequence,evidence_depth,cohort_eligibility,"
                    "dimension_values_json,allowed_evidence_refs_json,created_at,updated_at"
                    ") VALUES(?,?,?,?,?,?,'thin','unknown',?,?,?,?)",
                    (
                        f"study-profile-{seeded['run_id']}-{sequence}",
                        seeded["run_id"],
                        row["source_account_id"],
                        row["persona_id"],
                        row["persona_version_id"],
                        sequence,
                        json.dumps(values),
                        json.dumps([seeded["evidence_id"]]),
                        NOW,
                        NOW,
                    ),
                )
            con.commit()
        finally:
            con.close()

        response = owner.get(f"/api/studies/{seeded['run_id']}/panel")

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["persona_dimension_schema"], dimensions)
        first = payload["members"][0]["study_profile"]
        self.assertEqual(first["evidence_depth"], "thin")
        self.assertEqual(first["cohort_eligibility"], "unknown")
        dimension_value = first["dimension_values"][0]["value"]
        self.assertNotIn(IDENTITY_NICKNAME, dimension_value)
        self.assertNotIn(IDENTITY_IP_REGION, dimension_value)
        self.assertNotIn("13800138000", dimension_value)
        self.assertNotIn("https://example.test/private", dimension_value)
        self.assertIn("2691", dimension_value)
        multi_label_value = first["dimension_values"][1]["value"]
        self.assertIsInstance(multi_label_value, list)
        self.assertEqual(len(multi_label_value), 2)
        serialized_multi_label = json.dumps(
            multi_label_value, ensure_ascii=False
        )
        self.assertNotIn(IDENTITY_NICKNAME, serialized_multi_label)
        self.assertNotIn(IDENTITY_IP_REGION, serialized_multi_label)
        self.assertIn("2691", serialized_multi_label)
        self.assertNotIn("allowed_evidence_refs", first)

    def test_real_panel_member_can_be_favorited_without_exposing_stable_persona_id(self):
        user_id, client = self._user_client()
        _other_id, other = self._user_client()
        seeded = self._seed_run(user_id)
        con = db.connect()
        try:
            panel_persona_id = con.execute(
                "SELECT persona_id FROM study_panel_members "
                "WHERE panel_snapshot_id=? AND panel_member_id='P001'",
                (seeded["panel_id"],),
            ).fetchone()["persona_id"]
            con.execute(
                "DELETE FROM persona_library_memberships "
                "WHERE owner_user_id=? AND persona_id=?",
                (user_id, panel_persona_id),
            )
            con.commit()
        finally:
            con.close()
        member = client.get(f"/api/studies/{seeded['run_id']}/panel").json()[
            "members"
        ][0]

        self.assertEqual(member["persona_type"], "real")
        self.assertNotIn("persona_id", member)
        response = client.post(
            f"/api/studies/{seeded['run_id']}/panel/"
            f"{member['panel_member_id']}/favorite"
        )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(
            response.json(),
            {"panel_member_id": member["panel_member_id"], "favorited": True},
        )
        self.assertNotIn("persona_id", response.json())
        self.assertNotIn("latest_version_id", response.json())
        self.assertNotIn("persona_version_id", response.json())
        replay = client.post(
            f"/api/studies/{seeded['run_id']}/panel/"
            f"{member['panel_member_id']}/favorite"
        )
        self.assertEqual(replay.status_code, 200)
        hidden = other.post(
            f"/api/studies/{seeded['run_id']}/panel/"
            f"{member['panel_member_id']}/favorite"
        )
        self.assertEqual(hidden.status_code, 404)

    def test_panel_masks_frozen_identity_snapshot_without_profile_identity_fields(self):
        user_id, client = self._user_client()
        seeded = self._seed_run(user_id, identity_snapshot_sensitive=True)

        response = client.get(f"/api/studies/{seeded['run_id']}/panel")

        self.assertEqual(response.status_code, 200)
        first_member = json.dumps(
            response.json()["members"][0], ensure_ascii=False
        )
        self.assertNotIn(IDENTITY_NICKNAME, first_member)
        self.assertNotIn(IDENTITY_IP_REGION, first_member)
        self.assertIn("2691", first_member)

    def test_panel_masks_expression_identity_without_account_snapshot(self):
        user_id, client = self._user_client()
        seeded = self._seed_run(
            user_id,
            expression_matches_first_persona=True,
            structured_value={
                "nickname": IDENTITY_NICKNAME,
                "ip": IDENTITY_IP_REGION,
            },
            first_profile_value={
                "summary": IDENTITY_PROSE,
                "experience_signals": [IDENTITY_PROSE],
                "expression_style": [],
                "interest_signals": [],
                "evidence_refs": [],
                "stable_fields": {},
            },
        )

        response = client.get(f"/api/studies/{seeded['run_id']}/panel")

        self.assertEqual(response.status_code, 200)
        first_member = json.dumps(
            response.json()["members"][0], ensure_ascii=False
        )
        self.assertNotIn(IDENTITY_NICKNAME, first_member)
        self.assertNotIn(IDENTITY_IP_REGION, first_member)
        self.assertIn("2691", first_member)

    def test_response_masks_frozen_identity_when_model_evidence_refs_are_empty(self):
        user_id, client = self._user_client()
        seeded = self._seed_run(user_id, identity_snapshot_sensitive=True)

        response = client.get(
            f"/api/studies/{seeded['run_id']}/responses", params={"limit": 1}
        )

        self.assertEqual(response.status_code, 200)
        first_response = json.dumps(
            response.json()["responses"][0], ensure_ascii=False
        )
        self.assertNotIn(IDENTITY_NICKNAME, first_response)
        self.assertNotIn(IDENTITY_IP_REGION, first_response)
        self.assertIn("2691", first_response)

    def test_report_projection_masks_frozen_identity_and_keeps_money(self):
        user_id, _client = self._user_client()
        seeded = self._seed_run(user_id, identity_snapshot_sensitive=True)
        report = {
            "core_judgment": IDENTITY_PROSE,
            "findings": [],
            "viewpoint_stats": {"denominator": 1, "groups": []},
            "recommended_actions": [IDENTITY_PROSE],
            "research_boundaries": [],
            "representative_simulated_responses": [],
        }

        projected = project_report(
            report,
            "en",
            sensitive_context=_report_sensitive_context(
                self._db_path, seeded["panel_id"]
            ),
        )

        serialized = json.dumps(projected, ensure_ascii=False)
        self.assertNotIn(IDENTITY_NICKNAME, serialized)
        self.assertNotIn(IDENTITY_IP_REGION, serialized)
        self.assertIn("2691", serialized)

    def test_response_cursor_is_stable_limit_25_and_returns_only_success(self):
        user_id, client = self._user_client()
        seeded = self._seed_run(user_id)
        url = f"/api/studies/{seeded['run_id']}/responses?limit=25"

        first = client.get(url)
        repeated = client.get(url)
        self.assertEqual(first.status_code, 200)
        self.assertEqual(first.json(), repeated.json())
        first_page = first.json()
        self.assertEqual(len(first_page["responses"]), 25)
        self.assertTrue(first_page["has_more"])
        self.assertIsInstance(first_page["next_cursor"], str)
        self.assertNotIn("response-", first_page["next_cursor"])
        self.assertTrue(all(item["is_simulated"] for item in first_page["responses"]))
        self.assertTrue(all("response_id" not in item for item in first_page["responses"]))
        self.assertNotIn("technical failure", json.dumps(first_page).lower())

        second = client.get(
            f"/api/studies/{seeded['run_id']}/responses",
            params={"cursor": first_page["next_cursor"], "limit": 25},
        )
        self.assertEqual(second.status_code, 200)
        self.assertEqual(len(second.json()["responses"]), 2)
        self.assertFalse(second.json()["has_more"])
        self.assertIsNone(second.json()["next_cursor"])
        self.assertEqual(client.get(url, params={"limit": 26}).status_code, 422)
        self.assertEqual(
            client.get(
                f"/api/studies/{seeded['run_id']}/responses",
                params={"cursor": "arbitrary-cursor", "limit": 25},
            ).status_code,
            422,
        )
        other_run = self._seed_run(user_id)
        other_page = client.get(
            f"/api/studies/{other_run['run_id']}/responses?limit=25"
        ).json()
        self.assertEqual(
            client.get(
                f"/api/studies/{seeded['run_id']}/responses",
                params={"cursor": other_page["next_cursor"], "limit": 25},
            ).status_code,
            422,
        )

    def test_responses_expose_only_opaque_finding_links_for_exact_drill_down(self):
        user_id, client = self._user_client()
        seeded = self._seed_run(user_id)
        finding_id = seeded["report"]["findings"][0]["finding_id"]
        con = db.connect()
        try:
            con.execute(
                "INSERT INTO findings("
                "id,study_run_id,statement,business_implication,evidence_status,"
                "scope_text,persona_type_breakdown_json,created_at"
                ") VALUES(?,?, 'exact link','act','supported','scope',?,?)",
                (
                    finding_id,
                    seeded["run_id"],
                    json.dumps({"real": 1, "custom": 0}),
                    NOW,
                ),
            )
            con.execute(
                "INSERT INTO finding_links("
                "id,finding_id,link_type,response_id,evidence_id"
                ") VALUES(?,?,'supports',?,?)",
                (
                    f"finding-link-{uuid.uuid4().hex}",
                    finding_id,
                    seeded["response_ids"][0],
                    seeded["evidence_id"],
                ),
            )
            con.commit()
        finally:
            con.close()

        payload = client.get(
            f"/api/studies/{seeded['run_id']}/responses", params={"limit": 25}
        ).json()

        linked = [
            response
            for response in payload["responses"]
            if finding_id in response.get("finding_ids", [])
        ]
        self.assertEqual(len(linked), 1)
        self.assertTrue(all("response_id" not in item for item in payload["responses"]))

    def test_panel_and_responses_fail_closed_on_foreign_custom_persona(self):
        owner_id, owner = self._user_client()
        foreign_owner_id, _foreign = self._user_client()
        seeded = self._seed_run(
            owner_id, foreign_custom_owner_id=foreign_owner_id
        )

        panel = owner.get(f"/api/studies/{seeded['run_id']}/panel")
        responses = owner.get(
            f"/api/studies/{seeded['run_id']}/responses?limit=25"
        )
        self.assertEqual((panel.status_code, responses.status_code), (404, 404))
        self.assertNotIn("Private custom persona", panel.text + responses.text)
        self.assertNotIn("private fact", panel.text + responses.text)

    def test_artifact_json_and_panel_cardinality_fail_closed(self):
        user_id, client = self._user_client()
        bad_profile = self._seed_run(user_id, first_profile_value=[])
        self.assertEqual(
            client.get(f"/api/studies/{bad_profile['run_id']}/panel").status_code,
            404,
        )
        self.assertEqual(
            client.get(
                f"/api/studies/{bad_profile['run_id']}/responses?limit=25"
            ).status_code,
            404,
        )

        bad_structured = self._seed_run(user_id, structured_value=[])
        self.assertEqual(
            client.get(
                f"/api/studies/{bad_structured['run_id']}/responses?limit=25"
            ).status_code,
            404,
        )
        self.assertEqual(
            client.get(
                f"/api/studies/{bad_structured['run_id']}/evidence/"
                f"{bad_structured['evidence_id']}"
            ).status_code,
            404,
        )

        wrong_size = self._seed_run(user_id)
        con = db.connect()
        try:
            con.execute(
                "UPDATE study_panel_snapshots SET actual_size=27 WHERE id=?",
                (wrong_size["panel_id"],),
            )
            con.commit()
        finally:
            con.close()
        self.assertEqual(
            client.get(f"/api/studies/{wrong_size['run_id']}/panel").status_code,
            404,
        )

    def test_readiness_gates_panel_responses_and_report(self):
        user_id, client = self._user_client()
        seeded = self._seed_run(user_id)

        def set_status(status):
            con = db.connect()
            try:
                con.execute(
                    "UPDATE study_runs SET status=?,current_step=? WHERE id=?",
                    (status, status, seeded["run_id"]),
                )
                con.commit()
            finally:
                con.close()

        set_status("building_panel")
        self.assertEqual(
            client.get(f"/api/studies/{seeded['run_id']}/panel").status_code,
            409,
        )
        set_status("answering")
        self.assertEqual(
            client.get(f"/api/studies/{seeded['run_id']}/panel").status_code,
            200,
        )
        self.assertEqual(
            client.get(
                f"/api/studies/{seeded['run_id']}/responses?limit=25"
            ).status_code,
            409,
        )
        self.assertEqual(
            client.get(
                f"/api/studies/{seeded['run_id']}/report?locale=en"
            ).status_code,
            409,
        )
        set_status("synthesizing")
        self.assertEqual(
            client.get(
                f"/api/studies/{seeded['run_id']}/responses?limit=25"
            ).status_code,
            200,
        )
        self.assertEqual(
            client.get(
                f"/api/studies/{seeded['run_id']}/report?locale=en"
            ).status_code,
            409,
        )
        set_status("report_ready")
        self.assertEqual(
            client.get(
                f"/api/studies/{seeded['run_id']}/report?locale=en"
            ).status_code,
            200,
        )

    def test_response_and_finding_evidence_links_are_run_closed(self):
        user_id, client = self._user_client()
        first = self._seed_run(user_id)
        second = self._seed_run(user_id)
        con = db.connect()
        try:
            con.execute(
                "UPDATE persona_responses SET evidence_refs_json=? WHERE id=?",
                (json.dumps([second["evidence_id"]]), first["response_ids"][0]),
            )
            con.execute(
                "INSERT INTO findings("
                "id,study_run_id,statement,business_implication,evidence_status,"
                "scope_text,persona_type_breakdown_json,created_at"
                ") VALUES(?,?, 'bad link','none','limited','invalid','{}',?)",
                (f"finding-cross-{uuid.uuid4().hex}", first["run_id"], NOW),
            )
            finding_id = con.execute(
                "SELECT id FROM findings WHERE study_run_id=? ORDER BY rowid DESC LIMIT 1",
                (first["run_id"],),
            ).fetchone()["id"]
            con.execute(
                "INSERT INTO finding_links("
                "id,finding_id,link_type,response_id,evidence_id"
                ") VALUES(?,?,'supports',?,?)",
                (
                    f"finding-link-cross-{uuid.uuid4().hex}",
                    finding_id,
                    second["response_ids"][0],
                    second["evidence_id"],
                ),
            )
            con.commit()
        finally:
            con.close()

        self.assertEqual(
            client.get(
                f"/api/studies/{first['run_id']}/responses?limit=25"
            ).status_code,
            404,
        )
        evidence = client.get(
            f"/api/studies/{first['run_id']}/evidence/{second['evidence_id']}"
        )
        self.assertEqual(evidence.status_code, 404)
        self.assertNotIn("月供2691", evidence.text)

    def test_finding_evidence_requires_the_linked_response_persona_version(self):
        user_id, client = self._user_client()
        first = self._seed_run(user_id)
        second = self._seed_run(user_id)
        finding_id = f"finding-version-cross-{uuid.uuid4().hex}"
        con = db.connect()
        try:
            con.execute(
                "UPDATE persona_responses SET evidence_refs_json=? WHERE id=?",
                (json.dumps([second["evidence_id"]]), first["response_ids"][0]),
            )
            con.execute(
                "INSERT INTO findings("
                "id,study_run_id,statement,business_implication,evidence_status,"
                "scope_text,persona_type_breakdown_json,created_at"
                ") VALUES(?,?, 'bad version link','none','limited','invalid','{}',?)",
                (finding_id, first["run_id"], NOW),
            )
            con.execute(
                "INSERT INTO finding_links("
                "id,finding_id,link_type,response_id,evidence_id"
                ") VALUES(?,?,'supports',?,?)",
                (
                    f"finding-link-version-cross-{uuid.uuid4().hex}",
                    finding_id,
                    first["response_ids"][0],
                    second["evidence_id"],
                ),
            )
            con.commit()
        finally:
            con.close()

        evidence = client.get(
            f"/api/studies/{first['run_id']}/evidence/{second['evidence_id']}"
        )
        self.assertEqual(evidence.status_code, 404)

    def test_evidence_is_strictly_projected_and_masks_identity_but_keeps_money(self):
        user_id, client = self._user_client()
        seeded = self._seed_run(user_id, identity_snapshot_sensitive=True)

        response = client.get(
            f"/api/studies/{seeded['run_id']}/evidence/{seeded['evidence_id']}"
        )
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(
            set(payload),
            {
                "evidence_id",
                "content_type",
                "excerpt_masked",
                "published_at",
                "fetched_at",
                "source_unavailable",
            },
        )
        serialized = json.dumps(payload, ensure_ascii=False)
        for forbidden in (
            "rnsensitive",
            "洋子",
            "广东",
            "xiaohongshu.com",
            "internal_url",
            "source_account_id",
        ):
            self.assertNotIn(forbidden, serialized)
        self.assertIn("月供2691", serialized)

    def test_observation_only_evidence_is_not_visible_without_frozen_panel_version_link(self):
        user_id, client = self._user_client()
        seeded = self._seed_run(
            user_id,
            identity_snapshot_sensitive=True,
            expression_link_indices=set(),
        )

        response = client.get(
            f"/api/studies/{seeded['run_id']}/evidence/{seeded['evidence_id']}"
        )

        self.assertEqual(response.status_code, 404)
        self.assertNotIn("月供2691", response.text)

    def test_cross_persona_attribution_and_pve_pair_is_not_visible(self):
        user_id, client = self._user_client()
        seeded = self._seed_run(
            user_id,
            identity_snapshot_sensitive=True,
            expression_link_indices={1},
        )

        response = client.get(
            f"/api/studies/{seeded['run_id']}/evidence/{seeded['evidence_id']}"
        )

        self.assertEqual(response.status_code, 404)
        self.assertNotIn("月供2691", response.text)

    def test_real_evidence_without_frozen_identity_context_fails_closed(self):
        user_id, client = self._user_client()
        seeded = self._seed_run(
            user_id,
            expression_link_indices={0},
            expression_matches_first_persona=True,
        )

        response = client.get(
            f"/api/studies/{seeded['run_id']}/evidence/{seeded['evidence_id']}"
        )

        self.assertEqual(response.status_code, 404)
        self.assertNotIn("月供2691", response.text)

    def test_custom_persona_evidence_uses_closed_version_without_real_identity_context(self):
        user_id, client = self._user_client()
        seeded = self._seed_run(user_id, foreign_custom_owner_id=user_id)
        con = db.connect()
        try:
            con.execute(
                "INSERT INTO persona_version_evidence("
                "persona_version_id,evidence_id,evidence_role) "
                "VALUES(?,?,'expression')",
                (seeded["first_version_id"], seeded["evidence_id"]),
            )
            con.commit()
        finally:
            con.close()

        response = client.get(
            f"/api/studies/{seeded['run_id']}/evidence/{seeded['evidence_id']}"
        )

        self.assertEqual(response.status_code, 200)
        serialized = json.dumps(response.json(), ensure_ascii=False)
        for forbidden in (
            "rnsensitive",
            "洋子",
            "广东",
            "xiaohongshu.com",
            "source_account_id",
            "persona_id",
            "persona_version_id",
        ):
            self.assertNotIn(forbidden, serialized)
        self.assertIn("月供2691", serialized)

    def test_evidence_masks_frozen_identity_when_post_snapshot_omits_identity_fields(self):
        user_id, client = self._user_client()
        seeded = self._seed_run(
            user_id,
            structured_value={
                "published_at": "2026-07-01T12:00:00+00:00",
                "media_count": 0,
            },
            identity_snapshot_sensitive=True,
        )
        response = client.get(
            f"/api/studies/{seeded['run_id']}/evidence/{seeded['evidence_id']}"
        )

        self.assertEqual(response.status_code, 200)
        serialized = json.dumps(response.json(), ensure_ascii=False)
        for forbidden in (
            IDENTITY_NICKNAME,
            IDENTITY_IP_REGION,
            "xiaohongshu.com",
            "source_account_id",
            "persona_id",
            "persona_version_id",
        ):
            self.assertNotIn(forbidden, serialized)
        self.assertIn("月供2691", serialized)

    def test_run_report_locale_reuses_cache_without_research_and_legacy_route_stays_compatible(self):
        user_id, client = self._user_client()
        seeded = self._seed_run(user_id)
        row = db.get_report(seeded["report_id"], user_id)
        localized = json.loads(json.dumps(seeded["report"], ensure_ascii=False))
        localized["core_judgment"] = "买家在承诺前需要可核验证据。"
        claim = db.claim_report_localization(
            seeded["report_id"],
            "zh-CN",
            row["source_hash"],
            TRANSLATOR_VERSION,
            NOW,
        )
        db.complete_report_localization(
            claim["id"],
            json.dumps(localized, ensure_ascii=False, sort_keys=True, separators=(",", ":")),
            NOW,
        )

        con = db.connect()
        try:
            before = {
                table: con.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
                for table in (
                    "study_runs",
                    "study_panel_snapshots",
                    "persona_responses",
                    "report_versions",
                    "provider_calls",
                    "usage_ledger",
                )
            }
        finally:
            con.close()

        with patch.object(
            product,
            "request_report_localization",
            side_effect=AssertionError("GET must not start localization or research"),
        ):
            english = client.get(
                f"/api/studies/{seeded['run_id']}/report", params={"locale": "en"}
            )
            chinese = client.get(
                f"/api/studies/{seeded['run_id']}/report",
                params={"locale": "zh-CN"},
            )
            repeated = client.get(
                f"/api/studies/{seeded['run_id']}/report",
                params={"locale": "zh-CN"},
            )

        self.assertEqual((english.status_code, chinese.status_code), (200, 200))
        self.assertEqual(english.json()["report"]["core_judgment"], seeded["report"]["core_judgment"])
        self.assertEqual(chinese.json(), repeated.json())
        self.assertEqual(chinese.json()["report"]["core_judgment"], localized["core_judgment"])
        self.assertEqual(chinese.json()["display_locale"], "zh-CN")
        self.assertEqual(chinese.json()["localization"]["status"], "ready")
        self.assertNotIn("source_hash", chinese.json())
        self.assertNotIn("localization_schema", chinese.json())

        legacy = client.get(
            f"/api/reports/{seeded['report_id']}", params={"locale": "zh-CN"}
        )
        self.assertEqual(legacy.status_code, 200)
        self.assertEqual(legacy.json()["report"], chinese.json()["report"])
        self.assertEqual(legacy.json()["display_locale"], "zh-CN")
        self.assertEqual(legacy.json()["study_run_id"], seeded["run_id"])

        con = db.connect()
        try:
            after = {
                table: con.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
                for table in before
            }
            localization_rows = con.execute(
                "SELECT count(*),max(attempt_count) FROM report_localizations "
                "WHERE report_id=? AND target_locale='zh-CN'",
                (seeded["report_id"],),
            ).fetchone()
        finally:
            con.close()
        self.assertEqual(after, before)
        self.assertEqual(tuple(localization_rows), (1, 1))

    def test_study_report_rejects_missing_or_drifted_canonical_source_hash(self):
        user_id, client = self._user_client()
        seeded = self._seed_run(user_id)
        row = db.get_report(seeded["report_id"], user_id)
        localized = json.loads(json.dumps(seeded["report"]))
        localized["core_judgment"] = "Buyers need auditable proof."
        claim = db.claim_report_localization(
            seeded["report_id"],
            "zh-CN",
            row["source_hash"],
            TRANSLATOR_VERSION,
            NOW,
        )
        db.complete_report_localization(
            claim["id"],
            json.dumps(localized, sort_keys=True, separators=(",", ":")),
            NOW,
        )
        drifted = json.loads(json.dumps(seeded["report"]))
        drifted["core_judgment"] = "Buyers require auditable claims."
        drifted_json = json.dumps(drifted, sort_keys=True, separators=(",", ":"))
        con = db.connect()
        try:
            con.execute(
                "UPDATE user_reports SET report_json=? WHERE id=?",
                (drifted_json, seeded["report_id"]),
            )
            con.commit()
        finally:
            con.close()

        for locale in ("en", "zh-CN"):
            with self.subTest(locale=locale):
                response = client.get(
                    f"/api/studies/{seeded['run_id']}/report",
                    params={"locale": locale},
                )
                self.assertEqual(response.status_code, 404)

        con = db.connect()
        try:
            con.execute(
                "UPDATE user_reports SET source_hash=NULL WHERE id=?",
                (seeded["report_id"],),
            )
            con.commit()
        finally:
            con.close()
        self.assertEqual(
            client.get(
                f"/api/studies/{seeded['run_id']}/report", params={"locale": "en"}
            ).status_code,
            404,
        )

    def test_m3_localization_dto_contains_only_presentation_whitelist(self):
        report = {
            "core_judgment": "Buyers need proof.",
            "findings": [
                {
                    "finding_id": "finding-internal-1",
                    "statement": "Claims need proof.",
                    "business_implication": "Show evidence.",
                    "scope_text": "Only successful responses.",
                    "evidence_ids": ["ev-internal-1"],
                    "source_account_id": "account-secret",
                    "raw_evidence": "raw secret",
                }
            ],
            "recommended_actions": ["Show proof."],
            "research_boundaries": ["Technical failures are excluded."],
            "representative_simulated_responses": [
                {
                    "response_id": "response-internal-1",
                    "response_text": "I need proof.",
                    "evidence_ids": ["ev-internal-1"],
                    "source_url": "https://example.test/private",
                }
            ],
            "viewpoint_stats": {
                "denominator": 1,
                "groups": [{"tag": "proof", "count": 1, "percentage": 100.0}],
            },
            "usage": {"input_tokens": 999},
            "search_directions": ["secret direction"],
        }

        dto = build_localization_dto(report, "zh-CN", report_kind="m3")
        paths = {tuple(item["path"]) for item in dto["items"]}
        self.assertEqual(
            paths,
            {
                ("core_judgment",),
                ("findings", 0, "statement"),
                ("findings", 0, "business_implication"),
                ("findings", 0, "scope_text"),
                ("recommended_actions", 0),
                ("research_boundaries", 0),
                ("representative_simulated_responses", 0, "response_text"),
            },
        )
        serialized = json.dumps(dto, ensure_ascii=False)
        for forbidden in (
            "finding-internal-1",
            "response-internal-1",
            "ev-internal-1",
            "account-secret",
            "example.test",
            "raw secret",
            "999",
            "secret direction",
        ):
            self.assertNotIn(forbidden, serialized)

    def test_m3_localization_rejects_embedded_direct_urls(self):
        report = {
            "core_judgment": "Open https://www.xiaohongshu.com/user/profile/secret for proof.",
            "findings": [],
            "recommended_actions": [],
            "research_boundaries": [],
            "representative_simulated_responses": [],
        }

        with self.assertRaisesRegex(ValueError, "sensitive text"):
            build_localization_dto(report, "zh-CN", report_kind="m3")

    def test_translation_output_rejects_ids_urls_and_app_deep_links(self):
        report = {
            "core_judgment": "Buyers need proof.",
            "findings": [],
            "recommended_actions": [],
            "research_boundaries": [],
            "representative_simulated_responses": [],
        }
        dto = build_localization_dto(report, "zh-CN", report_kind="m3")
        unsafe_values = (
            "Use acct-secret-key.",
            "Open https://example.test/private.",
            "Open xhsdiscover://item/secret.",
            "Read resp-secret-key.",
        )
        for unsafe in unsafe_values:
            with self.subTest(unsafe=unsafe), self.assertRaisesRegex(
                ValueError, "sensitive text"
            ):
                apply_translations(
                    report,
                    dto,
                    {item["id"]: unsafe for item in dto["items"]},
                )

    def test_localization_allows_business_phrases_but_rejects_opaque_locators(self):
        safe_report = {
            "core_judgment": (
                "Evidence-based positioning supports persona-led research in a "
                "shopping session."
            ),
            "findings": [],
            "recommended_actions": [],
            "research_boundaries": [],
            "representative_simulated_responses": [],
        }
        dto = build_localization_dto(safe_report, "zh-CN", report_kind="m3")
        self.assertEqual(len(dto["items"]), 1)

        for unsafe in (
            "Inspect persona-5f9d0c3a72b4 before launch.",
            "Inspect acct-secret-key before launch.",
            "Open marketpilot://report/5f9d0c3a72b4.",
        ):
            unsafe_report = dict(safe_report, core_judgment=unsafe)
            with self.subTest(unsafe=unsafe), self.assertRaisesRegex(
                ValueError, "sensitive text"
            ):
                build_localization_dto(
                    unsafe_report, "zh-CN", report_kind="m3"
                )

    def test_user_report_omits_finding_response_ids_from_output_and_locale_dto(self):
        user_id, client = self._user_client()
        seeded = self._seed_run(user_id)

        response = client.get(
            f"/api/studies/{seeded['run_id']}/report", params={"locale": "en"}
        )
        self.assertEqual(response.status_code, 200)
        finding = response.json()["report"]["findings"][0]
        self.assertNotIn("response_ids", finding)
        self.assertEqual(finding["persona_type_breakdown"], {"real": 27, "custom": 0})
        self.assertEqual(finding["evidence_ids"], [seeded["evidence_id"]])

        dto = build_localization_dto(
            response.json()["report"], "zh-CN", report_kind="m3"
        )
        serialized = json.dumps(dto, sort_keys=True)
        self.assertNotIn("response_ids", serialized)
        for response_id in seeded["response_ids"]:
            self.assertNotIn(response_id, serialized)

    def test_run_report_rejects_wrong_json_extra_fields_and_unsafe_cache(self):
        user_id, client = self._user_client()
        seeded = self._seed_run(user_id)
        session = client.cookies.get("mp_session")
        safe_client = TestClient(app_mod.app, raise_server_exceptions=False)
        safe_client.cookies.set("mp_session", session)
        con = db.connect()
        try:
            con.execute(
                "UPDATE user_reports SET report_json='[]' WHERE id=?",
                (seeded["report_id"],),
            )
            con.commit()
        finally:
            con.close()
        self.assertEqual(
            safe_client.get(
                f"/api/studies/{seeded['run_id']}/report?locale=en"
            ).status_code,
            404,
        )

        extra = dict(seeded["report"])
        extra["usage"] = {"input_tokens": 999}
        encoded = json.dumps(
            extra, ensure_ascii=False, sort_keys=True, separators=(",", ":")
        )
        con = db.connect()
        try:
            con.execute(
                "UPDATE user_reports SET report_json=?,source_hash=? WHERE id=?",
                (encoded, _digest(encoded), seeded["report_id"]),
            )
            con.commit()
        finally:
            con.close()
        extra_response = safe_client.get(
            f"/api/studies/{seeded['run_id']}/report?locale=en"
        )
        self.assertEqual(extra_response.status_code, 404)
        self.assertNotIn("input_tokens", extra_response.text)

        safe_encoded = json.dumps(
            seeded["report"],
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )
        con = db.connect()
        try:
            con.execute(
                "UPDATE user_reports SET report_json=?,source_hash=? WHERE id=?",
                (safe_encoded, _digest(safe_encoded), seeded["report_id"]),
            )
            con.commit()
        finally:
            con.close()
        unsafe_cache = dict(seeded["report"])
        unsafe_cache["core_judgment"] = (
            "Open xhsdiscover://item/secret from account-secret-001."
        )
        unsafe_cache["usage"] = {"input_tokens": 999}
        claim = db.claim_report_localization(
            seeded["report_id"],
            "zh-CN",
            _digest(safe_encoded),
            TRANSLATOR_VERSION,
            NOW,
        )
        db.complete_report_localization(
            claim["id"],
            json.dumps(unsafe_cache, ensure_ascii=False, separators=(",", ":")),
            NOW,
        )
        cached = safe_client.get(
            f"/api/studies/{seeded['run_id']}/report?locale=zh-CN"
        )
        self.assertEqual(cached.status_code, 404)
        self.assertNotIn("account-secret", cached.text)

    def test_legacy_report_get_and_localization_post_reject_malformed_versioned_m3(self):
        user_id, client = self._user_client()
        seeded = self._seed_run(user_id)
        malformed = dict(seeded["report"])
        malformed.pop("core_judgment")
        malformed["usage"] = {"input_tokens": 987654}
        encoded = json.dumps(
            malformed,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )
        con = db.connect()
        try:
            con.execute(
                "UPDATE user_reports SET report_json=? WHERE id=?",
                (encoded, seeded["report_id"]),
            )
            con.commit()
        finally:
            con.close()

        get_response = client.get(
            f"/api/reports/{seeded['report_id']}", params={"locale": "en"}
        )
        post_response = client.post(
            f"/api/reports/{seeded['report_id']}/localizations",
            json={"locale": "en"},
        )
        self.assertEqual(
            (get_response.status_code, post_response.status_code),
            (404, 404),
        )
        self.assertNotIn("usage", get_response.text)
        self.assertNotIn("987654", get_response.text)

    def test_versioned_m3_rejects_cross_owner_run_and_stale_version_hash(self):
        owner_id, owner = self._user_client()
        other_id, _other = self._user_client()
        cross_owner = self._seed_run(owner_id)
        stale_hash = self._seed_run(owner_id)
        con = db.connect()
        try:
            con.execute(
                "UPDATE study_runs SET user_id=? WHERE id=?",
                (other_id, cross_owner["run_id"]),
            )
            con.execute(
                "UPDATE report_versions SET source_hash='stale-version-hash' "
                "WHERE report_id=?",
                (stale_hash["report_id"],),
            )
            con.commit()
        finally:
            con.close()

        for seeded in (cross_owner, stale_hash):
            with self.subTest(report_id=seeded["report_id"]):
                get_response = owner.get(
                    f"/api/reports/{seeded['report_id']}", params={"locale": "en"}
                )
                post_response = owner.post(
                    f"/api/reports/{seeded['report_id']}/localizations",
                    json={"locale": "en"},
                )
                self.assertEqual(
                    (get_response.status_code, post_response.status_code),
                    (404, 404),
                )

    def test_localization_report_kind_is_explicit_for_dto_and_background_start(self):
        legacy = {
            "summary": "Legacy buyers need proof.",
            "report": {"judgment": "Legacy report remains translatable."},
        }
        legacy_dto = build_localization_dto(legacy, "zh-CN")
        self.assertGreaterEqual(len(legacy_dto["items"]), 2)

        m3 = {
            "core_judgment": "M3 buyers need proof.",
            "findings": [],
            "recommended_actions": [],
            "research_boundaries": [],
            "representative_simulated_responses": [],
        }
        self.assertEqual(build_localization_dto(m3, "zh-CN")["items"], [])
        explicit = build_localization_dto(m3, "zh-CN", report_kind="m3")
        self.assertEqual([item["path"] for item in explicit["items"]], [["core_judgment"]])

        with patch.object(product.threading, "Thread") as thread_type:
            product._start_localization(123, m3, "zh-CN", report_kind="m3")
        self.assertEqual(
            thread_type.call_args.kwargs["kwargs"], {"report_kind": "m3"}
        )
        thread_type.return_value.start.assert_called_once_with()

    def test_real_persisted_report_uses_independent_internal_and_projection_hashes(self):
        fixture = ReportFixture("runTest")
        fixture.setUp()
        original_db_path = db.DB_PATH
        try:
            db.DB_PATH = fixture.db_path
            db.init_db()
            validated = fixture.validate()
            projection = project_report(validated.to_content(), "en")
            report_id, _version_id = persist_report_version(
                fixture.claimed_context(), validated, projection, now=NOW
            )
            session = f"real-persist-{uuid.uuid4().hex}"
            db.create_session(session, 1, security.now_iso(), security.future_iso(1))
            client = TestClient(app_mod.app)
            client.cookies.set("mp_session", session)

            con = db.connect()
            try:
                hashes = con.execute(
                    "SELECT rv.source_hash AS internal_hash,"
                    "ur.source_hash AS projection_hash,rv.content_json,ur.report_json "
                    "FROM report_versions rv JOIN user_reports ur ON ur.id=rv.report_id "
                    "WHERE rv.report_id=?",
                    (report_id,),
                ).fetchone()
            finally:
                con.close()
            self.assertNotEqual(hashes["internal_hash"], hashes["projection_hash"])
            self.assertNotEqual(
                json.loads(hashes["content_json"]),
                json.loads(hashes["report_json"]),
            )
            self.assertEqual(
                client.get(f"/api/reports/{report_id}?locale=en").status_code,
                200,
            )
            self.assertEqual(
                client.get("/api/studies/run-1/report?locale=en").status_code,
                200,
            )

            con = db.connect()
            try:
                con.execute(
                    "UPDATE report_versions SET source_hash='tampered-internal' "
                    "WHERE report_id=?",
                    (report_id,),
                )
                con.commit()
            finally:
                con.close()
            self.assertEqual(
                client.get(f"/api/reports/{report_id}?locale=en").status_code,
                404,
            )
            self.assertEqual(
                client.get("/api/studies/run-1/report?locale=en").status_code,
                404,
            )

            con = db.connect()
            try:
                con.execute(
                    "UPDATE report_versions SET source_hash=? WHERE report_id=?",
                    (hashes["internal_hash"], report_id),
                )
                con.execute(
                    "UPDATE user_reports SET source_hash='tampered-projection' WHERE id=?",
                    (report_id,),
                )
                con.commit()
            finally:
                con.close()
            self.assertEqual(
                client.get(f"/api/reports/{report_id}?locale=en").status_code,
                404,
            )
            self.assertEqual(
                client.get("/api/studies/run-1/report?locale=en").status_code,
                404,
            )
        finally:
            db.DB_PATH = original_db_path
            fixture.tearDown()


if __name__ == "__main__":
    unittest.main()
