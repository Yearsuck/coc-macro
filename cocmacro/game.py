"""Real Game backend: window capture + templates + OCR + replay, behind bot.Game."""
import threading
import time
from pathlib import Path

import cv2

from cocmacro import autodeploy, bb_walls, builder_base, clan_games, frames, ocr, player, templates, upgrades, vision, winctl
from cocmacro.config import Config
from cocmacro.recorder import Recording

# Template(s) whose presence identifies each screen.
SCREEN_TEMPLATES = {"home": ["battle"], "scout": ["next"], "confirm": ["ok"], "results": ["back"]}
# Buttons the game always draws at one place: only looked for around it (templates.place).
FIXED_PLACE = {"battle", "next", "surrender", "end", "back"}
DEBUG_KEEP = 60     # newest debug images kept
# The inactivity dialog took the click at (0.355, 0.571) in one window and only at (0.355, 0.576) in another
# (measured live), so the press tries a few nearby points, keeping the focus, until the dialog is gone.
RELOAD_TAP_OFFSETS = ((0.0, 0.0), (0.0, 0.005), (0.0, -0.005), (0.015, 0.005), (-0.015, 0.005), (0.0, 0.010))
RELOAD_TAP_POLLS, RELOAD_TAP_POLL_S = 4, 0.5      # looks (2 s) at the dialog after each tap
# A repeated press of one button moves by these offsets (about 10 x 4 px at 1296 x 729: inside any button).
PRESS_NUDGES = ((0.0, 0.0), (0.008, 0.006), (-0.008, -0.006), (0.008, -0.006), (-0.008, 0.006))
SEARCH_BACK_AT = (0.055, 0.905)     # where the search screen draws its Volver button
DIALOG_CONFIRM_S = 0.3   # an unknown dialog must still be there after this long before it is pressed
REPEAT_PRESS_S = 8      # a press this soon after the last one of the same button counts as repeated
SHOP_CLOSE_AT = (0.968, 0.062)     # where the full-screen shop draws its red X
STAR_BONUS_STEPS = 24     # looks at most (live: 3-4 chest taps, then one 'Continuar'; a rare chest gives more)
STAR_BONUS_MISSES = 4     # looks in a row with nothing of the chest on them: the screen changes between steps
CHEST_TAP_AT = (0.5, 0.74)     # the pedestal of the after-battle chest (its hammers move as they are used)
CHEST_CONTINUE_AT = (0.5085, 0.8807)     # its 'Continuar'
CHEST_HAMMER_AT, CHEST_HAMMER_SPREAD = (0.50, 0.841), 0.12     # the row of hammers: the next white one moves right
# The after-battle card (2027-01-01): 'Toca' on top until the first tap, then a row of swords (one per tap left).
CARD_TITLE_AT, CARD_TAP_AT = (0.5108, 0.1413), (0.515, 0.49)
CARD_SWORD_AT, CARD_SWORD_SPREAD = (0.514, 0.87), 0.08
STAR_TAP_S, STAR_CONTINUE_S = 1.2, 2.0     # the chest shakes after a tap; the reward fades out after Continuar
INACTIVITY_TEMPLATES = (("reload_inactive_title", 0.80), ("reload_inactive_body", 0.75))
ARMY_WINDOW_CLOSE = (0.918, 0.137)
LOOT_LOWER = 0.008        # second try this much lower: in a loot bonus event the numbers are drawn lower (live: elixir
                          # cut in half). Less than the gap between the gold and elixir boxes.


GOLD_HUE, ELIXIR_HUE = (18, 40), (135, 175)   # OpenCV hue of the gold and elixir storage bars


class _Stopped(Exception):
    """Stop was asked for in the middle of a camera move."""


