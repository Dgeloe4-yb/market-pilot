"""Contract tests for immutable, text-only REDnote provider DTOs."""

from __future__ import annotations

import json
import sys
from copy import deepcopy
from dataclasses import FrozenInstanceError, fields
from datetime import datetime, timezone
from pathlib import Path

from research.dto import (
    AccountDTO,
    CommentDTO,
    CommentPageDTO,
    PostDTO,
    ReplyDTO,
    SearchPageDTO,
    normalize_account,
    normalize_comment_page,
    normalize_post_detail,
    normalize_search_page,
)
from research.errors import ProviderError


FIXTURE_DIR = Path(__file__).parent / "tests" / "fixtures" / "rednote"
FIXED_NOW = "2026-07-22T10:30:00Z"


def load_fixture(name: str):
    return json.loads((FIXTURE_DIR / name).read_text(encoding="utf-8"))


class NonJsonValue:
    pass


def detail_with_media_value(field_name, value, *, video=False):
    payload = load_fixture("post_detail.json")
    note = payload["data"]["data"][0]["note_list"][0]
    media = note.setdefault("video", {"type": "video", "duration_ms": 12000}) if video else note["images_list"][0]
    media[field_name] = value
    return payload


def run_tests():
    results = []

    def check(name, actual, expected):
        passed = actual == expected
        results.append(passed)
        marker = "PASS" if passed else "FAIL"
        print(f"{marker}  {name}")
        if not passed:
            print(f"      expected: {expected!r}")
            print(f"      actual:   {actual!r}")

    search_payload = load_fixture("search_page.json")
    page = normalize_search_page(search_payload, FIXED_NOW)
    check("search page type", isinstance(page, SearchPageDTO), True)
    check("search platform", page.source_platform, "rednote")
    check("search page tuple", isinstance(page.posts, tuple), True)
    check("search post id", page.posts[0].source_post_id, "note-fixture-001")
    check("search post author", page.posts[0].author_account_id, "account-fixture-001")
    check("published normalized to UTC", page.posts[0].published_at, "2026-07-20T08:00:00Z")
    check("missing published allowed", page.posts[1].published_at, None)
    check("fetched normalized", page.posts[0].fetched_at, FIXED_NOW)
    check(
        "search cursor",
        page.cursor,
        '{"page":2,"search_id":"search-fixture-001","search_session_id":"session-fixture-001"}',
    )
    check("search has more", page.has_more, True)
    check("tags tuple", page.posts[0].tags, ("合成标签", "通勤观察"))
    check("image media type", page.posts[0].media_types, ("image",))
    check("video media type", page.posts[1].media_types, ("video",))
    check("image count", page.posts[0].media_count, 1)
    check("internal URL retained", page.posts[0].internal_url, "https://rednote.fixture.invalid/note/note-fixture-001")
    check("pre-unwrapped search equals full response", normalize_search_page(search_payload["data"], FIXED_NOW), page)

    app_v2_without_has_more = deepcopy(search_payload)
    del app_v2_without_has_more["data"]["has_more"]
    app_v2_without_has_more["data"]["data"]["items"] = [
        deepcopy(search_payload["data"]["data"]["items"][0]) for _ in range(20)
    ]
    inferred_full_page = normalize_search_page(app_v2_without_has_more, FIXED_NOW)
    check("App V2 full page infers has more", inferred_full_page.has_more, True)
    check(
        "App V2 inferred cursor carries next page",
        inferred_full_page.cursor,
        '{"page":2,"search_id":"search-fixture-001","search_session_id":"session-fixture-001"}',
    )

    app_v2_short_page = deepcopy(search_payload)
    del app_v2_short_page["data"]["has_more"]
    inferred_short_page = normalize_search_page(app_v2_short_page, FIXED_NOW)
    check("App V2 short page infers exhausted", inferred_short_page.has_more, False)
    check("App V2 exhausted page omits cursor", inferred_short_page.cursor, None)

    detail_payload = load_fixture("post_detail.json")
    post, author = normalize_post_detail(detail_payload, datetime(2026, 7, 22, 10, 30, tzinfo=timezone.utc))
    check("detail post type", isinstance(post, PostDTO), True)
    check("detail account type", isinstance(author, AccountDTO), True)
    check("detail account identity", author.source_account_id, "account-fixture-001")
    check("account nickname", author.nickname, "虚构用户甲")
    check("account bio", author.bio_text, "虚构简介：关注合成生活样本。")
    check("account location", author.ip_location, "虚构地区甲")
    check("account followers", author.follower_count, 17)
    check("account following", author.following_count, 9)
    check("account likes", author.likes_count, 31)
    check("epoch published normalized", post.published_at, "2026-07-20T08:00:00Z")
    check("detail image count", post.media_count, 2)
    check("MIME normalized lowercase", post.provider_media_meta["items"][0]["mime_type"], "image/jpeg")
    check(
        "pre-unwrapped detail equals full response",
        normalize_post_detail(detail_payload["data"], FIXED_NOW),
        (post, author),
    )

    comments_payload = load_fixture("comment_page.json")
    comments = normalize_comment_page(comments_payload, "note-fixture-001", "2026-07-22T18:30:00+08:00")
    check("comment page type", isinstance(comments, CommentPageDTO), True)
    check("comment page platform", comments.source_platform, "rednote")
    check("comment page post", comments.source_post_id, "note-fixture-001")
    check("comments tuple", isinstance(comments.comments, tuple), True)
    check("comment type", isinstance(comments.comments[0], CommentDTO), True)
    check("comment id", comments.comments[0].source_comment_id, "comment-fixture-001")
    check("comment author", comments.comments[0].source_account_id, "account-fixture-002")
    check(
        "comment author nickname",
        getattr(comments.comments[0], "author_nickname", None),
        "虚构用户乙",
    )
    check(
        "comment nickname not inserted into text",
        "虚构用户乙" in comments.comments[0].text,
        False,
    )
    check("comment published", comments.comments[0].published_at, "2026-07-21T09:15:00Z")
    check("comment fetched UTC", comments.comments[0].fetched_at, FIXED_NOW)
    check("replies tuple", isinstance(comments.comments[0].replies, tuple), True)
    check("reply type", isinstance(comments.comments[0].replies[0], ReplyDTO), True)
    check("reply id", comments.comments[0].replies[0].source_reply_id, "reply-fixture-001")
    check("reply parent", comments.comments[0].replies[0].source_comment_id, "comment-fixture-001")
    check("reply author", comments.comments[0].replies[0].source_account_id, "account-fixture-003")
    check(
        "reply author nickname",
        getattr(comments.comments[0].replies[0], "author_nickname", None),
        "虚构用户丙",
    )
    check(
        "reply nickname not inserted into text",
        "虚构用户丙" in comments.comments[0].replies[0].text,
        False,
    )
    check("reply published normalized", comments.comments[0].replies[0].published_at, "2026-07-21T09:20:00Z")
    check("comment missing published allowed", comments.comments[1].published_at, None)
    check(
        "comment cursor",
        comments.cursor,
        None,
    )
    check("comment has more", comments.has_more, False)
    check(
        "pre-unwrapped comments equal full response",
        normalize_comment_page(comments_payload["data"], "note-fixture-001", FIXED_NOW),
        comments,
    )

    comments_with_identity = deepcopy(comments_payload)
    raw_comment = comments_with_identity["data"]["data"]["comments"][0]
    raw_comment["ip_location"] = "fixture-comment-region"
    raw_reply = raw_comment["sub_comments"][0]
    raw_reply["user"]["ip_region"] = "fixture-reply-region"
    comments_with_identity = normalize_comment_page(
        comments_with_identity,
        "note-fixture-001",
        FIXED_NOW,
    )
    check(
        "comment author location retained for masking",
        getattr(comments_with_identity.comments[0], "author_ip_location", None),
        "fixture-comment-region",
    )
    check(
        "reply author location retained for masking",
        getattr(
            comments_with_identity.comments[0].replies[0],
            "author_ip_location",
            None,
        ),
        "fixture-reply-region",
    )

    numeric_comment_cursor = "1234567890123456789012345678"
    exhausted_comments_payload = deepcopy(comments_payload)
    exhausted_comments_payload["data"]["data"]["comments"] = []
    exhausted_comments_payload["data"]["data"]["has_more"] = False
    exhausted_comments_payload["data"]["data"]["cursor"] = numeric_comment_cursor
    exhausted_comments = normalize_comment_page(
        exhausted_comments_payload, "note-fixture-001", FIXED_NOW
    )
    check("exhausted comments ignore opaque cursor", exhausted_comments.cursor, None)

    continuing_comments_payload = deepcopy(exhausted_comments_payload)
    continuing_comments_payload["data"]["data"]["has_more"] = True
    continuing_comments = normalize_comment_page(
        continuing_comments_payload, "note-fixture-001", FIXED_NOW
    )
    check(
        "numeric opaque comment cursor remains a string",
        continuing_comments.cursor,
        '{"cursor":"1234567890123456789012345678"}',
    )

    account = normalize_account(load_fixture("account.json"), FIXED_NOW)
    check("account normalizer identity", account.source_account_id, "account-fixture-002")
    check("account normalizer counts", (account.follower_count, account.following_count, account.likes_count), (23, 11, 45))
    check(
        "pre-unwrapped account equals full response",
        normalize_account(load_fixture("account.json")["data"], FIXED_NOW),
        account,
    )

    post_fields = {field.name for field in fields(PostDTO)}
    all_fields = set().union(*(field.name for dto in (
        AccountDTO,
        PostDTO,
        CommentDTO,
        ReplyDTO,
        SearchPageDTO,
        CommentPageDTO,
    ) for field in fields(dto)))
    forbidden_fields = {
        "ocr_text",
        "transcript",
        "transcription",
        "subtitle",
        "caption_text",
        "image_content",
        "video_content",
        "audio_content",
        "media_url",
        "image_url",
        "video_url",
        "audio_url",
    }
    check("no forbidden media text or URL fields", all_fields.intersection(forbidden_fields), set())
    check("only post has internal URL", "internal_url" in post_fields, True)
    check("account has no internal URL", "internal_url" in {field.name for field in fields(AccountDTO)}, False)

    media_meta = post.provider_media_meta
    serialized_meta = json.dumps(media_meta, ensure_ascii=False)
    check("provider media metadata is plain dict", type(media_meta) is dict, True)
    check("provider media metadata JSON serializable", isinstance(serialized_meta, str), True)
    check("provider media metadata contains no URL", "http" in serialized_meta.lower(), False)
    check("provider media metadata contains no URL key", "url" in serialized_meta.lower(), False)
    dict.__setitem__(media_meta, "count", 999)
    check("provider media metadata immutable", post.provider_media_meta["count"], 2)
    dict.__setitem__(media_meta["items"][0], "width", 1)
    check("nested media metadata immutable", post.provider_media_meta["items"][0]["width"], 1200)

    original_width = post.provider_media_meta["items"][0]["width"]
    detail_payload["data"]["data"][0]["note_list"][0]["images_list"][0]["width"] = 1
    detail_payload["data"]["data"][0]["note_list"][0]["topics"][0]["name"] = "已修改"
    check("payload mutation does not alter metadata", post.provider_media_meta["items"][0]["width"], original_width)
    check("payload mutation does not alter tags", post.tags[0], "合成标签")
    try:
        post.title = "不可修改"
    except FrozenInstanceError:
        post_is_frozen = True
    else:
        post_is_frozen = False
    check("post dataclass frozen", post_is_frozen, True)

    try:
        PostDTO(
            source_platform="other",
            source_post_id="note-fixture-direct",
            author_account_id="account-fixture-direct",
            title="",
            body_text="",
            tags=(),
            published_at=None,
            fetched_at=FIXED_NOW,
            media_types=(),
            media_count=0,
            provider_media_meta={},
            internal_url=None,
        )
    except (TypeError, ValueError):
        strict_platform = True
    else:
        strict_platform = False
    check("source platform strict", strict_platform, True)

    ambiguous_search = deepcopy(search_payload["data"])
    ambiguous_search["data"]["search_id"] = "nested-payload-secret"
    ambiguous_search["data"]["search_session_id"] = "nested-session-secret"
    ambiguous_search["data"]["data"] = {"items": [], "has_more": False}

    invalid_search_missing_id = deepcopy(search_payload)
    del invalid_search_missing_id["data"]["data"]["items"][0]["note"]["id"]
    invalid_search_bad_items = deepcopy(search_payload)
    invalid_search_bad_items["data"]["data"]["items"] = "payload-secret"
    invalid_detail_missing_author = deepcopy(load_fixture("post_detail.json"))
    del invalid_detail_missing_author["data"]["data"][0]["user"]["userid"]
    invalid_comments_missing_id = deepcopy(load_fixture("comment_page.json"))
    del invalid_comments_missing_id["data"]["data"]["comments"][0]["id"]
    invalid_comments_has_more = deepcopy(load_fixture("comment_page.json"))
    invalid_comments_has_more["data"]["data"]["has_more"] = "payload-secret"
    invalid_account_missing_id = deepcopy(load_fixture("account.json"))
    del invalid_account_missing_id["data"]["data"]["user_id"]

    full_rate_limited = deepcopy(search_payload)
    full_rate_limited["code"] = 429
    full_bool_code = deepcopy(search_payload)
    full_bool_code["code"] = True
    full_missing_code = deepcopy(search_payload)
    del full_missing_code["code"]
    full_bad_code = deepcopy(search_payload)
    full_bad_code["code"] = "200-payload-secret"
    search_none_has_more = deepcopy(search_payload)
    search_none_has_more["data"]["has_more"] = None
    search_bad_has_more = deepcopy(search_payload)
    search_bad_has_more["data"]["has_more"] = "payload-secret"
    comments_missing_has_more = deepcopy(load_fixture("comment_page.json"))
    del comments_missing_has_more["data"]["data"]["has_more"]
    comments_none_has_more = deepcopy(load_fixture("comment_page.json"))
    comments_none_has_more["data"]["data"]["has_more"] = None

    invalid_cases = (
        ("full envelope provider error", normalize_search_page, full_rate_limited, (FIXED_NOW,)),
        ("full envelope bool code", normalize_search_page, full_bool_code, (FIXED_NOW,)),
        ("full envelope missing code", normalize_search_page, full_missing_code, (FIXED_NOW,)),
        ("full envelope bad code type", normalize_search_page, full_bad_code, (FIXED_NOW,)),
        ("ambiguous search envelope", normalize_search_page, ambiguous_search, (FIXED_NOW,)),
        ("search None has_more", normalize_search_page, search_none_has_more, (FIXED_NOW,)),
        ("search bad has_more", normalize_search_page, search_bad_has_more, (FIXED_NOW,)),
        ("search missing post id", normalize_search_page, invalid_search_missing_id, (FIXED_NOW,)),
        ("search bad items type", normalize_search_page, invalid_search_bad_items, (FIXED_NOW,)),
        ("detail missing author id", normalize_post_detail, invalid_detail_missing_author, (FIXED_NOW,)),
        ("comments missing comment id", normalize_comment_page, invalid_comments_missing_id, ("note-fixture-safe", FIXED_NOW)),
        ("comments bad has_more", normalize_comment_page, invalid_comments_has_more, ("note-fixture-safe", FIXED_NOW)),
        ("comments missing has_more", normalize_comment_page, comments_missing_has_more, ("note-fixture-safe", FIXED_NOW)),
        ("comments None has_more", normalize_comment_page, comments_none_has_more, ("note-fixture-safe", FIXED_NOW)),
        ("account missing id", normalize_account, invalid_account_missing_id, (FIXED_NOW,)),
        ("bad fetched_at", normalize_account, load_fixture("account.json"), ("payload-secret",)),
        ("media bool width", normalize_post_detail, detail_with_media_value("width", True), (FIXED_NOW,)),
        ("media negative height", normalize_post_detail, detail_with_media_value("height", -1), (FIXED_NOW,)),
        ("media long format", normalize_post_detail, detail_with_media_value("format", "payload-secret" * 20), (FIXED_NOW,)),
        ("media base64 format", normalize_post_detail, detail_with_media_value("format", "data:image/png;base64,payload-secret"), (FIXED_NOW,)),
        ("media bare base64 format", normalize_post_detail, detail_with_media_value("format", "R0lGODlhAQABAIAAAAAAAP///ywAAAAAAQABAAACAUwAOw=="), (FIXED_NOW,)),
        ("media whitespace format", normalize_post_detail, detail_with_media_value("format", "jp eg"), (FIXED_NOW,)),
        ("media slash format", normalize_post_detail, detail_with_media_value("format", "image/jpeg"), (FIXED_NOW,)),
        ("media MIME missing slash", normalize_post_detail, detail_with_media_value("mime_type", "imagejpeg"), (FIXED_NOW,)),
        ("media MIME multiple slash", normalize_post_detail, detail_with_media_value("mime_type", "image/svg/xml"), (FIXED_NOW,)),
        ("media MIME whitespace", normalize_post_detail, detail_with_media_value("mime_type", "image /jpeg"), (FIXED_NOW,)),
        ("media nested object", normalize_post_detail, detail_with_media_value("width", {"payload": "secret"}), (FIXED_NOW,)),
        ("media set value", normalize_post_detail, detail_with_media_value("width", {1, 2}), (FIXED_NOW,)),
        ("media frozenset value", normalize_post_detail, detail_with_media_value("width", frozenset({1, 2})), (FIXED_NOW,)),
        ("media bytes value", normalize_post_detail, detail_with_media_value("format", b"payload-secret"), (FIXED_NOW,)),
        ("media custom value", normalize_post_detail, detail_with_media_value("format", NonJsonValue()), (FIXED_NOW,)),
        ("media bool duration", normalize_post_detail, detail_with_media_value("duration_ms", True, video=True), (FIXED_NOW,)),
    )
    for name, normalizer, payload, args in invalid_cases:
        try:
            normalizer(payload, *args)
        except ProviderError as error:
            structured = error.code == "invalid_response" and error.retryable is False
            safe = "secret" not in str(error).lower() and "secret" not in json.dumps(vars(error)).lower()
        except Exception:
            structured = False
            safe = False
        else:
            structured = False
            safe = False
        check(f"{name} structured", structured, True)
        check(f"{name} sanitized", safe, True)

    fixture_text = "\n".join(path.read_text(encoding="utf-8") for path in sorted(FIXTURE_DIR.glob("*.json")))
    check("fixture URLs are non-routable", "fixture.invalid" in fixture_text, True)
    check("fixture contains no API key field", "api_key" in fixture_text.lower(), False)
    check("fixture contains no authorization field", "authorization" in fixture_text.lower(), False)

    print(f"\n{sum(results)}/{len(results)} passed")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(run_tests())
