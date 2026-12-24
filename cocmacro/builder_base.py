"""Builder Base farming: sail there by boat, attack in a loop, collect the elixir cart and sail back.

Everything is recognised by its image before anything is pressed (live 2026-11-27, frames 1296x729). Nothing here
presses a gem or item button: 'Potenciar ejercito' / 'Potenciar heroes' (bottom left during the countdown) and 'Usar'
(next to 'Editar ejercito') are never aimed at, and no drop point lies on them."""
import contextlib

import cv2
import numpy as np

from cocmacro import ocr
from cocmacro.config import Config

VISIT_ATTACKS = 5        # attacks before sailing back to look at the main village builders
POLL_S = 1.0
SAIL_WAIT_S = 20         # the trip takes 5-8 s
PANEL_TRIES = 2          # presses of Batalla before giving up on the attack panel
PANEL_WAIT_S = 8         # 'Empezar ataque' after Batalla
SEARCH_WAIT_S = 40       # an opponent after Buscar
BATTLE_WAIT_S = 480      # two stages, each with a 60 s countdown and 3 min of fight
PLATEAU_S = 30           # seconds without the damage rising, once everything is dropped, before the battle is ended early
END_DIALOG_WAIT_S = 5
QUIET_POLLS = 2          # polls in a row without waiting cards that make a pause (stage 2 comes after one)
END_BATTLE = (0.059, 0.742)   # 'Terminar batalla', bottom left
ABILITY_S = 20           # how often the hero card is pressed again (its ability)
SELECT_S, DROP_GAP_S, SHOW_S = 0.05, 0.08, 0.35     # after a card, after a drop, before looking at the cards
DROP_TRIES = 4           # drop points tried for one card before moving on to the next
SAIL_TRIES = 4

SEARCH_X = (0.850, 0.182)      # X of 'Empezar ataque'
STAR_OK = (0.500, 0.763)       # 'Vale' of 'Bonus estelar'
CART_COLLECT = (0.735, 0.844)  # 'Recoger'
CART_X = (0.838, 0.100)
CARD_Y = 0.898
# hero first, then troop slots 1-8 (stage 2 adds 7 and 8)
CARD_X = (0.167, 0.241, 0.308, 0.374, 0.440, 0.506, 0.572, 0.638, 0.704)
# Drop points around the village, out by the edge of the field: a drop inside the red zone around the buildings is
# ignored, and the card is then tried on the next point.
DROPS = ((0.154, 0.549), (0.139, 0.453), (0.208, 0.370), (0.231, 0.288), (0.324, 0.219), (0.679, 0.206),
         (0.772, 0.274), (0.810, 0.357), (0.887, 0.453), (0.864, 0.521), (0.810, 0.631), (0.733, 0.670),
         (0.255, 0.658))
# A troop card still to be dropped has a blue body; dropped ones turn green and dead ones grey. The strip is the left
# edge of the body, just above the level badge (live 2026-12-07: waiting >= 0.62, anything else <= 0.05). A strip a
# little further in was covered by the P.E.K.K.A's art: its stage 1 survivor scored 0.38 and was never dropped.
WAITING_HSV_LOW, WAITING_HSV_HIGH = (95, 120, 120), (125, 255, 255)
WAITING_MIN_SHARE = 0.4
CARD_STRIP = (-0.027, -0.021, 0.906, 0.921)    # x offsets from the card centre, y from / to
# The boat is only tapped here: above it lie the resource bars and the gem '+', around it the game's own buttons. Some
# villages draw it low at the bottom left (live 2026-12-20: y 0.88, template 0.80), so that corner reaches down to
# 0.90, clear of the bottom bar's round buttons and starting right of the Batalla button (centre 0.075, edge 0.10).
BOAT_AREA = (0.13, 0.28, 0.90, 0.80)
BOAT_AREA_LOW = (0.14, 0.80, 0.40, 0.90)
BOATS = ("boat", "boat_far", "boat_bb")
# The elixir cart with its elixir bubble, and its body alone at two zooms: the bubble is not always drawn.
CARTS = ("bb_cart", "bb_cart_body", "bb_cart_small")
# Drags that leave the camera at a known place: to the bottom edge of the map (twice), then one step down.
CAMERA_RESET = (((0.70, 0.75), (0.25, 0.15)), ((0.70, 0.75), (0.25, 0.15)), ((0.35, 0.30), (0.25, 0.75)))
# Where a pan starts (scenery: a drag that starts on a building can open it) and ends, to uncover the boat / the cart.
PAN_MAIN = ((0.88, 0.68), (0.95, 0.35))
PAN_BB = ((0.15, 0.35), (0.15, 0.55))


