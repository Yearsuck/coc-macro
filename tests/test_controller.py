"""Unit tests for the headless multi-account Controller."""
import json
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from cocmacro import accounts, config, recorder, runlog, updater, viewmodel as vm, winctl
from cocmacro.controller import Controller, Deps
from cocmacro.recorder import Event, Recording
from cocmacro.winctl import GameWindow, WindowInfo


def _calibrate_account(data_dir: Path, filename: str = "config.json") -> None:
    cfg_path = data_dir / filename
    cfg = config.load(cfg_path)
    cfg.aspect = 1296 / 729
    cfg.buttons = {n: (0.5, 0.5) for n in ["battle", "find", "attack", "next", "surrender", "ok", "back"]}
    cfg.deployment = "d"
    tpl_dir = data_dir / "templates"
    tpl_dir.mkdir(parents=True, exist_ok=True)
    for n in ("battle", "next", "ok", "back", "surrender"):
        (tpl_dir / f"{n}.png").write_bytes(b"x")
    recorder.save_recording(Recording("d", 1.78, [Event(0.0, "down", 0.5, 0.5)]), data_dir / "recordings")
    config.save(cfg, cfg_path)


def _make_deps(**overrides) -> Deps:
    defaults = dict(
        list_windows=lambda: [],
        find_window=lambda title="": (_ for _ in ()).throw(winctl.WindowNotFound("no game")),
        grab=lambda win: None,
        read_number=lambda frame, region: 100,
        read_time_left=lambda frame, region: 90,
        real_game=lambda *a, **k: SimpleNamespace(),
        bot_cls=lambda *a, **k: SimpleNamespace(attacks_done=0, recoveries_done=0, run=lambda: None, run_once=lambda: True),
        recorder_cls=SimpleNamespace(for_window=lambda win, name: SimpleNamespace(
            start=lambda: None, stop=lambda: Recording(name, 1.78, [Event(0.0, "down", 0.5, 0.5)])
        )),
        run_step=lambda win, cfg, name, kind, tpl_dir, **k: cfg,
        preflight_check=lambda *a, **k: None,
        updater=SimpleNamespace(
            check=lambda current: None,
            new_path_for=updater.new_path_for,
            download=lambda info, dest, progress=None: dest,
            apply_update=lambda dest, exe: None,
            cleanup_old=lambda exe: None,
        ),
        is_frozen=lambda: False,
        executable=lambda: Path("CoCMacro.exe"),
    )
    defaults.update(overrides)
    return Deps(**defaults)


def _collector():
    events: list[dict] = []
    lock_held_in_emit: list[bool] = []
    ctrl_ref: list[Controller] = []

    def emit(ev: dict) -> None:
        json.dumps(ev)
        if ctrl_ref:
            acquired = ctrl_ref[0]._lock.acquire(blocking=False)
            if acquired:
                ctrl_ref[0]._lock.release()
            lock_held_in_emit.append(not acquired)
        events.append(ev)

    return events, lock_held_in_emit, ctrl_ref, emit


def _wait_until(predicate, timeout: float = 3.0) -> None:
    deadline = threading.Event()
    end = time.monotonic() + timeout
    while not predicate():
        if time.monotonic() >= end:
            raise TimeoutError("condition not met in time")
        deadline.wait(0.01)


def test_fresh_data_dir_one_account_setup_and_json_serializable(tmp_path):
    events, _, _, emit = _collector()
    ctrl = Controller(tmp_path, emit, deps=_make_deps())
    try:
        s = ctrl.state()
        raw = json.dumps(s)
        assert isinstance(raw, str)
        assert s["can_add"] is True
        assert len(s["accounts"]) == 1
        acc = s["accounts"][0]
        assert acc["index"] == 1
        assert acc["title"] == "Cuenta 1"
        assert acc["mode"] == "idle"                    # nothing to record: the deployment is automatic
        assert acc["can_start"] is True
        assert acc["can_calibrate"] is True
        assert acc["game_found"] is False
        assert len(acc["chips"]) == 3
        assert len(acc["setup_steps"]) == 2
        assert len(acc["rules"]["villages"]) == len(vm.VILLAGES)
        assert len(acc["rules"]["upgrades"]) == len(vm.UPGRADES)
        assert acc["rules"]["village"] == "main"
        assert acc["rules"]["upgrade"] == "none"
        assert acc["rules"]["surrender_time"] == "2:20"
    finally:
        ctrl.dispose()


