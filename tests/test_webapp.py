"""Unit tests for the pywebview backend (Api, OverlayThread, __main__ routing, webui hygiene)."""
import inspect
import json
import re
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest

from cocmacro import __main__ as entry, viewmodel as vm
from cocmacro import overlay_thread, webapp
from cocmacro.webapp import Api


class FakeController:
    def __init__(self, data_dir: Path, emit):
        self.data_dir = Path(data_dir)
        self.logs_dir = self.data_dir / "logs"
        self.emit = emit
        self.calls: list[tuple[str, tuple]] = []
        self.raise_on: dict[str, Exception] = {}
        self.disposed = False

    def _check(self, name: str, *args):
        self.calls.append((name, args))
        if name in self.raise_on:
            raise self.raise_on[name]

    def state(self):
        self._check("state")
        return {
            "version": "0.15.1",
            "can_add": True,
            "max_accounts": 4,
            "exclusive_account": None,
            "modes": [],
            "accounts": [{"index": 1, "title": "Cuenta 1", "rules": {"auto_check_updates": False}}],
        }

    def select_window(self, index: int, title: str):
        self._check("select_window", index, title)

    def set_rules(self, index: int, rules: dict):
        self._check("set_rules", index, rules)
        return None

    def start(self, index: int, dry: bool = False, rules=None):
        self._check("start", index, dry, rules)

    def stop(self, index: int):
        self._check("stop", index)

    def read_now(self, index: int):
        self._check("read_now", index)

    def calibrate(self, index: int):
        self._check("calibrate", index)

    def calibrate_timer(self, index: int):
        self._check("calibrate_timer", index)

    def start_record(self, index: int, name: str):
        self._check("start_record", index, name)

    def end_record(self, index: int):
        self._check("end_record", index)

    def add_account(self):
        self._check("add_account")
        return 2

    def close_account(self, index: int):
        self._check("close_account", index)
        return index != 1

    def stop_all(self):
        self._check("stop_all")

    def end_record_all(self):
        self._check("end_record_all")

    def check_update(self, manual: bool = True):
        self._check("check_update", manual)

    def install_update(self):
        self._check("install_update")

    def stuck_summary(self):
        self._check("stuck_summary")
        return [{"reason": "Tiempo agotado (#s)", "count": 2, "time": "2026-12-04T10:00:00", "screens": {"home": "0.5"}}]

    def dispose(self):
        self.disposed = True


class FakeOverlay:
    def __init__(self):
        self.events: list[tuple[int, str, object]] = []
        self.closed = False

    def handle(self, op: str, args=None, account: int = 1):
        self.events.append((account, op, args))

    def close(self):
        self.closed = True


def _make_api(tmp_path: Path, *, accepted: bool = True):
    if accepted:
        tmp_path.mkdir(parents=True, exist_ok=True)
        (tmp_path / "accepted.flag").write_text("ok", encoding="utf-8")
    holders: dict[str, FakeController] = {}
    ov = FakeOverlay()
    opened_folders: list[Path] = []

    def factory(data_dir, emit):
        ctrl = FakeController(data_dir, emit)
        holders["ctrl"] = ctrl
        return ctrl

    api = Api(
        tmp_path,
        controller_factory=factory,
        overlay=ov,
        open_folder=lambda p: opened_folders.append(p),
    )
    return api, holders["ctrl"], ov, opened_folders


def test_poll_returns_emitted_log_then_empty(tmp_path):
    api, ctrl, _, _ = _make_api(tmp_path)
    ctrl.emit({"type": "log", "account": 1, "message": "Atacando", "level": "ok"})

    first = api.poll()
    assert first == [{"type": "log", "account": 1, "message": "Atacando", "level": "ok"}]
    assert json.dumps(first)
    assert api.poll() == []


def test_overlay_event_reaches_overlay_and_not_poll(tmp_path):
    api, ctrl, ov, _ = _make_api(tmp_path)
    ctrl.emit({"type": "overlay", "account": 1, "op": "ov_banner", "args": "Paso 1"})

    assert api.poll() == []
    assert ov.events == [(1, "ov_banner", "Paso 1")]


@pytest.mark.parametrize("method,args", [
    ("start", (1, False)),
    ("read_now", (1,)),
    ("calibrate", (1,)),
    ("calibrate_timer", (1,)),
    ("start_record", (1, "barch")),
    ("end_record", (1,)),
    ("end_record_all", ()),
])
def test_warning_guard_blocks_game_actions_until_accepted(tmp_path, method, args):
    api, ctrl, _, _ = _make_api(tmp_path, accepted=False)
    res = getattr(api, method)(*args)
    assert isinstance(res, str) and res
    assert ctrl.calls == []
    assert not (tmp_path / "accepted.flag").exists()

    acc_res = api.accept_warning()
    assert acc_res is None
    assert (tmp_path / "accepted.flag").is_file()

    ok_res = getattr(api, method)(*args)
    assert ok_res is None
    assert len(ctrl.calls) == 1


