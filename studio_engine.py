import os
import re
import json
import urllib.request
from datetime import datetime
from PIL import Image, ImageDraw
from playwright.sync_api import sync_playwright

OLLAMA_URL = "http://localhost:11434/api/generate"
MODEL_NAME = "qwen2.5:1.5b"
OUTPUT_DIR = "audits"
RUNS_DIR = os.path.join(OUTPUT_DIR, "runs")
HISTORY_FILE = os.path.join(OUTPUT_DIR, "history.json")

PERSONAS = [
    {
        "id": "mobile_visitor",
        "name": "Mobile Visitor",
        "viewport": {"width": 390, "height": 844},
        "goal": "Find the main call-to-action, product, or key content quickly on a small phone screen."
    },
    {
        "id": "accessibility_user",
        "name": "Accessibility User",
        "viewport": {"width": 1280, "height": 720},
        "goal": "Check if buttons, inputs, and images have clear labels and readable structure."
    },
    {
        "id": "tech_evaluator",
        "name": "Tech Evaluator",
        "viewport": {"width": 1280, "height": 720},
        "goal": "Understand what this website offers within 10 seconds and inspect its core section."
    }
]


def call_ollama_json(prompt: str) -> dict:
    payload = json.dumps({
        "model": MODEL_NAME,
        "prompt": prompt,
        "format": "json",
        "stream": False,
        "keep_alive": "15m",
        "options": {"num_predict": 110, "temperature": 0.2}
    }).encode("utf-8")

    req = urllib.request.Request(
        OLLAMA_URL,
        data=payload,
        headers={"Content-Type": "application/json"}
    )
    with urllib.request.urlopen(req, timeout=30) as response:
        result = json.loads(response.read().decode("utf-8"))
        return json.loads(result["response"])


def update_live_hud(page, persona_name: str, step: int, max_steps: int, status: str, thought: str = ""):
    page.evaluate("""([persona, step, maxSteps, status, thought]) => {
        if (!document.body) return;
        let hud = document.getElementById('pp-live-hud');
        if (!hud) {
            hud = document.createElement('div');
            hud.id = 'pp-live-hud';
            Object.assign(hud.style, {
                position: 'fixed', top: '12px', right: '12px', zIndex: '2147483647',
                width: '280px', maxWidth: 'calc(100vw - 24px)',
                background: 'rgba(15, 23, 42, 0.96)', color: '#f8fafc',
                border: '1.5px solid #38bdf8', borderRadius: '12px', padding: '10px 12px',
                fontFamily: 'system-ui, sans-serif', fontSize: '12px',
                boxShadow: '0 10px 30px rgba(0,0,0,0.65)', pointerEvents: 'none'
            });

            const header = document.createElement('div');
            Object.assign(header.style, { display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: '6px' });

            const left = document.createElement('div');
            Object.assign(left.style, { display: 'flex', alignItems: 'center', gap: '8px' });

            const spinner = document.createElement('div');
            Object.assign(spinner.style, {
                width: '14px', height: '14px', borderRadius: '50%',
                border: '2.5px solid rgba(56, 189, 248, 0.25)', borderTopColor: '#38bdf8', flexShrink: '0'
            });
            if (spinner.animate) {
                spinner.animate([{ transform: 'rotate(0deg)' }, { transform: 'rotate(360deg)' }], { duration: 700, iterations: Infinity });
            }

            const title = document.createElement('span');
            title.textContent = 'AI AUDIT ACTIVE';
            Object.assign(title.style, { color: '#38bdf8', fontWeight: '800', fontSize: '11px', letterSpacing: '0.6px' });
            left.appendChild(spinner);
            left.appendChild(title);

            const stepBadge = document.createElement('span');
            stepBadge.id = 'pp-hud-step';
            Object.assign(stepBadge.style, { background: '#1e293b', color: '#94a3b8', fontSize: '10px', fontWeight: '700', padding: '2px 6px', borderRadius: '6px' });

            header.appendChild(left);
            header.appendChild(stepBadge);

            const personaEl = document.createElement('div');
            personaEl.id = 'pp-hud-persona';
            Object.assign(personaEl.style, { color: '#e2e8f0', fontWeight: '600', fontSize: '11px', marginBottom: '3px' });

            const statusEl = document.createElement('div');
            statusEl.id = 'pp-hud-status';
            Object.assign(statusEl.style, { color: '#fbbf24', fontWeight: '500', fontSize: '11px' });

            const thoughtEl = document.createElement('div');
            thoughtEl.id = 'pp-hud-thought';
            Object.assign(thoughtEl.style, { color: '#cbd5e1', fontStyle: 'italic', fontSize: '11px', borderTop: '1px solid #334155', paddingTop: '5px', marginTop: '5px', display: 'none' });

            hud.appendChild(header);
            hud.appendChild(personaEl);
            hud.appendChild(statusEl);
            hud.appendChild(thoughtEl);
            document.body.appendChild(hud);
        }

        hud.style.display = 'block';
        document.documentElement.style.outline = '3px solid rgba(56, 189, 248, 0.8)';
        document.documentElement.style.outlineOffset = '-3px';
        document.getElementById('pp-hud-step').textContent = `Step ${step}/${maxSteps}`;
        document.getElementById('pp-hud-persona').textContent = `Persona: ${persona}`;
        document.getElementById('pp-hud-status').textContent = status;
        const tEl = document.getElementById('pp-hud-thought');
        tEl.textContent = thought ? `"${thought}"` : '';
        tEl.style.display = thought ? 'block' : 'none';
    }""", [persona_name, step, max_steps, status, thought])


