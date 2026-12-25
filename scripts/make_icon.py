"""Draw the app logo (a gold tower with a play triangle cut out) and write it as PNG and ICO.

Own artwork, nothing taken from the game. Run from the repo root after changing it:
    python scripts/make_icon.py
"""
from pathlib import Path

from PIL import Image, ImageDraw

OUT = Path(__file__).resolve().parent.parent / "cocmacro" / "webui"
UNIT = 16                                             # the shapes are laid out on a 64 x 64 grid
S = 64 * UNIT                                         # drawn large and scaled down, so the edges come out smooth
BG, GOLD = (34, 54, 90, 255), (255, 197, 58, 255)
TOWER = [(13, 12), (22, 12), (22, 19), (27.5, 19), (27.5, 12), (36.5, 12), (36.5, 19), (42, 19), (42, 12), (51, 12),
         (51, 29), (47, 34), (47, 52), (17, 52), (17, 34), (13, 29)]
PLAY = [(26.5, 28.5), (26.5, 45.5), (41, 37)]
PLAY_ROUND = 1.5                                      # radius of the triangle's corners


def _px(points: list[tuple[float, float]]) -> list[tuple[float, float]]:
    return [(x * UNIT, y * UNIT) for x, y in points]


def logo() -> Image.Image:
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((0, 0, S - 1, S - 1), radius=15 * UNIT, fill=BG)
    d.polygon(_px(TOWER), fill=GOLD)
    play, r = _px(PLAY), PLAY_ROUND * UNIT
    d.polygon(play, fill=BG)
    d.line(play + [play[0]], fill=BG, width=int(2 * r))
    for x, y in play:
        d.ellipse((x - r, y - r, x + r, y + r), fill=BG)
    return img


def main() -> None:
    big = logo()
    big.resize((256, 256), Image.LANCZOS).save(OUT / "logo.png", optimize=True)
    sizes = [(n, n) for n in (16, 24, 32, 48, 64, 128, 256)]
    big.resize((256, 256), Image.LANCZOS).save(OUT / "icon.ico", sizes=sizes)
    print(f"written {OUT / 'logo.png'} and {OUT / 'icon.ico'}")


if __name__ == "__main__":
    main()
