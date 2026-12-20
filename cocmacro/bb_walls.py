"""Builder Base walls. Like the main village the cheapest wall level is picked from the Construir list and a wall is
selected by tapping its row; the differences are what the night village does (live 2026-12-06):

- The filter popup has two resources (gold, elixir) and a 'Tipo' grid; a 'Tipo' filter hides the walls, so all of them
  must be off. They are told apart by colour: a selected button is yellow.
- Walls cost gold up to some level and gold or elixir above it: the bar has a gold button and, from then on, an
  elixir one beside it.
- 'Anadir muro' of the multi-wall bar only reaches walls next to the selected one, and a press with none falls
  through to the village, so walls are upgraded one at a time (they take no builder time: the counter does not move).
- A single wall opens its own window, 'Mejorar al nivel N', with the cost on a green button.
"""
from __future__ import annotations

import cv2
import numpy as np

from cocmacro import upgrades, vision
from cocmacro.config import Config

# Centres of the popup's buttons (relative to the window, measured on the 1296x729 Spanish game).
POPUP_BUTTONS = {
    "gold": (0.4755, 0.205), "elixir": (0.592, 0.205),
    "army": (0.475, 0.333), "defense": (0.592, 0.333), "hero": (0.709, 0.333),
    "resource": (0.475, 0.414), "new": (0.592, 0.414), "permanent": (0.709, 0.414),
    "cost_max": (0.475, 0.540), "cost_min": (0.592, 0.540),
}
TYPE_BUTTONS = ("army", "defense", "hero", "resource", "new", "permanent")
RESOURCES = ("gold", "elixir")
POPUP_AREA = (0.42, 0.18, 0.78, 0.58)      # the brown body of the popup
POPUP_MIN_BROWN = 0.5                      # measured: open 0.76, anything else <= 0.24
SELECTED_MIN = 0.5                         # measured: selected 0.83-1.0, not selected 0.0
BUTTON_HALF_W = (40, 62)                   # the sides of a button, clear of its icon or text (pixels at 1296 wide)
BUTTON_HALF_H = 9
POPUP_TRIES = 3
MENU_TRIES = 3
BB_SCROLLS = 2                             # list drags to find a wall row: with no type filter the walls lead the list
MAX_PASSES = 10                            # walls are upgraded one by one and cost no builder time: keep going while payable
BAR_DELAY_S = 1.3                          # after pressing Mejorar: the window takes a moment to open
MAX_ADDS = 60                              # presses of '+10' / '+1' in one batch
MAX_REMOVES = 12                           # '-1' presses to get under the budget after a '+10'
TAG_TOL = 0.02                             # the price tag sits this close to where the button's layout puts it
SETTLE_S = 1.2                             # after a popup press: the popup and the list are still animating
FILTER_STEPS = 10                          # clicks to bring the popup to the wanted state
BUILDER_ROW = ("bb_wall_row_name", "wall_row_name")      # the word is drawn in two looks depending on the row
WINDOW = "bb_wall_window"


GREEN_BUTTON_AREA = (0.30, 0.70, 0.70, 0.90)     # where the window's cost button is (x0, y0, x1, y1)
GREEN_HSV_LOW, GREEN_HSV_HIGH = (35, 150, 150), (85, 255, 255)
GREEN_MIN_SIZE = (0.08, 0.05)                    # the button's least width and height, as shares of the window
ICON_SHARE = 0.15                                # the right third of the button must show the resource's icon
ICON_HSV = {"gold": ((18, 120, 180), (35, 255, 255)), "elixir": ((125, 80, 120), (165, 255, 255))}


