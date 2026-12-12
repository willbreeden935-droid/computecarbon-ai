"""Build the single self-contained page from template + engine data.

Writes web/index.html (artifact copy) and docs/index.html (GitHub Pages site).
"""
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
data = (ROOT / "web" / "data.json").read_text().replace("</", "<\\/")
html = (ROOT / "web" / "template.html").read_text().replace("__DATA__", data)
for out in (ROOT / "web" / "index.html", ROOT / "docs" / "index.html"):
    out.write_text(html)
print("wrote web/index.html and docs/index.html", len(html) // 1024, "KB")
