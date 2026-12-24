"""The Clan Games board: open it, read the challenges, accept the easiest one.

Cards and the popup are found by colour, sentences are read with Windows' OCR (`wintext`). The only buttons pressed
are the toolbar's calendar, 'Abrir', a card, the popup's green 'Empezar' and the windows' X. 'Desechar' (red) is never
pressed, and nothing near a gem button is."""
import re
from dataclasses import dataclass

import cv2
import numpy as np

from cocmacro import challenges, wintext
from cocmacro.config import Config

EVENTS_BUTTON = (0.204, 0.940)      # the calendar in the bottom toolbar
CLOSE_GAMES = (0.888, 0.064)        # X of the Clan Games window
CLOSE_EVENTS = (0.824, 0.073)       # X of the 'Eventos' window
CLOSE_PROFILE = (0.845, 0.112)      # X of the player's profile
NEUTRAL = (0.193, 0.549)            # the games window's left panel: closes a popup, presses nothing
EVENTS_DRAG = ((0.49, 0.85), (0.49, 0.34))
BOARD_DRAG = ((0.61, 0.69), (0.61, 0.21))
# (x0, y0, x1, y1) as fractions of the frame
GRID = (0.355, 0.165, 0.865, 0.755)
TABS = (0.32, 0.03, 0.74, 0.10)
SCORE = (0.11, 0.875, 0.29, 0.925)
EVENT_SCROLLS = 3
OPEN_TRIES = 3
SETTLE_S = 1.5
READ_TRIES = 3
POPUP_SHARE = 0.4
SCORE_WHITE = 200


@dataclass
class Status:
    """What one look at the board found. `active` None with `score` under `target`: nothing worth taking."""
    score: int
    target: int
    active: challenges.Challenge | None = None
    progress: np.ndarray | None = None      # picture of the active card's bar: it changes when progress is made
    unread: bool = False                    # a challenge is in progress but its text could not be made out
    over: bool = False                      # 'Eventos' no longer lists the Clan Games


def _crop(frame, box):
    h, w = frame.shape[:2]
    return frame[int(box[1] * h):int(box[3] * h), int(box[0] * w):int(box[2] * w)]


def _boxes(frame, low, high, offset=(0, 0)) -> list[tuple[int, int, int, int]]:
    """Bounding boxes (x, y, w, h) of the patches of an HSV colour range."""
    mask = cv2.inRange(cv2.cvtColor(frame, cv2.COLOR_BGR2HSV), low, high)
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((9, 9), np.uint8))
    found = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]
    return [(x + offset[0], y + offset[1], w, h) for x, y, w, h in map(cv2.boundingRect, found)]


def _grid_boxes(frame, low, high):
    h, w = frame.shape[:2]
    return _boxes(_crop(frame, GRID), low, high, (int(GRID[0] * w), int(GRID[1] * h)))


GREEN = ((35, 120, 120), (75, 255, 255))
YELLOW = ((18, 120, 150), (32, 255, 255))
BEIGE = ((0, 0, 200), (60, 45, 255))
RED = (((0, 150, 150), (6, 255, 255)), ((172, 150, 150), (180, 255, 255)))


