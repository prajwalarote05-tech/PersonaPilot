# PersonaPilot Studio

[![PersonaPilot CI](https://github.com/prajwalarote05-tech/PersonaPilot/actions/workflows/ci.yml/badge.svg)](https://github.com/prajwalarote05-tech/PersonaPilot/actions/workflows/ci.yml)

Autonomous multi-persona UX & accessibility debugger built with **Python**, **FastAPI**, **Playwright**, and local LLMs (**Ollama**), paired with a serverless DOM auditor on **Vercel**.

**Live Cloud Demo:** https://persona-pilot-znkw.vercel.app

---

## System Architecture

```text
                     +---------------------------+
                     |   PersonaPilot Studio UI  |
                     +-------------+-------------+
                                   |
           +-----------------------+-----------------------+
           |                                             |
           v                                             v
+---------------------+                       +---------------------+
|   Cloud Mode        |                       |   Local Worker Mode |
|  (Vercel ASGI API)  |                       | (FastAPI + Jobs)    |
|  api/audit.py       |                       | app.py + core/      |
+----------+----------+                       +----------+----------+
           |                                             |
           v                                             v
+---------------------+                       +---------------------+
| SSRF Guard +        |                       | Thread-Safe         |
| LiveDOMParser       |                       | JobManager Queue    |
| (Fast DOM & WCAG)   |                       | (queued -> running  |
+---------------------+                       |  -> completed)      |
                                              +----------+----------+
                                                         |
                                                         v
                                              +---------------------+
                                              | Playwright Browser  |
                                              | + Local Ollama LLM  |
                                              +---------------------+
```

### Execution Modes & Trade-Offs
| Mode | Engine | Best For |
| :--- | :--- | :--- |
| **Cloud DOM Mode** (`api/audit.py`) | Serverless ASGI + `LiveDOMParser` | Instant zero-setup live URL audits on Vercel without heavy browser containers. |
| **Local Full Mode** (`app.py`, `core/engine.py`) | FastAPI + Async `JobManager` + Playwright + Ollama | Full viewport rendering, visual captures, and local LLM reasoning. |

---

## Engineering Highlights

* **SSRF Protection (`core/schemas.py`):** Blocks `localhost`, private/loopback/link-local IPs (`127.0.0.1`, `10.x`, `192.168.x`), `.internal`/`.local` domains, and non-HTTP(S) schemes before any outbound request.
* **Strict Data Contracts (`core/schemas.py`):** Typed dataclasses (`AuditBug`, `PersonaStep`, `PersonaReport`, `AuditReport`) enforce consistent JSON payloads across local and cloud pipelines.
* **Async Job Lifecycle (`core/jobs.py`):** Thread-safe `JobManager` decouples audit execution from HTTP requests (`queued` -> `running` -> `completed` / `failed`).
* **Noise-Free DOM Parsing (`api/audit.py`):** Skips `hidden`, `aria-hidden="true"`, and `display:none` elements to avoid false positives on invisible markup.
* **Automated Testing & CI (`tests/`, `.github/workflows/ci.yml`):** 15 `pytest` unit/regression tests covering SSRF guards, URL normalization, DOM parsing, and async job state transitions.

---

## API Endpoints (FastAPI)

* `POST /api/jobs` — Validate URL and enqueue an async audit job (`{"url": "https://example.com"}`).
* `GET /api/jobs/{job_id}` — Poll live job status and retrieve the completed audit report.
* `GET /api/jobs` — List recent audit jobs.
* `POST /api/audit` — Serverless synchronous DOM audit endpoint (Vercel).

---

## Quickstart

### 1. Local Setup
```bash
git clone [https://github.com/prajwalarote05-tech/PersonaPilot.git](https://github.com/prajwalarote05-tech/PersonaPilot.git)
cd PersonaPilot
python -m venv .venv
.venv/Scripts/activate
pip install -r requirements-local.txt
uvicorn app:app --reload
```

### 2. Run Automated Tests
```bash
pytest -v
```

### 3. Run with Docker
```bash
docker build -t personapilot .
docker run -p 8000:8000 personapilot
```