#!/usr/bin/env python3
"""Rasterise the VoiceChain mark (microphone on a dark purple tile) into the
sizes browsers and phones ask for.

Same geometry as ui/favicon.svg, drawn with Pillow because no SVG rasteriser is
installed here. Keep the two in step if the mark changes.

    /usr/bin/python3 scripts/build_favicon.py
"""

from pathlib import Path

from PIL import Image, ImageDraw

OUT = Path(__file__).resolve().parent.parent / "ui"
S = 64

TILE_A = (0x24, 0x15, 0x36)
TILE_B = (0x4A, 0x1E, 0x4D)
BORDER = "#6d4a70"
MIC = "#e8a8d6"
STAND = "#a98ee6"


def _tile(px: int) -> Image.Image:
    """Diagonal two-stop gradient, same as the SVG linearGradient (0,0)->(64,64)."""
    small = Image.new("RGB", (S, S))
    pix = small.load()
    for y in range(S):
        for x in range(S):
            t = (x + y) / (2 * (S - 1))
            pix[x, y] = tuple(round(a + (b - a) * t) for a, b in zip(TILE_A, TILE_B))
    return small.resize((px, px), Image.BICUBIC)


def draw(size: int) -> Image.Image:
    k = 4
    px = size * k
    s = lambda v: v * (px / S)  # noqa: E731

    mask = Image.new("L", (px, px), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, px - 1, px - 1], radius=s(14), fill=255)
    img = Image.new("RGBA", (px, px), (0, 0, 0, 0))
    img.paste(_tile(px), (0, 0), mask)
    d = ImageDraw.Draw(img)

    # border
    d.rounded_rectangle(
        [s(0.75), s(0.75), px - 1 - s(0.75), px - 1 - s(0.75)],
        radius=s(13.25),
        outline=BORDER,
        width=max(1, round(s(1.5))),
    )

    stroke = max(2, round(s(3.5)))
    # microphone capsule
    d.rounded_rectangle([s(24), s(11), s(40), s(37)], radius=s(8), fill=MIC)
    # stand: lower half of a circle centred at (32, 29.5), r = 15.5
    d.arc([s(16.5), s(14), s(47.5), s(45)], start=0, end=180, fill=STAND, width=stroke)
    cap_r = s(1.75)
    for cx, cy in ((16.5, 29.5), (47.5, 29.5)):  # round line caps
        d.ellipse([s(cx) - cap_r, s(cy) - cap_r, s(cx) + cap_r, s(cy) + cap_r], fill=STAND)
    # stem + base
    d.rounded_rectangle([s(32 - 1.75), s(43.5), s(32 + 1.75), s(52.5)], radius=s(1.75), fill=STAND)
    d.rounded_rectangle([s(24), s(52.5 - 1.75), s(40), s(52.5 + 1.75)], radius=s(1.75), fill=STAND)

    return img.resize((size, size), Image.LANCZOS)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for size in (32, 180, 512):
        path = OUT / f"favicon-{size}.png"
        draw(size).save(path, "PNG", optimize=True)
        print(f"wrote {path.name}")
    draw(256).save(OUT / "favicon.ico", format="ICO", sizes=[(16, 16), (32, 32), (48, 48), (64, 64)])
    print("wrote favicon.ico")


if __name__ == "__main__":
    main()
