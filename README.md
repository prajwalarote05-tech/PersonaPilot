# PersonaPilot Studio

**Autonomous Multi-Persona UX & Accessibility Debugger powered by Local LLMs (Ollama) and Playwright.**

PersonaPilot simulates real user personas across mobile and desktop viewports, navigates live websites autonomously, pins exact broken UI/accessibility elements on screen, and generates surgical Before-vs-After HTML/CSS code patches.

## Key Features
- **Multi-Persona Autonomous Navigation:** Evaluates websites as a Mobile Visitor (390x844), Accessibility User (1280x720), and Tech Evaluator (1280x720) using local qwen2.5:1.5b inference.
- **CSP-Safe In-Browser Live HUD:** Injects a real-time floating status spinner and element badges directly inside the active browser tab during live audits.
- **Surgical Bug Pinpointing & Code Diffs:** Detects WCAG tiny tap targets (< 24px), unlabeled controls, missing alt attributes, and horizontal mobile overflow with zoomed element crops, CSS selectors, and 1-click copyable fixes.
- **Hybrid Local + Cloud Architecture:** Runs live browser audits locally via FastAPI + Playwright + Ollama, and seamlessly switches to static interactive audit playback on Vercel.

## Tech Stack
- **Backend & Automation:** Python, FastAPI, Uvicorn, Playwright, Pillow
- **Local AI Engine:** Ollama (qwen2.5:1.5b structured JSON inference)
- **Frontend:** HTML5, Vanilla JavaScript, Tailwind CSS

## Local Setup & Run
1. Install Ollama and pull the model: ollama pull qwen2.5:1.5b
2. Install dependencies: .venv\Scripts\python.exe -m pip install -r requirements.txt
3. Start PersonaPilot Studio: .venv\Scripts\python.exe -m uvicorn app:app --reload
4. Open http://127.0.0.1:8000 in Chrome and click Run Live Audit.

Built by **Prajwal Arote** (https://github.com/prajwalarote05-tech)
