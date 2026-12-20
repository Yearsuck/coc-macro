"""Tests for cocmacro.upgrades — wall and building upgrade routines."""
from pathlib import Path

import cv2
import pytest

from cocmacro import defaults, templates, upgrades, vision
from cocmacro.config import Config
from cocmacro.upgrades import (
    COIN_DX,
    WALL_BAR_PITCH,
    WALL_TAKE_ONE,
    _bar_button,
    MAX_ADDS,
    _price_region,
    _select_filter,
    free_slots,
    upgrade_busy,
    upgrade_walls,
)


class _Abort(Exception):
    pass


ROW = (0.87, 0.20)


_REAL_SELECT = upgrades._select_cheapest_wall


@pytest.fixture(autouse=True)
def _menu_path_fails(monkeypatch):
    """Most wall tests describe the old, colour-based selection: the Construir list path says 'failed' so that one
    runs. Tests of the list path ask for `real_select`."""
    monkeypatch.setattr(upgrades, "_select_cheapest_wall", lambda *_a: "failed")


@pytest.fixture
def real_select(monkeypatch):
    monkeypatch.setattr(upgrades, "_select_cheapest_wall", _REAL_SELECT)


@pytest.fixture(autouse=True)
def _first_row_on_screen(monkeypatch):
    """The fake screens have no pixels: say where the first row of the list is, unless a test says otherwise."""
    monkeypatch.setattr(vision, "first_upgrade_row", lambda _frame: ROW)


# ── helpers ──────────────────────────────────────────────────────────


def _cfg():
    """Build a Config with all button/region names used by the upgrade routines."""
    cfg = Config()
    cfg.buttons.update({
        "wall_spot": (0.5, 0.5),
        "wall_more": (0.6, 0.6),
        "wall_add1": (0.55, 0.65),
        "wall_remove": (0.55, 0.75),
        "wall_up_gold": (0.4, 0.8),
        "wall_up_elixir": (0.7, 0.8),
        "build": (0.9, 0.9),
        "build_close": (0.95, 0.05),
        "filter": (0.85, 0.1),
    })
    cfg.regions.update({
        "wall_cost_gold": (0.3, 0.7, 0.5, 0.75),
        "wall_cost_elixir": (0.6, 0.7, 0.8, 0.75),
        "free_builders": (0.1, 0.0, 0.2, 0.05),
        "free_researchers": (0.2, 0.0, 0.3, 0.05),
    })
    return cfg


class FakeScreen:
    """Fake Screen recording clicks and providing configurable template results."""

    def __init__(self, has_templates=None, find_templates=None, find_all_templates=None):
        self.clicks: list[tuple[float, float]] = []
        self.click_names: list[str] = []
        self._has = has_templates or {}
        self._find = find_templates or {}
        self._find_all = find_all_templates or {}
        self._frame = object()  # sentinel
        self._menu_open = False
        self.filter_without_menu = False        # the filter button of a closed menu is the gold bar: the gem shop

    def grab(self):
        return self._frame

    def click(self, x: float, y: float) -> None:
        self.clicks.append((x, y))
        # Record a human-readable name for common positions
        self.click_names.append(self._name_for(x, y))
        if self.click_names[-1] == "filter" and not self._menu_open:
            self.filter_without_menu = True
        if self.click_names[-1] == "build":
            self._menu_open = True
        elif self.click_names[-1] == "build_close":
            self._menu_open = False

    def has(self, template: str) -> bool:
        if template == "menu_close_x" and template not in self._has:
            return self._menu_open                  # the Construir menu opens and closes like the real one
        if template == "battle" and template not in self._has:
            return True                             # the village (Batalla button) is on screen
        v = self._has.get(template, False)
        if callable(v):
            return v()
        return v

    def find(self, template: str) -> tuple[float, float] | None:
        if template == "wall_coin" and template not in self._find:
            # the multi-wall bar of a screen that does not say otherwise is drawn where it was calibrated
            cfg = _cfg()
            price = cfg.regions["wall_cost_gold"]
            return cfg.buttons["wall_up_gold"][0] + COIN_DX, (price[1] + price[3]) / 2
        if template == "wall_take_one" and template not in self._find:
            return _cfg().buttons["wall_remove"]
        if template == "wall_drop" and template not in self._find:
            coin = self.find("wall_coin")                       # the elixir button is right of the gold one
            return coin and (coin[0] + WALL_BAR_PITCH, coin[1])
        v = self._find.get(template)
        if callable(v):
            return v()
        return v

    def find_all(self, template: str) -> list[tuple[float, float]]:
        v = self._find_all.get(template, [])
        return v() if callable(v) else v

    def _name_for(self, x: float, y: float) -> str:
        cfg = _busy_cfg()
        for name, pos in cfg.buttons.items():
            if abs(pos[0] - x) < 0.001 and abs(pos[1] - y) < 0.001:
                return name
        return f"({x:.3f},{y:.3f})"


def _nop_sleep(_s):
    pass


def _inside(region, configured) -> bool:
    """The price is read on a strip inside its configured region (narrowed at both sides)."""
    return region[1] == configured[1] and configured[0] <= region[0] and region[2] <= configured[2]


# ── upgrade_walls tests ─────────────────────────────────────────────


def test_walls_normal_upgrade_both_resources(monkeypatch):
    """Cost turns red after 3 add1 clicks for each resource -> upgrade both."""
    cfg = _cfg()
    counters = {"gold": 0, "elixir": 0}

    def cost_tracker(_frame, region):
        for res in ("gold", "elixir"):
            if _inside(region, cfg.regions[f"wall_cost_{res}"]):
                counters[res] += 1
                # Calls: 1=after add1#1, 2=after add1#2, 3=after add1#3 -> True here
                # 4=after remove -> False (affordable again)
                if counters[res] <= 2:
                    return False
                if counters[res] == 3:
                    return True  # triggers the remove
                return False  # after remove, affordable again
        return False

    monkeypatch.setattr(vision, "cost_is_red", cost_tracker)

    scr = FakeScreen(
        has_templates={"wall_panel": True, "gem_cost": False, "confirm_upgrade": True, "walls_dialog": True},
        find_templates={"confirm_upgrade": (0.5, 0.9)},
    )

    result = upgrade_walls(scr, cfg, lambda s: None, lambda: None, _nop_sleep)

    assert result is True
    # For each resource: wall_spot, wall_more, add1 x3, remove, up_<res>
    # Gold clicks
    names = scr.click_names
    assert names[0] == "wall_spot"
    assert names[1] == "wall_more"
    assert names[2:5] == ["wall_add1"] * 3
    assert names[5] == "wall_remove"
    assert names[6] == "wall_up_gold"
    # confirm click at (0.5, 0.9)
    assert names[7] == "(0.500,0.900)"
    # the view is reset (Construir opened and closed) before the next resource
    assert names[8:10] == ["build", "build_close"]
    # Elixir clicks
    assert names[10] == "wall_spot"
    assert names[11] == "wall_more"
    assert names[12:15] == ["wall_add1"] * 3
    assert names[15] == "wall_remove"
    assert names[16] == "wall_up_elixir"


def _single_bar_screen(drop=True):
    """A wall with no neighbour: 'Mejorar mas' opens nothing, the single-wall bar stays (the coin, no take-one) and
    pressing Mejorar opens the wall's own window, which covers the bar."""
    find = {"wall_take_one": None}
    if not drop:
        find["wall_drop"] = None
    scr = FakeScreen(has_templates={"gem_cost": False, "walls_dialog": False}, find_templates=find)

    def bar_visible() -> bool:                      # a Mejorar press covers the bar until the next wall is selected
        names = scr.click_names
        last_up = max((i for i, n in enumerate(names) if n.startswith("wall_up")), default=-1)
        last_spot = max((i for i, n in enumerate(names) if n == "wall_spot"), default=-1)
        return last_spot > last_up

    scr._has["wall_panel"] = bar_visible
    scr._has["wall_single_title"] = lambda: not bar_visible() and any(n.startswith("wall_up") for n in scr.click_names)
    return scr


def _confirm_button(monkeypatch, at=(0.70, 0.87)):
    """Replaces the green-button reading; the calls it gets are recorded."""
    from cocmacro import bb_walls
    calls = []

    def fake(_frame, resource, *args):
        calls.append((resource, args))
        return at

    monkeypatch.setattr(bb_walls, "cost_button", fake)
    return calls


def test_walls_lone_wall_is_upgraded_with_its_own_bar_and_window(monkeypatch):
    """No multi-wall bar after 'Mejorar mas': press the single bar's own Mejorar button, add and remove nothing, and
    confirm the wall's own window by its green button read with the single-wall area and icon share."""
    monkeypatch.setattr(vision, "cost_is_red", lambda _frame, _region: False)
    calls = _confirm_button(monkeypatch)
    scr = _single_bar_screen()
    logs: list[str] = []

    result = upgrade_walls(scr, _cfg(), logs.append, lambda: None, _nop_sleep)

    assert result is True
    names = scr.click_names
    assert "wall_add1" not in names and "wall_remove" not in names
    assert names[:4] == ["wall_spot", "wall_more", "wall_up_gold", "(0.700,0.870)"]
    assert "wall_up_elixir" in names
    assert calls and all(args == (upgrades.SINGLE_WALL_BUTTON_AREA, upgrades.SINGLE_WALL_ICON_SHARE) for _r, args in calls)
    assert not any("No reconozco" in m for m in logs)


def test_walls_lone_wall_elixir_needs_the_drop_beside_the_coin(monkeypatch):
    """A gold-only wall draws no elixir button: its calibrated place may hold something else (a gem button)."""
    monkeypatch.setattr(vision, "cost_is_red", lambda _frame, _region: False)
    _confirm_button(monkeypatch)
    scr = _single_bar_screen(drop=False)

    upgrade_walls(scr, _cfg(), lambda s: None, lambda: None, _nop_sleep)

    assert "wall_up_gold" in scr.click_names
    assert "wall_up_elixir" not in scr.click_names


