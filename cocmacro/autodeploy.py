"""Deploy whatever army is loaded, with the keyboard shortcuts of the troop bar instead of a recording."""
from typing import Callable, Protocol

from cocmacro import armybar
from cocmacro.builder_base import DROPS
from cocmacro.recorder import AUTO as NAME

BURST = 6                    # drops between two looks at the card
MAX_BURSTS = 15              # 90 taps: more than any troop slot holds
SINGLE_TRIES = 6             # points tried for a hero or siege machine before giving up
SELECT_S, TAP_S, SHOW_S = 0.1, 0.03, 0.4
ORDER = ("troop", "siege", "hero")      # spells are not cast: where they go depends on the village


class Screen(Protocol):
    def grab(self): ...
    def press(self, key: str) -> bool: ...
    def click(self, x: float, y: float) -> bool: ...


def deploy(scr: Screen, log: Callable[[str], None], check: Callable[[], None], sleep: Callable[[float], None],
           in_battle: Callable[[], bool]) -> bool:
    """False if no card could be read (nothing was touched). check() raises to stop."""
    bar = armybar.cards(scr.grab())
    if not bar:
        log("No consigo leer la barra de tropas")
        return False
    log("Despliegue automatico: " + " ".join(c.key.upper() for c in bar if c.kind in ORDER))
    turn = 0

    def drop() -> None:
        nonlocal turn
        check()
        scr.click(*DROPS[turn % len(DROPS)])
        turn += 1
        sleep(TAP_S)

    for card in sorted((c for c in bar if c.kind in ORDER), key=lambda c: (ORDER.index(c.kind), c.right)):
        check()
        if not in_battle():
            return True
        if not scr.press(card.key):          # the other account held the input: try once more
            scr.press(card.key)
        sleep(SELECT_S)
        if card.kind == "troop":
            for _ in range(MAX_BURSTS):
                for _ in range(BURST):
                    drop()
                sleep(SHOW_S)
                if armybar.spent(scr.grab(), card) or not in_battle():
                    break
                scr.press(card.key)          # a lost key press would leave the taps on another card
            else:
                log(f"La tropa {card.key} no se gasta del todo")
        else:
            # the key is pressed once only: a second press fires the hero's ability
            for _ in range(SINGLE_TRIES):
                drop()
                sleep(SHOW_S)
                if armybar.on_field(scr.grab(), card) or not in_battle():
                    break
            else:
                log(f"No he podido soltar la carta {card.key.upper()}")
    return True