def set_overlays_visibility(page, visible: bool):
    page.evaluate("""(vis) => {
        const display = vis ? 'block' : 'none';
        const hud = document.getElementById('pp-live-hud');
        if (hud) hud.style.display = display;
        document.documentElement.style.outline = vis ? '3px solid rgba(56, 189, 248, 0.8)' : 'none';
        document.querySelectorAll('.pp-live-badge').forEach(el => el.style.display = display);
    }""", visible)


def detect_surgical_bugs(page, vp_w: int, vp_h: int) -> list:
    return page.evaluate("""([vpW, vpH]) => {
        document.querySelectorAll('.pp-live-badge').forEach(el => el.remove());
        const bugs = [];

        const getSelector = (el) => {
            if (el.id) return `${el.tagName.toLowerCase()}#${el.id}`;
            const cls = Array.from(el.classList || []).slice(0, 2).join('.');
            return cls ? `${el.tagName.toLowerCase()}.${cls}` : el.tagName.toLowerCase();
        };

        const getCleanHTML = (el) => {
            const clone = el.cloneNode(false);
            clone.textContent = (el.innerText || '').trim().slice(0, 30);
            return clone.outerHTML.slice(0, 160);
        };

        const isVisible = (rect) => (
            rect.width > 3 && rect.height > 3 &&
            rect.top >= 0 && rect.top <= vpH - 12 &&
            rect.left >= 0 && rect.right <= vpW + 2
        );

        const markElement = (el, idx) => {
            el.style.outline = '2px solid #ef4444';
            el.style.outlineOffset = '1px';
            const rect = el.getBoundingClientRect();
            const badge = document.createElement('div');
            badge.className = 'pp-live-badge';
            badge.textContent = `#${idx}`;
            Object.assign(badge.style, {
                position: 'fixed', left: `${Math.max(2, rect.left)}px`,
                top: `${Math.max(2, rect.top - 16)}px`, zIndex: '2147483646',
                background: '#ef4444', color: '#fff', fontSize: '10px',
                fontWeight: '700', padding: '1px 5px', borderRadius: '4px',
                fontFamily: 'monospace', pointerEvents: 'none'
            });
            document.body.appendChild(badge);
        };

        if (document.documentElement.scrollWidth > vpW + 6) {
            bugs.push({
                type: "Horizontal Overflow",
                severity: "High",
                selector: "html, body",
                outer_html: `<body style="width: ${document.documentElement.scrollWidth}px">`,
                detail: `Page width (${document.documentElement.scrollWidth}px) overflows ${vpW}px screen`,
                box: { x: 4, y: 4, width: vpW - 8, height: 36 }
            });
        }

        for (const el of document.querySelectorAll('button, input:not([type="hidden"]), select')) {
            if (el.offsetParent === null || el.closest('#pp-live-hud')) continue;
            const rect = el.getBoundingClientRect();
            if (!isVisible(rect)) continue;
            const label = (el.innerText || el.placeholder || el.getAttribute('aria-label') || el.value || '').trim();
            if (!label) {
                bugs.push({
                    type: "Unlabeled Control",
                    severity: "High",
                    selector: getSelector(el),
                    outer_html: getCleanHTML(el),
                    detail: `Screen readers cannot identify this <${el.tagName.toLowerCase()}> (missing aria-label/text)`,
                    box: { x: rect.x, y: rect.y, width: rect.width, height: rect.height }
                });
                markElement(el, bugs.length);
            }
            if (bugs.length >= 6) break;
        }

        for (const el of document.querySelectorAll('a, button')) {
            if (el.offsetParent === null || el.closest('#pp-live-hud')) continue;
            const rect = el.getBoundingClientRect();
            if (!isVisible(rect)) continue;
            const text = (el.innerText || '').trim().slice(0, 25);
            if (text && (rect.height < 24 || rect.width < 24)) {
                bugs.push({
                    type: "Tiny Tap Target",
                    severity: "Medium",
                    selector: getSelector(el),
                    outer_html: getCleanHTML(el),
                    detail: `'${text}' is ${Math.round(rect.width)}x${Math.round(rect.height)}px (WCAG recommends >= 44x44px)`,
                    box: { x: rect.x, y: rect.y, width: rect.width, height: rect.height }
                });
                markElement(el, bugs.length);
            }
            if (bugs.length >= 6) break;
        }

        for (const img of document.querySelectorAll('img')) {
            if (img.offsetParent === null || img.closest('#pp-live-hud')) continue;
            const rect = img.getBoundingClientRect();
            if (rect.width < 24 || rect.height < 24 || !isVisible(rect)) continue;
            if (!img.hasAttribute('alt') || img.getAttribute('alt').trim() === '') {
                bugs.push({
                    type: "Missing Alt Text",
                    severity: "Low",
                    selector: getSelector(img),
                    outer_html: getCleanHTML(img),
                    detail: "Image lacks descriptive alt attribute for accessibility & SEO",
                    box: { x: rect.x, y: rect.y, width: rect.width, height: rect.height }
                });
                markElement(img, bugs.length);
            }
            if (bugs.length >= 6) break;
        }

        return bugs.slice(0, 6);
    }""", [vp_w, vp_h])