def test_walls_lone_wall_with_a_bar_off_its_calibrated_place_presses_nothing(monkeypatch):
    """The coin says the bar is not where the shift put it: the buttons are not where they were calibrated."""
    monkeypatch.setattr(vision, "cost_is_red", lambda _frame, _region: False)
    _confirm_button(monkeypatch)
    scr = _single_bar_screen()
    cfg = _cfg()
    price = cfg.regions["wall_cost_gold"]
    scr._find["wall_coin"] = (cfg.buttons["wall_up_gold"][0] + COIN_DX + 0.05, (price[1] + price[3]) / 2)
    logs: list[str] = []

    result = upgrade_walls(scr, cfg, logs.append, lambda: None, _nop_sleep)

    assert result is False
    assert not any(n.startswith("wall_up") for n in scr.click_names)
    assert any("No reconozco" in m for m in logs)


def test_walls_lone_wall_too_expensive_presses_nothing(monkeypatch):
    monkeypatch.setattr(vision, "cost_is_red", lambda _frame, _region: True)
    _confirm_button(monkeypatch)
    scr = _single_bar_screen()

    result = upgrade_walls(scr, _cfg(), lambda s: None, lambda: None, _nop_sleep)

    assert result is False
    assert not any(n.startswith("wall_up") for n in scr.click_names)


def test_walls_lone_wall_window_without_the_resource_icon_is_not_confirmed(monkeypatch):
    monkeypatch.setattr(vision, "cost_is_red", lambda _frame, _region: False)
    _confirm_button(monkeypatch, at=None)
    scr = _single_bar_screen()
    logs: list[str] = []

    result = upgrade_walls(scr, _cfg(), logs.append, lambda: None, _nop_sleep)

    assert result is False
    assert "(0.700,0.870)" not in scr.click_names
    assert any("No aparece el dialogo de mejora de muros" in m for m in logs)


def test_walls_lone_wall_confirm_needs_the_title_of_its_window(monkeypatch):
    """Any other popup with a green gold or elixir button must not be pressed: the window's title has to be seen."""
    monkeypatch.setattr(vision, "cost_is_red", lambda _frame, _region: False)
    calls = _confirm_button(monkeypatch)
    scr = _single_bar_screen()
    scr._has["wall_single_title"] = False

    upgrade_walls(scr, _cfg(), lambda s: None, lambda: None, _nop_sleep)

    assert calls == [] and "(0.700,0.870)" not in scr.click_names


def test_the_title_template_of_the_single_wall_window_is_shipped():
    assert (defaults.DIR / "wall_single_title.png").is_file()


def test_the_title_template_is_found_where_it_is_drawn_and_not_on_a_plain_frame():
    """The shipped crop goes through the real matcher: pasted into a frame it passes the cut, a plain frame does not."""
    import numpy as np
    tpl = cv2.imread(str(defaults.DIR / "wall_single_title.png"))
    frame = np.full((729, 1296, 3), (60, 80, 100), dtype=np.uint8)
    frame[30:30 + tpl.shape[0], 540:540 + tpl.shape[1]] = tpl
    assert templates.match(frame, "wall_single_title", defaults.DIR)
    assert not templates.match(np.full((729, 1296, 3), (60, 80, 100), dtype=np.uint8), "wall_single_title", defaults.DIR)


def test_walls_lone_wall_confirm_is_not_read_while_the_multi_wall_dialog_is_up(monkeypatch):
    """With the multi-wall dialog on screen the green button is that dialog's, not a lone wall's window."""
    monkeypatch.setattr(vision, "cost_is_red", lambda _frame, _region: False)
    calls = _confirm_button(monkeypatch)
    scr = _single_bar_screen()
    scr._has["walls_dialog"] = True

    upgrade_walls(scr, _cfg(), lambda s: None, lambda: None, _nop_sleep)

    assert calls == [] and "(0.700,0.870)" not in scr.click_names


def test_walls_panel_absent_returns_false(monkeypatch):
    """Wall panel absent -> no add/remove/upgrade clicks, returns False."""
    monkeypatch.setattr(vision, "cost_is_red", lambda _f, _r: False)

    scr = FakeScreen(
        has_templates={"wall_panel": False},
    )

    result = upgrade_walls(scr, _cfg(), lambda s: None, lambda: None, _nop_sleep)

    assert result is False
    # Only the selection attempts (spot + two shifted retries); no wall_more, no add/remove/up
    names = scr.click_names
    assert names[0] == "wall_spot" and names[1:3] != ["wall_spot"] * 2 and len(names) == 5
    assert names[3:] == ["build", "build_close"]      # the view is reset even when nothing was upgraded
    assert not any(n in names for n in ("wall_more", "wall_add1", "wall_remove", "wall_up_gold"))


def test_walls_cost_never_red_no_upgrade(monkeypatch):
    """Cost never turns red -> at most MAX_ADDS add1 clicks, then no upgrade."""
    monkeypatch.setattr(vision, "cost_is_red", lambda _f, _r: False)

    scr = FakeScreen(
        has_templates={"wall_panel": True, "gem_cost": False},
    )
    logs = []

    result = upgrade_walls(scr, _cfg(), logs.append, lambda: None, _nop_sleep)

    assert result is False
    names = scr.click_names
    # For gold: wall_spot, wall_more, add1 * MAX_ADDS (cost never red -> exhausts loop)
    assert names[0] == "wall_spot"
    assert names[1] == "wall_more"
    assert names[2:2 + MAX_ADDS] == ["wall_add1"] * MAX_ADDS
    # No wall_up_gold
    assert "wall_up_gold" not in names
    assert "wall_up_elixir" not in names


def test_walls_check_raises_stops_immediately(monkeypatch):
    """check() raising an exception propagates and stops everything."""
    monkeypatch.setattr(vision, "cost_is_red", lambda _f, _r: False)

    scr = FakeScreen(has_templates={"wall_panel": True})

    call_count = {"n": 0}

    def check():
        call_count["n"] += 1
        if call_count["n"] >= 2:
            raise _Abort("stopped")

    with pytest.raises(_Abort):
        upgrade_walls(scr, _cfg(), lambda s: None, check, _nop_sleep)

    # Only one click before check raised on the second call
    assert len(scr.clicks) == 1


# ── upgrade_cheapest_permanent tests ─────────────────────────────────


def test_free_slots(monkeypatch):
    """free_slots returns builder and researcher counts from vision."""
    cfg = _cfg()

    def fake_free_count(_frame, region):
        if region == cfg.regions["free_builders"]:
            return 3
        if region == cfg.regions["free_researchers"]:
            return 1
        return None

    monkeypatch.setattr(vision, "free_count", fake_free_count)

    scr = FakeScreen()
    result = free_slots(scr, cfg)
    assert result == {"builders": 3, "researchers": 1}


def test_free_slots_none(monkeypatch):
    """free_slots returns None when vision cannot read."""
    monkeypatch.setattr(vision, "free_count", lambda _f, _r: None)

    scr = FakeScreen()
    result = free_slots(scr, _cfg())
    assert result == {"builders": None, "researchers": None}


def test_walls_zoom_out_first_when_the_screen_can_do_it(monkeypatch):
    monkeypatch.setattr(vision, "cost_is_red", lambda _f, _r: False)
    scr = FakeScreen(has_templates={"wall_panel": False})
    calls = []
    scr.zoom_out = lambda: calls.append("zoom")
    upgrade_walls(scr, _cfg(), lambda s: None, lambda: None, _nop_sleep)
    assert calls == ["zoom"] and scr.click_names[0] == "wall_spot"


def test_walls_end_by_opening_and_closing_construir(monkeypatch):
    monkeypatch.setattr(vision, "cost_is_red", lambda _f, _r: True)
    scr = FakeScreen(has_templates={"wall_panel": True})
    upgrade_walls(scr, _cfg(), lambda s: None, lambda: None, _nop_sleep)
    assert scr.click_names[-2:] == ["build", "build_close"]


# -- busy mode: Construir menu, one pass over the tabs that have a free slot ----------------------

class MenuScreen(FakeScreen):
    """Menu with a scripted free count per tab; remembers which tab is open."""

    def __init__(self, free, **kw):
        super().__init__(**kw)
        self.free = free


def _busy_cfg():
    cfg = _cfg()
    cfg.buttons.update({"tab_builders": (0.76, 0.93), "tab_researchers": (0.83, 0.93), "tab_pets": (0.97, 0.93),
                        "upgrade_confirm": (0.70, 0.85), "upgrade_window_close": (0.88, 0.07), "dialog_close": (0.67, 0.33),
                        "goblin_close": (0.83, 0.26)})
    cfg.regions.update({"tab_count_builders": (0.74, 0.95, 0.79, 0.98), "tab_count_researchers": (0.81, 0.95, 0.86, 0.98),
                        "tab_count_pets": (0.95, 0.95, 0.99, 0.98), "upgrade_cost": (0.66, 0.84, 0.72, 0.90)})
    return cfg


def _busy_screen(**has):
    base = {"menu_close_x": True, "filter_permanent_on": True, "filter_cost_min_on": True, "upgrade_window": True}
    base.update(has)
    return FakeScreen(has_templates=base, find_templates={"filtered_header": (0.87, 0.46),
                                                          "assigned_header": (0.87, 0.14)})


def _free(monkeypatch, builders=0, researchers=0, pets=0, red=False):
    cfg = _busy_cfg()
    reads = {cfg.regions["tab_count_builders"]: builders, cfg.regions["tab_count_researchers"]: researchers,
             cfg.regions["tab_count_pets"]: pets}
    monkeypatch.setattr(vision, "free_count", lambda _f, region: reads[region])
    monkeypatch.setattr(vision, "cost_is_red", lambda _f, _r: red)
    return cfg


def test_busy_nothing_free_only_looks_and_closes(monkeypatch):
    cfg = _free(monkeypatch)
    scr = _busy_screen()
    assert upgrade_busy(scr, cfg, lambda s: None, lambda: None, _nop_sleep) is False
    assert scr.click_names == ["build", "build_close"]


