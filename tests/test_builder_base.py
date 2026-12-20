"""Builder Base farming: recognition on real captures and the visit's flow on a fake screen."""
import contextlib
from pathlib import Path

import cv2
import numpy as np
import pytest

from cocmacro import builder_base as bb, defaults, templates
from cocmacro.config import Config

FIX = Path(__file__).parent / "fixtures" / "ui"


@pytest.mark.parametrize("fixture, name", [("bb_village", "bb_home"), ("bb_battle", "bb_attacker"),
                                           ("bb_result", "bb_back"), ("bb_boat_home", "boat"),
                                           ("bb_boat_main", "boat"), ("bb_boat_far", "boat_far")])
def test_builder_base_screens_are_recognised(fixture, name):
    """Real captures (2026-11-27), other than the ones the templates were cut from."""
    assert templates.match(cv2.imread(str(FIX / f"{fixture}.png")), name, defaults.DIR)


def test_the_main_village_is_not_taken_for_the_builder_base():
    frame = cv2.imread(str(FIX / "village_no_menu.png"))
    assert not any(templates.match(frame, n, defaults.DIR)
                   for n in ("bb_home", "bb_search", "bb_attacker", "bb_back", "bb_cart_window", "boat"))


class World:
    """The two villages and the screens of an attack, as the bot sees and presses them."""

    def __init__(self, boat=(0.32, 0.63), star=False, battle_polls=3):
        self.at, self.clicks, self.drags, self.boat = "main", [], 0, boat
        self.star, self.battle_polls, self.left, self.attacks = star, battle_polls, 0, 0
        self.pending, self.card, self.red = set(), None, set()
        self.collect_closes, self.stuck_boat = False, False

    def grab(self):
        frame = np.zeros((729, 1296, 3), dtype=np.uint8)
        if self.at == "battle":
            for slot in self.pending:                      # a waiting card has a blue body
                cx = int(bb.CARD_X[slot] * 1296)
                frame[640:680, cx - 37:cx + 37] = (230, 140, 50)
        return frame

    def zoom_out(self):
        pass

    def drag(self, *_):
        self.drags += 1
        self.boat = (0.5, 0.5)

    def has(self, name):
        if name == "bb_attacker":
            if self.at == "battle":
                self.left -= 1
                if self.left <= 0:
                    self.at = "result"
            return self.at in ("battle", "result")
        return name == {"main": "battle", "bb": "bb_home", "panel": "bb_search", "result": "bb_back",
                        "star": "bb_star_ok", "cart": "bb_cart_window"}.get(self.at)

    def find(self, name):
        if name == "boat":
            return self.boat if self.at in ("main", "bb") and name == "boat" else None
        if name in ("bb_cart", "bb_cart_body", "bb_cart_small"):
            if name == "bb_cart_small":
                return (0.67, 0.13) if getattr(self, "small_cart", False) and self.at == "bb" else None
            if getattr(self, "small_cart", False):
                return None
            return (0.67, 0.13) if self.at == "bb" else None
        if not self.has(name):
            return None
        return {"bb_search": (0.744, 0.654), "bb_back": (0.5, 0.84)}[name]

    def click(self, x, y):
        self.clicks.append((x, y))
        here = self.at
        if here in ("main", "bb") and (x, y) == self.boat and not self.stuck_boat:
            self.at = "bb" if here == "main" else "main"
        elif here == "bb" and x < 0.12:
            self.at = "panel"
        elif here == "bb" and (x, y) == (0.67, 0.13):
            self.at = "cart"
        elif here == "panel" and (x, y) == (0.744, 0.654):
            self.at, self.left, self.pending, self.card = "battle", self.battle_polls, set(range(1, 7)), None
        elif here == "battle" and y == bb.CARD_Y:
            self.card = bb.CARD_X.index(x)
        elif here == "battle" and (x, y) not in self.red:
            self.pending.discard(self.card)
        elif here == "result" and (x, y) == (0.5, 0.84):
            self.attacks += 1
            self.at = "star" if self.star else "bb"
        elif here == "star" and (x, y) == bb.STAR_OK:
            self.star, self.at = False, "bb"
        elif here == "cart" and (x, y) == bb.CART_X:
            self.at = "bb"
        elif here == "cart" and (x, y) == bb.CART_COLLECT and self.collect_closes:
            self.at = "bb"


