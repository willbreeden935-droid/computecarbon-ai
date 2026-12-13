"""Render docs/logo.svg (microchip + leaf) to PNG app icons with headless Chrome.

Usage: python scripts/make_icons.py   (needs google-chrome on PATH)
"""
import shutil
import subprocess
import tempfile
from pathlib import Path
DOCS = Path(__file__).resolve().parents[1] / "docs"
for size, name in ((512, "icon-512.png"), (192, "icon-192.png"), (180, "apple-touch-icon.png")):
    with tempfile.TemporaryDirectory() as d:
        shutil.copy(DOCS / "logo.svg", Path(d) / "logo.svg")
        (Path(d) / "r.html").write_text(f"<style>html,body{{margin:0;background:transparent}}</style>"
                                        f"<img src='logo.svg' width={size} height={size} style='display:block'>")
        subprocess.run(["google-chrome", "--headless=new", "--no-sandbox", "--disable-gpu", "--hide-scrollbars",
                        "--default-background-color=00000000", f"--window-size={size},{size}",
                        f"--screenshot={DOCS / name}", f"file://{d}/r.html"], check=True, capture_output=True)
print("icons written")
