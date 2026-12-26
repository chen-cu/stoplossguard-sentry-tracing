"""Build a standalone static HTML demo at docs/index.html for GitHub Pages / Cloudflare Pages."""

from __future__ import annotations

import json
from pathlib import Path

from demo_server import HTML_PAGE

ROOT = Path(__file__).resolve().parent
report = json.loads((ROOT / "results" / "benchmark_report.json").read_text(encoding="utf-8"))

target = "  const r = await fetch('/api/report');\n  REPORT = await r.json();"
replacement = "  REPORT = " + json.dumps(report, ensure_ascii=False) + ";"
assert target in HTML_PAGE, "Expected fetch block not found in HTML_PAGE"

static_html = HTML_PAGE.replace(target, replacement).replace(
    '<section class="playground">',
    '<section class="playground" style="display:none">',
)

out = ROOT / "docs" / "index.html"
out.parent.mkdir(exist_ok=True)
out.write_text(static_html, encoding="utf-8")
print(f"Wrote static demo: {out} ({len(static_html):,} bytes)")