def _farm(world, full=lambda: False, **kw):
    cfg = Config()
    cfg.buttons.update(defaults.BUTTONS)
    return bb.farm(world, cfg, full, lambda m: None, lambda: None, lambda s: None, **kw)


def test_a_visit_attacks_collects_and_sails_back():
    world = World(star=True)
    assert _farm(world) == "ok"
    assert world.attacks == bb.VISIT_ATTACKS and world.at == "main"
    assert bb.CART_COLLECT in world.clicks and bb.STAR_OK in world.clicks


def test_a_visit_ends_without_attacking_when_the_gold_is_full():
    world = World()
    assert _farm(world, full=lambda: True) == "full" and world.attacks == 0 and world.at == "main"


@pytest.mark.parametrize("fail_at, outcome", [(None, "full"), (bb.VISIT_ATTACKS + 2, "ok"), (1, "failed")])
def test_farming_only_the_night_village_never_sails_home_between_batches(fail_at, outcome, monkeypatch):
    """Live: every VISIT_ATTACKS attacks the night-only bot sailed home and back, about a minute each time."""
    world, trips = World(), []

    def attack(*_):
        if fail_at == world.attacks + 1:
            return False
        world.attacks += 1
        return True

    real_sail = bb._sail
    monkeypatch.setattr(bb, "attack", attack)
    monkeypatch.setattr(bb, "_sail", lambda scr, arrive, *a: trips.append(arrive) or real_sail(scr, arrive, *a))
    assert _farm(world, full=lambda: world.attacks >= 2 * bb.VISIT_ATTACKS, stay=True) == outcome
    assert trips == ["bb_home"] and world.at == "bb"             # there once, and it never sails back
    assert world.attacks == (2 * bb.VISIT_ATTACKS if fail_at is None else fail_at - 1)
    assert world.clicks.count(bb.CART_COLLECT) >= (fail_at is None) * 2        # the cart after every batch


def test_spend_runs_before_the_attacks_and_before_the_cart():
    spent = []
    _farm(World(), spend=lambda: spent.append(1))
    assert len(spent) == 2


def test_stage_two_zooms_out_again_before_dropping_its_cards():
    """Live: stage 2 is a new base with the camera back in, so fixed drop points missed. New cards after a pause
    zoom out first; drops that did not take (no pause) do not."""
    class TwoStages(World):
        zooms = 0

        def zoom_out(self):
            self.zooms += self.at == "battle"             # the camera resets of the village do not count

        def has(self, name):
            if name == "bb_attacker" and self.at == "battle" and not self.pending and not getattr(self, "stage2", False):
                self.quiet_polls = getattr(self, "quiet_polls", 0) + 1
                if self.quiet_polls == 14:                 # stage 1 is over: two more cards turn blue
                    self.stage2, self.pending = True, {7, 8}
            return super().has(name)

    world = TwoStages(battle_polls=40)
    assert _farm(world) == "ok"
    assert world.zooms == bb.VISIT_ATTACKS + 1          # one per attack start, plus stage 2 of the first one


def test_a_lost_press_of_batalla_is_pressed_again():
    """Live: right after the previous result the first press of Batalla did nothing and the visit failed."""
    class Lossy(World):
        lost = False

        def click(self, x, y):
            if self.at == "bb" and x < 0.12 and not self.lost:
                self.lost = True
                self.clicks.append((x, y))
                return
            super().click(x, y)

    world = Lossy()
    assert _farm(world) == "ok" and world.attacks == bb.VISIT_ATTACKS


def test_troops_are_dropped_in_one_held_burst_by_key():
    """Live (0.19.1, two accounts): card by card with a wait after each, a night deployment crawled."""
    events = []

    class Burst:
        waiting = {1, 2, 3}

        def has(self, name):
            return name == "bb_attacker"

        def grab(self):
            frame = np.zeros((729, 1296, 3), dtype=np.uint8)
            for slot in self.waiting:
                cx = int(bb.CARD_X[slot] * 1296)
                frame[640:680, cx - 37:cx + 37] = (230, 140, 50)
            return frame

        @contextlib.contextmanager
        def held(self):
            events.append("held")
            yield True
            events.append("free")

        def press(self, key):
            events.append(key)
            self.card = key

        def tap(self, x, y):
            self.waiting.discard(int(self.card) if self.card.isdigit() else 0)

    bb._deploy(Burst(), [1, 2, 3], 0, lambda: None, lambda s: None)
    assert events == ["held", "q", "1", "2", "3", "free"]


