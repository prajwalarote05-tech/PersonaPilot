import os
import json
from fastapi import FastAPI
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel
from core.engine import run_studio_audit, OUTPUT_DIR, RUNS_DIR, HISTORY_FILE

os.makedirs(RUNS_DIR, exist_ok=True)
app = FastAPI(title="PersonaPilot Studio")
app.mount("/audits", StaticFiles(directory=OUTPUT_DIR), name="audits")


class AuditRequest(BaseModel):
    url: str


@app.get("/")
def serve_ui():
    return FileResponse("index.html")


@app.get("/api/history")
def get_history():
    if not os.path.exists(HISTORY_FILE):
        return []
    with open(HISTORY_FILE, "r", encoding="utf-8") as f:
        return json.load(f)


@app.get("/api/report/{run_id}")
def get_run_report(run_id: str):
    report_path = os.path.join(RUNS_DIR, run_id, "report.json")
    if not os.path.exists(report_path):
        return JSONResponse({"error": "Not found"}, status_code=404)
    with open(report_path, "r", encoding="utf-8") as f:
        return json.load(f)


@app.post("/api/audit")
async def trigger_audit(req: AuditRequest):
    return await run_in_threadpool(run_studio_audit, req.url, 2)


# --- Async Job Queue Endpoints ---
from fastapi import HTTPException as _JobHTTPException
from pydantic import BaseModel as _JobBaseModel
from core.jobs import JobManager as _JobManager
from api.audit import run_cloud_audit as _run_cloud_audit

_job_manager = _JobManager()

class _JobRequest(_JobBaseModel):
    url: str

@app.post("/api/jobs")
def create_audit_job(req: _JobRequest):
    try:
        job = _job_manager.create_job(req.url)
    except ValueError as exc:
        raise _JobHTTPException(status_code=400, detail=str(exc))
    _job_manager.run_async(job.job_id, _run_cloud_audit)
    return job.to_dict()

@app.get("/api/jobs")
def list_audit_jobs():
    return {"jobs": _job_manager.list_jobs()}

@app.get("/api/jobs/{job_id}")
def get_audit_job(job_id: str):
    job = _job_manager.get_job(job_id)
    if not job:
        raise _JobHTTPException(status_code=404, detail="Job not found")
    return job.to_dict()
