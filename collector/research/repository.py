"""SQLite repository for realtime research orchestration."""

import hashlib
import json
import math
import os
import re
import sqlite3
import threading
import uuid
from datetime import datetime, timedelta, timezone
from functools import wraps
from pathlib import Path

from .errors import ContentUnavailableError
from .evidence import (
    canonical_request_json,
    provider_cache_key,
    provider_request_hash,
)
from .progress import (
    project_public_progress,
    public_progress_json,
    validate_public_progress,
)
from .state import InvalidTransition, require_transition


ACTIVE_STATUSES = (
    "queued",
    "collecting",
    "screening",
    "building_panel",
    "answering",
    "synthesizing",
)
LEASED_STATUSES = (*ACTIVE_STATUSES, "cancel_requested")
TERMINAL_STATUSES = ("report_ready", "cancelled", "failed")
RESERVATION_REF_TYPE = "reservation_claim_epoch"
ORPHANED_RESERVATION = "orphaned_reservation"
REPORT_LOCALIZATION_STAGE = "report_localization"
RUN_DEADLINE_STAGES = frozenset({"collecting"})
RETRYABLE_PROVIDER_ERRORS = frozenset(
    {"timeout", "rate_limited", "provider_unavailable"}
)
SAFE_PROVIDER_FAILURE_SCOPES = frozenset(
    {"content_failure", "transient_failure", "global_external_failure"}
)
SAFE_PROVIDER_FAILURE_SUBTYPES = frozenset(
    {
        "authentication_failed",
        "cancelled",
        "connect_failure",
        "content_unavailable",
        "hard_budget_exhausted",
        "http_4xx_content",
        "http_5xx",
        "invalid_response",
        "legacy_unknown",
        "payment_or_quota_exhausted",
        "provider_unavailable",
        "rate_limited",
        "remote_protocol",
        "timeout",
        "transport_other",
        "transport_read",
        "transport_write",
    }
)


class LeaseOwnershipError(RuntimeError):
    """Raised when a caller does not own a live lease for the run."""


class IdempotencyConflict(ValueError):
    """Raised when an idempotency key is reused for different study work."""


class FrozenPlanError(ValueError):
    """Raised when a draft does not contain a valid frozen plan object."""


class FrozenPlanMismatch(ValueError):
    """Raised when submitted work differs from the draft's frozen plan."""


class DraftDecisionConflict(ValueError):
    """Raised when a source decision conflicts with a draft's final decision."""


class RequiredPersonaDuplicate(ValueError):
    """Raised when a required Persona selection repeats an identifier."""


class RequiredPersonaLimitExceeded(ValueError):
    """Raised when required Personas exceed the frozen panel target."""


class RequiredPersonaUnavailable(ValueError):
    """Raised when a required Persona is not active in the user's library."""


class ProviderBudgetExceeded(RuntimeError):
    """Raised before reservation when a hard provider budget is exhausted."""

    code = "hard_budget"


class LocalizationSourceIntegrityError(RuntimeError):
    """Raised after a localization source is atomically failed closed."""


def _canonical_json_hash(raw_json) -> str:
    if not isinstance(raw_json, str):
        raise ValueError("canonical JSON source must be text")
    value = json.loads(raw_json)
    canonical = json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _canonical_json(value) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )


def _json_digest(value) -> str:
    return hashlib.sha256(_canonical_json(value).encode("utf-8")).hexdigest()


