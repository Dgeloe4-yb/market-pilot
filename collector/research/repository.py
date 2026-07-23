"""SQLite repository for realtime research orchestration."""

import json
import re
import sqlite3
import threading
import uuid
from datetime import datetime, timedelta, timezone
from functools import wraps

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


class LeaseOwnershipError(RuntimeError):
    """Raised when a caller does not own a live lease for the run."""


class IdempotencyConflict(ValueError):
    """Raised when an idempotency key is reused for different study work."""


class FrozenPlanError(ValueError):
    """Raised when a draft does not contain a valid frozen plan object."""


class FrozenPlanMismatch(ValueError):
    """Raised when submitted work differs from the draft's frozen plan."""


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

    def confirm_draft(
        self, user_id, draft_id, plan, idempotency_key, execution_mode, now
    ) -> dict:
        now = self._time(now)
        submitted_plan_json, _submitted_config_version = self._canonical_plan(
            plan, "submitted plan"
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
                    or existing["plan_json"] != frozen_plan_json
                    or existing["config_version"] != frozen_config_version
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

            run_id = self._id()
            con.execute(
                "INSERT INTO study_runs("
                "id,user_id,draft_id,idempotency_key,status,current_step,plan_json,"
                "config_version,execution_mode,created_at,updated_at) "
                "VALUES(?,?,?,?,'queued',NULL,?,?,?,?,?)",
                (
                    run_id,
                    user_id,
                    draft_id,
                    idempotency_key,
                    frozen_plan_json,
                    frozen_config_version,
                    execution_mode,
                    now,
                    now,
                ),
            )
            con.execute(
                "UPDATE study_drafts SET status='confirmed',updated_at=? "
                "WHERE id=? AND user_id=?",
                (now, draft_id, user_id),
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

    @_claim_locked
    def claim_next(self, worker_id, now, lease_seconds) -> dict | None:
        now = self._time(now)
        lease_expires_at = self._lease_expiry(now, lease_seconds)
        placeholders = ",".join("?" for _ in LEASED_STATUSES)
        con = self._connect()
        try:
            con.execute("BEGIN IMMEDIATE")
            candidate = con.execute(
                f"SELECT * FROM study_runs WHERE status IN ({placeholders}) "
                "AND (lease_owner IS NULL OR lease_expires_at IS NULL OR lease_expires_at<=?) "
                "AND (study_runs.status='cancel_requested' OR NOT EXISTS (SELECT 1 FROM study_steps "
                "WHERE study_steps.study_run_id=study_runs.id "
                "AND study_steps.step_name=study_runs.current_step "
                "AND study_steps.status='retry_wait' "
                "AND study_steps.available_at>?)) "
                "ORDER BY created_at,id LIMIT 1",
                (*LEASED_STATUSES, now, now),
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
                "(lease_owner IS NULL OR lease_expires_at IS NULL OR lease_expires_at<=?) "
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
                    now,
                    now,
                ),
            )
            if cursor.rowcount != 1:
                con.rollback()
                return None
            row = con.execute("SELECT * FROM study_runs WHERE id=?", (candidate["id"],)).fetchone()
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
            con.commit()
            self._claim_tokens.pop(run_id, None)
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
            con.commit()
            return self._run(result)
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
    ) -> dict:
        """Atomically reserve one external provider attempt before it is made."""
        started_at = self._time(started_at)
        claim = self._claim_tokens.get(run_id)
        placeholders = ",".join("?" for _ in ACTIVE_STATUSES)
        con = self._connect()
        try:
            con.execute("BEGIN IMMEDIATE")
            run = con.execute(
                "SELECT status,current_step FROM study_runs WHERE id=?", (run_id,)
            ).fetchone()
            if run is None:
                raise LookupError("run not found")
            if run["status"] not in ACTIVE_STATUSES:
                raise InvalidTransition(
                    f"provider call forbidden while run is {run['status']!r}"
                )
            if run["current_step"] != stage:
                raise InvalidTransition(
                    f"provider stage {stage!r} is not current step {run['current_step']!r}"
                )
            if claim is None:
                raise LeaseOwnershipError("this repository instance did not claim the run")
            worker_id, claim_token = claim
            claim_reference = self._claim_reference(worker_id, claim_token)
            live_claim = con.execute(
                "SELECT 1 FROM study_runs WHERE id=? AND lease_owner=? "
                "AND heartbeat_at=? AND lease_expires_at>? "
                "AND current_step=? "
                f"AND status IN ({placeholders})",
                (
                    run_id, worker_id, claim_token, started_at, stage,
                    *ACTIVE_STATUSES,
                ),
            ).fetchone()
            if live_claim is None:
                raise LeaseOwnershipError("worker does not own a live claim epoch")

            provider_call = con.execute(
                "SELECT * FROM provider_calls WHERE idempotency_key=?",
                (idempotency_key,),
            ).fetchone()
            if provider_call is None:
                provider_call_id = self._id()
                cursor = con.execute(
                    "INSERT INTO provider_calls("
                    "id,study_run_id,idempotency_key,stage,provider,operation,request_hash,"
                    "status,attempt_count,response_ref_type,response_ref_id,started_at) "
                    "SELECT ?,?,?,?,?,?,?,'reserved',?,?,?,? FROM study_runs "
                    "WHERE id=? AND lease_owner=? AND heartbeat_at=? AND lease_expires_at>? "
                    "AND current_step=? "
                    f"AND status IN ({placeholders})",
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
                        run_id,
                        worker_id,
                        claim_token,
                        started_at,
                        stage,
                        *ACTIVE_STATUSES,
                    ),
                )
                if cursor.rowcount != 1:
                    raise LeaseOwnershipError("worker lost the claim before reservation")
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
                            "request_units=0,input_tokens=0,output_tokens=0,"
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

                if (
                    provider_call["response_ref_type"] != RESERVATION_REF_TYPE
                    or provider_call["response_ref_id"] != claim_reference
                ):
                    latest_attempt = con.execute(
                        "SELECT attempt_no FROM usage_ledger WHERE provider_call_id=? "
                        "ORDER BY attempt_no DESC LIMIT 1",
                        (provider_call_id,),
                    ).fetchone()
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
                con.execute(
                    "INSERT INTO usage_ledger("
                    "id,study_run_id,provider_call_id,attempt_no,stage,provider,operation,"
                    "final_status,started_at) "
                    "VALUES(?,?,?,?,?,?,?,'reserved',?)",
                    (
                        self._id(),
                        run_id,
                        provider_call_id,
                        attempt_no,
                        stage,
                        provider,
                        operation,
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
        input_tokens=0,
        output_tokens=0,
        estimated_cost_microusd=0,
        error_code=None,
    ) -> str:
        started_at = self._time(started_at)
        authorization_now = self._time(now)
        if completed_at is None:
            raise ValueError("completed_at is required to finalize a provider attempt")
        completed_at = self._time(completed_at)
        if error_code is not None:
            error_code = self._safe_error_code(error_code)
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

            claim = self._claim_tokens.get(run_id)
            if claim is None:
                raise LeaseOwnershipError("this repository instance did not reserve the call")
            worker_id, claim_token = claim
            claim_reference = self._claim_reference(worker_id, claim_token)
            if (
                provider_call["response_ref_type"] != RESERVATION_REF_TYPE
                or provider_call["response_ref_id"] != claim_reference
            ):
                raise LeaseOwnershipError("provider reservation belongs to a stale claim epoch")
            live_claim = con.execute(
                "SELECT 1 FROM study_runs WHERE id=? AND lease_owner=? "
                "AND heartbeat_at=? AND lease_expires_at>? AND current_step=? AND "
                "status IN ('queued','collecting','screening','building_panel',"
                "'answering','synthesizing','cancel_requested')",
                (run_id, worker_id, claim_token, authorization_now, stage),
            ).fetchone()
            if live_claim is None:
                raise LeaseOwnershipError("provider reservation claim is no longer live")

            cursor = con.execute(
                "UPDATE usage_ledger SET final_status=?,request_units=?,input_tokens=?,"
                "output_tokens=?,estimated_cost_microusd=?,started_at=?,completed_at=?,"
                "error_code=? WHERE provider_call_id=? AND attempt_no=? "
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
            result["checkpoint"] = json.loads(result["checkpoint_json"])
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
