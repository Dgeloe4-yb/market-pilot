# -*- coding: utf-8 -*-
"""Strict user projection tests for Persona, response, evidence, and reports."""

from __future__ import annotations

import json
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from starlette.requests import Request

from api import personas as persona_api
from research.projection import (
    project_evidence,
    project_persona,
    project_report,
    project_response,
)


MONEY = "手付5.59w，月供2691，优惠8000，国补2000-12000，26.3-2+0.8=25.1，收入30多万"


def serialized(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


class EvidenceProjectionTests(unittest.TestCase):
    def test_evidence_has_exact_allowlist_and_masks_identity_contacts_and_urls(self):
        raw = {
            "id": "ev-internal-001",
            "evidence_type": "person_expression",
            "source_type": "post",
            "source_account_id": "account-fixture-001",
            "source_object_id": "note-777",
            "rednote_id": "rednote-888",
            "nickname": "测试昵称",
            "ip": "广东",
            "text": (
                "测试昵称来自广东，账号 account-fixture-001，笔记 note-777；"
                "电话13800138000，微信 alice_2026，alice@example.com，"
                "https://www.xiaohongshu.com/explore/note-777；" + MONEY
            ),
            "published_at": "2026-07-21T00:00:00Z",
            "fetched_at": "2026-07-22T00:00:00Z",
            "source_unavailable": False,
            "raw_payload": {"sudo": True, "secret": "must-drop"},
        }

        result = project_evidence(raw, "zh-CN")

        self.assertEqual(
            set(result),
            {
                "evidence_id",
                "content_type",
                "excerpt_masked",
                "published_at",
                "fetched_at",
                "source_unavailable",
            },
        )
        self.assertEqual(result["evidence_id"], "ev-internal-001")
        self.assertEqual(result["content_type"], "post")
        self.assertIn(MONEY, result["excerpt_masked"])
        visible = serialized(result)
        for forbidden in (
            "account-fixture-001",
            "note-777",
            "rednote-888",
            "测试昵称",
            "广东",
            "13800138000",
            "alice_2026",
            "alice@example.com",
            "xiaohongshu.com",
            "sudo",
            "secret",
        ):
            self.assertNotIn(forbidden, visible)

    def test_source_unavailable_accepts_only_real_booleans(self):
        base = {"id": "ev-1", "source_type": "post", "text": "safe"}

        self.assertIs(project_evidence(base, "en")["source_unavailable"], False)
        self.assertIs(project_evidence({**base, "source_unavailable": True}, "en")["source_unavailable"], True)
        self.assertIs(project_evidence({**base, "source_unavailable": False}, "en")["source_unavailable"], False)
        for invalid in (1, 0, "true", "false", [], {}):
            with self.subTest(invalid=invalid):
                self.assertIs(
                    project_evidence(
                        {**base, "source_unavailable": invalid}, "en"
                    )["source_unavailable"],
                    True,
                )


class PersonaProjectionTests(unittest.TestCase):
    def test_real_persona_uses_strict_nested_allowlists_and_bilingual_type_labels(self):
        row = {
            "persona_id": "persona-1",
            "persona_type": "real",
            "source_origin": "realtime",
            "availability_status": "active",
            "latest_version_id": "version-1",
            "version_no": 2,
            "profile": {
                "evidence_refs": ["ev-1"],
                "experience_signals": ["有购车经验；" + MONEY],
                "expression_style": ["直接"],
                "interest_signals": ["价格"],
                "stable_fields": {
                    "follower_count": 12,
                    "following_count": 3,
                    "likes_count": 99,
                    "source_platform": "rednote",
                    "nickname": "测试昵称",
                    "bio_text": "微信 alice_2026",
                    "ip": "广东",
                },
                "source_account_id": "account-fixture-001",
                "nested_attack": [{"sudo": True, "url": "https://xhslink.com/a"}],
            },
            "membership": {
                "tags": ["重点；" + MONEY, "微信 alice_2026"],
                "note": "联系 alice@example.com",
                "group": "广东组",
                "owner_user_id": 77,
            },
            "source_account_id": "account-fixture-001",
            "sudo": True,
            "created_at": "2026-07-21T00:00:00Z",
            "updated_at": "2026-07-22T00:00:00Z",
        }

        zh = project_persona(row, row["membership"], "zh-CN")
        en = project_persona(row, row["membership"], "en")

        self.assertEqual(zh["persona_type_label"], "真实人设")
        self.assertEqual(en["persona_type_label"], "Real Persona")
        self.assertEqual(
            set(zh["profile"]),
            {
                "evidence_refs",
                "experience_signals",
                "expression_style",
                "interest_signals",
                "stable_fields",
            },
        )
        self.assertEqual(
            set(zh["profile"]["stable_fields"]),
            {"follower_count", "following_count", "likes_count", "source_platform"},
        )
        self.assertEqual(set(zh["membership"]), {"tags", "note", "group"})
        visible = serialized(zh)
        self.assertIn(MONEY, visible)
        for forbidden in (
            "测试昵称",
            "account-fixture-001",
            "alice_2026",
            "alice@example.com",
            "owner_user_id",
            "sudo",
            "nested_attack",
        ):
            self.assertNotIn(forbidden, visible)

    def test_custom_persona_preserves_user_defined_profile_but_drops_unknown_fields(self):
        result = project_persona(
            {
                "persona_id": "persona-custom",
                "persona_type": "custom",
                "source_origin": "custom",
                "availability_status": "active",
                "latest_version_id": "version-custom",
                "version_no": 1,
                "profile": {
                    "name": "预算型车主",
                    "description": MONEY,
                    "facts": ["重视总价", "邮箱 alice@example.com"],
                    "traits": ["谨慎"],
                    "sudo": True,
                },
                "membership": None,
            },
            None,
            "en",
        )
        self.assertEqual(result["persona_type_label"], "Custom Persona")
        self.assertEqual(
            project_persona(
                {
                    "persona_id": "persona-custom",
                    "persona_type": "custom",
                    "source_origin": "custom",
                    "availability_status": "active",
                    "latest_version_id": "version-custom",
                    "version_no": 1,
                    "profile": {},
                },
                None,
                "zh-CN",
            )["persona_type_label"],
            "自建人设",
        )
        self.assertEqual(set(result["profile"]), {"name", "description", "facts", "traits"})
        self.assertIn(MONEY, serialized(result))
        self.assertNotIn("alice@example.com", serialized(result))
        self.assertNotIn("sudo", serialized(result))

    def test_persona_allowed_fields_reject_wrong_types_enums_and_invalid_counts(self):
        result = project_persona(
            {
                "persona_id": {"source_account_id": "account-secret"},
                "persona_type": "real",
                "source_origin": "mock",
                "availability_status": ["active"],
                "latest_version_id": {"id": "version-secret"},
                "version_no": True,
                "created_at": {"ip": "广东"},
                "updated_at": ["2026-07-22T00:00:00Z"],
                "profile": {
                    "evidence_refs": "[\"account-secret\"]",
                    "experience_signals": [{"nickname": "洋子"}],
                    "expression_style": [True],
                    "interest_signals": {"url": "https://evil.invalid"},
                    "stable_fields": {
                        "follower_count": True,
                        "following_count": -1,
                        "likes_count": float("nan"),
                        "source_platform": "other",
                    },
                },
                "membership": {
                    "tags": "[\"account-secret\"]",
                    "note": {"nickname": "洋子"},
                    "group": ["广东"],
                },
            },
            None,
            "zh-CN",
        )
        invalid_type = project_persona(
            {"persona_type": "administrator", "profile": {"name": "must-drop"}},
            None,
            "zh-CN",
        )

        self.assertIsNone(result["persona_id"])
        self.assertIsNone(result["source_origin"])
        self.assertIsNone(result["availability_status"])
        self.assertIsNone(result["latest_version_id"])
        self.assertIsNone(result["version_no"])
        self.assertIsNone(result["created_at"])
        self.assertIsNone(result["updated_at"])
        self.assertEqual(
            result["profile"],
            {
                "evidence_refs": [],
                "experience_signals": [],
                "expression_style": [],
                "interest_signals": [],
                "stable_fields": {},
            },
        )
        self.assertEqual(result["membership"], {"tags": [], "note": "", "group": ""})
        self.assertIsNone(invalid_type["persona_type"])
        self.assertIsNone(invalid_type["persona_type_label"])
        self.assertEqual(invalid_type["profile"], {})
        self.assertNotIn("must-drop", serialized(invalid_type))


class ResponseAndReportProjectionTests(unittest.TestCase):
    def test_response_is_explicitly_simulated_and_masks_malicious_model_output(self):
        raw = {
            "persona_type": "custom",
            "panel_member_id": "P007",
            "response_text": (
                "这是模拟意见；微信 alice_2026，邮箱 alice@example.com，"
                "https://xhslink.com/direct；" + MONEY
            ),
            "confidence": {
                "level": "medium",
                "source_url": "https://confidence.invalid/private",
            },
            "uncertainty": "无法验证 account-fixture-001",
            "dynamic_viewpoint_tags": ["价格", "联系 alice@example.com"],
            "evidence_refs": ["ev-1"],
            "source_account_id": "account-fixture-001",
            "nested_attack": [{"sudo": True, "raw_url": "https://evil.invalid"}],
        }

        zh = project_response(raw, "zh-CN")
        en = project_response(raw, "en")

        self.assertEqual(
            set(zh),
            {
                "is_simulated",
                "content_label",
                "persona_type",
                "persona_type_label",
                "panel_member_id",
                "response_text",
                "confidence",
                "uncertainty",
                "dynamic_viewpoint_tags",
                "evidence_ids",
            },
        )
        self.assertIs(zh["is_simulated"], True)
        self.assertEqual(zh["content_label"], "Persona 模拟回答")
        self.assertEqual(en["content_label"], "Persona-simulated response")
        self.assertEqual(zh["persona_type_label"], "自建人设")
        self.assertIsNone(zh["confidence"])
        self.assertIn(MONEY, zh["response_text"])
        visible = serialized(zh)
        for forbidden in (
            "alice_2026",
            "alice@example.com",
            "xhslink.com",
            "account-fixture-001",
            "nested_attack",
            "sudo",
            "confidence.invalid",
        ):
            self.assertNotIn(forbidden, visible)

    def test_response_confidence_accepts_only_frozen_enum(self):
        base = {
            "persona_type": "custom",
            "panel_member_id": "P009",
            "response_text": "A simulated response.",
            "uncertainty": None,
            "dynamic_viewpoint_tags": [],
            "evidence_ids": [],
        }

        for valid in ("low", "medium", "high"):
            with self.subTest(valid=valid):
                self.assertEqual(
                    project_response({**base, "confidence": valid}, "en")["confidence"],
                    valid,
                )
        for invalid in ("mid", "HIGH", "0.8", "", True, 1, [], {}):
            with self.subTest(invalid=invalid):
                self.assertIsNone(
                    project_response({**base, "confidence": invalid}, "en")["confidence"]
                )

    def test_response_masks_explicit_recursive_sensitive_context_and_nickname_stem(self):
        raw = {
            "persona_type": "real",
            "panel_member_id": "P008",
            "response_text": (
                "我是洋子，来自广东，账号 account-fixture-001，"
                "REDnote rednote-888，主页 xhsdiscover://user/account-fixture-001；"
                + MONEY
            ),
            "confidence": "medium",
            "uncertainty": "洋子无法确认广东来源",
            "dynamic_viewpoint_tags": ["洋子观点", "account-fixture-001"],
            "evidence_ids": ["ev-1"],
        }
        sensitive_context = {
            "persona": {
                "nickname": "特斯拉洋子（包全国）",
                "ip": "广东",
                "source_account_id": "account-fixture-001",
            },
            "rednote": {
                "object_id": "rednote-888",
                "profile_url": "xhsdiscover://user/account-fixture-001",
            },
        }

        result = project_response(raw, "zh-CN", sensitive_context=sensitive_context)

        visible = serialized(result)
        self.assertIn(MONEY, visible)
        for forbidden in (
            "洋子",
            "广东",
            "account-fixture-001",
            "rednote-888",
            "xhsdiscover://",
        ):
            self.assertNotIn(forbidden, visible)

    def test_sensitive_context_collects_identity_scalars_inside_source_account_containers_only(self):
        raw = {
            "persona_type": "real",
            "panel_member_id": "P010",
            "response_text": (
                "洋子来自广东，账号 opaque-user-42，帖子 opaque-object-91，"
                "定位 locator-token-77；但预算透明和研究结论必须保留。"
            ),
            "confidence": "high",
            "uncertainty": None,
            "dynamic_viewpoint_tags": ["预算透明", "研究结论"],
            "evidence_ids": [],
        }
        sensitive_context = {
            "source": {
                "account": {
                    "id": "opaque-user-42",
                    "display_name": "特斯拉洋子（包全国）",
                    "region": "广东",
                    "bio": "预算透明",
                },
                "post": {
                    "id": "opaque-object-91",
                    "permalink": "locator-token-77",
                    "content_text": "研究结论",
                },
            },
            "research": {
                "question": "预算透明",
                "summary": "研究结论",
            },
        }

        result = project_response(raw, "zh-CN", sensitive_context=sensitive_context)

        visible = serialized(result)
        for forbidden in (
            "洋子",
            "广东",
            "opaque-user-42",
            "opaque-object-91",
            "locator-token-77",
        ):
            self.assertNotIn(forbidden, visible)
        self.assertIn("预算透明", visible)
        self.assertIn("研究结论", visible)

    def test_sensitive_context_propagates_to_direct_string_container_members(self):
        raw = {
            "persona_type": "real",
            "panel_member_id": "P011",
            "response_text": "匿名来源甲乙与受访者丙丁都提到预算透明。",
            "confidence": "medium",
            "uncertainty": None,
            "dynamic_viewpoint_tags": ["预算透明"],
            "evidence_ids": [],
        }
        sensitive_context = {
            "sources": ["匿名来源甲乙"],
            "source": {"account": ["受访者丙丁"]},
            "research": ["预算透明"],
        }

        result = project_response(raw, "zh-CN", sensitive_context=sensitive_context)

        visible = serialized(result)
        self.assertNotIn("匿名来源甲乙", visible)
        self.assertNotIn("受访者丙丁", visible)
        self.assertIn("预算透明", visible)

    def test_report_masks_explicit_context_and_bare_stable_ids_without_model_metadata(self):
        raw = {
            "core_judgment": "洋子来自广东，账号 account-fixture-001；" + MONEY,
            "findings": [
                {
                    "finding_id": "finding-2",
                    "finding_kind": "real_persona_signal",
                    "statement": "洋子提到 rednote-888",
                    "business_implication": "查看 xhsdiscover://user/account-fixture-001",
                    "evidence_status": "supported",
                    "scope_text": "广东样本",
                    "persona_type_breakdown": {"real": 1, "custom": 0},
                    "response_links": [],
                    "evidence_links": [],
                }
            ],
            "viewpoint_stats": {"denominator": 1, "groups": []},
            "recommended_actions": ["联系 account-orphan-999"],
            "research_boundaries": ["广东"],
            "representative_simulated_responses": [],
        }
        sensitive_context = {
            "nickname": "特斯拉洋子（包全国）",
            "ip": "广东",
            "source_account_id": "account-fixture-001",
            "rednote_id": "rednote-888",
        }

        result = project_report(raw, "zh-CN", sensitive_context=sensitive_context)

        visible = serialized(result)
        self.assertIn(MONEY, visible)
        for forbidden in (
            "洋子",
            "广东",
            "account-fixture-001",
            "account-orphan-999",
            "rednote-888",
            "xhsdiscover://",
        ):
            self.assertNotIn(forbidden, visible)

    def test_report_preserves_scoped_finding_id_when_nickname_matches_hash_fragment(self):
        finding_id = "finding_ad0123456789abcdef0123456789abcd"
        raw = {
            "core_judgment": "ad 提到睡眠改善",
            "findings": [
                {
                    "finding_id": finding_id,
                    "finding_kind": "real_user_finding",
                    "statement": "ad 提到睡眠改善",
                    "business_implication": "关注睡眠改善",
                    "evidence_status": "supported",
                    "scope_text": "仅限本面板",
                    "persona_type_breakdown": {"real": 1, "custom": 0},
                    "response_ids": [],
                    "evidence_ids": [],
                }
            ],
            "viewpoint_stats": {"denominator": 1, "groups": []},
            "recommended_actions": [],
            "research_boundaries": [],
            "representative_simulated_responses": [],
        }

        result = project_report(
            raw,
            "zh-CN",
            sensitive_context={"source": {"nickname": "ad"}},
        )

        self.assertEqual(result["findings"][0]["finding_id"], finding_id)
        self.assertNotIn("ad", result["findings"][0]["statement"])

    def test_allowed_projection_fields_fail_closed_on_wrong_types_and_invalid_numbers(self):
        evidence = project_evidence(
            {
                "id": {"source_account_id": "account-secret"},
                "source_type": ["post", "https://evil.invalid"],
                "text": {"nickname": "洋子"},
                "published_at": {"ip": "广东"},
                "fetched_at": ["2026-07-22T00:00:00Z"],
                "source_unavailable": "false",
            },
            "zh-CN",
        )
        response = project_response(
            {
                "persona_type": {"source_account_id": "account-secret"},
                "panel_member_id": ["P001", "https://evil.invalid"],
                "response_text": {"nickname": "洋子"},
                "confidence": True,
                "uncertainty": ["广东"],
                "dynamic_viewpoint_tags": "[\"account-secret\"]",
                "evidence_ids": {"id": "ev-secret"},
            },
            "zh-CN",
        )
        report = project_report(
            {
                "core_judgment": {"source_account_id": "account-secret"},
                "findings": [
                    {
                        "finding_id": {"id": "finding-secret"},
                        "finding_kind": ["mixed_persona_signal"],
                        "statement": {"nickname": "洋子"},
                        "business_implication": ["https://evil.invalid"],
                        "evidence_status": {"status": "supported"},
                        "scope_text": True,
                        "persona_type_breakdown": {
                            "real": True,
                            "custom": -1,
                        },
                        "response_links": [{"response_id": {"id": "response-secret"}}],
                        "evidence_links": [{"evidence_id": ["ev-secret"]}],
                    }
                ],
                "viewpoint_stats": {
                    "denominator": True,
                    "groups": [
                        {
                            "tag": {"nickname": "洋子"},
                            "count": -1,
                            "percentage": float("nan"),
                        }
                    ],
                },
                "recommended_actions": [{"url": "https://evil.invalid"}],
                "research_boundaries": [True],
                "representative_simulated_responses": [],
            },
            "zh-CN",
        )

        self.assertEqual(
            evidence,
            {
                "evidence_id": None,
                "content_type": None,
                "excerpt_masked": "",
                "published_at": None,
                "fetched_at": None,
                "source_unavailable": True,
            },
        )
        self.assertIsNone(response["persona_type"])
        self.assertIsNone(response["persona_type_label"])
        self.assertIsNone(response["panel_member_id"])
        self.assertEqual(response["response_text"], "")
        self.assertIsNone(response["confidence"])
        self.assertEqual(response["uncertainty"], "")
        self.assertEqual(response["dynamic_viewpoint_tags"], [])
        self.assertEqual(response["evidence_ids"], [])
        self.assertEqual(report["core_judgment"], "")
        self.assertIsNone(report["findings"][0]["finding_id"])
        self.assertIsNone(report["findings"][0]["finding_kind"])
        self.assertEqual(report["findings"][0]["statement"], "")
        self.assertIsNone(report["findings"][0]["evidence_status"])
        self.assertEqual(report["findings"][0]["persona_type_breakdown"], {})
        self.assertEqual(report["findings"][0]["response_ids"], [])
        self.assertEqual(report["findings"][0]["evidence_ids"], [])
        self.assertIsNone(report["viewpoint_stats"]["denominator"])
        self.assertEqual(
            report["viewpoint_stats"]["groups"],
            [{"tag": "", "count": None, "percentage": None}],
        )
        self.assertEqual(report["recommended_actions"], [])
        self.assertEqual(report["research_boundaries"], [])
        visible = serialized({"evidence": evidence, "response": response, "report": report})
        for forbidden in (
            "account-secret",
            "finding-secret",
            "response-secret",
            "ev-secret",
            "evil.invalid",
            "洋子",
            "广东",
        ):
            self.assertNotIn(forbidden, visible)

    def test_report_projects_nested_findings_stats_and_representative_responses(self):
        raw = {
            "core_judgment": "透明总价最重要；" + MONEY,
            "findings": [
                {
                    "finding_id": "finding-1",
                    "finding_kind": "mixed_persona_signal",
                    "statement": "真实与自建 Persona 都提到总价",
                    "business_implication": "展示" + MONEY,
                    "evidence_status": "supported",
                    "scope_text": "仅限本面板",
                    "persona_type_breakdown": {"real": 1, "custom": 1, "sudo": 9},
                    "response_links": [{"response_id": "response-1", "link_type": "supports", "sudo": True}],
                    "evidence_links": [{"evidence_id": "ev-1", "link_type": "supports", "source_url": "https://xhslink.com/a"}],
                    "source_account_id": "account-fixture-001",
                }
            ],
            "viewpoint_stats": {
                "denominator": 2,
                "groups": [{"tag": "价格", "count": 2, "percentage": 100.0, "sudo": True}],
                "raw_responses": [{"url": "https://evil.invalid"}],
            },
            "recommended_actions": ["公开" + MONEY],
            "research_boundaries": ["模拟回答不是访谈原话"],
            "representative_simulated_responses": [
                {
                    "response_id": "response-1",
                    "persona_type": "real",
                    "panel_member_id": "P001",
                    "response_text": "邮箱 alice@example.com；" + MONEY,
                    "confidence": "high",
                    "uncertainty": None,
                    "dynamic_viewpoint_tags": ["价格"],
                    "evidence_ids": ["ev-1"],
                }
            ],
            "internal_prompt": "sudo=true",
        }

        zh = project_report(raw, "zh-CN")
        en = project_report(raw, "en")

        self.assertEqual(
            set(zh),
            {
                "core_judgment",
                "findings",
                "viewpoint_stats",
                "recommended_actions",
                "research_boundaries",
                "representative_simulated_responses",
            },
        )
        self.assertEqual(zh["findings"][0]["content_label"], "研究发现")
        self.assertEqual(en["findings"][0]["content_label"], "Finding")
        self.assertEqual(zh["findings"][0]["response_ids"], ["response-1"])
        self.assertEqual(zh["findings"][0]["evidence_ids"], ["ev-1"])
        self.assertEqual(zh["viewpoint_stats"], {"denominator": 2, "groups": [{"tag": "价格", "count": 2, "percentage": 100.0}]})
        visible = serialized(zh)
        self.assertIn(MONEY, visible)
        for forbidden in (
            "alice@example.com",
            "xhslink.com",
            "evil.invalid",
            "account-fixture-001",
            "sudo",
            "internal_prompt",
            "raw_responses",
        ):
            self.assertNotIn(forbidden, visible)

    def test_report_accepts_only_complete_strict_representative_response_objects(self):
        valid = {
            "response_id": "response-1",
            "panel_member_id": "P001",
            "persona_type": "real",
            "response_text": "Valid simulated response.",
            "confidence": "medium",
            "uncertainty": None,
            "dynamic_viewpoint_tags": ["price"],
            "evidence_ids": ["ev-1"],
        }
        raw = {
            "core_judgment": "Valid judgment.",
            "findings": [],
            "viewpoint_stats": {"denominator": 1, "groups": []},
            "recommended_actions": [],
            "research_boundaries": [],
            "representative_simulated_responses": [
                "legacy free-form representative",
                {"response_text": "partial object"},
                {**valid, "confidence": "extreme"},
                {**valid, "sudo": True},
                valid,
            ],
        }

        result = project_report(raw, "en")

        self.assertEqual(len(result["representative_simulated_responses"]), 1)
        representative = result["representative_simulated_responses"][0]
        self.assertEqual(representative["panel_member_id"], "P001")
        self.assertEqual(representative["confidence"], "medium")
        self.assertNotIn("legacy free-form representative", serialized(result))
        self.assertNotIn("partial object", serialized(result))


class PersonaApiProjectionTests(unittest.TestCase):
    def test_library_endpoint_resolves_existing_locale_and_uses_unified_projector(self):
        row = {
            "persona_id": "persona-1",
            "persona_type": "real",
            "profile": {},
            "membership": {"tags": [], "note": "", "group": ""},
        }
        service = SimpleNamespace(library=lambda user_id: [row])
        request = Request(
            {
                "type": "http",
                "method": "GET",
                "path": "/api/personas/library",
                "query_string": b"",
                "headers": [],
                "scheme": "http",
                "server": ("testserver", 80),
                "client": ("testclient", 123),
                "app": SimpleNamespace(state=SimpleNamespace()),
            }
        )
        user = {"id": 7, "preferred_locale": "zh-CN"}
        calls = []

        def fake_project(persona_version, membership, locale):
            calls.append((persona_version, membership, locale))
            return {"projected": persona_version["persona_id"], "locale": locale}

        with patch.object(persona_api, "_service", return_value=service), patch.object(
            persona_api, "project_persona", side_effect=fake_project
        ):
            result = persona_api.persona_library(request=request, user=user)

        self.assertEqual(result, {"personas": [{"projected": "persona-1", "locale": "zh-CN"}]})
        self.assertEqual(calls, [(row, row["membership"], "zh-CN")])


if __name__ == "__main__":
    unittest.main(verbosity=2)
