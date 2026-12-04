"""Deploy whatever army is loaded, with the keyboard shortcuts of the troop bar instead of a recording.

Everything goes in along one side of the village, and a few seconds later the spells are cast between that side
and the centre, where those troops are fighting.
"""
from typing import Callable, Protocol

from cocmacro import armybar
from cocmacro.builder_base import DROPS
from cocmacro.recorder import AUTO as NAME

SIDE_FROM, SIDE_TO = (0.14, 0.50), (0.36, 0.20)     # the upper left edge of the field, zoomed all the way out
SIDE = tuple((SIDE_FROM[0] + (SIDE_TO[0] - SIDE_FROM[0]) * i / 8, SIDE_FROM[1] + (SIDE_TO[1] - SIDE_FROM[1]) * i / 8)
             for i in range(9))
CENTRE = (0.5, 0.45)
BURST = 10                   # drops between two looks at the card
SIDE_BURSTS = 3              # bursts on the chosen side before also trying all around (that side may be refused)
MAX_BURSTS = 10
SINGLE_TRIES = 6             # points tried for a hero or siege machine before giving up
MAX_CASTS = 15               # taps for one spell card
SELECT_S, TAP_S, SHOW_S = 0.05, 0.01, 0.25
SPELL_DELAY_S = 5            # the troops have to walk in before a spell is of use to them
CAST_GAP_S = 0.15
ORDER = ("troop", "siege", "hero")


class Screen(Protocol):
    def grab(self): ...
    def press(self, key: str) -> bool: ...
    def tap(self, x: float, y: float) -> bool: ...      # a short click: live, 15 ms presses were all taken


def spell_spot(turn: int) -> tuple[float, float]:
    """Where cast number `turn` goes: spread along the side, half and three quarters of the way in."""
    x, y = SIDE[(2 + turn * 3) % len(SIDE)]
    depth = 0.5 if turn % 3 < 2 else 0.75
    return x + (CENTRE[0] - x) * depth, y + (CENTRE[1] - y) * depth


def deploy(scr: Screen, log: Callable[[str], None], check: Callable[[], None], sleep: Callable[[float], None],
           in_battle: Callable[[], bool]) -> bool:
    """False if no card could be read (nothing was touched). check() raises to stop."""
    bar = armybar.cards(scr.grab())
    if not bar:
        log("No consigo leer la barra de tropas")
        return False
    log("Despliegue automatico: " + " ".join(c.key.upper() for c in bar))
    turn = 0

    def select(key: str) -> None:
        if not scr.press(key):               # the other account held the input: try once more
            scr.press(key)
        sleep(SELECT_S)

    def drop(points) -> None:
        nonlocal turn
        check()
        scr.tap(*points[turn % len(points)])
        turn += 1
        sleep(TAP_S)

    for card in sorted((c for c in bar if c.kind in ORDER), key=lambda c: (ORDER.index(c.kind), c.right)):
        check()
        if not in_battle():
            return True
        select(card.key)
        if card.kind == "troop":
            for burst in range(MAX_BURSTS):
                for _ in range(BURST):
                    drop(SIDE if burst < SIDE_BURSTS else DROPS)
                sleep(SHOW_S)
                if armybar.spent(scr.grab(), card) or not in_battle():
                    break
                select(card.key)             # a lost key press would leave the taps on another card
            else:
                log(f"La tropa {card.key} no se gasta del todo")
        else:
            # the key is pressed once only: a second press fires the hero's ability
            for attempt in range(SINGLE_TRIES):
                drop(SIDE if attempt < SINGLE_TRIES // 2 else DROPS)
                sleep(SHOW_S)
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
            scr.tap(*spell_spot(cast))
            cast += 1
            sleep(CAST_GAP_S)
            if armybar.spent(scr.grab(), card) or not in_battle():
                break
    return True
