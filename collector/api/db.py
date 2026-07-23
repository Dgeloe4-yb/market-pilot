# -*- coding: utf-8 -*-
"""app.db：账号 / token / session / 历史报告 的数据层。独立库，不碰 tesla.db。"""
import os
import sqlite3
import time

from research.schema import apply_research_migrations
from research.repository import localization_source_is_valid

_BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # collector/
DB_PATH = os.environ.get("APP_DB", os.path.join(_BASE, "data", "app.db"))

_SCHEMA = """
CREATE TABLE IF NOT EXISTS app_users (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  email TEXT UNIQUE NOT NULL,
  password_hash TEXT NOT NULL,
  is_verified INTEGER NOT NULL DEFAULT 0,
  preferred_locale TEXT,
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS email_tokens (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER NOT NULL,
  token TEXT NOT NULL,
  purpose TEXT NOT NULL,
  locale TEXT NOT NULL DEFAULT 'en',
  expires_at TEXT NOT NULL,
  used_at TEXT,
  attempts INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS sessions (
  token TEXT PRIMARY KEY,
  user_id INTEGER NOT NULL,
  created_at TEXT NOT NULL,
  expires_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS user_reports (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER NOT NULL,
  query TEXT NOT NULL,
  report_json TEXT NOT NULL,
  source_locale TEXT NOT NULL DEFAULT 'en',
  source_hash TEXT,
  localization_schema TEXT,
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS report_localizations (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  report_id INTEGER NOT NULL,
  target_locale TEXT NOT NULL,
  status TEXT NOT NULL,
  content_json TEXT,
  source_hash TEXT NOT NULL,
  translator_version TEXT NOT NULL,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  attempt_count INTEGER NOT NULL DEFAULT 1,
  claimed_at TEXT,
  error_code TEXT,
  UNIQUE(report_id,target_locale,source_hash,translator_version)
);
"""

def connect():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA busy_timeout=5000")
    con.execute("PRAGMA foreign_keys=ON")
    return con


def _apply_auth_schema(con):
    for statement in _SCHEMA.split(";"):
        if statement.strip():
            con.execute(statement)


def _enable_wal(con):
    deadline = time.monotonic() + 5
    while True:
        try:
            con.execute("PRAGMA journal_mode=WAL")
            return
        except sqlite3.OperationalError as exc:
            if "locked" not in str(exc).casefold() or time.monotonic() >= deadline:
                raise
            time.sleep(0.01)


def init_db():
    con = connect()
    try:
        _enable_wal(con)
        con.execute("BEGIN IMMEDIATE")
        try:
            _apply_auth_schema(con)
            cols = [r[1] for r in con.execute("PRAGMA table_info(email_tokens)")]
            if "attempts" not in cols:
                con.execute("ALTER TABLE email_tokens ADD COLUMN attempts INTEGER NOT NULL DEFAULT 0")
            if "locale" not in cols:
                con.execute("ALTER TABLE email_tokens ADD COLUMN locale TEXT NOT NULL DEFAULT 'en'")
            user_cols = [r[1] for r in con.execute("PRAGMA table_info(app_users)")]
            if "preferred_locale" not in user_cols:
                con.execute("ALTER TABLE app_users ADD COLUMN preferred_locale TEXT")
            report_cols = [r[1] for r in con.execute("PRAGMA table_info(user_reports)")]
            if "source_locale" not in report_cols:
                con.execute("ALTER TABLE user_reports ADD COLUMN source_locale TEXT NOT NULL DEFAULT 'en'")
            if "source_hash" not in report_cols:
                con.execute("ALTER TABLE user_reports ADD COLUMN source_hash TEXT")
            if "localization_schema" not in report_cols:
                con.execute("ALTER TABLE user_reports ADD COLUMN localization_schema TEXT")
        except Exception:
            con.rollback()
            raise
        else:
            con.commit()
        apply_research_migrations(con)
    finally:
        con.close()

