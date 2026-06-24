# -*- coding: utf-8 -*-
"""产品接口：run/job（迁自 serve.py，加鉴权）+ 历史报告。
run 跑完把已脱敏报告按 user 落 user_reports。"""
import json, uuid, threading
from fastapi import APIRouter, Depends, HTTPException
from api import db, security as sec
from api.deps import current_user
import gov3_run

router = APIRouter(prefix="/api")
JOBS = {}  # job_id -> {status, progress, result, user_id}

@router.get("/run")
def run(q: str, user=Depends(current_user)):
    import gate
    r = gate.route(q)
    if r["kind"] != "pass":
        return {"kind": r["kind"], "message": r["message"]}
    jid = uuid.uuid4().hex[:12]
    JOBS[jid] = {"status": "running", "progress": {"stage": "start"}, "user_id": user["id"], "query": q}
    def work(jid=jid, q=q, uid=user["id"]):
        state = {"stage": "start"}
        def prog(stage, kw):
            state.update(kw); state["stage"] = stage
            if jid in JOBS:
                JOBS[jid]["progress"] = dict(state)
        try:
            res = gov3_run.run_with_progress(q, progress=prog)
            JOBS[jid] = {"status": "done", "result": res, "user_id": uid}
            db.save_report(uid, q, json.dumps(res, ensure_ascii=False), sec.now_iso())
        except Exception as e:
            JOBS[jid] = {"status": "error", "error": str(e)[:200], "user_id": uid}
    threading.Thread(target=work, daemon=True).start()
    return {"kind": "pass", "job_id": jid}

@router.get("/job")
def job(id: str, user=Depends(current_user)):
    j = JOBS.get(id)
    if not j:
        return {"status": "unknown"}
    if j.get("user_id") != user["id"]:
        raise HTTPException(status_code=404, detail="任务不存在")
    return j

@router.get("/reports")
def reports(user=Depends(current_user)):
    return {"reports": db.list_reports(user["id"])}

@router.get("/reports/{report_id}")
def report_detail(report_id: int, user=Depends(current_user)):
    row = db.get_report(report_id, user["id"])
    if not row:
        raise HTTPException(status_code=404, detail="报告不存在")
    row["report"] = json.loads(row.pop("report_json"))
    return row
