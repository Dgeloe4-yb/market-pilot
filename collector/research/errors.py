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
    "provider_unavailable",
    "invalid_response",
    "content_unavailable",
    "cancelled",
    "unknown",
]


class ContentUnavailableError(RuntimeError):
    """Raised when a provider confirms that requested content is unavailable."""


@dataclass(frozen=True)
class ProviderError(Exception):
    """Provider failure metadata that intentionally excludes provider payloads."""

    code: ProviderErrorCode
    retryable: bool
    public_code: str

    def __post_init__(self) -> None:
        if self.code not in _PROVIDER_ERROR_CODES:
            raise ValueError(f"unknown provider error code {self.code!r}")
        if self.public_code != self.code:
            object.__setattr__(self, "public_code", self.code)

    @classmethod
    def from_exception(cls, error: BaseException) -> ProviderError:
        if isinstance(error, asyncio.CancelledError):
            return cls("cancelled", False, "cancelled")
        if httpx is not None and isinstance(error, httpx.TimeoutException):
            return cls("timeout", True, "timeout")
        if httpx is not None and isinstance(error, httpx.TransportError):
            return cls("provider_unavailable", True, "provider_unavailable")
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
            return cls("provider_unavailable", True, "provider_unavailable")
        return cls("unknown", False, "unknown")

    def __str__(self) -> str:
        return f"ProviderError(code={self.code}, public_code={self.public_code})"


_PROVIDER_ERROR_CODES = frozenset(ProviderErrorCode.__args__)