def cost_button(frame: np.ndarray, resource: str, area: tuple[float, float, float, float] = GREEN_BUTTON_AREA,
                min_share: float = ICON_SHARE) -> tuple[float, float] | None:
    """Centre of the green cost button of a single wall's 'Mejorar al nivel N' window, only if the icon on it is
    `resource`'s: a button that costs gems (or anything else) is never a target. `area` and `min_share` let the main
    village's 'Mejorar tu Muro' window, whose button sits lower right and is wider, use the same reading."""
    h, w = frame.shape[:2]
    x0, y0, x1, y1 = (int(v) for v in (area[0] * w, area[1] * h, area[2] * w, area[3] * h))
    hsv = cv2.cvtColor(frame[y0:y1, x0:x1], cv2.COLOR_BGR2HSV)
    mask = ((hsv[..., 0] >= GREEN_HSV_LOW[0]) & (hsv[..., 0] <= GREEN_HSV_HIGH[0]) & (hsv[..., 1] >= GREEN_HSV_LOW[1])
            & (hsv[..., 2] >= GREEN_HSV_LOW[2])).astype(np.uint8)
    count, _labels, stats, _centres = cv2.connectedComponentsWithStats(mask)
    if count < 2:
        return None
    i = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
    x, y, bw, bh, _area = (int(v) for v in stats[i])
    if bw < GREEN_MIN_SIZE[0] * w or bh < GREEN_MIN_SIZE[1] * h:
        return None
    icon = cv2.cvtColor(frame[y0 + y:y0 + y + bh, x0 + x + int(bw * 0.7):x0 + x + bw], cv2.COLOR_BGR2HSV)
    low, high = ICON_HSV[resource]
    share = float(((icon >= np.array(low)) & (icon <= np.array(high))).all(axis=2).mean())
    if share < min_share:
        return None
    return (x0 + x + bw / 2) / w, (y0 + y + bh / 2) / h


def popup_open(frame: np.ndarray) -> bool:
    h, w = frame.shape[:2]
    x0, y0, x1, y1 = POPUP_AREA
    hsv = cv2.cvtColor(frame[int(y0 * h):int(y1 * h), int(x0 * w):int(x1 * w)], cv2.COLOR_BGR2HSV)
    brown = (hsv[..., 0] >= 8) & (hsv[..., 0] <= 22) & (hsv[..., 1] >= 70) & (hsv[..., 2] >= 60) & (hsv[..., 2] <= 200)
    return float(brown.mean()) >= POPUP_MIN_BROWN


def selected_buttons(frame: np.ndarray) -> set[str]:
    """The popup buttons drawn selected (yellow). Read on the sides of each button: the gold button's icon is yellow
    whether or not it is selected."""
    h, w = frame.shape[:2]
    scale = w / 1296
    lo, hi = (int(v * scale) for v in BUTTON_HALF_W)
    half_h = max(2, int(BUTTON_HALF_H * scale))
    found = set()
    for name, (cx, cy) in POPUP_BUTTONS.items():
        x, y = int(cx * w), int(cy * h)
        sides = np.hstack([frame[y - half_h:y + half_h, x - hi:x - lo], frame[y - half_h:y + half_h, x + lo:x + hi]])
        if sides.size == 0:
            continue
        hsv = cv2.cvtColor(sides, cv2.COLOR_BGR2HSV)
        yellow = (hsv[..., 0] >= 12) & (hsv[..., 0] <= 35) & (hsv[..., 1] >= 120) & (hsv[..., 2] >= 200)
        if float(yellow.mean()) >= SELECTED_MIN:
            found.add(name)
    return found


def wanted_state(selected: set[str], resource: str | None) -> str | None:
    """The next button to press to reach 'no type, cheapest first, only `resource`', or None when it is reached."""
    for name in TYPE_BUTTONS:
        if name in selected:
            return name
    if "cost_min" not in selected:
        return "cost_min"
    for other in RESOURCES:
        if other != resource and other in selected:
            return other
    if resource is not None and resource not in selected:
        return resource
    return None


def _set_filters(scr, cfg: Config, resource: str | None, log, check, sleep) -> bool:
    """On the open Construir menu: no type filter, 'Coste min.' and only `resource`: the walls lead the list. The
    game closes the popup after some presses, so it is looked at again before every click. The popup is left closed."""
    for _ in range(FILTER_STEPS):
        check()
        frame = scr.grab()
        if not popup_open(frame):
            for _try in range(POPUP_TRIES):          # a press right after another one is sometimes lost
                check()
                scr.click(*cfg.buttons["filter"])
                for _look in range(5):               # it takes a moment to draw
                    sleep(0.5)
                    frame = scr.grab()
                    if popup_open(frame):
                        break
                if popup_open(frame):
                    break
            else:
                log("No se abre el filtro de la lista (aldea pequena)")
                return False
        press = wanted_state(selected_buttons(frame), resource)
        if press is None:
            scr.click(*cfg.buttons["filter"])           # leave it closed
            sleep(SETTLE_S)                             # the list still moves, and a press now can be lost
            return True
        scr.click(*POPUP_BUTTONS[press])
        sleep(SETTLE_S)
    log("Los filtros de la lista no se dejan poner (aldea pequena)")
    return False