def in_builder_base(scr) -> bool:
    """Any screen of the Builder Base the bot knows."""
    return any(scr.has(n) for n in ("bb_home", "bb_search", "bb_attacker", "bb_cart_window"))


def _result_button(scr):
    """'Volver' of a Builder Base result. The main village's looks the same, so the 'Atacante' banner, which only
    the Builder Base draws, must be there too."""
    return scr.find("bb_back") if scr.has("bb_attacker") else None


def _wait(scr, names, seconds: float, check, sleep) -> bool:
    """True once any of `names` (one template or several) is on screen."""
    names = (names,) if isinstance(names, str) else names
    for _ in range(max(1, int(seconds / POLL_S))):
        check()
        if any(scr.has(n) for n in names):
            return True
        sleep(POLL_S)
    return False


def _boat(scr):
    """Where the boat can be tapped, if it can. It is drawn smaller in the main village (the camera goes farther out)."""
    for name in BOATS:
        at = scr.find(name)
        if at is not None and any(a[0] <= at[0] <= a[2] and a[1] <= at[1] <= a[3] for a in (BOAT_AREA, BOAT_AREA_LOW)):
            return at
    return None


def _reset_camera(scr, check, sleep) -> None:
    """Drags add up from visit to visit until the boat and the cart are off screen (live: the Builder Base map goes
    on upwards into its second area)."""
    check()
    scr.zoom_out()
    for start, end in CAMERA_RESET:
        check()
        scr.drag(*start, *end)
    sleep(1.5)


def _cart(scr):
    return next((at for at in map(scr.find, CARTS) if at is not None), None)


def _sail(scr, arrive: str, pan, log, check, sleep) -> bool:
    """Tap the boat and wait for the other village (`arrive` is the template that proves it)."""
    if arrive == "battle" and not scr.has("battle"):
        _reset_camera(scr, check, sleep)
    for _ in range(SAIL_TRIES):
        check()
        if scr.has(arrive):
            return True
        scr.zoom_out()
        boat = _boat(scr)
        if boat is None:
            check()
            scr.drag(*pan[0], *pan[1])
            sleep(POLL_S)
            boat = _boat(scr)
        if boat is not None:
            check()
            scr.click(*boat)
            if _wait(scr, arrive, SAIL_WAIT_S, check, sleep):
                return True
    log("No consigo usar el barco")
    return False


def _close_popups(scr, check, sleep) -> None:
    for name, at in (("bb_star_ok", STAR_OK), ("bb_cart_window", CART_X), ("bb_search", SEARCH_X)):
        if scr.has(name):
            check()
            scr.click(*at)
            sleep(2 * POLL_S)


def settle(scr, check, sleep) -> bool | None:
    """Get out of whatever Builder Base screen is up (a battle, its result, a popup) and stay over there. None if the
    game is not in the Builder Base."""
    if not in_builder_base(scr):
        return None
    if scr.has("bb_attacker") and not scr.has("bb_back"):
        _wait(scr, "bb_back", BATTLE_WAIT_S, check, sleep)       # let the battle end by itself
    back = _result_button(scr)
    if back is not None:
        check()
        scr.click(*back)
        sleep(5 * POLL_S)
    _close_popups(scr, check, sleep)
    return True


def leave(scr, log, check, sleep) -> bool | None:
    """If the game is in the Builder Base (the main village routines must never run there), get out of whatever
    screen it is on and sail home. None if it was not there, True once home, False if it is still there."""
    if not in_builder_base(scr):
        return None
    log("Estoy en la aldea pequena: vuelvo a la principal")
    settle(scr, check, sleep)
    return _sail(scr, "battle", PAN_BB, log, check, sleep)


def waiting_cards(frame: np.ndarray) -> list[int]:
    """Troop slots (1-8) whose card says its troop has not been dropped yet."""
    h, w = frame.shape[:2]
    x0, x1, y0, y1 = CARD_STRIP
    waiting = []
    for slot, x in enumerate(CARD_X[1:], start=1):
        strip = frame[int(y0 * h):int(y1 * h), int((x + x0) * w):int((x + x1) * w)]
        blue = cv2.inRange(cv2.cvtColor(strip, cv2.COLOR_BGR2HSV), WAITING_HSV_LOW, WAITING_HSV_HIGH)
        if blue.mean() / 255 >= WAITING_MIN_SHARE:
            waiting.append(slot)
    return waiting


