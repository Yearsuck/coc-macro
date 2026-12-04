"""Deploy whatever army is loaded, with the keyboard shortcuts of the troop bar instead of a recording.

The troops go in all around the village, just outside the red line when it can be seen (redline.py), and a few seconds later the spells are cast from that ring towards the
centre, where those troops are walking.
"""
import contextlib
import math
from typing import Callable, Protocol

from cocmacro import armybar, redline
from cocmacro.recorder import AUTO as NAME

# The edge of the field zoomed all the way out, clockwise from the left corner; the top and the bottom reach higher
# and lower than the Builder Base points.
EDGE = ((0.139, 0.453), (0.208, 0.370), (0.270, 0.270), (0.350, 0.190), (0.430, 0.130), (0.570, 0.130),
        (0.680, 0.200), (0.772, 0.274), (0.840, 0.380), (0.887, 0.453), (0.840, 0.560), (0.770, 0.650),
        (0.690, 0.700), (0.300, 0.700), (0.230, 0.630), (0.154, 0.549))
RING = tuple(p for i, a in enumerate(EDGE) for p in (a, ((a[0] + EDGE[(i + 1) % len(EDGE)][0]) / 2,
                                                           (a[1] + EDGE[(i + 1) % len(EDGE)][1]) / 2))
             if not redline.over_buttons(*p))
CENTRE = (0.5, 0.45)
BURST = 10                   # drops between two looks at the card
MAX_BURSTS = 10
SINGLE_TRIES = 6             # points tried for a hero or siege machine before giving up
READ_TRIES = 3               # looks at the bar before giving up on it
LINE_BURSTS = 3              # bursts (tries, for a single unit) by the red line before also using the map edge
MAX_CASTS = 15               # taps for one spell card
SELECT_S, TAP_S, SHOW_S = 0.03, 0.0, 0.08
STEP = 7                     # about this many ring points between one drop and the next: neighbours in time are far apart on the field
SPELL_DELAY_S = 5            # the troops have to walk in before a spell is of use to them
CAST_GAP_S = 0.15
ORDER = ("troop", "siege", "hero")


class Screen(Protocol):
    def grab(self): ...
    def press(self, key: str) -> bool: ...
    def tap(self, x: float, y: float) -> bool: ...      # a short click: live, 15 ms presses were all taken


def ring_point(turn: int, ring) -> tuple[float, float]:
    """Point number `turn`, jumping across the ring. The jump shares no divisor with the ring's length, so every
    point is used before any repeats (the red line gives rings of any length)."""
    step = STEP
    while math.gcd(step, len(ring)) > 1:
        step += 1
    return ring[turn * step % len(ring)]


def spell_spot(turn: int, ring=RING) -> tuple[float, float]:
    """Where cast number `turn` goes: round the ring, a half and three quarters of the way in."""
    x, y = ring_point(turn, ring)
    depth = 0.5 if turn % 3 < 2 else 0.75
    return x + (CENTRE[0] - x) * depth, y + (CENTRE[1] - y) * depth


class _Over(Exception):
    """The battle ended in the middle of the deployment: nothing more may be tapped."""


def deploy(scr: Screen, log: Callable[[str], None], check: Callable[[], None], sleep: Callable[[float], None],
           in_battle: Callable[[], bool]) -> bool:
    """False if there is no battle with a readable bar (nothing was touched). check() raises to stop."""
    # a burst of taps keeps the input channel: taking turns with another account tap by tap costs a window switch each
    held = getattr(scr, "held", contextlib.nullcontext)
    for _ in range(READ_TRIES):                   # one failed capture is a black frame: look again
        frame = scr.grab()
        bar = armybar.cards(frame)
        if armybar.plausible(bar) and in_battle():
            break
        check()
        sleep(0.5)
    else:
        log("No consigo leer la barra de tropas")
        return False
    log("Despliegue automatico: " + " ".join(c.key.upper() for c in bar))
    ring = redline.drop_points(frame, EDGE)       # read now: dropping the first troop starts the battle
    log(f"Linea roja: {'vista' if ring else 'no se ve, uso el borde del mapa'}")
    ring = ring or RING
    turn, cast = 0, 0

    def still_on() -> None:
        check()
        if not in_battle():
            raise _Over

    def tap(point) -> None:
        check()
        if scr.tap(*point) is False:        # dropped after waiting for the other account: the screen may be another
            still_on()

    def drop(attempt: int) -> None:
        nonlocal turn
        # the line can be misread, and everything beside it is then refused: the edge of the map never is
        tap(ring_point(turn, ring if attempt < LINE_BURSTS else RING))
        turn += 1
        sleep(TAP_S)

    def select(key: str) -> bool:
        """False if the key could not be delivered: tapping then would use whatever card was selected before."""
        for _ in range(2):
            if scr.press(key):
                sleep(SELECT_S)
                return True
            still_on()
        log(f"No he podido elegir la carta {key.upper()}")
        return False

    try:
        for card in sorted((c for c in bar if c.kind in ORDER), key=lambda c: (ORDER.index(c.kind), c.right)):
            still_on()
            if not select(card.key):
                continue
            if card.kind == "troop":
                for burst in range(MAX_BURSTS):
                    with held() as got:
                        if got is False:                  # F8 while waiting for the other account
                            check()
                            return True
                        still_on()                        # the wait may have been long: is the battle still there?
                        if not select(card.key):          # another account may have had the channel in between
                            break
                        for _ in range(BURST):
                            drop(burst)
                    sleep(SHOW_S)
                    still_on()
                    if armybar.spent(scr.grab(), card):
                        break
                else:
                    log(f"La tropa {card.key} no se gasta del todo")
            else:
                # the key is pressed once only: a second press fires the hero's ability
                for attempt in range(SINGLE_TRIES):
                    drop(attempt)
                    sleep(SHOW_S * 3)
                    still_on()
                    if armybar.on_field(scr.grab(), card):
                        break
                else:
                    log(f"No he podido soltar la carta {card.key.upper()}")

        spells = [c for c in bar if c.kind == "spell"]
        if spells:
            for _ in range(round(SPELL_DELAY_S / 0.5)):
                check()
                sleep(0.5)
        for card in spells:
            still_on()
            if not select(card.key):
                continue
            for _ in range(MAX_CASTS):
                tap(spell_spot(cast, ring))
                cast += 1
                sleep(CAST_GAP_S)
                still_on()
                if armybar.spent(scr.grab(), card):
                    break
    except _Over:
        pass
    return True