def test_busy_builder_free_uses_builders_tab_with_both_filters_and_confirms(monkeypatch):
    cfg = _free(monkeypatch, builders=2)
    scr = _busy_screen()
    assert upgrade_busy(scr, cfg, lambda s: None, lambda: None, _nop_sleep) is True
    n = scr.click_names
    assert n[:3] == ["build", "tab_builders", "filter"] and n[3] == "filter"      # popup opened and closed
    assert "upgrade_confirm" in n and n.index("upgrade_confirm") > n.index("tab_builders")
    assert "tab_researchers" not in n and "tab_pets" not in n
    assert scr.clicks[n.index("upgrade_confirm")] == cfg.buttons["upgrade_confirm"]


def test_busy_researcher_free_filters_only_by_cost_min(monkeypatch):
    cfg = _free(monkeypatch, researchers=1)
    scr = _busy_screen(filter_permanent_on=False)      # no Permanente on this tab: it must not be needed
    upgrade_busy(scr, cfg, lambda s: None, lambda: None, _nop_sleep)
    assert "tab_researchers" in scr.click_names and "upgrade_confirm" in scr.click_names


def test_busy_pets_have_no_filter_and_use_the_assigned_header(monkeypatch):
    cfg = _free(monkeypatch, pets=1)
    scr = _busy_screen()
    upgrade_busy(scr, cfg, lambda s: None, lambda: None, _nop_sleep)
    n = scr.click_names
    assert "tab_pets" in n and "filter" not in n and "upgrade_confirm" in n
    assert ROW in scr.clicks and n.index("upgrade_confirm") > n.index("tab_pets")


def test_busy_never_touches_the_forge_tab(monkeypatch):
    cfg = _free(monkeypatch, builders=1, researchers=1, pets=1)
    scr = _busy_screen()
    upgrade_busy(scr, cfg, lambda s: None, lambda: None, _nop_sleep)
    assert all(abs(x - 0.899) > 0.01 for x, y in scr.clicks if y > 0.9)        # the third tab, x ~0.899


def test_busy_red_price_closes_the_window_without_confirming(monkeypatch):
    cfg = _free(monkeypatch, builders=1, red=True)
    scr = _busy_screen()
    assert upgrade_busy(scr, cfg, lambda s: None, lambda: None, _nop_sleep) is False
    assert "upgrade_confirm" not in scr.click_names


def test_busy_without_the_upgrade_window_does_not_confirm(monkeypatch):
    cfg = _free(monkeypatch, builders=1)
    scr = _busy_screen(upgrade_window=False)
    assert upgrade_busy(scr, cfg, lambda s: None, lambda: None, _nop_sleep) is False
    assert "upgrade_confirm" not in scr.click_names


def test_busy_missing_filter_button_closes_popup_and_menu(monkeypatch):
    cfg = _free(monkeypatch, builders=1)
    scr = _busy_screen(filter_permanent_on=False, filter_cost_min_on=False)     # nothing recognised
    assert upgrade_busy(scr, cfg, lambda s: None, lambda: None, _nop_sleep) is False
    n = scr.click_names
    assert n.count("filter") == 2 and n[-1] == "build_close" and "upgrade_confirm" not in n


def test_busy_check_raising_stops_everything(monkeypatch):
    cfg = _free(monkeypatch, builders=1)
    scr = _busy_screen()

    def boom():
        raise _Abort()
    with pytest.raises(_Abort):
        upgrade_busy(scr, cfg, lambda s: None, boom, _nop_sleep)
    assert scr.click_names == []


def test_walls_click_the_wall_found_on_screen_before_the_fixed_spot(monkeypatch):
    monkeypatch.setattr(vision, "cost_is_red", lambda _f, _r: True)
    scr = FakeScreen(has_templates={"wall_panel": True})
    scr.wall_spot = lambda: (0.61, 0.22)
    upgrade_walls(scr, _cfg(), lambda s: None, lambda: None, _nop_sleep)
    assert scr.clicks[0] == (0.61, 0.22)


def test_walls_press_nothing_when_the_block_cannot_be_found(monkeypatch):
    """Never fall back to a fixed spot on a moving camera: it can land on the gem shop."""
    monkeypatch.setattr(vision, "cost_is_red", lambda _f, _r: True)
    scr = FakeScreen(has_templates={"wall_panel": True})
    scr.wall_spot = lambda: None
    logs = []
    assert upgrade_walls(scr, _cfg(), logs.append, lambda: None, _nop_sleep) is False
    assert scr.clicks == [] and any("No veo el bloque" in m for m in logs)


def test_walls_stop_touching_things_when_another_screen_opens(monkeypatch):
    monkeypatch.setattr(vision, "cost_is_red", lambda _f, _r: True)
    scr = FakeScreen(has_templates={"wall_panel": False, "battle": False})      # a window covers the village
    logs = []
    assert upgrade_walls(scr, _cfg(), logs.append, lambda: None, _nop_sleep) is False
    assert scr.click_names == ["wall_spot"] and any("inesperada" in m for m in logs)


def test_the_menu_is_only_closed_when_it_is_open(monkeypatch):
    """Its X is where the gold bar sits in the village: pressing it there opens the gem shop."""
    monkeypatch.setattr(vision, "cost_is_red", lambda _f, _r: True)
    scr = FakeScreen(has_templates={"wall_panel": True, "menu_close_x": False})     # the build click never opens it
    upgrade_walls(scr, _cfg(), lambda s: None, lambda: None, _nop_sleep)
    assert "build_close" not in scr.click_names


def test_walls_close_a_menu_left_open_before_zooming(monkeypatch):
    monkeypatch.setattr(vision, "cost_is_red", lambda _f, _r: True)
    scr = FakeScreen(has_templates={"wall_panel": True})
    scr._menu_open = True
    upgrade_walls(scr, _cfg(), lambda s: None, lambda: None, _nop_sleep)
    assert scr.click_names[0] == "build_close"


def test_walls_do_not_report_success_when_the_dialog_never_shows(monkeypatch):
    calls = iter([True, False, True, False])      # per resource: red after the add, payable after the remove
    monkeypatch.setattr(vision, "cost_is_red", lambda _f, _r: next(calls, False))
    scr = FakeScreen(has_templates={"wall_panel": True, "confirm_upgrade": False, "walls_dialog": True})
    logs = []
    assert upgrade_walls(scr, _cfg(), logs.append, lambda: None, _nop_sleep) is False
    assert any("dialogo" in m for m in logs)


def test_walls_never_press_mejorar_while_the_price_is_red(monkeypatch):
    monkeypatch.setattr(vision, "cost_is_red", lambda _f, _r: True)
    scr = FakeScreen(has_templates={"wall_panel": True, "confirm_upgrade": True, "walls_dialog": True},
                     find_templates={"confirm_upgrade": (0.59, 0.62)})
    assert upgrade_walls(scr, _cfg(), lambda s: None, lambda: None, _nop_sleep) is False
    assert not any(n.startswith("wall_up_") for n in scr.click_names)
    assert "(0.590,0.620)" not in scr.click_names                 # the Vale is never pressed either


def test_walls_close_the_open_panel_when_giving_up_a_resource(monkeypatch):
    monkeypatch.setattr(vision, "cost_is_red", lambda _f, _r: True)
    scr = FakeScreen(has_templates={"wall_panel": True})
    upgrade_walls(scr, _cfg(), lambda s: None, lambda: None, _nop_sleep)
    n = scr.click_names
    first_give_up = n.index("wall_remove") + 1
    assert n[first_give_up:first_give_up + 3] == ["wall_remove", "build", "build_close"]     # panel reset before elixir


def test_busy_filter_retries_honour_f8(monkeypatch):
    cfg = _free(monkeypatch, builders=1)
    scr = _busy_screen(filter_permanent_on=False, filter_cost_min_on=False)
    scr._find = {"filtered_header": (0.87, 0.46)}
    calls = {"n": 0}

    def check():
        calls["n"] += 1
        if calls["n"] > 6:
            raise _Abort()
    with pytest.raises(_Abort):
        upgrade_busy(scr, cfg, lambda s: None, check, _nop_sleep)


class ToggleScreen(FakeScreen):
    """Stateful: pressing the 'off' button turns the 'on' look of that filter on, like the real popup."""

    def __init__(self, **kw):
        super().__init__(**kw)
        self.on = False

    def has(self, template):
        return self.on if template == "filter_cost_min_on" else super().has(template)

    def click(self, x, y):
        super().click(x, y)
        if (x, y) == (0.85, 0.12):
            self.on = True


def test_select_filter_presses_the_button_and_sees_it_turn_on():
    scr = ToggleScreen(find_templates={"filter_cost_min": (0.85, 0.12)})
    assert _select_filter(scr, "filter_cost_min", "filter_cost_min_on", lambda: None, _nop_sleep) is True
    assert scr.clicks == [(0.85, 0.12)]


def test_select_filter_reports_failure_when_pressing_does_nothing():
    scr = FakeScreen(find_templates={"filter_cost_min": (0.85, 0.12)})
    assert _select_filter(scr, "filter_cost_min", "filter_cost_min_on", lambda: None, _nop_sleep) is False


def test_walls_second_remove_rescues_the_upgrade(monkeypatch):
    cfg = _cfg()
    seq = iter([True, True, False, True, True, False])     # per resource: red after the add, red after remove 1, payable after 2
    monkeypatch.setattr(vision, "cost_is_red", lambda _f, _r: next(seq, False))
    scr = FakeScreen(has_templates={"wall_panel": True, "confirm_upgrade": True, "walls_dialog": True},
                     find_templates={"confirm_upgrade": (0.59, 0.62)})
    assert upgrade_walls(scr, cfg, lambda s: None, lambda: None, _nop_sleep) is True
    n = scr.click_names
    assert n[:6] == ["wall_spot", "wall_more", "wall_add1", "wall_remove", "wall_remove", "wall_up_gold"]


