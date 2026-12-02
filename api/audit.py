import json, os, re, sys, time, urllib.error, urllib.request
from datetime import datetime
from html.parser import HTMLParser

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

from core.schemas import (
    AuditBug,
    AuditReport,
    PersonaReport,
    PersonaStep,
    ViewportSpec,
    domain_from_url,
    validate_and_normalize_url,
)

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

    def _is_hidden(self, attrs_dict: dict) -> bool:
        if "hidden" in attrs_dict:
            return True
        if (attrs_dict.get("aria-hidden") or "").lower() == "true":
            return True
        style = (attrs_dict.get("style") or "").replace(" ", "").lower()
        return "display:none" in style or "visibility:hidden" in style

    def handle_starttag(self, tag, attrs):
        d = dict(attrs)
        if tag == "html":
            self.html_lang = (d.get("lang") or "").strip()
            return
        if tag == "meta" and (d.get("name") or "").lower() == "viewport":
            self.has_viewport = True
            return
        if tag == "title":
            self.in_title = True
            return
        if self._is_hidden(d):
            return
        cls = d.get("class") or ""
        el_id = d.get("id") or ""
        sel = f"{tag}#{el_id}" if el_id else (f"{tag}." + ".".join(cls.split()[:2]) if cls else tag)
        raw = " ".join(f'{k}="{v}"' for k, v in list(attrs)[:4] if v is not None)
        snip = f"<{tag} {raw}>".strip() if raw else f"<{tag}>"
        if tag == "h1":
            self.h1_count += 1
        elif tag == "img":
            self.img_count += 1
            alt = d.get("alt")
            if alt is None or alt.strip() == "":
                self.missing_alt.append({"selector": sel, "html": snip})
        elif tag in ("input", "select", "textarea"):
            if (d.get("type") or "").lower() == "hidden":
                return
            lbl = (d.get("aria-label") or d.get("placeholder") or d.get("title") or d.get("value") or "").strip()
            if not lbl:
                self.unlabeled_controls.append({"selector": sel, "html": snip, "tag": tag})
        elif tag == "button":
            lbl = (d.get("aria-label") or d.get("title") or "").strip()
            self._btn = {"selector": sel, "html": snip, "has_label": bool(lbl), "text": ""}
        elif tag == "a":
            href = (d.get("href") or "").strip()
            lbl = (d.get("aria-label") or d.get("title") or "").strip()
            self._link = {"selector": sel, "html": snip, "href": href, "has_label": bool(lbl), "text": ""}
        m = re.search(r"width\s*:\s*(\d+)px", d.get("style") or "")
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

