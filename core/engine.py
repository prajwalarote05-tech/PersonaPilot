from datetime import datetime
import json
import os
import re
import urllib.request
from PIL import Image, ImageDraw
from playwright.sync_api import sync_playwright
from core.schemas import validate_and_normalize_url

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUTPUT_DIR = os.path.join(BASE_DIR, "audits")
RUNS_DIR = os.path.join(OUTPUT_DIR, "runs")
HISTORY_FILE = os.path.join(OUTPUT_DIR, "history.json")

OLLAMA_URL = "http://localhost:11434/api/generate"
MODEL_NAME = "qwen2.5:1.5b"

PERSONAS = [
    {
        "id": "mobile_visitor",
        "name": "Mobile Visitor",
        "viewport": {"width": 390, "height": 844},
        "goal": "Verify mobile responsiveness, overflow, and 44px touch targets."
    },
    {
        "id": "accessibility_user",
        "name": "Accessibility User",
        "viewport": {"width": 1280, "height": 720},
        "goal": "Audit screen-reader labels, alt attributes, and semantic controls."
    },
    {
        "id": "tech_evaluator",
        "name": "Tech Evaluator",
        "viewport": {"width": 1280, "height": 720},
        "goal": "Inspect visual hierarchy, dead links, and typography clarity."
    }
]


def call_ollama_json(prompt: str) -> dict:
    payload = json.dumps({
        "model": MODEL_NAME,
        "prompt": prompt,
        "format": "json",
        "stream": False,
        "keep_alive": "15m",
        "options": {"num_predict": 120, "temperature": 0.2}
    }).encode("utf-8")
    req = urllib.request.Request(
        OLLAMA_URL,
        data=payload,
        headers={"Content-Type": "application/json"}
    )
    with urllib.request.urlopen(req, timeout=4) as response:
        result = json.loads(response.read().decode("utf-8"))
        return json.loads(result["response"])


def update_live_hud(page, persona_name: str, step: int, max_steps: int, status: str, thought: str = ""):
    try:
        page.evaluate("""([persona, step, maxSteps, status, thought]) => {
            if (!document.body) return;
            let hud = document.getElementById('pp-live-hud');
            if (!hud) {
                hud = document.createElement('div');
                hud.id = 'pp-live-hud';
                Object.assign(hud.style, {
                    position: 'fixed', bottom: '16px', right: '16px', zIndex: '2147483647',
                    background: 'rgba(7, 11, 20, 0.94)', color: '#F8FAFC',
                    border: '1px solid rgba(56, 189, 248, 0.55)', borderRadius: '12px',
                    padding: '10px 14px', fontFamily: 'system-ui, sans-serif',
                    fontSize: '12px', maxWidth: '330px', boxShadow: '0 12px 30px rgba(0,0,0,0.55)',
                    backdropFilter: 'blur(8px)', pointerEvents: 'none'
                });
                document.body.appendChild(hud);
            }
            hud.innerHTML = `
                <div style="display:flex;align-items:center;gap:6px;font-weight:700;color:#38BDF8;margin-bottom:4px;">
                    <span style="width:8px;height:8px;border-radius:50%;background:#22C55E;display:inline-block;"></span>
                    PersonaPilot • ${persona} (${step}/${maxSteps})
                </div>
                <div style="color:#E2E8F0;font-weight:500;">${status}</div>
                ${thought ? `<div style="color:#94A3B8;font-size:11px;margin-top:4px;">${thought}</div>` : ''}
            `;
        }""", [persona_name, step, max_steps, status, thought])
    except Exception:
        pass


def set_overlays_visibility(page, visible: bool):
    try:
        page.evaluate("""(vis) => {
            const disp = vis ? '' : 'none';
            const hud = document.getElementById('pp-live-hud');
            if (hud) hud.style.display = disp;
            document.querySelectorAll('.pp-live-badge, .pp-live-ring').forEach(el => el.style.display = disp);
        }""", visible)
    except Exception:
        pass