def test_busy_upgrades_every_tab_with_a_free_slot_in_one_pass(monkeypatch):
    cfg = _free(monkeypatch, builders=1, researchers=1)
    scr = _busy_screen()
    assert upgrade_busy(scr, cfg, lambda s: None, lambda: None, _nop_sleep) is True
    n = scr.click_names
    assert n.index("tab_builders") < n.index("tab_researchers") and n.count("upgrade_confirm") == 2
    assert n[-1] == "build_close"


def test_busy_does_not_confirm_when_the_window_price_is_red(monkeypatch):
    cfg = _busy_cfg()
    monkeypatch.setattr(vision, "free_count", lambda _f, r: 1 if r == cfg.regions["tab_count_builders"] else 0)
    monkeypatch.setattr(vision, "cost_is_red", lambda _f, region: region == _price_region(cfg))
    scr = _busy_screen()
    logs = []
    assert upgrade_busy(scr, cfg, logs.append, lambda: None, _nop_sleep) is False
    assert "upgrade_confirm" not in scr.click_names and "upgrade_window_close" in scr.click_names
    assert any("No hay recursos" in m for m in logs)


def _afford_one(monkeypatch):
    seq = iter([True, False])           # red after the first add, payable after the remove
    monkeypatch.setattr(vision, "cost_is_red", lambda _f, _r: next(seq, False))


@pytest.mark.parametrize("notice, close", [("no_builder_dialog", "dialog_close"), ("goblin_dialog", "goblin_close")])
def test_walls_close_the_no_builder_notice_and_never_press_anything_else(monkeypatch, notice, close):
    """Seen live: with no free builder the game offers to finish another task for gems, or to hire the goblin
    builder for gems (2026-11-27: its green button starts 9 px right of where 'Vale' is pressed)."""
    _afford_one(monkeypatch)
    scr = FakeScreen(has_templates={"wall_panel": True, notice: True, "walls_dialog": True},
                     find_templates={"confirm_upgrade": (0.59, 0.62)})
    logs = []
    assert upgrade_walls(scr, _busy_cfg(), logs.append, lambda: None, _nop_sleep) is False
    n = scr.click_names
    assert n[-1] == close and "(0.590,0.620)" not in n
    assert sum(m.startswith("No hay constructores") for m in logs) == 1


@pytest.mark.parametrize("fixture, builders", [("counters_goblin_builder.png", 0), ("counters_human_builder.png", 1)])
def test_a_goblin_builder_is_not_a_free_builder(fixture, builders):
    """Real captures (2026-11-27): '1/7' under a goblin face is a builder that costs gems."""
    scr = FakeScreen()
    scr._frame = cv2.imread(str(Path(__file__).parent / "fixtures" / "ui" / fixture))
    cfg = Config()
    cfg.regions.update(defaults.REGIONS)
    assert free_slots(scr, cfg)["builders"] == builders


def test_the_goblin_offer_is_recognised():
    frame = cv2.imread(str(Path(__file__).parent / "fixtures" / "ui" / "dialog_goblin_builder.png"))
    assert templates.match(frame, "goblin_dialog", defaults.DIR)


def test_walls_confirm_only_with_the_walls_dialog_title_on_screen(monkeypatch):
    _afford_one(monkeypatch)
    scr = FakeScreen(has_templates={"wall_panel": True, "walls_dialog": False},
                     find_templates={"confirm_upgrade": (0.59, 0.62)})      # some other green button
    upgrade_walls(scr, _busy_cfg(), lambda s: None, lambda: None, _nop_sleep)
    assert "(0.590,0.620)" not in scr.click_names


def test_busy_closes_the_no_builder_notice_after_confirming(monkeypatch):
    cfg = _free(monkeypatch, builders=1)
    scr = _busy_screen(no_builder_dialog=True)
    assert upgrade_busy(scr, cfg, lambda s: None, lambda: None, _nop_sleep) is False
    n = scr.click_names
    assert n.index("dialog_close") > n.index("upgrade_confirm")


class DrainScreen(FakeScreen):
    """The tab counter drops by one every time the green Confirmar is pressed, like the real menu."""

    def __init__(self, free, stick=False, **kw):
        super().__init__(**kw)
        self.free, self.stick, self.confirms = free, stick, 0

    def click(self, x, y):
        super().click(x, y)
        if self.click_names[-1] == "upgrade_confirm":
            self.confirms += 1
            if not self.stick:
                self.free -= 1


def _drain(monkeypatch, scr, red_after=None, researchers=0):
    cfg = _busy_cfg()
    monkeypatch.setattr(vision, "free_count", lambda _f, r: scr.free if r == cfg.regions["tab_count_builders"]
                        else (researchers if r == cfg.regions["tab_count_researchers"] else 0))
    monkeypatch.setattr(vision, "cost_is_red", lambda _f, _r: red_after is not None and scr.confirms >= red_after)
    return cfg


def _drain_screen(free, **kw):
    return DrainScreen(free, has_templates={"menu_close_x": True, "filter_permanent_on": True,
                                            "filter_cost_min_on": True, "upgrade_window": True},
                       find_templates={"filtered_header": (0.87, 0.46)}, **kw)


def test_busy_keeps_upgrading_a_tab_until_its_counter_reaches_zero(monkeypatch):
    scr = _drain_screen(3)
    cfg = _drain(monkeypatch, scr)
    assert upgrade_busy(scr, cfg, lambda s: None, lambda: None, _nop_sleep) is True
    assert scr.confirms == 3 and scr.free == 0


def test_busy_stops_a_tab_when_the_cheapest_item_cannot_be_paid(monkeypatch):
    """Not enough resources: it does not insist, the bot goes to attack."""
    scr = _drain_screen(3)
    cfg = _drain(monkeypatch, scr, red_after=1)          # the second cheapest price is red
    assert upgrade_busy(scr, cfg, lambda s: None, lambda: None, _nop_sleep) is True
    assert scr.confirms == 1 and scr.free == 2 and scr.click_names[-1] == "build_close"


def test_busy_does_not_loop_when_the_counter_never_drops(monkeypatch):
    scr = _drain_screen(1, stick=True)
    cfg = _drain(monkeypatch, scr)
    upgrade_busy(scr, cfg, lambda s: None, lambda: None, _nop_sleep)
    assert scr.confirms == 1


def test_busy_keeps_going_while_the_counter_says_two_or_more(monkeypatch):
    """The counter is only known as 'two or more' above one, so it does not drop until the last builders."""
    scr = _drain_screen(4)
    cfg = _drain(monkeypatch, scr)
    monkeypatch.setattr(vision, "free_count", lambda _f, r: min(scr.free, 2) if r == cfg.regions["tab_count_builders"] else 0)
    upgrade_busy(scr, cfg, lambda s: None, lambda: None, _nop_sleep)
    assert scr.confirms == 4


def test_busy_drain_is_capped_per_tab(monkeypatch):
    from cocmacro.upgrades import MAX_PER_TAB
    scr = _drain_screen(99)
    cfg = _drain(monkeypatch, scr)
    upgrade_busy(scr, cfg, lambda s: None, lambda: None, _nop_sleep)
    assert scr.confirms == MAX_PER_TAB


def test_busy_drains_researchers_after_builders(monkeypatch):
    scr = _drain_screen(0)
    cfg = _drain(monkeypatch, scr, researchers=1)
    scr.free = 0
    assert upgrade_busy(scr, cfg, lambda s: None, lambda: None, _nop_sleep) is True
    assert "tab_researchers" in scr.click_names and "tab_builders" not in scr.click_names


def test_busy_presses_nothing_when_the_list_is_not_on_screen(monkeypatch):
    cfg = _free(monkeypatch, builders=1)
    monkeypatch.setattr(vision, "first_upgrade_row", lambda _frame: None)
    scr = _busy_screen()
    logs = []
    assert upgrade_busy(scr, cfg, logs.append, lambda: None, _nop_sleep) is False
    assert ROW not in scr.clicks and "upgrade_confirm" not in scr.click_names
    assert any("No encuentro la lista" in m for m in logs) and scr.click_names[-1] == "build_close"


def test_busy_needs_no_banner_to_find_the_first_row_of_the_researchers_tab(monkeypatch):
    """Real finding: that tab has no 'Filtrado' banner, only the progress bars of what is being upgraded."""
    cfg = _free(monkeypatch, researchers=1)
    scr = FakeScreen(has_templates={"menu_close_x": True, "filter_cost_min_on": True, "upgrade_window": True})
    assert upgrade_busy(scr, cfg, lambda s: None, lambda: None, _nop_sleep) is True
    assert "upgrade_confirm" in scr.click_names


def test_busy_presses_no_row_when_the_menu_did_not_open(monkeypatch):
    """Review finding: with the menu closed the list column is the village HUD (gold bar, gem shop)."""
    cfg = _free(monkeypatch, builders=1)
    scr = FakeScreen(has_templates={"menu_close_x": False, "filter_permanent_on": True,
                                    "filter_cost_min_on": True, "upgrade_window": True})
    scr._menu_open = False
    logs = []
    assert upgrade_busy(scr, cfg, logs.append, lambda: None, _nop_sleep) is False
    assert ROW not in scr.clicks and "upgrade_confirm" not in scr.click_names
    assert any("no se abrio" in m for m in logs)


def test_busy_reads_the_counter_again_when_it_blinks_after_an_upgrade(monkeypatch):
    scr = _drain_screen(2)
    cfg = _busy_cfg()
    calls = {"n": 0}

    def free(_f, region):
        if region != cfg.regions["tab_count_builders"]:
            return 0
        calls["n"] += 1
        if calls["n"] == 2:
            return None                      # blurry right after the confirm
        return scr.free
    monkeypatch.setattr(vision, "free_count", free)
    monkeypatch.setattr(vision, "cost_is_red", lambda _f, _r: False)
    upgrade_busy(scr, cfg, lambda s: None, lambda: None, _nop_sleep)
    assert scr.confirms == 2 and scr.free == 0