def cards(frame: np.ndarray) -> list[tuple[int, int]]:
    """Centres of the cards on offer (found by their green points pill), row by row."""
    found = [(x + w // 2, y + h // 2 - 65) for x, y, w, h in _grid_boxes(frame, *GREEN)
             if 110 <= w <= 160 and 25 <= h <= 50]
    return sorted(found, key=lambda c: (round(c[1] / 60), c[0]))


def active_card(frame: np.ndarray) -> tuple[int, int, int, int] | None:
    """The yellow card of the challenge in progress."""
    return next((b for b in _grid_boxes(frame, *YELLOW) if 125 <= b[2] <= 165 and 160 <= b[3] <= 205), None)


def _popup_button(frame: np.ndarray, *ranges) -> tuple[int, int] | None:
    for low, high in ranges:
        for x, y, w, h in _boxes(frame, low, high):
            if 150 <= w <= 220 and 70 <= h <= 120:
                return x + w // 2, y + h // 2
    return None


def popup(frame: np.ndarray) -> tuple[int, int, int, int] | None:
    """The box a tapped card opens. Placed from its big button (green 'Empezar' or red 'Desechar'): the yellow
    frame itself merges with yellow cards next to it."""
    button = _popup_button(frame, GREEN, *RED)
    if button is None:
        return None
    box = button[0] - 277, button[1] - 221, 396, 307
    # a big green button on any other window (a gem offer, the star bonus) is not ours: the popup has a yellow
    # header over a beige box with the description
    for (top, bottom), colour in (((3, 45), YELLOW), ((65, 130), BEIGE)):
        band = frame[max(0, box[1] + top):box[1] + bottom, max(0, box[0] + 20):box[0] + 376]
        if not band.size or cv2.inRange(cv2.cvtColor(band, cv2.COLOR_BGR2HSV), *colour).mean() / 255 < POPUP_SHARE:
            return None
    return box


def start_button(frame: np.ndarray) -> tuple[int, int] | None:
    """'Empezar'. An active challenge has the red 'Desechar' there instead, which is never returned."""
    return _popup_button(frame, GREEN) if popup(frame) else None


def description(frame: np.ndarray, box) -> np.ndarray:
    x, y, w, _ = box
    return frame[max(0, y + 55):y + 150, max(0, x + 15):x + w - 15]


def same_picture(a, b) -> bool:
    """The progress bar looks as it did (the games window draws still, so any new digit or fill shows)."""
    if a is None or b is None or a.shape != b.shape:
        return False
    return float(np.count_nonzero(cv2.absdiff(a, b).max(axis=2) > 60)) / a[:, :, 0].size < 0.01


def parse_score(text: str) -> tuple[int, int] | None:
    found = re.search(r"(\d[\d ]*)\s*/\s*(\d[\d ]*)", text.replace("O", "0").replace("o", "0"))
    if not found:
        return None
    score, target = (int(g.replace(" ", "")) for g in found.groups())
    return (score, target) if score <= target else None


class Board:
    def __init__(self, scr, cfg: Config, log, check, sleep, read_lines=wintext.read_lines):
        self.scr, self.cfg, self.log, self.check, self.sleep = scr, cfg, log, check, sleep
        self.read_lines = read_lines
        self.gone = False

    def _text(self, picture) -> str:
        return " ".join(t for t, _, _ in self.read_lines(picture))

    def _tap(self, x: float, y: float, wait: float = SETTLE_S) -> None:
        self.check()
        self.scr.click(x, y)
        self.sleep(wait)

    def _tap_px(self, point, wait: float = SETTLE_S) -> None:
        h, w = self.scr.grab().shape[:2]
        self._tap(point[0] / w, point[1] / h, wait)

    def _drag(self, path) -> None:
        self.check()
        self.scr.drag(*path[0], *path[1])
        self.sleep(SETTLE_S)

    def is_open(self) -> bool:
        return "ecompensas" in self._text(_crop(self.scr.grab(), TABS)).lower()

    def open(self) -> bool:
        """Village -> calendar -> 'Juegos del Clan' -> 'Abrir'. False: not reached (the event is over, or the
        screen was not the village)."""
        if self.is_open():
            self.close()
        lines = self._events()
        if lines is None:
            return False
        seen = False
        for scroll in range(EVENT_SCROLLS):
            if scroll:
                lines = self.read_lines(self.scr.grab())
                if not any("ventos" in t.lower() for t, _, _ in lines):
                    return False            # it closed: dragging on would move whatever is behind
            title = next((y for t, _, y in lines if "uegos" in t.lower()), None)
            if title is not None:
                seen = True
                button = next(((x, y) for t, x, y in lines
                               if t.strip().lower() == "abrir" and title < y < title + 220), None)
                if button is not None:
                    self._tap_px((button[0] + 25, button[1]), wait=3 * SETTLE_S)
                    return self.is_open()
            self._drag(EVENTS_DRAG)
        self.gone = not seen                # listed but its button unread: not over, only unlucky
        self._tap(*CLOSE_EVENTS)
        return False

    def _events(self) -> list | None:
        """The text of the 'Eventos' window, opened from the toolbar. With two game windows a tap is now and then
        lost or lands on the avatar, which opens the profile: close that and tap again."""
        for _ in range(OPEN_TRIES):
            self._tap(*EVENTS_BUTTON, wait=2 * SETTLE_S)
            lines = self.read_lines(self.scr.grab())
            if any("ventos" in t.lower() for t, _, _ in lines):
                return lines
            if any("mi perfil" in t.lower() for t, _, _ in lines):      # its tab: the red button reads badly
                self._tap(*CLOSE_PROFILE)
        return None

    def close(self) -> None:
        if self.is_open():                  # that corner is the gold bar in the village: it opens the gem shop
            self._tap(*CLOSE_GAMES)

    def score(self) -> tuple[int, int] | None:
        crop = _crop(self.scr.grab(), SCORE)
        # only the white digits: the bar's yellow fill passes under them as the score grows, and the OCR reads nothing
        digits = np.where(crop.min(axis=2) > SCORE_WHITE, 0, 255).astype(np.uint8)
        return parse_score(self._text(cv2.cvtColor(digits, cv2.COLOR_GRAY2BGR)))

    def _read_popup(self, centre):
        """Tap a card and read what it asks. (frame, popup box, text), or None if nothing opened."""
        self._tap_px(centre)
        frame = self.scr.grab()
        box = popup(frame)
        if box is None or not self.is_open():   # only ever inside the games window
            return None
        return frame, box, self._text(description(frame, box))

    def _dismiss(self) -> None:
        self._tap(*NEUTRAL, wait=0.8)

    def offers(self) -> list[tuple[challenges.Challenge, int, int, str]]:
        """(challenge, page, index, text) of every supported card, over the two pages of the board."""
        found = []
        for page in (0, 1):
            if page:
                self._drag(BOARD_DRAG)
            spots = cards(self.scr.grab())
            for index, centre in enumerate(spots):
                if page and centre[1] < max(c[1] for c in spots) - 60:
                    continue                    # the upper row was already read on the first page
                read = self._read_popup(centre)
                if read is None:
                    self._dismiss()             # never tap the next card through a popup that went unseen
                    continue
                challenge = challenges.parse(read[2])
                if challenge is not None:
                    found.append((challenge, page, index, read[2]))
                else:
                    self.log(f"Desafio que no hago: {read[2]}")
                self._dismiss()
        return found

    def accept(self, wanted: challenges.Challenge, page: int, index: int) -> bool:
        """Open the card again and press 'Empezar', only if it still asks the same."""
        if not self.open():
            return False
        if page:
            self._drag(BOARD_DRAG)
        spots = cards(self.scr.grab())
        if index >= len(spots):
            return False
        read = self._read_popup(spots[index])
        if read is None or challenges.parse(read[2]) != wanted:
            return False
        button = start_button(read[0])
        if button is None:
            return False
        self._tap_px(button, wait=2 * SETTLE_S)
        self.log(f"Desafio aceptado: {read[2]}")
        self._dismiss()
        return True

    def _active(self, status: Status) -> bool:
        card = active_card(self.scr.grab())
        if card is None:
            return False
        x, y, w, h = card
        frame = self.scr.grab()
        status.progress = frame[y + h - 50:y + h - 8, x + 8:x + w - 8].copy()
        for _ in range(READ_TRIES):         # the OCR does not read the same card the same way every time
            read = self._read_popup((x + w // 2, y + h // 3))
            if read is None:
                self._dismiss()
                continue
            status.active = challenges.parse(read[2])
            self._dismiss()
            if status.active is not None:
                break
        status.unread = status.active is None
        return True

    def visit(self) -> Status | None:
        """Read the board and, with nothing in progress, accept the easiest supported challenge. None: the board
        could not be opened or read."""
        if not self.open():
            return Status(0, 0, over=True) if self.gone else None
        score = self.score()
        if score is None or score != self.score():      # one misread target could end the run
            self.close()
            return None
        status = Status(*score)
        if status.score >= status.target or self._active(status):
            self.close()
            return status
        ranked = sorted(self.offers(), key=lambda o: challenges.priority(o[0]))
        self.close()
        for challenge, page, index, _ in ranked:
            done = self.accept(challenge, page, index) and self._active(status)     # the game may refuse
            self.close()
            if done:
                status.active, status.unread = status.active or challenge, False
                break
        return status
