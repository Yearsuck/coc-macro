"""Draw the app logo (two crossed swords over a gear) and write it as PNG and ICO.

Own artwork, nothing taken from the game. Run from the repo root after changing it:
    python scripts/make_icon.py
"""
import math
from pathlib import Path

from PIL import Image, ImageDraw

OUT = Path(__file__).resolve().parent.parent / "cocmacro" / "webui"
S = 1024                                              # drawn large and scaled down, so the edges come out smooth
BG, RIM = (24, 28, 40, 255), (245, 184, 46, 255)
GEAR, GEAR_DARK = (245, 184, 46, 255), (196, 138, 24, 255)
BLADE, BLADE_DARK, EDGE = (236, 240, 248, 255), (170, 180, 198, 255), (24, 28, 40, 255)
GRIP = (126, 78, 38, 255)


def _gear(draw: ImageDraw.ImageDraw, cx: float, cy: float, outer: float, inner: float, teeth: int, fill) -> None:
    points = []
    for tooth in range(teeth):
        base = 2 * math.pi * tooth / teeth
        for share, radius in ((0.00, inner), (0.14, outer), (0.40, outer), (0.54, inner)):
            a = base + share * 2 * math.pi / teeth
            points.append((cx + radius * math.cos(a), cy + radius * math.sin(a)))
    draw.polygon(points, fill=fill)


def _sword() -> Image.Image:
    """One sword standing upright, centred, point up."""
    layer = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    c = S // 2
    blade = [(c, 70), (c + 54, 160), (c + 54, 690), (c - 54, 690), (c - 54, 160)]
    d.polygon(blade, fill=BLADE)
    d.polygon([(c, 70), (c + 54, 160), (c + 54, 690), (c, 690)], fill=BLADE_DARK)
    d.line(blade + [blade[0]], fill=EDGE, width=18, joint="curve")
    d.rounded_rectangle((c - 150, 680, c + 150, 748), radius=30, fill=RIM, outline=EDGE, width=18)
    d.rounded_rectangle((c - 36, 740, c + 36, 880), radius=14, fill=GRIP, outline=EDGE, width=18)
    d.ellipse((c - 58, 858, c + 58, 974), fill=RIM, outline=EDGE, width=18)
    return layer


def logo() -> Image.Image:
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((16, 16, S - 16, S - 16), radius=210, fill=BG, outline=RIM, width=28)
    c = S / 2
    _gear(d, c, c, 372, 300, 10, GEAR)
    d.ellipse((c - 250, c - 250, c + 250, c + 250), fill=GEAR_DARK)
    d.ellipse((c - 205, c - 205, c + 205, c + 205), fill=BG)
    sword = _sword()
    for angle in (45, -45):
        turned = sword.rotate(angle, resample=Image.BICUBIC, center=(c, c))
        small = turned.resize((int(S * 0.93),) * 2, Image.LANCZOS)
        shift = (S - small.width) // 2
        img.alpha_composite(small, (shift, shift))
    return img


def main() -> None:
    big = logo()
    big.resize((256, 256), Image.LANCZOS).save(OUT / "logo.png", optimize=True)
    sizes = [(n, n) for n in (16, 24, 32, 48, 64, 128, 256)]
    big.resize((256, 256), Image.LANCZOS).save(OUT / "icon.ico", sizes=sizes)
    print(f"written {OUT / 'logo.png'} and {OUT / 'icon.ico'}")


if __name__ == "__main__":
    main()