@pytest.mark.parametrize("method,ctrl_name,args", [
    ("start", "start", (1, False)),
    ("stop", "stop", (1,)),
    ("select_window", "select_window", (1, "Clash of Clans")),
    ("set_rules", "set_rules", (1, {"gold_min": 100})),
    ("read_now", "read_now", (1,)),
    ("calibrate", "calibrate", (1,)),
    ("add_account", "add_account", ()),
    ("close_account", "close_account", (2,)),
    ("check_update", "check_update", (True,)),
])
def test_controller_exception_returns_error_text(tmp_path, method, ctrl_name, args):
    api, ctrl, _, _ = _make_api(tmp_path, accepted=True)
    ctrl.raise_on[ctrl_name] = RuntimeError("algo fallo")

    res = getattr(api, method)(*args)
    assert isinstance(res, str) and "algo fallo" in res
    assert json.dumps(res)


def test_state_and_stuck_summary_return_error_dict_on_exception(tmp_path):
    api, ctrl, _, _ = _make_api(tmp_path, accepted=True)
    ctrl.raise_on["state"] = RuntimeError("sin estado")
    ctrl.raise_on["stuck_summary"] = RuntimeError("sin atascos")

    st = api.get_state()
    assert "sin estado" in st["error"]
    stuck = api.stuck_summary()
    assert "sin atascos" in stuck["error"]


def test_api_has_no_public_non_method_attributes(tmp_path):
    api, _, _, _ = _make_api(tmp_path)
    for name in dir(api):
        if name.startswith("_"):
            continue
        attr = getattr(api, name)
        assert callable(attr) and inspect.ismethod(attr), f"Public non-method attribute: {name}"


def test_quit_event_closes_window_and_dispose_cleans_up(tmp_path):
    api, ctrl, ov, _ = _make_api(tmp_path)
    destroyed = []
    unregistered = []
    api._window = SimpleNamespace(destroy=lambda: destroyed.append(True))
    api._unregister_hotkeys = lambda: unregistered.append(True)

    ctrl.emit({"type": "quit", "account": 1})
    assert destroyed == [True]

    api._dispose()
    api._dispose()
    assert unregistered == [True]
    assert ctrl.disposed is True
    assert ov.closed is True


def test_open_logs_folder_creates_and_opens_logs_dir(tmp_path):
    api, _, _, opened = _make_api(tmp_path)
    res = api.open_logs_folder()
    assert res is None
    assert (tmp_path / "logs").is_dir()
    assert opened == [tmp_path / "logs"]


@pytest.mark.parametrize("args, broken, opened", [([], False, ["web"]), (["--web"], False, ["web"]),
                                                  (["--tk"], False, ["gui"]), ([], True, ["web", "gui"])])
def test_main_opens_the_web_interface_unless_asked_or_broken(monkeypatch, tmp_path, args, broken, opened):
    calls = []

    def web():
        calls.append("web")
        if broken:
            raise RuntimeError("no WebView2")

    monkeypatch.setattr(entry.paths, "data_dir", lambda: tmp_path)
    monkeypatch.setattr("cocmacro.webapp.main", web)
    monkeypatch.setattr("cocmacro.gui.main", lambda: calls.append("gui"))
    entry.main(args)
    assert calls == opened and (tmp_path / "logs" / "account_0.log").exists() is broken


def test_overlay_thread_runs_all_ops_on_own_thread_and_swallows_errors():
    thread_ids = set()
    ops_seen = []
    caller_tid = threading.get_ident()
    done = threading.Event()

    class FakeTk:
        def __init__(self):
            thread_ids.add(threading.get_ident())
            self._after = []
            self._stopped = False

        def withdraw(self):
            thread_ids.add(threading.get_ident())

        def after(self, ms, fn):
            thread_ids.add(threading.get_ident())
            self._after.append((ms, fn))
            return len(self._after)

        def after_cancel(self, _aid):
            thread_ids.add(threading.get_ident())

        def mainloop(self):
            while not self._stopped:
                callbacks = list(self._after)
                self._after.clear()
                for _, fn in callbacks:
                    fn()
                threading.Event().wait(0.005)

        def quit(self):
            self._stopped = True

        def destroy(self):
            thread_ids.add(threading.get_ident())

    class FakeOv:
        def __init__(self, root, find_window=None):
            thread_ids.add(threading.get_ident())

        def banner(self, *args):
            ops_seen.append(("banner", args))
            raise RuntimeError("overlay failure should not propagate")

        def guide(self, rect):
            ops_seen.append(("guide", rect))

        def rect(self, rect):
            ops_seen.append(("rect", rect))

        def marker(self, pos, label):
            ops_seen.append(("marker", pos, label))

        def saved_rect(self, name, rect):
            ops_seen.append(("saved_rect", name, rect))

        def clear(self):
            ops_seen.append(("clear",))

        def hide(self):
            ops_seen.append(("hide",))
            done.set()

    ot = overlay_thread.OverlayThread(find_window=lambda _idx: None, overlay_cls=FakeOv, tk_factory=FakeTk)
    try:
        ot.handle("ov_banner", ["Paso 1", None, ["top"]], account=1)
        ot.handle("ov_guide", [0.1, 0.1, 0.2, 0.2], account=1)
        ot.handle("ov_rect", [0.1, 0.1, 0.2, 0.2], account=1)
        ot.handle("ov_marker", [[0.2, 0.3], "battle"], account=1)
        ot.handle("ov_saved", ["gold", [0.1, 0.1, 0.2, 0.2]], account=1)
        ot.handle("ov_clear", None, account=1)
        ot.handle("ov_hide", 0, account=1)
        assert done.wait(timeout=2.0)
    finally:
        ot.close()

    assert caller_tid not in thread_ids
    assert len(thread_ids) == 1
    assert ("banner", ("Paso 1", None, ["top"])) in ops_seen
    assert ("guide", [0.1, 0.1, 0.2, 0.2]) in ops_seen
    assert ("rect", [0.1, 0.1, 0.2, 0.2]) in ops_seen
    assert ("marker", [0.2, 0.3], "battle") in ops_seen
    assert ("saved_rect", "gold", [0.1, 0.1, 0.2, 0.2]) in ops_seen
    assert ("clear",) in ops_seen
    assert ("hide",) in ops_seen


