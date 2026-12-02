from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
import threading
import uuid
from typing import Callable
from core.schemas import validate_and_normalize_url

def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()

@dataclass
class AuditJob:
    job_id: str
    target_url: str
    status: str = "queued"
    progress: str = "Queued for execution"
    created_at: str = field(default_factory=_utc_now)
    started_at: str | None = None
    finished_at: str | None = None
    result: dict | None = None
    error: str | None = None

    def to_dict(self) -> dict:
        return asdict(self)

class JobManager:
    def __init__(self):
        self._jobs: dict[str, AuditJob] = {}
        self._lock = threading.Lock()

    def create_job(self, raw_url: str) -> AuditJob:
        clean_url = validate_and_normalize_url(raw_url)
        job_id = f"job_{uuid.uuid4().hex[:10]}"
        job = AuditJob(job_id=job_id, target_url=clean_url)
        with self._lock:
            self._jobs[job_id] = job
        return job

    def get_job(self, job_id: str) -> AuditJob | None:
        with self._lock:
            return self._jobs.get(job_id)

    def list_jobs(self, limit: int = 20) -> list[dict]:
        with self._lock:
            items = list(self._jobs.values())[-limit:]
        return [j.to_dict() for j in reversed(items)]

    def run_async(self, job_id: str, worker_fn: Callable[[str], dict]) -> threading.Thread:
        job = self.get_job(job_id)
        if not job:
            raise KeyError(f"Unknown job_id: {job_id}")

        def _runner():
            with self._lock:
                job.status = "running"
                job.progress = "Running multi-persona audit..."
                job.started_at = _utc_now()
            try:
                report = worker_fn(job.target_url)
                with self._lock:
                    job.result = report
                    job.status = "completed"
                    job.progress = "Audit completed"
                    job.finished_at = _utc_now()
            except Exception as exc:
                with self._lock:
                    job.error = str(exc)
                    job.status = "failed"
                    job.progress = "Audit failed"
                    job.finished_at = _utc_now()

        t = threading.Thread(target=_runner, daemon=True)
        t.start()
        return t