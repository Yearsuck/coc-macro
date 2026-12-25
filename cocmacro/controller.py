"""Headless multi-account controller: application state, workers, and JSON events without Tk."""
import copy
import sys
import threading
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from cocmacro import (accounts, __version__, bot, calibrate, config, defaults, frames, game, ocr, preflight, recorder,
                      runlog, updater, viewmodel as vm, winctl)
from cocmacro.config import Config, format_mmss, parse_mmss


@dataclass
class Deps:
    """Injectable OS/network/bot dependencies so tests can supply fakes."""

    list_windows: Callable[[], list[Any]] = winctl.list_game_windows
    find_window: Callable[[str], Any] = winctl.find_game_window
    grab: Callable[[Any], Any] = frames.grab
    read_number: Callable[[Any, Any], int | None] = ocr.read_number
    read_time_left: Callable[[Any, Any], int | None] = ocr.read_time_left
    real_game: Callable[..., Any] = game.RealGame
    bot_cls: Callable[..., Any] = bot.Bot
    recorder_cls: Any = recorder.Recorder
    load_recording: Callable[[str, Path], Any] = recorder.load_recording
    save_recording: Callable[[Any, Path], Any] = recorder.save_recording
    list_recordings: Callable[[Path], list[str]] = recorder.choices
    run_step: Callable[..., Config] = calibrate.run_step
    suggested_region: Callable[[str], Any] = calibrate.suggested_region
    calibration_steps: list[tuple[str, str, str]] = field(default_factory=lambda: list(calibrate.STEPS))
    preflight_check: Callable[..., str | None] = preflight.check
    calibration_missing: Callable[[Config, Path], list[str]] = preflight.calibration_missing
    updater: Any = updater
    is_frozen: Callable[[], bool] = lambda: bool(getattr(sys, "frozen", False))
    executable: Callable[[], Path] = lambda: Path(sys.executable)
    version: str = __version__


_DEP_ALIASES = {
    "list_game_windows": "list_windows",
    "find_game_window": "find_window",
    "RealGame": "real_game",
    "Bot": "bot_cls",
    "Recorder": "recorder_cls",
    "check": "preflight_check",
}


def _normalize_deps(raw: Any) -> Deps:
    if raw is None:
        return Deps()
    if isinstance(raw, Deps):
        return raw
    base = Deps()
    items = raw.items() if isinstance(raw, Mapping) else vars(raw).items()
    for key, val in items:
        target = _DEP_ALIASES.get(key, key)
        if hasattr(base, target):
            setattr(base, target, val)
    return base


@dataclass
class _AccountSession:
    index: int
    cfg_path: Path
    cfg: Config
    stop_ev: threading.Event = field(default_factory=threading.Event)
    bot: Any = None
    recorder: Any = None
    busy: bool = False
    mode: str = "idle"
    phase: str | None = None
    last_reading: dict[str, Any] | None = None
    save_lock: threading.Lock = field(default_factory=threading.Lock)


def _jsonable(value: Any) -> Any:
    if isinstance(value, tuple):
        return [_jsonable(v) for v in value]
    if isinstance(value, list):
        return [_jsonable(v) for v in value]
    if isinstance(value, dict):
        return {str(k): _jsonable(v) for k, v in value.items()}
    return value


def _parse_int(value: Any) -> int:
    if isinstance(value, (bool, float)):
        raise ValueError("not an integer")
    return int(value)


def _format_reading(r: dict[str, Any], cfg: Config) -> dict[str, Any]:
    gold, elixir = r.get("gold"), r.get("elixir")
    pct, left = r.get("damage"), r.get("time_left")
    gold_level, gold_hint = vm.loot_hint(gold, cfg.gold_min)
    elixir_level, elixir_hint = vm.loot_hint(elixir, cfg.elixir_min)
    return {
        "gold": gold,
        "elixir": elixir,
        "damage": pct,
        "time_left": left,
        "formatted": {
            "gold": {"value": vm.fmt_int(gold), "level": gold_level, "hint": gold_hint},
            "elixir": {"value": vm.fmt_int(elixir), "level": elixir_level, "hint": elixir_hint},
            "damage": {
                "value": "—" if pct is None else f"{pct}%",
                "hint": f"se rinde sobre {cfg.surrender_pct}%" if cfg.surrender_pct else "",
                "fraction": vm.damage_fraction(pct, cfg.surrender_pct),
            },
            "time": {
                "value": "—" if left is None else format_mmss(left),
                "hint": vm.time_hint(cfg),
            },
        },
    }