def detect_surgical_bugs(page, vp_w: int, vp_h: int) -> list:
    return page.evaluate("""([vpW, vpH]) => {
        document.querySelectorAll('.pp-live-badge, .pp-live-ring').forEach(el => el.remove());
        const bugs = [];

        const getSelector = (el) => {
            if (el.id) return `${el.tagName.toLowerCase()}#${el.id}`;
            const cls = Array.from(el.classList || []).filter(c => !c.startsWith('pp-')).slice(0, 2).join('.');
            return cls ? `${el.tagName.toLowerCase()}.${cls}` : el.tagName.toLowerCase();
        };

        const getCleanHTML = (el) => {
            const clone = el.cloneNode(false);
            clone.textContent = (el.innerText || '').trim().slice(0, 32);
            return clone.outerHTML.slice(0, 180);
        };

        const isVisible = (rect) => (
            rect.width > 3 && rect.height > 3 &&
            rect.top >= 0 && rect.top <= vpH - 8 &&
            rect.left >= 0 && rect.right <= vpW + 4
        );

        const markElement = (el, idx) => {
            el.style.outline = '2.5px solid #ef4444';
            el.style.outlineOffset = '2px';
            const rect = el.getBoundingClientRect();

            const ring = document.createElement('div');
            ring.className = 'pp-live-ring';
            const pad = 8;
            Object.assign(ring.style, {
                position: 'fixed',
                left: `${Math.max(0, rect.left - pad)}px`,
                top: `${Math.max(0, rect.top - pad)}px`,
                width: `${rect.width + pad * 2}px`,
                height: `${rect.height + pad * 2}px`,
                border: '2px dashed rgba(239, 68, 68, 0.85)',
                borderRadius: '9999px',
                background: 'rgba(239, 68, 68, 0.08)',
                zIndex: '2147483645',
                pointerEvents: 'none'
            });
            document.body.appendChild(ring);

            const badge = document.createElement('div');
            badge.className = 'pp-live-badge';
            badge.textContent = `#${idx}`;
            Object.assign(badge.style, {
                position: 'fixed',
                left: `${Math.max(2, rect.left - 2)}px`,
                top: `${Math.max(2, rect.top - 19)}px`,
                zIndex: '2147483646',
                background: '#ef4444',
                color: '#fff',
                fontSize: '10px',
                fontWeight: '800',
                padding: '1px 6px',
                borderRadius: '6px',
                boxShadow: '0 2px 6px rgba(0,0,0,0.4)',
                fontFamily: 'monospace',
                pointerEvents: 'none'
            });
            document.body.appendChild(badge);
        };

        if (document.documentElement.scrollWidth > vpW + 6) {
            bugs.push({
                type: "Horizontal Overflow",
                severity: "High",
                selector: "html, body",
                outer_html: `<body style="width: ${document.documentElement.scrollWidth}px">`,
                detail: `Viewport overflow: content width (${document.documentElement.scrollWidth}px) exceeds ${vpW}px screen.`,
                box: { x: 4, y: 4, width: vpW - 8, height: 38 }
            });
        }

        for (const el of document.querySelectorAll('button, input:not([type="hidden"]), select, [role="button"]')) {
            if (el.offsetParent === null || el.closest('#pp-live-hud')) continue;
            const rect = el.getBoundingClientRect();
            if (!isVisible(rect)) continue;
            const label = (el.innerText || el.placeholder || el.getAttribute('aria-label') || el.getAttribute('title') || el.value || '').trim();
            if (!label) {
                bugs.push({
                    type: "Unlabeled Control",
                    severity: "High",
                    selector: getSelector(el),
                    outer_html: getCleanHTML(el),
                    detail: `Screen readers cannot identify <${el.tagName.toLowerCase()}> (missing aria-label or text).`,
                    box: { x: rect.x, y: rect.y, width: rect.width, height: rect.height }
                });
                markElement(el, bugs.length);
            }
            if (bugs.length >= 6) break;
        }

        const minTap = vpW <= 480 ? 36 : 24;
        for (const el of document.querySelectorAll('a, button')) {
            if (bugs.length >= 6) break;
            if (el.offsetParent === null || el.closest('#pp-live-hud')) continue;
            const rect = el.getBoundingClientRect();
            if (!isVisible(rect)) continue;
            const text = (el.innerText || '').trim().slice(0, 25);
            if (text && (rect.height < minTap || rect.width < minTap)) {
                bugs.push({
                    type: "Tiny Tap Target",
                    severity: "Medium",
                    selector: getSelector(el),
                    outer_html: getCleanHTML(el),
                    detail: `'${text}' is ${Math.round(rect.width)}x${Math.round(rect.height)}px (WCAG recommends >= 44x44px).`,
                    box: { x: rect.x, y: rect.y, width: rect.width, height: rect.height }
                });
                markElement(el, bugs.length);
            }
        }

        for (const img of document.querySelectorAll('img')) {
            if (bugs.length >= 6) break;
            if (img.offsetParent === null || img.closest('#pp-live-hud')) continue;
            const rect = img.getBoundingClientRect();
            if (rect.width < 24 || rect.height < 24 || !isVisible(rect)) continue;
            if (!img.hasAttribute('alt') || img.getAttribute('alt').trim() === '') {
                bugs.push({
                    type: "Missing Alt Text",
                    severity: "Low",
                    selector: getSelector(img),
                    outer_html: getCleanHTML(img),
                    detail: "Visible image lacks descriptive alt attribute for accessibility & SEO.",
                    box: { x: rect.x, y: rect.y, width: rect.width, height: rect.height }
                });
                markElement(img, bugs.length);
            }
        }

        for (const a of document.querySelectorAll('a')) {
            if (bugs.length >= 6) break;
            if (a.offsetParent === null || a.closest('#pp-live-hud')) continue;
            const rect = a.getBoundingClientRect();
            if (!isVisible(rect)) continue;
            const href = (a.getAttribute('href') || '').trim();
            if (href === '#' || href === 'javascript:void(0)') {
                bugs.push({
                    type: "Dead Placeholder Link",
                    severity: "Medium",
                    selector: getSelector(a),
                    outer_html: getCleanHTML(a),
                    detail: `Link uses placeholder href="${href}" instead of a valid route or <button>.`,
                    box: { x: rect.x, y: rect.y, width: rect.width, height: rect.height }
                });
                markElement(a, bugs.length);
            }
        }

        return bugs.slice(0, 6);
    }""", [vp_w, vp_h])