def _close_menu(scr, cfg: Config, check, sleep) -> None:
    """Close the Construir menu, pressing again while its X is still there (a press right after another is lost
    now and then, and a menu left open hides the wall bar)."""
    for _ in range(MENU_TRIES):
        if not upgrades._menu_opened(scr, sleep, tries=2):
            return
        upgrades._close_menu(scr, cfg, check, sleep)
        sleep(0.4)


def free_builders(scr, cfg: Config) -> int | None:
    """Free builders read on the village counter ('free/total'); None if it cannot be read."""
    return upgrades._free(scr.grab(), cfg, "free_builders")


def _rows(scr) -> list:
    return upgrades._rows_of(scr, BUILDER_ROW)


def _open_list(scr, cfg: Config, resource: str | None, log, check, sleep, trust: bool = False) -> bool:
    """Open the Construir menu on the builders tab with no type filter, 'Coste min.' and only `resource` (None: no
    resource filter). True leaves the menu OPEN. False: it would not open or the filters would not set, and the menu
    is closed again."""
    for _try in range(MENU_TRIES):                      # a press right after another one is sometimes lost
        check()
        scr.click(*cfg.buttons["build"])
        sleep(upgrades.CLICK_DELAY + 0.6)
        if upgrades._menu_opened(scr, sleep, tries=3):
            break
    else:
        log("El menu Construir no se abrio: no pulso nada")
        return False
    check()
    scr.click(*cfg.buttons["tab_builders"])            # the game remembers the last tab, which may be the lab's
    sleep(upgrades.CLICK_DELAY + 0.4)
    if trust:                            # the game keeps its filters between openings: the walls may be on top already
        for _look in range(4):
            if _rows(scr):
                return True
            sleep(0.5)
    if not _set_filters(scr, cfg, resource, log, check, sleep):
        _close_menu(scr, cfg, check, sleep)
        return False
    return True


def _select_cheapest_wall(scr, cfg: Config, resource: str, log, check, sleep, trust: bool = False) -> str:
    """'selected' (wall bar on screen, menu closed), 'none' (no wall row for `resource`), 'broke' (the cheapest wall
    is not payable: nothing selected), 'failed' (menu or filters
    would not work: nothing was tapped) or 'lost' (a row was tapped and no wall bar showed). Menu left closed."""
    opened = True                           # a stop inside _open_list must still leave the menu closed
    try:
        if not _open_list(scr, cfg, resource, log, check, sleep, trust):
            opened = False
            return "failed"
        row = upgrades._find_wall_row(scr, check, sleep, BUILDER_ROW, BB_SCROLLS)
        if row is None:
            return "none"
        for _look in range(3):          # the list may still be settling after the filters: tap where it stood still
            sleep(0.6)
            again = upgrades._find_wall_row(scr, check, sleep, BUILDER_ROW, BB_SCROLLS)
            if again is not None and abs(again[1] - row[1]) < 0.01:
                break
            row = again or row
        if vision.cost_is_red(scr.grab(), (0.86, row[1] + 0.005, 0.995, row[1] + 0.055)):
            log(f"No hay {resource} para el muro mas barato (aldea pequena)")
            return "broke"                  # nothing to select, no camera move: the finally closes the menu
        check()
        scr.click(*row)
        sleep(upgrades.CLICK_DELAY + 0.4)
        _close_menu(scr, cfg, check, sleep)
        opened = False
        bar_row = cfg.buttons["wall_more"][1]
        for look in range(upgrades.WALL_BAR_LOOKS):
            bar = scr.find("wall_panel")
            if bar is not None and abs(bar[1] - bar_row) <= upgrades.WALL_BAR_Y_TOL:
                return "selected"
            if look + 1 < upgrades.WALL_BAR_LOOKS:
                sleep(0.3)
        log("No aparece la barra del muro tras elegirlo en la lista (aldea pequena)")
        return "lost"
    finally:
        if opened:
            _close_menu(scr, cfg, check, sleep)


def _press_single(scr, cfg: Config, target: tuple[float, float], resource: str, log, check, sleep) -> str:
    """Press the Mejorar button of a single wall and confirm its window ('Mejorar al nivel N', cost on a green
    button). Never confirms unless the window and the resource's icon on the button are seen."""
    check()
    scr.click(*target)
    sleep(BAR_DELAY_S + 0.6)
    if upgrades._dismiss_no_builder(scr, cfg, log, check, sleep):
        return "abort"
    button = cost_button(scr.grab(), resource) if scr.has(WINDOW) else None
    if button is None:
        log(f"No aparece la ventana de mejora del muro ({resource}, aldea pequena)")
        upgrades._reset_view(scr, cfg, check, sleep)
        return "nothing"
    check()
    scr.click(*button)
    sleep(upgrades.CLICK_DELAY + 0.8)
    if upgrades._dismiss_no_builder(scr, cfg, log, check, sleep):
        return "abort"
    upgrades._reset_view(scr, cfg, check, sleep)
    return "started"