def _text_digest(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _path_digest(path: str) -> str:
    return hashlib.sha256(os.path.normcase(path).encode("utf-8")).hexdigest()


def _domain_digest(domain: str, value) -> str:
    payload = domain.encode("utf-8") + b"\0"
    payload += _canonical_json(value).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def localization_source_is_valid(source) -> bool:
    """Validate the complete frozen binding shared by enqueue/claim/reserve."""

    try:
        expected_job_key = (
            f"{source['study_run_id']}:report_localization:"
            f"{source['report_version_id']}:{source['target_locale']}:"
            f"{source['translator_version']}"
        )
        report_hash = _canonical_json_hash(source["report_json"])
        version_hash = _canonical_json_hash(source["version_content_json"])
        return (
            source["run_status"] == "report_ready"
            and source["report_user_id"] == source["run_user_id"]
            and source["report_id"] == source["user_report_id"]
            and source["report_id"] == source["run_report_id"]
            and source["report_id"] == source["version_report_id"]
            and source["study_run_id"] == source["run_id"]
            and source["study_run_id"] == source["version_run_id"]
            and source["report_version_id"] == source["version_id"]
            and source["target_locale"] in {"en", "zh-CN"}
            and source["user_source_locale"] in {"en", "zh-CN"}
            and source["version_source_locale"]
            == source["user_source_locale"]
            and source["target_locale"] != source["user_source_locale"]
            and source["localization_schema"]
            == source["translator_version"]
            and source["job_key"] == expected_job_key
            and report_hash == source["source_hash"]
            and report_hash == source["user_source_hash"]
            and version_hash == source["version_source_hash"]
            and version_hash == source["stored_version_source_hash"]
        )
    except (KeyError, TypeError, ValueError, json.JSONDecodeError):
        return False


def _claim_locked(operation):
    """Serialize one repository instance's claim token with its DB checks."""

    @wraps(operation)
    def locked(self, *args, **kwargs):
        with self._claim_lock:
            return operation(self, *args, **kwargs)

    return locked


class StudyRepository:
    """Perform short, atomic operations against one application database."""

    def __init__(self, db_path: str):
        self.db_path = db_path
        self._claim_lock = threading.RLock()
        self._claim_tokens = {}
        self._localization_claim_tokens = {}

    def _connect(self) -> sqlite3.Connection:
        con = sqlite3.connect(self.db_path)
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA busy_timeout=5000")
        con.execute("PRAGMA foreign_keys=ON")
        return con

    @staticmethod
    def _id() -> str:
        return str(uuid.uuid4())

    @staticmethod
    def _datetime(value) -> datetime:
        if isinstance(value, datetime):
            parsed = value
        elif isinstance(value, str):
            source = value[:-1] + "+00:00" if value.endswith("Z") else value
            parsed = datetime.fromisoformat(source)
        else:
            raise ValueError("time must be an aware datetime or ISO-8601 string")
        if parsed.tzinfo is None or parsed.utcoffset() is None:
            raise ValueError("time must include a timezone offset")
        return parsed.astimezone(timezone.utc)

    @classmethod
    def _time(cls, value) -> str:
        return cls._datetime(value).strftime("%Y-%m-%dT%H:%M:%S.%fZ")

    @classmethod
    def _lease_expiry(cls, now, lease_seconds: int) -> str:
        return cls._time(cls._datetime(now) + timedelta(seconds=lease_seconds))

    @staticmethod
    def _run(row) -> dict | None:
        if row is None:
            return None
        result = dict(row)
        result["plan"] = json.loads(result["plan_json"])
        return result

    @staticmethod
    def _canonical_plan(plan, source) -> tuple[str, str]:
        if not isinstance(plan, dict):
            raise FrozenPlanError(f"{source} must be a JSON object")
        config_version = plan.get("config_version")
        if not isinstance(config_version, str) or not config_version:
            raise FrozenPlanError(f"{source} requires config_version")
        return (
            json.dumps(
                plan, ensure_ascii=False, sort_keys=True, separators=(",", ":")
            ),
            config_version,
        )

    @classmethod
    def _frozen_plan(cls, raw_plan_json) -> tuple[str, str]:
        if not isinstance(raw_plan_json, str) or not raw_plan_json.strip():
            raise FrozenPlanError("draft has no frozen plan")
        try:
            plan = json.loads(raw_plan_json)
        except json.JSONDecodeError as exc:
            raise FrozenPlanError("draft frozen plan is invalid JSON") from exc
        return cls._canonical_plan(plan, "draft frozen plan")

    @staticmethod
    def _validate_required_personas(
        con, user_id, required_persona_ids, target_size
    ) -> None:
        if len(required_persona_ids) != len(set(required_persona_ids)):
            raise RequiredPersonaDuplicate("required Persona IDs must be unique")
        if not required_persona_ids:
            return
        if target_size is None or len(required_persona_ids) > target_size:
            raise RequiredPersonaLimitExceeded(
                "required Personas exceed the panel target"
            )
        placeholders = ",".join("?" for _ in required_persona_ids)
        rows = con.execute(
            "SELECT DISTINCT p.id FROM personas p "
            "LEFT JOIN persona_library_memberships m ON m.persona_id=p.id "
            "AND m.owner_user_id=? AND m.archived_at IS NULL "
            f"WHERE p.id IN ({placeholders}) AND p.availability_status='active' "
            "AND ((p.persona_type='custom' AND p.owner_user_id=?) "
            "OR (p.persona_type='real' AND m.owner_user_id=?))",
            [user_id, *required_persona_ids, user_id, user_id],
        ).fetchall()
        if {row["id"] for row in rows} != set(required_persona_ids):
            raise RequiredPersonaUnavailable(
                "one or more required Personas are unavailable"
            )

    @staticmethod
    def _claim_reference(worker_id, claim_token) -> str:
        return json.dumps(
            {"worker_id": worker_id, "claim_token": claim_token},
            sort_keys=True,
            separators=(",", ":"),
        )

    def create_draft(self, user_id, query, now) -> dict:
        now = self._time(now)
        draft_id = self._id()
        con = self._connect()
        try:
            con.execute("BEGIN IMMEDIATE")
            con.execute(
                "INSERT INTO study_drafts("
                "id,user_id,status,query,created_at,updated_at) "
                "VALUES(?,?,'planning',?,?,?)",
                (draft_id, user_id, query, now, now),
            )
            row = con.execute("SELECT * FROM study_drafts WHERE id=?", (draft_id,)).fetchone()
            con.commit()
            return dict(row)
        except Exception:
            con.rollback()
            raise
        finally:
            con.close()

    def get_draft_for_user(self, user_id, draft_id) -> dict | None:
        con = self._connect()
        try:
            row = con.execute(
                "SELECT * FROM study_drafts WHERE id=? AND user_id=?",
                (draft_id, user_id),
            ).fetchone()
            return dict(row) if row is not None else None
        finally:
            con.close()

    def complete_preflight(
        self,
        user_id,
        draft_id,
        status,
        plan,
        source_confirmation,
        now,
    ) -> dict | None:
        """Atomically freeze a zero-cost preflight result for its owner."""

        if status not in {"plan_ready", "source_confirmation_required"}:
            raise ValueError("unsupported preflight status")
        plan_json = None
        if status == "plan_ready":
            plan_json, _config_version = self._canonical_plan(
                plan, "preflight plan"
            )
            if source_confirmation is not None:
                raise ValueError("ready preflight must not have confirmation state")
        else:
            if plan is not None:
                raise ValueError("source confirmation cannot freeze a plan")
            if not isinstance(source_confirmation, dict):
                raise ValueError("source confirmation state is required")
        confirmation_json = (
            None
            if source_confirmation is None
            else json.dumps(
                source_confirmation,
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
            )
        )
        now = self._time(now)
        con = self._connect()
        try:
            con.execute("BEGIN IMMEDIATE")
            draft = con.execute(
                "SELECT * FROM study_drafts WHERE id=? AND user_id=?",
                (draft_id, user_id),
            ).fetchone()
            if draft is None:
                con.commit()
                return None
            if draft["status"] != "planning":
                raise DraftDecisionConflict(
                    "preflight has already produced a draft result"
                )
            cursor = con.execute(
                "UPDATE study_drafts SET status=?,plan_json=?,"
                "source_confirmation_json=?,updated_at=? "
                "WHERE id=? AND user_id=? AND status='planning'",
                (
                    status,
                    plan_json,
                    confirmation_json,
                    now,
                    draft_id,
                    user_id,
                ),
            )
            if cursor.rowcount != 1:
                raise DraftDecisionConflict(
                    "preflight draft changed concurrently"
                )
            row = con.execute(
                "SELECT * FROM study_drafts WHERE id=?", (draft_id,)
            ).fetchone()
            con.commit()
            return dict(row)
        except Exception:
            con.rollback()
            raise
        finally:
            con.close()

    def decide_source(
        self,
        user_id,
        draft_id,
        decision,
        plan,
        now,
    ) -> dict | None:
        """Apply one ownership-safe terminal source decision.

        ``unclear`` is deliberately non-terminal and may be followed by one
        terminal accept/decline decision. Replaying the same terminal decision
        returns the frozen row; every other later decision conflicts.
        """

        if decision not in {"accept_rednote", "decline", "unclear"}:
            raise ValueError("unsupported source decision")
        plan_json = None
        if decision == "accept_rednote":
            plan_json, _config_version = self._canonical_plan(
                plan, "accepted source plan"
            )
        elif plan is not None:
            raise ValueError("only an accepted decision may freeze a plan")
        now = self._time(now)
        con = self._connect()
        try:
            con.execute("BEGIN IMMEDIATE")
            draft = con.execute(
                "SELECT * FROM study_drafts WHERE id=? AND user_id=?",
                (draft_id, user_id),
            ).fetchone()
            if draft is None:
                con.commit()
                return None
            try:
                confirmation = json.loads(draft["source_confirmation_json"])
            except (TypeError, json.JSONDecodeError):
                raise DraftDecisionConflict(
                    "draft has no valid source confirmation"
                ) from None
            if not isinstance(confirmation, dict):
                raise DraftDecisionConflict(
                    "draft has no valid source confirmation"
                )

            final_decision = confirmation.get("final_decision")
            if final_decision is not None:
                if final_decision != decision:
                    raise DraftDecisionConflict(
                        "source decision is already final"
                    )
                if (
                    decision == "accept_rednote"
                    and plan_json != draft["plan_json"]
                ):
                    raise DraftDecisionConflict(
                        "replayed source acceptance changed the frozen plan"
                    )
                con.commit()
                return dict(draft)
            if draft["status"] != "source_confirmation_required":
                raise DraftDecisionConflict(
                    "draft is not awaiting a source decision"
                )

            confirmation["last_decision"] = decision
            if decision == "unclear":
                next_status = "source_confirmation_required"
            elif decision == "accept_rednote":
                next_status = "plan_ready"
                confirmation["final_decision"] = decision
            else:
                next_status = "declined"
                confirmation["final_decision"] = decision
            confirmation_json = json.dumps(
                confirmation,
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
            )
            cursor = con.execute(
                "UPDATE study_drafts SET status=?,plan_json=?,"
                "source_confirmation_json=?,updated_at=? "
                "WHERE id=? AND user_id=? AND status='source_confirmation_required'",
                (
                    next_status,
                    plan_json,
                    confirmation_json,
                    now,
                    draft_id,
                    user_id,
                ),
            )
            if cursor.rowcount != 1:
                raise DraftDecisionConflict(
                    "source decision changed concurrently"
                )
            row = con.execute(
                "SELECT * FROM study_drafts WHERE id=?", (draft_id,)
            ).fetchone()
            con.commit()
            return dict(row)
        except Exception:
            con.rollback()
            raise
        finally:
            con.close()

    def get_run_for_user(self, user_id, run_id) -> dict | None:
        con = self._connect()
        try:
            row = con.execute(
                "SELECT * FROM study_runs WHERE id=? AND user_id=?",
                (run_id, user_id),
            ).fetchone()
            return self._run(row)
        finally:
            con.close()

    def is_atomically_published_report(
        self, run_id: str, owner_user_id: int, checkpoint: dict
    ) -> bool:
        """Validate one report-ready terminal closure in a consistent read."""

        expected_keys = {
            "schema_version",
            "panel_snapshot_id",
            "report_id",
            "report_version_id",
            "success_count",
            "technical_failure_count",
        }
        if (
            not isinstance(run_id, str)
            or not run_id.strip()
            or type(owner_user_id) is not int
            or owner_user_id <= 0
            or not isinstance(checkpoint, dict)
            or set(checkpoint) != expected_keys
            or type(checkpoint["schema_version"]) is not int
            or checkpoint["schema_version"] != 1
            or not isinstance(checkpoint["panel_snapshot_id"], str)
            or not checkpoint["panel_snapshot_id"].strip()
            or type(checkpoint["report_id"]) is not int
            or checkpoint["report_id"] <= 0
            or not isinstance(checkpoint["report_version_id"], str)
            or not checkpoint["report_version_id"].strip()
            or type(checkpoint["success_count"]) is not int
            or checkpoint["success_count"] <= 0
            or type(checkpoint["technical_failure_count"]) is not int
            or checkpoint["technical_failure_count"] < 0
        ):
            return False
        checkpoint_json = json.dumps(
            checkpoint,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        )

        def canonical_object(raw: object) -> str | None:
            if not isinstance(raw, str):
                return None
            value = json.loads(raw)
            if not isinstance(value, dict):
                return None
            return json.dumps(
                value,
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
                allow_nan=False,
            )

        con = self._connect()
        try:
            con.execute("PRAGMA query_only=ON")
            con.execute("BEGIN")
            run = con.execute(
                "SELECT user_id,status,current_step,report_id,lease_owner,"
                "lease_expires_at,heartbeat_at,error_code FROM study_runs WHERE id=?",
                (run_id,),
            ).fetchone()
            if (
                run is None
                or run["user_id"] != owner_user_id
                or run["status"] != "report_ready"
                or run["current_step"] is not None
                or run["report_id"] != checkpoint["report_id"]
                or run["lease_owner"] is not None
                or run["lease_expires_at"] is not None
                or run["heartbeat_at"] is not None
                or run["error_code"] is not None
            ):
                return False

            panel = con.execute(
                "SELECT study_run_id FROM study_panel_snapshots WHERE id=?",
                (checkpoint["panel_snapshot_id"],),
            ).fetchone()
            if panel is None or panel["study_run_id"] != run_id:
                return False

            user_report = con.execute(
                "SELECT user_id,report_json,source_locale,source_hash "
                "FROM user_reports WHERE id=?",
                (checkpoint["report_id"],),
            ).fetchone()
            if user_report is None or user_report["user_id"] != owner_user_id:
                return False

            report_version = con.execute(
                "SELECT id,report_id,version_no,study_run_id,panel_snapshot_id,"
                "source_locale,content_json,source_hash FROM report_versions WHERE id=?",
                (checkpoint["report_version_id"],),
            ).fetchone()
            if (
                report_version is None
                or report_version["id"] != checkpoint["report_version_id"]
                or report_version["report_id"] != checkpoint["report_id"]
                or type(report_version["version_no"]) is not int
                or report_version["version_no"] <= 0
                or report_version["study_run_id"] != run_id
                or report_version["panel_snapshot_id"]
                != checkpoint["panel_snapshot_id"]
                or report_version["source_locale"] not in {"en", "zh-CN"}
                or user_report["source_locale"] != report_version["source_locale"]
            ):
                return False

            internal_json = canonical_object(report_version["content_json"])
            projection_json = canonical_object(user_report["report_json"])
            if (
                internal_json is None
                or projection_json is None
                or report_version["content_json"] != internal_json
                or user_report["report_json"] != projection_json
                or report_version["source_hash"]
                != hashlib.sha256(internal_json.encode("utf-8")).hexdigest()
                or user_report["source_hash"]
                != hashlib.sha256(projection_json.encode("utf-8")).hexdigest()
            ):
                return False

            step = con.execute(
                "SELECT status,checkpoint_json,error_code FROM study_steps "
                "WHERE study_run_id=? AND step_name='synthesizing'",
                (run_id,),
            ).fetchone()
            if (
                step is None
                or step["status"] != "completed"
                or step["error_code"] is not None
                or step["checkpoint_json"] != checkpoint_json
            ):
                return False
            durable_checkpoint = json.loads(step["checkpoint_json"])
            return (
                isinstance(durable_checkpoint, dict)
                and set(durable_checkpoint) == expected_keys
                and durable_checkpoint["panel_snapshot_id"]
                == checkpoint["panel_snapshot_id"]
                and durable_checkpoint["report_id"] == checkpoint["report_id"]
                and durable_checkpoint["report_version_id"]
                == checkpoint["report_version_id"]
            )
        except (json.JSONDecodeError, sqlite3.Error, TypeError, ValueError):
            return False
        finally:
            con.close()

    def get_run_by_idempotency_for_user(
        self, user_id, idempotency_key
    ) -> dict | None:
        con = self._connect()
        try:
            row = con.execute(
                "SELECT * FROM study_runs WHERE user_id=? AND idempotency_key=?",
                (user_id, idempotency_key),
            ).fetchone()
            return self._run(row)
        finally:
            con.close()

    def get_promoted_v5_run_by_idempotency_for_user(
        self, user_id, idempotency_key
    ) -> dict | None:
        """Return a Run only when its complete v5 creation provenance exists."""

        con = self._connect()
        try:
            row = con.execute(
                "SELECT run.* FROM study_runs AS run "
                "JOIN study_creation_intents AS intent "
                "ON intent.preallocated_run_id=run.id "
                "JOIN study_creation_intent_outcomes AS outcome "
                "ON outcome.creation_request_id=intent.creation_request_id "
                "JOIN study_run_v5_controls AS control "
                "ON control.study_run_id=run.id "
                "JOIN study_activation_receipt_imports AS receipt "
                "ON receipt.creation_request_id=intent.creation_request_id "
                "AND receipt.preallocated_run_id=run.id "
                "AND receipt.activation_id=control.activation_id "
                "AND receipt.activation_receipt_id=outcome.promotion_id "
                "AND receipt.activation_receipt_id=control.activation_receipt_id "
                "AND receipt.preflight_proof_digest=control.preflight_proof_digest "
                "AND receipt.pricing_version_id=control.pricing_version_id "
                "AND receipt.pricing_artifact_digest=control.pricing_artifact_digest "
                "AND receipt.valid_until=control.proof_valid_until "
                "WHERE run.user_id=? AND run.idempotency_key=? "
                "AND intent.user_id=run.user_id "
                "AND intent.draft_id=run.draft_id "
                "AND intent.idempotency_key=run.idempotency_key "
                "AND intent.execution_mode=run.execution_mode "
                "AND intent.plan_json=run.plan_json "
                "AND outcome.outcome='promoted' "
                "AND outcome.activation_id=control.activation_id",
                (user_id, idempotency_key),
            ).fetchone()
            return self._run(row)
        finally:
            con.close()

    def list_runs_for_user(self, user_id) -> list[dict]:
        con = self._connect()
        try:
            rows = con.execute(
                "SELECT * FROM study_runs WHERE user_id=? "
                "ORDER BY created_at DESC,rowid DESC",
                (user_id,),
            ).fetchall()
            return [self._run(row) for row in rows]
        finally:
            con.close()

    def get_progress_snapshot(self, run_id) -> dict | None:
        con = self._connect()
        try:
            row = con.execute(
                """
                SELECT snapshot_json
                FROM study_progress_snapshots
                WHERE study_run_id=?
                """,
                (run_id,),
            ).fetchone()
            if row is None:
                return None
            return validate_public_progress(json.loads(row["snapshot_json"]))
        finally:
            con.close()

    def refresh_progress_snapshot(
        self,
        run_id,
        now,
        *,
        runtime_target_size=None,
        runtime_config_version=None,
    ) -> dict:
        now = self._time(now)
        con = self._connect()
        try:
            con.execute("BEGIN IMMEDIATE")
            snapshot = self._refresh_progress_snapshot_in_transaction(
                con,
                run_id,
                now,
                runtime_target_size=runtime_target_size,
                runtime_config_version=runtime_config_version,
            )
            con.commit()
            return snapshot
        except Exception:
            con.rollback()
            raise
        finally:
            con.close()

    def _refresh_progress_snapshot_in_transaction(
        self,
        con,
        run_id,
        now,
        *,
        runtime_target_size=None,
        runtime_config_version=None,
    ) -> dict:
        run = con.execute(
            "SELECT * FROM study_runs WHERE id=?",
            (run_id,),
        ).fetchone()
        if run is None:
            raise LookupError("study run not found")

        frozen_target = run["run_target_size"]
        effective_target = (
            int(frozen_target) if frozen_target is not None else None
        )
        if (
            effective_target is None
            and runtime_target_size is not None
            and runtime_config_version == run["config_version"]
        ):
            effective_target = int(runtime_target_size)

        projected = project_public_progress(
            con,
            run_id,
            now,
            runtime_target_size=effective_target,
        )
        comparable = dict(projected)
        comparable.pop("revision", None)
        comparable.pop("updated_at", None)
        comparable_json = json.dumps(
            comparable,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        )

        existing = con.execute(
            """
            SELECT revision,snapshot_json,updated_at
            FROM study_progress_snapshots
            WHERE study_run_id=?
            """,
            (run_id,),
        ).fetchone()
        if existing is not None:
            try:
                persisted = validate_public_progress(
                    json.loads(existing["snapshot_json"])
                )
            except (TypeError, ValueError, json.JSONDecodeError):
                persisted = None
            if persisted is not None:
                persisted_comparable = dict(persisted)
                persisted_comparable.pop("revision", None)
                persisted_comparable.pop("updated_at", None)
                persisted_json = json.dumps(
                    persisted_comparable,
                    ensure_ascii=False,
                    sort_keys=True,
                    separators=(",", ":"),
                    allow_nan=False,
                )
                if persisted_json == comparable_json:
                    return persisted

        revision = 1 if existing is None else int(existing["revision"]) + 1
        projected["revision"] = revision
        projected["updated_at"] = now
        snapshot_json = public_progress_json(projected)
        con.execute(
            """
            INSERT INTO study_progress_snapshots(
              study_run_id,revision,snapshot_json,updated_at
            ) VALUES(?,?,?,?)
            ON CONFLICT(study_run_id) DO UPDATE SET
              revision=excluded.revision,
              snapshot_json=excluded.snapshot_json,
              updated_at=excluded.updated_at
            WHERE excluded.revision > study_progress_snapshots.revision
            """,
            (run_id, revision, snapshot_json, now),
        )
        return validate_public_progress(json.loads(snapshot_json))

    def confirm_draft(
        self,
        user_id,
        draft_id,
        plan,
        idempotency_key,
        execution_mode,
        now,
        required_persona_ids=(),
        required_persona_limit=None,
        run_target_size=None,
        allow_legacy_integration=False,
    ) -> dict:
        legacy_integration_allowed = (
            execution_mode == "integration" and allow_legacy_integration is True
        )
        if execution_mode != "fixture" and not legacy_integration_allowed:
            raise InvalidTransition(
                "non-fixture Study creation requires the v5 creation saga"
            )
        now = self._time(now)
        if (
            run_target_size is not None
            and (
                isinstance(run_target_size, bool)
                or not isinstance(run_target_size, int)
                or run_target_size < 1
            )
        ):
            raise ValueError("run_target_size must be a positive integer")
        submitted_plan_json, _submitted_config_version = self._canonical_plan(
            plan, "submitted plan"
        )
        confirmed_plan = dict(plan)
        required_ids = list(required_persona_ids)
        if required_ids:
            confirmed_plan["required_persona_ids"] = required_ids
        confirmed_plan_json, _ = self._canonical_plan(
            confirmed_plan, "confirmed plan"
        )
        con = self._connect()
        try:
            con.execute("BEGIN IMMEDIATE")
            existing = con.execute(
                "SELECT * FROM study_runs WHERE user_id=? AND idempotency_key=?",
                (user_id, idempotency_key),
            ).fetchone()
            draft = con.execute(
                "SELECT * FROM study_drafts WHERE id=? AND user_id=?",
                (draft_id, user_id),
            ).fetchone()
            if draft is None:
                raise LookupError("draft not found")
            frozen_plan_json, frozen_config_version = self._frozen_plan(
                draft["plan_json"]
            )
            if submitted_plan_json != frozen_plan_json:
                raise FrozenPlanMismatch(
                    "submitted plan differs from the frozen draft plan"
                )
            if existing is not None:
                if (
                    existing["draft_id"] != draft_id
                    or existing["execution_mode"] != execution_mode
                    or existing["plan_json"] != confirmed_plan_json
                    or existing["config_version"] != frozen_config_version
                    or (
                        run_target_size is not None
                        and existing["run_target_size"] is not None
                        and existing["run_target_size"] != run_target_size
                    )
                ):
                    raise IdempotencyConflict(
                        "idempotency key refers to a different study submission"
                    )
                con.commit()
                result = self._run(existing)
                result["_created"] = False
                return result
            if draft["status"] != "plan_ready":
                raise InvalidTransition(f"draft cannot be confirmed from {draft['status']!r}")
            self._validate_required_personas(
                con, user_id, required_ids, required_persona_limit
            )

            run_id = self._id()
            con.execute(
                "INSERT INTO study_runs("
                "id,user_id,draft_id,idempotency_key,status,current_step,plan_json,"
                "config_version,execution_mode,created_at,updated_at,run_target_size) "
                "VALUES(?,?,?,?,'queued',NULL,?,?,?,?,?,?)",
                (
                    run_id,
                    user_id,
                    draft_id,
                    idempotency_key,
                    confirmed_plan_json,
                    frozen_config_version,
                    execution_mode,
                    now,
                    now,
                    run_target_size,
                ),
            )
            con.execute(
                "UPDATE study_drafts SET status='confirmed',updated_at=? "
                "WHERE id=? AND user_id=?",
                (now, draft_id, user_id),
            )
            self._refresh_progress_snapshot_in_transaction(
                con, run_id, now
            )
            row = con.execute("SELECT * FROM study_runs WHERE id=?", (run_id,)).fetchone()
            con.commit()
            result = self._run(row)
            result["_created"] = True
            return result
        except Exception:
            con.rollback()
            raise
        finally:
            con.close()

    def prepare_study_creation_intent(
        self,
        *,
        user_id,
        draft_id,
        plan,
        idempotency_key,
        execution_mode,
        config_snapshot,
        preflight_registration_id,
        now,
        required_persona_ids=(),
        required_persona_limit=None,
        run_target_size=None,
    ) -> str:
        """Freeze one invisible, replay-safe Study creation request.

        This phase deliberately creates neither ``study_runs`` nor progress or
        work rows.  The returned ID is the only input accepted by the budget
        authority activation boundary.
        """

        from .budget_authority import BudgetAuthorityIntegrityError

        now = self._time(now)
        if type(user_id) is not int or user_id <= 0:
            raise ValueError("user_id must be a positive integer")
        for field, value in (
            ("draft_id", draft_id),
            ("idempotency_key", idempotency_key),
            ("preflight_registration_id", preflight_registration_id),
        ):
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{field} must be non-empty text")
        if execution_mode not in {"fixture", "integration", "production"}:
            raise ValueError("unsupported execution_mode")
        if not isinstance(config_snapshot, dict):
            raise ValueError("config_snapshot must be a JSON object")
        if (
            type(run_target_size) is not int
            or run_target_size <= 0
        ):
            raise ValueError("run_target_size must be a positive integer")
        if (
            type(required_persona_limit) is not int
            or required_persona_limit <= 0
        ):
            raise ValueError("required_persona_limit must be a positive integer")
        required_ids = list(required_persona_ids)
        if any(not isinstance(value, str) or not value.strip() for value in required_ids):
            raise ValueError("required Persona IDs must be non-empty strings")
        submitted_plan_json, submitted_config_version = self._canonical_plan(
            plan, "submitted plan"
        )
        frozen_plan = dict(plan)
        frozen_plan["required_persona_ids"] = required_ids
        plan_json = _canonical_json(frozen_plan)
        plan_digest = _text_digest(plan_json)
        config_json = _canonical_json(config_snapshot)
        config_digest = _text_digest(config_json)
        research_question = plan.get("research_question")
        legacy_question = plan.get("question")
        if (
            research_question is not None
            and legacy_question is not None
            and research_question != legacy_question
        ):
            raise FrozenPlanError("submitted plan has conflicting research questions")
        query_text = (
            research_question if research_question is not None else legacy_question
        )
        locale = plan.get("output_locale")
        if not isinstance(query_text, str) or not query_text.strip():
            raise FrozenPlanError("submitted plan requires research_question")
        if not isinstance(locale, str) or not locale.strip():
            raise FrozenPlanError("submitted plan requires output_locale")
        canonical_run_path = str(Path(self.db_path).resolve())
        canonical_run_path_digest = _path_digest(canonical_run_path)

        try:
            con = self._connect()
        except sqlite3.Error as exc:
            raise BudgetAuthorityIntegrityError(
                "Run database identity could not be verified"
            ) from exc
        try:
            con.execute("BEGIN IMMEDIATE")
            draft = con.execute(
                "SELECT * FROM study_drafts WHERE id=? AND user_id=?",
                (draft_id, user_id),
            ).fetchone()
            if draft is None:
                raise LookupError("draft not found")
            frozen_plan_json, _frozen_config_version = self._frozen_plan(
                draft["plan_json"]
            )
            if submitted_plan_json != frozen_plan_json:
                raise FrozenPlanMismatch(
                    "submitted plan differs from the frozen draft plan"
                )
            self._validate_required_personas(
                con, user_id, required_ids, required_persona_limit
            )
            if len(required_ids) > run_target_size:
                raise RequiredPersonaLimitExceeded(
                    "required Personas exceed the run target"
                )
            metadata_rows = con.execute(
                "SELECT database_instance_id,canonical_path_digest,"
                "schema_contract_version FROM run_database_metadata"
            ).fetchall()
            if len(metadata_rows) != 1:
                raise BudgetAuthorityIntegrityError(
                    "Run database identity is not initialized"
                )
            metadata = metadata_rows[0]
            if (
                metadata["canonical_path_digest"] != canonical_run_path_digest
                or metadata["schema_contract_version"] != 5
            ):
                raise BudgetAuthorityIntegrityError(
                    "Run database identity does not match its path"
                )

            existing = con.execute(
                "SELECT * FROM study_creation_intents "
                "WHERE user_id=? AND idempotency_key=?",
                (user_id, idempotency_key),
            ).fetchone()
            proposed_identity = {
                "user_id": user_id,
                "draft_id": draft_id,
                "idempotency_key": idempotency_key,
                "execution_mode": execution_mode,
                "query_text": query_text,
                "query_digest": _text_digest(query_text),
                "plan_json": plan_json,
                "plan_digest": plan_digest,
                "config_json": config_json,
                "config_digest": config_digest,
                "locale": locale,
                "target_size": run_target_size,
                "preflight_registration_id": preflight_registration_id,
                "run_database_instance_id": metadata["database_instance_id"],
                "run_database_path": canonical_run_path,
                "run_database_path_digest": canonical_run_path_digest,
            }
            if existing is not None:
                if any(existing[key] != value for key, value in proposed_identity.items()):
                    raise IdempotencyConflict(
                        "idempotency key refers to a different study submission"
                    )
                con.commit()
                return str(existing["creation_request_id"])
            if config_snapshot.get("config_version") != submitted_config_version:
                raise FrozenPlanMismatch(
                    "config snapshot does not match the frozen plan version"
                )
            if config_snapshot.get("pipeline_schema_version") != 5:
                raise ValueError(
                    "config snapshot requires pipeline schema version 5"
                )
            if config_snapshot.get("panel_target_size") != run_target_size:
                raise ValueError("config snapshot target differs from run target")
            if (
                config_snapshot.get("provider_spend_guard_mode")
                != "certified_request_maximum"
            ):
                raise ValueError("config snapshot has an unsupported spend guard")
            if config_snapshot.get("tikhub_hard_cap_microusd") != 7_000_000:
                raise ValueError("config snapshot requires the fixed TikHub cap")
            if draft["status"] != "plan_ready":
                raise InvalidTransition(
                    f"draft cannot be prepared from {draft['status']!r}"
                )

            creation_request_id = self._id()
            preallocated_run_id = self._id()
            intent_core = {
                **proposed_identity,
                "creation_request_id": creation_request_id,
                "preallocated_run_id": preallocated_run_id,
            }
            intent_core_digest = _domain_digest(
                "study_creation_intent_core:v1", intent_core
            )
            run_fact_commit_id = _domain_digest(
                "run_fact_commit:v1",
                {
                    "run_database_instance_id": metadata["database_instance_id"],
                    "source_core_digest": intent_core_digest,
                    "source_id": creation_request_id,
                    "source_kind": "study_creation_intent",
                },
            )
            con.execute(
                "INSERT INTO run_authority_import_facts("
                "run_fact_commit_id,source_kind,source_id,source_core_digest,"
                "run_database_instance_id,run_schema_version,"
                "activation_or_registration_id,checkpoint_or_generation_digest,"
                "created_at) VALUES(?,?,?,?,?,9,?,?,?)",
                (
                    run_fact_commit_id,
                    "study_creation_intent",
                    creation_request_id,
                    intent_core_digest,
                    metadata["database_instance_id"],
                    preflight_registration_id,
                    config_digest,
                    now,
                ),
            )
            con.execute(
                "INSERT INTO study_creation_intents("
                "creation_request_id,user_id,draft_id,idempotency_key,"
                "execution_mode,preallocated_run_id,query_text,query_digest,"
                "plan_json,plan_digest,config_json,config_digest,locale,target_size,"
                "preflight_registration_id,run_database_instance_id,"
                "run_database_path,run_database_path_digest,intent_core_digest,"
                "run_fact_commit_id,created_at) "
                "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    creation_request_id,
                    user_id,
                    draft_id,
                    idempotency_key,
                    execution_mode,
                    preallocated_run_id,
                    query_text,
                    proposed_identity["query_digest"],
                    plan_json,
                    plan_digest,
                    config_json,
                    config_digest,
                    locale,
                    run_target_size,
                    preflight_registration_id,
                    metadata["database_instance_id"],
                    canonical_run_path,
                    canonical_run_path_digest,
                    intent_core_digest,
                    run_fact_commit_id,
                    now,
                ),
            )
            con.commit()
            return creation_request_id
        except BudgetAuthorityIntegrityError:
            con.rollback()
            raise
        except sqlite3.Error as exc:
            con.rollback()
            raise BudgetAuthorityIntegrityError(
                "Run database identity could not be verified"
            ) from exc
        except Exception:
            con.rollback()
            raise
        finally:
            con.close()

    def get_study_creation_intent_for_submission(
        self, user_id: int, idempotency_key: str
    ) -> dict | None:
        """Read an invisible creation intent without changing saga state."""

        con = self._connect()
        try:
            row = con.execute(
                "SELECT * FROM study_creation_intents "
                "WHERE user_id=? AND idempotency_key=?",
                (user_id, idempotency_key),
            ).fetchone()
            return None if row is None else dict(row)
        finally:
            con.close()

    def finalize_study_creation_intent(
        self,
        creation_request_id,
        outcome,
        reason_code,
        now,
        *,
        activation_id=None,
    ) -> dict:
        """Durably close one invisible creation intent without publishing work."""

        if outcome not in {"configuration_expired", "rejected_active_run"}:
            raise ValueError("unsupported creation intent outcome")
        for field, value in (
            ("creation_request_id", creation_request_id),
            ("reason_code", reason_code),
        ):
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{field} must be non-empty text")
        if activation_id is not None and (
            not isinstance(activation_id, str) or not activation_id.strip()
        ):
            raise ValueError("activation_id must be non-empty text")
        now = self._time(now)
        from .budget_authority import creation_saga_lock

        with creation_saga_lock(self.db_path):
            con = self._connect()
            try:
                con.execute("BEGIN IMMEDIATE")
                intent = con.execute(
                    "SELECT * FROM study_creation_intents "
                    "WHERE creation_request_id=?",
                    (creation_request_id,),
                ).fetchone()
                if intent is None:
                    raise LookupError("study creation intent not found")
                existing = con.execute(
                    "SELECT * FROM study_creation_intent_outcomes "
                    "WHERE creation_request_id=?",
                    (creation_request_id,),
                ).fetchone()
                if existing is not None:
                    if (
                        existing["outcome"] != outcome
                        or existing["reason_code"] != reason_code
                        or existing["activation_id"] is not None
                        or existing["promotion_id"] is not None
                    ):
                        raise IdempotencyConflict(
                            "creation intent already has a different outcome"
                        )
                    con.rollback()
                    return dict(existing)
                if con.execute(
                    "SELECT 1 FROM study_runs WHERE id=?",
                    (intent["preallocated_run_id"],),
                ).fetchone() is not None:
                    raise IdempotencyConflict(
                        "visible Study already exists for creation intent"
                    )
                outcome_id = self._id()
                con.execute(
                    "INSERT INTO study_creation_intent_outcomes("
                    "outcome_id,creation_request_id,outcome,activation_id,"
                    "promotion_id,reason_code,created_at) "
                    "VALUES(?,?,?,?,NULL,?,?)",
                    (
                        outcome_id,
                        creation_request_id,
                        outcome,
                        None,
                        reason_code,
                        now,
                    ),
                )
                row = con.execute(
                    "SELECT * FROM study_creation_intent_outcomes "
                    "WHERE outcome_id=?",
                    (outcome_id,),
                ).fetchone()
                con.commit()
                return dict(row)
            except Exception:
                con.rollback()
                raise
            finally:
                con.close()

    def get_study_creation_intent_outcome(
        self, creation_request_id: str
    ) -> dict | None:
        con = self._connect()
        try:
            row = con.execute(
                "SELECT * FROM study_creation_intent_outcomes "
                "WHERE creation_request_id=?",
                (creation_request_id,),
            ).fetchone()
            return None if row is None else dict(row)
        finally:
            con.close()

    def promote_activated_study(
        self, creation_request_id, activation_receipt_id, now
    ) -> dict:
        from .budget_authority import creation_saga_lock

        with creation_saga_lock(self.db_path):
            return self._promote_activated_study_unlocked(
                creation_request_id, activation_receipt_id, now
            )

    def _promote_activated_study_unlocked(
        self, creation_request_id, activation_receipt_id, now
    ) -> dict:
        """Atomically publish a queued Run from one anchored activation receipt."""

        for field, value in (
            ("creation_request_id", creation_request_id),
            ("activation_receipt_id", activation_receipt_id),
        ):
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{field} must be non-empty text")
        now = self._time(now)
        from .budget_authority import (
            BudgetAuthorityIntegrityError,
            verify_activation_receipt,
        )

        precheck = self._connect()
        try:
            precheck.execute("BEGIN IMMEDIATE")
            intent = precheck.execute(
                "SELECT * FROM study_creation_intents WHERE creation_request_id=?",
                (creation_request_id,),
            ).fetchone()
            if intent is None:
                raise LookupError("study creation intent not found")
            outcome = precheck.execute(
                "SELECT * FROM study_creation_intent_outcomes "
                "WHERE creation_request_id=?",
                (creation_request_id,),
            ).fetchone()
            if outcome is not None:
                if (
                    outcome["outcome"] != "promoted"
                    or outcome["promotion_id"] != activation_receipt_id
                ):
                    raise IdempotencyConflict(
                        "creation intent already has a different outcome"
                    )
                existing_run = precheck.execute(
                    "SELECT * FROM study_runs WHERE id=?",
                    (intent["preallocated_run_id"],),
                ).fetchone()
                if existing_run is None:
                    raise RuntimeError("promoted creation outcome has no run")
                precheck.rollback()
                result = self._run(existing_run)
                result["_created"] = False
                return result
            precheck.rollback()
        except Exception:
            precheck.rollback()
            raise
        finally:
            precheck.close()

        verified = verify_activation_receipt(
            self.db_path, creation_request_id, activation_receipt_id, now
        )
        required_digest_fields = (
            "preflight_proof_digest",
            "pricing_artifact_digest",
            "covered_operations_digest",
        )
        if any(
            not isinstance(verified.get(field), str)
            or len(verified[field]) != 64
            or verified[field] != verified[field].lower()
            or any(character not in "0123456789abcdef" for character in verified[field])
            for field in required_digest_fields
        ):
            raise BudgetAuthorityIntegrityError(
                "activation receipt has an invalid structured proof digest"
            )
        if (
            not isinstance(verified.get("pricing_version_id"), str)
            or not verified["pricing_version_id"].strip()
            or verified.get("billing_finality_coverage")
            != "certified_maximum_through_billing_terminal"
            or verified.get("startup_horizon_policy")
            != "study_creation_startup:v1"
            or verified.get("startup_horizon_seconds") != 600
            or not isinstance(verified.get("pricing_captured_at"), str)
            or not isinstance(verified.get("valid_until"), str)
            or verified.get("activation_receipt_id") != activation_receipt_id
        ):
            raise BudgetAuthorityIntegrityError(
                "activation receipt structured proof contract mismatch"
            )
        con = self._connect()
        try:
            con.execute("BEGIN IMMEDIATE")
            intent = con.execute(
                "SELECT * FROM study_creation_intents WHERE creation_request_id=?",
                (creation_request_id,),
            ).fetchone()
            if intent is None:
                raise LookupError("study creation intent not found")
            if any(
                verified[key] != intent[intent_key]
                for key, intent_key in (
                    ("creation_request_id", "creation_request_id"),
                    ("run_id", "preallocated_run_id"),
                    ("registration_id", "preflight_registration_id"),
                    ("config_digest", "config_digest"),
                    ("run_database_instance_id", "run_database_instance_id"),
                )
            ):
                raise BudgetAuthorityIntegrityError(
                    "activation receipt does not match the intent"
                )
            imported_receipt = con.execute(
                "SELECT * FROM study_activation_receipt_imports "
                "WHERE activation_receipt_id=?",
                (activation_receipt_id,),
            ).fetchone()
            if imported_receipt is None or any(
                imported_receipt[receipt_key] != verified[verified_key]
                for receipt_key, verified_key in (
                    ("activation_receipt_id", "activation_receipt_id"),
                    ("creation_request_id", "creation_request_id"),
                    ("activation_id", "activation_id"),
                    ("preallocated_run_id", "run_id"),
                    ("scope_id", "scope_id"),
                    ("registration_id", "registration_id"),
                    (
                        "authority_database_instance_id",
                        "authority_database_instance_id",
                    ),
                    ("authority_path_digest", "authority_path_digest"),
                    ("config_digest", "config_digest"),
                    ("preflight_proof_digest", "preflight_proof_digest"),
                    ("pricing_version_id", "pricing_version_id"),
                    ("pricing_artifact_digest", "pricing_artifact_digest"),
                    ("pricing_captured_at", "pricing_captured_at"),
                    ("billing_finality_coverage", "billing_finality_coverage"),
                    ("covered_operations_digest", "covered_operations_digest"),
                    ("startup_horizon_policy", "startup_horizon_policy"),
                    ("startup_horizon_seconds", "startup_horizon_seconds"),
                    ("valid_until", "valid_until"),
                )
            ):
                raise BudgetAuthorityIntegrityError(
                    "verified activation receipt differs from the imported proof"
                )
            outcome = con.execute(
                "SELECT * FROM study_creation_intent_outcomes "
                "WHERE creation_request_id=?",
                (creation_request_id,),
            ).fetchone()
            if outcome is not None:
                if (
                    outcome["outcome"] != "promoted"
                    or outcome["activation_id"] != verified["activation_id"]
                    or outcome["promotion_id"] != activation_receipt_id
                ):
                    raise IdempotencyConflict(
                        "creation intent already has a different outcome"
                    )
                existing_run = con.execute(
                    "SELECT * FROM study_runs WHERE id=?",
                    (intent["preallocated_run_id"],),
                ).fetchone()
                if existing_run is None:
                    raise RuntimeError("promoted creation outcome has no run")
                con.commit()
                result = self._run(existing_run)
                result["_created"] = False
                return result

            draft = con.execute(
                "SELECT * FROM study_drafts WHERE id=? AND user_id=?",
                (intent["draft_id"], intent["user_id"]),
            ).fetchone()
            if draft is None or draft["status"] != "plan_ready":
                raise InvalidTransition("draft is not ready for promotion")
            existing_run = con.execute(
                "SELECT * FROM study_runs WHERE id=? OR "
                "(user_id=? AND idempotency_key=?)",
                (
                    intent["preallocated_run_id"],
                    intent["user_id"],
                    intent["idempotency_key"],
                ),
            ).fetchone()
            if existing_run is not None:
                raise IdempotencyConflict(
                    "study run identity exists without a promotion outcome"
                )
            plan = json.loads(intent["plan_json"])
            config_version = plan.get("config_version")
            if not isinstance(config_version, str) or not config_version:
                raise FrozenPlanError("creation intent has no config version")
            checkpoint_digest = _domain_digest(
                "study_run_v5_initial_checkpoint:v1",
                {
                    "activation_id": verified["activation_id"],
                    "creation_request_id": creation_request_id,
                    "run_id": intent["preallocated_run_id"],
                },
            )
            con.execute(
                "INSERT INTO study_runs("
                "id,user_id,draft_id,idempotency_key,status,current_step,plan_json,"
                "config_version,execution_mode,created_at,updated_at,run_target_size) "
                "VALUES(?,?,?,?,'queued',NULL,?,?,?,?,?,?)",
                (
                    intent["preallocated_run_id"],
                    intent["user_id"],
                    intent["draft_id"],
                    intent["idempotency_key"],
                    intent["plan_json"],
                    config_version,
                    intent["execution_mode"],
                    now,
                    now,
                    intent["target_size"],
                ),
            )
            con.execute(
                "INSERT INTO study_run_v5_controls("
                "study_run_id,scope_id,activation_id,run_database_instance_id,"
                "authority_database_instance_id,authority_path_digest,"
                "config_version_digest,checkpoint_version,checkpoint_digest,"
                "checkpoint_revision,created_at,updated_at,activation_receipt_id,"
                "preflight_proof_digest,pricing_version_id,pricing_artifact_digest,"
                "proof_valid_until) "
                "VALUES(?,?,?,?,?,?,?,5,?,0,?,?,?,?,?,?,?)",
                (
                    intent["preallocated_run_id"],
                    verified["scope_id"],
                    verified["activation_id"],
                    intent["run_database_instance_id"],
                    verified["authority_database_instance_id"],
                    verified["authority_path_digest"],
                    intent["config_digest"],
                    checkpoint_digest,
                    now,
                    now,
                    activation_receipt_id,
                    verified["preflight_proof_digest"],
                    verified["pricing_version_id"],
                    verified["pricing_artifact_digest"],
                    verified["valid_until"],
                ),
            )
            con.execute(
                "INSERT INTO study_creation_intent_outcomes("
                "outcome_id,creation_request_id,outcome,activation_id,promotion_id,"
                "reason_code,created_at) VALUES(?,?,'promoted',?,?,NULL,?)",
                (
                    self._id(),
                    creation_request_id,
                    verified["activation_id"],
                    activation_receipt_id,
                    now,
                ),
            )
            cursor = con.execute(
                "UPDATE study_drafts SET status='confirmed',updated_at=? "
                "WHERE id=? AND user_id=? AND status='plan_ready'",
                (now, intent["draft_id"], intent["user_id"]),
            )
            if cursor.rowcount != 1:
                raise InvalidTransition("draft changed during promotion")
            self._refresh_progress_snapshot_in_transaction(
                con, intent["preallocated_run_id"], now
            )
            row = con.execute(
                "SELECT * FROM study_runs WHERE id=?",
                (intent["preallocated_run_id"],),
            ).fetchone()
            con.commit()
            result = self._run(row)
            result["_created"] = True
            return result
        except Exception:
            con.rollback()
            raise
        finally:
            con.close()

    @_claim_locked
    def claim_next(
        self,
        worker_id,
        now,
        lease_seconds,
        config_version=None,
    ) -> dict | None:
        now = self._time(now)
        lease_expires_at = self._lease_expiry(now, lease_seconds)
        if config_version is not None and (
            not isinstance(config_version, str) or not config_version.strip()
        ):
            raise ValueError("config_version must be non-empty text")
        placeholders = ",".join("?" for _ in LEASED_STATUSES)
        con = self._connect()
        try:
            con.execute("BEGIN IMMEDIATE")
            candidate = con.execute(
                f"SELECT * FROM study_runs WHERE status IN ({placeholders}) "
                "AND (? IS NULL OR config_version=?) "
                "AND (lease_owner IS NULL OR lease_expires_at IS NULL OR lease_expires_at<=?) "
                "AND (study_runs.status='cancel_requested' "
                "OR study_runs.action_required_code IS NULL) "
                "AND (study_runs.status='cancel_requested' OR NOT EXISTS (SELECT 1 FROM study_steps "
                "WHERE study_steps.study_run_id=study_runs.id "
                "AND study_steps.step_name=study_runs.current_step "
                "AND study_steps.status='retry_wait' "
                "AND study_steps.available_at>?)) "
                "ORDER BY created_at,id LIMIT 1",
                (
                    *LEASED_STATUSES,
                    config_version,
                    config_version,
                    now,
                    now,
                ),
            ).fetchone()
            if candidate is None:
                con.commit()
                return None

            old_status = candidate["status"]
            new_status = "collecting" if old_status == "queued" else old_status
            current_step = (
                "collecting"
                if old_status == "queued"
                else candidate["current_step"]
            )
            cursor = con.execute(
                f"UPDATE study_runs SET status=?,current_step=?,lease_owner=?,"
                "lease_expires_at=?,heartbeat_at=?,updated_at=? WHERE id=? AND status=? "
                f"AND status IN ({placeholders}) AND "
                "(? IS NULL OR config_version=?) AND "
                "(lease_owner IS NULL OR lease_expires_at IS NULL OR lease_expires_at<=?) "
                "AND (study_runs.status='cancel_requested' "
                "OR study_runs.action_required_code IS NULL) "
                "AND (study_runs.status='cancel_requested' OR NOT EXISTS (SELECT 1 FROM study_steps "
                "WHERE study_steps.study_run_id=study_runs.id "
                "AND study_steps.step_name=study_runs.current_step "
                "AND study_steps.status='retry_wait' "
                "AND study_steps.available_at>?))",
                (
                    new_status,
                    current_step,
                    worker_id,
                    lease_expires_at,
                    now,
                    now,
                    candidate["id"],
                    old_status,
                    *LEASED_STATUSES,
                    config_version,
                    config_version,
                    now,
                    now,
                ),
            )
            if cursor.rowcount != 1:
                con.rollback()
                return None
            row = con.execute("SELECT * FROM study_runs WHERE id=?", (candidate["id"],)).fetchone()
            self._refresh_progress_snapshot_in_transaction(
                con, candidate["id"], now
            )
            con.commit()
            result = self._run(row)
            self._claim_tokens[candidate["id"]] = (worker_id, result["heartbeat_at"])
            return result
        except Exception:
            con.rollback()
            raise
        finally:
            con.close()

    @_claim_locked
    def heartbeat(self, run_id, worker_id, now, lease_seconds) -> bool:
        now = self._time(now)
        lease_expires_at = self._lease_expiry(now, lease_seconds)
        placeholders = ",".join("?" for _ in LEASED_STATUSES)
        con = self._connect()
        try:
            con.execute("BEGIN IMMEDIATE")
            claim = self._claim_tokens.get(run_id)
            if claim is None or claim[0] != worker_id:
                con.commit()
                return False
            claim_token = claim[1]
            old_claim_reference = self._claim_reference(worker_id, claim_token)
            new_claim_reference = self._claim_reference(worker_id, now)
            cursor = con.execute(
                "UPDATE study_runs SET heartbeat_at=?,lease_expires_at=?,updated_at=? "
                "WHERE id=? AND lease_owner=? AND heartbeat_at=? AND lease_expires_at>? "
                f"AND status IN ({placeholders})",
                (
                    now,
                    lease_expires_at,
                    now,
                    run_id,
                    worker_id,
                    claim_token,
                    now,
                    *LEASED_STATUSES,
                ),
            )
            if cursor.rowcount == 1:
                con.execute(
                    "UPDATE provider_calls SET response_ref_id=? "
                    "WHERE study_run_id=? AND response_ref_type=? AND response_ref_id=?",
                    (
                        new_claim_reference,
                        run_id,
                        RESERVATION_REF_TYPE,
                        old_claim_reference,
                    ),
                )
            con.commit()
            if cursor.rowcount == 1:
                self._claim_tokens[run_id] = (worker_id, now)
                return True
            return False
        except Exception:
            con.rollback()
            raise
        finally:
            con.close()

    @staticmethod
    def _localization_source_row(con, localization_id):
        return con.execute(
            "SELECT rl.id AS localization_id,rl.report_id,rl.target_locale,"
            "rl.status,rl.source_hash,rl.translator_version,rl.attempt_count,"
            "j.study_run_id,j.report_version_id,j.version_source_hash,j.job_key,"
            "ur.id AS user_report_id,ur.user_id AS report_user_id,ur.report_json,"
            "ur.source_hash AS user_source_hash,"
            "ur.source_locale AS user_source_locale,ur.localization_schema,"
            "sr.id AS run_id,sr.user_id AS run_user_id,"
            "sr.status AS run_status,sr.report_id AS run_report_id,"
            "rv.id AS version_id,rv.report_id AS version_report_id,"
            "rv.study_run_id AS version_run_id,"
            "rv.content_json AS version_content_json,"
            "rv.source_hash AS stored_version_source_hash,"
            "rv.source_locale AS version_source_locale "
            "FROM report_localizations rl JOIN report_localization_jobs j "
            "ON j.localization_id=rl.id JOIN user_reports ur ON ur.id=rl.report_id "
            "JOIN study_runs sr ON sr.id=j.study_run_id "
            "JOIN report_versions rv ON rv.id=j.report_version_id "
            "WHERE rl.id=?",
            (localization_id,),
        ).fetchone()

    @staticmethod
    def _fail_localization_source_locked(con, localization_id, now):
        con.execute(
            "UPDATE report_localizations SET status='failed',content_json=NULL,"
            "error_code='source_integrity_failed',updated_at=? WHERE id=?",
            (now, localization_id),
        )
        con.execute(
            "UPDATE report_localization_jobs SET lease_owner=NULL,"
            "lease_expires_at=NULL,heartbeat_at=NULL WHERE localization_id=?",
            (localization_id,),
        )

    @_claim_locked
    def claim_next_localization(self, worker_id, now, lease_seconds) -> dict | None:
        """Claim one pending or stale M3 localization without reopening its run."""

        now = self._time(now)
        lease_expires_at = self._lease_expiry(now, lease_seconds)
        con = self._connect()
        try:
            con.execute("BEGIN IMMEDIATE")
            required_tables = con.execute(
                "SELECT count(*) FROM sqlite_master WHERE type='table' "
                "AND name IN ('report_localizations','user_reports')"
            ).fetchone()[0]
            if required_tables != 2:
                con.commit()
                return None
            candidate = con.execute(
                "SELECT rl.id AS localization_id "
                "FROM report_localizations rl JOIN report_localization_jobs j "
                "ON j.localization_id=rl.id "
                "WHERE rl.status='pending' "
                "AND (j.lease_owner IS NULL OR j.lease_expires_at IS NULL "
                "OR j.lease_expires_at<=?) "
                "ORDER BY rl.created_at,rl.id LIMIT 1",
                (now,),
            ).fetchone()
            if candidate is None:
                con.commit()
                return None
            source = self._localization_source_row(
                con, candidate["localization_id"]
            )
            if source is None or not localization_source_is_valid(source):
                self._fail_localization_source_locked(
                    con, candidate["localization_id"], now
                )
                con.commit()
                return {
                    "localization_id": candidate["localization_id"],
                    "integrity_error": "source_integrity_failed",
                }
            cursor = con.execute(
                "UPDATE report_localization_jobs SET lease_owner=?,lease_expires_at=?,"
                "heartbeat_at=? WHERE localization_id=? "
                "AND (lease_owner IS NULL OR lease_expires_at IS NULL "
                "OR lease_expires_at<=?)",
                (
                    worker_id, lease_expires_at, now,
                    candidate["localization_id"], now,
                ),
            )
            if cursor.rowcount != 1:
                con.rollback()
                return None
            con.execute(
                "UPDATE report_localizations SET claimed_at=?,"
                "updated_at=?,attempt_count=attempt_count+1,error_code=NULL "
                "WHERE id=? AND status='pending'",
                (now, now, candidate["localization_id"]),
            )
            row = con.execute(
                "SELECT rl.id AS localization_id,rl.report_id,rl.target_locale,"
                "rl.status,rl.source_hash,rl.translator_version,rl.attempt_count,"
                "j.study_run_id,j.report_version_id,j.version_source_hash,j.job_key,"
                "ur.report_json,rv.source_locale "
                "FROM report_localizations rl JOIN report_localization_jobs j "
                "ON j.localization_id=rl.id JOIN user_reports ur ON ur.id=rl.report_id "
                "JOIN report_versions rv ON rv.id=j.report_version_id "
                "WHERE rl.id=?",
                (candidate["localization_id"],),
            ).fetchone()
            con.commit()
            result = dict(row)
            result["report"] = json.loads(result.pop("report_json"))
            self._localization_claim_tokens[result["study_run_id"]] = (
                result["localization_id"], worker_id, now
            )
            return result
        except Exception:
            con.rollback()
            raise
        finally:
            con.close()

    @_claim_locked
    def heartbeat_localization(
        self, localization_id, worker_id, now, lease_seconds
    ) -> bool:
        now = self._time(now)
        lease_expires_at = self._lease_expiry(now, lease_seconds)
        con = self._connect()
        try:
            con.execute("BEGIN IMMEDIATE")
            owned = next(
                (
                    (run_id, claim)
                    for run_id, claim in self._localization_claim_tokens.items()
                    if claim[0] == localization_id and claim[1] == worker_id
                ),
                None,
            )
            if owned is None:
                con.commit()
                return False
            run_id, claim = owned
            claim_token = claim[2]
            old_reference = self._claim_reference(worker_id, claim_token)
            new_reference = self._claim_reference(worker_id, now)
            cursor = con.execute(
                "UPDATE report_localization_jobs SET heartbeat_at=?,lease_expires_at=? "
                "WHERE localization_id=? AND lease_owner=? AND heartbeat_at=? "
                "AND lease_expires_at>? AND EXISTS(SELECT 1 FROM report_localizations rl "
                "WHERE rl.id=localization_id AND rl.status='pending')",
                (
                    now, lease_expires_at, localization_id, worker_id,
                    claim_token, now,
                ),
            )
            if cursor.rowcount == 1:
                con.execute(
                    "UPDATE provider_calls SET response_ref_id=? WHERE study_run_id=? "
                    "AND stage=? AND response_ref_type=? AND response_ref_id=?",
                    (
                        new_reference, run_id, REPORT_LOCALIZATION_STAGE,
                        RESERVATION_REF_TYPE, old_reference,
                    ),
                )
            con.commit()
            if cursor.rowcount == 1:
                self._localization_claim_tokens[run_id] = (
                    localization_id, worker_id, now
                )
                return True
            return False
        except Exception:
            con.rollback()
            raise
        finally:
            con.close()

    def _require_provider_claim(
        self, con, run_id, stage, now, *, allow_cancel_requested=False
    ):
        """Return the live claim reference for a research step or localization."""

        if stage == REPORT_LOCALIZATION_STAGE:
            claim = self._localization_claim_tokens.get(run_id)
            if claim is None:
                raise LeaseOwnershipError(
                    "this repository instance did not claim the localization"
                )
            localization_id, worker_id, claim_token = claim
            row = con.execute(
                "SELECT 1 FROM report_localization_jobs j "
                "JOIN report_localizations rl ON rl.id=j.localization_id "
                "WHERE j.localization_id=? AND j.study_run_id=? "
                "AND j.lease_owner=? AND j.heartbeat_at=? AND j.lease_expires_at>? "
                "AND rl.status='pending'",
                (
                    localization_id, run_id, worker_id, claim_token, now,
                ),
            ).fetchone()
            if row is None:
                raise LeaseOwnershipError(
                    "worker does not own a live localization claim epoch"
                )
            source = self._localization_source_row(con, localization_id)
            if source is None or not localization_source_is_valid(source):
                self._fail_localization_source_locked(
                    con, localization_id, now
                )
                return None
            return self._claim_reference(worker_id, claim_token)

        run = con.execute(
            "SELECT status,current_step FROM study_runs WHERE id=?", (run_id,)
        ).fetchone()
        if run is None:
            raise LookupError("run not found")
        allowed_statuses = (
            LEASED_STATUSES if allow_cancel_requested else ACTIVE_STATUSES
        )
        if run["status"] not in allowed_statuses:
            raise InvalidTransition(
                f"provider call forbidden while run is {run['status']!r}"
            )
        if run["current_step"] != stage:
            raise InvalidTransition(
                f"provider stage {stage!r} is not current step {run['current_step']!r}"
            )
        claim = self._claim_tokens.get(run_id)
        if claim is None:
            raise LeaseOwnershipError("this repository instance did not claim the run")
        worker_id, claim_token = claim
        placeholders = ",".join("?" for _ in allowed_statuses)
        live = con.execute(
            "SELECT 1 FROM study_runs WHERE id=? AND lease_owner=? "
            "AND heartbeat_at=? AND lease_expires_at>? AND current_step=? "
            f"AND status IN ({placeholders})",
            (
                run_id, worker_id, claim_token, now, stage,
                *allowed_statuses,
            ),
        ).fetchone()
        if live is None:
            raise LeaseOwnershipError("worker does not own a live claim epoch")
        return self._claim_reference(worker_id, claim_token)

    @_claim_locked
    def complete_localization(
        self, localization_id, worker_id, content, now
    ) -> dict:
        """Publish validated localized content under the live job lease."""

        if not isinstance(content, dict):
            raise TypeError("localized content must be an object")
        content_json = json.dumps(
            content, ensure_ascii=False, sort_keys=True,
            separators=(",", ":"), allow_nan=False,
        )
        now = self._time(now)
        con = self._connect()
        try:
            con.execute("BEGIN IMMEDIATE")
            owned = next(
                (
                    (run_id, claim)
                    for run_id, claim in self._localization_claim_tokens.items()
                    if claim[0] == localization_id and claim[1] == worker_id
                ),
                None,
            )
            if owned is None:
                raise LeaseOwnershipError(
                    "this repository instance does not own the localization"
                )
            run_id, claim = owned
            claim_token = claim[2]
            live = con.execute(
                "SELECT 1 FROM report_localization_jobs j "
                "JOIN report_localizations rl ON rl.id=j.localization_id "
                "WHERE j.localization_id=? AND j.study_run_id=? "
                "AND j.lease_owner=? AND j.heartbeat_at=? AND j.lease_expires_at>? "
                "AND rl.status='pending'",
                (
                    localization_id, run_id, worker_id, claim_token, now,
                ),
            ).fetchone()
            if live is None:
                raise LeaseOwnershipError("worker lost the localization lease")
            source = self._localization_source_row(con, localization_id)
            if source is None or not localization_source_is_valid(source):
                self._fail_localization_source_locked(
                    con, localization_id, now
                )
                con.commit()
                self._localization_claim_tokens.pop(run_id, None)
                return {
                    "status": "failed",
                    "error_code": "source_integrity_failed",
                }
            cursor = con.execute(
                "UPDATE report_localizations SET status='ready',content_json=?,"
                "updated_at=?,error_code=NULL WHERE id=? AND status='pending'",
                (content_json, now, localization_id),
            )
            if cursor.rowcount != 1:
                raise LeaseOwnershipError("localization was already finalized")
            con.execute(
                "UPDATE report_localization_jobs SET lease_owner=NULL,"
                "lease_expires_at=NULL,heartbeat_at=NULL WHERE localization_id=?",
                (localization_id,),
            )
            con.commit()
            self._localization_claim_tokens.pop(run_id, None)
            return {"status": "ready", "content_json": content_json}
        except Exception:
            con.rollback()
            raise
        finally:
            con.close()

    @_claim_locked
    def fail_localization(
        self, localization_id, worker_id, error_code, now
    ) -> dict:
        error_code = self._safe_error_code(error_code)
        now = self._time(now)
        con = self._connect()
        try:
            con.execute("BEGIN IMMEDIATE")
            owned = next(
                (
                    (run_id, claim)
                    for run_id, claim in self._localization_claim_tokens.items()
                    if claim[0] == localization_id and claim[1] == worker_id
                ),
                None,
            )
            if owned is None:
                raise LeaseOwnershipError(
                    "this repository instance does not own the localization"
                )
            run_id, claim = owned
            cursor = con.execute(
                "UPDATE report_localizations SET status='failed',content_json=NULL,"
                "updated_at=?,error_code=? WHERE id=? AND status='pending' "
                "AND EXISTS(SELECT 1 FROM report_localization_jobs j "
                "WHERE j.localization_id=report_localizations.id "
                "AND j.study_run_id=? AND j.lease_owner=? AND j.heartbeat_at=? "
                "AND j.lease_expires_at>?)",
                (
                    now, error_code, localization_id, run_id, worker_id,
                    claim[2], now,
                ),
            )
            if cursor.rowcount != 1:
                raise LeaseOwnershipError("worker lost the localization lease")
            con.execute(
                "UPDATE report_localization_jobs SET lease_owner=NULL,"
                "lease_expires_at=NULL,heartbeat_at=NULL WHERE localization_id=?",
                (localization_id,),
            )
            con.commit()
            self._localization_claim_tokens.pop(run_id, None)
            return {"status": "failed", "error_code": error_code}
        except Exception:
            con.rollback()
            raise
        finally:
            con.close()

    @_claim_locked
    def complete_step(self, run_id, step_name, checkpoint, next_status, now) -> dict:
        now = self._time(now)
        checkpoint_json = self._checkpoint_json(checkpoint)
        con = self._connect()
        try:
            con.execute("BEGIN IMMEDIATE")
            worker_id = self._claim_tokens.get(run_id, (None,))[0]
            run, claim_token = self._require_live_claim(
                con, run_id, worker_id, now, LEASED_STATUSES, step_name
            )
            if run["status"] == "cancel_requested":
                result = self._finalize_cancelled(
                    con, run, worker_id, claim_token, now, checkpoint_json
                )
                self._refresh_progress_snapshot_in_transaction(
                    con, run_id, now
                )
                con.commit()
                self._claim_tokens.pop(run_id, None)
                return self._run(result)
            require_transition(run["status"], next_status)

            cursor = con.execute(
                "UPDATE study_runs SET status=?,current_step=?,lease_owner=NULL,"
                "lease_expires_at=NULL,heartbeat_at=NULL,error_code=NULL,updated_at=?,"
                "completed_at=CASE WHEN ? IN ('report_ready','cancelled','failed') "
                "THEN ? ELSE completed_at END "
                "WHERE id=? AND status=? AND lease_owner=? AND heartbeat_at=? "
                "AND lease_expires_at>?",
                (
                    next_status,
                    next_status,
                    now,
                    next_status,
                    now,
                    run_id,
                    run["status"],
                    worker_id,
                    claim_token,
                    now,
                ),
            )
            if cursor.rowcount != 1:
                raise LeaseOwnershipError("worker lost the lease")
            step_id = self._id()
            step_key = f"{run_id}:{step_name}"
            con.execute(
                "INSERT INTO study_steps("
                "id,study_run_id,step_name,status,idempotency_key,checkpoint_json,"
                "attempt_count,created_at,updated_at) "
                "VALUES(?,?,?,'completed',?,?,1,?,?) "
                "ON CONFLICT(study_run_id,step_name) DO UPDATE SET "
                "status='completed',checkpoint_json=excluded.checkpoint_json,"
                "attempt_count=study_steps.attempt_count+1,available_at=NULL,"
                "error_code=NULL,updated_at=excluded.updated_at",
                (step_id, run_id, step_name, step_key, checkpoint_json, now, now),
            )
            row = con.execute("SELECT * FROM study_runs WHERE id=?", (run_id,)).fetchone()
            self._refresh_progress_snapshot_in_transaction(
                con, run_id, now
            )
            con.commit()
            self._claim_tokens.pop(run_id, None)
            return self._run(row)
        except Exception:
            con.rollback()
            raise
        finally:
            con.close()

    @staticmethod
    def _checkpoint_json(checkpoint) -> str:
        if not isinstance(checkpoint, dict):
            raise TypeError("checkpoint must be a dict")
        return json.dumps(
            checkpoint, ensure_ascii=False, sort_keys=True, separators=(",", ":")
        )

    @staticmethod
    def _persona_dimensions_json(dimensions) -> str:
        if not isinstance(dimensions, (list, tuple)):
            raise TypeError("persona dimensions must be a list or tuple")
        if len(dimensions) > 8:
            raise ValueError("persona dimensions must contain at most 8 items")
        required = {
            "key",
            "label",
            "description",
            "value_type",
            "evidence_rule",
            "allow_na",
        }
        normalized = []
        seen_keys = set()
        for item in dimensions:
            if not isinstance(item, dict) or set(item) != required:
                raise ValueError("persona dimension has invalid fields")
            key = item["key"]
            if (
                not isinstance(key, str)
                or re.fullmatch(r"[a-z][a-z0-9_]{0,63}", key) is None
                or key in seen_keys
            ):
                raise ValueError("persona dimension key is unsafe or duplicated")
            seen_keys.add(key)
            for field in ("label", "description", "evidence_rule"):
                if not isinstance(item[field], str) or not item[field].strip():
                    raise ValueError(f"persona dimension {field} must be non-empty")
            if item["value_type"] not in {
                "single_label",
                "multi_label",
                "short_text",
            }:
                raise ValueError("persona dimension value_type is unsupported")
            if item["allow_na"] is not True:
                raise ValueError("persona dimensions must allow NA")
            normalized.append(dict(item))
        return json.dumps(
            normalized,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        )

    @_claim_locked
    def save_persona_dimension_schema(
        self, run_id, dimensions, now
    ) -> dict:
        """Freeze one canonical dynamic Persona schema for a collecting Run."""

        now = self._time(now)
        dimensions_json = self._persona_dimensions_json(dimensions)
        schema_hash = hashlib.sha256(
            dimensions_json.encode("utf-8")
        ).hexdigest()
        con = self._connect()
        try:
            con.execute("BEGIN IMMEDIATE")
            worker_id = self._claim_tokens.get(run_id, (None,))[0]
            run, _claim_token = self._require_live_claim(
                con,
                run_id,
                worker_id,
                now,
                LEASED_STATUSES,
                current_step="collecting",
            )
            if run["status"] != "collecting":
                raise InvalidTransition(
                    "persona dimension schema requires collecting status"
                )
            existing = con.execute(
                "SELECT * FROM study_persona_dimension_schemas "
                "WHERE study_run_id=?",
                (run_id,),
            ).fetchone()
            if existing is not None:
                if (
                    existing["schema_hash"] != schema_hash
                    or existing["dimensions_json"] != dimensions_json
                ):
                    raise FrozenPlanMismatch(
                        "persona dimension schema is already frozen"
                    )
                con.commit()
                result = dict(existing)
                result["dimensions"] = json.loads(result["dimensions_json"])
                return result
            con.execute(
                "INSERT INTO study_persona_dimension_schemas("
                "study_run_id,schema_version,dimensions_json,schema_hash,created_at"
                ") VALUES(?,1,?,?,?)",
                (run_id, dimensions_json, schema_hash, now),
            )
            row = con.execute(
                "SELECT * FROM study_persona_dimension_schemas "
                "WHERE study_run_id=?",
                (run_id,),
            ).fetchone()
            con.commit()
            result = dict(row)
            result["dimensions"] = json.loads(result["dimensions_json"])
            return result
        except Exception:
            con.rollback()
            raise
        finally:
            con.close()

    @staticmethod
    def _study_profile_values(
        dimension_values,
        dimensions,
        allowed_evidence_refs,
    ) -> str:
        if not isinstance(dimension_values, (list, tuple)):
            raise TypeError("dimension_values must be a list or tuple")
        if not isinstance(allowed_evidence_refs, tuple) or any(
            not isinstance(ref, str) or not ref
            for ref in allowed_evidence_refs
        ):
            raise TypeError(
                "allowed_evidence_refs must be a tuple of non-empty strings"
            )
        if len(allowed_evidence_refs) != len(set(allowed_evidence_refs)):
            raise ValueError("allowed_evidence_refs must be unique")
        dimension_by_key = {
            item["key"]: item
            for item in dimensions
            if isinstance(item, dict) and isinstance(item.get("key"), str)
        }
        if len(dimension_by_key) != len(dimensions):
            raise ValueError("frozen persona dimensions are invalid")
        values_by_key = {}
        required = {
            "dimension_key",
            "value",
            "status",
            "confidence",
            "evidence_refs",
        }
        allowed = set(allowed_evidence_refs)
        for item in dimension_values:
            if not isinstance(item, dict) or set(item) != required:
                raise ValueError("dimension value fields are invalid")
            key = item["dimension_key"]
            if key not in dimension_by_key or key in values_by_key:
                raise ValueError("dimension value key is invalid or duplicated")
            status = item["status"]
            confidence = item["confidence"]
            refs = item["evidence_refs"]
            if (
                status not in {"evidenced", "NA"}
                or confidence not in {"low", "medium", "high"}
                or not isinstance(refs, (list, tuple))
                or any(not isinstance(ref, str) or not ref for ref in refs)
                or len(refs) != len(set(refs))
            ):
                raise ValueError("dimension evidence metadata is invalid")
            value = item["value"]
            value_type = dimension_by_key[key]["value_type"]
            if status == "NA":
                if value is not None or refs:
                    raise ValueError("NA dimension cannot carry value or evidence")
            else:
                if not refs or not set(refs) <= allowed:
                    raise ValueError("dimension cites evidence outside its candidate")
                if value_type == "multi_label":
                    if (
                        not isinstance(value, (list, tuple))
                        or not value
                        or any(
                            not isinstance(label, str) or not label.strip()
                            for label in value
                        )
                    ):
                        raise ValueError("multi-label dimension value is invalid")
                    value = list(dict.fromkeys(label.strip() for label in value))
                elif not isinstance(value, str) or not value.strip():
                    raise ValueError("text dimension value is invalid")
                else:
                    value = value.strip()
            values_by_key[key] = {
                "dimension_key": key,
                "value": value,
                "status": status,
                "confidence": confidence,
                "evidence_refs": list(refs),
            }
        if set(values_by_key) != set(dimension_by_key):
            raise ValueError("dimension values do not match the frozen schema")
        ordered = [
            values_by_key[dimension["key"]] for dimension in dimensions
        ]
        return json.dumps(
            ordered,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        )

    @_claim_locked
    def upsert_study_persona_profile(
        self,
        run_id,
        source_account_id,
        persona_id,
        persona_version_id,
        discovered_sequence,
        evidence_depth,
        cohort_eligibility,
        dimension_values,
        allowed_evidence_refs,
        now,
    ) -> dict:
        """Persist Study-specific dimensions outside the global Persona."""

        for field_name, value in (
            ("source_account_id", source_account_id),
            ("persona_id", persona_id),
            ("persona_version_id", persona_version_id),
        ):
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{field_name} must be non-empty")
        if discovered_sequence is not None and (
            type(discovered_sequence) is not int or discovered_sequence <= 0
        ):
            raise ValueError(
                "discovered_sequence must be positive or omitted"
            )
        if evidence_depth not in {"thin", "moderate", "rich"}:
            raise ValueError("evidence_depth is invalid")
        if cohort_eligibility not in {
            "evidenced",
            "unknown",
            "contradicted",
        }:
            raise ValueError("cohort_eligibility is invalid")
        now = self._time(now)
        con = self._connect()
        try:
            con.execute("BEGIN IMMEDIATE")
            worker_id = self._claim_tokens.get(run_id, (None,))[0]
            run, _claim_token = self._require_live_claim(
                con,
                run_id,
                worker_id,
                now,
                LEASED_STATUSES,
                current_step="collecting",
            )
            if run["status"] != "collecting":
                raise InvalidTransition(
                    "Study Persona profile requires collecting status"
                )
            schema = con.execute(
                "SELECT dimensions_json FROM study_persona_dimension_schemas "
                "WHERE study_run_id=?",
                (run_id,),
            ).fetchone()
            if schema is None:
                raise FrozenPlanMismatch(
                    "Persona dimension schema is not frozen"
                )
            dimensions = json.loads(schema["dimensions_json"])
            values_json = self._study_profile_values(
                dimension_values,
                dimensions,
                allowed_evidence_refs,
            )
            allowed_json = json.dumps(
                list(allowed_evidence_refs),
                ensure_ascii=False,
                separators=(",", ":"),
                allow_nan=False,
            )
            candidate = con.execute(
                "SELECT accepted_persona_id,audit_json FROM study_candidates "
                "WHERE study_run_id=? AND source_platform='rednote' "
                "AND source_account_id=? AND filter_status='accepted'",
                (run_id, source_account_id),
            ).fetchone()
            if candidate is None or candidate["accepted_persona_id"] != persona_id:
                raise ValueError("Study profile does not match an accepted candidate")
            try:
                audit = json.loads(candidate["audit_json"])
                audited_refs = audit["allowed_evidence_refs"]
            except (TypeError, KeyError, json.JSONDecodeError):
                raise ValueError(
                    "candidate audit has no Evidence boundary"
                ) from None
            if (
                not isinstance(audited_refs, list)
                or not set(allowed_evidence_refs) <= set(audited_refs)
            ):
                raise ValueError("Study profile Evidence is outside candidate audit")
            version = con.execute(
                "SELECT v.persona_id,p.source_platform,p.source_account_id,"
                "p.source_origin FROM persona_versions v "
                "JOIN personas p ON p.id=v.persona_id WHERE v.id=?",
                (persona_version_id,),
            ).fetchone()
            if (
                version is None
                or version["persona_id"] != persona_id
                or version["source_platform"] != "rednote"
                or version["source_account_id"] != source_account_id
                or version["source_origin"] != "realtime"
            ):
                raise ValueError("Persona Version does not match this candidate")
            existing = con.execute(
                "SELECT * FROM study_persona_profiles WHERE study_run_id=? "
                "AND source_account_id=?",
                (run_id, source_account_id),
            ).fetchone()
            if existing is not None:
                if discovered_sequence is None:
                    discovered_sequence = existing["discovered_sequence"]
            elif discovered_sequence is None:
                discovered_sequence = con.execute(
                    "SELECT COALESCE(MAX(discovered_sequence),0)+1 "
                    "FROM study_persona_profiles WHERE study_run_id=?",
                    (run_id,),
                ).fetchone()[0]
            if (
                existing is not None
                and existing["discovered_sequence"] != discovered_sequence
            ):
                raise ValueError("discovered_sequence is immutable")
            profile_id = existing["id"] if existing is not None else self._id()
            con.execute(
                "INSERT INTO study_persona_profiles("
                "id,study_run_id,source_account_id,persona_id,"
                "persona_version_id,discovered_sequence,evidence_depth,"
                "cohort_eligibility,dimension_values_json,"
                "allowed_evidence_refs_json,created_at,updated_at"
                ") VALUES(?,?,?,?,?,?,?,?,?,?,?,?) "
                "ON CONFLICT(study_run_id,source_account_id) DO UPDATE SET "
                "persona_id=excluded.persona_id,"
                "persona_version_id=excluded.persona_version_id,"
                "evidence_depth=excluded.evidence_depth,"
                "cohort_eligibility=excluded.cohort_eligibility,"
                "dimension_values_json=excluded.dimension_values_json,"
                "allowed_evidence_refs_json=excluded.allowed_evidence_refs_json,"
                "updated_at=excluded.updated_at",
                (
                    profile_id,
                    run_id,
                    source_account_id,
                    persona_id,
                    persona_version_id,
                    discovered_sequence,
                    evidence_depth,
                    cohort_eligibility,
                    values_json,
                    allowed_json,
                    now,
                    now,
                ),
            )
            row = con.execute(
                "SELECT * FROM study_persona_profiles WHERE id=?",
                (profile_id,),
            ).fetchone()
            con.commit()
            result = dict(row)
            result["dimension_values"] = json.loads(
                result["dimension_values_json"]
            )
            result["allowed_evidence_refs"] = json.loads(
                result["allowed_evidence_refs_json"]
            )
            return result
        except Exception:
            con.rollback()
            raise
        finally:
            con.close()

    def list_provisional_panel_members(
        self, run_id: str, limit: int
    ) -> list[dict]:
        if not isinstance(run_id, str) or not run_id.strip():
            raise ValueError("run_id must be non-empty")
        if type(limit) is not int or not 1 <= limit <= 200:
            raise ValueError("limit must be between 1 and 200")
        con = self._connect()
        try:
            rows = con.execute(
                "SELECT * FROM study_persona_profiles "
                "WHERE study_run_id=? ORDER BY discovered_sequence,id LIMIT ?",
                (run_id, limit),
            ).fetchall()
            result = []
            for row in rows:
                item = dict(row)
                item["dimension_values"] = json.loads(
                    item["dimension_values_json"]
                )
                item["allowed_evidence_refs"] = json.loads(
                    item["allowed_evidence_refs_json"]
                )
                result.append(item)
            return result
        finally:
            con.close()

    @staticmethod
    def _safe_error_code(error_code) -> str:
        if not isinstance(error_code, str) or re.fullmatch(
            r"[a-z][a-z0-9_]{0,63}", error_code
        ) is None:
            raise ValueError("error_code must be a structured safe identifier")
        return error_code

    def _require_live_claim(
        self,
        con,
        run_id,
        worker_id,
        now,
        allowed_statuses,
        current_step=None,
    ):
        claim = self._claim_tokens.get(run_id)
        if claim is None or claim[0] != worker_id:
            raise LeaseOwnershipError("this repository instance does not own the run")
        claim_token = claim[1]
        placeholders = ",".join("?" for _ in allowed_statuses)
        row = con.execute(
            "SELECT * FROM study_runs WHERE id=? AND lease_owner=? "
            "AND heartbeat_at=? AND lease_expires_at>? "
            f"AND status IN ({placeholders})",
            (run_id, worker_id, claim_token, now, *allowed_statuses),
        ).fetchone()
        if row is None:
            raise LeaseOwnershipError("worker does not own a live claim epoch")
        if current_step is not None and row["current_step"] != current_step:
            raise InvalidTransition(
                f"cannot update step {current_step!r}; current step is {row['current_step']!r}"
            )
        return row, claim_token

    @_claim_locked
    def next_incomplete_step(self, run_id, worker_id, now) -> dict | None:
        """Return the current claimed step and its last durable checkpoint."""
        now = self._time(now)
        con = self._connect()
        try:
            run, _claim_token = self._require_live_claim(
                con, run_id, worker_id, now, LEASED_STATUSES
            )
            step_name = run["current_step"]
            if step_name is None:
                return None
            row = con.execute(
                "SELECT * FROM study_steps WHERE study_run_id=? AND step_name=?",
                (run_id, step_name),
            ).fetchone()
            if row is None:
                return {
                    "step_name": step_name,
                    "status": "pending",
                    "checkpoint": None,
                    "checkpoint_json": None,
                    "attempt_count": 0,
                    "available_at": None,
                    "error_code": None,
                }
            result = dict(row)
            result["checkpoint"] = (
                json.loads(result["checkpoint_json"])
                if result["checkpoint_json"] is not None
                else None
            )
            if result["status"] == "completed":
                return None
            return result
        finally:
            con.close()

    @_claim_locked
    def save_step_checkpoint(
        self, run_id, step_name, checkpoint, now
    ) -> dict:
        """Persist an in-flight checkpoint under the live collecting claim.

        Existing step status and attempt count are never changed. The first
        checkpoint creates the durable ``running`` row with zero attempts;
        later writes only replace its canonical checkpoint and ``updated_at``.
        """

        now = self._time(now)
        checkpoint_json = self._checkpoint_json(checkpoint)
        con = self._connect()
        try:
            con.execute("BEGIN IMMEDIATE")
            worker_id = self._claim_tokens.get(run_id, (None,))[0]
            run, _claim_token = self._require_live_claim(
                con, run_id, worker_id, now, LEASED_STATUSES
            )
            if run["status"] != "collecting":
                raise InvalidTransition(
                    "running collection checkpoint requires collecting status"
                )
            if run["current_step"] != step_name or step_name != "collecting":
                raise InvalidTransition(
                    "running checkpoint does not match the collecting step"
                )

            existing = con.execute(
                "SELECT * FROM study_steps WHERE study_run_id=? AND step_name=?",
                (run_id, step_name),
            ).fetchone()
            if existing is None:
                con.execute(
                    "INSERT INTO study_steps("
                    "id,study_run_id,step_name,status,idempotency_key,"
                    "checkpoint_json,attempt_count,created_at,updated_at) "
                    "VALUES(?,?,?,'running',?,?,0,?,?)",
                    (
                        self._id(),
                        run_id,
                        step_name,
                        f"{run_id}:{step_name}",
                        checkpoint_json,
                        now,
                        now,
                    ),
                )
            else:
                if existing["status"] not in {
                    "pending",
                    "running",
                    "retry_wait",
                }:
                    raise InvalidTransition(
                        "terminal step checkpoint cannot be replaced"
                    )
                cursor = con.execute(
                    "UPDATE study_steps SET checkpoint_json=?,updated_at=? "
                    "WHERE id=? AND status=? AND attempt_count=?",
                    (
                        checkpoint_json,
                        now,
                        existing["id"],
                        existing["status"],
                        existing["attempt_count"],
                    ),
                )
                if cursor.rowcount != 1:
                    raise InvalidTransition(
                        "step changed while saving its checkpoint"
                    )
            row = con.execute(
                "SELECT * FROM study_steps WHERE study_run_id=? AND step_name=?",
                (run_id, step_name),
            ).fetchone()
            self._refresh_progress_snapshot_in_transaction(
                con, run_id, now
            )
            con.commit()
            result = dict(row)
            result["checkpoint"] = json.loads(result["checkpoint_json"])
            return result
        except Exception:
            con.rollback()
            raise
        finally:
            con.close()

    @staticmethod
    def _candidate_json(value, field_name, *, required_object=False) -> str | None:
        """Return canonical candidate JSON after excluding secrets and user output."""

        if value is None and not required_object:
            return None
        if required_object and not isinstance(value, dict):
            raise TypeError(f"{field_name} must be a dict")
        forbidden_keys = {
            "access_token",
            "api_key",
            "authorization",
            "bearer",
            "client_secret",
            "cookie",
            "cookies",
            "credential",
            "credentials",
            "deepseek_key",
            "header",
            "headers",
            "password",
            "raw_response",
            "secret",
            "token",
            "user_output",
        }

        def validate(item) -> None:
            if isinstance(item, dict):
                for key, child in item.items():
                    if not isinstance(key, str):
                        raise ValueError(f"{field_name} keys must be strings")
                    if key.casefold() in forbidden_keys:
                        raise ValueError(f"{field_name} contains a forbidden key")
                    validate(child)
            elif isinstance(item, (list, tuple)):
                for child in item:
                    validate(child)
            elif isinstance(item, float) and not math.isfinite(item):
                raise ValueError(f"{field_name} contains a non-finite number")
            elif item is not None and type(item) not in {str, int, float, bool}:
                raise TypeError(f"{field_name} contains a non-JSON value")

        validate(value)
        return json.dumps(
            value,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        )

    @_claim_locked
    def record_study_candidate(
        self,
        run_id,
        source_account_id,
        account_snapshot_id,
        filter_status,
        reason_code,
        audit,
        ephemeral_body,
        accepted_persona_id,
        config,
        now,
    ) -> dict:
        """Upsert one short-lived REDnote candidate under the live collector claim."""

        if not isinstance(source_account_id, str) or not source_account_id.strip():
            raise ValueError("source_account_id must be a non-empty string")
        if filter_status not in {"accepted", "rejected", "ambiguous"}:
            raise ValueError("unsupported candidate filter status")
        reason_code = self._safe_error_code(reason_code)
        if filter_status == "accepted" and not accepted_persona_id:
            raise ValueError("accepted candidate requires a persona")
        if filter_status != "accepted" and accepted_persona_id is not None:
            raise ValueError("only accepted candidates may link a persona")
        audit_json = self._candidate_json(audit, "audit", required_object=True)
        ephemeral_body_json = self._candidate_json(
            ephemeral_body, "ephemeral_body"
        )
        now = self._time(now)
        try:
            candidate_days = config.retention.candidate_days
        except AttributeError as exc:
            raise ValueError("candidate retention requires versioned config") from exc
        if type(candidate_days) is not int or candidate_days <= 0:
            raise ValueError("candidate retention days must be a positive integer")
        expiry = self._datetime(now) + timedelta(days=candidate_days)
        expires_at = expiry.isoformat(
            timespec="microseconds" if expiry.microsecond else "seconds"
        ).replace("+00:00", "Z")

        con = self._connect()
        try:
            con.execute("BEGIN IMMEDIATE")
            worker_id = self._claim_tokens.get(run_id, (None,))[0]
            run, _claim_token = self._require_live_claim(
                con,
                run_id,
                worker_id,
                now,
                LEASED_STATUSES,
                current_step="collecting",
            )
            if run["status"] != "collecting":
                raise InvalidTransition(
                    "candidate audit requires active collecting status"
                )
            if run["execution_mode"] not in {"production", "integration"}:
                raise InvalidTransition(
                    "formal study candidates require a real collection mode"
                )
            if account_snapshot_id is not None:
                snapshot = con.execute(
                    "SELECT source_platform,source_type,source_object_id "
                    "FROM source_snapshots WHERE id=?",
                    (account_snapshot_id,),
                ).fetchone()
                if (
                    snapshot is None
                    or snapshot["source_platform"] != "rednote"
                    or snapshot["source_type"] != "account"
                    or snapshot["source_object_id"] != source_account_id
                ):
                    raise ValueError("account snapshot does not match candidate")
            if accepted_persona_id is not None:
                persona = con.execute(
                    "SELECT persona_type,source_platform,source_account_id,"
                    "source_origin FROM personas WHERE id=?",
                    (accepted_persona_id,),
                ).fetchone()
                if (
                    persona is None
                    or persona["persona_type"] != "real"
                    or persona["source_platform"] != "rednote"
                    or persona["source_account_id"] != source_account_id
                    or persona["source_origin"] != "realtime"
                ):
                    raise ValueError("accepted persona does not match candidate")
            existing = con.execute(
                "SELECT id FROM study_candidates WHERE study_run_id=? "
                "AND source_platform='rednote' AND source_account_id=?",
                (run_id, source_account_id),
            ).fetchone()
            candidate_id = existing["id"] if existing is not None else self._id()
            con.execute(
                "INSERT INTO study_candidates("
                "id,study_run_id,source_platform,source_account_id,"
                "account_snapshot_id,filter_status,filter_reason_code,"
                "audit_json,ephemeral_body_json,accepted_persona_id,expires_at) "
                "VALUES(?,?,'rednote',?,?,?,?,?,?,?,?) "
                "ON CONFLICT(study_run_id,source_platform,source_account_id) "
                "DO UPDATE SET account_snapshot_id=excluded.account_snapshot_id,"
                "filter_status=excluded.filter_status,"
                "filter_reason_code=excluded.filter_reason_code,"
                "audit_json=excluded.audit_json,"
                "ephemeral_body_json=excluded.ephemeral_body_json,"
                "accepted_persona_id=excluded.accepted_persona_id,"
                "expires_at=excluded.expires_at",
                (
                    candidate_id,
                    run_id,
                    source_account_id,
                    account_snapshot_id,
                    filter_status,
                    reason_code,
                    audit_json,
                    ephemeral_body_json,
                    accepted_persona_id,
                    expires_at,
                ),
            )
            row = con.execute(
                "SELECT * FROM study_candidates WHERE id=?", (candidate_id,)
            ).fetchone()
            con.commit()
            result = dict(row)
            result["audit"] = json.loads(result["audit_json"])
            result["ephemeral_body"] = (
                json.loads(result["ephemeral_body_json"])
                if result["ephemeral_body_json"] is not None
                else None
            )
            return result
        except Exception:
            con.rollback()
            raise
        finally:
            con.close()

    def is_cancel_requested(self, run_id) -> bool:
        con = self._connect()
        try:
            row = con.execute(
                "SELECT status FROM study_runs WHERE id=?", (run_id,)
            ).fetchone()
            return row is not None and row["status"] == "cancel_requested"
        finally:
            con.close()

    @_claim_locked
    def get_claimed_run_plan(self, run_id, expected_stage, now) -> dict:
        """Read a frozen plan only through this repository's live claim epoch."""

        if not isinstance(run_id, str) or not run_id.strip():
            raise ValueError("run_id must be a non-empty string")
        if not isinstance(expected_stage, str) or not expected_stage.strip():
            raise ValueError("expected_stage must be a non-empty string")
        now = self._time(now)
        con = self._connect()
        try:
            row = con.execute(
                "SELECT status,current_step,plan_json,lease_owner,"
                "lease_expires_at,heartbeat_at FROM study_runs WHERE id=?",
                (run_id,),
            ).fetchone()
            if row is None:
                raise LookupError("run not found")
            claim = self._claim_tokens.get(run_id)
            if claim is None:
                raise LeaseOwnershipError(
                    "this repository instance has no live run claim"
                )
            worker_id, claim_token = claim
            if (
                row["status"] != expected_stage
                or row["current_step"] != expected_stage
                or row["lease_owner"] != worker_id
                or row["heartbeat_at"] != claim_token
                or row["lease_expires_at"] is None
                or self._datetime(row["lease_expires_at"])
                <= self._datetime(now)
            ):
                raise LeaseOwnershipError(
                    "run plan is not authorized by the live stage claim"
                )
            try:
                plan = json.loads(row["plan_json"])
            except (TypeError, json.JSONDecodeError):
                raise FrozenPlanError("run has no valid frozen plan") from None
            if not isinstance(plan, dict):
                raise FrozenPlanError("run frozen plan must be an object")
            return plan
        finally:
            con.close()

    @_claim_locked
    def list_collection_asset_ids(self, run_id: str) -> dict[str, list[str]]:
        """Project durable same-run assets for screening validation."""

        con = self._connect()
        try:
            observations = [
                row["id"]
                for row in con.execute(
                    "SELECT id FROM study_source_observations "
                    "WHERE study_run_id=? ORDER BY id",
                    (run_id,),
                ).fetchall()
            ]
            personas = [
                row["accepted_persona_id"]
                for row in con.execute(
                    "SELECT accepted_persona_id FROM study_candidates "
                    "WHERE study_run_id=? AND filter_status='accepted' "
                    "ORDER BY accepted_persona_id",
                    (run_id,),
                ).fetchall()
            ]
            if any(persona_id is None for persona_id in personas):
                raise ValueError(
                    "accepted candidate is missing its persona"
                )
            return {
                "observation_ids": observations,
                "persona_ids": personas,
            }
        finally:
            con.close()

    @_claim_locked
    def validate_collection_assets(
        self, run_id, observation_ids, persona_ids, now
    ) -> dict:
        """Validate the exact realtime assets handed from collecting to screening."""

        def normalize_ids(values, field_name):
            if not isinstance(values, (list, tuple)):
                raise TypeError(f"{field_name} must be a list or tuple")
            normalized = []
            for value in values:
                if not isinstance(value, str) or not value.strip():
                    raise ValueError(
                        f"{field_name} must contain non-empty strings"
                    )
                normalized.append(value)
            if len(normalized) != len(set(normalized)):
                raise ValueError(f"{field_name} must not contain duplicates")
            return sorted(normalized)

        expected_observations = normalize_ids(
            observation_ids, "observation_ids"
        )
        expected_personas = normalize_ids(persona_ids, "persona_ids")
        now = self._time(now)
        con = self._connect()
        try:
            con.execute("BEGIN")
            worker_id = self._claim_tokens.get(run_id, (None,))[0]
            try:
                run, _claim_token = self._require_live_claim(
                    con,
                    run_id,
                    worker_id,
                    now,
                    LEASED_STATUSES,
                    current_step="screening",
                )
            except InvalidTransition:
                raise LeaseOwnershipError(
                    "collection assets require a live screening claim"
                ) from None
            if run["status"] != "screening":
                raise LeaseOwnershipError(
                    "collection assets require a live screening claim"
                )
            if run["execution_mode"] not in {"production", "integration"}:
                raise ValueError(
                    "formal collection assets require a real collection mode"
                )

            observation_rows = con.execute(
                "SELECT id,source_snapshot_id FROM study_source_observations "
                "WHERE study_run_id=? ORDER BY id",
                (run_id,),
            ).fetchall()
            actual_observations = [row["id"] for row in observation_rows]
            if actual_observations != expected_observations:
                raise ValueError(
                    "collection checkpoint observation_ids do not match the run"
                )

            candidate_rows = con.execute(
                "SELECT accepted_persona_id,source_account_id,account_snapshot_id "
                "FROM study_candidates WHERE study_run_id=? "
                "AND filter_status='accepted' ORDER BY accepted_persona_id",
                (run_id,),
            ).fetchall()
            if any(row["accepted_persona_id"] is None for row in candidate_rows):
                raise ValueError("accepted candidate is missing its persona")
            actual_personas = [
                row["accepted_persona_id"] for row in candidate_rows
            ]
            if actual_personas != expected_personas:
                raise ValueError(
                    "collection checkpoint persona_ids do not match accepted candidates"
                )

            observed_snapshots = {
                row["source_snapshot_id"] for row in observation_rows
            }
            candidate_by_persona = {
                row["accepted_persona_id"]: row for row in candidate_rows
            }
            for persona_id in actual_personas:
                candidate = candidate_by_persona[persona_id]
                if (
                    candidate["account_snapshot_id"] is not None
                    and candidate["account_snapshot_id"] not in observed_snapshots
                ):
                    raise ValueError(
                        "accepted candidate account snapshot is not observed by the run"
                    )
                persona = con.execute(
                    "SELECT persona_type,source_platform,source_account_id,"
                    "source_origin,availability_status FROM personas WHERE id=?",
                    (persona_id,),
                ).fetchone()
                if (
                    persona is None
                    or persona["persona_type"] != "real"
                    or persona["source_platform"] != "rednote"
                    or persona["source_origin"] != "realtime"
                    or persona["availability_status"] != "active"
                    or persona["source_account_id"]
                    != candidate["source_account_id"]
                ):
                    raise ValueError(
                        "accepted persona is not an active realtime REDnote persona"
                    )
                attributed_evidence = con.execute(
                    "SELECT 1 FROM persona_versions version "
                    "JOIN persona_version_evidence pve "
                    "ON pve.persona_version_id=version.id "
                    "JOIN evidence_items evidence ON evidence.id=pve.evidence_id "
                    "JOIN source_snapshots source "
                    "ON source.id=evidence.source_snapshot_id "
                    "JOIN study_source_observations observation "
                    "ON observation.source_snapshot_id=evidence.source_snapshot_id "
                    "WHERE version.persona_id=? "
                    "AND evidence.evidence_type='person_expression' "
                    "AND source.source_type IN ('post','comment','reply') "
                    "AND source.author_source_account_id=? "
                    "AND evidence.attributed_source_account_id=? "
                    "AND observation.study_run_id=? LIMIT 1",
                    (
                        persona_id,
                        persona["source_account_id"],
                        persona["source_account_id"],
                        run_id,
                    ),
                ).fetchone()
                if attributed_evidence is None:
                    raise ValueError(
                        "accepted persona has no attributable evidence from this run"
                    )
            con.commit()
            return {
                "observation_count": len(actual_observations),
                "observation_ids": actual_observations,
                "persona_count": len(actual_personas),
                "persona_ids": actual_personas,
            }
        except Exception:
            con.rollback()
            raise
        finally:
            con.close()

    @_claim_locked
    def authorize_step_start(self, run_id, step_name, worker_id, now) -> bool:
        """Linearize handler dispatch against cancellation in a short transaction."""
        now = self._time(now)
        con = self._connect()
        try:
            con.execute("BEGIN IMMEDIATE")
            run, _claim_token = self._require_live_claim(
                con, run_id, worker_id, now, LEASED_STATUSES, step_name
            )
            authorized = run["status"] in ACTIVE_STATUSES
            con.commit()
            return authorized
        except Exception:
            con.rollback()
            raise
        finally:
            con.close()

    def _upsert_step_outcome(
        self,
        con,
        run_id,
        step_name,
        status,
        checkpoint_json,
        now,
        available_at,
        error_code,
    ) -> None:
        con.execute(
            "INSERT INTO study_steps("
            "id,study_run_id,step_name,status,idempotency_key,checkpoint_json,"
            "attempt_count,available_at,error_code,created_at,updated_at) "
            "VALUES(?,?,?,?,?,?,1,?,?,?,?) "
            "ON CONFLICT(study_run_id,step_name) DO UPDATE SET "
            "status=excluded.status,checkpoint_json=excluded.checkpoint_json,"
            "attempt_count=study_steps.attempt_count+1,"
            "available_at=excluded.available_at,error_code=excluded.error_code,"
            "updated_at=excluded.updated_at",
            (
                self._id(),
                run_id,
                step_name,
                status,
                f"{run_id}:{step_name}",
                checkpoint_json,
                available_at,
                error_code,
                now,
                now,
            ),
        )

    def _finalize_cancelled(
        self,
        con,
        run,
        worker_id,
        claim_token,
        now,
        checkpoint_json=None,
    ):
        step_name = run["current_step"]
        if step_name is not None:
            if checkpoint_json is None:
                existing = con.execute(
                    "SELECT checkpoint_json FROM study_steps "
                    "WHERE study_run_id=? AND step_name=?",
                    (run["id"], step_name),
                ).fetchone()
                checkpoint_json = (
                    existing["checkpoint_json"]
                    if existing is not None and existing["checkpoint_json"] is not None
                    else "{}"
                )
            self._upsert_step_outcome(
                con, run["id"], step_name, "cancelled", checkpoint_json,
                now, None, "cancelled"
            )
        cursor = con.execute(
            "UPDATE study_runs SET status='cancelled',current_step='cancelled',"
            "lease_owner=NULL,lease_expires_at=NULL,heartbeat_at=NULL,"
            "error_code=NULL,updated_at=?,completed_at=? WHERE id=? "
            "AND status='cancel_requested' AND current_step IS ? "
            "AND lease_owner=? AND heartbeat_at=? AND lease_expires_at>?",
            (
                now, now, run["id"], step_name, worker_id, claim_token, now,
            ),
        )
        if cursor.rowcount != 1:
            raise LeaseOwnershipError("worker lost the lease")
        return con.execute(
            "SELECT * FROM study_runs WHERE id=?", (run["id"],)
        ).fetchone()

    @_claim_locked
    def mark_step_retry(
        self,
        run_id,
        step_name,
        checkpoint,
        available_at,
        error_code,
        now,
    ) -> dict:
        now = self._time(now)
        available_at = self._time(available_at)
        checkpoint_json = self._checkpoint_json(checkpoint)
        error_code = self._safe_error_code(error_code)
        con = self._connect()
        try:
            con.execute("BEGIN IMMEDIATE")
            run, claim_token = self._require_live_claim(
                con, run_id, self._claim_tokens.get(run_id, (None,))[0], now,
                LEASED_STATUSES, step_name
            )
            worker_id = run["lease_owner"]
            if run["status"] == "cancel_requested":
                result = self._finalize_cancelled(
                    con, run, worker_id, claim_token, now, checkpoint_json
                )
                self._refresh_progress_snapshot_in_transaction(
                    con, run_id, now
                )
                con.commit()
                self._claim_tokens.pop(run_id, None)
                return self._run(result)
            self._upsert_step_outcome(
                con, run_id, step_name, "retry_wait", checkpoint_json,
                now, available_at, error_code
            )
            cursor = con.execute(
                "UPDATE study_runs SET lease_owner=NULL,lease_expires_at=NULL,"
                "heartbeat_at=NULL,error_code=?,updated_at=? WHERE id=? "
                "AND status=? AND current_step=? AND lease_owner=? "
                "AND heartbeat_at=? AND lease_expires_at>?",
                (
                    error_code, now, run_id, run["status"], step_name,
                    worker_id, claim_token, now,
                ),
            )
            if cursor.rowcount != 1:
                raise LeaseOwnershipError("worker lost the lease")
            result = con.execute(
                "SELECT * FROM study_runs WHERE id=?", (run_id,)
            ).fetchone()
            self._refresh_progress_snapshot_in_transaction(
                con, run_id, now
            )
            con.commit()
            self._claim_tokens.pop(run_id, None)
            return self._run(result)
        except Exception:
            con.rollback()
            raise
        finally:
            con.close()

    @_claim_locked
    def mark_step_action_required(
        self,
        run_id,
        step_name,
        checkpoint,
        error_code,
        now,
    ) -> dict:
        now = self._time(now)
        checkpoint_json = self._checkpoint_json(checkpoint)
        if error_code not in {
            "provider_authorization_required",
            "provider_payment_required",
            "hard_budget_required",
            "planner_output_invalid",
        }:
            raise ValueError("unsupported action-required code")
        con = self._connect()
        try:
            con.execute("BEGIN IMMEDIATE")
            worker_id = self._claim_tokens.get(run_id, (None,))[0]
            run, claim_token = self._require_live_claim(
                con, run_id, worker_id, now, LEASED_STATUSES, step_name
            )
            if run["status"] == "cancel_requested":
                result = self._finalize_cancelled(
                    con, run, worker_id, claim_token, now, checkpoint_json
                )
                self._refresh_progress_snapshot_in_transaction(
                    con, run_id, now
                )
                con.commit()
                self._claim_tokens.pop(run_id, None)
                return self._run(result)
            self._upsert_step_outcome(
                con,
                run_id,
                step_name,
                "retry_wait",
                checkpoint_json,
                now,
                None,
                error_code,
            )
            cursor = con.execute(
                "UPDATE study_runs SET lease_owner=NULL,lease_expires_at=NULL,"
                "heartbeat_at=NULL,error_code=NULL,action_required_code=?,"
                "action_required_at=?,updated_at=? WHERE id=? "
                "AND status=? AND current_step=? AND lease_owner=? "
                "AND heartbeat_at=? AND lease_expires_at>?",
                (
                    error_code,
                    now,
                    now,
                    run_id,
                    run["status"],
                    step_name,
                    worker_id,
                    claim_token,
                    now,
                ),
            )
            if cursor.rowcount != 1:
                raise LeaseOwnershipError("worker lost the lease")
            self._refresh_progress_snapshot_in_transaction(con, run_id, now)
            result = con.execute(
                "SELECT * FROM study_runs WHERE id=?", (run_id,)
            ).fetchone()
            con.commit()
            self._claim_tokens.pop(run_id, None)
            return self._run(result)
        except Exception:
            con.rollback()
            raise
        finally:
            con.close()

    def action_required_recovery_snapshot(self, run_id) -> dict | None:
        if not isinstance(run_id, str) or not run_id:
            raise ValueError("run_id must be non-empty")
        con = self._connect()
        try:
            row = con.execute(
                "SELECT r.id,r.status,r.current_step,r.action_required_code,"
                "s.error_code AS step_error_code,s.checkpoint_json "
                "FROM study_runs AS r "
                "JOIN study_steps AS s ON s.study_run_id=r.id "
                "AND s.step_name=r.current_step "
                "WHERE r.id=? AND r.status='collecting' "
                "AND r.current_step='collecting' "
                "AND r.action_required_code IS NOT NULL "
                "AND s.status='retry_wait' AND s.available_at IS NULL "
                "AND s.error_code IS NOT NULL",
                (run_id,),
            ).fetchone()
            if row is None:
                return None
            checkpoint_json = row["checkpoint_json"]
            try:
                checkpoint = json.loads(checkpoint_json)
            except (TypeError, ValueError) as exc:
                raise ValueError(
                    "action-required checkpoint is not valid JSON"
                ) from exc
            if not isinstance(checkpoint, dict):
                raise ValueError("action-required checkpoint must be an object")
            return {
                "run_id": row["id"],
                "status": row["status"],
                "current_step": row["current_step"],
                "action_required_code": row["action_required_code"],
                "step_error_code": row["step_error_code"],
                "checkpoint": checkpoint,
                "checkpoint_json": checkpoint_json,
            }
        finally:
            con.close()

    def commit_action_required_recovery(
        self,
        run_id,
        expected_action_required_code,
        expected_step_error_code,
        expected_checkpoint_json,
        resumed_checkpoint,
        now,
    ) -> dict | None:
        if not isinstance(run_id, str) or not run_id:
            raise ValueError("run_id must be non-empty")
        if not isinstance(expected_checkpoint_json, str):
            raise TypeError("expected_checkpoint_json must be a string")
        if (
            not isinstance(expected_action_required_code, str)
            or not expected_action_required_code
            or not isinstance(expected_step_error_code, str)
            or not expected_step_error_code
        ):
            raise ValueError("expected recovery codes must be non-empty")
        now = self._time(now)
        resumed_checkpoint_json = self._checkpoint_json(resumed_checkpoint)
        con = self._connect()
        try:
            con.execute("BEGIN IMMEDIATE")
            run = con.execute(
                "SELECT * FROM study_runs WHERE id=?",
                (run_id,),
            ).fetchone()
            if (
                run is None
                or run["status"] != "collecting"
                or run["current_step"] != "collecting"
                or run["action_required_code"] != expected_action_required_code
            ):
                con.commit()
                return None
            step = con.execute(
                "SELECT * FROM study_steps WHERE study_run_id=? "
                "AND step_name=? AND status='retry_wait' "
                "AND available_at IS NULL AND error_code=?",
                (
                    run_id,
                    run["current_step"],
                    expected_step_error_code,
                ),
            ).fetchone()
            if step is None:
                con.commit()
                return None
            if step["checkpoint_json"] != expected_checkpoint_json:
                con.commit()
                return None
            step_cursor = con.execute(
                "UPDATE study_steps SET checkpoint_json=?,available_at=?,"
                "error_code=NULL,updated_at=? WHERE study_run_id=? "
                "AND step_name=? AND status='retry_wait' "
                "AND available_at IS NULL AND error_code=? "
                "AND checkpoint_json=?",
                (
                    resumed_checkpoint_json,
                    now,
                    now,
                    run_id,
                    run["current_step"],
                    expected_step_error_code,
                    expected_checkpoint_json,
                ),
            )
            run_cursor = con.execute(
                "UPDATE study_runs SET action_required_code=NULL,"
                "action_required_at=NULL,error_code=NULL,updated_at=? "
                "WHERE id=? AND status='collecting' "
                "AND current_step='collecting' "
                "AND action_required_code=?",
                (now, run_id, expected_action_required_code),
            )
            if step_cursor.rowcount != 1 or run_cursor.rowcount != 1:
                con.rollback()
                return None
            self._refresh_progress_snapshot_in_transaction(con, run_id, now)
            result = con.execute(
                "SELECT * FROM study_runs WHERE id=?", (run_id,)
            ).fetchone()
            con.commit()
            return self._run(result)
        except Exception:
            con.rollback()
            raise
        finally:
            con.close()

    @_claim_locked
    def mark_step_failed(
        self, run_id, step_name, checkpoint, error_code, now
    ) -> dict:
        now = self._time(now)
        checkpoint_json = self._checkpoint_json(checkpoint)
        error_code = self._safe_error_code(error_code)
        con = self._connect()
        try:
            con.execute("BEGIN IMMEDIATE")
            worker_id = self._claim_tokens.get(run_id, (None,))[0]
            run, claim_token = self._require_live_claim(
                con, run_id, worker_id, now, LEASED_STATUSES, step_name
            )
            if run["status"] == "cancel_requested":
                result = self._finalize_cancelled(
                    con, run, worker_id, claim_token, now, checkpoint_json
                )
                self._refresh_progress_snapshot_in_transaction(
                    con, run_id, now
                )
                con.commit()
                self._claim_tokens.pop(run_id, None)
                return self._run(result)
            require_transition(run["status"], "failed")
            self._upsert_step_outcome(
                con, run_id, step_name, "failed", checkpoint_json,
                now, None, error_code
            )
            cursor = con.execute(
                "UPDATE study_runs SET status='failed',current_step='failed',"
                "lease_owner=NULL,lease_expires_at=NULL,heartbeat_at=NULL,"
                "error_code=?,updated_at=?,completed_at=? WHERE id=? "
                "AND status=? AND current_step=? AND lease_owner=? "
                "AND heartbeat_at=? AND lease_expires_at>?",
                (
                    error_code, now, now, run_id, run["status"], step_name,
                    worker_id, claim_token, now,
                ),
            )
            if cursor.rowcount != 1:
                raise LeaseOwnershipError("worker lost the lease")
            result = con.execute(
                "SELECT * FROM study_runs WHERE id=?", (run_id,)
            ).fetchone()
            self._refresh_progress_snapshot_in_transaction(
                con, run_id, now
            )
            con.commit()
            self._claim_tokens.pop(run_id, None)
            return self._run(result)
        except Exception:
            con.rollback()
            raise
        finally:
            con.close()

    @_claim_locked
    def mark_cancelled(self, run_id, worker_id, now) -> dict:
        now = self._time(now)
        con = self._connect()
        try:
            con.execute("BEGIN IMMEDIATE")
            run, claim_token = self._require_live_claim(
                con, run_id, worker_id, now, ("cancel_requested",)
            )
            require_transition(run["status"], "cancelled")
            result = self._finalize_cancelled(
                con, run, worker_id, claim_token, now
            )
            self._refresh_progress_snapshot_in_transaction(
                con, run_id, now
            )
            con.commit()
            self._claim_tokens.pop(run_id, None)
            return self._run(result)
        except Exception:
            con.rollback()
            raise
        finally:
            con.close()

    @_claim_locked
    def set_status(self, run_id, next_status, now=None) -> dict:
        now = self._time(datetime.now(timezone.utc) if now is None else now)
        con = self._connect()
        try:
            con.execute("BEGIN IMMEDIATE")
            row = con.execute("SELECT * FROM study_runs WHERE id=?", (run_id,)).fetchone()
            if row is None:
                raise LookupError("run not found")
            require_transition(row["status"], next_status)
            if (
                row["lease_owner"] is not None
                and row["lease_expires_at"] is not None
                and row["lease_expires_at"] > now
            ):
                raise LeaseOwnershipError("cannot bypass a live worker lease")
            cursor = con.execute(
                "UPDATE study_runs SET status=?,current_step=?,updated_at=?,"
                "lease_owner=NULL,lease_expires_at=NULL,heartbeat_at=NULL,"
                "completed_at=CASE WHEN ? IN ('report_ready','cancelled','failed') "
                "THEN ? ELSE completed_at END WHERE id=? AND status=?",
                (next_status, next_status, now, next_status, now, run_id, row["status"]),
            )
            if cursor.rowcount != 1:
                raise InvalidTransition("run changed during transition")
            result = con.execute("SELECT * FROM study_runs WHERE id=?", (run_id,)).fetchone()
            self._refresh_progress_snapshot_in_transaction(
                con, run_id, now
            )
            con.commit()
            self._claim_tokens.pop(run_id, None)
            return self._run(result)
        except Exception:
            con.rollback()
            raise
        finally:
            con.close()

    def request_cancel(self, user_id, run_id, now) -> dict | None:
        now = self._time(now)
        con = self._connect()
        try:
            con.execute("BEGIN IMMEDIATE")
            row = con.execute(
                "SELECT * FROM study_runs WHERE id=? AND user_id=?",
                (run_id, user_id),
            ).fetchone()
            if row is None or row["status"] in TERMINAL_STATUSES:
                con.commit()
                return None
            if row["status"] == "cancel_requested":
                con.commit()
                return self._run(row)
            require_transition(row["status"], "cancel_requested")
            cursor = con.execute(
                "UPDATE study_runs SET status='cancel_requested',cancel_requested_at=?,"
                "updated_at=? WHERE id=? AND user_id=? AND status=?",
                (now, now, run_id, user_id, row["status"]),
            )
            if cursor.rowcount != 1:
                con.rollback()
                return None
            result = con.execute("SELECT * FROM study_runs WHERE id=?", (run_id,)).fetchone()
            self._refresh_progress_snapshot_in_transaction(
                con, run_id, now
            )
            con.commit()
            return self._run(result)
        except Exception:
            con.rollback()
            raise
        finally:
            con.close()

    def get_completed_provider_result(
        self,
        run_id,
        idempotency_key,
        stage,
        provider,
        operation,
        request,
        *,
        now,
    ) -> dict | None:
        """Load and verify a durable provider result without acquiring a lease.

        A succeeded logical call is final even after its short-lived cache row is
        removed. In that case callers receive ``ContentUnavailableError`` and
        must not pay the provider again.
        """

        lookup_now = self._time(now)
        request_json = canonical_request_json(request)
        request_hash = provider_request_hash(request)
        con = self._connect()
        try:
            row = con.execute(
                "SELECT pc.*,cache.cache_key,cache.provider AS cache_provider,"
                "cache.operation AS cache_operation,cache.request_json,"
                "cache.response_json,cache.fetched_at AS cache_fetched_at,"
                "cache.expires_at AS cache_expires_at "
                "FROM provider_calls pc LEFT JOIN provider_cache cache "
                "ON cache.cache_key=pc.response_ref_id "
                "WHERE pc.idempotency_key=?",
                (idempotency_key,),
            ).fetchone()
            if row is None:
                return None
            if (
                row["study_run_id"] != run_id
                or row["stage"] != stage
                or row["provider"] != provider
                or row["operation"] != operation
                or row["request_hash"] != request_hash
            ):
                raise sqlite3.IntegrityError(
                    "provider call key refers to different work"
                )
            if row["status"] != "succeeded":
                return None
            if (
                row["response_ref_type"] != "provider_cache"
                or not row["response_ref_id"]
                or row["cache_key"] is None
            ):
                raise ContentUnavailableError(
                    "completed provider content is no longer available"
                )
            if self._datetime(row["cache_expires_at"]) <= self._datetime(lookup_now):
                raise ContentUnavailableError(
                    "completed provider content is no longer available"
                )
            try:
                cached_request = json.loads(row["request_json"])
                raw_response = json.loads(row["response_json"])
                verified_cache_key = provider_cache_key(
                    provider, operation, cached_request, raw_response
                )
            except Exception:
                raise ContentUnavailableError(
                    "completed provider content failed integrity validation"
                ) from None
            if (
                row["cache_provider"] != provider
                or row["cache_operation"] != operation
                or row["request_json"] != request_json
                or provider_request_hash(cached_request) != request_hash
                or verified_cache_key != row["cache_key"]
                or verified_cache_key != row["response_ref_id"]
            ):
                raise ContentUnavailableError(
                    "completed provider content failed integrity validation"
                )
            return {
                "provider_call_id": row["id"],
                "cache_key": row["cache_key"],
                "request_json": row["request_json"],
                "raw_response": raw_response,
                "fetched_at": row["completed_at"],
            }
        finally:
            con.close()

    def assert_provider_budget(
        self,
        run_id,
        provider,
        operation,
        config,
    ) -> None:
        """Reject a new HTTP attempt only when a configured hard limit is hit."""

        con = self._connect()
        try:
            if con.execute(
                "SELECT 1 FROM study_runs WHERE id=?", (run_id,)
            ).fetchone() is None:
                raise LookupError("run not found")
            self._assert_provider_budget_in_connection(
                con, run_id, provider, operation, config
            )
        finally:
            con.close()

    def get_usage_totals(self, run_id) -> dict[str, int]:
        """Read durable run usage used by restart-safe soft budget decisions."""

        con = self._connect()
        try:
            if con.execute(
                "SELECT 1 FROM study_runs WHERE id=?", (run_id,)
            ).fetchone() is None:
                raise LookupError("run not found")
            provider_calls = con.execute(
                "SELECT COALESCE(SUM(CASE WHEN final_status='reserved' "
                "THEN 1 ELSE request_units END),0) FROM usage_ledger "
                "WHERE study_run_id=? AND provider='tikhub'",
                (run_id,),
            ).fetchone()[0]
            model_usage = con.execute(
                "SELECT COUNT(*),COALESCE(SUM(input_tokens),0),"
                "COALESCE(SUM(output_tokens),0) FROM usage_ledger "
                "WHERE study_run_id=? AND provider='deepseek'",
                (run_id,),
            ).fetchone()
            return {
                "provider_calls_made": int(provider_calls),
                "model_calls_made": int(model_usage[0]),
                "input_tokens": int(model_usage[1]),
                "output_tokens": int(model_usage[2]),
            }
        finally:
            con.close()

    @classmethod
    def _assert_provider_budget_in_connection(
        cls,
        con,
        run_id,
        provider,
        operation,
        config,
        *,
        stage=None,
        attempt_started_at=None,
        reserved_input_tokens=0,
        reserved_output_tokens=0,
    ) -> None:
        del operation  # The v1 hard budgets are per provider family, not endpoint.
        if type(reserved_input_tokens) is not int or reserved_input_tokens < 0:
            raise ValueError("reserved_input_tokens must be a non-negative integer")
        if type(reserved_output_tokens) is not int or reserved_output_tokens < 0:
            raise ValueError("reserved_output_tokens must be a non-negative integer")
        if (
            attempt_started_at is not None
            and config.schema_version >= 3
            and stage in RUN_DEADLINE_STAGES
        ):
            created = con.execute(
                "SELECT created_at FROM study_runs WHERE id=?", (run_id,)
            ).fetchone()
            if created is None:
                raise LookupError("run not found")
            deadline = cls._datetime(created["created_at"]) + timedelta(
                seconds=config.collection.time_limit_seconds
            )
            if cls._datetime(attempt_started_at) >= deadline:
                raise ProviderBudgetExceeded("hard run time limit is exhausted")
        if provider == "tikhub":
            consumed = con.execute(
                "SELECT COALESCE(SUM(CASE WHEN final_status='reserved' "
                "THEN 1 ELSE request_units END),0) FROM usage_ledger "
                "WHERE study_run_id=? AND provider='tikhub'",
                (run_id,),
            ).fetchone()[0]
            if consumed >= config.budget.hard_provider_calls:
                raise ProviderBudgetExceeded(
                    "hard TikHub request budget is exhausted"
                )
            return
        if provider == "deepseek":
            usage = con.execute(
                "SELECT COUNT(*),COALESCE(SUM(input_tokens),0),"
                "COALESCE(SUM(output_tokens),0) FROM usage_ledger "
                "WHERE study_run_id=? AND provider='deepseek'",
                (run_id,),
            ).fetchone()
            hard_model_calls = config.budget.hard_model_calls
            downstream_attempts = config.model.max_retries + 1
            report_generation_output_multipliers = (1, 2)
            if stage in {"answering", "synthesizing"}:
                hard_model_calls += (
                    config.panel.target_size * downstream_attempts
                )
            if stage == "synthesizing":
                hard_model_calls += (
                    len(report_generation_output_multipliers)
                    * downstream_attempts
                )
            if usage[0] >= hard_model_calls:
                raise ProviderBudgetExceeded("hard model call budget is exhausted")
            hard_input_tokens = config.budget.hard_input_tokens
            hard_output_tokens = config.budget.hard_output_tokens
            if stage in {"answering", "synthesizing"}:
                # The legacy hard token window belongs to collection. Give the
                # answering phase its own input window and its configured maximum
                # output capacity so collection cannot starve downstream work.
                hard_input_tokens += config.budget.hard_input_tokens
                hard_output_tokens += (
                    config.panel.target_size
                    * downstream_attempts
                    * config.model.response_max_tokens
                )
            if stage == "synthesizing":
                # Reserve separate bounded windows for the initial report and one
                # logical recovery. Provider retries remain bounded independently.
                hard_input_tokens += (
                    len(report_generation_output_multipliers)
                    * config.budget.hard_input_tokens
                )
                hard_output_tokens += (
                    downstream_attempts
                    * config.model.report_max_tokens
                    * sum(report_generation_output_multipliers)
                )
            if usage[1] + reserved_input_tokens > hard_input_tokens:
                raise ProviderBudgetExceeded(
                    "hard model input token budget is exhausted"
                )
            if usage[2] + reserved_output_tokens > hard_output_tokens:
                raise ProviderBudgetExceeded(
                    "hard model output token budget is exhausted"
                )
            return
        raise ValueError("unsupported provider budget family")

    @_claim_locked
    def record_provider_success_with_cache(
        self,
        run_id,
        idempotency_key,
        stage,
        provider,
        operation,
        request,
        request_hash,
        raw_response,
        attempt_no,
        started_at,
        completed_at,
        expires_at,
        *,
        now,
        request_units=0,
        input_tokens=0,
        output_tokens=0,
        estimated_cost_microusd=0,
    ) -> dict:
        """Commit success usage, immutable content, and response ref atomically."""

        request_json = canonical_request_json(request)
        if provider_request_hash(request) != request_hash:
            raise sqlite3.IntegrityError("provider request hash does not match")
        try:
            response_json = json.dumps(
                raw_response,
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
                allow_nan=False,
            )
        except (TypeError, ValueError) as exc:
            raise ValueError("provider response must be finite JSON") from exc
        cache_key = provider_cache_key(provider, operation, request, raw_response)
        started_at = self._time(started_at)
        completed_at = self._time(completed_at)
        expires_at = self._time(expires_at)
        authorization_now = self._time(now)
        if self._datetime(expires_at) <= self._datetime(completed_at):
            raise ValueError("provider cache expiry must be after completion")
        integer_usage = (
            request_units,
            input_tokens,
            output_tokens,
            estimated_cost_microusd,
        )
        if any(type(value) is not int or value < 0 for value in integer_usage):
            raise ValueError("provider usage values must be non-negative integers")

        con = self._connect()
        try:
            con.execute("BEGIN IMMEDIATE")
            provider_call = con.execute(
                "SELECT * FROM provider_calls WHERE idempotency_key=?",
                (idempotency_key,),
            ).fetchone()
            if provider_call is None:
                raise LookupError("provider attempt was not reserved")
            if (
                provider_call["study_run_id"] != run_id
                or provider_call["stage"] != stage
                or provider_call["provider"] != provider
                or provider_call["operation"] != operation
                or provider_call["request_hash"] != request_hash
            ):
                raise sqlite3.IntegrityError(
                    "provider call key refers to different work"
                )

            claim_reference = self._require_provider_claim(
                con,
                run_id,
                stage,
                authorization_now,
                allow_cancel_requested=True,
            )
            if claim_reference is None:
                con.commit()
                self._localization_claim_tokens.pop(run_id, None)
                raise LocalizationSourceIntegrityError(
                    "localization source failed integrity validation"
                )
            if (
                provider_call["response_ref_type"] != RESERVATION_REF_TYPE
                or provider_call["response_ref_id"] != claim_reference
            ):
                raise LeaseOwnershipError(
                    "provider reservation belongs to a stale claim epoch"
                )
            existing_cache = con.execute(
                "SELECT expires_at FROM provider_cache WHERE cache_key=?",
                (cache_key,),
            ).fetchone()
            if (
                existing_cache is not None
                and self._datetime(existing_cache["expires_at"])
                <= self._datetime(completed_at)
            ):
                con.execute(
                    "DELETE FROM provider_cache WHERE cache_key=?", (cache_key,)
                )
            con.execute(
                "INSERT OR IGNORE INTO provider_cache("
                "cache_key,provider,operation,request_json,response_json,"
                "fetched_at,expires_at,byte_count) VALUES(?,?,?,?,?,?,?,?)",
                (
                    cache_key,
                    provider,
                    operation,
                    request_json,
                    response_json,
                    completed_at,
                    expires_at,
                    len(response_json.encode("utf-8")),
                ),
            )
            cached = con.execute(
                "SELECT * FROM provider_cache WHERE cache_key=?", (cache_key,)
            ).fetchone()
            if (
                cached is None
                or cached["provider"] != provider
                or cached["operation"] != operation
                or cached["request_json"] != request_json
                or cached["response_json"] != response_json
            ):
                raise sqlite3.IntegrityError(
                    "provider cache key refers to different content"
                )

            cursor = con.execute(
                "UPDATE usage_ledger SET final_status='succeeded',"
                "request_units=?,input_tokens=?,output_tokens=?,"
                "estimated_cost_microusd=?,started_at=?,completed_at=?,"
                "error_code=NULL WHERE provider_call_id=? AND attempt_no=? "
                "AND final_status='reserved'",
                (
                    request_units,
                    input_tokens,
                    output_tokens,
                    estimated_cost_microusd,
                    started_at,
                    completed_at,
                    provider_call["id"],
                    attempt_no,
                ),
            )
            if cursor.rowcount != 1:
                raise sqlite3.IntegrityError(
                    "provider attempt was not reserved or was already finalized"
                )
            cursor = con.execute(
                "UPDATE provider_calls SET status='succeeded',"
                "attempt_count=MAX(attempt_count,?),response_ref_type='provider_cache',"
                "response_ref_id=?,completed_at=?,error_code=NULL WHERE id=? "
                "AND response_ref_type=? AND response_ref_id=?",
                (
                    attempt_no,
                    cache_key,
                    completed_at,
                    provider_call["id"],
                    RESERVATION_REF_TYPE,
                    claim_reference,
                ),
            )
            if cursor.rowcount != 1:
                raise LeaseOwnershipError("provider reservation was already finalized")
            con.commit()
            return {
                "provider_call_id": provider_call["id"],
                "cache_key": cache_key,
            }
        except Exception:
            con.rollback()
            raise
        finally:
            con.close()

    @_claim_locked
    def reserve_provider_attempt(
        self,
        run_id,
        idempotency_key,
        stage,
        provider,
        operation,
        request_hash,
        attempt_no,
        started_at,
        *,
        budget_config=None,
        reserved_input_tokens=0,
        reserved_output_tokens=0,
    ) -> dict:
        """Atomically reserve one external provider attempt before it is made."""
        started_at = self._time(started_at)
        con = self._connect()
        try:
            con.execute("BEGIN IMMEDIATE")
            if stage == REPORT_LOCALIZATION_STAGE and (
                provider != "deepseek" or operation != "localize_report"
            ):
                raise InvalidTransition(
                    "localization claims authorize only the model localizer"
                )
            claim_reference = self._require_provider_claim(
                con, run_id, stage, started_at
            )
            if claim_reference is None:
                con.commit()
                self._localization_claim_tokens.pop(run_id, None)
                raise LocalizationSourceIntegrityError(
                    "localization source failed integrity validation"
                )

            provider_call = con.execute(
                "SELECT * FROM provider_calls WHERE idempotency_key=?",
                (idempotency_key,),
            ).fetchone()
            if provider_call is None:
                provider_call_id = self._id()
                con.execute(
                    "INSERT INTO provider_calls("
                    "id,study_run_id,idempotency_key,stage,provider,operation,request_hash,"
                    "status,attempt_count,response_ref_type,response_ref_id,started_at) "
                    "VALUES(?,?,?,?,?,?,?,'reserved',?,?,?,?)",
                    (
                        provider_call_id,
                        run_id,
                        idempotency_key,
                        stage,
                        provider,
                        operation,
                        request_hash,
                        attempt_no,
                        RESERVATION_REF_TYPE,
                        claim_reference,
                        started_at,
                    ),
                )
            else:
                provider_call_id = provider_call["id"]
                if (
                    provider_call["study_run_id"] != run_id
                    or provider_call["stage"] != stage
                    or provider_call["provider"] != provider
                    or provider_call["operation"] != operation
                    or provider_call["request_hash"] != request_hash
                ):
                    raise sqlite3.IntegrityError(
                        "provider call key refers to different work"
                    )

                orphaned_attempt = con.execute(
                    "SELECT attempt_no FROM usage_ledger WHERE provider_call_id=? "
                    "AND error_code=? ORDER BY attempt_no DESC LIMIT 1",
                    (provider_call_id, ORPHANED_RESERVATION),
                ).fetchone()
                if (
                    provider_call["status"] == "technical_failure"
                    and provider_call["error_code"] == ORPHANED_RESERVATION
                    and orphaned_attempt is not None
                ):
                    con.commit()
                    return {
                        "id": provider_call_id,
                        "attempt_no": orphaned_attempt["attempt_no"],
                        "should_execute": False,
                        "reconciliation_status": ORPHANED_RESERVATION,
                    }

                reserved_attempt = con.execute(
                    "SELECT attempt_no FROM usage_ledger WHERE provider_call_id=? "
                    "AND final_status='reserved' ORDER BY attempt_no LIMIT 1",
                    (provider_call_id,),
                ).fetchone()
                if reserved_attempt is not None:
                    if (
                        provider_call["response_ref_type"] != RESERVATION_REF_TYPE
                        or provider_call["response_ref_id"] != claim_reference
                    ):
                        con.execute(
                            "UPDATE usage_ledger SET final_status='technical_failure',"
                            "request_units=0,"
                            "estimated_cost_microusd=0,completed_at=?,error_code=? "
                            "WHERE provider_call_id=? AND final_status='reserved'",
                            (started_at, ORPHANED_RESERVATION, provider_call_id),
                        )
                        con.execute(
                            "UPDATE provider_calls SET status='technical_failure',"
                            "completed_at=?,error_code=? WHERE id=?",
                            (started_at, ORPHANED_RESERVATION, provider_call_id),
                        )
                        con.commit()
                        return {
                            "id": provider_call_id,
                            "attempt_no": reserved_attempt["attempt_no"],
                            "should_execute": False,
                            "reconciliation_status": ORPHANED_RESERVATION,
                        }
                    con.commit()
                    return {
                        "id": provider_call_id,
                        "attempt_no": reserved_attempt["attempt_no"],
                        "should_execute": False,
                    }

                latest_attempt = con.execute(
                    "SELECT attempt_no,final_status,error_code FROM usage_ledger "
                    "WHERE provider_call_id=? ORDER BY attempt_no DESC LIMIT 1",
                    (provider_call_id,),
                ).fetchone()
                if budget_config is not None and latest_attempt is not None:
                    last_error = latest_attempt["error_code"]
                    if (
                        latest_attempt["final_status"] == "technical_failure"
                        and last_error in RETRYABLE_PROVIDER_ERRORS
                    ):
                        max_attempts = (
                            1
                            if (
                                budget_config.schema_version >= 3
                                and stage == "collecting"
                            )
                            else (
                                budget_config.rednote.max_retries + 1
                                if provider == "tikhub"
                                else budget_config.model.max_retries + 1
                            )
                        )
                        if latest_attempt["attempt_no"] >= max_attempts:
                            con.commit()
                            return {
                                "id": provider_call_id,
                                "attempt_no": latest_attempt["attempt_no"],
                                "should_execute": False,
                                "reconciliation_status": "retry_exhausted",
                                "error_code": last_error,
                            }
                        attempt_no = latest_attempt["attempt_no"] + 1
                    else:
                        con.commit()
                        return {
                            "id": provider_call_id,
                            "attempt_no": latest_attempt["attempt_no"],
                            "should_execute": False,
                            "reconciliation_status": "non_retryable_failure",
                            "error_code": last_error or "unknown",
                        }

                if (
                    provider_call["response_ref_type"] != RESERVATION_REF_TYPE
                    or provider_call["response_ref_id"] != claim_reference
                ):
                    if budget_config is None:
                        con.commit()
                        return {
                            "id": provider_call_id,
                            "attempt_no": latest_attempt["attempt_no"],
                            "should_execute": False,
                            "reconciliation_status": "already_finalized",
                        }

            existing_attempt = con.execute(
                "SELECT id FROM usage_ledger WHERE provider_call_id=? AND attempt_no=?",
                (provider_call_id, attempt_no),
            ).fetchone()
            should_execute = existing_attempt is None
            if should_execute:
                if budget_config is not None:
                    self._assert_provider_budget_in_connection(
                        con,
                        run_id,
                        provider,
                        operation,
                        budget_config,
                        stage=stage,
                        attempt_started_at=started_at,
                        reserved_input_tokens=reserved_input_tokens,
                        reserved_output_tokens=reserved_output_tokens,
                    )
                con.execute(
                    "UPDATE provider_calls SET response_ref_type=?,response_ref_id=?,"
                    "completed_at=NULL,error_code=NULL WHERE id=?",
                    (RESERVATION_REF_TYPE, claim_reference, provider_call_id),
                )
                con.execute(
                    "INSERT INTO usage_ledger("
                    "id,study_run_id,provider_call_id,attempt_no,stage,provider,operation,"
                    "final_status,input_tokens,output_tokens,started_at) "
                    "VALUES(?,?,?,?,?,?,?,'reserved',?,?,?)",
                    (
                        self._id(),
                        run_id,
                        provider_call_id,
                        attempt_no,
                        stage,
                        provider,
                        operation,
                        reserved_input_tokens,
                        reserved_output_tokens,
                        started_at,
                    ),
                )
                con.execute(
                    "UPDATE provider_calls SET status='reserved',"
                    "attempt_count=MAX(attempt_count,?) WHERE id=?",
                    (attempt_no, provider_call_id),
                )
            con.commit()
            return {
                "id": provider_call_id,
                "attempt_no": attempt_no,
                "should_execute": should_execute,
            }
        except Exception:
            con.rollback()
            raise
        finally:
            con.close()

    @_claim_locked
    def record_provider_attempt(
        self,
        run_id,
        idempotency_key,
        stage,
        provider,
        operation,
        request_hash,
        attempt_no,
        final_status,
        started_at,
        completed_at=None,
        *,
        now,
        request_units=0,
        input_tokens=None,
        output_tokens=None,
        estimated_cost_microusd=0,
        error_code=None,
        failure_scope=None,
        safe_failure_subtype=None,
        http_status_code=None,
        retry_cycle=None,
        work_unit_hash=None,
    ) -> str:
        started_at = self._time(started_at)
        authorization_now = self._time(now)
        if completed_at is None:
            raise ValueError("completed_at is required to finalize a provider attempt")
        completed_at = self._time(completed_at)
        if error_code is not None:
            error_code = self._safe_error_code(error_code)
        if (
            failure_scope is not None
            and failure_scope not in SAFE_PROVIDER_FAILURE_SCOPES
        ):
            raise ValueError("unsupported provider failure scope")
        if (
            safe_failure_subtype is not None
            and safe_failure_subtype not in SAFE_PROVIDER_FAILURE_SUBTYPES
        ):
            raise ValueError("unsupported provider failure subtype")
        if http_status_code is not None and (
            type(http_status_code) is not int
            or not 100 <= http_status_code <= 599
        ):
            raise ValueError("http_status_code must be an HTTP status")
        if retry_cycle is not None and (
            type(retry_cycle) is not int or retry_cycle < 0
        ):
            raise ValueError("retry_cycle must be a non-negative integer")
        for value, name in (
            (input_tokens, "input_tokens"),
            (output_tokens, "output_tokens"),
        ):
            if value is not None and (type(value) is not int or value < 0):
                raise ValueError(f"{name} must be a non-negative integer or None")
        if work_unit_hash is not None and (
            not isinstance(work_unit_hash, str)
            or re.fullmatch(r"[0-9a-f]{64}", work_unit_hash) is None
        ):
            raise ValueError("work_unit_hash must be a lowercase SHA-256")
        diagnostics = (
            failure_scope,
            safe_failure_subtype,
            http_status_code,
            retry_cycle,
            work_unit_hash,
        )
        if final_status != "technical_failure" and any(
            value is not None for value in diagnostics
        ):
            raise ValueError(
                "failure diagnostics require technical_failure status"
            )
        con = self._connect()
        try:
            con.execute("BEGIN IMMEDIATE")
            provider_call = con.execute(
                "SELECT * FROM provider_calls WHERE idempotency_key=?",
                (idempotency_key,),
            ).fetchone()
            if provider_call is None:
                raise LookupError("provider attempt was not reserved")
            provider_call_id = provider_call["id"]
            if (
                provider_call["study_run_id"] != run_id
                or provider_call["stage"] != stage
                or provider_call["provider"] != provider
                or provider_call["operation"] != operation
                or provider_call["request_hash"] != request_hash
            ):
                raise sqlite3.IntegrityError("provider call key refers to different work")

            claim_reference = self._require_provider_claim(
                con,
                run_id,
                stage,
                authorization_now,
                allow_cancel_requested=True,
            )
            if claim_reference is None:
                con.commit()
                self._localization_claim_tokens.pop(run_id, None)
                raise LocalizationSourceIntegrityError(
                    "localization source failed integrity validation"
                )
            if (
                provider_call["response_ref_type"] != RESERVATION_REF_TYPE
                or provider_call["response_ref_id"] != claim_reference
            ):
                raise LeaseOwnershipError("provider reservation belongs to a stale claim epoch")
            cursor = con.execute(
                "UPDATE usage_ledger SET final_status=?,request_units=?,"
                "input_tokens=COALESCE(?,input_tokens),"
                "output_tokens=COALESCE(?,output_tokens),"
                "estimated_cost_microusd=?,started_at=?,completed_at=?,"
                "error_code=?,failure_scope=?,safe_failure_subtype=?,"
                "http_status_code=?,retry_cycle=?,work_unit_hash=? "
                "WHERE provider_call_id=? AND attempt_no=? "
                "AND final_status='reserved'",
                (
                    final_status,
                    request_units,
                    input_tokens,
                    output_tokens,
                    estimated_cost_microusd,
                    started_at,
                    completed_at,
                    error_code,
                    failure_scope,
                    safe_failure_subtype,
                    http_status_code,
                    retry_cycle,
                    work_unit_hash,
                    provider_call_id,
                    attempt_no,
                ),
            )
            if cursor.rowcount != 1:
                existing_attempt = con.execute(
                    "SELECT 1 FROM usage_ledger WHERE provider_call_id=? AND attempt_no=?",
                    (provider_call_id, attempt_no),
                ).fetchone()
                if existing_attempt is None:
                    raise LookupError("provider attempt was not reserved")
                raise sqlite3.IntegrityError("provider attempt was already finalized")
            con.execute(
                "UPDATE provider_calls SET status=?,attempt_count=MAX(attempt_count,?),"
                "completed_at=?,error_code=? WHERE id=?",
                (final_status, attempt_no, completed_at, error_code, provider_call_id),
            )
            con.commit()
            return provider_call_id
        except Exception:
            con.rollback()
            raise
        finally:
            con.close()

    def count_runs(self, user_id) -> int:
        con = self._connect()
        try:
            return con.execute(
                "SELECT COUNT(*) FROM study_runs WHERE user_id=?", (user_id,)
            ).fetchone()[0]
        finally:
            con.close()

    def get_step(self, run_id, step_name) -> dict | None:
        con = self._connect()
        try:
            row = con.execute(
                "SELECT * FROM study_steps WHERE study_run_id=? AND step_name=?",
                (run_id, step_name),
            ).fetchone()
            if row is None:
                return None
            result = dict(row)
            checkpoint_json = result["checkpoint_json"]
            result["checkpoint"] = (
                json.loads(checkpoint_json)
                if checkpoint_json is not None
                else None
            )
            return result
        finally:
            con.close()

    def count_provider_calls(self, run_id) -> int:
        con = self._connect()
        try:
            return con.execute(
                "SELECT COUNT(*) FROM provider_calls WHERE study_run_id=?", (run_id,)
            ).fetchone()[0]
        finally:
            con.close()

    def count_usage_attempts(self, provider_call_id) -> int:
        con = self._connect()
        try:
            return con.execute(
                "SELECT COUNT(*) FROM usage_ledger WHERE provider_call_id=?",
                (provider_call_id,),
            ).fetchone()[0]
        finally:
            con.close()