def test_webui_assets_are_safe_and_api_calls_match():
    webui = webapp.webui_dir()
    html = (webui / "index.html").read_text(encoding="utf-8")
    css = (webui / "app.css").read_text(encoding="utf-8")
    js = (webui / "app.js").read_text(encoding="utf-8")

    assert "innerHTML" not in js
    assert "console.log" not in js
    for forbidden in ("alert(", "confirm(", "prompt("):
        assert forbidden not in js
    for doc in (html, css):
        assert "http://" not in doc and "https://" not in doc

    api_methods = {
        name for name, member in inspect.getmembers(Api, predicate=inspect.isfunction)
        if not name.startswith("_")
    }
    called = set(re.findall(r"api\.([a-zA-Z0-9_]+)\s*\(", js))
    assert called
    assert called <= api_methods


def test_api_start_passes_rule_snapshot_and_update_install_takes_no_js_data(tmp_path):
    api, ctrl, _, _ = _make_api(tmp_path)
    rules = {"gold_min": "123", "elixir_min": "456"}

    assert api.start(1, True, rules) is None
    assert ctrl.calls[-1] == ("start", (1, True, rules))
    assert api.install_update({"version": "attacker-controlled"}) is None
    assert ctrl.calls[-1] == ("install_update", ())


def test_webui_clears_dirty_rules_on_account_switch_and_caches_repeated_rows():
    js = (webapp.webui_dir() / "app.js").read_text(encoding="utf-8")
    assert "clearRuleEdits(selectedAccount)" in js
    assert "sidebarSignature" in js and "if (signature === sidebarSignature)" in js
    assert "setupSignature" in js and "if (signature === setupSignature)" in js
    assert "stuckSignature" in js and "if (signature === stuckSignature)" in js


def test_webui_exposes_village_and_upgrade_selectors():
    html = (webapp.webui_dir() / "index.html").read_text(encoding="utf-8")
    js = (webapp.webui_dir() / "app.js").read_text(encoding="utf-8")
    for element_id in ("rule-village", "rule-upgrade", "village-help", "upgrade-help"):
        assert f'id="{element_id}"' in html
    for rule in ("village", "upgrade"):
        assert f"{rule}: dom.rule{rule.title()}.value" in js
        assert f"saveRulesPatch({{ {rule}: dom.rule{rule.title()}.value }}" in js
    assert "dom.ruleUpgrade.disabled = locked;" in js


def test_webui_script_only_looks_up_ids_that_exist():
    html = (webapp.webui_dir() / "index.html").read_text(encoding="utf-8")
    js = (webapp.webui_dir() / "app.js").read_text(encoding="utf-8")
    ids = re.findall(r'\bid="([^"]+)"', html)
    assert len(ids) == len(set(ids))
    wanted = set(re.findall(r'byId\("([^"]+)"\)', js))
    assert wanted and wanted <= set(ids)


def test_webui_bundles_what_it_shows():
    webui = webapp.webui_dir()
    html = (webui / "index.html").read_text(encoding="utf-8")
    css = (webui / "app.css").read_text(encoding="utf-8")
    for name in re.findall(r'url\("([^"]+)"\)', css) + re.findall(r'(?:src|href)="([^"]+)"', html):
        assert (webui / name).is_file(), name
    assert (webui / "rubik-OFL.txt").is_file()               # the font's licence travels with it
    for key, _ in vm.VILLAGES:
        assert f'<template id="icon-{key}">' in html


def test_webui_sends_loot_minimums_without_separators():
    """The fields show 500.000; the controller only takes whole numbers."""
    js = (webapp.webui_dir() / "app.js").read_text(encoding="utf-8")
    assert "gold_min: ungroupDigits(dom.ruleGold.value)" in js
    assert "elixir_min: ungroupDigits(dom.ruleElixir.value)" in js
    assert "patch[key] = el.value" not in js
