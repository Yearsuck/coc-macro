"""Builder Base walls: the filter popup read by colour and the order the filters are set in."""
import cv2
import numpy as np
import pytest

from cocmacro import bb_walls, defaults, templates
from cocmacro.config import Config

W, H = 1296, 729
BROWN, YELLOW = (60, 100, 150), (40, 200, 250)          # BGR


def _popup(selected=(), open_=True):
    frame = np.full((H, W, 3), (90, 70, 40), dtype=np.uint8)          # scenery: not brown
    if open_:
        x0, y0, x1, y1 = (int(v) for v in (0.40 * W, 0.12 * H, 0.80 * W, 0.62 * H))
        frame[y0:y1, x0:x1] = BROWN
        for name in selected:
            cx, cy = bb_walls.POPUP_BUTTONS[name]
            frame[int(cy * H) - 14:int(cy * H) + 14, int(cx * W) - 70:int(cx * W) + 70] = YELLOW
    return frame


def test_the_popup_is_told_from_the_village():
    assert bb_walls.popup_open(_popup()) and not bb_walls.popup_open(_popup(open_=False))


@pytest.mark.parametrize("selected", [(), ("cost_min",), ("defense", "cost_min", "gold")])
def test_selected_buttons_are_read_by_colour(selected):
    assert bb_walls.selected_buttons(_popup(selected)) == set(selected)


@pytest.mark.parametrize("selected, resource, press", [
    ({"defense", "cost_min"}, "gold", "defense"),     # a type filter hides the walls: off first
    ({"cost_max"}, "gold", "cost_min"),
    ({"cost_min", "gold"}, "elixir", "gold"),         # the other resource off before the wanted one on
    ({"cost_min"}, "elixir", "elixir"),
    ({"cost_min", "elixir"}, "elixir", None),
])
def test_the_next_filter_to_press(selected, resource, press):
    assert bb_walls.wanted_state(selected, resource) == press


class Popup:
    """A popup whose clicks toggle its buttons; a type button also closes it, as the game does."""

    def __init__(self, selected):
        self.selected, self.open, self.pressed = set(selected), False, []

    def grab(self):
        return _popup(self.selected, self.open)

    def click(self, x, y):
        if (x, y) == (0.7595, 0.032):
            self.open = not self.open
            return
        name = next(n for n, c in bb_walls.POPUP_BUTTONS.items() if c == (x, y))
        self.pressed.append(name)
        self.selected ^= {name}
        if name == "cost_min":                       # the two orders exclude each other
            self.selected.discard("cost_max")
        if name in bb_walls.TYPE_BUTTONS:
            self.open = False


def test_filters_are_set_even_when_the_popup_closes_itself():
    scr = Popup({"new", "cost_max", "gold"})
    cfg = Config()
    defaults.apply(cfg, defaults.DIR)
    ok = bb_walls._set_filters(scr, cfg, "elixir", lambda m: None, lambda: None, lambda s: None)
    assert ok and scr.selected == {"cost_min", "elixir"} and not scr.open


def test_builder_base_templates_are_shipped():
    for name in ("bb_wall_row_name", "bb_wall_coin", "bb_wall_drop", "bb_wall_window", "bb_end_title", "bb_end_ok"):
        assert (defaults.DIR / f"{name}.png").exists() and templates.threshold_for(name) <= 0.85


def _window(icon):
    frame = np.full((H, W, 3), (200, 205, 205), dtype=np.uint8)
    frame[int(0.77 * H):int(0.87 * H), int(0.42 * W):int(0.58 * W)] = (40, 200, 90)           # green button
    frame[int(0.78 * H):int(0.86 * H), int(0.54 * W):int(0.575 * W)] = icon
    return frame


@pytest.mark.parametrize("icon, resource, found", [((20, 200, 250), "gold", True),      # a coin on the button
                                                   ((20, 200, 250), "elixir", False),   # not the resource that was asked
                                                   ((200, 60, 170), "elixir", True),
                                                   ((60, 220, 60), "gold", False)])     # a gem: never pressed
def test_the_cost_button_is_only_found_with_the_asked_resource_on_it(icon, resource, found):
    at = bb_walls.cost_button(_window(icon), resource)
    assert (at is not None) is found
    if found:
        assert at == pytest.approx((0.5, 0.82), abs=0.02)


def test_the_cost_button_can_be_read_in_another_area_with_a_smaller_icon_share():
    """The main village's window has its button lower right: same colours, a wider button, a smaller icon share."""
    frame = np.full((H, W, 3), (200, 205, 205), dtype=np.uint8)
    frame[int(0.81 * H):int(0.93 * H), int(0.62 * W):int(0.78 * W)] = (40, 200, 90)
    frame[int(0.84 * H):int(0.90 * H), int(0.745 * W):int(0.76 * W)] = (200, 60, 170)
    area = (0.55, 0.78, 0.90, 0.95)
    assert bb_walls.cost_button(frame, "elixir") is None                  # the default area clips the button
    assert bb_walls.cost_button(frame, "elixir", area, 0.5) is None       # too little of the button shows the icon
    at = bb_walls.cost_button(frame, "elixir", area, 0.05)
    assert at == pytest.approx((0.70, 0.87), abs=0.02)
    assert bb_walls.cost_button(frame, "gold", area, 0.05) is None


def test_rows_are_looked_for_in_every_look_of_the_word():
    """The word 'Muro' is drawn in two looks in the Builder Base list: a hit of either counts, top to bottom."""
    from cocmacro import upgrades

    class Scr:
        hits = {"bb_wall_row_name": [(0.79, 0.45)], "wall_row_name": [(0.79, 0.31)]}

        def find_all(self, name):
            return self.hits[name]

    assert upgrades._rows_of(Scr(), bb_walls.BUILDER_ROW) == [(0.79, 0.31), (0.79, 0.45)]


@pytest.mark.parametrize("free", [None, 0, 1])
def test_the_spare_builder_upgrade_needs_more_than_one_free_builder(monkeypatch, free):
    """Like the main village: one builder is always left; nothing is touched without a spare one."""
    monkeypatch.setattr(bb_walls, "free_builders", lambda scr, cfg: free)

    class Scr:
        def click(self, *_):
            raise AssertionError("nothing may be pressed")

    assert bb_walls.upgrade_surplus(Scr(), Config(), lambda m: None, lambda: None, lambda s: None) is False