def _keep_one(monkeypatch, scr, researchers=0, pets=0):
    cfg = _busy_cfg()
    monkeypatch.setattr(vision, "free_count", lambda _f, r: scr.free if r == cfg.regions["tab_count_builders"]
                        else (researchers if r == cfg.regions["tab_count_researchers"]
                              else (pets if r == cfg.regions["tab_count_pets"] else 0)))
    monkeypatch.setattr(vision, "cost_is_red", lambda _f, _r: False)
    return cfg


def test_keep_one_builder_upgrades_only_the_surplus(monkeypatch):
    """Walls mode wants exactly one builder free: with 4 free, three go to the cheapest permanent upgrade."""
    scr = _drain_screen(4)
    cfg = _keep_one(monkeypatch, scr)
    assert upgrade_busy(scr, cfg, lambda s: None, lambda: None, _nop_sleep,
                        only=("builders",), keep={"builders": 1}) is True
    assert scr.confirms == 3 and scr.free == 1


def test_keep_one_builder_does_nothing_with_exactly_one_free(monkeypatch):
    scr = _drain_screen(1)
    cfg = _keep_one(monkeypatch, scr)
    assert upgrade_busy(scr, cfg, lambda s: None, lambda: None, _nop_sleep,
                        only=("builders",), keep={"builders": 1}) is False
    assert scr.confirms == 0 and "tab_builders" not in scr.click_names


def test_keep_one_builder_leaves_researchers_and_pets_alone(monkeypatch):
    scr = _drain_screen(2)
    cfg = _keep_one(monkeypatch, scr, researchers=2, pets=1)
    upgrade_busy(scr, cfg, lambda s: None, lambda: None, _nop_sleep, only=("builders",), keep={"builders": 1})
    assert "tab_researchers" not in scr.click_names and "tab_pets" not in scr.click_names
    assert scr.confirms == 1


class BigStepScreen(DrainScreen):
    """A confirm that drops the counter by two (the counter can move more than one between two readings)."""

    def click(self, x, y):
        FakeScreen.click(self, x, y)
        if self.click_names[-1] == "upgrade_confirm":
            self.confirms += 1
            self.free = max(0, self.free - 2)


def test_keep_one_builder_stops_when_the_counter_jumps_below_the_reserve(monkeypatch):
    scr = BigStepScreen(2, has_templates={"menu_close_x": True, "filter_permanent_on": True,
                                          "filter_cost_min_on": True, "upgrade_window": True})
    cfg = _keep_one(monkeypatch, scr)
    upgrade_busy(scr, cfg, lambda s: None, lambda: None, _nop_sleep, only=("builders",), keep={"builders": 1})
    assert scr.confirms == 1                      # one confirm took it from 2 to 0: no second one


def test_busy_stops_when_the_counter_stays_unreadable_after_a_confirm(monkeypatch):
    scr = _drain_screen(3)
    cfg = _busy_cfg()
    reads = {"n": 0}

    def free(_f, region):
        if region != cfg.regions["tab_count_builders"]:
            return 0
        reads["n"] += 1
        return scr.free if reads["n"] == 1 else None      # the first look sees 3, every later one is blurry
    monkeypatch.setattr(vision, "free_count", free)
    monkeypatch.setattr(vision, "cost_is_red", lambda _f, _r: False)
    upgrade_busy(scr, cfg, lambda s: None, lambda: None, _nop_sleep)
    assert scr.confirms == 1


# ── hero priority and never-upgrade rows ─────────────────────────────

HERO_BTN = (0.72, 0.34)


class _HeroScreen(FakeScreen):
    """Construir menu whose Heroe filter button toggles when pressed (and can be missing or stuck)."""

    def __init__(self, hero_exists=True, hero_on=False, sticky=False, **find):
        super().__init__(has_templates={"menu_close_x": True, "filter_permanent_on": True,
                                        "filter_cost_min_on": True, "upgrade_window": True},
                         find_templates={"filtered_header": (0.87, 0.46), **find})
        self.hero_exists, self.hero_on, self.sticky = hero_exists, hero_on, sticky
        self.finds: list[str] = []
        self.hero_presses = 0
        self.confirms = 0

    def click(self, x, y):
        super().click(x, y)
        if (x, y) == HERO_BTN:
            self.hero_presses += 1
            if self.hero_exists and not self.sticky:
                self.hero_on = not self.hero_on
        if self.click_names[-1] == "upgrade_confirm":
            self.confirms += 1

    def has(self, template):
        if template == "filter_hero_on":
            return self.hero_on
        if template == "filter_hero":
            return self.hero_exists and not self.hero_on
        return super().has(template)

    def find(self, template):
        self.finds.append(template)
        if template == "filter_hero":
            return HERO_BTN if self.hero_exists and not self.hero_on else None
        if template == "filter_hero_on":
            return HERO_BTN if self.hero_on else None
        return super().find(template)


def _run(monkeypatch, scr, builders=1, hero_only=False, red=False):
    cfg = _busy_cfg()
    monkeypatch.setattr(vision, "free_count", lambda _f, r: max(builders - scr.confirms, 0)
                        if r == cfg.regions["tab_count_builders"] else 0)
    monkeypatch.setattr(vision, "cost_is_red", lambda _f, _r: red)
    logs: list[str] = []
    ok = upgrade_busy(scr, cfg, logs.append, lambda: None, _nop_sleep, hero_only=hero_only)
    return ok, logs


def test_heroes_only_selects_the_hero_filter(monkeypatch):
    scr = _HeroScreen()
    ok, logs = _run(monkeypatch, scr, hero_only=True)
    assert ok is True and scr.confirms == 1
    assert scr.hero_presses == 1 and scr.hero_on is True
    assert scr.click_names.count("tab_builders") == 1            # no second, plain attempt
    assert any("heroe" in line for line in logs)


def test_heroes_only_stops_when_the_hero_filter_cannot_be_selected(monkeypatch):
    scr = _HeroScreen(hero_exists=False)
    ok, logs = _run(monkeypatch, scr, hero_only=True)
    assert ok is False and scr.confirms == 0
    assert scr.click_names.count("tab_builders") == 1
    assert any("Filtros no activados" in line for line in logs)
    assert not any("heroe" in line for line in logs)


def test_heroes_only_stops_when_the_hero_list_is_empty(monkeypatch):
    monkeypatch.setattr(vision, "first_upgrade_row", lambda _f: None)
    scr = _HeroScreen()
    ok, logs = _run(monkeypatch, scr, hero_only=True)
    assert ok is False and scr.confirms == 0
    assert scr.hero_on is True and scr.hero_presses == 1
    assert any("No encuentro la lista" in line for line in logs)


def test_heroes_only_does_not_confirm_a_red_hero_price(monkeypatch):
    scr = _HeroScreen()
    ok, _ = _run(monkeypatch, scr, hero_only=True, red=True)
    assert ok is False and scr.confirms == 0


def test_heroes_only_does_not_fall_back_to_regular_upgrades(monkeypatch):
    scr = _HeroScreen(hero_exists=False)
    ok, logs = _run(monkeypatch, scr, builders=3, hero_only=True)
    assert ok is False and scr.confirms == 0
    assert sum("Filtros no activados" in line for line in logs) == 1


def test_no_free_builder_notice_after_the_hero_try_does_not_start_a_plain_attempt(monkeypatch):
    scr = _HeroScreen()
    scr._has["no_builder_dialog"] = True
    ok, logs = _run(monkeypatch, scr, hero_only=True)
    assert ok is False
    assert scr.click_names.count("tab_builders") == 1 and scr.click_names.count("upgrade_confirm") == 1


def test_without_heroes_the_hero_filter_is_never_selected(monkeypatch):
    scr = _HeroScreen()
    ok, _ = _run(monkeypatch, scr)
    assert ok is True and scr.hero_presses == 0 and scr.confirms == 1


def test_a_remembered_hero_filter_is_switched_off_for_the_plain_flow(monkeypatch):
    scr = _HeroScreen(hero_on=True)
    ok, _ = _run(monkeypatch, scr)
    assert ok is True and scr.hero_on is False and scr.hero_presses == 1


def test_a_hero_filter_that_will_not_switch_off_stops_the_plain_attempt(monkeypatch):
    scr = _HeroScreen(hero_on=True, sticky=True)
    ok, logs = _run(monkeypatch, scr)
    assert ok is False and scr.confirms == 0
    assert any("No pude apagar" in line for line in logs)


def test_heroes_with_no_affordable_hero_returns_false_without_confirming(monkeypatch):
    scr = _HeroScreen()
    ok, _ = _run(monkeypatch, scr, hero_only=True, red=True)
    assert ok is False and scr.confirms == 0
    assert scr.hero_presses == 1 and scr.click_names.count("upgrade_confirm") == 0


class _ExpensiveScreen(FakeScreen):
    MAX_BTN = (0.73, 0.41)

    def __init__(self, max_exists=True):
        super().__init__(has_templates={
            "menu_close_x": True, "filter_permanent_on": True, "filter_cost_min": True,
            "filter_hero": True, "upgrade_window": True,
        })
        self.max_exists = max_exists
        self.max_on = False
        self.confirms = 0

    def has(self, template):
        if template == "filter_cost_max_on":
            return self.max_on
        if template == "filter_cost_max":
            return self.max_exists and not self.max_on
        if template == "filter_cost_min":
            return True
        if template == "filter_cost_min_on":
            return False
        return super().has(template)

    def find(self, template):
        if template == "filter_cost_max":
            return self.MAX_BTN if self.max_exists and not self.max_on else None
        return super().find(template)

    def click(self, x, y):
        super().click(x, y)
        if (x, y) == self.MAX_BTN:
            self.max_on = True
        if self.click_names[-1] == "upgrade_confirm":
            self.confirms += 1


def _run_expensive(monkeypatch, scr, red=False, researchers=0):
    cfg = _busy_cfg()
    monkeypatch.setattr(
        vision, "free_count",
        lambda _f, r: 1 if r in (cfg.regions["tab_count_builders"],
                                 cfg.regions["tab_count_researchers"] if researchers else None) else 0,
    )
    monkeypatch.setattr(vision, "cost_is_red", lambda _f, _r: red)
    logs = []
    ok = upgrade_busy(scr, cfg, logs.append, lambda: None, _nop_sleep, expensive=True)
    return ok, logs


