"""Contract tests for structured provider errors and pipeline step results."""

import asyncio
import json
import sys

import httpx

from research.errors import ContentUnavailableError, ProviderError
from research.pipeline import StepContext, StepFailure, StepResult, validate_step_result
from research.state import InvalidTransition


class HttpStatusError(Exception):
    def __init__(self, status_code, headers=None, body=None):
        self.status_code = status_code
        self.headers = headers or {}
        self.body = body
        super().__init__(f"HTTP {status_code}")


class UnknownProviderFailure(Exception):
    pass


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

    def provider_error(error):
        return ProviderError.from_exception(error)

    cases = (
        ("timeout", TimeoutError("network stalled"), "timeout", True),
        ("rate limited", HttpStatusError(429), "rate_limited", True),
        ("authentication", HttpStatusError(401), "authentication_failed", False),
        ("quota", HttpStatusError(402), "payment_or_quota_exhausted", False),
        ("provider unavailable", HttpStatusError(503), "provider_unavailable", True),
        ("bad JSON", json.JSONDecodeError("bad response", "{", 1), "invalid_response", False),
        ("content unavailable", ContentUnavailableError("removed"), "content_unavailable", False),
        ("cancelled", asyncio.CancelledError(), "cancelled", False),
        ("unknown", UnknownProviderFailure("details withheld"), "unknown", False),
    )
    for name, failure, code, retryable in cases:
        error = provider_error(failure)
        check(f"{name} code", error.code, code)
        check(f"{name} retryable", error.retryable, retryable)
        check(f"{name} public code", error.public_code, code)

    request = httpx.Request(
        "GET",
        "https://provider.example.test/resource?token=request-secret",
        headers={"Authorization": "Bearer authorization-secret", "X-API-Key": "api-key-secret"},
    )
    httpx_cases = (
        ("httpx 408", httpx.HTTPStatusError(
            "response-secret", request=request, response=httpx.Response(408, request=request, content=b"body-secret")
        ), "timeout", True),
        ("httpx 429", httpx.HTTPStatusError(
            "response-secret", request=request, response=httpx.Response(429, request=request, content=b"body-secret")
        ), "rate_limited", True),
        ("httpx 401", httpx.HTTPStatusError(
            "response-secret", request=request, response=httpx.Response(401, request=request, content=b"body-secret")
        ), "authentication_failed", False),
        ("httpx 402", httpx.HTTPStatusError(
            "response-secret", request=request, response=httpx.Response(402, request=request, content=b"body-secret")
        ), "payment_or_quota_exhausted", False),
        ("httpx 5xx", httpx.HTTPStatusError(
            "response-secret", request=request, response=httpx.Response(503, request=request, content=b"body-secret")
        ), "provider_unavailable", True),
        ("httpx timeout", httpx.TimeoutException("transport-secret", request=request), "timeout", True),
        ("httpx connect", httpx.ConnectError("transport-secret", request=request), "provider_unavailable", True),
    )
    for name, failure, code, retryable in httpx_cases:
        error = provider_error(failure)
        check(f"{name} code", error.code, code)
        check(f"{name} retryable", error.retryable, retryable)
        check(f"{name} public code", error.public_code, code)
        safe_error = str(error)
        check(f"{name} string excludes provider secrets", any(
            secret in safe_error.lower()
            for secret in ("secret", "authorization", "api-key", "request", "body")
        ), False)

    secret = "Bearer api-key-secret"
    error = provider_error(
        HttpStatusError(
            401,
            headers={"Authorization": secret, "X-API-Key": "secondary-secret"},
            body={"request": "request-secret", "response": "response-secret"},
        )
    )
    error_text = str(error)
    error_payload = vars(error)
    check("error string is structured", error_text, "ProviderError(code=authentication_failed, public_code=authentication_failed)")
    check("error string excludes authorization", "secret" in error_text.lower(), False)
    check("error object excludes headers", "headers" in error_payload, False)
    check("error object excludes body", "body" in error_payload, False)
    check("error serialization excludes secret", "secret" in json.dumps(error_payload, default=str).lower(), False)

    injected = ProviderError("unknown", False, "public-code-secret")
    check("direct public code is normalized", injected.public_code, "unknown")
    check("direct public code does not leak", "secret" in str(injected), False)

    context = StepContext(
        run={"status": "collecting", "id": "run-1"},
        plan={"query": "test"},
        config=object(),
        repo=object(),
        worker_id="worker-1",
    )
    check("context retains run", context.run["id"], "run-1")
    result = StepResult({"cursor": "c1"}, "screening")
    check("valid next status", validate_step_result(context, result).next_status, "screening")
    try:
        validate_step_result(context, StepResult({}, "report_ready"))
    except InvalidTransition:
        invalid_transition = True
    else:
        invalid_transition = False
    check("skipped state rejected", invalid_transition, True)
    try:
        validate_step_result(context, StepResult({}, "paused"))
    except InvalidTransition:
        paused_rejected = True
    else:
        paused_rejected = False
    check("paused status rejected", paused_rejected, True)

    original_checkpoint = {
        "schema_version": 1,
        "panel_snapshot_id": "panel-empty",
        "target_size": 200,
        "actual_size": 0,
        "config_version": "cfg-v1",
    }
    domain_failure = StepFailure("no_valid_persona", original_checkpoint)
    original_checkpoint["actual_size"] = 99
    check("step failure retains stable public code", domain_failure.public_code, "no_valid_persona")
    check(
        "step failure freezes a canonical checkpoint copy",
        domain_failure.checkpoint,
        {
            "schema_version": 1,
            "panel_snapshot_id": "panel-empty",
            "target_size": 200,
            "actual_size": 0,
            "config_version": "cfg-v1",
        },
    )
    no_success_checkpoint = {
        "schema_version": 1,
        "panel_snapshot_id": "panel-five",
        "total_count": 2,
        "success_count": 0,
        "technical_failure_count": 2,
        "pending_count": 0,
        "successful_response_ids": [],
        "failed_response_ids": ["response-1", "response-2"],
    }
    check(
        "no-success domain failure accepts the exact response checkpoint",
        StepFailure("no_successful_response", no_success_checkpoint).checkpoint,
        no_success_checkpoint,
    )
    collection_failure_checkpoint = {
        "schema_version": 2,
        "query_plan": {"research_question": "fixture question"},
        "collection_checkpoint": {
            "schema_version": 3,
            "stop_reason": "technical_failure",
        },
    }
    try:
        accepted_collection_failure = StepFailure(
            "collection_technical_failure",
            collection_failure_checkpoint,
        ).checkpoint
    except (TypeError, ValueError):
        accepted_collection_failure = None
    check(
        "collection technical failure accepts the exact v3 envelope",
        accepted_collection_failure,
        collection_failure_checkpoint,
    )
    panel_boundary_checkpoint = {
        "schema_version": 1,
        "source_step": "screening",
    }
    for boundary_code in (
        "panel_configuration_mismatch",
        "required_persona_unavailable",
    ):
        try:
            accepted_boundary = StepFailure(
                boundary_code,
                panel_boundary_checkpoint,
            ).checkpoint
        except (TypeError, ValueError):
            accepted_boundary = None
        check(
            f"{boundary_code} accepts the exact screening boundary",
            accepted_boundary,
            panel_boundary_checkpoint,
        )
    invalid_step_failures = (
        ("", original_checkpoint),
        ("unknown", original_checkpoint),
        ("No Valid Persona", original_checkpoint),
        ("a" * 65, original_checkpoint),
        ("no_valid_persona", []),
        ("no_valid_persona", {**domain_failure.checkpoint, "extra": True}),
        ("no_valid_persona", {**domain_failure.checkpoint, "target_size": True}),
        ("no_valid_persona", {**domain_failure.checkpoint, "actual_size": 1}),
        ("no_valid_persona", {**domain_failure.checkpoint, "config_version": ""}),
        ("no_valid_persona", {**domain_failure.checkpoint, "value": float("nan")}),
        ("no_successful_response", {**no_success_checkpoint, "success_count": 1}),
        ("no_successful_response", {**no_success_checkpoint, "pending_count": 1}),
        ("no_successful_response", {**no_success_checkpoint, "total_count": 3}),
        (
            "no_successful_response",
            {**no_success_checkpoint, "failed_response_ids": ["response-1", "response-1"]},
        ),
        ("no_successful_response", {**no_success_checkpoint, "extra": True}),
        (
            "collection_technical_failure",
            {**collection_failure_checkpoint, "extra": True},
        ),
        (
            "collection_technical_failure",
            {**collection_failure_checkpoint, "schema_version": 1},
        ),
        (
            "collection_technical_failure",
            {**collection_failure_checkpoint, "query_plan": []},
        ),
        (
            "collection_technical_failure",
            {
                **collection_failure_checkpoint,
                "collection_checkpoint": {
                    "schema_version": 2,
                    "stop_reason": "technical_failure",
                },
            },
        ),
        (
            "collection_technical_failure",
            {
                **collection_failure_checkpoint,
                "collection_checkpoint": {
                    "schema_version": 3,
                    "stop_reason": "sources_exhausted",
                },
            },
        ),
        (
            "panel_configuration_mismatch",
            {**panel_boundary_checkpoint, "extra": True},
        ),
        (
            "required_persona_unavailable",
            {**panel_boundary_checkpoint, "source_step": "collecting"},
        ),
    )
    rejected = 0
    for public_code, checkpoint in invalid_step_failures:
        try:
            StepFailure(public_code, checkpoint)
        except (TypeError, ValueError):
            rejected += 1
    check("step failure rejects unstable fields", rejected, len(invalid_step_failures))

    print(f"\n{sum(results)}/{len(results)} passed")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(run_tests())