# ---- users ----
def create_user(email, password_hash, created_at):
    con = connect()
    cur = con.execute(
        "INSERT INTO app_users(email,password_hash,is_verified,created_at) VALUES(?,?,0,?)",
        (email, password_hash, created_at))
    con.commit()
    uid = cur.lastrowid
    con.close()
    return uid

def get_user_by_email(email):
    con = connect()
    row = con.execute("SELECT * FROM app_users WHERE email=?", (email,)).fetchone()
    con.close()
    return row

def get_user_by_id(uid):
    con = connect()
    row = con.execute("SELECT * FROM app_users WHERE id=?", (uid,)).fetchone()
    con.close()
    return row

def set_verified(uid):
    con = connect()
    con.execute("UPDATE app_users SET is_verified=1 WHERE id=?", (uid,))
    con.commit(); con.close()

def update_password(uid, password_hash):
    con = connect()
    con.execute("UPDATE app_users SET password_hash=? WHERE id=?", (password_hash, uid))
    con.commit(); con.close()

def update_preferred_locale(uid, locale):
    con = connect()
    con.execute("UPDATE app_users SET preferred_locale=? WHERE id=?", (locale, uid))
    con.commit(); con.close()

# ---- email_tokens ----
def create_code(user_id, code, purpose, expires_at, locale="en"):
    con = connect()
    con.execute("DELETE FROM email_tokens WHERE user_id=? AND purpose=? AND used_at IS NULL",
                (user_id, purpose))
    con.execute("INSERT INTO email_tokens(user_id,token,purpose,locale,expires_at,attempts) VALUES(?,?,?,?,?,0)",
                (user_id, code, purpose, locale, expires_at))
    con.commit(); con.close()

def get_active_code(user_id, purpose):
    con = connect()
    row = con.execute(
        "SELECT * FROM email_tokens WHERE user_id=? AND purpose=? AND used_at IS NULL "
        "ORDER BY id DESC LIMIT 1", (user_id, purpose)).fetchone()
    con.close()
    return row

def incr_code_attempt(token_id):
    con = connect()
    con.execute("UPDATE email_tokens SET attempts=attempts+1 WHERE id=?", (token_id,))
    con.commit(); con.close()

def use_code(token_id, used_at):
    con = connect()
    con.execute("UPDATE email_tokens SET used_at=? WHERE id=?", (used_at, token_id))
    con.commit(); con.close()

# ---- sessions ----
def create_session(token, user_id, created_at, expires_at):
    con = connect()
    con.execute("INSERT INTO sessions(token,user_id,created_at,expires_at) VALUES(?,?,?,?)",
                (token, user_id, created_at, expires_at))
    con.commit(); con.close()

def get_session(token):
    con = connect()
    row = con.execute("SELECT * FROM sessions WHERE token=?", (token,)).fetchone()
    con.close()
    return row

def delete_session(token):
    con = connect()
    con.execute("DELETE FROM sessions WHERE token=?", (token,))
    con.commit(); con.close()

def delete_user_sessions(user_id):
    con = connect()
    con.execute("DELETE FROM sessions WHERE user_id=?", (user_id,))
    con.commit(); con.close()

# ---- user_reports ----
def save_report(user_id, query, report_json, source_locale, created_at):
    import hashlib
    digest = hashlib.sha256(report_json.encode("utf-8")).hexdigest()
    con = connect()
    cur = con.execute(
        "INSERT INTO user_reports(user_id,query,report_json,source_locale,source_hash,localization_schema,created_at) VALUES(?,?,?,?,?,?,?)",
        (user_id, query, report_json, source_locale, digest, "report-localization-v1", created_at))
    con.commit()
    rid = cur.lastrowid
    con.close()
    return rid

def list_reports(user_id):
    con = connect()
    rows = con.execute(
        "SELECT id,query,created_at FROM user_reports WHERE user_id=? ORDER BY id DESC",
        (user_id,)).fetchall()
    con.close()
    return [dict(r) for r in rows]