def test_two_accounts_cannot_claim_same_window(tmp_path):
    _calibrate_account(tmp_path, "config.json")
    win1 = WindowInfo(10, "Clash of Clans - Uno", 1296, 729)
    win2 = WindowInfo(20, "Clash of Clans - Dos", 1296, 729)
    events, _, _, emit = _collector()

    started = threading.Event()
    release_bot = threading.Event()

    class BlockingBot:
        attacks_done = 0
        recoveries_done = 0

        def __init__(self, game, cfg, log, stop, **kw):
            self.stop = stop

        def run(self):
            started.set()
            while not self.stop.is_set() and not release_bot.is_set():
                self.stop.wait(0.02)

    deps = _make_deps(
        list_windows=lambda: [win1, win2],
        find_window=lambda title="": GameWindow(10, 1296, 729),
        bot_cls=BlockingBot,
    )
    ctrl = Controller(tmp_path, emit, deps=deps)
    try:
        idx2 = ctrl.add_account()
        assert idx2 == 2
        _calibrate_account(tmp_path, "config_2.json")

        ctrl.start(1, dry=False)
        assert started.wait(timeout=2.0)

        # Account 2 sees window 10 as in_use and cannot select it
        s2 = next(a for a in ctrl.state()["accounts"] if a["index"] == 2)
        w10 = next(w for w in s2["windows"] if w["hwnd"] == 10)
        assert w10["in_use"] is True
        ctrl.select_window(2, "Clash of Clans - Uno")
        s2_after = next(a for a in ctrl.state()["accounts"] if a["index"] == 2)
        assert s2_after["window_title"] == ""

        # Account 2 also cannot claim window 10 when starting its bot
        events.clear()
        ctrl.start(2, dry=False)
        _wait_until(lambda: not next(a for a in ctrl.state()["accounts"] if a["index"] == 2)["busy"])
        logs2 = [e["message"] for e in events if e["type"] == "log" and e["account"] == 2]
        assert "La ventana ya la usa otra cuenta" in logs2
    finally:
        release_bot.set()
        ctrl.stop_all()
        _wait_until(lambda: all(not a["busy"] for a in ctrl.state()["accounts"]))
        ctrl.dispose()


@pytest.mark.parametrize("action", ["calibrate", "calibrate_timer", "start_record"])
def test_calibrate_or_record_while_other_account_runs_is_refused(tmp_path, action):
    _calibrate_account(tmp_path, "config.json")
    events, _, _, emit = _collector()
    started = threading.Event()
    called = []

    class RunningBot:
        attacks_done = 0
        recoveries_done = 0

        def __init__(self, game, cfg, log, stop, **kw):
            self.stop = stop

        def run(self):
            started.set()
            while not self.stop.is_set():
                self.stop.wait(0.02)

    deps = _make_deps(
        find_window=lambda title="": GameWindow(10, 1296, 729),
        bot_cls=RunningBot,
        run_step=lambda *a, **k: (called.append("run_step"), a[1])[1],
        recorder_cls=SimpleNamespace(for_window=lambda win, name: called.append("recorder")),
    )
    ctrl = Controller(tmp_path, emit, deps=deps)
    try:
        ctrl.add_account()
        ctrl.start(1, dry=False)
        assert started.wait(timeout=2.0)

        events.clear()
        if action == "calibrate":
            ctrl.calibrate(2)
        elif action == "calibrate_timer":
            ctrl.calibrate_timer(2)
        else:
            ctrl.start_record(2, "mi_ataque")

        logs = [e["message"] for e in events if e["type"] == "log" and e["account"] == 2]
        assert "Para los demas bots antes de calibrar o grabar" in logs
        assert called == []
    finally:
        ctrl.stop_all()
        _wait_until(lambda: not ctrl.state()["accounts"][0]["busy"])
        ctrl.dispose()


