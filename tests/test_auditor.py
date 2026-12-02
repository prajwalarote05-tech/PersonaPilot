import pytest
from api.audit import LiveDOMParser
from core.schemas import validate_and_normalize_url, domain_from_url, AuditBug, AuditReport, PersonaReport, ViewportSpec

def test_valid_url_normalization():
    assert validate_and_normalize_url("python.org") == "https://python.org"
    assert validate_and_normalize_url("https://github.com/test/repo") == "https://github.com/test/repo"

def test_domain_extraction():
    assert domain_from_url("https://www.python.org/downloads") == "python.org"
    assert domain_from_url("https://news.ycombinator.com") == "news.ycombinator.com"

@pytest.mark.parametrize("bad_url", [
    "",
    "   ",
    "http://localhost:8000",
    "http://127.0.0.1/admin",
    "http://192.168.1.10",
    "http://10.0.0.5",
    "ftp://example.com/file.zip",
    "http://service.internal/secret",
])
def test_ssrf_and_invalid_urls_blocked(bad_url):
    with pytest.raises(ValueError):
        validate_and_normalize_url(bad_url)

def test_report_serialization():
    bug = AuditBug(
        id=1,
        type="Missing Alt Text",
        severity="High",
        selector="img.hero",
        outer_html='<img src="a.png">',
        detail="Missing alt attribute",
        fix_explanation="Add descriptive alt",
        fixed_html='<img src="a.png" alt="Hero banner">'
    )
    persona = PersonaReport(
        id="mobile",
        name="Mobile Visitor",
        viewport=ViewportSpec(width=390, height=844),
        goal="Check mobile UX",
        score=88
    )
    rep = AuditReport(
        run_id="test_01",
        domain="example.com",
        target_url="https://example.com",
        overall_score=88,
        total_issues=1,
        personas=[persona]
    )
    data = rep.to_dict()
    assert data["run_id"] == "test_01"
    assert data["personas"][0]["viewport"]["width"] == 390

def test_dom_parser_catches_issues_and_skips_hidden():
    html = """
    <html>
      <head><title>Demo</title></head>
      <body>
        <a hidden="" href="#">Hidden Link</a>
        <a aria-hidden="true" href="#">Aria Hidden</a>
        <a href="#">Visible Dead Link</a>
        <img src="banner.png">
        <button></button>
        <div style="width: 800px">Wide Box</div>
      </body>
    </html>
    """
    parser = LiveDOMParser()
    parser.feed(html)
    assert parser.has_viewport is False
    assert parser.html_lang == ""
    assert parser.h1_count == 0
    assert len(parser.missing_alt) == 1
    assert len(parser.unlabeled_controls) == 1
    assert len(parser.weak_links) == 1
    assert len(parser.fixed_width_nodes) == 1