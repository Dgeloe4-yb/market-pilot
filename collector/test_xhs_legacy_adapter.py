# -*- coding: utf-8 -*-
"""Legacy xhs_pipeline adapter contracts. Run: python test_xhs_legacy_adapter.py"""

import inspect
import io
import json
import unittest
from contextlib import redirect_stderr
from pathlib import Path

import xhs_pipeline
from research.dto import (
    AccountDTO,
    CommentDTO,
    CommentPageDTO,
    PostDTO,
    SearchPageDTO,
)


FETCHED_AT = "2026-07-22T12:00:00Z"


def post(post_id="post-1", account_id="account-1"):
    return PostDTO(
        source_platform="rednote",
        source_post_id=post_id,
        author_account_id=account_id,
        title="A title",
        body_text="A body",
        tags=("tag-one",),
        published_at="2026-07-21T08:00:00Z",
        fetched_at=FETCHED_AT,
        media_types=("image",),
        media_count=1,
        provider_media_meta={
            "count": 1,
            "items": [{"type": "image", "width": 1080, "height": 1440}],
        },
        internal_url="rednote://post/post-1",
    )


class FakeREDnoteClient:
    def __init__(self, study_run_id="fixture-run", stage="collecting"):
        self.study_run_id = study_run_id
        self.stage = stage
        self.calls = []
        self.comment_page = 0

    def search_posts(self, direction, cursor, call_key):
        self.calls.append(("search_posts", direction, cursor, call_key))
        return SearchPageDTO(
            source_platform="rednote",
            posts=(post(),),
            cursor=json.dumps(
                {"search_id": "search-2", "search_session_id": "session-2"}
            ),
            has_more=True,
            fetched_at=FETCHED_AT,
        )

    def fetch_post(self, post_id, call_key):
        self.calls.append(("fetch_post", post_id, call_key))
        return post(post_id), AccountDTO(
            source_platform="rednote",
            source_account_id="account-1",
            nickname="detail-author",
            bio_text="detail bio",
            ip_location="Beijing",
            follower_count=20,
            following_count=4,
            likes_count=80,
            fetched_at=FETCHED_AT,
        )

    def fetch_comments(self, post_id, cursor, call_key):
        self.calls.append(("fetch_comments", post_id, cursor, call_key))
        self.comment_page += 1
        comment = CommentDTO(
            source_platform="rednote",
            source_comment_id=f"comment-{self.comment_page}",
            source_post_id=post_id,
            source_account_id=f"commenter-{self.comment_page}",
            text=f"comment text {self.comment_page}",
            published_at="2026-07-21T09:00:00Z",
            fetched_at=FETCHED_AT,
            replies=(),
        )
        has_more = self.comment_page == 1
        return CommentPageDTO(
            source_platform="rednote",
            source_post_id=post_id,
            comments=(comment,),
            cursor='{"cursor":"next","index":10,"pageArea":"UNFOLDED"}'
            if has_more
            else None,
            has_more=has_more,
            fetched_at=FETCHED_AT,
        )

    def fetch_account(self, account_id, call_key):
        self.calls.append(("fetch_account", account_id, call_key))
        return AccountDTO(
            source_platform="rednote",
            source_account_id=account_id,
            nickname=f"nick-{account_id}",
            bio_text="profile bio",
            ip_location="Shanghai",
            follower_count=12,
            following_count=3,
            likes_count=45,
            fetched_at=FETCHED_AT,
        )


