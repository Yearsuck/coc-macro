"""Pywebview backend exposing the headless Controller to the local HTML/JS UI."""
import os
import queue
import sys
import threading
from pathlib import Path
from typing import Any, Callable

from cocmacro import __version__, hotkeys, paths
from cocmacro.controller import Controller
from cocmacro.overlay_thread import OverlayThread

WARNING = (
    "Supercell prohibe automatizar ataques con macros.\n"
    "Usar esta app puede suponer el BAN de tu cuenta. Lo haces bajo tu responsabilidad.\n\n"
    "F8 = parar todo, F9 = terminar de grabar un despliegue."
)
_FLAG_FILE = "accepted.flag"


def webui_dir() -> Path:
    """Locate the bundled webui directory both from source and inside a PyInstaller bundle."""
    here = Path(__file__).with_name("webui")
    if here.is_dir():
        return here
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        candidate = Path(meipass) / "cocmacro" / "webui"
        if candidate.is_dir():
            return candidate
    return here


def _default_open_folder(folder: Path) -> None:
    os.startfile(str(folder))  # type: ignore[attr-defined]


def _hotkey_dispatch(fn: Callable[[], Any]) -> Callable[[], None]:
    """Run a hotkey callback on a short-lived daemon thread so the pynput hook never blocks."""
    def trigger() -> None:
        threading.Thread(target=fn, daemon=True).start()
    return trigger


