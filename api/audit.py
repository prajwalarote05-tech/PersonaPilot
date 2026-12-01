from http.server import BaseHTTPRequestHandler
import json, re, time, urllib.request, urllib.error
from html.parser import HTMLParser
from datetime import datetime

class LiveDOMParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.html_lang = ""
        self.has_viewport = False
        self.in_title = False
        self.title = ""
        self.h1_count = 0
        self.img_count = 0
        self.missing_alt = []
        self.unlabeled_controls = []
        self.weak_links = []
        self.fixed_width_nodes = []
        self._btn = None
        self._link = None

    def handle_starttag(self, tag, attrs):
        d = dict(attrs)
        cls = d.get("class", "")
        el_id = d.get("id", "")
        sel = f"{tag}#{el_id}" if el_id else (f"{tag}." + ".".join(cls.split()[:2]) if cls else tag)
        raw = " ".join(k + "=\"" + v + "\"" for k, v in list(attrs)[:4])
        snip = f"<{tag} {raw}>".strip() if raw else f"<{tag}>"
        if tag == "html":
            self.html_lang = d.get("lang", "").strip()
        elif tag == "meta" and d.get("name", "").lower() == "viewport":
            self.has_viewport = True
        elif tag == "title":
            self.in_title = True
        elif tag == "h1":
            self.h1_count += 1
        elif tag == "img":
            self.img_count += 1
            alt = d.get("alt")
            if alt is None or alt.strip() == "":
                self.missing_alt.append({"selector": sel, "html": snip})
        elif tag in ("input", "select", "textarea"):
            if d.get("type", "").lower() == "hidden":
                return
            lbl = (d.get("aria-label") or d.get("placeholder") or d.get("title") or d.get("value") or "").strip()
            if not lbl:
                self.unlabeled_controls.append({"selector": sel, "html": snip, "tag": tag})
        elif tag == "button":
            lbl = (d.get("aria-label") or d.get("title") or "").strip()
            self._btn = {"selector": sel, "html": snip, "has_label": bool(lbl), "text": ""}
        elif tag == "a":
            href = d.get("href", "").strip()
            lbl = (d.get("aria-label") or d.get("title") or "").strip()
            self._link = {"selector": sel, "html": snip, "href": href, "has_label": bool(lbl), "text": ""}
        m = re.search(r"width\s*:\s*(\d+)px", d.get("style", ""))
        if m and int(m.group(1)) > 480:
            self.fixed_width_nodes.append({"selector": sel, "html": snip, "width": int(m.group(1))})

    def handle_data(self, data):
        t = data.strip()
        if not t:
            return
        if self.in_title:
            self.title += t
        if self._btn is not None:
            self._btn["text"] += t
        if self._link is not None:
            self._link["text"] += t

    def handle_endtag(self, tag):
        if tag == "title":
            self.in_title = False
        elif tag == "button" and self._btn is not None:
            if not self._btn["has_label"] and not self._btn["text"].strip():
                self.unlabeled_controls.append({"selector": self._btn["selector"], "html": self._btn["html"] + "</button>", "tag": "button"})
            self._btn = None
        elif tag == "a" and self._link is not None:
            txt = self._link["text"].strip()
            href = self._link["href"]
            if (not self._link["has_label"] and not txt) or href in ("#", "javascript:void(0)"):
                self.weak_links.append({"selector": self._link["selector"], "html": self._link["html"] + txt[:25] + "</a>", "href": href})
            self._link = None