def save_annotated_and_crops(raw_path: str, annotated_path: str, run_dir: str, run_id: str, prefix: str, bugs: list):
    img = Image.open(raw_path).convert("RGB")
    annotated = img.copy()
    draw = ImageDraw.Draw(annotated)

    for idx, bug in enumerate(bugs, start=1):
        b = bug["box"]
        x1 = max(0, int(b["x"]) - 3)
        y1 = max(0, int(b["y"]) - 3)
        x2 = min(img.width - 1, int(b["x"] + b["width"]) + 3)
        y2 = min(img.height - 1, int(b["y"] + b["height"]) + 3)
        if x2 <= x1 or y2 <= y1:
            bug["crop_image"] = ""
            continue

        draw.rectangle([x1, y1, x2, y2], outline=(239, 68, 68), width=3)
        cx1, cy1 = max(0, x1 - 30), max(0, y1 - 24)
        cx2, cy2 = min(img.width, x2 + 30), min(img.height, y2 + 24)
        crop_name = f"{prefix}_crop{idx}.png"
        if cx2 > cx1 and cy2 > cy1:
            img.crop((cx1, cy1, cx2, cy2)).save(os.path.join(run_dir, crop_name))
            bug["crop_image"] = f"runs/{run_id}/{crop_name}"
        else:
            bug["crop_image"] = ""

    annotated.save(annotated_path)


