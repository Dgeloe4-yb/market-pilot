"""Synchronous, persistent DeepSeek JSON client for research pipeline stages."""

from __future__ import annotations

import hashlib
import json
import math
import re
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from types import MappingProxyType
from typing import Any, Callable, Iterable, Iterator, Mapping

import httpx

import ds_key

from .errors import ContentUnavailableError, ProviderError
from .evidence import provider_request_hash
from .repository import ProviderBudgetExceeded


DEEPSEEK_URL = "https://api.deepseek.com/chat/completions"
RETRYABLE_PROVIDER_ERRORS = frozenset(
    {"timeout", "rate_limited", "provider_unavailable"}
)


def _required_text(value: Any, field_name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field_name} must be a non-empty string")
    return value.strip()


def _finite_number(value: Any, field_name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise TypeError(f"{field_name} must be a number")
    number = float(value)
    if not 0 <= number <= 2:
        raise ValueError(f"{field_name} must be between 0 and 2")
    return number


def _freeze_json(value: Any) -> Any:
    if isinstance(value, Mapping):
        return MappingProxyType({str(key): _freeze_json(nested) for key, nested in value.items()})
    if isinstance(value, (list, tuple)):
        return tuple(_freeze_json(nested) for nested in value)
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    raise TypeError("JSON schema contains a non-JSON value")


def _thaw_json(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {key: _thaw_json(nested) for key, nested in value.items()}
    if isinstance(value, tuple):
        return [_thaw_json(nested) for nested in value]
    return value


_SCHEMA_TYPES = frozenset(
    {"object", "array", "string", "integer", "number", "boolean", "null"}
)
_SCHEMA_KEYWORDS = frozenset(
    {
        "type",
        "required",
        "properties",
        "additionalProperties",
        "items",
        "enum",
        "pattern",
    }
)


def _validate_finite_json(value: Any, path: str) -> None:
    if isinstance(value, Mapping):
        for key, nested in value.items():
            if not isinstance(key, str):
                raise TypeError(f"{path} object keys must be strings")
            _validate_finite_json(nested, f"{path}.{key}")
        return
    if isinstance(value, (list, tuple)):
        for index, nested in enumerate(value):
            _validate_finite_json(nested, f"{path}[{index}]")
        return
    if isinstance(value, float) and not math.isfinite(value):
        raise ValueError(f"{path} must contain only finite numbers")
    if value is None or isinstance(value, (str, int, float, bool)):
        return
    raise TypeError(f"{path} contains a non-JSON value")


def _validate_schema_definition(schema: Any, path: str = "$") -> None:
    """Validate the deliberately small, dependency-free schema dialect."""

    if not isinstance(schema, Mapping):
        raise TypeError(f"{path} schema must be an object")
    if any(not isinstance(key, str) for key in schema):
        raise TypeError(f"{path} schema keys must be strings")
    unknown = set(schema) - _SCHEMA_KEYWORDS
    if unknown:
        raise ValueError(f"{path} contains unsupported schema keywords")

    schema_type = schema.get("type")
    if schema_type is not None and schema_type not in _SCHEMA_TYPES:
        raise ValueError(f"{path}.type is unsupported")

    object_keywords = {"required", "properties", "additionalProperties"}
    if set(schema) & object_keywords and schema_type != "object":
        raise ValueError(f"{path} object keywords require type=object")
    if "items" in schema and schema_type != "array":
        raise ValueError(f"{path}.items requires type=array")
    if "pattern" in schema:
        pattern = schema["pattern"]
        if schema_type != "string":
            raise ValueError(f"{path}.pattern requires type=string")
        if not isinstance(pattern, str) or not pattern:
            raise TypeError(f"{path}.pattern must be a non-empty string")
        try:
            re.compile(pattern)
        except re.error:
            raise ValueError(f"{path}.pattern must be a valid regex") from None

    if "required" in schema:
        required = schema["required"]
        if (
            not isinstance(required, (list, tuple))
            or any(not isinstance(item, str) or not item for item in required)
            or len(set(required)) != len(required)
        ):
            raise TypeError(f"{path}.required must be unique non-empty strings")
    if "properties" in schema:
        properties = schema["properties"]
        if not isinstance(properties, Mapping):
            raise TypeError(f"{path}.properties must be an object")
        for name, nested_schema in properties.items():
            if not isinstance(name, str):
                raise TypeError(f"{path}.properties keys must be strings")
            _validate_schema_definition(nested_schema, f"{path}.properties.{name}")
    if "additionalProperties" in schema and type(schema["additionalProperties"]) is not bool:
        raise TypeError(f"{path}.additionalProperties must be a boolean")
    if "items" in schema:
        _validate_schema_definition(schema["items"], f"{path}.items")
    if "enum" in schema:
        enum = schema["enum"]
        if not isinstance(enum, (list, tuple)) or not enum:
            raise ValueError(f"{path}.enum must be a non-empty array")
        identities = []
        for index, item in enumerate(enum):
            _validate_finite_json(item, f"{path}.enum[{index}]")
            identities.append(
                json.dumps(
                    item, ensure_ascii=False, sort_keys=True,
                    separators=(",", ":"), allow_nan=False,
                )
            )
        if len(set(identities)) != len(identities):
            raise ValueError(f"{path}.enum values must be unique")


def _schema_type_matches(value: Any, schema_type: str) -> bool:
    if schema_type == "object":
        return isinstance(value, dict)
    if schema_type == "array":
        return isinstance(value, list)
    if schema_type == "string":
        return isinstance(value, str)
    if schema_type == "integer":
        return type(value) is int
    if schema_type == "number":
        return type(value) in (int, float) and (
            type(value) is int or math.isfinite(value)
        )
    if schema_type == "boolean":
        return type(value) is bool
    return value is None


def _validate_schema_instance(value: Any, schema: Mapping[str, Any], path: str = "$") -> None:
    _validate_finite_json(value, path)
    schema_type = schema.get("type")
    if schema_type is not None and not _schema_type_matches(value, schema_type):
        raise ValueError(f"{path} does not match schema type {schema_type}")

    if "enum" in schema:
        identity = json.dumps(
            value, ensure_ascii=False, sort_keys=True,
            separators=(",", ":"), allow_nan=False,
        )
        enum_identities = {
            json.dumps(
                _thaw_json(item), ensure_ascii=False, sort_keys=True,
                separators=(",", ":"), allow_nan=False,
            )
            for item in schema["enum"]
        }
        if identity not in enum_identities:
            raise ValueError(f"{path} is not an allowed enum value")

    if schema_type == "string" and "pattern" in schema:
        if re.search(schema["pattern"], value) is None:
            raise ValueError(f"{path} does not match schema pattern")

    if schema_type == "object":
        for name in schema.get("required", ()):
            if name not in value:
                raise ValueError(f"{path} is missing a required property")
        properties = schema.get("properties", {})
        for name, nested_schema in properties.items():
            if name in value:
                _validate_schema_instance(value[name], nested_schema, f"{path}.{name}")
        if schema.get("additionalProperties", True) is False:
            if set(value) - set(properties):
                raise ValueError(f"{path} contains an additional property")
    elif schema_type == "array" and "items" in schema:
        for index, item in enumerate(value):
            _validate_schema_instance(item, schema["items"], f"{path}[{index}]")


def _reject_json_constant(value: str) -> None:
    raise ValueError(f"non-finite JSON constant {value!r} is forbidden")


@dataclass(frozen=True)
class ModelRequest:
    call_key: str
    operation: str
    messages: tuple[Mapping[str, str], ...]
    max_tokens: int
    temperature: float
    json_schema: Mapping[str, Any] | None = None
    defer_json_validation: bool = False

    def __post_init__(self) -> None:
        object.__setattr__(self, "call_key", _required_text(self.call_key, "call_key"))
        object.__setattr__(self, "operation", _required_text(self.operation, "operation"))
        if not isinstance(self.messages, tuple) or not self.messages:
            raise TypeError("messages must be a non-empty tuple")
        frozen_messages = []
        for message in self.messages:
            if not isinstance(message, Mapping) or set(message) != {"role", "content"}:
                raise TypeError("each message must contain exactly role and content")
            role = _required_text(message["role"], "message role")
            content = message["content"]
            if not isinstance(content, str):
                raise TypeError("message content must be a string")
            frozen_messages.append(MappingProxyType({"role": role, "content": content}))
        object.__setattr__(self, "messages", tuple(frozen_messages))
        if type(self.max_tokens) is not int or self.max_tokens <= 0:
            raise ValueError("max_tokens must be a positive integer")
        object.__setattr__(
            self, "temperature", _finite_number(self.temperature, "temperature")
        )
        if self.json_schema is not None:
            if not isinstance(self.json_schema, Mapping):
                raise TypeError("json_schema must be an object")
            _validate_schema_definition(self.json_schema)
            frozen_schema = _freeze_json(self.json_schema)
            json.dumps(_thaw_json(frozen_schema), allow_nan=False)
            object.__setattr__(self, "json_schema", frozen_schema)
        if type(self.defer_json_validation) is not bool:
            raise TypeError("defer_json_validation must be a boolean")


@dataclass(frozen=True)
class ModelResult:
    data: Any
    input_tokens: int
    output_tokens: int
    provider_call_id: str


def _as_provider_error(error: Exception) -> ProviderError:
    if isinstance(error, ProviderError):
        return error
    if isinstance(error, ContentUnavailableError):
        return ProviderError("content_unavailable", False, "content_unavailable")
    return ProviderError.from_exception(error)


def _retry_after_seconds(response: httpx.Response, now: Any = None) -> int | None:
    value = response.headers.get("Retry-After")
    if value is None:
        return None
    value = value.strip()
    if value.isdecimal():
        return min(int(value), 600)
    try:
        retry_at = parsedate_to_datetime(value)
        current = now() if callable(now) else now
        if current is None:
            current = datetime.now(timezone.utc)
        elif isinstance(current, str):
            current = datetime.fromisoformat(current.replace("Z", "+00:00"))
        if retry_at.tzinfo is None or current.tzinfo is None:
            return None
        seconds = max(
            0,
            int(
                (
                    retry_at.astimezone(timezone.utc)
                    - current.astimezone(timezone.utc)
                ).total_seconds()
            ),
        )
        return min(seconds, 600)
    except (TypeError, ValueError, OverflowError):
        return None


def _response_error(
    response: httpx.Response, now: Any = None
) -> ProviderError | None:
    status = response.status_code
    if status in (404, 410):
        return ProviderError(
            "content_unavailable",
            False,
            "content_unavailable",
            http_status_code=status,
        )
    if status == 408:
        return ProviderError(
            "timeout",
            True,
            "timeout",
            http_status_code=status,
        )
    if status == 429:
        return ProviderError(
            "rate_limited",
            True,
            "rate_limited",
            http_status_code=status,
            retry_after_seconds=_retry_after_seconds(response, now),
        )
    if status in (401, 403):
        return ProviderError(
            "authentication_failed",
            False,
            "authentication_failed",
            http_status_code=status,
        )
    if status == 402:
        return ProviderError(
            "payment_or_quota_exhausted",
            False,
            "payment_or_quota_exhausted",
            http_status_code=status,
        )
    if status in (400, 422):
        return ProviderError(
            "invalid_response",
            False,
            "invalid_response",
            safe_subtype="http_4xx_content",
            http_status_code=status,
        )
    if 500 <= status <= 599:
        return ProviderError(
            "provider_unavailable",
            True,
            "provider_unavailable",
            safe_subtype="http_5xx",
            http_status_code=status,
        )
    if not 200 <= status <= 299:
        return ProviderError(
            "invalid_response",
            False,
            "invalid_response",
            safe_subtype="http_4xx_content",
            http_status_code=status,
        )
    return None


def _plus_days(value: Any, days: int) -> str:
    if isinstance(value, datetime):
        parsed = value
    elif isinstance(value, str):
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    else:
        raise ValueError("clock must return an aware datetime or ISO string")
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError("clock must include a timezone")
    return (parsed.astimezone(timezone.utc) + timedelta(days=days)).isoformat().replace(
        "+00:00", "Z"
    )


def _retry_cycle_from_call_key(call_key: str) -> int | None:
    matched = re.search(r":cycle:(\d+):v3$", call_key)
    return int(matched.group(1)) if matched is not None else None


def _safe_work_unit_hash(call_key: str) -> str:
    return hashlib.sha256(call_key.encode("utf-8")).hexdigest()


def _conservative_input_token_reservation(body: Mapping[str, Any]) -> int:
    """Reserve more than the UTF-8 byte ceiling plus protocol overhead."""

    serialized = json.dumps(
        body,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")
    return len(serialized) + 512


class _ProviderClientBase:
    """Shared retry/persistence loop; subclasses own HTTP shape and parsing."""

    def __init__(
        self,
        *,
        repository,
        config,
        study_run_id: str,
        stage: str,
        http_client: httpx.Client,
        api_key: str,
        provider: str,
        max_concurrency: int,
        timeout_seconds: int,
        max_retries: int,
        now: Callable[[], Any],
    ) -> None:
        self.repository = repository
        self.config = config
        self.study_run_id = _required_text(study_run_id, "study_run_id")
        self.stage = _required_text(stage, "stage")
        self.http_client = http_client
        self.api_key = _required_text(api_key, "api_key")
        self.provider = provider
        self.timeout_seconds = timeout_seconds
        self.max_retries = max_retries
        self.now = now
        self._semaphore = threading.BoundedSemaphore(max_concurrency)

    def _execute(
        self,
        *,
        operation: str,
        call_key: str,
        safe_request: dict[str, Any],
        send: Callable[[], httpx.Response],
        parse: Callable[[Any, str, str], Any],
        success_usage: Callable[[Any], tuple[int, int, int]],
        failure_request_units: int,
        failure_usage: Callable[[Any], tuple[int, int] | None] | None = None,
        reserved_input_tokens: int = 0,
        reserved_output_tokens: int = 0,
    ) -> Any:
        call_key = _required_text(call_key, "call_key")
        request_hash = provider_request_hash(safe_request)
        with self._semaphore:
            try:
                completed = self.repository.get_completed_provider_result(
                    self.study_run_id,
                    call_key,
                    self.stage,
                    self.provider,
                    operation,
                    safe_request,
                    now=self.now(),
                )
            except ContentUnavailableError as error:
                raise _as_provider_error(error) from None
            if completed is not None:
                return parse(
                    completed["raw_response"],
                    completed["fetched_at"],
                    completed["provider_call_id"],
                )

            attempt_limit = (
                1
                if self.config.schema_version >= 3 and self.stage == "collecting"
                else self.max_retries + 1
            )
            final_error = None
            for attempt_no in range(1, attempt_limit + 1):
                if self.repository.is_cancel_requested(self.study_run_id):
                    raise ProviderError("cancelled", False, "cancelled")
                started_at = self.now()
                try:
                    reservation = self.repository.reserve_provider_attempt(
                        self.study_run_id,
                        call_key,
                        self.stage,
                        self.provider,
                        operation,
                        request_hash,
                        attempt_no,
                        started_at,
                        budget_config=self.config,
                        reserved_input_tokens=reserved_input_tokens,
                        reserved_output_tokens=reserved_output_tokens,
                    )
                except ProviderBudgetExceeded:
                    raise ProviderError(
                        "hard_budget_exhausted",
                        False,
                        "hard_budget_exhausted",
                    ) from None
                if not reservation["should_execute"]:
                    retry_completed = self.repository.get_completed_provider_result(
                        self.study_run_id,
                        call_key,
                        self.stage,
                        self.provider,
                        operation,
                        safe_request,
                        now=self.now(),
                    )
                    if retry_completed is not None:
                        return parse(
                            retry_completed["raw_response"],
                            retry_completed["fetched_at"],
                            retry_completed["provider_call_id"],
                        )
                    persisted_error = reservation.get("error_code")
                    if persisted_error in {
                        "timeout", "rate_limited", "provider_unavailable",
                        "authentication_failed", "payment_or_quota_exhausted",
                        "hard_budget_exhausted", "invalid_response",
                        "content_unavailable", "cancelled",
                    }:
                        raise ProviderError(
                            persisted_error,
                            persisted_error in RETRYABLE_PROVIDER_ERRORS,
                            persisted_error,
                        )
                    if (
                        persisted_error in {"unknown", "orphaned_reservation"}
                        or reservation.get("reconciliation_status")
                        == "orphaned_reservation"
                    ):
                        raise ProviderError(
                            "provider_unavailable",
                            True,
                            "provider_unavailable",
                            safe_subtype="legacy_unknown",
                        )
                    raise RuntimeError("provider reservation has no safe error")

                reserved_attempt_no = reservation["attempt_no"]

                raw_response = None
                parsed = None
                completed_at = None
                try:
                    response = send()
                    response_error = _response_error(response, now=self.now)
                    if response_error is not None:
                        raise response_error
                    raw_response = response.json()
                    try:
                        json.dumps(raw_response, allow_nan=False)
                    except (TypeError, ValueError):
                        raise ProviderError(
                            "invalid_response", False, "invalid_response"
                        ) from None
                    completed_at = self.now()
                    parsed = parse(raw_response, completed_at, reservation["id"])
                except Exception as error:
                    provider_error = _as_provider_error(error)
                    if completed_at is None:
                        completed_at = self.now()
                    failed_input_tokens = None
                    failed_output_tokens = None
                    if raw_response is not None and failure_usage is not None:
                        failed_usage = failure_usage(raw_response)
                        if failed_usage is not None:
                            failed_input_tokens, failed_output_tokens = failed_usage
                    self.repository.record_provider_attempt(
                        self.study_run_id,
                        call_key,
                        self.stage,
                        self.provider,
                        operation,
                        request_hash,
                        reserved_attempt_no,
                        "technical_failure",
                        started_at,
                        completed_at,
                        now=completed_at,
                        request_units=failure_request_units,
                        input_tokens=failed_input_tokens,
                        output_tokens=failed_output_tokens,
                        error_code=provider_error.code,
                        failure_scope=provider_error.scope,
                        safe_failure_subtype=provider_error.safe_subtype,
                        http_status_code=provider_error.http_status_code,
                        retry_cycle=_retry_cycle_from_call_key(call_key),
                        work_unit_hash=_safe_work_unit_hash(call_key),
                    )
                    final_error = provider_error
                    if (
                        not provider_error.retryable
                        or reserved_attempt_no >= attempt_limit
                    ):
                        raise provider_error from None
                    continue

                request_units, input_tokens, output_tokens = success_usage(parsed)
                self.repository.record_provider_success_with_cache(
                    self.study_run_id,
                    call_key,
                    self.stage,
                    self.provider,
                    operation,
                    safe_request,
                    request_hash,
                    raw_response,
                    reserved_attempt_no,
                    started_at,
                    completed_at,
                    _plus_days(completed_at, self.config.retention.raw_response_days),
                    now=completed_at,
                    request_units=request_units,
                    input_tokens=input_tokens,
                    output_tokens=output_tokens,
                )
                return parsed
            if final_error is None:
                raise RuntimeError("provider execution produced no result")
            raise final_error


class ModelClient(_ProviderClientBase):
    """DeepSeek JSON client with per-attempt usage and durable replay."""

    def __init__(
        self,
        *,
        repository,
        config,
        study_run_id: str,
        stage: str,
        http_client: httpx.Client | None = None,
        api_key: str | None = None,
        model: str = "deepseek-v4-flash",
        now: Callable[[], Any] | None = None,
        operation_limits: Mapping[str, int] | None = None,
    ) -> None:
        resolved_key = api_key if api_key is not None else ds_key.load_ds_key()
        self.model = _required_text(model, "model")
        if operation_limits is None:
            self.operation_limits = None
        else:
            if not isinstance(operation_limits, Mapping) or not operation_limits:
                raise TypeError("operation_limits must be a non-empty mapping")
            normalized_limits = {}
            for operation, max_tokens in operation_limits.items():
                normalized_operation = _required_text(operation, "operation limit")
                if type(max_tokens) is not int or max_tokens <= 0:
                    raise ValueError("operation max_tokens must be a positive integer")
                normalized_limits[normalized_operation] = max_tokens
            self.operation_limits = MappingProxyType(normalized_limits)
        super().__init__(
            repository=repository,
            config=config,
            study_run_id=study_run_id,
            stage=stage,
            http_client=http_client or httpx.Client(),
            api_key=resolved_key,
            provider="deepseek",
            max_concurrency=config.model.max_concurrency,
            timeout_seconds=config.model.timeout_seconds,
            max_retries=config.model.max_retries,
            now=now or (lambda: datetime.now(timezone.utc)),
        )

    def assert_frozen_plan(self, query: str, output_locale: str) -> None:
        """Fail before HTTP unless inputs match this live run's frozen plan."""

        plan = self.repository.get_claimed_run_plan(
            self.study_run_id,
            self.stage,
            self.now(),
        )
        if (
            plan.get("research_question") != query
            or plan.get("output_locale") != output_locale
            or plan.get("config_version") != self.config.config_version
        ):
            raise ValueError(
                "query planner input differs from the frozen run plan"
            )

    def generate_json_many(
        self, keyed_requests: Iterable[tuple[str, ModelRequest]]
    ) -> Iterator[tuple[str, ModelResult | Exception]]:
        """Yield each keyed result as it completes without aborting peer calls."""

        if isinstance(keyed_requests, (str, bytes, Mapping)):
            raise TypeError("keyed_requests must be an iterable of key/request pairs")
        items = tuple(keyed_requests)
        validated = []
        seen = set()
        for item in items:
            if not isinstance(item, tuple) or len(item) != 2:
                raise TypeError("each batch item must be a key/request pair")
            key, request = item
            key = _required_text(key, "batch key")
            if key in seen:
                raise ValueError("batch keys must be unique")
            if not isinstance(request, ModelRequest):
                raise TypeError("batch requests must be ModelRequest values")
            seen.add(key)
            validated.append((key, request))

        max_workers = int(self.config.model.max_concurrency)
        executor = ThreadPoolExecutor(max_workers=max_workers)
        pending_requests = iter(validated)
        futures = {}

        def submit_next():
            try:
                key, request = next(pending_requests)
            except StopIteration:
                return False
            futures[executor.submit(self.generate_json, request)] = key
            return True

        try:
            for _ in range(max_workers):
                if not submit_next():
                    break
            while futures:
                future = next(as_completed(tuple(futures)))
                key = futures.pop(future)
                try:
                    result = future.result()
                except Exception as error:
                    result = error
                yield key, result
                submit_next()
        except BaseException:
            for future in futures:
                future.cancel()
            executor.shutdown(wait=True, cancel_futures=True)
            raise
        else:
            executor.shutdown(wait=True)

    def generate_json(self, request: ModelRequest) -> ModelResult:
        if not isinstance(request, ModelRequest):
            raise TypeError("request must be a ModelRequest")
        if self.operation_limits is not None:
            approved_max_tokens = self.operation_limits.get(request.operation)
            if approved_max_tokens is None:
                raise ValueError("model operation is outside the approved scope")
            if request.max_tokens != approved_max_tokens:
                raise ValueError("model operation max_tokens differs from approved scope")
        safe_request: dict[str, Any] = {
            "max_tokens": request.max_tokens,
            "messages": [dict(message) for message in request.messages],
            "model": self.model,
            "temperature": request.temperature,
            "thinking": {"type": "disabled"},
        }
        if request.json_schema is not None:
            safe_request["json_schema"] = _thaw_json(request.json_schema)

        body = dict(safe_request)
        schema_guidance = body.pop("json_schema", None)
        if schema_guidance is not None:
            canonical_schema = json.dumps(
                schema_guidance,
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
                allow_nan=False,
            )
            messages = [dict(message) for message in body["messages"]]
            messages[0]["content"] = (
                f"{messages[0]['content']}\n\n"
                "Return only JSON conforming exactly to this JSON Schema. "
                "Do not add properties forbidden by the schema:\n"
                f"{canonical_schema}"
            )
            body["messages"] = messages
        body["response_format"] = {"type": "json_object"}

        def send() -> httpx.Response:
            return self.http_client.post(
                DEEPSEEK_URL,
                headers={
                    "Authorization": f"Bearer {self.api_key}",
                    "Content-Type": "application/json",
                },
                json=body,
                timeout=self.timeout_seconds,
            )

        def parse(raw_response: Any, _fetched_at: str, provider_call_id: str) -> ModelResult:
            try:
                choices = raw_response["choices"]
                content = choices[0]["message"]["content"]
                usage = raw_response["usage"]
                input_tokens = usage["prompt_tokens"]
                output_tokens = usage["completion_tokens"]
                if (
                    not isinstance(choices, list)
                    or not choices
                    or not isinstance(content, str)
                    or type(input_tokens) is not int
                    or input_tokens < 0
                    or type(output_tokens) is not int
                    or output_tokens < 0
                ):
                    raise ValueError("invalid model response fields")
            except Exception:
                raise ProviderError(
                    "invalid_response", False, "invalid_response"
                ) from None
            try:
                data = json.loads(content, parse_constant=_reject_json_constant)
            except (TypeError, ValueError):
                if not request.defer_json_validation:
                    raise ProviderError(
                        "invalid_response", False, "invalid_response"
                    ) from None
                data = None
            if not request.defer_json_validation:
                try:
                    if request.json_schema is not None:
                        _validate_schema_instance(data, request.json_schema)
                    elif not isinstance(data, dict):
                        raise ValueError("model JSON result must be an object")
                except (TypeError, ValueError):
                    raise ProviderError(
                        "invalid_response", False, "invalid_response"
                    ) from None
            return ModelResult(data, input_tokens, output_tokens, provider_call_id)

        def failure_usage(raw_response: Any) -> tuple[int, int] | None:
            try:
                usage = raw_response["usage"]
                input_tokens = usage["prompt_tokens"]
                output_tokens = usage["completion_tokens"]
            except (KeyError, TypeError):
                return None
            if (
                type(input_tokens) is not int
                or input_tokens < 0
                or type(output_tokens) is not int
                or output_tokens < 0
            ):
                return None
            return input_tokens, output_tokens

        return self._execute(
            operation=request.operation,
            call_key=request.call_key,
            safe_request=safe_request,
            send=send,
            parse=parse,
            success_usage=lambda result: (
                0,
                result.input_tokens,
                result.output_tokens,
            ),
            failure_request_units=0,
            failure_usage=failure_usage,
            reserved_input_tokens=_conservative_input_token_reservation(body),
            reserved_output_tokens=request.max_tokens,
        )
