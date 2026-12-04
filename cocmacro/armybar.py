"""Read the troop bar of a battle: which cards there are, their shortcut keys, and which are still to be used.

Pure: a frame at the reference width (frames.REF_W) in, data out. Every card prints its key at its bottom right;
the letters learnt are in key_glyphs.npz. A key with no learnt letter (5, f...) is the one after its neighbour.
"""
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np

STRIP_H = 132                 # the bar: this many pixels at the bottom of a 1296 px wide frame
GLYPH_ROWS = (96, STRIP_H)    # where the key letters are, inside the strip (a raised card moves them a few px)
GLYPH_MIN = 0.8               # live frames: >= 0.86 on the right letter, <= 0.66 anywhere else
SAME_CARD = 30
SLOT_W = 83                   # distance between neighbour cards of one group
NEAR = 45                     # a recognised card this close to a slot fills it
BODY_ROWS, BODY_X = (45, 95), (-68, -2)       # card art, from the strip top and the key letter's right edge
FRESH_VALUE = 90              # a card not used yet is brighter than the bar behind it (135+ against ~35)
SPENT_SATURATION = 20         # a spent card turns grey (0-7 against 90+)
HEALTH_ROWS = (4, 24)         # a hero or siege machine on the field shows a green health bar atop its card
HEALTH_X = (-62, -10)
HEALTH_LOW, HEALTH_HIGH = (40, 190, 150), (60, 255, 255)
HEALTH_MIN_ROWS = 3
GROUPS = {"troop": "1234567890", "siege": "z", "hero": "qwert", "spell": "asdfghj"}
GLYPHS = Path(__file__).with_name("key_glyphs.npz")


@dataclass(frozen=True)
class Card:
    key: str
    kind: str        # troop, siege, hero or spell
    right: int       # x of the right edge of its key letter, in frame pixels


@lru_cache(maxsize=1)
def _glyphs() -> dict[str, np.ndarray]:
    with np.load(GLYPHS) as data:
        return {k: data[k] for k in data.files}


def _kind(key: str) -> str:
    return next(kind for kind, keys in GROUPS.items() if key in keys)


def _body(frame: np.ndarray, right: int) -> np.ndarray:
    strip = frame[-STRIP_H:]
    area = strip[BODY_ROWS[0]:BODY_ROWS[1], max(0, right + BODY_X[0]):max(0, right + BODY_X[1])]
    return cv2.cvtColor(area, cv2.COLOR_BGR2HSV) if area.size else area


def _recognised(frame: np.ndarray) -> list[Card]:
    strip = cv2.cvtColor(frame[-STRIP_H:], cv2.COLOR_BGR2GRAY)[GLYPH_ROWS[0]:GLYPH_ROWS[1]]
    hits = []
    for key, glyph in _glyphs().items():
        best = cv2.matchTemplate(strip, glyph, cv2.TM_CCOEFF_NORMED).max(axis=0)
        hits += [(float(best[x]), int(x) + glyph.shape[1], key) for x in np.where(best >= GLYPH_MIN)[0]]
    found: list[Card] = []
    for _, right, key in sorted(hits, reverse=True):          # the best letter wins each card
        if all(abs(right - c.right) > SAME_CARD and key != c.key for c in found):
            found.append(Card(key, _kind(key), right))
    return found


def cards(frame: np.ndarray) -> list[Card]:
    """The cards of the bar, left to right. Read it before deploying: a spent card looks like no card."""
    found = _recognised(frame)
    for card in sorted(found, key=lambda c: c.right):
        keys = GROUPS[card.kind]
        right, i = card.right, keys.index(card.key) + 1
        while i < len(keys):
            right += SLOT_W
            body = _body(frame, right)
            if right > frame.shape[1] or any(abs(right - c.right) < NEAR for c in found) or not body.size \
                    or body[..., 2].mean() < FRESH_VALUE:
                break
            found.append(Card(keys[i], card.kind, right))
            i += 1
    return sorted(found, key=lambda c: c.right)


def plausible(bar: list[Card]) -> bool:
    """A real troop bar has something to fight with and never shows a key twice. The village's own bottom buttons can
    pass for a few letters."""
    return any(c.kind in ("troop", "siege", "hero") for c in bar) and len({c.key for c in bar}) == len(bar)


def spent(frame: np.ndarray, card: Card) -> bool:
    body = _body(frame, card.right)
    return bool(body.size) and float(body[..., 1].mean()) < SPENT_SATURATION


def on_field(frame: np.ndarray, card: Card) -> bool:
    """A hero or siege machine that was dropped: its health bar shows, or it already died (grey card)."""
    area = frame[-STRIP_H:][HEALTH_ROWS[0]:HEALTH_ROWS[1], card.right + HEALTH_X[0]:card.right + HEALTH_X[1]]
    green = cv2.inRange(cv2.cvtColor(area, cv2.COLOR_BGR2HSV), HEALTH_LOW, HEALTH_HIGH)
    return int((green.mean(axis=1) / 255 >= 0.8).sum()) >= HEALTH_MIN_ROWS or spent(frame, card)