def test_expensive_without_cost_max_template_returns_false_without_clicking_a_row(monkeypatch):
    scr = _ExpensiveScreen(max_exists=False)
    ok, logs = _run_expensive(monkeypatch, scr)
    assert ok is False and scr.confirms == 0
    assert ROW not in scr.clicks
    assert sum("Coste maximo" in line for line in logs) == 1


def test_expensive_selects_cost_max_and_confirms_a_non_red_row(monkeypatch):
    scr = _ExpensiveScreen()
    ok, _ = _run_expensive(monkeypatch, scr)
    assert ok is True and scr.max_on
    assert ROW in scr.clicks and scr.confirms == 1


def test_expensive_does_not_confirm_a_red_row(monkeypatch):
    scr = _ExpensiveScreen()
    ok, _ = _run_expensive(monkeypatch, scr, red=True)
    assert ok is False and scr.confirms == 0
    assert ROW not in scr.clicks


def test_expensive_skips_red_rows_to_the_first_payable_sorted_row(monkeypatch):
    scr = _ExpensiveScreen()
    cfg = _busy_cfg()
    pitch = upgrades.ROW_PITCH

    def red(_frame, region):
        return region[0] == 0.86 and region[1] < ROW[1] + pitch + 0.005

    monkeypatch.setattr(vision, "free_count", lambda _f, r: 1 if r == cfg.regions["tab_count_builders"] else 0)
    monkeypatch.setattr(vision, "cost_is_red", red)
    assert upgrade_busy(scr, cfg, lambda _s: None, lambda: None, _nop_sleep, expensive=True) is True
    assert (ROW[0], ROW[1] + pitch) in scr.clicks and scr.confirms == 1


def test_expensive_starts_one_upgrade_when_several_tabs_are_free(monkeypatch):
    scr = _ExpensiveScreen()
    ok, logs = _run_expensive(monkeypatch, scr, researchers=1)
    assert ok is True and sum("Mejora lanzada" in m for m in logs) == 1


def test_cost_max_templates_use_the_strict_threshold():
    assert templates.threshold_for("filter_cost_max") == templates.STRICT
    assert templates.threshold_for("filter_cost_max_on") == templates.STRICT


def test_clear_filter_reports_what_it_saw():
    from cocmacro.upgrades import _clear_filter
    off = FakeScreen(has_templates={"a": True})
    assert _clear_filter(off, "a", "a_on", lambda: None, _nop_sleep) == "off"
    assert _clear_filter(FakeScreen(), "a", "a_on", lambda: None, _nop_sleep) == "unknown"
    stuck = FakeScreen(has_templates={"a": False}, find_templates={"a_on": (0.5, 0.5)})
    assert _clear_filter(stuck, "a", "a_on", lambda: None, _nop_sleep) == "stuck"


def test_busy_skips_a_row_named_like_a_never_upgrade_item(monkeypatch):
    from cocmacro.upgrades import NAME_DY, ROW_PITCH
    scr = _HeroScreen(skip_arrojatroncos=(0.82, ROW[1] + NAME_DY))
    ok, _ = _run(monkeypatch, scr)
    assert ok is True
    assert (ROW[0], ROW[1] + ROW_PITCH) in scr.clicks and ROW not in scr.clicks


def test_several_forbidden_rows_in_a_row_are_all_skipped(monkeypatch):
    from cocmacro.upgrades import NAME_DY, ROW_PITCH
    scr = _HeroScreen(skip_arrojatroncos=(0.82, ROW[1] + NAME_DY),
                      skip_destructor=(0.82, ROW[1] + ROW_PITCH + NAME_DY),
                      skip_tiradora=(0.82, ROW[1] + 2 * ROW_PITCH + NAME_DY))
    ok, _ = _run(monkeypatch, scr)
    assert ok is True and (ROW[0], ROW[1] + 3 * ROW_PITCH) in scr.clicks
    for k in range(3):
        assert (ROW[0], ROW[1] + k * ROW_PITCH) not in scr.clicks


def test_a_single_missed_look_does_not_let_a_forbidden_row_through(monkeypatch):
    """The name is not seen on the first look (list still drawing) but is on the second: the row is skipped."""
    from cocmacro.upgrades import NAME_DY, ROW_PITCH
    looks = iter([None, (0.82, ROW[1] + NAME_DY)])
    scr = _HeroScreen(skip_arrojatroncos=lambda: next(looks, None))
    ok, _ = _run(monkeypatch, scr)
    assert ok is True and ROW not in scr.clicks and (ROW[0], ROW[1] + ROW_PITCH) in scr.clicks


def test_never_upgrade_name_on_another_row_does_not_block_this_one(monkeypatch):
    scr = _HeroScreen(skip_destructor=(0.82, 0.60))               # far from the first row
    _run(monkeypatch, scr)
    assert ROW in scr.clicks


def test_allowed_row_gives_up_when_the_list_ends():
    from cocmacro.upgrades import NAME_DY, _allowed_row
    first = (0.87, 0.80)
    scr = FakeScreen(find_templates={"skip_tiradora": (0.82, first[1] + NAME_DY)})
    assert _allowed_row(scr, first) is None                       # the next row would be on the tabs
    assert _allowed_row(FakeScreen(), first) == first


def test_menu_opened_looks_a_few_times_before_giving_up():
    from cocmacro.upgrades import _menu_opened
    looks = iter([False, False, True])
    scr = FakeScreen(has_templates={"menu_close_x": lambda: next(looks)})
    pauses = []
    assert _menu_opened(scr, pauses.append) is True
    assert pauses == [0.5, 0.5]                          # it waited between the looks, not after the last one


def test_menu_opened_says_no_after_every_look_failed():
    from cocmacro.upgrades import _menu_opened
    scr = FakeScreen(has_templates={"menu_close_x": False})
    pauses = []
    assert _menu_opened(scr, pauses.append, tries=4) is False
    assert len(pauses) == 3


def test_the_price_region_stops_above_the_struck_through_full_price():
    cfg = _cfg()
    cfg.regions["upgrade_cost"] = (0.66, 0.84, 0.72, 0.90)          # saved by an older version
    assert _price_region(cfg) == (0.66, 0.84, 0.72, 0.885)
    cfg.regions["upgrade_cost"] = (0.66, 0.84, 0.72, 0.87)          # already short: left alone
    assert _price_region(cfg) == (0.66, 0.84, 0.72, 0.87)


# ── the wall bar is centred: an extra button shifts every button of it ──────────

def _run_walls_with_panel_at(monkeypatch, panel_x, seen=None):
    """upgrade_walls with 'Marcar fila' found at x = panel_x; returns (clicks by name, regions asked to cost_is_red)."""
    cfg = _cfg()
    regions, counters = [], {"n": 0}

    def cost(_frame, region):
        regions.append(region)
        counters["n"] += 1
        return counters["n"] % 3 == 0                 # red on every third look: add, add, add -> red -> remove

    monkeypatch.setattr(vision, "cost_is_red", cost)
    scr = FakeScreen(has_templates={"wall_panel": True, "walls_dialog": True},
                     find_templates={"wall_panel": (panel_x, cfg.buttons["wall_more"][1]), "confirm_upgrade": (0.5, 0.9),
                                     **(seen or {})})
    upgrade_walls(scr, cfg, lambda s: None, lambda: None, _nop_sleep)
    return cfg, scr, regions


def test_walls_bar_with_a_sixth_button_moves_every_click_half_a_pitch_left(monkeypatch):
    """Live 2026-11-16: the blue 'upgrade with an item' button made the bar six buttons wide; they are centred on
    the screen, so every button moved 0.04 left of where it was calibrated. The clicks fell in the gaps between
    buttons: 'Mejorar mas' missed, +1 deselected the walls, the gold button was never pressed."""
    from cocmacro.upgrades import WALL_BAR_PITCH
    cfg0 = _cfg()
    marcar_fila_calibrated = cfg0.buttons["wall_more"][0] - WALL_BAR_PITCH
    shift = -WALL_BAR_PITCH / 2
    seen = {"wall_coin": (cfg0.buttons["wall_up_gold"][0] + shift + COIN_DX, (cfg0.regions["wall_cost_gold"][1] + cfg0.regions["wall_cost_gold"][3]) / 2),
            "wall_take_one": (cfg0.buttons["wall_remove"][0] + shift, cfg0.buttons["wall_remove"][1])}
    cfg, scr, regions = _run_walls_with_panel_at(monkeypatch, marcar_fila_calibrated + shift + 0.005, seen)   # a little measuring noise
    for name in ("wall_more", "wall_add1", "wall_remove", "wall_up_gold", "wall_up_elixir"):
        x, y = cfg.buttons[name]
        assert any(abs(cx - (x + shift)) < 0.001 and abs(cy - y) < 0.001 for cx, cy in scr.clicks), name
    gold = cfg.regions["wall_cost_gold"]
    inset = min(upgrades.PRICE_INSET_X, (gold[2] - gold[0]) * 0.1)
    assert any(abs(r[0] - (gold[0] + shift + inset)) < 0.001
               and abs(r[2] - (gold[2] + shift - inset)) < 0.001 for r in regions)
    assert (0.5, 0.9) in scr.clicks                   # the Vale button is found on screen: never shifted


def test_walls_bar_in_its_calibrated_place_is_not_moved(monkeypatch):
    from cocmacro.upgrades import WALL_BAR_PITCH
    cfg0 = _cfg()
    cfg, scr, regions = _run_walls_with_panel_at(monkeypatch, cfg0.buttons["wall_more"][0] - WALL_BAR_PITCH + 0.004)
    x, y = cfg.buttons["wall_more"]
    assert (x, y) in scr.clicks
    gold = cfg.regions["wall_cost_gold"]
    inset = min(upgrades.PRICE_INSET_X, (gold[2] - gold[0]) * 0.1)
    assert (gold[0] + inset, gold[1], gold[2] - inset, gold[3]) in regions