class Api:
    """pywebview js_api object; every non-API attribute is private (leading underscore)."""

    def __init__(
        self,
        data_dir: Path | None = None,
        *,
        controller: Controller | None = None,
        controller_factory: Callable[[Path, Callable[[dict[str, Any]], None]], Any] | None = None,
        overlay: Any = None,
        open_folder: Callable[[Path], None] | None = None,
    ) -> None:
        self._data_dir = Path(data_dir) if data_dir is not None else paths.data_dir()
        self._q: queue.Queue[dict[str, Any]] = queue.Queue()
        self._lock = threading.Lock()
        self._window: Any = None
        self._unregister_hotkeys: Callable[[], None] | None = None
        self._disposed = False
        self._open_folder = open_folder or _default_open_folder

        if controller is not None:
            self._ctrl: Any = controller
        elif controller_factory is not None:
            self._ctrl = controller_factory(self._data_dir, self._on_event)
        else:
            self._ctrl = Controller(self._data_dir, self._on_event)

        self._overlay = (
            overlay if overlay is not None
            else OverlayThread(find_window=self._find_window_for)
        )

    # -- private helpers -----------------------------------------------
    def _is_accepted(self) -> bool:
        return (self._data_dir / _FLAG_FILE).is_file()

    def _require_accepted(self) -> str | None:
        if self._is_accepted():
            return None
        return "Debes aceptar el aviso legal antes de usar el bot"

    def _find_window_for(self, account: int) -> Any:
        acc = self._ctrl._get_account(account)
        return self._ctrl._find_window(acc)

    def _on_event(self, ev: dict[str, Any]) -> None:
        if not isinstance(ev, dict):
            return
        kind = ev.get("type")
        if kind == "overlay":
            if self._overlay is not None:
                try:
                    self._overlay.handle(ev.get("op", ""), ev.get("args"), ev.get("account", 1))
                except Exception:
                    pass
            return
        if kind == "quit":
            self._q.put(ev)
            self.quit()
            return
        self._q.put(ev)

    def _call(self, fn: Callable[[], Any], *, require_accepted: bool = False) -> Any:
        if require_accepted:
            err = self._require_accepted()
            if err:
                return err
        try:
            return fn()
        except Exception as e:
            return str(e) or type(e).__name__

    def _dispose(self) -> None:
        with self._lock:
            if self._disposed:
                return
            self._disposed = True
            unreg = self._unregister_hotkeys
            self._unregister_hotkeys = None
        if unreg is not None:
            try:
                unreg()
            except Exception:
                pass
        try:
            self._ctrl.dispose()
        except Exception:
            pass
        if self._overlay is not None:
            try:
                self._overlay.close()
            except Exception:
                pass

    # -- public JS API -------------------------------------------------
    def get_state(self) -> dict[str, Any]:
        """Return the current application state snapshot plus warning acceptance status."""
        try:
            st = dict(self._ctrl.state())
        except Exception as e:
            return {
                "error": str(e) or type(e).__name__,
                "warning_accepted": self._is_accepted(),
                "warning_text": WARNING,
                "accounts": [],
            }
        st["warning_accepted"] = self._is_accepted()
        st["warning_text"] = WARNING
        return st

    def poll(self) -> list[dict[str, Any]]:
        """Drain and return queued controller events (excluding overlay events)."""
        events: list[dict[str, Any]] = []
        while True:
            try:
                events.append(self._q.get_nowait())
            except queue.Empty:
                break
        return events

    def accept_warning(self) -> str | None:
        """Persist acceptance of the Supercell macro warning."""
        def do() -> None:
            self._data_dir.mkdir(parents=True, exist_ok=True)
            (self._data_dir / _FLAG_FILE).write_text("ok", encoding="utf-8")
        return self._call(do)

    def select_window(self, index: int, title: str) -> str | None:
        return self._call(lambda: self._ctrl.select_window(int(index), str(title)))

    def set_rules(self, index: int, rules: dict[str, Any]) -> str | None:
        return self._call(lambda: self._ctrl.set_rules(int(index), dict(rules or {})))

    def start(self, index: int, dry: bool = False, rules: dict[str, Any] | None = None) -> str | None:
        return self._call(
            lambda: self._ctrl.start(int(index), bool(dry), dict(rules or {})),
            require_accepted=True,
        )

    def stop(self, index: int) -> str | None:
        return self._call(lambda: self._ctrl.stop(int(index)))

    def read_now(self, index: int) -> str | None:
        return self._call(lambda: self._ctrl.read_now(int(index)), require_accepted=True)

    def calibrate(self, index: int) -> str | None:
        return self._call(lambda: self._ctrl.calibrate(int(index)), require_accepted=True)

    def calibrate_timer(self, index: int) -> str | None:
        return self._call(lambda: self._ctrl.calibrate_timer(int(index)), require_accepted=True)

    def start_record(self, index: int, name: str) -> str | None:
        return self._call(lambda: self._ctrl.start_record(int(index), str(name)), require_accepted=True)

    def end_record(self, index: int) -> str | None:
        return self._call(lambda: self._ctrl.end_record(int(index)), require_accepted=True)

    def add_account(self) -> int | str | None:
        return self._call(lambda: self._ctrl.add_account())

    def close_account(self, index: int) -> bool | str:
        return self._call(lambda: self._ctrl.close_account(int(index)))

    def stop_all(self) -> str | None:
        return self._call(lambda: self._ctrl.stop_all())

    def end_record_all(self) -> str | None:
        return self._call(lambda: self._ctrl.end_record_all(), require_accepted=True)

    def check_update(self, manual: bool = True) -> str | None:
        return self._call(lambda: self._ctrl.check_update(bool(manual)))

    def install_update(self, _info: dict[str, Any] | None = None) -> str | None:
        return self._call(lambda: self._ctrl.install_update())

    def stuck_summary(self) -> list[dict[str, Any]] | dict[str, str]:
        try:
            return list(self._ctrl.stuck_summary())
        except Exception as e:
            return {"error": str(e) or type(e).__name__}

    def open_logs_folder(self) -> str | None:
        def do() -> None:
            logs_dir = Path(getattr(self._ctrl, "logs_dir", self._data_dir / "logs"))
            logs_dir.mkdir(parents=True, exist_ok=True)
            self._open_folder(logs_dir)
        return self._call(do)

    def quit(self) -> str | None:
        def do() -> None:
            win = self._window
            if win is not None:
                win.destroy()
        return self._call(do)


def main(data_dir: Path | None = None) -> None:
    """Open the pywebview desktop window for CoC Macro."""
    import webview
    from webview.platforms import winforms

    if winforms.renderer != "edgechromium":        # the old engine would show a blank window
        raise RuntimeError("Falta Microsoft Edge WebView2")

    api = Api(data_dir)
    state = api.get_state()
    version = state.get("version", __version__)

    window = webview.create_window(
        f"CoC Macro v{version}",
        str(webui_dir() / "index.html"),
        js_api=api,
        width=1040,
        height=780,
        min_size=(800, 600),
        background_color="#14181f",
    )
    api._window = window
    window.events.closed += api._dispose

    api._unregister_hotkeys = hotkeys.start(
        _hotkey_dispatch(api.stop_all),
        _hotkey_dispatch(api.end_record_all),
    )

    accounts_list = state.get("accounts") or []
    if accounts_list and accounts_list[0].get("rules", {}).get("auto_check_updates"):
        threading.Thread(target=api.check_update, args=(False,), daemon=True).start()

    try:
        webview.start()
    finally:
        api._dispose()