def save_annotated_and_crops(raw_path: str, annotated_path: str, run_dir: str, run_id: str, prefix: str, bugs: list):
    img = Image.open(raw_path).convert("RGB")
    annotated = img.copy()
    draw = ImageDraw.Draw(annotated)

    for idx, bug in enumerate(bugs, start=1):
        b = bug["box"]
        x1 = max(0, int(b["x"]) - 4)
        y1 = max(0, int(b["y"]) - 4)
        x2 = min(img.width - 1, int(b["x"] + b["width"]) + 4)
        y2 = min(img.height - 1, int(b["y"] + b["height"]) + 4)
        if x2 <= x1 or y2 <= y1:
            bug["crop_image"] = ""
            continue

        draw.rectangle([x1, y1, x2, y2], outline=(239, 68, 68), width=3)
        draw.ellipse([max(0, x1 - 6), max(0, y1 - 6), min(img.width - 1, x2 + 6), min(img.height - 1, y2 + 6)], outline=(248, 113, 113), width=2)
        tag_y1 = max(0, y1 - 18)
        draw.rectangle([x1, tag_y1, min(img.width - 1, x1 + 28), tag_y1 + 17], fill=(239, 68, 68))
        draw.text((x1 + 5, tag_y1 + 3), f"#{idx}", fill=(255, 255, 255))

        cx1, cy1 = max(0, x1 - 36), max(0, y1 - 28)
        cx2, cy2 = min(img.width, x2 + 36), min(img.height, y2 + 28)
        crop_name = f"{prefix}_crop{idx}.png"
        if cx2 > cx1 and cy2 > cy1:
            annotated.crop((cx1, cy1, cx2, cy2)).save(os.path.join(run_dir, crop_name))
            bug["crop_image"] = f"/audits/runs/{run_id}/{crop_name}"
        else:
            bug["crop_image"] = ""

    annotated.save(annotated_path)


def _fallback_patch(bug: dict) -> dict:
    btype = bug["type"]
    sel = bug["selector"]
    html = bug["outer_html"]
    if btype == "Unlabeled Control":
        return {
            "fix_explanation": "Add descriptive aria-label so assistive technologies announce control purpose.",
            "fixed_html": html.replace(">", ' aria-label="Primary action">', 1)
        }
    if btype == "Missing Alt Text":
        return {
            "fix_explanation": "Provide meaningful alt text for screen readers and image indexing.",
            "fixed_html": html.replace(">", ' alt="Descriptive visual content">', 1)
        }
    if btype == "Horizontal Overflow":
        return {
            "fix_explanation": "Constrain container width to viewport bounds to eliminate horizontal scroll.",
            "fixed_html": "html, body {\n  max-width: 100%;\n  overflow-x: hidden;\n}"
        }
    if btype == "Dead Placeholder Link":
        return {
            "fix_explanation": "Replace non-navigational anchor with semantic button or valid destination URL.",
            "fixed_html": '<button type="button" class="min-h-[44px] px-4">Open Action</button>'
        }
    return {
        "fix_explanation": "Enforce WCAG 2.1 AA minimum 44x44px touch target dimensions.",
        "fixed_html": f"{sel} {{\n  display: inline-flex;\n  align-items: center;\n  min-height: 44px;\n  min-width: 44px;\n  padding: 0 12px;\n}}"
    }


def generate_surgical_fix(bug: dict) -> dict:
    prompt = f"""Fix this broken HTML element ({bug['type']}):
Selector: {bug['selector']}
HTML: {bug['outer_html']}
Reply ONLY valid JSON: {{"fix_explanation": "short 1-line reason", "fixed_html": "corrected HTML/CSS snippet"}}"""
    try:
        res = call_ollama_json(prompt)
        if res.get("fixed_html"):
            return {
                "fix_explanation": res.get("fix_explanation", "Enforced WCAG accessibility & layout rule."),
                "fixed_html": res["fixed_html"]
            }
    except Exception:
        pass
    return _fallback_patch(bug)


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
        "report_path": f"/audits/runs/{report['run_id']}/report.json"
    }
    history = [h for h in history if h.get("run_id") != report["run_id"]]
    history.insert(0, summary)
    with open(HISTORY_FILE, "w", encoding="utf-8") as f:
        json.dump(history[:12], f, indent=2)


