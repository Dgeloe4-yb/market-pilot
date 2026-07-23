"""State transitions for realtime research runs."""


class InvalidTransition(ValueError):
    """Raised when a research run cannot move to the requested state."""


ALLOWED = {
    "queued": {"collecting", "cancel_requested", "failed"},
    "collecting": {"screening", "cancel_requested", "failed"},
    "screening": {"building_panel", "cancel_requested", "failed"},
    "building_panel": {"answering", "cancel_requested", "failed"},
    "answering": {"synthesizing", "cancel_requested", "failed"},
    "synthesizing": {"report_ready", "cancel_requested", "failed"},
    "cancel_requested": {"cancelled", "failed"},
    "report_ready": set(),
    "cancelled": set(),
    "failed": set(),
}


def require_transition(current_status: str, next_status: str) -> None:
    """Reject unknown, skipped, repeated, and terminal-state transitions."""
    if next_status not in ALLOWED.get(current_status, set()):
        raise InvalidTransition(f"cannot transition {current_status!r} to {next_status!r}")