@pytest.mark.parametrize("bad_patch", [
    {"gold_min": "abc"},
    {"elixir_min": "1.5"},
    {"surrender_pct": "x"},
    {"surrender_time": "invalid"},
    {"gold_min": 12.5},
    {"village": "unknown"},
    {"upgrade": "unknown"},
])
def test_set_rules_invalid_returns_error_and_leaves_config_unchanged(tmp_path, bad_patch):
    _, _, _, emit = _collector()
    ctrl = Controller(tmp_path, emit, deps=_make_deps())
    try:
        before = dict(ctrl.state()["accounts"][0]["rules"])
        err = ctrl.set_rules(1, bad_patch)
        assert isinstance(err, str) and err
        assert ctrl.state()["accounts"][0]["rules"] == before
        saved = config.load(tmp_path / "config.json")
        assert saved.gold_min == before["gold_min"]
        assert saved.village == before["village"] and saved.upgrade == before["upgrade"]
    finally:
        ctrl.dispose()


def test_set_rules_roundtrips_every_village_and_upgrade_choice(tmp_path):
    ctrl = Controller(tmp_path, lambda _ev: None, deps=_make_deps())
    try:
        for field, choices in (("village", vm.VILLAGES), ("upgrade", vm.UPGRADES)):
            for key, _label in choices:
                assert ctrl.set_rules(1, {field: key}) is None
                assert ctrl.state()["accounts"][0]["rules"][field] == key
                assert getattr(config.load(tmp_path / "config.json"), field) == key
    finally:
        ctrl.dispose()


def test_the_upgrade_choices_offered_follow_the_village(tmp_path):
    ctrl = Controller(tmp_path, lambda _ev: None, deps=_make_deps())
    try:
        assert ctrl.set_rules(1, {"village": "builder"}) is None
        assert [u["key"] for u in ctrl.state()["accounts"][0]["rules"]["upgrades"]] == ["none", "walls"]
        # a choice of the main village survives a visit to the night one, even when the window echoes 'none' back
        assert ctrl.set_rules(1, {"village": "main", "upgrade": "heroes"}) is None
        assert ctrl.set_rules(1, {"village": "builder", "upgrade": "none"}) is None
        assert config.load(tmp_path / "config.json").upgrade == "heroes"
    finally:
        ctrl.dispose()


def test_set_rules_valid_saves_and_rejected_while_running(tmp_path):
    _calibrate_account(tmp_path, "config.json")
    started = threading.Event()
    _, _, _, emit = _collector()

    class RunningBot:
        attacks_done = 0
        recoveries_done = 0

        def __init__(self, game, cfg, log, stop, **kw):
            self.stop = stop

        def run(self):
            started.set()
            while not self.stop.is_set():
                self.stop.wait(0.02)

    ctrl = Controller(tmp_path, emit, deps=_make_deps(
        find_window=lambda title="": GameWindow(1, 1296, 729),
        bot_cls=RunningBot,
    ))
    try:
        err = ctrl.set_rules(1, {
            "gold_min": "750000",
            "elixir_min": 600000,
            "surrender_pct": 65,
            "surrender_time": "1:30",
            "village": "both",
            "upgrade": "cheapest",
            "stop_when_full": True,
            "deployment": "d",
        })
        assert err is None
        saved = config.load(tmp_path / "config.json")
        assert (saved.gold_min, saved.elixir_min, saved.surrender_pct, saved.surrender_time_s) == (750000, 600000, 65, 90)
        assert saved.village == "both" and saved.upgrade == "cheapest" and saved.stop_when_full is True
        assert ctrl.state()["accounts"][0]["rules"]["village"] == "both"
        assert ctrl.state()["accounts"][0]["rules"]["upgrade"] == "cheapest"

        ctrl.start(1, dry=False)
        assert started.wait(timeout=2.0)
        err_running = ctrl.set_rules(1, {"gold_min": 100})
        assert isinstance(err_running, str) and err_running
        assert ctrl.state()["accounts"][0]["rules"]["gold_min"] == 750000
    finally:
        ctrl.stop_all()
        _wait_until(lambda: not ctrl.state()["accounts"][0]["busy"])
        ctrl.dispose()