def _launch_browser(playwright_obj):
    force_headless = os.environ.get("HEADLESS", "").lower() in ("1", "true", "yes")
    if not force_headless and os.name == "nt":
        try:
            return playwright_obj.chromium.launch(channel="chrome", headless=False)
        except Exception:
            pass
    return playwright_obj.chromium.launch(
        headless=True,
        args=["--no-sandbox", "--disable-dev-shm-usage"]
    )


def run_studio_audit(target_url: str, max_steps: int = 2) -> dict:
    target_url = validate_and_normalize_url(target_url)
    domain = re.sub(r"^https?://(www\.)?", "", target_url).split("/")[0]
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", domain).strip("-")[:24] or "site"
    run_id = f"{slug}_{datetime.now().strftime('%H%M%S')}"
    run_dir = os.path.join(RUNS_DIR, run_id)
    os.makedirs(run_dir, exist_ok=True)

    report = {
        "run_id": run_id,
        "domain": domain,
        "target_url": target_url,
        "mode": "real_browser",
        "overall_score": 100,
        "total_issues": 0,
        "audited_at": datetime.now().strftime("%d %b %Y, %I:%M %p"),
        "personas": []
    }
    patch_cache = {}
    ua = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"

    with sync_playwright() as p:
        browser = _launch_browser(p)
        try:
            for persona in PERSONAS:
                vp = persona["viewport"]
                context = browser.new_context(viewport=vp, user_agent=ua, ignore_https_errors=True)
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
                    page.goto(target_url, wait_until="domcontentloaded", timeout=25000)
                    try:
                        page.wait_for_load_state("networkidle", timeout=3500)
                    except Exception:
                        pass
                    page.wait_for_timeout(700)

                    for step in range(1, max_steps + 1):
                        update_live_hud(page, persona["name"], step, max_steps, "Scanning live rendered DOM & bounding boxes...")
                        bugs = detect_surgical_bugs(page, vp["width"], vp["height"])

                        for idx, bug in enumerate(bugs, start=1):
                            bug["id"] = idx
                            cache_key = bug["type"]
                            if cache_key not in patch_cache and len(patch_cache) < 3:
                                patch_cache[cache_key] = generate_surgical_fix(bug)
                            patch = patch_cache.get(cache_key) or _fallback_patch(bug)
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
                                if (results.length >= 12) break;
                            }
                            return results;
                        }""")

                        thought = f"Rendered live {vp['width']}x{vp['height']} viewport and highlighted {len(bugs)} visual/WCAG issues."
                        clicked_text = "Viewport Scan"

                        if elements:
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

                        update_live_hud(page, persona["name"], step, max_steps, f"Highlighted {len(bugs)} issues • Next: [{clicked_text}]", thought)
                        page.wait_for_timeout(450)

                        meta = {
                            "status_code": 200,
                            "latency_ms": 0,
                            "page_title": (page.title() or domain)[:80],
                            "images_scanned": page.evaluate("() => document.images.length"),
                            "h1_count": page.evaluate("() => document.querySelectorAll('h1').length")
                        }

                        persona_data["steps"].append({
                            "step": step,
                            "url": page.url,
                            "annotated_image": f"/audits/runs/{run_id}/{ann_name}",
                            "cloud_meta": meta,
                            "ai_thought": thought,
                            "clicked": clicked_text,
                            "bugs": bugs
                        })

                        if step < max_steps and elements:
                            try:
                                target = page.locator(f'[data-pp-id="{chosen_el["id"]}"]').first
                                target.evaluate("el => el.style.outline = '3px solid #22c55e'")
                                page.wait_for_timeout(200)
                                target.click(timeout=3500)
                                page.wait_for_timeout(650)
                            except Exception:
                                break
                finally:
                    context.close()

                p_bugs = [b for s in persona_data["steps"] for b in s["bugs"]]
                penalty = sum(12 if b["severity"] == "High" else 6 if b["severity"] == "Medium" else 3 for b in p_bugs)
                persona_data["score"] = max(20, 100 - penalty)
                report["total_issues"] += len(p_bugs)
                report["personas"].append(persona_data)
        finally:
            browser.close()

    report["overall_score"] = round(sum(p["score"] for p in report["personas"]) / max(1, len(report["personas"])))
    with open(os.path.join(run_dir, "report.json"), "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)
    with open(os.path.join(OUTPUT_DIR, "studio_report.json"), "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)

    save_to_history(report)
    return report
