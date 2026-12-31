"""The web server configurations of the three installations keep the security headers on every page."""

from __future__ import annotations

import re
from pathlib import Path


def test_no_web_page_loses_the_security_headers():
    """nginx drops every inherited add_header in a location that has one of its own."""
    root = Path(__file__).resolve().parents[2] / "deploy"
    for name in ("nginx/ardva.conf", "onprem/nginx-tls.conf", "helm/ardva/templates/web.yaml"):
        text = (root / name).read_text(encoding="utf-8")
        assert "Content-Security-Policy" in text and "X-Frame-Options DENY" in text, name
        assert not re.search(r"location [^{]*\{[^}]*add_header", text), name