@pytest.mark.parametrize("stop_all", [False, True])
def test_stop_during_start_preflight_is_not_cleared(tmp_path, stop_all):
    _calibrate_account(tmp_path, "config.json")
    preflight_entered = threading.Event()
    continue_preflight = threading.Event()
    bot_created = threading.Event()

    def blocked_preflight(*args, **kwargs):
        preflight_entered.set()
        assert continue_preflight.wait(timeout=3)
        return None

    class UnexpectedBot:
        def __init__(self, *args, **kwargs):
            bot_created.set()

        def run(self):
            pass

    ctrl = Controller(tmp_path, lambda _ev: None, deps=_make_deps(
        find_window=lambda title="": GameWindow(1, 1296, 729),
        preflight_check=blocked_preflight,
        bot_cls=UnexpectedBot,
    ))
    result = []
    worker = threading.Thread(target=lambda: result.append(ctrl.start(1)))
    try:
        worker.start()
        assert preflight_entered.wait(timeout=2)
        if stop_all:
            ctrl.stop_all()
        else:
            ctrl.stop(1)
        continue_preflight.set()
        worker.join(timeout=2)

        assert not worker.is_alive()
        assert result == [None]
        assert not bot_created.is_set()
        assert ctrl.state()["accounts"][0]["busy"] is False
    finally:
        continue_preflight.set()
        worker.join(timeout=2)
        ctrl.dispose()


@pytest.mark.parametrize("action", ["calibrate", "calibrate_timer", "start_record"])
def test_stop_during_reserved_window_lookup_is_not_cleared(tmp_path, action):
    entered_lookup = threading.Event()
    continue_lookup = threading.Event()
    lookup_lock = threading.Lock()
    first_lookup = [True]
    actions_taken = []

    def blocked_lookup(_title=""):
        with lookup_lock:
            block = first_lookup[0]
            first_lookup[0] = False
        if block:
            entered_lookup.set()
            assert continue_lookup.wait(timeout=3)
        return GameWindow(1, 1296, 729)

    ctrl = Controller(tmp_path, lambda _ev: None, deps=_make_deps(
        find_window=blocked_lookup,
        run_step=lambda *args, **kwargs: actions_taken.append("calibrated"),
        recorder_cls=SimpleNamespace(for_window=lambda *args: actions_taken.append("recorded")),
    ))

    def invoke():
        if action == "calibrate":
            ctrl.calibrate(1)
        elif action == "calibrate_timer":
            ctrl.calibrate_timer(1)
        else:
            ctrl.start_record(1, "test")

    worker = threading.Thread(target=invoke)
    try:
        worker.start()
        assert entered_lookup.wait(timeout=2)
        ctrl.stop(1)
        continue_lookup.set()
        worker.join(timeout=2)
        assert not worker.is_alive()
        _wait_until(lambda: not ctrl.state()["accounts"][0]["busy"])
        assert actions_taken == []
    finally:
        continue_lookup.set()
        worker.join(timeout=2)
        ctrl.dispose()


def test_close_account_is_refused_during_start_preflight(tmp_path):
    preflight_entered = threading.Event()
    continue_preflight = threading.Event()

    def blocked_preflight(*args, **kwargs):
        preflight_entered.set()
        assert continue_preflight.wait(timeout=3)
        return None

    ctrl = Controller(tmp_path, lambda _ev: None, deps=_make_deps(
        find_window=lambda title="": GameWindow(1, 1296, 729),
        preflight_check=blocked_preflight,
    ))
    assert ctrl.add_account() == 2
    worker = threading.Thread(target=lambda: ctrl.start(2))
    try:
        worker.start()
        assert preflight_entered.wait(timeout=2)
        assert ctrl.close_account(2) is False
        ctrl.stop(2)
        continue_preflight.set()
        worker.join(timeout=2)

        assert not worker.is_alive()
        assert [a["index"] for a in ctrl.state()["accounts"]] == [1, 2]
        assert next(a for a in ctrl.state()["accounts"] if a["index"] == 2)["busy"] is False
    finally:
        continue_preflight.set()
        worker.join(timeout=2)
        ctrl.dispose()


