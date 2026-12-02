from dataclasses import dataclass, field, asdict
from datetime import datetime
import ipaddress
import re
from urllib.parse import urlparse

BLOCKED_HOSTS = {"localhost", "127.0.0.1", "0.0.0.0", "::1", "metadata.google.internal"}

def validate_and_normalize_url(raw_url: str) -> str:
    url = (raw_url or "").strip()
    if not url:
        raise ValueError("Target URL is required.")
    if "://" in url and not url.startswith(("http://", "https://")):
        raise ValueError("Only http and https URLs are allowed.")
    if not url.startswith(("http://", "https://")):
        url = "https://" + url
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ValueError("Only http/https URLs with a valid host are allowed.")
    host = (parsed.hostname or "").lower().strip(".")
    if not host or host in BLOCKED_HOSTS or host.endswith(".local") or host.endswith(".internal"):
        raise ValueError(f"Blocked local or internal host: {host}")
    try:
        ip = ipaddress.ip_address(host)
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast:
            raise ValueError(f"Blocked non-public IP address: {host}")
    except ValueError as exc:
        if "Blocked" in str(exc):
            raise
    return url

@dataclass
class ViewportSpec:
    width: int
    height: int

@dataclass
class AuditBug:
    id: int
    type: str
    severity: str
    selector: str
    outer_html: str
    detail: str
    fix_explanation: str
    fixed_html: str
    box: dict | None = None
    crop_image: str = ""

    def __post_init__(self):
        if self.severity not in ("High", "Medium", "Low"):
            self.severity = "Medium"

@dataclass
class PersonaStep:
    step: int
    url: str
    annotated_image: str = ""
    cloud_meta: dict = field(default_factory=dict)
    ai_thought: str = ""
    clicked: str = ""
    bugs: list[AuditBug] = field(default_factory=list)

@dataclass
class PersonaReport:
    id: str
    name: str
    viewport: ViewportSpec
    goal: str
    score: int
    steps: list[PersonaStep] = field(default_factory=list)

@dataclass
class AuditReport:
    run_id: str
    domain: str
    target_url: str
    overall_score: int
    total_issues: int
    personas: list[PersonaReport]
    mode: str = "cloud_dom"
    audited_at: str = field(default_factory=lambda: datetime.now().strftime("%d %b %Y, %I:%M %p"))

    def to_dict(self) -> dict:
        return asdict(self)

def domain_from_url(url: str) -> str:
    host = urlparse(url).hostname or url
    return re.sub(r"^www\.", "", host.lower())