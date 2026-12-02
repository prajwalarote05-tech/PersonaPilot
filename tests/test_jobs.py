import pytest
from core.jobs import JobManager

def test_job_lifecycle_success():
    mgr = JobManager()
    job = mgr.create_job("python.org")
    assert job.status == "queued"
    assert job.target_url == "https://python.org"
    t = mgr.run_async(job.job_id, lambda url: {"target_url": url, "overall_score": 94})
    t.join(timeout=2)
    done = mgr.get_job(job.job_id)
    assert done.status == "completed"
    assert done.result["overall_score"] == 94
    assert done.error is None

def test_job_lifecycle_failure():
    mgr = JobManager()
    job = mgr.create_job("https://example.com")
    def _boom(_url):
        raise RuntimeError("Browser crashed")
    t = mgr.run_async(job.job_id, _boom)
    t.join(timeout=2)
    done = mgr.get_job(job.job_id)
    assert done.status == "failed"
    assert "Browser crashed" in done.error

def test_job_creation_blocks_ssrf():
    mgr = JobManager()
    with pytest.raises(ValueError):
        mgr.create_job("http://127.0.0.1:8080")