def test_start_validates_and_saves_rules_before_running(tmp_path):
    _calibrate_account(tmp_path, "config.json")
    preflight_calls = []
    started = threading.Event()
    bot_configs = []

    class ConfigBot:
        attacks_done = 0
        recoveries_done = 0

        def __init__(self, game, cfg, log, stop, **kwargs):
            bot_configs.append(cfg)

        def run_once(self):
            started.set()
            return True

    ctrl = Controller(tmp_path, lambda _ev: None, deps=_make_deps(
        find_window=lambda title="": GameWindow(1, 1296, 729),
        preflight_check=lambda *args, **kwargs: preflight_calls.append(args[0].gold_min),
        bot_cls=ConfigBot,
    ))
    try:
        before = config.load(tmp_path / "config.json")
        error = ctrl.start(1, True, {"gold_min": "invalid"})
        assert isinstance(error, str) and error
        assert preflight_calls == []
        assert config.load(tmp_path / "config.json").gold_min == before.gold_min

        error = ctrl.start(1, True, {
            "gold_min": "123456",
            "elixir_min": "234567",
            "surrender_pct": "70",
            "surrender_time": "1:30",
            "village": "main",
            "upgrade": "none",
            "stop_when_full": True,
            "deployment": "d",
            "auto_check_updates": True,
        })
        assert error is None
        assert started.wait(timeout=2)
        _wait_until(lambda: not ctrl.state()["accounts"][0]["busy"])
        assert preflight_calls == [123456]
        assert bot_configs[0].gold_min == 123456
        saved = config.load(tmp_path / "config.json")
        assert (saved.gold_min, saved.elixir_min, saved.surrender_pct, saved.surrender_time_s) == (
            123456, 234567, 70, 90,
        )
    finally:
        ctrl.dispose()


def test_sparse_rule_updates_and_update_preference_while_busy(tmp_path):
    _calibrate_account(tmp_path, "config.json")
    started = threading.Event()

    class RunningBot:
        attacks_done = 0
        recoveries_done = 0

        def __init__(self, game, cfg, log, stop, **kwargs):
            self.stop = stop

        def run(self):
            started.set()
            self.stop.wait()

    ctrl = Controller(tmp_path, lambda _ev: None, deps=_make_deps(
        find_window=lambda title="": GameWindow(1, 1296, 729),
        bot_cls=RunningBot,
    ))
    try:
        assert ctrl.set_rules(1, {"gold_min": "123"}) is None
        assert ctrl.set_rules(1, {"elixir_min": "456"}) is None
        rules = ctrl.state()["accounts"][0]["rules"]
        assert (rules["gold_min"], rules["elixir_min"]) == (123, 456)

        ctrl.start(1)
        assert started.wait(timeout=2)
        assert ctrl.set_rules(1, {"auto_check_updates": True}) is None
        assert ctrl.set_rules(1, {"gold_min": "789"}) is not None
        assert config.load(tmp_path / "config.json").auto_check_updates is True
    finally:
        ctrl.stop_all()
        _wait_until(lambda: not ctrl.state()["accounts"][0]["busy"])
        ctrl.dispose()


def test_rule_configuration_save_holds_account_save_lock(tmp_path, monkeypatch):
    ctrl = Controller(tmp_path, lambda _ev: None, deps=_make_deps())
    account = ctrl._get_account(1)
    original_save = config.save
    saves_under_lock = []

    def checked_save(cfg, path):
        saves_under_lock.append(account.save_lock.locked())
        original_save(cfg, path)

    monkeypatch.setattr("cocmacro.controller.config.save", checked_save)
    try:
        assert ctrl.set_rules(1, {"gold_min": "123"}) is None
        assert saves_under_lock == [True]
    finally:
        ctrl.dispose()