def test_a_card_whose_art_fills_the_body_still_counts_as_waiting():
    """Live: the P.E.K.K.A leaves little blue around it; only the left edge of its card is free."""
    frame = np.zeros((729, 1296, 3), dtype=np.uint8)
    cx = int(bb.CARD_X[6] * 1296)
    frame[658:674, cx - 36:cx - 26] = (230, 140, 50)       # the left edge of the body
    assert bb.waiting_cards(frame) == [6]


def test_a_visit_that_spent_the_full_gold_is_not_reported_full():
    """Live: the walls spent the gold and the bot still waited five minutes as if the storage were full."""
    gold = {"full": True}
    assert _farm(World(), full=lambda: gold["full"], spend=lambda: gold.update(full=False)) == "ok"


def test_a_boat_under_the_resource_bars_is_not_pressed():
    """Live: in the Builder Base the boat can sit under the gem '+'; the camera is moved first."""
    world = World(boat=(0.86, 0.18))
    assert _farm(world, full=lambda: True) == "full" and (0.86, 0.18) not in world.clicks and world.drags >= 1


def test_a_boat_low_in_the_main_village_is_pressed():
    """Live 2026-12-20: in a village whose boat sits at the bottom left (y 0.88) the sail failed for ever: it was out of
    the area where a boat may be tapped, though the template matched at 0.80."""
    world = World(boat=(0.243, 0.878))
    _farm(world, full=lambda: True)
    assert (0.243, 0.878) in world.clicks


def test_a_boat_match_on_the_batalla_button_is_not_pressed():
    """The low area starts right of the Batalla button (centre 0.075, edge 0.10)."""
    world = World(boat=(0.12, 0.88))
    _farm(world, full=lambda: True)
    assert (0.12, 0.88) not in world.clicks


def test_cart_is_found_when_only_small_template_matches():
    world = World()
    world.small_cart = True
    assert _farm(world, full=lambda: True) == "full"
    assert (0.67, 0.13) in world.clicks


def test_drop_points_never_reach_the_potion_buttons_or_the_battle_hud():
    for x, y in bb.DROPS:
        assert y <= 0.69 and not (x < 0.12 and y > 0.70) and not (x > 0.85 and 0.58 < y < 0.69)


def test_waiting_cards_are_read_from_a_real_troop_bar():
    """Stage 2 (2026-11-27): cards 4 and 5 (survivors) and 8 (new) wait; the others are out or dead."""
    assert bb.waiting_cards(cv2.imread(str(FIX / "bb_cards.png"))) == [4, 5, 8]


def test_every_troop_is_dropped_even_when_points_fall_in_the_red_zone():
    world = World(battle_polls=60)
    world.red = set(bb.DROPS[::2])                       # half of the points refuse the troop
    cfg = Config()
    cfg.buttons.update(defaults.BUTTONS)
    world.at = "bb"
    assert bb.attack(world, cfg, lambda m: None, lambda: None, lambda s: None) is True and not world.pending


def test_settle_closes_what_is_up_without_sailing_home():
    world = World()
    assert bb.settle(world, lambda: None, lambda s: None) is None and world.clicks == []
    world.at = "result"
    assert bb.settle(world, lambda: None, lambda s: None) is True and world.at == "bb"


def test_leave_only_acts_in_the_builder_base():
    world = World()
    assert bb.leave(world, lambda m: None, lambda: None, lambda s: None) is None and world.clicks == []
    world.at = "bb"
    assert bb.leave(world, lambda m: None, lambda: None, lambda s: None) is True and world.at == "main"
    world.at, world.stuck_boat = "bb", True
    assert bb.leave(world, lambda m: None, lambda: None, lambda s: None) is False


def test_the_cart_x_is_not_pressed_once_collecting_closed_the_window():
    """Where the X was, the village shows the elixir bar beside the gem '+'."""
    world = World()
    world.collect_closes = True
    assert _farm(world) == "ok" and bb.CART_COLLECT in world.clicks and bb.CART_X not in world.clicks