class _Screen:
    """upgrades.Screen over the real window: capture, click, template lookups."""

    def __init__(self, game: "RealGame", check=None):
        self.game, self.check = game, check or (lambda: None)      # check() raises when F8 was pressed

    def grab(self):
        return frames.grab(self.game.win)

    def click(self, x: float, y: float) -> bool:
        return winctl.click(self.game.win, x, y)

    def press(self, key: str) -> bool:
        return winctl.press_key(self.game.win, key, 0.03)

    def held(self):
        return winctl.exclusive_input(self.game.stop)

    def tap(self, x: float, y: float) -> bool:
        return winctl.click(self.game.win, x, y, hold_s=0.015, hover=False)

    def zoom_out(self) -> None:
        """Wheel the camera out until the picture stops changing (it may be zooming or still moving)."""
        previous = None
        for i in range(12):
            for _ in range(3):
                self.check()
                winctl.post_wheel(self.game.win, 0.5, 0.45, -120)
                time.sleep(0.12)
            time.sleep(0.5)
            frame = self.grab()
            # the game may not have started zooming yet: never decide before a few rounds
            if i >= 3 and float(abs(frame.astype(int) - previous.astype(int)).mean()) < 1.5:
                return
            previous = frame

    def wall_spot(self):
        return vision.find_wall_spot(self.grab())

    def drag(self, x0: float, y0: float, x1: float, y1: float) -> None:
        """Press at (x0, y0), pull to (x1, y1) in small steps and release: scrolls the Construir list (a single
        jump is read as a tap by the game)."""
        asked = time.monotonic()
        with winctl.exclusive_input(self.game.stop) as got:
            if not got or time.monotonic() - asked > winctl.STALE_INPUT_S:   # a held routine never waits here
                self.check()
                return
            winctl.activate_instance(self.game.win)
            winctl.hover_to(self.game.win, x0, y0)
            steps = 15
            winctl.post_mouse(self.game.win, "down", x0, y0)
            for i in range(1, steps + 1):
                time.sleep(0.03)
                winctl.post_mouse(self.game.win, "move", x0 + (x1 - x0) * i / steps, y0 + (y1 - y0) * i / steps)
            winctl.post_mouse(self.game.win, "up", x1, y1)
            time.sleep(0.4)                         # the list keeps gliding for a moment after the release

    def has(self, template: str) -> bool:
        return templates.match(self.grab(), template, self.game.tpl_dir)

    def find(self, template: str):
        found = templates.score(self.grab(), template, self.game.tpl_dir)
        return found[1] if found is not None and found[0] >= templates.threshold_for(template) else None

    def find_all(self, template: str) -> list[tuple[float, float]]:
        return templates.find_all(self.grab(), template, self.game.tpl_dir)