def run_cloud_audit(raw_url: str) -> dict:
    target_url = validate_and_normalize_url(raw_url)
    domain = domain_from_url(target_url)
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", domain).strip("-")[:24] or "site"
    run_id = f"{slug}_{datetime.now().strftime('%H%M%S')}"
    t0 = time.time()
    req = urllib.request.Request(
        target_url,
        headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/126.0 Safari/537.36"},
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            status_code = resp.getcode()
            raw_html = resp.read(450000).decode("utf-8", errors="replace")
    except urllib.error.HTTPError as e:
        raise ValueError(f"Target returned HTTP {e.code}. Try another public URL.")
    latency_ms = round((time.time() - t0) * 1000)
    p = LiveDOMParser()
    p.feed(raw_html)

    mobile_bugs, a11y_bugs, tech_bugs = [], [], []
    if not p.has_viewport:
        mobile_bugs.append(AuditBug(1, "Missing Mobile Viewport", "High", "head > meta[name=viewport]", "<head>...</head>", "Missing responsive viewport meta tag for 390px screens.", "Add viewport meta tag inside <head>.", '<meta name="viewport" content="width=device-width, initial-scale=1.0" />'))
    for fw in p.fixed_width_nodes[:3]:
        mobile_bugs.append(AuditBug(len(mobile_bugs) + 1, "Horizontal Overflow Risk", "High", fw["selector"], fw["html"], f"Fixed width ({fw['width']}px) exceeds 390px viewport.", "Use fluid max-width: 100%.", f"{fw['selector']} {{ width: 100%; max-width: {fw['width']}px; box-sizing: border-box; }}"))
    for lk in p.weak_links[:2]:
        mobile_bugs.append(AuditBug(len(mobile_bugs) + 1, "Dead / Ambiguous Link", "Medium", lk["selector"], lk["html"], f"Empty label or placeholder href ({lk['href']}).", "Use valid URL or semantic button.", '<button type="button" class="min-h-[44px] px-3" aria-label="Open action">Explore</button>'))
    for c in p.unlabeled_controls[:3]:
        a11y_bugs.append(AuditBug(len(a11y_bugs) + 1, "Unlabeled Control", "High", c["selector"], c["html"], f"Screen readers cannot identify <{c['tag']}>.", "Add descriptive aria-label.", c["html"].replace(">", ' aria-label="Descriptive input">', 1)))
    for im in p.missing_alt[:3]:
        a11y_bugs.append(AuditBug(len(a11y_bugs) + 1, "Missing Alt Text", "Low", im["selector"], im["html"], "Image missing alt attribute for accessibility & SEO.", "Add meaningful alt text.", im["html"].replace(">", ' alt="Descriptive image">', 1)))
    if not p.html_lang:
        tech_bugs.append(AuditBug(1, "Missing Document Lang", "Medium", "html", "<html>", "Root <html> omits lang attribute.", "Declare language on <html>.", '<html lang="en">'))
    if p.h1_count == 0:
        tech_bugs.append(AuditBug(len(tech_bugs) + 1, "Missing Primary H1", "Medium", "main", "<main>...</main>", "No top-level <h1> landmark found.", "Add semantic <h1> headline.", '<h1 class="text-3xl font-bold">Primary Headline</h1>'))
    if not p.title.strip():
        tech_bugs.append(AuditBug(len(tech_bugs) + 1, "Missing Page Title", "High", "head > title", "<head>...</head>", "Empty document <title> hurts clarity and SEO.", "Add descriptive <title>.", f"<title>{domain}</title>"))

    score_fn = lambda bugs: max(25, 100 - sum(12 if b.severity == "High" else 6 if b.severity == "Medium" else 3 for b in bugs))
    meta = {"status_code": status_code, "latency_ms": latency_ms, "page_title": p.title.strip()[:80] or domain, "images_scanned": p.img_count, "h1_count": p.h1_count}
    personas = [
        PersonaReport("mobile_visitor", "Mobile Visitor", ViewportSpec(390, 844), "Verify responsive layout.", score_fn(mobile_bugs), [PersonaStep(1, target_url, "", meta, f"Fetched live DOM ({latency_ms}ms) & checked 390px mobile viewport.", "Live DOM Scan", mobile_bugs)]),
        PersonaReport("accessibility_user", "Accessibility User", ViewportSpec(1280, 720), "Audit ARIA labels & alt text.", score_fn(a11y_bugs), [PersonaStep(1, target_url, "", meta, f"Scanned {p.img_count} images and form controls for WCAG compliance.", "WCAG ARIA Check", a11y_bugs)]),
        PersonaReport("tech_evaluator", "Tech Evaluator", ViewportSpec(1280, 720), "Inspect semantic structure.", score_fn(tech_bugs), [PersonaStep(1, target_url, "", meta, f"Evaluated semantic hierarchy (H1 count: {p.h1_count}) & metadata.", "Semantic Audit", tech_bugs)]),
    ]
    report = AuditReport(
        run_id=run_id,
        domain=domain,
        target_url=target_url,
        overall_score=round(sum(x.score for x in personas) / 3),
        total_issues=len(mobile_bugs) + len(a11y_bugs) + len(tech_bugs),
        personas=personas,
        mode="cloud_dom",
    )
    return report.to_dict()

async def app(scope, receive, send):
    if scope["type"] != "http":
        return
    if scope["method"] == "OPTIONS":
        await send({"type": "http.response.start", "status": 200, "headers": [[b"content-type", b"application/json"]]})
        await send({"type": "http.response.body", "body": b"{}"})
        return
    body_bytes = b""
    while True:
        event = await receive()
        body_bytes += event.get("body", b"")
        if not event.get("more_body", False):
            break
    try:
        data = json.loads(body_bytes.decode("utf-8")) if body_bytes else {}
        url = (data.get("url") or data.get("target_url") or "").strip()
        rep = run_cloud_audit(url)
        status, payload = 200, json.dumps(rep).encode("utf-8")
    except Exception as e:
        status, payload = 400, json.dumps({"error": str(e)}).encode("utf-8")
    await send({"type": "http.response.start", "status": status, "headers": [[b"content-type", b"application/json"]]})
    await send({"type": "http.response.body", "body": payload})