def _read_bar(scr, cfg: Config, sleep, tries: int = 3):
    """(gold button x, 'Eliminar muro' x) of the multi-wall bar as drawn now, or None. Both are found by image: the
    bar is centred, so its buttons move when '+10' comes or goes."""
    row = cfg.regions["wall_cost_gold"]
    for look in range(tries):                       # the bar flickers while it re-centres: look again before losing it
        coin = upgrades._bar_button(scr, upgrades.WALL_COINS, (row[1] + row[3]) / 2, sleep)
        take = upgrades._bar_button(scr, upgrades.WALL_TAKE_ONE, cfg.buttons["wall_remove"][1], sleep)
        if coin is not None and take is not None:
            return coin[0] - upgrades.COIN_DX, take[0]
        if look + 1 < tries:
            sleep(0.5)
    return None


def _press_batch(scr, cfg: Config, target: tuple[float, float], resource: str, log, check, sleep) -> str:
    """Press the Mejorar of the multi-wall bar and confirm the exact 'Mejorar muros' dialog. 'started', 'nothing'
    or 'abort' (no free builder)."""
    check()
    scr.click(*target)
    sleep(BAR_DELAY_S + 0.6)
    if upgrades._dismiss_no_builder(scr, cfg, log, check, sleep):
        return "abort"
    pos = scr.find("confirm_upgrade") if scr.has("walls_dialog") else None
    if pos is None:
        log(f"No aparece el dialogo de mejora de muros ({resource}, aldea pequena)")
        upgrades._reset_view(scr, cfg, check, sleep)
        return "nothing"
    check()
    scr.click(*pos)
    sleep(upgrades.CLICK_DELAY + 0.8)
    if upgrades._dismiss_no_builder(scr, cfg, log, check, sleep):
        return "abort"
    upgrades._reset_view(scr, cfg, check, sleep)
    return "started"