def run_cloud_audit(target_url: str) -> dict:
    if not target_url.startswith(("http://", "https://")):
        target_url = "https://" + target_url
    domain = re.sub(r"^https?://(www\.)?", "", target_url).split("/")[0]
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", domain).strip("-")[:24] or "site"
    ts = datetime.now().strftime("%H%M%S")
    run_id = f"{slug}_{ts}"
    t0 = time.time()
    req = urllib.request.Request(target_url, headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/126.0 Safari/537.36"})
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            status_code = resp.getcode()
            raw_html = resp.read(450000).decode("utf-8", errors="replace")
    except urllib.error.HTTPError as e:
        raise ValueError(f"Website returned HTTP {e.code} (blocked automated fetch). Try a public URL like https://www.python.org")
    latency_ms = round((time.time() - t0) * 1000)
    p = LiveDOMParser()
    p.feed(raw_html)

    mobile_bugs = []
    if not p.has_viewport:
        mobile_bugs.append({"id": 1, "type": "Missing Mobile Viewport", "severity": "High", "selector": "head > meta[name=viewport]", "outer_html": "<head>...</head>", "detail": "Page lacks responsive viewport meta tag for 390px screens.", "fix_explanation": "Add standard responsive viewport meta tag.", "fixed_html": "<meta name=\"viewport\" content=\"width=device-width, initial-scale=1.0\" />"})
    for fw in p.fixed_width_nodes[:3]:
        w, sel = fw["width"], fw["selector"]
        mobile_bugs.append({"id": len(mobile_bugs)+1, "type": "Horizontal Overflow Risk", "severity": "High", "selector": sel, "outer_html": fw["html"], "detail": f"Fixed width ({w}px) exceeds 390px mobile viewport.", "fix_explanation": "Use fluid max-width: 100%.", "fixed_html": f"{sel} {{ width: 100%; max-width: {w}px; box-sizing: border-box; }}"})
    for lk in p.weak_links[:2]:
        href = lk["href"]
        mobile_bugs.append({"id": len(mobile_bugs)+1, "type": "Dead / Ambiguous Link", "severity": "Medium", "selector": lk["selector"], "outer_html": lk["html"], "detail": f"Anchor has empty label or placeholder href ({href}).", "fix_explanation": "Use a valid URL or semantic button.", "fixed_html": "<button type=\"button\" class=\"min-h-[44px] px-3\" aria-label=\"Open action\">Explore</button>"})

    a11y_bugs = []
    for c in p.unlabeled_controls[:3]:
        tg = c["tag"]
        a11y_bugs.append({"id": len(a11y_bugs)+1, "type": "Unlabeled Control", "severity": "High", "selector": c["selector"], "outer_html": c["html"], "detail": f"Screen readers cannot identify this <{tg}>.", "fix_explanation": "Add descriptive aria-label.", "fixed_html": c["html"].replace(">", " aria-label=\"Descriptive input\">", 1)})
    for im in p.missing_alt[:3]:
        a11y_bugs.append({"id": len(a11y_bugs)+1, "type": "Missing Alt Text", "severity": "Low", "selector": im["selector"], "outer_html": im["html"], "detail": "Image lacks alt attribute for accessibility & SEO.", "fix_explanation": "Add meaningful alt description.", "fixed_html": im["html"].replace(">", " alt=\"Descriptive image\">", 1)})

    tech_bugs = []
    if not p.html_lang:
        tech_bugs.append({"id": 1, "type": "Missing Document Lang", "severity": "Medium", "selector": "html", "outer_html": "<html>", "detail": "Root <html> omits lang attribute.", "fix_explanation": "Declare primary language on <html>.", "fixed_html": "<html lang=\"en\">"})
    if p.h1_count == 0:
        tech_bugs.append({"id": len(tech_bugs)+1, "type": "Missing Primary H1", "severity": "Medium", "selector": "main", "outer_html": "<main>...</main>", "detail": "No top-level <h1> landmark found.", "fix_explanation": "Add semantic <h1> headline.", "fixed_html": "<h1 class=\"text-3xl font-bold\">Primary Headline</h1>"})
    if not p.title.strip():
        tech_bugs.append({"id": len(tech_bugs)+1, "type": "Missing Page Title", "severity": "High", "selector": "head > title", "outer_html": "<head>...</head>", "detail": "Empty document <title> hurts clarity and SEO.", "fix_explanation": "Add descriptive <title>.", "fixed_html": f"<title>{domain}</title>"})

    def sc(b):
        return max(25, 100 - sum(12 if x["severity"]=="High" else 6 if x["severity"]=="Medium" else 3 for x in b))

    meta = {"status_code": status_code, "latency_ms": latency_ms, "page_title": p.title.strip()[:80] or domain, "images_scanned": p.img_count, "h1_count": p.h1_count}
    personas = [
        {"id": "mobile_visitor", "name": "Mobile Visitor", "viewport": {"width": 390, "height": 844}, "goal": "Verify responsive layout.", "score": sc(mobile_bugs), "steps": [{"step": 1, "url": target_url, "annotated_image": "", "cloud_meta": meta, "ai_thought": f"Fetched live DOM ({latency_ms}ms) & checked 390px mobile viewport rules.", "clicked": "Live DOM Scan", "bugs": mobile_bugs}]},
        {"id": "accessibility_user", "name": "Accessibility User", "viewport": {"width": 1280, "height": 720}, "goal": "Audit ARIA labels & alt text.", "score": sc(a11y_bugs), "steps": [{"step": 1, "url": target_url, "annotated_image": "", "cloud_meta": meta, "ai_thought": f"Scanned {p.img_count} images and form controls for WCAG compliance.", "clicked": "WCAG ARIA Check", "bugs": a11y_bugs}]},
        {"id": "tech_evaluator", "name": "Tech Evaluator", "viewport": {"width": 1280, "height": 720}, "goal": "Inspect semantic structure.", "score": sc(tech_bugs), "steps": [{"step": 1, "url": target_url, "annotated_image": "", "cloud_meta": meta, "ai_thought": f"Evaluated semantic hierarchy (H1 count: {p.h1_count}) & metadata.", "clicked": "Semantic Audit", "bugs": tech_bugs}]}
    ]
    return {"run_id": run_id, "domain": domain, "target_url": target_url, "audited_at": datetime.now().strftime("%d %b %Y, %I:%M %p"), "overall_score": round(sum(x["score"] for x in personas)/3), "total_issues": len(mobile_bugs)+len(a11y_bugs)+len(tech_bugs), "personas": personas}

class handler(BaseHTTPRequestHandler):
    def do_POST(self):
        try:
            n = int(self.headers.get("Content-Length", 0))
            body = json.loads(self.rfile.read(n).decode("utf-8")) if n else {}
            url = (body.get("url") or body.get("target_url") or "").strip()
            if not url:
                raise ValueError("URL is required")
            rep = run_cloud_audit(url)
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps(rep).encode("utf-8"))
        except Exception as e:
            self.send_response(400)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps({"error": str(e)}).encode("utf-8"))