def _fighting(scr) -> bool:
    return scr.has("bb_attacker") and not scr.has("bb_back")


def _deploy(scr, slots: list[int], turn: int, check, sleep) -> int:
    """Drop the hero and every waiting troop in one burst, spread around the village, then look once and try the cards
    still waiting on further points. The burst keeps the input channel, like the main village's: taking turns with
    another account tap by tap costs a window switch each (live: seconds per troop). Cards are selected by their key
    (Q, 1-8) when the screen can press keys. `turn` is where the ring of points goes on from; returns the new one."""
    if not _fighting(scr):
        return turn
    held = getattr(scr, "held", contextlib.nullcontext)
    tap = getattr(scr, "tap", None) or scr.click
    press = getattr(scr, "press", None)
    pending = [0, *slots]                    # 0 is the hero: dropped, or its ability if it is already out
    for _try in range(DROP_TRIES):
        with held() as got:
            if got is False:
                return turn
            for slot in pending:
                check()
                if press is not None:
                    selected = press("q" if slot == 0 else str(slot))
                else:
                    selected = scr.click(CARD_X[slot], CARD_Y)
                if selected is False:        # a press that waited for the other account: look again first
                    return turn
                sleep(SELECT_S)
                turn += 5                    # five points on: neighbours in the list are neighbours on the field
                if tap(*DROPS[turn % len(DROPS)]) is False:
                    return turn
                sleep(DROP_GAP_S)
        sleep(SHOW_S)                        # the cards take a moment to redraw
        if not _fighting(scr):
            return turn
        waiting = waiting_cards(scr.grab())
        pending = [s for s in pending if s in waiting]      # the hero is never pressed twice (that is its ability)
        if not pending:
            break
    return turn


def attack(scr, cfg: Config, log, check, sleep) -> bool:
    """One attack from the Builder Base village and back to it."""
    _close_popups(scr, check, sleep)     # a star bonus or cart window left over would swallow the press
    for _try in range(PANEL_TRIES):      # a press right after the last result is sometimes lost: press again
        if scr.has("bb_search"):         # the panel came up late: never press Batalla over it
            break
        if not _wait(scr, "bb_home", PANEL_WAIT_S, check, sleep):
            log("No veo la aldea pequena para empezar el ataque")
            return False
        check()
        scr.click(*cfg.buttons["battle"])
        if _wait(scr, "bb_search", PANEL_WAIT_S, check, sleep):
            break
    else:
        log("No se abre el menu de ataque de la aldea pequena")
        return False
    search = scr.find("bb_search")
    if search is None:
        return False
    check()
    scr.click(*search)
    if not _wait(scr, "bb_attacker", SEARCH_WAIT_S, check, sleep):
        log("No aparece rival en la aldea pequena")
        return False
    sleep(2 * POLL_S)
    check()
    scr.zoom_out()                       # like the main village: the drop points are only fixed with the camera all the way out
    sleep(POLL_S)
    turn, since_ability, last_damage, still_s = 0, 0.0, None, 0.0
    deployed, quiet, empty_polls = False, False, 0
    for _ in range(int(BATTLE_WAIT_S / POLL_S)):
        check()
        back = _result_button(scr)
        if back is not None:
            check()
            scr.click(*back)
            if not _wait(scr, ("bb_home", "bb_star_ok"), SAIL_WAIT_S, check, sleep):
                return False
            sleep(3 * POLL_S)            # the star bonus window comes up a moment after the village
            _close_popups(scr, check, sleep)
            return True
        frame = scr.grab()
        slots = waiting_cards(frame) if _fighting(scr) else []
        if slots:                        # at the start, in stage 2, and for drops that did not take
            if deployed and quiet:       # new cards after a pause: stage 2, a new base with the camera back in
                check()
                scr.zoom_out()           # so the drop points are only fixed once it is all the way out again
                sleep(POLL_S)
                quiet = False
            turn = _deploy(scr, slots, turn, check, sleep)
            deployed, empty_polls, since_ability, still_s = True, 0, 0.0, 0.0
        else:
            empty_polls = empty_polls + 1 if deployed else 0
            quiet = quiet or empty_polls >= QUIET_POLLS      # one blue-card misread does not make a pause
            if since_ability >= ABILITY_S and _fighting(scr):
                check()
                scr.click(CARD_X[0], CARD_Y)
                since_ability = 0.0
        if not slots and "damage" in cfg.regions and _fighting(scr):
            damage = ocr.read_number(frame, cfg.regions["damage"])
            if damage is not None and 0 < damage != 100 and damage == last_damage:   # 100: stage 1 won, stage 2 is coming
                still_s += POLL_S
            else:
                last_damage, still_s = damage, 0.0
            if still_s >= PLATEAU_S:     # nothing is being destroyed any more: the rest of the timer only costs time
                log(f"Termino la batalla de la aldea pequena ({damage} %)")
                check()
                scr.click(*END_BATTLE)
                still_s = 0.0
                if _wait(scr, "bb_end_title", END_DIALOG_WAIT_S, check, sleep):      # '¿seguro que quieres terminar?'
                    for _try in range(3):
                        ok = scr.find("bb_end_ok")
                        if ok is not None:
                            check()
                            scr.click(*ok)
                            break
                        sleep(POLL_S)
        sleep(POLL_S)
        since_ability += POLL_S
    log("La batalla de la aldea pequena no termina")
    return False


