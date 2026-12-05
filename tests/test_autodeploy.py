import cv2
import numpy as np
import pytest

from cocmacro import armybar, autodeploy, config, recorder, redline

TOP = 729 - armybar.STRIP_H


def bar(cards, spent=(), alive=()):
    """A made-up troop bar: cards = {key: right edge}; keys with no learnt letter get a plain card."""
    frame = np.full((729, 1296, 3), 30, dtype=np.uint8)
    glyphs = armybar._glyphs()
    for key, right in cards.items():
        colour = (60, 60, 60) if key in spent else (200, 120, 60)
        frame[TOP + 27:TOP + 124, right - 72:right + 3] = colour
        if key in glyphs:
            g = glyphs[key]
            frame[TOP + 108:TOP + 108 + g.shape[0], right - g.shape[1]:right] = cv2.cvtColor(g, cv2.COLOR_GRAY2BGR)
        if key in alive:
            frame[TOP + 10:TOP + 17, right - 66:right - 6] = (0, 220, 90)
    return frame


ARMY = {"1": 215, "2": 298, "5": 381, "z": 475, "q": 565, "a": 655}


def test_the_bar_is_read_by_its_letters_and_unknown_ones_follow_their_neighbour():
    found = armybar.cards(bar(ARMY))
    assert [(c.key, c.kind) for c in found] == [
        ("1", "troop"), ("2", "troop"), ("3", "troop"), ("z", "siege"), ("q", "hero"), ("a", "spell")]


@pytest.mark.parametrize("spent, alive, key, is_spent, is_on_field", [
    ((), (), "1", False, False),
    (("1",), (), "1", True, True),
    ((), ("q",), "q", False, True),
])
def test_card_states(spent, alive, key, is_spent, is_on_field):
    card = armybar.Card(key, armybar._kind(key), ARMY[key])
    frame = bar(ARMY, spent, alive)
    assert armybar.spent(frame, card) is is_spent
    assert armybar.on_field(frame, card) is is_on_field


class FakeBar:
    def __init__(self, needs):
        self.left, self.selected, self.pressed, self.taps = dict(needs), None, [], 0

    def grab(self):
        return bar(ARMY, spent=[k for k, n in self.left.items() if (k.isdigit() or k in 'asdf') and n <= 0],
                   alive=[k for k, n in self.left.items() if k in 'zqwer' and n <= 0])

    def press(self, key):
        self.selected = key
        self.pressed.append(key)
        return True

    def tap(self, x, y):
        self.taps += 1
        if self.selected in self.left:
            self.left[self.selected] -= 1
        return True


def test_troops_then_siege_and_heroes_pressed_once_then_spells_towards_the_centre():
    scr = FakeBar({"1": 9, "2": 3, "z": 2, "q": 1, "a": 4})
    waits = []
    assert autodeploy.deploy(scr, lambda m: None, lambda: None, waits.append, lambda: True) is True
    assert all(n <= 0 for n in scr.left.values())
    assert scr.pressed.count("z") == 1 and scr.pressed.count("q") == 1 and scr.pressed.count("a") == 1
    assert scr.pressed.index("2") < scr.pressed.index("z") < scr.pressed.index("q") < scr.pressed.index("a")
    assert waits.count(0.5) == autodeploy.SPELL_DELAY_S * 2


def test_the_drops_go_all_round_and_the_spells_land_inside_the_ring():
    xs, ys = [p[0] for p in autodeploy.RING], [p[1] for p in autodeploy.RING]
    assert min(xs) < 0.2 and max(xs) > 0.8 and min(ys) < 0.15 and max(ys) > 0.65
    assert all(a != b for a, b in zip(autodeploy.RING, autodeploy.RING[1:]))
    assert len({autodeploy.spell_spot(i) for i in range(8)}) == 8
    for i in range(12):
        x, y = autodeploy.spell_spot(i)
        assert 0.3 < x < 0.72 and 0.27 < y < 0.6


def test_an_unreadable_bar_touches_nothing():
    scr = FakeBar({})
    scr.grab = lambda: np.zeros((729, 1296, 3), dtype=np.uint8)
    assert autodeploy.deploy(scr, lambda m: None, lambda: None, lambda s: None, lambda: True) is False
    assert scr.taps == 0 and scr.pressed == []


