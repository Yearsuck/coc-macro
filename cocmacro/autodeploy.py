"""Deploy whatever army is loaded, with the keyboard shortcuts of the troop bar instead of a recording.

The troops go in all around the village, just outside the red line when it can be seen (redline.py), and a few seconds later the spells are cast from that ring towards the
centre, where those troops are walking.
"""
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
             if not (0.65 < p[1] and 0.35 < p[0] < 0.65))        # nothing between the two bottom corners: buttons
CENTRE = (0.5, 0.45)
BURST = 10                   # drops between two looks at the card
MAX_BURSTS = 10
SINGLE_TRIES = 6             # points tried for a hero or siege machine before giving up
MAX_CASTS = 15               # taps for one spell card
SELECT_S, TAP_S, SHOW_S = 0.03, 0.0, 0.08
STEP = 7                     # ring points between one drop and the next: neighbours in time are far apart on the field
SPELL_DELAY_S = 5            # the troops have to walk in before a spell is of use to them
CAST_GAP_S = 0.15
ORDER = ("troop", "siege", "hero")


class Screen(Protocol):
    def grab(self): ...
    def press(self, key: str) -> bool: ...
    def tap(self, x: float, y: float) -> bool: ...      # a short click: live, 15 ms presses were all taken


def spell_spot(turn: int, ring=RING) -> tuple[float, float]:
    """Where cast number `turn` goes: round the ring, a half and three quarters of the way in."""
    x, y = ring[turn * STEP % len(ring)]
    depth = 0.5 if turn % 3 < 2 else 0.75
    return x + (CENTRE[0] - x) * depth, y + (CENTRE[1] - y) * depth


def deploy(scr: Screen, log: Callable[[str], None], check: Callable[[], None], sleep: Callable[[float], None],
           in_battle: Callable[[], bool]) -> bool:
    """False if no card could be read (nothing was touched). check() raises to stop."""
    frame = scr.grab()
    bar = armybar.cards(frame)
    if not bar:
        log("No consigo leer la barra de tropas")
        return False
    log("Despliegue automatico: " + " ".join(c.key.upper() for c in bar))
    ring = redline.drop_points(frame, EDGE)       # read now: dropping the first troop starts the battle
    log(f"Linea roja: {'vista' if ring else 'no se ve, uso el borde del mapa'}")
    ring = ring or RING
    turn = 0

    def select(key: str) -> None:
        if not scr.press(key):               # the other account held the input: try once more
            scr.press(key)
        sleep(SELECT_S)

    def drop() -> None:
        nonlocal turn
        check()
        scr.tap(*ring[turn * STEP % len(ring)])
        turn += 1
        sleep(TAP_S)

    for card in sorted((c for c in bar if c.kind in ORDER), key=lambda c: (ORDER.index(c.kind), c.right)):
        check()
        if not in_battle():
            return True
        select(card.key)
        if card.kind == "troop":
            for _ in range(MAX_BURSTS):
                for _ in range(BURST):
                    drop()
                sleep(SHOW_S)
                if armybar.spent(scr.grab(), card) or not in_battle():
                    break
                select(card.key)             # a lost key press would leave the taps on another card
            else:
                log(f"La tropa {card.key} no se gasta del todo")
        else:
            # the key is pressed once only: a second press fires the hero's ability
            for _ in range(SINGLE_TRIES):
                drop()
                sleep(SHOW_S * 3)
                if armybar.on_field(scr.grab(), card) or not in_battle():
                    break
            else:
                log(f"No he podido soltar la carta {card.key.upper()}")

    spells = [c for c in bar if c.kind == "spell"]
    if not spells:
        return True
    for _ in range(round(SPELL_DELAY_S / 0.5)):
        check()
        sleep(0.5)
    cast = 0
    for card in spells:
        if not in_battle():
            return True
        select(card.key)
        for _ in range(MAX_CASTS):
            check()
            scr.tap(*spell_spot(cast, ring))
            cast += 1
            sleep(CAST_GAP_S)
            if armybar.spent(scr.grab(), card) or not in_battle():
                break
    return True