class LegacyAdapterTests(unittest.TestCase):
    def setUp(self):
        self.client = FakeREDnoteClient()
        xhs_pipeline.configure_legacy_client(
            self.client, provider_io_capable=False
        )

    def tearDown(self):
        xhs_pipeline.configure_legacy_client(None)

    def test_module_has_no_direct_provider_or_secret_path(self):
        source = Path(xhs_pipeline.__file__).read_text(encoding="utf-8")
        forbidden = (
            "requests.get",
            "requests.post",
            "Authorization",
            "TIKHUB_KEY",
            "load_ds_key",
            "DEEPSEEK",
            "TESLA_TERMS",
            "tier1_pass",
            "tier2_pass",
            "PersonaService",
            "sqlite3",
        )
        for token in forbidden:
            with self.subTest(token=token):
                self.assertNotIn(token, source)

    def test_legacy_public_signatures_are_retained(self):
        self.assertEqual(
            list(inspect.signature(xhs_pipeline.search_notes).parameters),
            [
                "keyword",
                "page",
                "sort",
                "time_filter",
                "search_id",
                "search_session_id",
            ],
        )
        self.assertEqual(
            list(inspect.signature(xhs_pipeline.get_note_detail).parameters),
            ["note_id"],
        )
        self.assertEqual(
            list(inspect.signature(xhs_pipeline.get_comments).parameters),
            ["note_id", "max_pages"],
        )
        self.assertEqual(
            list(inspect.signature(xhs_pipeline.cached_user).parameters),
            ["user_id", "ttl"],
        )

    def test_search_notes_delegates_and_returns_legacy_shape(self):
        items, search_id, session_id = xhs_pipeline.search_notes(
            "coffee", page=2, search_id="search-1", search_session_id="session-1"
        )

        self.assertEqual(search_id, "search-2")
        self.assertEqual(session_id, "session-2")
        self.assertEqual(items[0]["note"]["id"], "post-1")
        self.assertEqual(items[0]["note"]["user"]["userid"], "account-1")
        operation, direction, cursor, call_key = self.client.calls[0]
        self.assertEqual(operation, "search_posts")
        self.assertEqual(direction, "coffee")
        self.assertEqual(
            json.loads(cursor),
            {"search_id": "search-1", "search_session_id": "session-1"},
        )
        self.assertTrue(call_key.startswith("legacy:fixture-run:search:"))

    def test_call_keys_are_stable_cursor_sensitive_and_run_scoped(self):
        xhs_pipeline.search_notes("coffee")
        first_key = self.client.calls[-1][3]
        xhs_pipeline.search_notes("coffee")
        self.assertEqual(self.client.calls[-1][3], first_key)

        xhs_pipeline.search_notes(
            "coffee",
            page=2,
            search_id="next-search",
            search_session_id="next-session",
        )
        self.assertNotEqual(self.client.calls[-1][3], first_key)

        another_run = FakeREDnoteClient(study_run_id="fixture-run-2")
        xhs_pipeline.configure_legacy_client(
            another_run, provider_io_capable=False
        )
        xhs_pipeline.search_notes("coffee")
        self.assertNotEqual(another_run.calls[-1][3], first_key)

        for invalid in (
            FakeREDnoteClient(study_run_id=""),
            FakeREDnoteClient(stage="screening"),
        ):
            with self.subTest(run=invalid.study_run_id, stage=invalid.stage):
                with self.assertRaises(ValueError):
                    xhs_pipeline.configure_legacy_client(
                        invalid, provider_io_capable=False
                    )

    def test_detail_comments_and_account_keep_legacy_containers(self):
        note, author = xhs_pipeline.get_note_detail("post-1")
        comments = xhs_pipeline.get_comments("post-1", max_pages=2)
        first_account = xhs_pipeline.cached_user("account-1")
        second_account = xhs_pipeline.cached_user("account-1")

        self.assertEqual(note["id"], "post-1")
        self.assertEqual(note["desc"], "A body")
        self.assertEqual(author["userid"], "account-1")
        self.assertEqual(author["nickname"], "detail-author")
        self.assertEqual([item["id"] for item in comments], ["comment-1", "comment-2"])
        self.assertEqual(comments[0]["user"]["userid"], "commenter-1")
        self.assertEqual(first_account["userid"], "account-1")
        self.assertEqual(first_account["fans"], 12)
        self.assertEqual(second_account, first_account)
        account_calls = [call for call in self.client.calls if call[0] == "fetch_account"]
        self.assertEqual(len(account_calls), 1)

    def test_missing_client_is_explicit_and_never_falls_back_to_network(self):
        xhs_pipeline.configure_legacy_client(None)
        with self.assertRaises(xhs_pipeline.LegacyClientNotConfigured):
            xhs_pipeline.search_notes("coffee")

    def test_crawl_requires_explicit_mode_and_does_not_persist(self):
        with self.assertRaises(xhs_pipeline.LegacyPathDisabled):
            xhs_pipeline.crawl(["coffee"])
        with self.assertRaises(xhs_pipeline.LegacyPathDisabled):
            xhs_pipeline.crawl(["coffee"], mode="production")

        self.assertEqual(xhs_pipeline.crawl([], mode="demo"), [])
        self.assertEqual(xhs_pipeline.crawl([], mode="legacy_import"), [])

    def test_provider_io_capability_is_fail_closed_for_nonempty_crawls(self):
        fixture_documents = xhs_pipeline.crawl(
            ["coffee"], n_notes=1, commenter_top=1, mode="demo"
        )
        self.assertEqual([doc["note_id"] for doc in fixture_documents], ["post-1"])

        provider_capable = FakeREDnoteClient(study_run_id="provider-run")
        xhs_pipeline.configure_legacy_client(
            provider_capable, provider_io_capable=True
        )
        with self.assertRaises(xhs_pipeline.LegacyPathDisabled):
            xhs_pipeline.crawl(["coffee"], n_notes=1, mode="demo")
        with self.assertRaises(xhs_pipeline.LegacyPathDisabled):
            xhs_pipeline.crawl(["coffee"], n_notes=1, mode="legacy_import")
        self.assertEqual(provider_capable.calls, [])

        xhs_pipeline.configure_legacy_client(
            provider_capable,
            provider_io_capable=True,
            allow_provider_io=True,
        )
        imported = xhs_pipeline.crawl(
            ["coffee"], n_notes=1, commenter_top=1, mode="legacy_import"
        )
        self.assertEqual([doc["note_id"] for doc in imported], ["post-1"])

    def test_cli_requires_mode_and_injected_client_without_building_one(self):
        with redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit):
                xhs_pipeline.main(["coffee"], client=self.client)

        xhs_pipeline.configure_legacy_client(None)
        with self.assertRaises(xhs_pipeline.LegacyClientNotConfigured):
            xhs_pipeline.main(["--mode", "demo", "coffee"])

        documents = xhs_pipeline.main(
            ["--mode", "demo", "--n-notes", "1", "coffee"],
            client=self.client,
            provider_io_capable=False,
        )
        self.assertEqual([doc["note_id"] for doc in documents], ["post-1"])

    def test_page_cursor_and_unrepresentable_filter_combinations_fail_closed(self):
        invalid_calls = (
            {"page": 0},
            {"page": 2},
            {"page": 1, "search_id": "search", "search_session_id": "session"},
            {"page": 2, "search_id": "search"},
            {"sort": "popular"},
            {"time_filter": "一周内"},
        )
        before = list(self.client.calls)
        for kwargs in invalid_calls:
            with self.subTest(kwargs=kwargs):
                with self.assertRaises(ValueError):
                    xhs_pipeline.search_notes("coffee", **kwargs)
        self.assertEqual(self.client.calls, before)


if __name__ == "__main__":
    unittest.main(verbosity=2)