def _batch(scr, cfg: Config, resource: str, log, check, sleep) -> str:
    """With a wall selected (single bar): open the multi-wall bar, add walls ('+10' first, then '+1') until the price
    of `resource` turns red or stops growing, take one off if it is red, and confirm. 'started', 'nothing' (the view
    is reset) or 'abort' (no free builder)."""
    pitch, y = upgrades.WALL_BAR_PITCH, cfg.buttons["wall_more"][1]
    shift = upgrades._wall_bar_shift(scr, cfg, sleep)
    check()
    scr.click(cfg.buttons["wall_more"][0] + shift, y)
    sleep(BAR_DELAY_S)
    bar = _read_bar(scr, cfg, sleep)
    if bar is None:
        log("No reconozco la barra de varios muros (aldea pequena)")
        upgrades._reset_view(scr, cfg, check, sleep)
        return "nothing"
    gold_x, _take = bar
    res_x = gold_x + (pitch if resource == "elixir" else 0)
    if resource == "elixir":
        drop = upgrades._bar_button(scr, upgrades.WALL_DROPS, cfg.regions["wall_cost_gold"][1] + 0.015, sleep)
        if drop is None or abs(drop[0] - upgrades.COIN_DX - res_x) > TAG_TOL:
            log("Este muro no se mejora con elixir (aldea pequena)")
            upgrades._reset_view(scr, cfg, check, sleep)
            return "nothing"
    def price_at(res_x: float) -> tuple[float, float, float, float]:
        """The price crop over the button of `resource`: the bar re-centres when '+10' comes or goes."""
        x0, y0, x1, y1 = cfg.regions["wall_cost_gold"]
        dx = res_x - cfg.buttons["wall_up_gold"][0]
        return (x0 + dx + 0.008, y0, x1 + dx - 0.008, y1)

    price = price_at(res_x)
    if vision.cost_is_red(scr.grab(), price):          # not even one wall: do not add and take away for nothing
        log(f"No hay {resource} ni para un muro (aldea pequena)")
        upgrades._reset_view(scr, cfg, check, sleep)
        return "broke"
    before, unchanged, ten_ok = vision.region_crop(scr.grab(), price), 0, True
    for _ in range(MAX_ADDS):
        bar = _read_bar(scr, cfg, sleep)
        if bar is None:
            log("Pierdo la barra de varios muros (aldea pequena)")
            upgrades._reset_view(scr, cfg, check, sleep)
            return "nothing"
        gold_x, take_x = bar
        res_x = gold_x + (pitch if resource == "elixir" else 0)
        price = price_at(res_x)
        has_ten = ten_ok and round((gold_x - take_x) / pitch) - 1 >= 2
        check()
        scr.click(gold_x - pitch * (2 if has_ten else 1), y)
        sleep(upgrades.CLICK_DELAY + 0.3)
        after = _read_bar(scr, cfg, sleep, tries=1)    # the bar may have re-centred with this press
        if after is not None:
            price = price_at(after[0] + (pitch if resource == "elixir" else 0))
        frame = scr.grab()
        if vision.cost_is_red(frame, price):
            break
        now = vision.region_crop(frame, price)
        still = now is not None and before is not None and not vision.region_changed(before, now)
        unchanged, before = (unchanged + 1 if still else 0), now
        if unchanged >= upgrades.CAP_UNCHANGED:
            if has_ten and ten_ok:
                unchanged, ten_ok = 0, False       # '+10' cannot grow any more: one at a time from here
                continue
            break
    for _ in range(MAX_REMOVES):                   # take walls off until the price is payable
        bar = _read_bar(scr, cfg, sleep)
        if bar is None:
            upgrades._reset_view(scr, cfg, check, sleep)
            return "nothing"
        price = price_at(bar[0] + (pitch if resource == "elixir" else 0))
        if not vision.cost_is_red(scr.grab(), price):
            break
        check()
        scr.click(bar[1], y)
        sleep(upgrades.CLICK_DELAY + 0.3)
    else:
        log(f"El precio de {resource} sigue rojo (aldea pequena)")
        upgrades._reset_view(scr, cfg, check, sleep)
        return "nothing"
    bar = _read_bar(scr, cfg, sleep)
    if bar is None:
        upgrades._reset_view(scr, cfg, check, sleep)
        return "nothing"
    res_x = bar[0] + (pitch if resource == "elixir" else 0)
    if vision.cost_is_red(scr.grab(), price_at(res_x)):
        log(f"El precio de {resource} esta en rojo (aldea pequena)")
        upgrades._reset_view(scr, cfg, check, sleep)
        return "nothing"
    item = vision.item_button_span(scr.grab())
    if item is not None and item[0] - upgrades.ITEM_MARGIN <= res_x <= item[1] + upgrades.ITEM_MARGIN:
        log(f"El clic de {resource} caeria sobre el boton de mejorar con objeto: no pulso nada")
        upgrades._reset_view(scr, cfg, check, sleep)
        return "nothing"
    return _press_batch(scr, cfg, (res_x, cfg.buttons["wall_up_gold"][1]), resource, log, check, sleep)


def _upgrade_single(scr, cfg: Config, resource: str, log, check, sleep) -> str:
    """With ONE wall selected (its own bar, menu closed): press the Mejorar of `resource` and confirm. The game only
    lets 'Anadir muro' pick walls next to the selected one, so a scattered wall cannot always be batched (live
    2026-12-06: the press fell through to the village). Only pressed with the price tag seen at the button and not
    red. 'started', 'nothing' or 'abort' (no free builder)."""
    shift = upgrades._wall_bar_shift(scr, cfg, sleep)
    pitch = upgrades.WALL_BAR_PITCH
    gold_x = cfg.buttons["wall_more"][0] + shift + pitch
    target_x = gold_x if resource == "gold" else gold_x + pitch
    row = cfg.regions["wall_cost_gold"]
    tag_y = (row[1] + row[3]) / 2
    coin = upgrades._bar_button(scr, upgrades.WALL_COINS, tag_y, sleep)
    ok = coin is not None and abs(coin[0] - (gold_x + upgrades.COIN_DX)) <= TAG_TOL
    if ok and resource == "elixir":
        drop = upgrades._bar_button(scr, upgrades.WALL_DROPS, tag_y, sleep)
        ok = drop is not None and abs(drop[0] - (target_x + upgrades.COIN_DX)) <= TAG_TOL
    if not ok:
        log(f"No veo el precio de {resource} en el boton de mejorar: no pulso nada (aldea pequena)")
        upgrades._reset_view(scr, cfg, check, sleep)
        return "nothing"
    dx = target_x - cfg.buttons["wall_up_gold"][0]
    price = (row[0] + dx, row[1], row[2] + dx, row[3])
    if vision.cost_is_red(scr.grab(), price):
        log(f"No hay {resource} para ese muro (aldea pequena)")
        upgrades._reset_view(scr, cfg, check, sleep)
        return "nothing"
    item = vision.item_button_span(scr.grab())
    if item is not None and item[0] - upgrades.ITEM_MARGIN <= target_x <= item[1] + upgrades.ITEM_MARGIN:
        log(f"El clic de {resource} caeria sobre el boton de mejorar con objeto: no pulso nada")
        upgrades._reset_view(scr, cfg, check, sleep)
        return "nothing"
    return _press_single(scr, cfg, (target_x, cfg.buttons["wall_up_gold"][1]), resource, log, check, sleep)


