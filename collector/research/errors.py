"""Safe, structured provider failures for the research pipeline."""

from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass
from typing import Literal

try:
    import httpx
except ImportError:  # pragma: no cover - keeps the domain contract importable without a client installed.
    httpx = None


ProviderErrorCode = Literal[
    "timeout",
    "rate_limited",
    "authentication_failed",
    "payment_or_quota_exhausted",
    "hard_budget_exhausted",
    "provider_unavailable",
    "invalid_response",
    "content_unavailable",
    "cancelled",
]

ProviderFailureScope = Literal[
    "content_failure",
    "transient_failure",
    "global_external_failure",
]

_FAILURE_CLASSIFICATION: dict[
    ProviderErrorCode, tuple[ProviderFailureScope | None, str]
] = {
    "timeout": ("transient_failure", "timeout"),
    "rate_limited": ("transient_failure", "rate_limited"),
    "authentication_failed": (
        "global_external_failure",
        "authentication_failed",
    ),
    "payment_or_quota_exhausted": (
        "global_external_failure",
        "payment_or_quota_exhausted",
    ),
    "hard_budget_exhausted": (
        "global_external_failure",
        "hard_budget_exhausted",
    ),
    "provider_unavailable": ("transient_failure", "provider_unavailable"),
    "invalid_response": ("content_failure", "invalid_response"),
    "content_unavailable": ("content_failure", "content_unavailable"),
    "cancelled": (None, "cancelled"),
}

_SAFE_FAILURE_SUBTYPES = frozenset(
    {subtype for _scope, subtype in _FAILURE_CLASSIFICATION.values()}
    | {
        "connect_failure",
        "http_4xx_content",
        "http_5xx",
        "legacy_unknown",
        "remote_protocol",
        "transport_other",
        "transport_read",
        "transport_write",
    }
)


class ContentUnavailableError(RuntimeError):
    """Raised when a provider confirms that requested content is unavailable."""


@dataclass(frozen=True)
class ProviderError(Exception):
    """Provider failure metadata that intentionally excludes provider payloads."""

    code: ProviderErrorCode
    retryable: bool
    public_code: str
    scope: ProviderFailureScope | None = None
    safe_subtype: str | None = None
    http_status_code: int | None = None
    retry_after_seconds: int | None = None

    def __post_init__(self) -> None:
        if self.code not in _PROVIDER_ERROR_CODES:
            raise ValueError(f"unknown provider error code {self.code!r}")
        if self.public_code != self.code:
            object.__setattr__(self, "public_code", self.code)
        expected_scope, default_subtype = _FAILURE_CLASSIFICATION[self.code]
        if self.scope is not None and self.scope != expected_scope:
            raise ValueError("provider failure scope does not match code")
        object.__setattr__(self, "scope", expected_scope)
        subtype = self.safe_subtype or default_subtype
        if subtype not in _SAFE_FAILURE_SUBTYPES:
            raise ValueError("unsafe provider failure subtype")
        object.__setattr__(self, "safe_subtype", subtype)
        if self.http_status_code is not None and (
            type(self.http_status_code) is not int
            or not 100 <= self.http_status_code <= 599
        ):
            raise ValueError("http_status_code must be an HTTP status")
        if self.retry_after_seconds is not None and (
            type(self.retry_after_seconds) is not int
            or not 0 <= self.retry_after_seconds <= 600
        ):
            raise ValueError("retry_after_seconds must be between 0 and 600")

    @classmethod
    def from_exception(cls, error: BaseException) -> ProviderError:
        if isinstance(error, asyncio.CancelledError):
            return cls("cancelled", False, "cancelled")
        if httpx is not None and isinstance(error, httpx.TimeoutException):
            return cls("timeout", True, "timeout")
        if httpx is not None and isinstance(error, httpx.ConnectError):
            return cls(
                "provider_unavailable",
                True,
                "provider_unavailable",
                safe_subtype="connect_failure",
            )
        if httpx is not None and isinstance(error, httpx.ReadError):
            return cls(
                "provider_unavailable",
                True,
                "provider_unavailable",
                safe_subtype="transport_read",
            )
        if httpx is not None and isinstance(error, httpx.WriteError):
            return cls(
                "provider_unavailable",
                True,
                "provider_unavailable",
                safe_subtype="transport_write",
            )
        if httpx is not None and isinstance(error, httpx.RemoteProtocolError):
            return cls(
                "provider_unavailable",
                True,
                "provider_unavailable",
                safe_subtype="remote_protocol",
            )
        if httpx is not None and isinstance(error, httpx.TransportError):
            return cls(
                "provider_unavailable",
                True,
                "provider_unavailable",
                safe_subtype="transport_other",
            )
        if isinstance(error, TimeoutError):
            return cls("timeout", True, "timeout")
        if isinstance(error, ContentUnavailableError):
            return cls("content_unavailable", False, "content_unavailable")
        if isinstance(error, json.JSONDecodeError):
            return cls("invalid_response", False, "invalid_response")

        status_code = getattr(error, "status_code", None)
        if not isinstance(status_code, int):
            status_code = getattr(error, "status", None)
        if not isinstance(status_code, int):
            status_code = getattr(getattr(error, "response", None), "status_code", None)
        if status_code == 408:
            return cls("timeout", True, "timeout")
        if status_code == 429:
            return cls("rate_limited", True, "rate_limited")
        if status_code in (401, 403):
            return cls("authentication_failed", False, "authentication_failed")
        if status_code == 402:
            return cls("payment_or_quota_exhausted", False, "payment_or_quota_exhausted")
        if isinstance(status_code, int) and 500 <= status_code <= 599:
            return cls(
                "provider_unavailable",
                True,
                "provider_unavailable",
                safe_subtype="http_5xx",
                http_status_code=status_code,
            )
        raise error

    def __str__(self) -> str:
        return f"ProviderError(code={self.code}, public_code={self.public_code})"


_PROVIDER_ERROR_CODES = frozenset(ProviderErrorCode.__args__)