def test_the_automatic_choice_is_offered_without_any_recording(tmp_path):
    assert recorder.choices(tmp_path) == [recorder.AUTO]
    assert recorder.load_recording(recorder.AUTO, tmp_path).events == []


def test_drops_go_just_outside_the_red_line_and_none_without_it():
    frame = np.full((729, 1296, 3), (40, 170, 90), dtype=np.uint8)
    assert redline.drop_points(frame, autodeploy.EDGE) == []
    cx, cy, a, b = 648, 306, 300, 225                        # a diamond along the isometric diagonals
    corners = np.array([(cx - a, cy), (cx, cy - b), (cx + a, cy), (cx, cy + b)], dtype=np.int32)
    colour = cv2.cvtColor(np.uint8([[[20, 215, 190]]]), cv2.COLOR_HSV2BGR)[0, 0].tolist()
    cv2.polylines(frame, [corners], True, colour, 2)
    points = redline.drop_points(frame, autodeploy.EDGE)
    assert len(points) >= redline.MIN_SECTORS
    assert not any(redline.over_buttons(x, y) for x, y in points)
    outside = [abs(x * 1296 - cx) / a + abs(y * 729 - cy) / b > 1.0 for x, y in points]
    assert all(outside)


@pytest.mark.parametrize("size", range(12, 37))
def test_every_point_of_a_ring_of_any_length_is_used_before_one_repeats(size):
    ring = [(i, i) for i in range(size)]
    assert len({autodeploy.ring_point(t, ring) for t in range(size)}) == size


def test_nothing_is_tapped_once_the_battle_is_over_or_when_a_key_is_not_taken():
    over = FakeBar({"1": 9})
    over.tap = lambda x, y: setattr(over, "taps", over.taps + 1) or False      # dropped: another account held input
    state = iter([True, True, True])  # the bar, the first card, after getting the channel
    autodeploy.deploy(over, lambda m: None, lambda: None, lambda s: None, lambda: next(state, False))
    assert over.taps == 1
    deaf = FakeBar({"1": 9, "z": 1, "a": 1})
    deaf.press = lambda key: False
    autodeploy.deploy(deaf, lambda m: None, lambda: None, lambda s: None, lambda: True)
    assert deaf.taps == 0


def test_a_recording_cannot_take_the_automatic_name(tmp_path):
    rec = recorder.Recording(recorder.AUTO, 1.78, [])
    recorder.save_recording(rec, tmp_path)
    assert rec.name != recorder.AUTO and recorder.list_recordings(tmp_path) == [rec.name]


def test_a_new_account_deploys_automatically_and_a_recording_stays_selectable():
    assert config.Config().deployment == recorder.AUTO


@pytest.mark.parametrize("keys, ok", [("1 2 q a", True), ("s d a", False), ("1 s d s", False)])
def test_only_a_plausible_bar_is_deployed(keys, ok):
    bar_ = [armybar.Card(k, armybar._kind(k), i * 83) for i, k in enumerate(keys.split())]
    assert armybar.plausible(bar_) is ok


def test_nothing_is_touched_when_there_is_no_battle_on_screen():
    scr = FakeBar({"1": 9})
    assert autodeploy.deploy(scr, lambda m: None, lambda: None, lambda s: None, lambda: False) is False
    assert scr.taps == 0 and scr.pressed == []


def test_a_misread_red_line_ends_at_the_map_edge(monkeypatch):
    inside = [(0.5, 0.4 + i / 1000) for i in range(20)]
    monkeypatch.setattr(redline, "drop_points", lambda frame, field: inside)

    class Refusing(FakeBar):
        def tap(self, x, y):
            return super().tap(x, y) if (x, y) not in inside else True

    scr = Refusing({"1": 4, "q": 1})
    autodeploy.deploy(scr, lambda m: None, lambda: None, lambda s: None, lambda: True)
    assert scr.left["1"] <= 0 and scr.left["q"] <= 0


def test_a_battle_that_ends_while_waiting_for_the_input_gets_no_taps():
    scr = FakeBar({"1": 9})
    looks = iter([True, True, False])      # the bar, the card, then after getting the channel
    autodeploy.deploy(scr, lambda m: None, lambda: None, lambda s: None, lambda: next(looks, False))
    assert scr.taps == 0
