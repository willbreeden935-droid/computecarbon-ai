"""Generate app icons (green tile with a lightning bolt) for the installable web app."""
from pathlib import Path
from PIL import Image, ImageDraw
OUT = Path(__file__).resolve().parents[1] / "docs"
for size in (192, 512, 180):
    s = 4 * size
    im = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    top, bot = (52, 211, 153), (11, 138, 95)
    for y in range(s):  # vertical gradient
        t = y / s
        d.line([(0, y), (s, y)], fill=tuple(int(a + (b - a) * t) for a, b in zip(top, bot)) + (255,))
    mask = Image.new("L", (s, s), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, s - 1, s - 1], radius=int(s * .22), fill=255)
    im.putalpha(mask)
    k = s / 24
    bolt = [(13, 2), (4, 14), (11, 14), (10, 22), (19, 10), (12, 10)]
    pad = s * .18
    sc = (s - 2 * pad) / 24
    d.polygon([(pad + x * sc, pad + y * sc) for x, y in bolt], fill=(4, 19, 13, 255))
    im = im.resize((size, size), Image.LANCZOS)
    im.save(OUT / ("apple-touch-icon.png" if size == 180 else f"icon-{size}.png"))
print("icons written")
