# -*- coding: utf-8 -*-
"""
动作3 · Phase② 离线层 —— 建「虚拟用户底座」gov_agents（治理 L3）
==================================================================
血缘纪律：只读上一层 gov_profiles(L2)，结论写新表 gov_agents(L3)，下层表永不动。

核心原则（和用户对齐 4 轮的结论）：
  · 真相来源 = 数据，不是嘴。本层【纯确定性打包，零 LLM 调用 → 零编造风险】。
  · 作答池 = 205 个「可用」画像（信号饱满度 ≥1）；硬排除 88 个空画像
    （spike 已证：空画像必编，让它们闭嘴是诚实的第一道物理保证）。
  · 每个 agent 只装【确定性、可回链真实原话】的字段；
    "叙事/态度"这类生成物留到 Phase③ 作答时按需生成，且必须带原话证据。

用法：
  python gov3_personas.py            # 全量重建 gov_agents（幂等）
"""
import os, sys, json, sqlite3, datetime

TOPIC = "tesla"
HERE = os.path.dirname(__file__)
DB = os.path.join(HERE, "data", TOPIC, f"{TOPIC}.db")
LOG = os.path.join(HERE, "data", TOPIC, "gov.log")

# 推断层 7 字段（信号饱满度 = 其中非 NA 的个数）
INF_FIELDS = ["年龄", "人生阶段", "职业", "决策阶段", "核心关注点", "具体意图", "潜在需求"]
PRACTITIONER_KW = ["销售", "员工", "从业", "顾问", "测评人"]   # 职业里命中即打"从业者"标


def richness(p):
    """信号饱满度 = 推断层非 NA 字段数（核心关注点为非空 list 才算）。"""
    inf = p.get("推断层", {})
    n = 0
    for k in INF_FIELDS:
        v = inf.get(k, {}).get("值")
        if isinstance(v, list):
            if v:
                n += 1
        elif v and v != "NA":
            n += 1
    return n


def stance_signals(p):
    """抽出推断层里所有非 NA 的 (值/置信度/证据) —— 这是 Phase③ 喂 LLM 的'可推演态度的真实依据'。"""
    inf = p.get("推断层", {})
    out = {}
    for k in INF_FIELDS:
        cell = inf.get(k, {})
        v = cell.get("值")
        empty = (isinstance(v, list) and not v) or (not isinstance(v, list) and (not v or v == "NA"))
        if not empty:
            out[k] = {"值": v, "置信度": cell.get("置信度", ""), "证据": cell.get("证据", "")}
    return out


def grounding_text(intext):
    """input_text 里从【ta 发布的笔记】/【ta 的评论】往后 = 真实原话（证据来源）。"""
    if not intext:
        return ""
    for marker in ("【ta 发布的笔记】", "【ta 的评论"):
        i = intext.find(marker)
        if i >= 0:
            return intext[i:].strip()
    return intext.strip()


def ensure_table(db):
    db.execute("""CREATE TABLE IF NOT EXISTS gov_agents (
        user_id        TEXT PRIMARY KEY,
        role           TEXT,          -- 作者 / 评论者
        nickname       TEXT,
        gender         TEXT,
        ip             TEXT,
        account        TEXT,          -- 普通 / 创作者
        richness       INT,           -- 信号饱满度 1-7
        is_practitioner INT,          -- 从业者标签 0/1
        occupation     TEXT,          -- 职业值（从业者展示用）
        focus_points   TEXT,          -- 核心关注点 JSON list  ← 能力闸相关性索引
        decision_stage TEXT,          -- 决策阶段值
        stance_signals TEXT,          -- 推断层非NA项 JSON      ← 作答时喂LLM的真实依据
        grounding      TEXT,          -- 真实原话               ← 证据来源
        profile_json   TEXT,          -- 完整画像留底
        built_at       TEXT
    )""")


def log(msg, fh=None):
    line = f"[{datetime.datetime.now():%Y-%m-%d %H:%M:%S}] {msg}"
    print(line)
    if fh:
        fh.write(line + "\n")


def main():
    db = sqlite3.connect(DB)
    fh = open(LOG, "a", encoding="utf-8")
    log("=== 动作3 Phase② 建虚拟用户底座 gov_agents 开始 ===", fh)
    ensure_table(db)

    rows = list(db.execute(
        "SELECT user_id, role, nickname, input_text, profile_json FROM gov_profiles WHERE ok=1"))
    log(f"读入 gov_profiles(ok=1)：{len(rows)} 份", fh)

    db.execute("DELETE FROM gov_agents")          # 幂等重建（不动 gov_profiles 及下层）
    now = f"{datetime.datetime.now():%Y-%m-%d %H:%M:%S}"

    kept = dropped_empty = practitioners = 0
    layer = {"富(>=4)": 0, "薄(1-3)": 0}
    for uid, role, nick, intext, pj in rows:
        try:
            p = json.loads(pj)
        except Exception:
            continue
        r = richness(p)
        if r == 0:                                # 硬排除空画像（让它们闭嘴）
            dropped_empty += 1
            continue

        base = p.get("基础层", {})
        inf = p.get("推断层", {})
        occ = (inf.get("职业", {}).get("值") or "")
        occ = "" if occ == "NA" else occ
        is_prac = 1 if any(w in occ for w in PRACTITIONER_KW) else 0
        focus = inf.get("核心关注点", {}).get("值", [])
        if not isinstance(focus, list):
            focus = []
        dstage = inf.get("决策阶段", {}).get("值")
        dstage = "" if (not dstage or dstage == "NA") else dstage

        db.execute("INSERT OR REPLACE INTO gov_agents VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (
            uid, role,
            base.get("用户名") or nick or "NA",
            base.get("性别", "NA"), base.get("IP属地", "NA"), base.get("账号类型", "NA"),
            r, is_prac, occ,
            json.dumps(focus, ensure_ascii=False),
            dstage,
            json.dumps(stance_signals(p), ensure_ascii=False),
            grounding_text(intext),
            json.dumps(p, ensure_ascii=False),
            now,
        ))
        kept += 1
        practitioners += is_prac
        layer["富(>=4)" if r >= 4 else "薄(1-3)"] += 1

    db.commit()
    log(f"建成 gov_agents：{kept} 个虚拟用户（{layer}）", fh)
    log(f"  硬排除空画像(信号0)：{dropped_empty} 个", fh)
    log(f"  从业者标签：{practitioners} 个", fh)
    # 自检断言：必须吻合已验证的 205 / 88
    assert kept == 205, f"期望 205 可用，实得 {kept}"
    assert dropped_empty == 88, f"期望排除 88 空，实得 {dropped_empty}"
    log("  自检通过：205 可用 / 88 排除，与 handoff 分层一致 ✓", fh)
    log("=== Phase② 完成，底座写入 gov_agents 表 ===", fh)
    fh.close()
    db.close()


if __name__ == "__main__":
    main()
