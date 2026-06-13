"""Generate favicon.png and apple-touch-icon.png from the Greenlight SVG logo.

Run from the backend dir:  python generate_favicon.py
"""
from pathlib import Path
from PIL import Image, ImageDraw

OUT_DIR = Path(__file__).resolve().parent.parent / "frontend" / "public"


def _draw(size: int, *, rounded: bool = True) -> Image.Image:
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)

    # Rounded emerald square background (matches Brand.jsx box)
    radius = int(size * 0.20) if rounded else 0
    d.rounded_rectangle((0, 0, size - 1, size - 1), radius=radius, fill="#059669")

    # Inner lighter circle to give the "bulb" feel
    pad = int(size * 0.18)
    d.ellipse((pad, pad, size - pad, size - pad), fill="#10b981")

    # White check mark — three points scaled to size
    def p(x, y):
        return (x * size, y * size)

    width = max(2, int(size * 0.10))
    d.line([p(0.33, 0.52), p(0.45, 0.64)], fill="#ffffff", width=width)
    d.line([p(0.45, 0.64), p(0.69, 0.36)], fill="#ffffff", width=width)
    # Round endpoints
    r = width / 2
    for cx, cy in [p(0.33, 0.52), p(0.45, 0.64), p(0.69, 0.36)]:
        d.ellipse((cx - r, cy - r, cx + r, cy + r), fill="#ffffff")
    return img


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    # favicon.png (used in browser tabs that ignore SVG)
    _draw(64).save(OUT_DIR / "favicon.png", format="PNG")

    # apple-touch-icon.png
    _draw(180).save(OUT_DIR / "apple-touch-icon.png", format="PNG")

    # multi-resolution favicon.ico
    sizes = [(16, 16), (32, 32), (48, 48)]
    base = _draw(48)
    base.save(OUT_DIR / "favicon.ico", format="ICO", sizes=sizes)

    print(f"Wrote favicon assets to {OUT_DIR}")


if __name__ == "__main__":
    main()