def test_walls_bar_found_somewhere_absurd_is_not_trusted(monkeypatch):
    """A 'Marcar fila' match far from any possible layout is a false match: use the calibrated places."""
    cfg, scr, _ = _run_walls_with_panel_at(monkeypatch, 0.95)
    assert cfg.buttons["wall_more"] in scr.clicks


# ── the game stops adding walls at what you can pay: the price never turns red ───

class CappedScreen(FakeScreen):
    """Real pixels in the price region: they change with each wall added until `cap` and then stay put, like the
    live game, where '+1' does nothing once the walls cost all you have (the price is not red, 'Anadir' is)."""

    def __init__(self, cap, **kw):
        super().__init__(**kw)
        self.cap = cap

    def grab(self):
        import numpy as np
        frame = np.zeros((729, 1296, 3), np.uint8)
        adds = sum(1 for n in self.click_names if n == "wall_add1")
        frame[int(0.70 * 729):int(0.75 * 729), int(0.30 * 1296):int(0.50 * 1296)] = (min(adds, self.cap) * 3) % 256
        frame[int(0.70 * 729) + 2, int(0.30 * 1296) + 2] = (adds * 7) % 256        # a sparkle that never stops
        return frame


def test_walls_stop_adding_when_the_price_stops_changing_and_remove_nothing(monkeypatch):
    """Live 2026-11-16: with 28.5 M gold and 5.6 M a wall the counter stopped at x5 (28 M) and the price stayed white;
    the routine clicked '+1' 250 times waiting for red and never upgraded anything."""
    monkeypatch.setattr(vision, "cost_is_red", lambda _f, _r: False)
    scr = CappedScreen(cap=5, has_templates={"wall_panel": True, "walls_dialog": True},
                       find_templates={"confirm_upgrade": (0.5, 0.9)})
    result = upgrade_walls(scr, _cfg(), lambda s: None, lambda: None, _nop_sleep)
    names = scr.click_names
    assert result is True
    assert names.count("wall_add1") < 12 and "wall_remove" not in names[:names.index("wall_up_gold")]
    assert names[names.index("wall_up_gold") - 1] == "wall_add1"       # straight from adding to Mejorar
    assert (0.5, 0.9) in scr.clicks                                    # and the dialog was confirmed


def test_walls_keep_adding_while_the_price_keeps_changing(monkeypatch):
    monkeypatch.setattr(vision, "cost_is_red", lambda _f, _r: False)
    scr = CappedScreen(cap=9, has_templates={"wall_panel": True, "walls_dialog": True},
                       find_templates={"confirm_upgrade": (0.5, 0.9)})
    upgrade_walls(scr, _cfg(), lambda s: None, lambda: None, _nop_sleep)
    assert scr.click_names.count("wall_add1") >= 9                    # not cut short while it still grows


def test_walls_with_a_red_price_still_remove_one_as_before(monkeypatch):
    """Older game versions let you add past what you can pay: the price turns red and one wall comes off."""
    seen = {"n": 0}

    def red(_f, _r):
        seen["n"] += 1
        return seen["n"] == 3

    monkeypatch.setattr(vision, "cost_is_red", red)
    scr = CappedScreen(cap=99, has_templates={"wall_panel": True, "walls_dialog": True},
                       find_templates={"confirm_upgrade": (0.5, 0.9)})
    upgrade_walls(scr, _cfg(), lambda s: None, lambda: None, _nop_sleep)
    assert "wall_remove" in scr.click_names


def test_the_real_six_button_wall_bar_measures_a_shift_of_half_a_pitch():
    """Real capture of the bar of a wall (everything but the bar blacked out): six buttons because of the blue item
    one. 'Marcar fila' is found where the five-button layout would not have it."""
    import cv2
    from pathlib import Path
    from cocmacro import defaults, templates
    from cocmacro.upgrades import WALL_BAR_PITCH, _wall_bar_shift

    frame = cv2.imread(str(Path(__file__).parent / "fixtures" / "ui" / "wall_bar_six_buttons.png"))
    cfg = Config()
    cfg.buttons["wall_more"] = (0.5, 0.8)             # where the shipped defaults put it (five buttons)

    class RealFind:
        def find(self, name):
            found = templates.score(frame, name, defaults.DIR)
            return found[1] if found and found[0] >= templates.threshold_for(name) else None

    assert _wall_bar_shift(RealFind(), cfg) == pytest.approx(-WALL_BAR_PITCH / 2)


# ── review: never press the blue item button, measure with care, cap needs a real change ────

def test_the_bar_is_measured_again_when_a_redraw_hides_marcar_fila_for_a_moment():
    from cocmacro.upgrades import WALL_BAR_PITCH, _wall_bar_shift
    cfg = _cfg()
    looks = iter([None, None, (cfg.buttons["wall_more"][0] - WALL_BAR_PITCH - WALL_BAR_PITCH / 2, cfg.buttons["wall_more"][1])])

    class Flicker:
        def find(self, _name):
            return next(looks)

    assert _wall_bar_shift(Flicker(), cfg) == pytest.approx(-WALL_BAR_PITCH / 2)


def test_a_marcar_fila_match_off_the_row_of_the_bar_is_another_icon():
    from cocmacro.upgrades import WALL_BAR_PITCH, _wall_bar_shift
    cfg = _cfg()

    class Elsewhere:
        def find(self, _name):
            return (cfg.buttons["wall_more"][0] - WALL_BAR_PITCH - WALL_BAR_PITCH / 2, 0.15)

    assert _wall_bar_shift(Elsewhere(), cfg) == 0.0


def test_the_click_is_never_sent_over_the_blue_item_button(monkeypatch):
    """The live bar has a blue 'upgrade with an item' button right of the elixir one, four pixels from where an
    unshifted elixir click would land. Whatever the layout says, the spot is checked against the pixels."""
    import cv2
    from pathlib import Path
    frame = cv2.imread(str(Path(__file__).parent / "fixtures" / "ui" / "wall_bar_six_buttons.png"))
    cfg = _cfg()
    cfg.buttons["wall_up_gold"] = (0.540, 0.809)
    cfg.buttons["wall_up_elixir"] = (0.661, 0.809)      # the calibrated place: next to the blue button in this layout
    monkeypatch.setattr(vision, "cost_is_red", lambda _f, _r: False)

    class OnTheBar(FakeScreen):
        def grab(self):
            shown = frame.copy()                       # the real bar, with a price that grows as walls are added and stops
            since_more = self.click_names[len(self.click_names) - self.click_names[::-1].index("wall_more"):] if "wall_more" in self.click_names else []
            adds = sum(1 for n in since_more if n == "wall_add1")     # walls added in the panel opened last
            for x0, x1 in ((0.30, 0.50), (0.60, 0.80)):              # the gold and the elixir price
                shown[int(0.70 * 729):int(0.75 * 729), int(x0 * 1296):int(x1 * 1296)] = (min(adds, 4) * 40) % 256
            return shown

    scr = OnTheBar(has_templates={"wall_panel": True, "walls_dialog": True},
                   find_templates={"confirm_upgrade": (0.5, 0.9), "wall_coin": (0.540 + COIN_DX, 0.725)})
    logs = []
    upgrade_walls(scr, cfg, logs.append, lambda: None, _nop_sleep)
    assert (0.661, 0.809) not in scr.clicks
    assert any("boton de mejorar con objeto" in m for m in logs), logs
    assert (0.540, 0.809) in scr.clicks                 # the gold button is clear of it and is pressed


class ScheduleScreen(FakeScreen):
    """The price region follows `schedule[adds]` (the last value repeats): a number each time it differs."""

    def __init__(self, schedule, **kw):
        super().__init__(**kw)
        self.schedule = schedule

    def grab(self):
        import numpy as np
        frame = np.zeros((729, 1296, 3), np.uint8)
        adds = sum(1 for n in self.click_names if n == "wall_add1")
        value = self.schedule[min(adds, len(self.schedule) - 1)]
        frame[int(0.70 * 729):int(0.75 * 729), int(0.30 * 1296):int(0.50 * 1296)] = (value * 3) % 256
        return frame


def test_one_look_at_an_unchanged_price_is_not_the_cap(monkeypatch):
    """A slow redraw can show the same price once; the walls added next must still be added."""
    monkeypatch.setattr(vision, "cost_is_red", lambda _f, _r: False)
    scr = ScheduleScreen([0, 1, 2, 2, 3, 4, 5, 5, 5, 5], has_templates={"wall_panel": True, "walls_dialog": True},
                         find_templates={"confirm_upgrade": (0.5, 0.9)})
    upgrade_walls(scr, _cfg(), lambda s: None, lambda: None, _nop_sleep)
    assert scr.click_names.count("wall_add1") >= 8


def test_a_price_that_never_moves_and_is_payable_upgrades_the_one_wall(monkeypatch):
    """'+1' adds nothing when only the selected wall is left (or only one can be paid): the price is not red, so
    that wall is upgraded. Skipping it would pick the same level from the list for ever."""
    monkeypatch.setattr(vision, "cost_is_red", lambda _f, _r: False)
    scr = ScheduleScreen([7], has_templates={"wall_panel": True, "walls_dialog": True},
                         find_templates={"confirm_upgrade": (0.5, 0.9)})
    assert upgrade_walls(scr, _cfg(), lambda _m: None, lambda: None, _nop_sleep) is True
    assert "wall_up_gold" in scr.click_names and "wall_remove" not in scr.click_names


# -- walls from the Construir list ---------------------------------------------------------------

import numpy as np

from cocmacro.upgrades import NAME_DY, ROW_PITCH, WALL_ROW, _select_cheapest_wall

FILTER_POS = {"hero": (0.10, 0.20), "permanent": (0.10, 0.30), "cost_min": (0.10, 0.40),
              "gold": (0.50, 0.20), "elixir": (0.50, 0.30), "dark": (0.50, 0.40)}