def test_stop_all_sets_all_stop_events_before_emitting_or_logging(tmp_path):
    ctrl = Controller(tmp_path, lambda _ev: None, deps=_make_deps())
    try:
        ctrl.add_account()
        with ctrl._lock:
            for acc in ctrl._accounts:
                acc.busy = True
                acc.mode = "running"

        checked = []

        def fail_first_log(index, _message):
            checked.append((index, all(acc.stop_ev.is_set() for acc in ctrl._accounts)))
            if index == 1:
                raise RuntimeError("log failure")

        ctrl._log = fail_first_log
        ctrl.stop_all()
        assert checked == [(1, True), (2, True)]
        assert all(acc.mode == "stopping" for acc in ctrl._accounts)
    finally:
        ctrl.dispose()


def test_start_then_stop_ends_worker_returns_idle_and_emits_state_without_lock(tmp_path):
    _calibrate_account(tmp_path, "config.json")
    events, lock_held, ctrl_ref, emit = _collector()
    started = threading.Event()

    class LoopBot:
        def __init__(self, game, cfg, log, stop, on_phase=None, on_reading=None, **kw):
            self.stop = stop
            self.on_phase = on_phase
            self.on_reading = on_reading
            self.attacks_done = 0
            self.recoveries_done = 0

        def run(self):
            self.on_phase("search")
            self.on_reading({"gold": 600000, "elixir": 700000, "damage": 25, "time_left": 150})
            started.set()
            while not self.stop.is_set():
                self.stop.wait(0.02)
            self.attacks_done = 1

    ctrl = Controller(tmp_path, emit, deps=_make_deps(
        find_window=lambda title="": GameWindow(7, 1296, 729),
        bot_cls=LoopBot,
    ))
    ctrl_ref.append(ctrl)
    try:
        events.clear()
        ctrl.start(1, dry=False)
        assert started.wait(timeout=2.0)
        ctrl.stop(1)
        _wait_until(lambda: (
            ctrl.state()["accounts"][0]["mode"] == "idle"
            and not ctrl.state()["accounts"][0]["busy"]
            and any(e["type"] == "state" and e.get("account") == 1 and e.get("mode") == "idle" for e in list(events))
        ))

        acc = ctrl.state()["accounts"][0]
        assert acc["mode"] == "idle"
        assert acc["phase"] is None
        assert acc["attacks"] == 1
        state_events = [e for e in list(events) if e["type"] == "state" and e["account"] == 1]
        assert any(e["mode"] == "running" for e in state_events)
        assert state_events[-1]["mode"] == "idle"
        reading_events = [e for e in list(events) if e["type"] == "reading" and e["gold"] == 600000]
        assert len(reading_events) == 1
        assert True not in lock_held
    finally:
        ctrl.dispose()


def test_account_1_cannot_close_and_fifth_account_cannot_add(tmp_path):
    events, _, _, emit = _collector()
    ctrl = Controller(tmp_path, emit, deps=_make_deps())
    try:
        assert ctrl.close_account(1) is False
        assert len(ctrl.state()["accounts"]) == 1

        for expected in (2, 3, 4):
            assert ctrl.add_account() == expected
        assert len(ctrl.state()["accounts"]) == accounts.MAX_ACCOUNTS
        assert ctrl.state()["can_add"] is False

        events.clear()
        assert ctrl.add_account() is None
        assert len(ctrl.state()["accounts"]) == accounts.MAX_ACCOUNTS
        assert any(e["type"] == "log" and "maximo" in e["message"] for e in events)

        # Closing account 2 removes it from registry while keeping config_2.json on disk
        assert ctrl.close_account(2) is True
        assert [a["index"] for a in ctrl.state()["accounts"]] == [1, 3, 4]
        assert (tmp_path / "config_2.json").exists()
        assert ctrl.state()["can_add"] is True
    finally:
        ctrl.dispose()