def _close_window_and_menu(scr, cfg: Config, check, sleep) -> None:
    """Leave an upgrade window still open (refused or not confirmed) by its X, then the Construir menu."""
    if scr.has("upgrade_window") or scr.has(WINDOW):
        check()
        scr.click(*cfg.buttons["upgrade_window_close"])
        sleep(upgrades.CLICK_DELAY + 0.4)
    _close_menu(scr, cfg, check, sleep)


def upgrade_surplus(scr, cfg: Config, log, check, sleep) -> bool:
    """With more than one free builder, start the cheapest non-wall upgrade the list offers, leaving one builder (like
    the main village's surplus). True if an upgrade was confirmed. Only called with the Builder Base on screen."""
    free = free_builders(scr, cfg)
    if free is None or free < 2:
        return False
    try:
        if not _open_list(scr, cfg, None, log, check, sleep):
            return False
        row = vision.first_upgrade_row(scr.grab())
        if row is None:
            sleep(0.8)
            row = vision.first_upgrade_row(scr.grab())
        row = upgrades._allowed_row(scr, row, sleep) if row is not None else None
        if row is None:
            log("No hay mejoras que hacer en la aldea pequena")
            return False
        if vision.cost_is_red(scr.grab(), (0.86, row[1] + 0.005, 0.995, row[1] + 0.055)):
            log("La mejora mas barata de la aldea pequena no se puede pagar")
            return False
        check()
        scr.click(*row)
        sleep(upgrades.CLICK_DELAY + 0.8)
        if upgrades._dismiss_no_builder(scr, cfg, log, check, sleep):
            return False
        frame = scr.grab()
        button = cost_button(frame, "gold") or cost_button(frame, "elixir")
        if button is None:
            log("No aparece la ventana de mejora de la aldea pequena")
            return False
        check()
        scr.click(*button)
        sleep(upgrades.CLICK_DELAY + 0.8)
        if upgrades._dismiss_no_builder(scr, cfg, log, check, sleep):
            return False
        log("Mejora puesta en la aldea pequena")
        return True
    finally:
        _close_window_and_menu(scr, cfg, check, sleep)


def upgrade_walls(scr, cfg: Config, log, check, sleep) -> bool:
    """Upgrade as many walls as are payable, gold first and then elixir. True if at least
    one batch started. Only called with the Builder Base on screen."""
    started = False
    if scr.has("menu_close_x"):
        upgrades._close_menu(scr, cfg, check, sleep)
    for resource in RESOURCES:
        for _pass in range(MAX_PASSES):
            # no builder count is read here: walls were seen to take no builder time, and a refusal for lack of one
            # comes as the 'no hay constructores' notice, which stops the routine ('abort')
            chosen = _select_cheapest_wall(scr, cfg, resource, log, check, sleep, trust=_pass > 0)
            if chosen == "lost":                  # another building was selected: start the selection again
                upgrades._reset_view(scr, cfg, check, sleep)
                continue
            if chosen != "selected":
                break
            outcome = _batch(scr, cfg, resource, log, check, sleep)
            if outcome == "broke":                # this resource cannot pay even one wall: the next one
                break
            if outcome == "nothing":              # no batch possible (lone wall, bar not read): this wall alone
                if _select_cheapest_wall(scr, cfg, resource, log, check, sleep) != "selected":
                    break
                outcome = _upgrade_single(scr, cfg, resource, log, check, sleep)
            if outcome == "abort":
                upgrades._reset_view(scr, cfg, check, sleep)      # no builder: leave no bar or selection behind
                return started
            if outcome != "started":
                break
            started = True
            log(f"Muro(s) mejorado(s) con {resource} en la aldea pequena")
            sleep(1.0)
    upgrades._reset_view(scr, cfg, check, sleep)
    return started