BAR = (0.6 - 0.0805, 0.6)            # where 'Marcar fila' sits on the wall bar of the test config


class ListScreen(FakeScreen):
    """The Construir list as the game draws it: filters that toggle when pressed, a list per resource filter
    that scrolls by pages, rows that are wall rows, and the wall bar once a wall row was tapped and the menu closed."""

    def __init__(self, elixir=(((0.795, 0.30),),), gold=(((0.795, 0.40),),), on=(), stuck=(), panel=True, **kw):
        super().__init__(**kw)
        self.pages = {"elixir": elixir, "gold": gold}
        self.on, self.stuck, self.panel = set(on), set(stuck), panel
        self.page, self.drags, self.tapped, self.selected = 0, [], [], False
        self.at_tap: set[str] = set()

    def _resource(self):
        return "elixir" if "elixir" in self.on else "gold" if "gold" in self.on else None

    def _rows(self):
        res = self._resource()
        return self.pages[res][self.page] if res else ()

    def grab(self):
        res = self._resource()
        return np.full((100, 100, 3), {None: 0, "elixir": 60, "gold": 120}[res] + 10 * min(self.page, 7), dtype=np.uint8)

    def click(self, x, y):
        super().click(x, y)
        for key, pos in FILTER_POS.items():
            if (x, y) == pos and key not in self.stuck:
                before = self._resource()
                self.on ^= {key}
                if self._resource() != before:
                    self.page = 0
        if (x, y) in self._rows():
            self.tapped.append((x, y))
            self.at_tap = set(self.on)
            self.selected = True

    def drag(self, x0, y0, x1, y1):
        self.drags.append((x0, y0, x1, y1))
        if self._resource() and self.page + 1 < len(self.pages[self._resource()]):
            self.page += 1

    def find_all(self, template):
        return list(self._rows()) if template == WALL_ROW and self._menu_open else []

    @staticmethod
    def _filter(template):
        key = template[len("filter_"):]
        return key.removesuffix("_on"), key.endswith("_on")

    def _is_filter(self, template):
        return template.startswith("filter_") and self._filter(template)[0] in FILTER_POS

    def has(self, template):
        if self._is_filter(template):
            base, wanted_on = self._filter(template)
            return (base in self.on) == wanted_on
        return super().has(template)

    def find(self, template):
        if self._is_filter(template):
            return FILTER_POS[self._filter(template)[0]] if self.has(template) else None
        if template == "wall_panel":
            return BAR if self.selected and not self._menu_open and self.panel else None
        return super().find(template)


def _select(scr, cfg=None):
    logs = []
    result = _select_cheapest_wall(scr, cfg or _busy_cfg(), logs.append, lambda: None, _nop_sleep)
    return result, logs


def test_a_wall_row_in_sight_is_tapped_on_its_name_and_the_menu_closed(real_select):
    scr = ListScreen()
    result, _ = _select(scr)
    n = scr.click_names
    assert result == "selected"
    assert n[:3] == ["build", "tab_builders", "filter"] and n[-1] == "build_close"
    assert n.count("filter") == 2 and n[-2] == "(0.795,0.300)"
    assert scr.tapped == [(0.795, 0.30)] and scr.drags == []
    assert all(x < 0.86 for x, _y in scr.tapped)                  # never the price column
    assert scr.at_tap == {"elixir", "cost_min"}                   # Heroe / Permanente / other resources off
    assert not scr._menu_open and not scr.filter_without_menu


def test_no_wall_row_in_either_list_taps_nothing_and_closes_the_menu(real_select):
    scr = ListScreen(elixir=((),), gold=((),))
    result, logs = _select(scr)
    assert result == "none" and scr.tapped == [] and not scr._menu_open
    assert any("No hay muros" in m for m in logs) and not scr.filter_without_menu
    assert scr.click_names[-1] == "build_close"


def test_a_menu_that_never_opens_presses_nothing_else(real_select):
    scr = ListScreen(has_templates={"menu_close_x": False})
    result, logs = _select(scr)
    assert result == "failed" and scr.click_names == ["build"]
    assert not scr.filter_without_menu and any("no se abrio" in m for m in logs)


def _walls_screen(**kw):
    return ListScreen(has_templates={"confirm_upgrade": True, "walls_dialog": True},
                      find_templates={"confirm_upgrade": (0.5, 0.9)}, **kw)


def _cost_tracker(monkeypatch, cfg):
    counters = {"gold": 0, "elixir": 0}

    def tracker(_frame, region):
        for res in counters:
            if _inside(region, cfg.regions[f"wall_cost_{res}"]):
                counters[res] += 1
                return counters[res] == 3
        return False
    monkeypatch.setattr(vision, "cost_is_red", tracker)
    monkeypatch.setattr(vision, "region_crop", lambda _f, _r: None)


def test_walls_from_the_list_run_the_bar_flow_without_zoom_or_colour_search(real_select, monkeypatch):
    cfg = _busy_cfg()
    _cost_tracker(monkeypatch, cfg)
    monkeypatch.setattr(upgrades, "MAX_LEVEL_PASSES", 1)
    scr = _walls_screen()
    calls = []
    scr.zoom_out = lambda: calls.append("zoom")
    scr.wall_spot = lambda: calls.append("spot")
    assert upgrade_walls(scr, cfg, lambda s: None, lambda: None, _nop_sleep) is True
    n = scr.click_names
    assert calls == [] and "wall_spot" not in n
    assert "wall_more" in n and "wall_add1" in n and "wall_up_gold" in n and "wall_up_elixir" in n
    assert not scr.filter_without_menu and not scr._menu_open


def test_failed_list_selection_falls_back_to_zoom_and_the_colour_search(monkeypatch):
    monkeypatch.setattr(vision, "cost_is_red", lambda _f, _r: True)
    scr = FakeScreen(has_templates={"wall_panel": True})
    calls = []
    scr.zoom_out = lambda: calls.append("zoom")
    scr.wall_spot = lambda: calls.append("spot") or (0.61, 0.22)
    upgrade_walls(scr, _cfg(), lambda s: None, lambda: None, _nop_sleep)
    assert calls[:2] == ["zoom", "spot"] and scr.clicks[0] == (0.61, 0.22)


# -- busy / surplus: wall rows are not upgrades, resource filters are cleared -----------------------

def test_busy_skips_a_wall_row_and_presses_the_next_one(monkeypatch):
    scr = _HeroScreen()
    scr._find_all = {WALL_ROW: [(0.795, ROW[1] + NAME_DY)]}
    ok, _ = _run(monkeypatch, scr)
    assert ok is True
    assert ROW not in scr.clicks and (ROW[0], ROW[1] + ROW_PITCH) in scr.clicks



@pytest.mark.parametrize("fixture, gold_x, remove_x", [
    ("wall_bar_without_plus_ten.png", 0.501, 0.339),        # level 13, two walls left: no '+10'
    ("wall_bar_with_plus_ten.png", 0.541, 0.299),           # level 14: other artwork, six buttons
    ("wall_bar_two_selected.png", 0.541, 0.299),            # level 15, two walls marked: the label is white
])
def test_the_multi_wall_bar_is_read_from_the_screen(fixture, gold_x, remove_x):
    """Real captures (2026-11-27)."""
    frame = cv2.imread(str(Path(__file__).parent / "fixtures" / "ui" / fixture))

    class Captured(FakeScreen):
        def find(self, template):
            found = templates.score(frame, template, defaults.DIR)
            return found[1] if found and found[0] >= templates.threshold_for(template) else None

    price = defaults.REGIONS["wall_cost_gold"]
    coin = _bar_button(Captured(), ("wall_coin",), (price[1] + price[3]) / 2, _nop_sleep)
    take = _bar_button(Captured(), WALL_TAKE_ONE, defaults.BUTTONS["wall_remove"][1], _nop_sleep)
    assert coin[0] - COIN_DX == pytest.approx(gold_x, abs=0.004) and take[0] == pytest.approx(remove_x, abs=0.004)
    drop = _bar_button(Captured(), ("wall_drop",), coin[1], _nop_sleep)
    assert drop[0] - coin[0] == pytest.approx(WALL_BAR_PITCH, abs=0.004)


def test_a_bar_without_an_elixir_button_never_gets_the_elixir_click(monkeypatch):
    """Walls below level 9 only take gold: right of the gold button is the village (or the item button), whose
    still pixels look like a price that never moves."""
    monkeypatch.setattr(vision, "cost_is_red", lambda _f, _r: False)
    monkeypatch.setattr(vision, "region_crop", lambda _f, _r: np.zeros((4, 4, 3), dtype=np.uint8))
    monkeypatch.setattr(vision, "region_changed", lambda _a, _b: False)
    scr = FakeScreen(has_templates={"wall_panel": True}, find_templates={"wall_drop": None})
    upgrade_walls(scr, _cfg(), lambda s: None, lambda: None, _nop_sleep)
    assert "wall_up_gold" in scr.click_names and "wall_up_elixir" not in scr.click_names


def test_a_bar_that_is_not_recognised_gets_no_click(monkeypatch):
    scr = FakeScreen(has_templates={"wall_panel": True}, find_templates={"wall_coin": None, "wall_take_one": None})
    logs = []
    assert upgrade_walls(scr, _cfg(), logs.append, lambda: None, _nop_sleep) is False
    assert not {"wall_add1", "wall_remove", "wall_up_gold", "wall_up_elixir"} & set(scr.click_names)
    assert any("No reconozco los botones" in m for m in logs)


def test_expensive_leaves_the_pets_tab_alone(monkeypatch):
    scr = _ExpensiveScreen()
    cfg = _busy_cfg()
    monkeypatch.setattr(vision, "free_count", lambda _f, r: 1 if r == cfg.regions["tab_count_pets"] else 0)
    monkeypatch.setattr(vision, "cost_is_red", lambda _f, _r: False)
    assert upgrade_busy(scr, cfg, lambda _s: None, lambda: None, _nop_sleep, expensive=True) is False
    assert scr.confirms == 0 and not scr.max_on