class RealGame:
    def __init__(self, win: winctl.GameWindow, cfg: Config, recording: Recording,
                 stop: threading.Event, tpl_dir: Path, debug_dir: Path | None = None):
        self.log = lambda m: None          # the window puts its own log here
        self.win, self.cfg, self.recording, self.stop, self.tpl_dir = win, cfg, recording, stop, Path(tpl_dir)
        self.debug_dir = Path(debug_dir) if debug_dir else None
        self._last_button, self._last_press_at, self._presses = "", 0.0, 0

    def _has(self, frame, name: str) -> bool:
        at = templates.place(name, self.tpl_dir) if name in FIXED_PLACE else None
        return templates.match(frame, name, self.tpl_dir, at=at)

    def screen_is(self, name: str) -> bool:
        frame = frames.grab(self.win)
        if name == "battle":
            # Rendirse (<50%) or Terminar batalla (>=50%); both also show on the scout screen
            return (self._has(frame, "surrender") or self._has(frame, "end")) and not self._has(frame, "next")
        return any(self._has(frame, t) for t in SCREEN_TEMPLATES[name])

    def why_not(self, name: str) -> str:
        """Why the screen is not recognised: similarity of each template that identifies it."""
        frame = frames.grab(self.win)
        names = ["surrender", "end"] if name == "battle" else SCREEN_TEMPLATES[name]
        parts = []
        for t in names:
            found = templates.score(frame, t, self.tpl_dir)
            if found is None:
                parts.append(f"falta la imagen '{t}'")
            else:
                parts.append(f"{t} {found[0]:.2f} de {templates.THRESHOLD:.2f} (mejor sitio {found[1][0]:.2f},{found[1][1]:.2f})")
                if found[0] >= templates.THRESHOLD and not self._has(frame, t):
                    parts[-1] += " fuera de su sitio"
        return (f"{'; '.join(parts)}. Ventana {self.win.client_w}x{self.win.client_h}, "
                f"brillo medio {int(frame.mean())}")

    def battle_menu_open(self) -> bool:
        """The Batalla menu (Multijugador / Un jugador / Practica tabs over the left half of the village) is up."""
        return self._has(frames.grab(self.win), "battle_menu")

    def close_menu(self) -> bool:
        """Something a stopped routine left open: the goblin's offer or an upgrade window first (their own X),
        then the Construir menu.
        The menu's X is pressed only where it really is (the corner is the gold bar when no menu is open and
        that opens the gem shop). True if a button was pressed."""
        frame = frames.grab(self.win)
        if templates.match(frame, "army_window", self.tpl_dir):
            winctl.click(self.win, *ARMY_WINDOW_CLOSE)
            return True
        if self._has(frame, "goblin_dialog"):
            winctl.click(self.win, *self.cfg.buttons["goblin_close"])
            return True
        if self._has(frame, "upgrade_window"):
            x, y = self.cfg.buttons["upgrade_window_close"]
            winctl.click(self.win, x, y)
            return True
        shop = self._found(frame, "upgrade_window_x")       # the same red X, drawn in the shop's corner
        if shop is not None and abs(shop[0] - SHOP_CLOSE_AT[0]) <= templates.POS_TOL                 and abs(shop[1] - SHOP_CLOSE_AT[1]) <= templates.POS_TOL:
            winctl.click(self.win, *shop)     # the shop opens by itself at times (offers, after a reload)
            return True
        found = templates.score(frame, "menu_close_x", self.tpl_dir)
        if found is None or found[0] < templates.threshold_for("menu_close_x"):
            return False
        bx, by = self.cfg.buttons["build_close"]
        if abs(found[1][0] - bx) > 0.04 or abs(found[1][1] - by) > 0.05:
            return False                 # a red X elsewhere (another window): not ours to press blindly
        winctl.click(self.win, bx, by)
        return True

    def cancel_search(self) -> bool:
        """The search screen (clouds) with its Volver button: 'Buscando rivales...' that never ends, or 'No se
        ha podido atacar esta aldea. Intentalo mas tarde' after a connection problem (live 2026-11-15: the bot
        sat on it until the wait ran out). Press Volver where it is. True if pressed."""
        found = templates.score(frames.grab(self.win), "search_back", self.tpl_dir)
        if found is None or found[0] < templates.threshold_for("search_back"):
            return False
        if abs(found[1][0] - SEARCH_BACK_AT[0]) > templates.POS_TOL or abs(found[1][1] - SEARCH_BACK_AT[1]) > templates.POS_TOL:
            return False
        winctl.click(self.win, found[1][0], found[1][1])
        return True

    def _found(self, frame, name: str):
        found = templates.score(frame, name, self.tpl_dir)
        return found[1] if found is not None and found[0] >= templates.threshold_for(name) else None

    def _chest_continue(self, frame):
        at = self._found(frame, "chest_continue")
        near = at is not None and all(abs(a - b) <= templates.POS_TOL for a, b in zip(at, CHEST_CONTINUE_AT))
        return at if near else None

    def _chest_hammer(self, frame) -> bool:
        at = self._found(frame, "chest_hammer")
        return (at is not None and abs(at[0] - CHEST_HAMMER_AT[0]) <= CHEST_HAMMER_SPREAD
                and abs(at[1] - CHEST_HAMMER_AT[1]) <= templates.POS_TOL)

    def _at(self, frame, name: str, place, spread: float = templates.POS_TOL) -> bool:
        at = self._found(frame, name)
        return at is not None and abs(at[0] - place[0]) <= spread and abs(at[1] - place[1]) <= templates.POS_TOL

    def _card(self, frame) -> bool:
        return (self._at(frame, "card_tap", CARD_TITLE_AT)
                or self._at(frame, "card_sword", CARD_SWORD_AT, CARD_SWORD_SPREAD))

    def _collect_star_bonus(self, first) -> bool:
        """The star bonus once the day's stars are in (live 2026-11-27): a chest to tap ('Toca', a few taps, one
        rolling pin each) until it opens, then the reward with a green 'Continuar', then the village. Goes through
        all of it in one call (the screens come and go between the bot's own looks). True if it was on screen."""
        if (all(self._found(first, n) is None for n in ("star_claim", "star_chest", "star_continue"))
                and not self._chest_hammer(first) and not self._card(first) and self._chest_continue(first) is None):
            return False
        self._open_chest()
        return True

    def _open_chest(self) -> None:
        """Tap a chest and press its 'Continuar' until the village is back."""
        misses = taps = 0
        for _ in range(STAR_BONUS_STEPS):
            if self.stop.is_set():
                break
            frame = frames.grab(self.win)
            button = (self._found(frame, "star_continue") or self._chest_continue(frame)
                      or self._found(frame, "star_claim"))                  # free: to the treasury
            chest = None if button else self._found(frame, "star_chest")
            if not button and not chest and self._chest_hammer(frame):
                chest = CHEST_TAP_AT
            if not button and not chest and self._card(frame):
                chest = CARD_TAP_AT
            if button is None and chest is None:
                misses += 1
                if misses >= STAR_BONUS_MISSES or (misses >= 2 and self._has(frame, "battle")):
                    break                              # back in the village (or another screen): done
                time.sleep(STAR_TAP_S)
                continue
            misses = 0
            x, y = button or chest
            dx, dy = PRESS_NUDGES[taps % len(PRESS_NUDGES)]   # repeated taps at one point can be ignored
            taps += 1
            winctl.click(self.win, x + dx, y + dy)
            time.sleep(STAR_CONTINUE_S if button else STAR_TAP_S)

    def dismiss_popup(self) -> bool:
        """The star bonus chest and its reward, or a 'Vale' button on screen (a notice after a win), are dealt
        with where they are. True if something was pressed."""
        frame = frames.grab(self.win)
        if self._collect_star_bonus(frame):
            return True
        found = templates.score(frame, "ok", self.tpl_dir)
        if found is None or found[0] < templates.THRESHOLD:
            return False
        winctl.click(self.win, found[1][0], found[1][1])
        return True

    def _reload_dialog_info(self, frame=None) -> tuple[tuple[float, float] | None, bool]:
        """((x, y) of the button to press or None, is it the inactivity dialog). The inactivity dialog is
        known by its text. Any other dialog is found by shape only, so it must be there in two looks a moment
        apart: a passing screen that happens to match must not get the game tapped."""
        if frame is None:
            frame = frames.grab(self.win)
        is_inactivity = all(templates.match(frame, name, self.tpl_dir, threshold)
                            for name, threshold in INACTIVITY_TEMPLATES)
        if is_inactivity:
            return (self.cfg.buttons["reload_inactive"], True)
        if vision.native_dialog(frame) is None:
            return (None, False)
        time.sleep(DIALOG_CONFIRM_S)
        return (vision.native_dialog(frames.grab(self.win)), False)

    def inactivity_dialog(self) -> bool:
        """The 'Estas ahi? Se te ha desconectado por inactividad' dialog is on screen. Its title AND its body
        text must both match: the 'Conexion perdida / otro dispositivo' dialog has the same dark box and a
        similar button, and pressing that one would kick the account's other session. Measured on real frames:
        the true dialog scores 0.83-1.0 on both crops, every screen without it 0.52 or less."""
        frame = frames.grab(self.win)
        return all(templates.match(frame, name, self.tpl_dir, threshold)
                   for name, threshold in INACTIVITY_TEMPLATES)

    def reload_dialog(self) -> tuple[float, float] | None:
        """The inactivity dialog -> cfg.buttons["reload_inactive"]; otherwise any native dialog
        (vision.native_dialog) -> centre of its blue button; otherwise None."""
        pt, _ = self._reload_dialog_info()
        return pt

    def any_dialog(self) -> bool:
        """True if any reload / native dialog is on screen."""
        return self.reload_dialog() is not None

    def reload_if_disconnected(self) -> bool:
        """Press the reload / retry button on any native dialog. True if pressed. The taps go through
        winctl.click, which marks this window as the active instance first (the host forwards input to the
        active instance only), so the user's keyboard focus is never touched."""
        dialog_point, is_inactivity = self._reload_dialog_info()
        if dialog_point is None:
            return False
        x, y = dialog_point
        if not is_inactivity:
            try:
                self.dump_debug("dialog")        # the only way to get a sample of a dialog never seen before
            except Exception:
                pass                             # a full disk must not leave the dialog unpressed
        with winctl.exclusive_input(self.stop) as got:
            if not got:                          # stopped while waiting for the other account
                return True
            point = self.reload_dialog()         # looked again: the wait may have changed the screen
            if point is None:
                return True
            x, y = point
            for dx, dy in RELOAD_TAP_OFFSETS:
                if self.stop.is_set():           # F8
                    return True
                winctl.click(self.win, x + dx, y + dy)
                for _ in range(RELOAD_TAP_POLLS):
                    time.sleep(RELOAD_TAP_POLL_S)
                    if self.stop.is_set() or self.reload_dialog() is None:
                        return True
        return True

    def click_button(self, name: str) -> bool:
        """Press a calibrated button. The same button pressed again within REPEAT_PRESS_S is pressed at a
        point a few pixels away: the host can ignore a tap that lands where the last one did (live: four
        presses of Siguiente in a row at one point did nothing, then a button elsewhere worked at once)."""
        x, y = self.cfg.buttons[name]
        now = time.monotonic()
        repeated = name == self._last_button and now - self._last_press_at < REPEAT_PRESS_S
        self._presses = self._presses + 1 if repeated else 0
        self._last_button, self._last_press_at = name, now
        dx, dy = PRESS_NUDGES[self._presses % len(PRESS_NUDGES)]
        chest = name == "back" and templates.match(frames.grab(self.win), "chest_claim", self.tpl_dir)
        pressed = winctl.click(self.win, x + dx, y + dy)
        if chest and pressed:        # 'Reclamar' opens a chest before the village comes back
            time.sleep(STAR_CONTINUE_S)
            self._open_chest()
        return pressed

    def read_resources(self) -> tuple[int | None, int | None]:
        frame = frames.grab(self.win)
        return self._loot(frame, self.cfg.regions["gold"]), self._loot(frame, self.cfg.regions["elixir"])

    def _loot(self, frame, region) -> int | None:
        value = ocr.read_number(frame, region)
        if value is None:
            value = ocr.read_number(frame, (region[0], region[1] + LOOT_LOWER, region[2], region[3] + LOOT_LOWER))
        return value

    def read_damage(self) -> int | None:
        return ocr.read_number(frames.grab(self.win), self.cfg.regions["damage"])

    def read_time_left(self) -> int | None:
        return ocr.read_time_left(frames.grab(self.win), self.cfg.regions["timer"])

    def read_battle(self) -> tuple[bool, int | None, int | None]:
        """One capture for a whole battle poll: (results screen up, damage %, seconds left)."""
        frame = frames.grab(self.win)
        if any(self._has(frame, t) for t in SCREEN_TEMPLATES["results"]):
            return True, None, None
        return (False, ocr.read_number(frame, self.cfg.regions["damage"]),
                ocr.read_time_left(frame, self.cfg.regions["timer"]))

    def storage_levels(self) -> dict[str, bool | None]:
        """Individual storage readings: gold, elixir, and dark (None when there is no dark region)."""
        frame = frames.grab(self.win)
        gold = vision.storage_full(frame, self.cfg.regions.get("storage_gold"), hue=GOLD_HUE)
        elixir = vision.storage_full(frame, self.cfg.regions.get("storage_elixir"), hue=ELIXIR_HUE)
        region = self.cfg.regions.get("storage_dark")
        dark = vision.dark_storage_full(frame, region) if region else None
        return {"gold": gold, "elixir": elixir, "dark": dark}

    def storages_full(self) -> bool | None:
        """Gold, elixir AND dark elixir storages full. A clear False wins; None on a configured dark bar means
        unknown, not full. Dark is ignored when no `storage_dark` region is configured. An account WITHOUT a dark
        elixir bar is not detected: the region shows other pixels and it never counts as full."""
        levels = self.storage_levels()
        gold, elixir, dark = levels["gold"], levels["elixir"], levels["dark"]
        if gold is False or elixir is False or dark is False:
            return False
        if dark is None and self.cfg.regions.get("storage_dark") is not None:
            return None
        return True if gold is True and elixir is True else None

    def free_slots(self) -> dict[str, int | None]:
        return upgrades.free_slots(_Screen(self), self.cfg)

    def upgrade(self, kind: str, log, check) -> bool:
        with winctl.exclusive_input(self.stop) as got:
            if not got:
                check()
                return False
            scr = _Screen(self, check)
            if kind == "walls":
                return upgrades.upgrade_walls(scr, self.cfg, log, check, time.sleep)
            if kind == "busy":
                return upgrades.upgrade_busy(scr, self.cfg, log, check, time.sleep)
            if kind == "heroes":
                return upgrades.upgrade_busy(scr, self.cfg, log, check, time.sleep,
                                             only=("builders",), hero_only=True)
            if kind == "expensive":
                return upgrades.upgrade_busy(scr, self.cfg, log, check, time.sleep, expensive=True)
            if kind == "surplus":      # walls mode: cheapest permanent upgrades for every builder beyond the one reserved
                return upgrades.upgrade_busy(scr, self.cfg, log, check, time.sleep,
                                             only=("builders",), keep={"builders": 1})
            return False

    def farm_builder_base(self, log, check) -> str:
        """One farming visit to the Builder Base: 'ok', 'full' or 'failed'."""
        scr = _Screen(self, check)
        spend = None
        if self.cfg.upgrade == "walls":
            def any_full() -> bool:
                readings = [self.storage_levels() for _ in range(3)]
                return (sum(r["gold"] is True for r in readings) >= 2
                        or sum(r["elixir"] is True for r in readings) >= 2)

            def spend() -> bool:
                # like the main village: a spare builder (more than one free) takes the cheapest upgrade, and the
                # walls are tried only while a storage is full. The input channel is held throughout, as in `upgrade`:
                # with two game windows every unheld click re-activates the instance, which closes the multi-wall bar
                with winctl.exclusive_input(self.stop) as got:
                    if not got:
                        check()
                        return False
                    started = bb_walls.upgrade_surplus(scr, self.cfg, log, check, time.sleep)
                    if any_full():
                        started = bb_walls.upgrade_walls(scr, self.cfg, log, check, time.sleep) or started
                    return started

        return builder_base.farm(scr, self.cfg, lambda: self.storage_levels()["gold"], log, check, time.sleep, spend,
                                 stay=self.cfg.village == "builder")

    def clan_games(self, log, check):
        """One look at the Clan Games board (accepting a challenge if none is in progress). The input channel is held:
        a popup closes if the other window is activated."""
        with winctl.exclusive_input(self.stop) as got:
            if not got:
                check()
                return None
            return clan_games.Board(_Screen(self, check), self.cfg, log, check, time.sleep).visit()

    def same_progress(self, before, after) -> bool:
        return clan_games.same_picture(before, after)

    def builder_attack(self, log, check) -> bool:
        return builder_base.attack_once(_Screen(self, check), self.cfg, log, check, time.sleep)

    def wake(self) -> None:
        winctl.wake_instance(self.win)

    def in_builder_base(self) -> bool:
        """A Builder Base screen is up. Only looks."""
        def check() -> None:
            if self.stop.is_set():
                raise _Stopped
        return builder_base.in_builder_base(_Screen(self, check))

    def settle_builder_base(self, log, check) -> bool | None:
        """Close what is up in the Builder Base and stay there. None if the game is not there."""
        return builder_base.settle(_Screen(self, check), check, time.sleep)

    def leave_builder_base(self, log, check) -> bool | None:
        """Sail home if the Builder Base is on screen. None if it was not, False if it could not get out."""
        return builder_base.leave(_Screen(self, check), log, check, time.sleep)

    def play_deployment(self) -> bool:
        # The recording was made with the camera all the way out. The game keeps the zoom between screens, and the
        # wall routine leaves it close on a wall (live 2026-11-27: every tap fell on a building, nothing deployed).
        def check() -> None:
            if self.stop.is_set():
                raise _Stopped

        try:
            screen = _Screen(self, check)
            screen.zoom_out()
        except _Stopped:
            return False
        def in_battle() -> bool:                  # 'Rendirse' or 'Terminar batalla', drawn while scouting too
            frame = frames.grab(self.win)
            return self._has(frame, "surrender") or self._has(frame, "end")

        if self.recording.name != autodeploy.NAME:
            return player.play(self.win, self.recording, self.stop, in_battle=in_battle)
        try:
            read = autodeploy.deploy(screen, self.log, check, time.sleep, in_battle)
        except _Stopped:
            return False
        if not read:                 # an error, not a stop: the bot leaves the battle and goes on
            raise RuntimeError("No consigo leer la barra de tropas")
        return True

    def dump_debug(self, reason: str) -> None:
        """Save the full frame and the number crops of what could not be read (kept locally)."""
        if self.debug_dir is None:
            return
        self.debug_dir.mkdir(parents=True, exist_ok=True)
        stamp = f"{time.strftime('%H%M%S')}_{time.time_ns() % 10**9}"
        frame = frames.grab(self.win)
        cv2.imwrite(str(self.debug_dir / f"{stamp}_{reason}_frame.png"), frame)
        for k in ("gold", "elixir", "damage", "timer"):
            if k in self.cfg.regions:
                cv2.imwrite(str(self.debug_dir / f"{stamp}_{reason}_{k}.png"), ocr._crop(frame, self.cfg.regions[k]))
        for old in sorted(self.debug_dir.iterdir(), key=lambda p: p.stat().st_mtime)[:-DEBUG_KEEP]:
            old.unlink(missing_ok=True)