def generate_surgical_fix(bug: dict) -> dict:
    prompt = f"""Fix this broken HTML element ({bug['type']}):
Selector: {bug['selector']}
HTML: {bug['outer_html']}
Reply ONLY valid JSON: {{"fix_explanation": "short 1-line reason", "fixed_html": "corrected HTML/CSS snippet"}}"""
    try:
        res = call_ollama_json(prompt)
        return {
            "fix_explanation": res.get("fix_explanation", "Enforced WCAG 44x44px touch target & accessible attributes."),
            "fixed_html": res.get("fixed_html", bug["outer_html"])
        }
    except Exception:
        return {
            "fix_explanation": "Enforced WCAG 44x44px minimum touch area.",
            "fixed_html": f"{bug['selector']} {{\n  display: inline-flex;\n  align-items: center;\n  min-height: 44px;\n  min-width: 44px;\n  padding: 0 12px;\n}}"
        }


def save_to_history(report: dict):
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    history = []
    if os.path.exists(HISTORY_FILE):
        try:
            with open(HISTORY_FILE, "r", encoding="utf-8") as f:
                history = json.load(f)
        except Exception:
            history = []

    summary = {
        "run_id": report["run_id"],
        "target_url": report["target_url"],
        "domain": report["domain"],
        "audited_at": report["audited_at"],
        "overall_score": report["overall_score"],
        "total_issues": report["total_issues"],
        "report_path": f"runs/{report['run_id']}/report.json"
    }
    history = [h for h in history if h.get("run_id") != report["run_id"]]
    history.insert(0, summary)
    with open(HISTORY_FILE, "w", encoding="utf-8") as f:
        json.dump(history[:8], f, indent=2)


