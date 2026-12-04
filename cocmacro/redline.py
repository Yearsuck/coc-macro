"""Where troops may be dropped: just outside the thin orange line the game draws round the enemy's red zone.

Pure: a frame in, relative points out. The line runs along the two isometric diagonals, which tells its pieces
from the paths and decorations of the same colour.
"""
import math

import cv2
import numpy as np

LINE_LOW, LINE_HIGH = (10, 150, 110), (28, 255, 235)     # HSV, measured live
ISO_DEG = (33, 41)           # slope of both diagonals of the grid
MIN_SEGMENT = 35             # px of a 1296 wide frame
OUTSIDE_PX = 14              # how far past the line a troop is dropped
CENTRE = (0.5, 0.42)         # middle of the village with the camera all the way out
SECTORS = 36
MIN_SECTORS = 12             # fewer seen than this: the line was not found, whatever the scenery
INNER = 0.6                  # a point this much closer in than the usual one is a stray piece inside the village


def over_buttons(x: float, y: float) -> bool:
    """Between the two bottom corners the game draws its own buttons: never tapped."""
    return y > 0.65 and 0.35 < x < 0.65


def drop_points(frame: np.ndarray, field: tuple[tuple[float, float], ...]) -> list[tuple[float, float]]:
    """Points just outside the line, clockwise from the left, or [] if it cannot be seen. `field` is the polygon of
    the playable ground; directions where no piece of line shows take their point from it."""
    h, w = frame.shape[:2]
    mask = cv2.inRange(cv2.cvtColor(frame, cv2.COLOR_BGR2HSV), LINE_LOW, LINE_HIGH)
    segments = cv2.HoughLinesP(mask, 1, np.pi / 360, 30, minLineLength=MIN_SEGMENT, maxLineGap=4)
    if segments is None:
        return []
    cx, cy = CENTRE[0] * w, CENTRE[1] * h
    limit = np.array([(cx + (x * w - cx) * 1.05, cy + (y * h - cy) * 1.05) for x, y in field], dtype=np.float32)

    def sector(x: float, y: float) -> int:
        return int((math.atan2(y - cy, x - cx) + math.pi) / (2 * math.pi) * SECTORS) % SECTORS

    best: dict[int, tuple[float, float, float]] = {}      # sector -> (distance, x, y), the outermost wins
    for x1, y1, x2, y2 in segments.reshape(-1, 4).tolist():
        dx, dy = x2 - x1, y2 - y1
        if not ISO_DEG[0] <= math.degrees(math.atan2(abs(dy), abs(dx))) <= ISO_DEG[1]:
            continue
        length = math.hypot(dx, dy)
        nx, ny = -dy / length, dx / length
        for i in range(int(length // 15) + 1):
            x, y = x1 + dx * i * 15 / length, y1 + dy * i * 15 / length
            sign = 1 if nx * (x - cx) + ny * (y - cy) > 0 else -1
            px, py = x + sign * nx * OUTSIDE_PX, y + sign * ny * OUTSIDE_PX
            if cv2.pointPolygonTest(limit, (px, py), False) < 0:
                continue
            far = math.hypot(px - cx, py - cy)
            key = sector(px, py)
            if far > best.get(key, (0.0, 0.0, 0.0))[0]:
                best[key] = (far, px, py)
    # how far out along the grid: constant on a side of a diamond that follows the diagonals
    out = {k: abs(x - cx) + abs(y - cy) / 0.75 for k, (_, x, y) in best.items()}
    usual = float(np.median(list(out.values()))) if out else 0.0
    best = {k: v for k, v in best.items() if out[k] >= INNER * usual}
    if len(best) < MIN_SECTORS:
        return []
    found = {k: (x / w, y / h) for k, (_, x, y) in best.items()}
    for x, y in field:
        found.setdefault(sector(x * w, y * h), (x, y))
    return [found[k] for k in sorted(found) if not over_buttons(*found[k])]