def _collect_cart(scr, log, check, sleep) -> None:
    _reset_camera(scr, check, sleep)
    cart = _cart(scr)
    if cart is None:
        check()
        scr.drag(*PAN_BB[0], *PAN_BB[1])
        sleep(POLL_S)
        cart = _cart(scr)
    if cart is None or cart[0] > 0.80:              # not seen, or under the resource bars
        return
    check()
    scr.click(*cart)
    if not _wait(scr, "bb_cart_window", PANEL_WAIT_S, check, sleep):
        return
    check()
    scr.click(*CART_COLLECT)
    sleep(2 * POLL_S)
    _close_popups(scr, check, sleep)     # only a window still there: its X sits by the elixir bar and the gem '+'
    log("Carro de elixir revisado")


def attack_once(scr, cfg: Config, log, check, sleep) -> bool:
    """Sail over, one attack whatever the storages say (a Clan Games challenge wants the battle), and sail home."""
    if not _sail(scr, "bb_home", PAN_MAIN, log, check, sleep):
        return False
    _close_popups(scr, check, sleep)
    done = attack(scr, cfg, log, check, sleep)
    return leave(scr, log, check, sleep) is not False and done


def farm(scr, cfg: Config, gold_full, log, check, sleep, spend=None, stay=False) -> str:
    """One visit: from the main village to the Builder Base, up to VISIT_ATTACKS attacks, the cart, and back.
    'full' (the Builder Base gold storage is full: no reason to come again), 'ok' (more to farm later) or 'failed'.
    `gold_full()` reads the storage bar of whatever village is on screen. `spend()`, if given, spends on upgrades (the caller
    decides what: surplus builders, walls for a full storage), before the attacks and again before the cart.
    `stay` (only the night village is farmed): batch after batch until the gold is full or an attack fails, and the
    game is left over there. A failure after some good attacks is 'ok', so that it does not add up with the next
    visit's."""
    if not _sail(scr, "bb_home", PAN_MAIN, log, check, sleep):
        return "failed"
    log("En la aldea pequena")
    result, attacks = "ok", 0
    _close_popups(scr, check, sleep)
    if spend is not None and scr.has("bb_home"):
        spend()
    while True:
        for _ in range(VISIT_ATTACKS):
            check()
            if sum(gold_full() is True for _ in range(3)) >= 2:
                log("Oro de la aldea pequena lleno")
                result = "full"
                break
            if not attack(scr, cfg, log, check, sleep):
                result = "failed"
                break
            attacks += 1
            log(f"Ataque {attacks} en la aldea pequena completado")
        if not scr.has("bb_home"):
            if not stay:
                leave(scr, log, check, sleep)
            break
        if spend is not None and result != "failed":
            spend()
            if result == "full":
                sleep(2 * POLL_S)               # the bar redraws a moment after the spending
                if sum(gold_full() is True for _ in range(3)) < 2:
                    result = "ok"               # the walls took the gold: there is room to farm again
        _collect_cart(scr, log, check, sleep)
        if stay:
            if result == "ok":
                continue
            break
        if not _sail(scr, "battle", PAN_BB, log, check, sleep):
            return "failed"
        break
    return "ok" if stay and attacks and result == "failed" else result