@pytest.mark.parametrize("action", ["start", "read_now", "calibrate", "calibrate_timer"])
def test_worker_exception_never_leaves_account_busy(tmp_path, action):
    _calibrate_account(tmp_path, "config.json")
    events, _, _, emit = _collector()

    def boom(*a, **k):
        raise RuntimeError("boom")

    class BoomBot:
        attacks_done = 0
        recoveries_done = 0

        def __init__(self, *a, **k):
            pass

        def run(self):
            raise RuntimeError("boom")

    deps = _make_deps(
        find_window=lambda title="": GameWindow(5, 1296, 729),
        bot_cls=BoomBot,
        grab=boom,
        run_step=boom,
    )
    ctrl = Controller(tmp_path, emit, deps=deps)
    try:
        if action == "start":
            ctrl.start(1, dry=False)
        elif action == "read_now":
            ctrl.read_now(1)
        elif action == "calibrate":
            ctrl.calibrate(1)
        else:
            ctrl.calibrate_timer(1)

        _wait_until(lambda: not ctrl.state()["accounts"][0]["busy"] and ctrl.state()["exclusive_account"] is None)
        acc = ctrl.state()["accounts"][0]
        assert acc["busy"] is False
        assert acc["mode"] in ("idle", "setup")
        assert ctrl.state()["exclusive_account"] is None
        assert any(e["type"] == "log" and "Error: boom" in e["message"] for e in events)
    finally:
        ctrl.dispose()


def test_calibration_emits_overlay_events_and_saves_config(tmp_path):
    events, _, _, emit = _collector()

    def fake_run_step(win, cfg, name, kind, tpl_dir, on_rect=None, on_click=None, on_invalid=None):
        if kind == "button":
            cfg.buttons[name] = (0.2, 0.3)
            on_click((0.2, 0.3))
        else:
            on_invalid("clic no vale")
            rect = (0.1, 0.1, 0.3, 0.2)
            on_rect(rect)
            cfg.regions[name] = rect
        return cfg

    deps = _make_deps(
        find_window=lambda title="": GameWindow(3, 1296, 729),
        run_step=fake_run_step,
        calibration_steps=[("battle", "button", "Haz clic en Batalla"), ("gold", "region", "Oro")],
    )
    ctrl = Controller(tmp_path, emit, deps=deps)
    try:
        ctrl.calibrate(1)
        _wait_until(lambda: not ctrl.state()["accounts"][0]["busy"] and ctrl.state()["exclusive_account"] is None)

        ops = [(e["op"], e["args"]) for e in events if e["type"] == "overlay"]
        assert ops[0] == ("ov_clear", None)
        assert ("ov_marker", [[0.2, 0.3], "battle"]) in ops
        assert ("ov_rect", [0.1, 0.1, 0.3, 0.2]) in ops
        assert ("ov_saved", ["gold", [0.1, 0.1, 0.3, 0.2]]) in ops
        assert ("ov_banner", "Calibracion terminada: estas son las zonas guardadas") in ops
        assert ops[-1] == ("ov_hide", 4000)

        events.clear()
        ctrl.calibrate_timer(1)
        _wait_until(lambda: not ctrl.state()["accounts"][0]["busy"] and ctrl.state()["exclusive_account"] is None)
        timer_ops = [(e["op"], e["args"]) for e in events if e["type"] == "overlay"]
        assert ("ov_saved", ["timer", [0.1, 0.1, 0.3, 0.2]]) in timer_ops
        assert timer_ops[-1] == ("ov_hide", 2500)
    finally:
        ctrl.dispose()


def test_recording_and_end_record_all_and_update_guards(tmp_path):
    _calibrate_account(tmp_path, "config.json")
    events, _, _, emit = _collector()
    frozen = [False]
    applied = []
    update_info = updater.UpdateInfo("9.9.9", "https://example.com/a.exe", "a" * 64, 100, "notes")

    deps = _make_deps(
        find_window=lambda title="": GameWindow(9, 1296, 729),
        is_frozen=lambda: frozen[0],
        updater=SimpleNamespace(
            check=lambda current: update_info,
            new_path_for=lambda exe: tmp_path / "CoCMacro.new.exe",
            download=lambda info, dest, progress=None: (progress(100), dest)[1],
            apply_update=lambda dest, exe: applied.append((dest, exe)),
            cleanup_old=lambda exe: None,
        ),
    )
    ctrl = Controller(tmp_path, emit, deps=deps)
    try:
        ctrl.start_record(1, "nuevo")
        assert ctrl.state()["accounts"][0]["recording"] is True
        assert ctrl.state()["exclusive_account"] == 1
        ctrl.end_record_all()
        assert ctrl.state()["accounts"][0]["recording"] is False
        assert ctrl.state()["exclusive_account"] is None
        assert "nuevo" in ctrl.state()["accounts"][0]["recordings"]

        # Update check emits update event
        ctrl.check_update(manual=True)
        upd_events = [e for e in events if e["type"] == "update"]
        assert len(upd_events) == 1
        assert upd_events[0]["info"]["version"] == "9.9.9"

        # Non-frozen guard
        ctrl.install_update()
        assert applied == []
        assert any(e["type"] == "log" and "git pull" in e["message"] for e in events)

        # Frozen + idle installs and emits quit
        frozen[0] = True
        ctrl.install_update()
        _wait_until(lambda: any(e["type"] == "quit" for e in list(events)) and not ctrl.state()["accounts"][0]["busy"])
        assert len(applied) == 1
    finally:
        ctrl.dispose()


