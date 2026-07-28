"""Pure retry and circuit-breaker state for realtime collection."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Literal, Mapping


WorkStatus = Literal["ready", "cooling_down", "completed", "exhausted"]
CircuitStatus = Literal["closed", "open", "half_open"]

_CIRCUIT_KEYS = frozenset(
    {
        "state",
        "open_round",
        "next_probe_at",
        "probe_work_unit_hash",
        "transient_events",
    }
)
_EVENT_KEYS = frozenset({"work_unit_hash", "failed_at"})


def _positive_config_int(config, name: str) -> int:
    value = getattr(config, name)
    if type(value) is not int or value < 1:
        raise ValueError(f"{name} must be a positive integer")
    return value


def _work_unit_hash(value: Any) -> str:
    if not isinstance(value, str) or not value or len(value) > 256:
        raise ValueError("work_unit_hash must be non-empty safe text")
    if any(character.isspace() or ord(character) < 33 for character in value):
        raise ValueError("work_unit_hash must be non-empty safe text")
    return value


def canonical_utc_datetime(value: datetime | str) -> datetime:
    if isinstance(value, str):
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError as exc:
            raise ValueError("time must be an ISO timestamp") from exc
    elif isinstance(value, datetime):
        parsed = value
    else:
        raise ValueError("time must be a datetime or ISO timestamp")
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError("time must include a timezone")
    return parsed.astimezone(timezone.utc)


def canonical_utc_time(value: datetime | str) -> str:
    parsed = canonical_utc_datetime(value)
    return parsed.isoformat().replace("+00:00", "Z")


def delay_seconds(
    failure_round: int,
    retry_after_seconds: int | None,
    config,
) -> int:
    if type(failure_round) is not int or failure_round < 1:
        raise ValueError("failure_round must be a positive integer")
    initial = _positive_config_int(config, "initial_backoff_seconds")
    maximum = _positive_config_int(config, "max_backoff_seconds")
    retry_after_maximum = _positive_config_int(
        config, "max_retry_after_seconds"
    )
    computed = min(initial * (2 ** (failure_round - 1)), maximum)
    if retry_after_seconds is None:
        return computed
    if type(retry_after_seconds) is not int or retry_after_seconds < 0:
        raise ValueError("retry_after_seconds must be a non-negative integer")
    if retry_after_seconds > retry_after_maximum:
        return computed
    return retry_after_seconds


def next_retry_at(
    now: datetime | str,
    failure_round: int,
    retry_after_seconds: int | None,
    config,
) -> str:
    return canonical_utc_time(
        canonical_utc_datetime(now)
        + timedelta(
            seconds=delay_seconds(
                failure_round,
                retry_after_seconds,
                config,
            )
        )
    )


def closed_circuit() -> dict[str, Any]:
    return {
        "state": "closed",
        "open_round": 0,
        "next_probe_at": None,
        "probe_work_unit_hash": None,
        "transient_events": [],
    }


def _canonical_event(value: Any) -> dict[str, str]:
    if not isinstance(value, Mapping) or frozenset(value) != _EVENT_KEYS:
        raise ValueError("transient event fields are invalid")
    return {
        "work_unit_hash": _work_unit_hash(value["work_unit_hash"]),
        "failed_at": canonical_utc_time(value["failed_at"]),
    }


def validate_circuit(value: Mapping[str, Any]) -> dict[str, Any]:
    if not isinstance(value, Mapping) or frozenset(value) != _CIRCUIT_KEYS:
        raise ValueError("circuit fields are invalid")
    state = value["state"]
    if state not in {"closed", "open", "half_open"}:
        raise ValueError("circuit state is invalid")
    open_round = value["open_round"]
    if type(open_round) is not int or open_round < 0:
        raise ValueError("open_round must be a non-negative integer")
    next_probe_at = value["next_probe_at"]
    if next_probe_at is not None:
        next_probe_at = canonical_utc_time(next_probe_at)
    probe_hash = value["probe_work_unit_hash"]
    if probe_hash is not None:
        probe_hash = _work_unit_hash(probe_hash)
    events_value = value["transient_events"]
    if not isinstance(events_value, list):
        raise ValueError("transient_events must be a list")
    events = [_canonical_event(event) for event in events_value]

    if state == "closed" and (
        open_round != 0 or next_probe_at is not None or probe_hash is not None
    ):
        raise ValueError("closed circuit fields are inconsistent")
    if state == "open" and (
        open_round < 1 or next_probe_at is None or probe_hash is not None
    ):
        raise ValueError("open circuit fields are inconsistent")
    if state == "half_open" and (
        open_round < 1 or next_probe_at is None or probe_hash is None
    ):
        raise ValueError("half-open circuit fields are inconsistent")
    return {
        "state": state,
        "open_round": open_round,
        "next_probe_at": next_probe_at,
        "probe_work_unit_hash": probe_hash,
        "transient_events": events,
    }


def _events_inside_window(
    events: list[dict[str, str]],
    failed_at: str,
    window_seconds: int,
) -> list[dict[str, str]]:
    boundary = canonical_utc_datetime(failed_at) - timedelta(
        seconds=window_seconds
    )
    return [
        dict(event)
        for event in events
        if canonical_utc_datetime(event["failed_at"]) >= boundary
    ]


def _stable_event_union(
    events: list[dict[str, str]],
    work_unit_hash: str,
    failed_at: str,
) -> list[dict[str, str]]:
    result = [
        dict(event)
        for event in events
        if event["work_unit_hash"] != work_unit_hash
    ]
    result.append(
        {
            "work_unit_hash": _work_unit_hash(work_unit_hash),
            "failed_at": canonical_utc_time(failed_at),
        }
    )
    return result


def _open_circuit(
    circuit: Mapping[str, Any],
    events: list[dict[str, str]],
    failed_at: str,
    config,
) -> dict[str, Any]:
    current = validate_circuit(circuit)
    open_round = current["open_round"] + 1
    return {
        "state": "open",
        "open_round": open_round,
        "next_probe_at": next_retry_at(
            failed_at,
            open_round,
            None,
            config,
        ),
        "probe_work_unit_hash": None,
        "transient_events": [dict(event) for event in events],
    }


def record_transient_failure(
    circuit: Mapping[str, Any],
    work_unit_hash: str,
    failed_at: datetime | str,
    config,
) -> dict[str, Any]:
    value = validate_circuit(circuit)
    failed_at_text = canonical_utc_time(failed_at)
    window_seconds = _positive_config_int(config, "circuit_window_seconds")
    threshold = _positive_config_int(config, "circuit_failure_threshold")
    events = _events_inside_window(
        value["transient_events"],
        failed_at_text,
        window_seconds,
    )
    events = _stable_event_union(events, work_unit_hash, failed_at_text)
    if value["state"] == "half_open":
        return _open_circuit(value, events, failed_at_text, config)
    if value["state"] == "open":
        return {**value, "transient_events": events}
    if len({event["work_unit_hash"] for event in events}) >= threshold:
        return _open_circuit(value, events, failed_at_text, config)
    return {**value, "transient_events": events}


def authorize_circuit_probe(
    circuit: Mapping[str, Any],
    work_unit_hash: str,
    now: datetime | str,
) -> dict[str, Any]:
    value = validate_circuit(circuit)
    if value["state"] == "closed":
        return {"authorized": True, "circuit": value}
    if value["state"] == "half_open":
        return {"authorized": False, "circuit": value}
    if canonical_utc_datetime(now) < canonical_utc_datetime(
        value["next_probe_at"]
    ):
        return {"authorized": False, "circuit": value}
    return {
        "authorized": True,
        "circuit": {
            **value,
            "state": "half_open",
            "probe_work_unit_hash": _work_unit_hash(work_unit_hash),
        },
    }


def close_circuit(circuit: Mapping[str, Any]) -> dict[str, Any]:
    validate_circuit(circuit)
    return closed_circuit()