class Controller:
    """Thread-safe headless application controller driving accounts and emitting JSON events."""

    def __init__(self, data_dir: Path, emit: Callable[[dict[str, Any]], None], *, deps: Any = None):
        self.data_dir = Path(data_dir)
        self.tpl_dir = self.data_dir / "templates"
        self.rec_dir = self.data_dir / "recordings"
        self.logs_dir = self.data_dir / runlog.LOGS_DIR
        self._emit = emit
        self._deps = _normalize_deps(deps)

        self._lock = threading.Lock()
        self._owned: dict[int, _AccountSession] = {}
        self._exclusive: _AccountSession | None = None
        self._pending_update: updater.UpdateInfo | None = None

        self._accounts: list[_AccountSession] = []
        for file in accounts.load_registry(self.data_dir):
            self._accounts.append(self._load_session(file))

        if self._deps.is_frozen():
            self._deps.updater.cleanup_old(Path(self._deps.executable()))

    def _load_session(self, filename: str) -> _AccountSession:
        cfg_path = self.data_dir / filename
        idx = 1 if filename == accounts.FIRST_FILE else accounts.account_index(filename)
        cfg = config.load(cfg_path)
        if defaults.apply(cfg, self.tpl_dir):
            self.data_dir.mkdir(parents=True, exist_ok=True)
            config.save(cfg, cfg_path)
        return _AccountSession(index=idx, cfg_path=cfg_path, cfg=cfg)

    # -- internal helpers ----------------------------------------------
    def _get_account(self, index: int) -> _AccountSession:
        with self._lock:
            for acc in self._accounts:
                if acc.index == index:
                    return acc
        raise KeyError(f"Cuenta no encontrada: {index}")

    def _primary_account(self) -> _AccountSession:
        with self._lock:
            return self._accounts[0]

    def _accounts_snapshot(self) -> list[_AccountSession]:
        with self._lock:
            return list(self._accounts)

    def _active_account(self, acc: _AccountSession) -> bool:
        return any(current is acc for current in self._accounts)

    def _find_window(self, acc: _AccountSession):
        with self._lock:
            title = acc.cfg.window_title
        return self._deps.find_window(title)

    def _log(self, index: int, msg: str, topic: str = "") -> None:
        """`topic` lets a window show the line where it was asked for ("update": the settings), not only in the log."""
        runlog.write_log(self.data_dir, index, msg)
        ev = {
            "type": "log",
            "account": index,
            "message": msg,
            "level": vm.log_level(msg),
        }
        self._emit({**ev, "topic": topic} if topic else ev)

    def _emit_overlay(self, index: int, op: str, args: Any) -> None:
        self._emit({
            "type": "overlay",
            "account": index,
            "op": op,
            "args": _jsonable(args),
        })

    def _emit_reading(self, index: int, raw: dict[str, Any], cfg: Config) -> None:
        payload = _format_reading(raw, cfg)
        self._emit({"type": "reading", "account": index, **payload})

    def _emit_state(self, index: int) -> None:
        snap = self.state()
        acc_entry = next((a for a in snap["accounts"] if a["index"] == index), None)
        ev: dict[str, Any] = {"type": "state", "account": index, "state": snap}
        if acc_entry is not None:
            ev["mode"] = acc_entry["mode"]
            ev["phase"] = acc_entry["phase"]
        self._emit(ev)

    def _claim_window(self, acc: _AccountSession, hwnd: int) -> bool:
        with self._lock:
            owner = self._owned.get(hwnd)
            if owner is not None and owner is not acc:
                return False
            self._owned[hwnd] = acc
            return True

    def _reserve(self, acc: _AccountSession, *, exclusive: bool = False) -> bool:
        with self._lock:
            if not self._active_account(acc) or acc.busy:
                return False
            if self._exclusive not in (None, acc):
                return False
            if exclusive and any(
                other is not acc and (other.busy or other.mode in ("running", "stopping"))
                for other in self._accounts
            ):
                return False
            acc.busy = True
            acc.stop_ev.clear()
            if exclusive:
                self._exclusive = acc
        try:
            self._emit_state(acc.index)
        except Exception:
            with self._lock:
                acc.busy = False
                if self._exclusive is acc and acc.recorder is None:
                    self._exclusive = None
            raise
        return True

    def _release_exclusive(self, acc: _AccountSession) -> None:
        released = False
        with self._lock:
            if self._exclusive is acc:
                self._exclusive = None
                released = True
        if released:
            self._emit_state(acc.index)

    def _on_phase(self, acc: _AccountSession, phase: str) -> None:
        with self._lock:
            acc.phase = phase
        self._emit_state(acc.index)

    def _on_reading(self, acc: _AccountSession, r: dict[str, Any]) -> None:
        with self._lock:
            cfg_copy = copy.deepcopy(acc.cfg)
            acc.last_reading = dict(r)
        self._emit_reading(acc.index, r, cfg_copy)

    def _run_reserved_worker(self, acc: _AccountSession, fn: Callable[[], None],
                             *, start_running: bool = False) -> bool:
        with self._lock:
            if not self._active_account(acc) or not acc.busy:
                return False
            if start_running:
                acc.mode = "running"
                acc.phase = None
                acc.last_reading = {}
            cfg_copy = copy.deepcopy(acc.cfg)
        try:
            if start_running:
                self._emit_reading(acc.index, {}, cfg_copy)
                self._emit_state(acc.index)
        except Exception:
            self._release_reservation(acc)
            raise

        def run() -> None:
            try:
                if not acc.stop_ev.is_set():
                    fn()
            except Exception as e:
                self._log(acc.index, f"Error: {e}")
            finally:
                with self._lock:
                    acc.busy = False
                    if acc.mode in ("running", "stopping"):
                        acc.mode = "idle"
                        acc.phase = None
                    for hwnd in [h for h, owner in self._owned.items() if owner is acc]:
                        del self._owned[hwnd]
                    if acc.recorder is None and self._exclusive is acc:
                        self._exclusive = None
                self._emit_state(acc.index)

        try:
            threading.Thread(target=run, daemon=True).start()
        except Exception:
            self._release_reservation(acc)
            raise
        return True

    def _run_worker(self, acc: _AccountSession, fn: Callable[[], None],
                    *, start_running: bool = False) -> bool:
        if not self._reserve(acc):
            self._log(acc.index, "Ya hay una tarea en marcha")
            return False
        if not self._run_reserved_worker(acc, fn, start_running=start_running):
            self._release_reservation(acc)
            return False
        return True

    def _release_reservation(self, acc: _AccountSession) -> None:
        with self._lock:
            acc.busy = False
            if acc.mode in ("running", "stopping"):
                acc.mode = "idle"
                acc.phase = None
            if acc.recorder is None and self._exclusive is acc:
                self._exclusive = None
        self._emit_state(acc.index)

    # -- snapshot ------------------------------------------------------
    def state(self) -> dict[str, Any]:
        """Return a JSON-serialisable snapshot of all accounts and global capabilities."""
        with self._lock:
            exclusive_idx = self._exclusive.index if self._exclusive is not None else None
            owned_by_hwnd = {hwnd: owner.index for hwnd, owner in self._owned.items()}
            raw_accounts = [
                {
                    "session": acc,
                    "index": acc.index,
                    "cfg": copy.deepcopy(acc.cfg),
                    "mode": acc.mode,
                    "phase": acc.phase,
                    "busy": acc.busy,
                    "recording": acc.recorder is not None,
                    "attacks": acc.bot.attacks_done if acc.bot is not None else 0,
                    "recoveries": getattr(acc.bot, "recoveries_done", 0) if acc.bot is not None else 0,
                    "last_reading": dict(acc.last_reading) if acc.last_reading is not None else None,
                }
                for acc in self._accounts
            ]

        windows = self._deps.list_windows()
        recordings = self._deps.list_recordings(self.rec_dir)
        village_options = [
            {"key": key, "label": label, "help": vm.village_help(key)}
            for key, label in vm.VILLAGES
        ]
        upgrade_options = {
            village: [{"key": key, "label": label, "help": vm.upgrade_help(key, village)}
                      for key, label in vm.upgrades_for(village)]
            for village, _ in vm.VILLAGES
        }
        any_busy_or_running = any(a["busy"] or a["mode"] in ("running", "stopping") for a in raw_accounts)

        account_states: list[dict[str, Any]] = []
        mode_updates: list[tuple[_AccountSession, str]] = []

        for raw in raw_accounts:
            idx = raw["index"]
            cfg: Config = raw["cfg"]
            missing = list(self._deps.calibration_missing(cfg, self.tpl_dir))
            dep_ok = cfg.deployment in recordings
            try:
                win = self._deps.find_window(cfg.window_title)
                game_size: tuple[int, int] | None = (win.client_w, win.client_h)
            except winctl.WindowNotFound:
                game_size = None

            mode = raw["mode"]
            if mode not in ("running", "stopping"):
                mode = "setup" if (missing or not dep_ok) else "idle"
                mode_updates.append((raw["session"], mode))

            running = mode in ("running", "stopping")
            blocked_by_exclusive = exclusive_idx is not None and exclusive_idx != idx
            steps_raw = vm.setup_steps(missing, dep_ok)
            setup_steps = [{**s, "active": bool(s["active"] and not blocked_by_exclusive)} for s in steps_raw]

            if mode == "setup":
                state_title = vm.state_title("setup", None, sum(not s["done"] for s in steps_raw))
            else:
                state_title = vm.state_title("stopping" if mode == "stopping" else mode, raw["phase"])

            win_items = [
                {
                    "hwnd": w.hwnd,
                    "title": w.title,
                    "client_w": w.client_w,
                    "client_h": w.client_h,
                    "in_use": owned_by_hwnd.get(w.hwnd) not in (None, idx),
                    "selected": w.title == cfg.window_title,
                }
                for w in windows
            ]
            chips = [
                {"level": level, "text": text}
                for level, text in vm.chips(game_size, missing, cfg.deployment, dep_ok)
            ]
            phase_steps = [
                {"key": key, "label": label, "state": st}
                for (key, _), (label, st) in zip(vm.PHASES, vm.phase_steps(raw["phase"]))
            ]
            rules = {
                "gold_min": cfg.gold_min,
                "elixir_min": cfg.elixir_min,
                "surrender_pct": cfg.surrender_pct,
                "surrender_time": format_mmss(cfg.surrender_time_s),
                "village": cfg.village,
                "upgrade": cfg.upgrade,
                "villages": village_options,
                "upgrades": upgrade_options.get(cfg.village, upgrade_options["main"]),
                "stop_when_full": bool(cfg.stop_when_full),
                "deployment": cfg.deployment,
                "auto_check_updates": bool(cfg.auto_check_updates),
            }
            can_start = (mode == "idle") and (not raw["busy"]) and (not blocked_by_exclusive)
            can_calibrate = (
                (not raw["busy"])
                and (not running)
                and (not blocked_by_exclusive)
                and (not any_busy_or_running)
                and (not raw["recording"])
            )
            account_states.append({
                "index": idx,
                "title": cfg.account_name or f"Cuenta {idx}",
                "window_title": cfg.window_title,
                "windows": win_items,
                "game_found": game_size is not None,
                "chips": chips,
                "setup_steps": setup_steps,
                "mode": mode,
                "phase": raw["phase"],
                "state_title": state_title,
                "phase_steps": phase_steps,
                "rules": rules,
                "recordings": list(recordings),
                "attacks": raw["attacks"],
                "recoveries": raw["recoveries"],
                "recording": raw["recording"],
                "busy": raw["busy"],
                "blocked_by_exclusive": blocked_by_exclusive,
                "can_start": can_start,
                "can_stop": running,
                "can_calibrate": can_calibrate,
                "can_close": idx != 1 and not raw["busy"] and not running,
                "hint": (
                    "Pulsa F8 o Parar para detener el bucle."
                    if running else
                    "Empieza desde tu pueblo: Batalla, Buscar batalla, Atacar. "
                    "Si la aldea no cumple las reglas pulsa Siguiente hasta encontrar una."
                ),
                "reading": _format_reading(raw["last_reading"], cfg) if raw["last_reading"] is not None else None,
            })

        with self._lock:
            for sess, computed_mode in mode_updates:
                if sess.mode not in ("running", "stopping"):
                    sess.mode = computed_mode

        return {
            "version": self._deps.version,
            "can_add": len(account_states) < accounts.MAX_ACCOUNTS,
            "max_accounts": accounts.MAX_ACCOUNTS,
            "exclusive_account": exclusive_idx,
            "accounts": account_states,
        }

    # -- actions -------------------------------------------------------
    def select_window(self, index: int, title: str) -> None:
        acc = self._get_account(index)
        with self._lock:
            if not self._active_account(acc) or acc.busy or acc.mode in ("running", "stopping"):
                return
        is_in_use = title.endswith(" (en uso)")
        clean_title = title[:-len(" (en uso)")] if is_in_use else title
        if is_in_use:
            self._log(acc.index, "La ventana ya la usa otra cuenta")
            self._emit_state(acc.index)
            return

        windows = self._deps.list_windows()
        with self._lock:
            in_use_hw = {
                w.hwnd
                for w in windows
                if w.title == clean_title
                and self._owned.get(w.hwnd) not in (None, acc)
            }
        if in_use_hw:
            self._log(acc.index, "La ventana ya la usa otra cuenta")
            self._emit_state(acc.index)
            return

        with acc.save_lock:
            with self._lock:
                if not self._active_account(acc) or acc.busy or acc.mode in ("running", "stopping"):
                    return
                acc.cfg.window_title = clean_title
                acc.cfg.account_name = accounts.account_name_from_title(clean_title, f"Cuenta {acc.index}")
                cfg_copy = copy.deepcopy(acc.cfg)
            self.data_dir.mkdir(parents=True, exist_ok=True)
            config.save(cfg_copy, acc.cfg_path)
        self._emit_state(acc.index)

    def set_rules(self, index: int, rules: Mapping[str, Any]) -> str | None:
        acc = self._get_account(index)
        return self._apply_rules(acc, rules)

    def _apply_rules(self, acc: _AccountSession, rules: Mapping[str, Any], *, reserved: bool = False) -> str | None:
        auto_only = bool(rules) and set(rules) == {"auto_check_updates"}
        with acc.save_lock:
            with self._lock:
                if not self._active_account(acc):
                    return "Cuenta no encontrada"
                if not reserved and (acc.busy or acc.mode in ("running", "stopping")) and not auto_only:
                    return "Para la cuenta antes de cambiar las reglas"
                cfg = acc.cfg
                try:
                    gold_min = _parse_int(rules["gold_min"]) if "gold_min" in rules else cfg.gold_min
                    elixir_min = _parse_int(rules["elixir_min"]) if "elixir_min" in rules else cfg.elixir_min
                    surrender_pct = _parse_int(rules["surrender_pct"]) if "surrender_pct" in rules else cfg.surrender_pct
                except (ValueError, TypeError):
                    return "Oro, elixir y % deben ser números enteros"

                try:
                    if "surrender_time" in rules:
                        raw_t = rules["surrender_time"]
                        if not isinstance(raw_t, str):
                            raise ValueError(f"Tiempo invalido: '{raw_t}' (usa m:ss, por ejemplo 2:20)")
                        surrender_time_s = parse_mmss(raw_t)
                    elif "surrender_time_s" in rules:
                        surrender_time_s = _parse_int(rules["surrender_time_s"])
                    else:
                        surrender_time_s = cfg.surrender_time_s
                except (ValueError, TypeError) as e:
                    return str(e)

                village = rules.get("village", cfg.village)
                if not isinstance(village, str) or village not in dict(vm.VILLAGES):
                    return "Aldea no valida"
                upgrade = rules.get("upgrade", cfg.upgrade)
                if not isinstance(upgrade, str) or upgrade not in dict(vm.UPGRADES):
                    return "Mejora no valida"

                cfg.gold_min = gold_min
                cfg.elixir_min = elixir_min
                cfg.surrender_pct = surrender_pct
                cfg.surrender_time_s = surrender_time_s
                cfg.village = village
                cfg.upgrade = vm.upgrade_to_save(village, upgrade, cfg.upgrade)
                if "deployment" in rules and str(rules["deployment"]):
                    cfg.deployment = str(rules["deployment"])
                if "stop_when_full" in rules:
                    cfg.stop_when_full = bool(rules["stop_when_full"])
                if "auto_check_updates" in rules:
                    cfg.auto_check_updates = bool(rules["auto_check_updates"])
                cfg_copy = copy.deepcopy(cfg)

            self.data_dir.mkdir(parents=True, exist_ok=True)
            config.save(cfg_copy, acc.cfg_path)
        self._emit_state(acc.index)
        return None

    def start(self, index: int, dry: bool = False, rules: Mapping[str, Any] | None = None) -> str | None:
        acc = self._get_account(index)
        if not self._reserve(acc):
            return "Ya hay una tarea en marcha"
        try:
            if rules is not None:
                err = self._apply_rules(acc, rules, reserved=True)
                if err:
                    self._release_reservation(acc)
                    return err
            with acc.save_lock:
                with self._lock:
                    available = self._active_account(acc) and acc.busy
                    if available:
                        cfg_snapshot = copy.deepcopy(acc.cfg)
            if not available:
                self._release_reservation(acc)
                return "Cuenta no disponible"
            if acc.stop_ev.is_set():
                self._release_reservation(acc)
                return None
            err = self._deps.preflight_check(
                cfg_snapshot, self.tpl_dir, self.rec_dir, dry,
                find_window=lambda: self._find_window(acc),
            )
            if acc.stop_ev.is_set():
                self._release_reservation(acc)
                return None
            if err:
                self._release_reservation(acc)
                self._log(acc.index, err)
                return None
            self._find_window(acc)
        except winctl.WindowNotFound as e:
            self._release_reservation(acc)
            self._log(acc.index, str(e))
            return None
        except Exception:
            self._release_reservation(acc)
            raise
        if acc.stop_ev.is_set():
            self._release_reservation(acc)
            return None

        def job() -> None:
            try:
                if acc.stop_ev.is_set():
                    return
                win = self._find_window(acc)
            except winctl.WindowNotFound as e:
                self._log(acc.index, str(e))
                return
            if acc.stop_ev.is_set():
                return
            if not self._claim_window(acc, win.hwnd):
                self._log(acc.index, "La ventana ya la usa otra cuenta")
                return
            self._emit_state(acc.index)
            rec = None if dry else self._deps.load_recording(cfg_snapshot.deployment, self.rec_dir)
            g = self._deps.real_game(
                win, cfg_snapshot, rec, acc.stop_ev, self.tpl_dir,
                debug_dir=accounts.debug_dir(self.data_dir, acc.cfg_path.name),
            )
            g.log = lambda msg: self._log(acc.index, msg)
            b = self._deps.bot_cls(
                g, cfg_snapshot, lambda msg: self._log(acc.index, msg), acc.stop_ev, dry_run=dry,
                on_phase=lambda p: self._on_phase(acc, p),
                on_reading=lambda r: self._on_reading(acc, r),
                on_stuck=lambda reason, screens: runlog.write_stuck(self.data_dir, acc.index, reason, screens),
            )
            with self._lock:
                acc.bot = b
            self._log(acc.index, "Simulacion (no pulsa nada)" if dry else "Empezando bucle de ataques (F8 para parar)")
            if dry and cfg_snapshot.village != "builder":
                b.run_once()
            else:
                b.run()
            self._log(acc.index, "Parado")

        if not self._run_reserved_worker(acc, job, start_running=True):
            self._release_reservation(acc)
        return None

    def stop(self, index: int) -> None:
        acc = self._get_account(index)
        changed = False
        with self._lock:
            acc.stop_ev.set()
            if acc.mode == "running":
                acc.mode = "stopping"
                changed = True
        if changed:
            self._emit_state(acc.index)
        self._log(acc.index, "Parando...")

    def read_now(self, index: int) -> None:
        acc = self._get_account(index)

        def job() -> None:
            win = self._find_window(acc)
            frame = self._deps.grab(win)
            with self._lock:
                cfg_copy = copy.deepcopy(acc.cfg)
            vals = {
                k: self._deps.read_number(frame, cfg_copy.regions[k])
                for k in ("gold", "elixir", "damage") if k in cfg_copy.regions
            }
            left = self._deps.read_time_left(frame, cfg_copy.regions["timer"]) if "timer" in cfg_copy.regions else None
            reading = {
                "gold": vals.get("gold"),
                "elixir": vals.get("elixir"),
                "damage": vals.get("damage"),
                "time_left": left,
            }
            with self._lock:
                acc.last_reading = dict(reading)
            self._emit_reading(acc.index, reading, cfg_copy)
            self._log(acc.index, f"Lectura: {vals} · reloj {left}")

        self._run_worker(acc, job)

    def _calibrate_step(self, acc: _AccountSession, win: Any, name: str, kind: str, banner: str) -> None:
        guide = self._deps.suggested_region(name) if kind == "region" else None
        with self._lock:
            cfg_copy = copy.deepcopy(acc.cfg)
        known = cfg_copy.buttons.get(name) if kind == "button" else None
        avoid = guide or (known and (known[0] - 0.07, known[1] - 0.09, known[0] + 0.07, known[1] + 0.09))
        order = ("middle", "top", "bottom") if kind == "region" else ("top", "middle", "bottom")

        def say(text: str) -> None:
            self._emit_overlay(acc.index, "ov_banner", (text, avoid, order))

        say(banner)
        self._emit_overlay(acc.index, "ov_guide", guide)
        updated_cfg = self._deps.run_step(
            win, cfg_copy, name, kind, self.tpl_dir,
            on_rect=lambda r: self._emit_overlay(acc.index, "ov_rect", r),
            on_click=lambda p: self._emit_overlay(acc.index, "ov_marker", (p, name)),
            on_invalid=lambda m: say(f"Atencion: {m}"),
        )
        with acc.save_lock:
            with self._lock:
                updated_cfg.auto_check_updates = acc.cfg.auto_check_updates
                acc.cfg = updated_cfg
                saved_cfg = copy.deepcopy(updated_cfg)
            self.data_dir.mkdir(parents=True, exist_ok=True)
            config.save(saved_cfg, acc.cfg_path)
        if kind == "region":
            self._emit_overlay(acc.index, "ov_guide", None)
            self._emit_overlay(acc.index, "ov_saved", (name, saved_cfg.regions[name]))

    def calibrate(self, index: int) -> None:
        acc = self._get_account(index)
        if not self._reserve(acc, exclusive=True):
            self._log(acc.index, "Para los demas bots antes de calibrar o grabar")
            return
        steps = list(self._deps.calibration_steps)

        def job() -> None:
            if acc.stop_ev.is_set():
                return
            win = self._find_window(acc)
            if acc.stop_ev.is_set():
                return
            self._emit_overlay(acc.index, "ov_clear", None)
            for i, (name, kind, prompt) in enumerate(steps, 1):
                if acc.stop_ev.is_set():
                    self._log(acc.index, "Calibracion cancelada")
                    self._emit_overlay(acc.index, "ov_hide", 0)
                    return
                self._log(acc.index, f"[{name}] {prompt}")
                self._calibrate_step(acc, win, name, kind, f"Paso {i} de {len(steps)}: {prompt}")
            self._emit_overlay(acc.index, "ov_banner", "Calibracion terminada: estas son las zonas guardadas")
            self._log(acc.index, "Calibracion terminada")
            self._emit_overlay(acc.index, "ov_hide", 4000)

        if not self._run_reserved_worker(acc, job):
            self._release_reservation(acc)

    def calibrate_timer(self, index: int) -> None:
        acc = self._get_account(index)
        if not self._reserve(acc, exclusive=True):
            self._log(acc.index, "Para los demas bots antes de calibrar o grabar")
            return

        def job() -> None:
            if acc.stop_ev.is_set():
                return
            win = self._find_window(acc)
            if acc.stop_ev.is_set():
                return
            prompt = "Entra en una batalla y arrastra un rectangulo sobre el reloj (ej. 2m 51s)"
            self._log(acc.index, f"[timer] {prompt}")
            self._calibrate_step(acc, win, "timer", "region", prompt)
            self._log(acc.index, "Reloj calibrado")
            self._emit_overlay(acc.index, "ov_hide", 2500)

        if not self._run_reserved_worker(acc, job):
            self._release_reservation(acc)

    def start_record(self, index: int, name: str) -> None:
        acc = self._get_account(index)
        clean_name = (name or "").strip()
        if not clean_name:
            return
        with self._lock:
            if acc.recorder is not None:
                return
        if not self._reserve(acc, exclusive=True):
            self._log(acc.index, "Para los demas bots antes de calibrar o grabar")
            return
        try:
            win = self._find_window(acc)
            if acc.stop_ev.is_set():
                self._release_reservation(acc)
                return
        except winctl.WindowNotFound as e:
            self._release_reservation(acc)
            self._log(acc.index, str(e))
            return
        except Exception:
            self._release_reservation(acc)
            raise
        try:
            rec_obj = self._deps.recorder_cls.for_window(win, clean_name)
            rec_obj.start()
        except Exception as e:
            self._release_reservation(acc)
            self._log(acc.index, f"No pude empezar a grabar: {e}")
            return
        with self._lock:
            if not self._active_account(acc) or acc.stop_ev.is_set():
                cancelled = True
            else:
                cancelled = False
                acc.busy = False
                acc.recorder = rec_obj
        if cancelled:
            try:
                rec_obj.stop()
            finally:
                self._release_reservation(acc)
            return
        self._log(acc.index, f"Grabando '{clean_name}': haz tu despliegue en el juego y pulsa F9")
        self._emit_state(acc.index)

    def end_record(self, index: int) -> None:
        acc = self._get_account(index)
        with self._lock:
            rec_obj = acc.recorder
            if rec_obj is None:
                return
            acc.recorder = None
        rec = rec_obj.stop()
        self._release_exclusive(acc)
        if rec.events:
            self._deps.save_recording(rec, self.rec_dir)
            with acc.save_lock:
                with self._lock:
                    acc.cfg.deployment = rec.name
                    cfg_copy = copy.deepcopy(acc.cfg)
                self.data_dir.mkdir(parents=True, exist_ok=True)
                config.save(cfg_copy, acc.cfg_path)
            self._log(acc.index, f"Guardado '{rec.name}' ({len(rec.events)} eventos)")
        else:
            self._log(acc.index, "Grabacion vacia: no se guardo")
        self._emit_state(acc.index)

    def add_account(self) -> int | None:
        primary = self._primary_account()
        with self._lock:
            at_max = len(self._accounts) >= accounts.MAX_ACCOUNTS
        if at_max:
            self._log(primary.index, f"Ya hay el maximo de cuentas ({accounts.MAX_ACCOUNTS})")
            return None
        try:
            filename, _ = accounts.add_account(self.data_dir)
        except (ValueError, OSError) as e:
            self._log(primary.index, f"No se pudo anadir la cuenta: {e}")
            return None
        sess = self._load_session(filename)
        with self._lock:
            self._accounts.append(sess)
        self._emit_state(sess.index)
        return sess.index

    def close_account(self, index: int) -> bool:
        if index == 1:
            return False
        acc = self._get_account(index)
        with self._lock:
            if not self._active_account(acc):
                return False
            if acc.busy or acc.mode in ("running", "stopping"):
                busy = True
            else:
                busy = False
                acc.stop_ev.set()
                rec_obj = acc.recorder
                acc.recorder = None
                for hwnd in [h for h, owner in self._owned.items() if owner is acc]:
                    del self._owned[hwnd]
                if self._exclusive is acc:
                    self._exclusive = None
                self._accounts = [a for a in self._accounts if a is not acc]
        if busy:
            self._log(acc.index, "Para la cuenta antes de cerrarla")
            return False
        if rec_obj is not None:
            try:
                rec_obj.stop()
            except Exception:
                pass
        accounts.remove_account(self.data_dir, acc.cfg_path.name)
        self._emit_state(index)
        return True

    def stop_all(self) -> None:
        with self._lock:
            accounts_snapshot = list(self._accounts)
            changed = []
            for acc in accounts_snapshot:
                acc.stop_ev.set()
                if acc.mode == "running":
                    acc.mode = "stopping"
                    changed.append(acc)
        for acc in accounts_snapshot:
            if acc in changed:
                try:
                    self._emit_state(acc.index)
                except Exception:
                    pass
            try:
                self._log(acc.index, "Parando...")
            except Exception:
                pass

    def end_record_all(self) -> None:
        for acc in self._accounts_snapshot():
            with self._lock:
                has_rec = acc.recorder is not None
            if has_rec:
                self.end_record(acc.index)

    def check_update(self, manual: bool = True) -> None:
        primary = self._primary_account()
        try:
            info = self._deps.updater.check(self._deps.version)
        except Exception as e:
            if manual:
                self._log(primary.index, f"No se pudo comprobar actualizaciones: {e}", topic="update")
            return
        if info:
            with self._lock:
                self._pending_update = info
            self._emit({
                "type": "update",
                "account": primary.index,
                "manual": manual,
                "info": {
                    "version": info.version,
                    "url": info.url,
                    "sha256": info.sha256,
                    "size": info.size,
                    "notes": info.notes,
                },
            })
        elif manual:
            self._log(primary.index, f"Estas al dia (v{self._deps.version})", topic="update")

    def install_update(self) -> None:
        primary = self._primary_account()
        with self._lock:
            uinfo = self._pending_update
        if uinfo is None:
            return
        if not self._deps.is_frozen():
            self._log(primary.index, "Estas ejecutando desde el codigo: actualiza con git pull", topic="update")
            return
        with self._lock:
            any_busy = any(a.busy for a in self._accounts)
        if any_busy:
            self._log(primary.index, "Para el bot antes de actualizar", topic="update")
            return

        def job() -> None:
            exe = Path(self._deps.executable())
            dest = self._deps.updater.new_path_for(exe)
            last = [0]

            def progress(n: int) -> None:
                if n - last[0] >= 10_000_000 or (uinfo.size and n >= uinfo.size):
                    last[0] = n
                    self._log(primary.index, f"Descargando... {n // 1_000_000} MB", topic="update")

            self._log(primary.index, f"Descargando v{uinfo.version}...", topic="update")
            self._deps.updater.download(uinfo, dest, progress=progress)
            self._log(primary.index, "Hash correcto. Instalando y reiniciando...", topic="update")
            self._deps.updater.apply_update(dest, exe)
            self._emit({"type": "quit", "account": primary.index})

        def reported_job() -> None:
            try:
                job()
            except Exception as e:                # the settings would go on saying "Descargando"
                self._log(primary.index, f"Error: {e}", topic="update")

        self._run_worker(primary, reported_job)

    def stuck_summary(self) -> list[dict[str, Any]]:
        """Aggregate stuck_*.jsonl records by normalised reason with count and latest record metadata."""
        records = runlog.read_stuck_dir(self.logs_dir)
        counts = runlog.count_stuck(records)
        latest: dict[str, tuple[tuple[str, int], dict[str, Any]]] = {}
        for idx, rec in enumerate(records):
            reason = rec.get("reason")
            if not reason:
                continue
            norm = runlog.normalize_reason(str(reason))
            key = (str(rec.get("time") or ""), idx)
            prev = latest.get(norm)
            if prev is None or key >= prev[0]:
                latest[norm] = (key, rec)
        return [
            {
                "reason": reason,
                "count": count,
                "time": str(latest[reason][1].get("time") or "") if reason in latest else "",
                "screens": dict(latest[reason][1].get("screens") or {}) if reason in latest else {},
            }
            for reason, count in counts
        ]

    def dispose(self) -> None:
        """Signal all workers to stop, stop active recorders, and clear ownership state."""
        recorders: list[Any] = []
        with self._lock:
            for acc in self._accounts:
                acc.stop_ev.set()
                if acc.recorder is not None:
                    recorders.append(acc.recorder)
                    acc.recorder = None
            self._owned.clear()
            self._exclusive = None
        for rec in recorders:
            try:
                rec.stop()
            except Exception:
                pass