def get_report(report_id, user_id):
    con = connect()
    row = con.execute("SELECT * FROM user_reports WHERE id=? AND user_id=?",
                      (report_id, user_id)).fetchone()
    con.close()
    return dict(row) if row else None

def claim_report_localization(report_id, target_locale, source_hash, translator_version,
                              now, retry_failed=False, stale_before=None):
    con = connect()
    try:
        con.execute("BEGIN IMMEDIATE")
        row = con.execute(
            "SELECT * FROM report_localizations WHERE report_id=? AND target_locale=? AND source_hash=? AND translator_version=?",
            (report_id, target_locale, source_hash, translator_version)).fetchone()
        claimed = False
        if row is None:
            cur = con.execute(
                "INSERT INTO report_localizations(report_id,target_locale,status,source_hash,translator_version,created_at,updated_at,attempt_count,claimed_at) VALUES(?,?,'pending',?,?,?,?,1,?)",
                (report_id, target_locale, source_hash, translator_version, now, now, now))
            row = con.execute("SELECT * FROM report_localizations WHERE id=?", (cur.lastrowid,)).fetchone()
            claimed = True
        elif (row["status"] == "failed" and retry_failed) or (
                row["status"] == "pending" and stale_before and row["claimed_at"] and row["claimed_at"] < stale_before):
            con.execute(
                "UPDATE report_localizations SET status='pending',content_json=NULL,error_code=NULL,updated_at=?,claimed_at=?,attempt_count=attempt_count+1 WHERE id=?",
                (now, now, row["id"]))
            row = con.execute("SELECT * FROM report_localizations WHERE id=?", (row["id"],)).fetchone()
            claimed = True
        con.commit()
        result = dict(row)
        result["claimed"] = claimed
        return result
    finally:
        con.close()