def run_studio_audit(target_url: str, max_steps: int = 2) -> dict:
    if not target_url.startswith(("http://", "https://")):
        target_url = "https://" + target_url

    domain = re.sub(r"^https?://(www\.)?", "", target_url).split("/")[0]
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", domain).strip("-")[:24] or "site"
    run_id = f"{slug}_{datetime.now().strftime('%H%M%S')}"
    run_dir = os.path.join(RUNS_DIR, run_id)
    os.makedirs(run_dir, exist_ok=True)

    report = {
        "run_id": run_id,
        "domain": domain,
        "target_url": target_url,
        "audited_at": datetime.now().strftime("%d %b %Y, %I:%M %p"),
        "overall_score": 100,
        "total_issues": 0,
        "personas": []
    }
    patch_cache = {}

    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=False)

        for persona in PERSONAS:
            vp = persona["viewport"]
            context = browser.new_context(viewport=vp)
            page = context.new_page()
            clicked_history = []

            persona_data = {
                "id": persona["id"],
                "name": persona["name"],
                "viewport": vp,
                "goal": persona["goal"],
                "score": 100,
                "steps": []
            }

            try:
                page.goto(target_url, wait_until="domcontentloaded", timeout=20000)
                update_live_hud(page, persona["name"], 1, max_steps, "Scanning DOM & visual layout...")
                page.wait_for_timeout(450)

                for step in range(1, max_steps + 1):
                    bugs = detect_surgical_bugs(page, vp["width"], vp["height"])

                    for idx, bug in enumerate(bugs, start=1):
                        bug["id"] = idx
                        cache_key = bug["type"]
                        if cache_key not in patch_cache and len(patch_cache) < 3:
                            update_live_hud(page, persona["name"], step, max_steps, f"Generating patch for #{idx} {bug['type']}...")
                            patch_cache[cache_key] = generate_surgical_fix(bug)
                        patch = patch_cache.get(cache_key, {
                            "fix_explanation": "Enforce 44x44px touch area or descriptive aria-label.",
                            "fixed_html": f"{bug['selector']} {{ display: inline-flex; align-items: center; min-height: 44px; padding: 0 12px; }}"
                        })
                        bug["fix_explanation"] = patch["fix_explanation"]
                        bug["fixed_html"] = patch["fixed_html"]

                    raw_name = f"{persona['id']}_s{step}_raw.png"
                    ann_name = f"{persona['id']}_s{step}_ann.png"
                    raw_path = os.path.join(run_dir, raw_name)
                    ann_path = os.path.join(run_dir, ann_name)

                    set_overlays_visibility(page, False)
                    page.screenshot(path=raw_path)
                    set_overlays_visibility(page, True)
                    save_annotated_and_crops(raw_path, ann_path, run_dir, run_id, f"{persona['id']}_s{step}", bugs)

                    elements = page.evaluate("""() => {
                        const items = Array.from(document.querySelectorAll('a, button, input[type="submit"], [role="button"]'));
                        let counter = 1;
                        const results = [];
                        for (const el of items) {
                            if (el.offsetParent === null || el.closest('#pp-live-hud')) continue;
                            const text = (el.innerText || el.value || el.getAttribute('aria-label') || '')
                                .trim().replace(/\\s+/g, ' ').slice(0, 35);
                            if (!text) continue;
                            const id = counter++;
                            el.setAttribute('data-pp-id', String(id));
                            results.push({ id: id, tag: el.tagName.toLowerCase(), text: text });
                            if (results.length >= 14) break;
                        }
                        return results;
                    }""")

                    thought = "Inspected primary viewport and interactive controls."
                    clicked_text = "None"

                    if elements:
                        update_live_hud(page, persona["name"], step, max_steps, "Fast AI deciding next click...")
                        prompt = f"""Goal: {persona['goal']}
Clicked: {json.dumps(clicked_history)}
Elements: {json.dumps(elements)}
Pick 1 NEW element ID. Reply ONLY JSON: {{"thought": "short 1-line reason", "element_id": 1}}"""
                        try:
                            dec = call_ollama_json(prompt)
                            chosen_id = dec.get("element_id", 1)
                            thought = dec.get("thought", thought)
                        except Exception:
                            chosen_id = 1
                        chosen_el = next((e for e in elements if e["id"] == chosen_id), elements[0])
                        clicked_text = chosen_el["text"]
                        clicked_history.append(clicked_text)

                    update_live_hud(page, persona["name"], step, max_steps, f"Clicking: [{clicked_text}]", thought)
                    page.wait_for_timeout(400)

                    persona_data["steps"].append({
                        "step": step,
                        "url": page.url,
                        "annotated_image": f"runs/{run_id}/{ann_name}",
                        "ai_thought": thought,
                        "clicked": clicked_text,
                        "bugs": bugs
                    })

                    if step < max_steps and elements:
                        try:
                            target = page.locator(f'[data-pp-id="{chosen_el["id"]}"]').first
                            target.evaluate("el => el.style.outline = '3px solid #22c55e'")
                            page.wait_for_timeout(250)
                            target.click(timeout=4000)
                            page.wait_for_timeout(600)
                        except Exception:
                            break
            finally:
                context.close()

            p_bugs = [b for s in persona_data["steps"] for b in s["bugs"]]
            penalty = sum(12 if b["severity"] == "High" else 6 if b["severity"] == "Medium" else 3 for b in p_bugs)
            persona_data["score"] = max(20, 100 - penalty)
            report["total_issues"] += len(p_bugs)
            report["personas"].append(persona_data)

        browser.close()

    report["overall_score"] = round(sum(p["score"] for p in report["personas"]) / len(report["personas"]))
    with open(os.path.join(run_dir, "report.json"), "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)
    with open(os.path.join(OUTPUT_DIR, "studio_report.json"), "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)

    save_to_history(report)
    return report
