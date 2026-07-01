# -*- coding: utf-8 -*-
"""Local development seed data for the research pipeline.

The real research database lives outside git. This module only creates a
deterministic, sanitized fallback when the local tesla.db is missing or empty,
so the product can be tested end-to-end after a fresh checkout.
"""
import datetime
import json
import os
import sqlite3


FOCUS_DISTRIBUTION = [
    ("价格", "Price and incentives", 108),
    ("外观", "Design and aesthetics", 28),
    ("空间", "Space and practicality", 22),
    ("智驾FSD", "FSD and driver assistance", 18),
    ("充电", "Charging and range", 14),
    ("安全", "Safety and trust", 10),
    ("服务", "Service experience", 5),
]

STAGES = ["Owner", "Ready to buy", "Considering", "Wait-and-see", "Comparing options"]
REGIONS = ["California", "Texas", "New York", "Washington", "Ontario", "British Columbia"]
ACCOUNTS = ["regular", "creator"]

PRICE_OPINIONS = [
    "I care less about the sticker price than the final out-the-door cost after incentives.",
    "Frequent discounts make me wait, because buying one month too early can feel painful.",
    "If the offer is transparent and local incentives are easy to claim, the price feels fair.",
    "The car is attractive, but I would still compare used prices before committing.",
    "Price drops help new buyers, but they also make owners worry about resale value.",
]

DESIGN_OPINIONS = [
    "The minimalist look is a major reason I keep Tesla on my shortlist.",
    "I like the exterior, but some interior choices feel too sparse for the price.",
    "The design still feels recognizable and clean compared with many alternatives.",
]

PRACTICAL_OPINIONS = [
    "Space, comfort, and charging convenience matter more to me than acceleration numbers.",
    "I would need a clear charging plan before choosing it as a family car.",
    "Daily practicality is strong, but road-trip planning still affects confidence.",
]

FSD_OPINIONS = [
    "I would not pay extra for FSD until the capability feels more dependable.",
    "Driver assistance is interesting, but I treat it as a bonus rather than the core reason to buy.",
    "The technology story is strong, yet expectations need to be managed carefully.",
]

SAFETY_OPINIONS = [
    "Brand trust matters, especially when online debates about safety become intense.",
    "I want reassurance from real owners, not just specifications or ads.",
]


def _has_required_tables(db_path):
    if not os.path.exists(db_path) or os.path.getsize(db_path) == 0:
        return False
    con = sqlite3.connect(db_path)
    try:
        tables = {
            r[0]
            for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }
        return {"gov_agents", "gov_comments"}.issubset(tables)
    finally:
        con.close()


def ensure_research_db(db_path):
    """Create a sanitized local seed DB only when the research DB is absent."""
    if _has_required_tables(db_path):
        return False
    if os.path.exists(db_path) and os.path.getsize(db_path) > 0:
        return False
    os.makedirs(os.path.dirname(db_path), exist_ok=True)
    _write_seed(db_path)
    return True


def _agent_schema(con):
    con.execute("""CREATE TABLE IF NOT EXISTS gov_agents (
        user_id TEXT PRIMARY KEY,
        role TEXT,
        nickname TEXT,
        gender TEXT,
        ip TEXT,
        account TEXT,
        richness INT,
        is_practitioner INT,
        occupation TEXT,
        focus_points TEXT,
        decision_stage TEXT,
        stance_signals TEXT,
        grounding TEXT,
        profile_json TEXT,
        built_at TEXT
    )""")


def _comments_schema(con):
    con.execute("""CREATE TABLE IF NOT EXISTS gov_comments (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        text TEXT,
        likes INT,
        matched_rule TEXT,
        status TEXT,
        drop_reason TEXT
    )""")


def _focus_for_index(index):
    pos = index
    for key, label, count in FOCUS_DISTRIBUTION:
        if pos <= count:
            return key, label
        pos -= count
    return FOCUS_DISTRIBUTION[-1][0], FOCUS_DISTRIBUTION[-1][1]


def _opinion_for(focus_key, index):
    if focus_key == "价格":
        return PRICE_OPINIONS[index % len(PRICE_OPINIONS)]
    if focus_key == "外观":
        return DESIGN_OPINIONS[index % len(DESIGN_OPINIONS)]
    if focus_key in ("空间", "充电"):
        return PRACTICAL_OPINIONS[index % len(PRACTICAL_OPINIONS)]
    if focus_key == "智驾FSD":
        return FSD_OPINIONS[index % len(FSD_OPINIONS)]
    if focus_key in ("安全", "服务"):
        return SAFETY_OPINIONS[index % len(SAFETY_OPINIONS)]
    return PRICE_OPINIONS[index % len(PRICE_OPINIONS)]


def _stance(focus_key, focus_label, stage, opinion, index):
    intent = "looking for the best timing to buy" if focus_key == "价格" else "checking real owner experience"
    demand = "clearer total-cost information" if focus_key == "价格" else "more practical proof from owners"
    occupation = "sales consultant" if index in (19, 57, 103, 141, 188) else "NA"
    cells = {
        "决策阶段": {"值": stage, "置信度": "high", "证据": opinion},
        "核心关注点": {"值": [focus_label], "置信度": "high", "证据": opinion},
        "具体意图": {"值": intent, "置信度": "mid", "证据": opinion},
        "潜在需求": {"值": demand, "置信度": "mid", "证据": opinion},
    }
    if occupation != "NA":
        cells["职业"] = {"值": occupation, "置信度": "mid", "证据": "mentions sales and customer questions"}
    return cells, occupation


def _write_seed(db_path):
    con = sqlite3.connect(db_path)
    try:
        _agent_schema(con)
        _comments_schema(con)
        con.execute("DELETE FROM gov_agents")
        con.execute("DELETE FROM gov_comments")
        now = f"{datetime.datetime.now():%Y-%m-%d %H:%M:%S}"
        for i in range(1, 206):
            focus_key, focus_label = _focus_for_index(i)
            stage = STAGES[i % len(STAGES)]
            opinion = _opinion_for(focus_key, i)
            stance, occupation = _stance(focus_key, focus_label, stage, opinion, i)
            nick = f"respondent_{i:03d}"
            profile = {
                "基础层": {
                    "用户名": nick,
                    "性别": "NA",
                    "IP属地": REGIONS[i % len(REGIONS)],
                    "账号类型": ACCOUNTS[i % len(ACCOUNTS)],
                },
                "推断层": stance,
            }
            grounding = f"Source comment: {opinion}"
            con.execute(
                "INSERT OR REPLACE INTO gov_agents VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    f"seed_{i:03d}",
                    "commenter",
                    nick,
                    "NA",
                    REGIONS[i % len(REGIONS)],
                    ACCOUNTS[i % len(ACCOUNTS)],
                    4 if occupation == "NA" else 5,
                    1 if occupation != "NA" else 0,
                    "" if occupation == "NA" else occupation,
                    json.dumps([focus_key], ensure_ascii=False),
                    stage,
                    json.dumps(stance, ensure_ascii=False),
                    grounding,
                    json.dumps(profile, ensure_ascii=False),
                    now,
                ),
            )
        for i in range(1, 272):
            focus_key, _ = _focus_for_index(((i - 1) % 205) + 1)
            text = _opinion_for(focus_key, i)
            con.execute(
                "INSERT INTO gov_comments(text, likes, matched_rule, status, drop_reason) VALUES (?,?,?,?,?)",
                (text, (i * 7) % 180, focus_key, "kept", ""),
            )
        con.commit()
    finally:
        con.close()
