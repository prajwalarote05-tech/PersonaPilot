import os
import json
from fastapi import FastAPI
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel
from studio_engine import run_studio_audit, OUTPUT_DIR, RUNS_DIR, HISTORY_FILE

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