def test_stuck_summary_aggregates_reasons_and_keeps_last_record(tmp_path):
    _, _, _, emit = _collector()
    logs = tmp_path / "logs"
    logs.mkdir()
    (logs / "stuck_1.jsonl").write_text(
        json.dumps({"time": "2026-12-04T10:00:00", "reason": "Tiempo agotado (10s)", "screens": {"home": "0.1"}}) + "\n"
        + json.dumps({"time": "2026-12-04T12:00:00", "reason": "Tiempo agotado (20s)", "screens": {"scout": "0.8"}}) + "\n",
        encoding="utf-8",
    )
    (logs / "stuck_2.jsonl").write_text(
        json.dumps({"time": "2026-12-04T11:00:00", "reason": "Tiempo agotado (30s)", "screens": {"battle": "0.5"}}) + "\n"
        + json.dumps({"time": "2026-12-04T09:00:00", "reason": "Sin botones", "screens": {"results": "0.2"}}) + "\n",
        encoding="utf-8",
    )
    ctrl = Controller(tmp_path, emit, deps=_make_deps())
    try:
        summary = ctrl.stuck_summary()
        assert json.dumps(summary)
        assert summary == [
            {"reason": "Tiempo agotado (#s)", "count": 3, "time": "2026-12-04T12:00:00", "screens": {"scout": "0.8"}},
            {"reason": "Sin botones", "count": 1, "time": "2026-12-04T09:00:00", "screens": {"results": "0.2"}},
        ]
    finally:
        ctrl.dispose()


def test_state_says_whether_the_game_is_found(tmp_path):
    ctrl = Controller(tmp_path, lambda ev: None, deps=_make_deps(find_window=lambda title="": GameWindow(10, 1296, 729)))
    try:
        assert ctrl.state()["accounts"][0]["game_found"] is True
    finally:
        ctrl.dispose()


def test_the_answer_to_an_update_check_is_marked_as_such(tmp_path):
    events: list[dict] = []
    ctrl = Controller(tmp_path, events.append, deps=_make_deps())
    try:
        ctrl.check_update(manual=True)
        answers = [ev for ev in events if ev["type"] == "log"]
        assert len(answers) == 1 and answers[0]["topic"] == "update" and "al dia" in answers[0]["message"]
    finally:
        ctrl.dispose()


def test_a_failed_update_download_is_reported_as_an_update_answer(tmp_path):
    def broken(info, dest, progress=None):
        raise RuntimeError("sin red")

    events: list[dict] = []
    info = SimpleNamespace(version="9.9.9", url="", sha256="", size=0, notes="")
    ctrl = Controller(tmp_path, events.append, deps=_make_deps(is_frozen=lambda: True, updater=SimpleNamespace(
        check=lambda current: info, new_path_for=updater.new_path_for, download=broken,
        apply_update=lambda dest, exe: None, cleanup_old=lambda exe: None)))
    try:
        ctrl.check_update(manual=True)
        ctrl.install_update()
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline and not any("sin red" in ev.get("message", "") for ev in list(events)):
            time.sleep(0.01)
        failed = [ev for ev in events if "sin red" in ev.get("message", "")]
        assert [ev.get("topic") for ev in failed] == ["update"]
    finally:
        ctrl.dispose()
