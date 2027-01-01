"""The game update of 2026-12-29: a chest on the Batalla button, and after a battle 'Reclamar' instead of
'Volver', which opens a chest to tap and then a 'Continuar'."""
import threading

import cv2
import numpy as np
import pytest

from cocmacro import config, defaults, game, templates, winctl

PLACES = {"card_tap": (662, 103), "card_sword": (666, 634), "battle_chest": (45, 669), "battle_scroll": (70, 653), "chest_claim": (645, 627), "chest_hammer": (555, 613),
          "chest_continue": (659, 642)}


def _screen(name=None):
    frame = np.zeros((729, 1296, 3), dtype=np.uint8)
    if name:
        image = cv2.imread(str(defaults.DIR / f"{name}.png"))
        h, w = image.shape[:2]
        cx, cy = PLACES[name]
        frame[cy - h // 2:cy - h // 2 + h, cx - w // 2:cx - w // 2 + w] = image
    return frame


def _game(monkeypatch, screens):
    """A game whose window shows screens[0]; every click moves on to the next screen."""
    clicks = []

    def click(win, x, y, **_):
        clicks.append((x, y))
        if len(screens) > 1:
            screens.pop(0)
        return True

    monkeypatch.setattr(game.frames, "grab", lambda win: screens[0])
    monkeypatch.setattr(winctl, "click", click)
    monkeypatch.setattr(game.time, "sleep", lambda s: None)
    cfg = config.Config()
    cfg.buttons = dict(defaults.BUTTONS)
    return game.RealGame(None, cfg, None, threading.Event(), defaults.DIR), clicks


@pytest.mark.parametrize("screen, shown", [("home", "battle_chest"), ("results", "chest_claim")])
def test_the_new_screens_are_recognised(monkeypatch, screen, shown):
    g, _ = _game(monkeypatch, [_screen(shown)])
    assert g.screen_is(screen) is True


def test_the_chest_button_counts_as_the_battle_button_everywhere():
    """builder_base and upgrades ask for 'battle' by name."""
    assert templates.match(_screen("battle_chest"), "battle", defaults.DIR)
    assert not templates.match(_screen(), "battle", defaults.DIR)


def test_the_scroll_button_counts_as_the_battle_button(monkeypatch):
    """2027-01-01: the sword gave way to a scroll with a shield."""
    g, _ = _game(monkeypatch, [_screen("battle_scroll")])
    assert g.screen_is("home") is True
    assert templates.match(_screen("battle_scroll"), "battle", defaults.DIR, at=(0.09, 0.86))
    assert not templates.match(_pasted("battle_scroll", 400, 400), "battle", defaults.DIR)


def test_the_card_is_tapped_until_continue_and_the_village_is_back(monkeypatch):
    """2027-01-01: 'Toca', then two more taps with a sword each, then 'Continuar'."""
    g, clicks = _game(monkeypatch, [_screen("card_tap"), _screen("card_sword"), _screen("card_sword"),
                                    _screen("chest_continue"), _screen("battle_chest")])
    assert g.dismiss_popup() is True
    assert len(clicks) == 4
    assert clicks[0] == pytest.approx((0.515, 0.49), abs=0.02)
    assert clicks[-1] == pytest.approx((0.508, 0.881), abs=0.02)


@pytest.mark.parametrize("name", ["card_tap", "card_sword"])
def test_a_card_picture_away_from_its_place_is_not_pressed(monkeypatch, name):
    g, clicks = _game(monkeypatch, [_pasted(name, 300, 300)])
    assert g.dismiss_popup() is False
    assert clicks == []


def test_leaving_the_results_opens_the_chest_and_returns_to_the_village(monkeypatch):
    screens = [_screen("chest_claim"), _screen("chest_hammer"), _screen("chest_hammer"), _screen(),
               _screen("chest_continue"), _screen("battle_chest")]
    g, clicks = _game(monkeypatch, screens)
    # the blank look between the chest and its reward is not clicked: the screen changes by itself
    looks = {"n": 0}

    def grab(win):
        if len(screens) == 3:
            looks["n"] += 1
            if looks["n"] > 1:
                screens.pop(0)
        return screens[0]

    monkeypatch.setattr(game.frames, "grab", grab)
    assert g.click_button("back") is True
    assert len(clicks) == 4                                  # Reclamar, two chest taps, Continuar
    assert clicks[0] == pytest.approx(defaults.BUTTONS["back"], abs=0.02)
    assert clicks[-1] == pytest.approx((0.508, 0.881), abs=0.02)
    assert screens == [screens[0]] and templates.match(screens[0], "battle", defaults.DIR)


def test_the_old_results_button_is_pressed_once(monkeypatch):
    g, clicks = _game(monkeypatch, [_screen(), _screen()])
    g.click_button("back")
    assert len(clicks) == 1


def _pasted(name, cx, cy):
    frame = _screen()
    image = cv2.imread(str(defaults.DIR / f"{name}.png"))
    h, w = image.shape[:2]
    frame[cy - h // 2:cy - h // 2 + h, cx - w // 2:cx - w // 2 + w] = image
    return frame


def test_each_picture_is_checked_at_its_own_place_not_at_the_calibrated_one():
    """A user's sword button calibrated a little aside must not hide the chest drawn in the corner."""
    assert templates.match(_screen("battle_chest"), "battle", defaults.DIR, at=(0.09, 0.86))


@pytest.mark.parametrize("name", ["chest_continue", "chest_hammer"])
def test_a_chest_picture_away_from_its_place_is_not_pressed(monkeypatch, name):
    g, clicks = _game(monkeypatch, [_pasted(name, 200, 200)])
    g.dismiss_popup()
    assert clicks == []
