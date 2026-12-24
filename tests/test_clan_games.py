import threading

import numpy as np

from cocmacro import clan_games as cg
from cocmacro.bot import CLAN_STALL, Bot
from cocmacro.challenges import Challenge
from cocmacro.config import Config


def test_score():
    assert cg.parse_score("300/10000") == (300, 10000)
    assert cg.parse_score("0 / 1O000") == (0, 10000)
    assert cg.parse_score("basura") is None


def test_cards_are_found_by_their_green_pill():
    frame = np.zeros((729, 1296, 3), np.uint8)
    for x in (705, 535):
        frame[277:312, x - 68:x + 68] = (60, 220, 80)
    assert cg.cards(frame) == [(535, 229), (705, 229)]


class FakeGame:
    def __init__(self, statuses, same=False):
        self.statuses, self.same, self.builder = list(statuses), same, 0

    def clan_games(self, log, check):
        return self.statuses.pop(0) if len(self.statuses) > 1 else self.statuses[0]

    def same_progress(self, a, b):
        return self.same

    def builder_attack(self, log, check):
        self.builder += 1
        return True

    def screen_is(self, name):
        return False


def run(game):
    lines = []
    Bot(game, Config(village="clan_games"), lines.append, threading.Event(), sleep=lambda s: None).run()
    return lines


def test_attacks_until_the_score_is_full():
    working = cg.Status(0, 300, Challenge("loot", "builder"))
    game = FakeGame([working, working, cg.Status(300, 300)])
    lines = run(game)
    assert game.builder == 2
    assert "Puntuacion maxima: paro" in lines


def test_goes_on_when_a_challenge_does_not_move():
    stuck = cg.Status(0, 300, Challenge("building", "builder"))
    game = FakeGame([stuck] * (CLAN_STALL + 4) + [cg.Status(300, 300)], same=True)
    lines = run(game)
    assert game.builder == CLAN_STALL + 4
    assert sum("no avanza" in line for line in lines) == 1


def test_a_board_that_will_not_open_is_tried_again():
    game = FakeGame([None] * (CLAN_STALL + 4) + [cg.Status(300, 300)])
    assert "Puntuacion maxima: paro" in run(game)


def test_stops_when_the_event_is_gone():
    lines = run(FakeGame([cg.Status(0, 0, over=True)]))
    assert any("ya no estan" in line for line in lines)


def test_an_unreadable_challenge_is_still_attacked():
    working = cg.Status(0, 300, Challenge("loot", "builder"))
    unread = cg.Status(0, 300, unread=True)
    game = FakeGame([working, unread, cg.Status(300, 300)])
    run(game)
    assert game.builder == 2


def test_a_green_button_outside_a_challenge_popup_is_not_start():
    frame = np.zeros((729, 1296, 3), np.uint8)
    frame[450:545, 745:925] = (60, 220, 80)
    assert cg.popup(frame) is None and cg.start_button(frame) is None
    frame[268:310, 570:950] = (40, 200, 230)
    assert cg.popup(frame) is None                  # yellow alone is not enough
    frame[325:420, 570:950] = (220, 232, 232)
    assert cg.start_button(frame) is not None


def test_the_games_window_is_only_closed_when_it_is_open():
    taps = []
    scr = type("S", (), {"click": lambda self, x, y: taps.append((x, y)),
                         "grab": lambda self: np.zeros((729, 1296, 3), np.uint8)})()
    cg.Board(scr, Config(), print, lambda: None, lambda s: None, read_lines=lambda picture: []).close()
    assert taps == []


def test_an_attack_that_fails_is_recovered_from():
    game = FakeGame([cg.Status(0, 300, Challenge("loot", "builder"))] * 2 + [cg.Status(300, 300)])
    game.builder_attack = lambda log, check: False
    lines = run(game)
    assert any("no se pudo hacer" in line for line in lines)


def test_the_score_is_read_without_the_bar_behind_it():
    frame = np.zeros((729, 1296, 3), np.uint8)
    frame[:] = (40, 200, 230)                       # the yellow fill
    frame[650:660, 200:240] = 255                   # the white digits
    seen = []
    scr = type("S", (), {"grab": lambda self: frame})()

    def read(picture):
        seen.append(picture)
        return [("1750/10000", 0, 0)]

    assert cg.Board(scr, Config(), print, lambda: None, lambda s: None, read_lines=read).score() == (1750, 10000)
    assert set(np.unique(seen[0])) == {0, 255}


def test_a_profile_opened_by_a_stray_tap_is_closed_and_the_calendar_tried_again():
    taps = []
    scr = type("S", (), {"click": lambda self, x, y: taps.append((x, y)),
                         "grab": lambda self: np.zeros((729, 1296, 3), np.uint8)})()
    answers = [[("Mi peRfiI", 0, 0), ("INvitaci0NeS7del ctaN", 0, 0)], [("Eventos", 0, 0)]]
    board = cg.Board(scr, Config(), print, lambda: None, lambda s: None, read_lines=lambda picture: answers.pop(0))
    assert board._events() == [("Eventos", 0, 0)]
    assert taps == [cg.EVENTS_BUTTON, cg.CLOSE_PROFILE, cg.EVENTS_BUTTON]
