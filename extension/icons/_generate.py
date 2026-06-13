"""One-shot icon generator for the Greenlight Recorder extension.

Run with: `python3 /app/extension/icons/_generate.py`
Outputs icon16.png / icon48.png / icon128.png in this directory.

Visual: a green rounded square with a white pulse line + recording dot —
recognisable at 16 px, friendly at 128 px, and uses our brand emerald.
"""
from pathlib import Path
from PIL import Image, ImageDraw


HERE = Path(__file__).resolve().parent
EMERALD = (16, 185, 129, 255)        # #10b981
EMERALD_DARK = (4, 120, 87, 255)     # #047857
WHITE = (255, 255, 255, 255)
ROSE = (244, 63, 94, 255)            # recording dot


def render(size: int) -> Image.Image:
    # Render at 4x then downscale for crisp anti-aliased curves.
    sup = 4
    px = size * sup
    img = Image.new("RGBA", (px, px), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    # Rounded-square background (gradient-ish: 2 layers).
    radius = int(px * 0.22)
    draw.rounded_rectangle(
        [(0, 0), (px - 1, px - 1)],
        radius=radius,
        fill=EMERALD,
    )
    # Inner highlight for depth
    draw.rounded_rectangle(
        [(int(px * 0.04), int(px * 0.04)), (px - int(px * 0.04) - 1, px - int(px * 0.04) - 1)],
        radius=int(radius * 0.85),
        outline=EMERALD_DARK,
        width=max(1, int(px * 0.012)),
    )

    # Pulse line (heart-rate style) — center horizontally
    cy = int(px * 0.55)
    line_w = max(2, int(px * 0.06))
    pts = [
        (int(px * 0.10), cy),
        (int(px * 0.30), cy),
        (int(px * 0.38), cy - int(px * 0.18)),
        (int(px * 0.46), cy + int(px * 0.20)),
        (int(px * 0.54), cy - int(px * 0.10)),
        (int(px * 0.62), cy),
        (int(px * 0.90), cy),
    ]
    draw.line(pts, fill=WHITE, width=line_w, joint="curve")

    # Recording dot (top-right)
    dot_r = int(px * 0.13)
    dot_cx = int(px * 0.78)
    dot_cy = int(px * 0.26)
    draw.ellipse(
        [(dot_cx - dot_r, dot_cy - dot_r), (dot_cx + dot_r, dot_cy + dot_r)],
        fill=ROSE,
        outline=WHITE,
        width=max(1, int(px * 0.025)),
    )

    return img.resize((size, size), Image.LANCZOS)


def main():
    HERE.mkdir(parents=True, exist_ok=True)
    for s in (16, 48, 128):
        img = render(s)
        out = HERE / f"icon{s}.png"
        img.save(out, "PNG", optimize=True)
        print(f"wrote {out} ({out.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
