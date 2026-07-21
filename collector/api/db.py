# -*- coding: utf-8 -*-
"""app.db：账号 / token / session / 历史报告 的数据层。独立库，不碰 tesla.db。"""
import os
import sqlite3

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
  created_at TEXT NOT NULL
);
"""

def connect():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    return con

def init_db():
    con = connect()
    con.executescript(_SCHEMA)
    cols = [r[1] for r in con.execute("PRAGMA table_info(email_tokens)")]
    if "attempts" not in cols:
        con.execute("ALTER TABLE email_tokens ADD COLUMN attempts INTEGER NOT NULL DEFAULT 0")
    user_cols = [r[1] for r in con.execute("PRAGMA table_info(app_users)")]
    if "preferred_locale" not in user_cols:
        con.execute("ALTER TABLE app_users ADD COLUMN preferred_locale TEXT")
    report_cols = [r[1] for r in con.execute("PRAGMA table_info(user_reports)")]
    if "source_locale" not in report_cols:
        con.execute("ALTER TABLE user_reports ADD COLUMN source_locale TEXT NOT NULL DEFAULT 'en'")
    con.commit()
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
def create_code(user_id, code, purpose, expires_at):
    con = connect()
    con.execute("DELETE FROM email_tokens WHERE user_id=? AND purpose=? AND used_at IS NULL",
                (user_id, purpose))
    con.execute("INSERT INTO email_tokens(user_id,token,purpose,expires_at,attempts) VALUES(?,?,?,?,0)",
                (user_id, code, purpose, expires_at))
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
    con = connect()
    cur = con.execute(
        "INSERT INTO user_reports(user_id,query,report_json,source_locale,created_at) VALUES(?,?,?,?,?)",
        (user_id, query, report_json, source_locale, created_at))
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