def enqueue_m3_report_localization(
    report_id,
    study_run_id,
    report_version_id,
    target_locale,
    source_hash,
    version_source_hash,
    translator_version,
    now,
):
    """Persist one versioned-report localization job without starting I/O."""

    job_key = (
        f"{study_run_id}:report_localization:{report_version_id}:"
        f"{target_locale}:{translator_version}"
    )
    con = connect()
    try:
        con.execute("BEGIN IMMEDIATE")
        source = con.execute(
            "SELECT ur.id AS user_report_id,ur.user_id AS report_user_id,"
            "ur.report_json,ur.source_hash AS user_source_hash,"
            "ur.source_locale AS user_source_locale,ur.localization_schema,"
            "sr.id AS run_id,sr.user_id AS run_user_id,sr.status AS run_status,"
            "sr.report_id AS run_report_id,rv.id AS version_id,"
            "rv.report_id AS version_report_id,rv.study_run_id AS version_run_id,"
            "rv.content_json AS version_content_json,"
            "rv.source_hash AS stored_version_source_hash,"
            "rv.source_locale AS version_source_locale "
            "FROM user_reports ur JOIN study_runs sr ON sr.report_id=ur.id "
            "JOIN report_versions rv ON rv.study_run_id=sr.id "
            "WHERE ur.id=? AND sr.id=? AND rv.id=?",
            (report_id, study_run_id, report_version_id),
        ).fetchone()
        validation_source = dict(source) if source is not None else {}
        validation_source.update({
            "report_id": report_id,
            "source_hash": source_hash,
            "target_locale": target_locale,
            "translator_version": translator_version,
            "study_run_id": study_run_id,
            "report_version_id": report_version_id,
            "version_source_hash": version_source_hash,
            "job_key": job_key,
        })
        if source is None or not localization_source_is_valid(validation_source):
            raise ValueError("invalid versioned localization source")
        row = con.execute(
            "SELECT * FROM report_localizations WHERE report_id=? "
            "AND target_locale=? AND source_hash=? AND translator_version=?",
            (report_id, target_locale, source_hash, translator_version),
        ).fetchone()
        if row is None:
            cursor = con.execute(
                "INSERT INTO report_localizations(report_id,target_locale,status,"
                "source_hash,translator_version,created_at,updated_at,attempt_count) "
                "VALUES(?,?,'pending',?,?,?,?,0)",
                (
                    report_id, target_locale, source_hash, translator_version,
                    now, now,
                ),
            )
            localization_id = cursor.lastrowid
            con.execute(
                "INSERT INTO report_localization_jobs(localization_id,study_run_id,"
                "report_version_id,version_source_hash,job_key) VALUES(?,?,?,?,?)",
                (
                    localization_id, study_run_id, report_version_id,
                    version_source_hash, job_key,
                ),
            )
        else:
            localization_id = row["id"]
            job = con.execute(
                "SELECT * FROM report_localization_jobs WHERE localization_id=?",
                (localization_id,),
            ).fetchone()
            if (
                job is None
                or job["study_run_id"] != study_run_id
                or job["report_version_id"] != report_version_id
                or job["version_source_hash"] != version_source_hash
                or job["job_key"] != job_key
            ):
                raise ValueError("localization key refers to different work")
            validation_source.update({
                "report_id": row["report_id"],
                "source_hash": row["source_hash"],
                "target_locale": row["target_locale"],
                "translator_version": row["translator_version"],
                "study_run_id": job["study_run_id"],
                "report_version_id": job["report_version_id"],
                "version_source_hash": job["version_source_hash"],
                "job_key": job["job_key"],
            })
            if not localization_source_is_valid(validation_source):
                raise ValueError("invalid versioned localization source")
            if row["status"] == "failed":
                con.execute(
                    "UPDATE report_localizations SET status='pending',content_json=NULL,"
                    "error_code=NULL,updated_at=?,claimed_at=NULL WHERE id=?",
                    (now, localization_id),
                )
                con.execute(
                    "UPDATE report_localization_jobs SET lease_owner=NULL,"
                    "lease_expires_at=NULL,heartbeat_at=NULL WHERE localization_id=?",
                    (localization_id,),
                )
        result = con.execute(
            "SELECT * FROM report_localizations WHERE id=?", (localization_id,)
        ).fetchone()
        con.commit()
        return dict(result)
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()

def complete_report_localization(localization_id, content_json, now):
    con = connect()
    con.execute("UPDATE report_localizations SET status='ready',content_json=?,updated_at=?,error_code=NULL WHERE id=?",
                (content_json, now, localization_id))
    con.commit(); con.close()

def fail_report_localization(localization_id, error_code, now):
    con = connect()
    con.execute("UPDATE report_localizations SET status='failed',content_json=NULL,updated_at=?,error_code=? WHERE id=?",
                (now, error_code, localization_id))
    con.commit(); con.close()

def get_report_localization(report_id, target_locale, source_hash, translator_version):
    con = connect()
    row = con.execute(
        "SELECT * FROM report_localizations WHERE report_id=? AND target_locale=? AND source_hash=? AND translator_version=?",
        (report_id, target_locale, source_hash, translator_version)).fetchone()
    con.close()
    return dict(row) if row else None

def get_latest_ready_report_localization(report_id, target_locale, source_hash, exclude_version=None):
    con = connect()
    if exclude_version:
        row = con.execute(
            "SELECT * FROM report_localizations WHERE report_id=? AND target_locale=? AND source_hash=? AND status='ready' AND translator_version<>? ORDER BY updated_at DESC,id DESC LIMIT 1",
            (report_id, target_locale, source_hash, exclude_version)).fetchone()
    else:
        row = con.execute(
            "SELECT * FROM report_localizations WHERE report_id=? AND target_locale=? AND source_hash=? AND status='ready' ORDER BY updated_at DESC,id DESC LIMIT 1",
            (report_id, target_locale, source_hash)).fetchone()
    con.close()
    return dict(row) if row else None
