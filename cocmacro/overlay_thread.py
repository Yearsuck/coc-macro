"""Dedicated Tkinter thread hosting click-through calibration overlays."""
import queue
import threading
import tkinter as tk
from typing import Any, Callable

from cocmacro import overlay

_STOP = object()
_POLL_MS = 20


class OverlayThread:
    """Runs `overlay.Overlay` on its own thread with a hidden Tk root, fed by a queue."""

    def __init__(
        self,
        find_window: Callable[[int], Any] | None = None,
        *,
        overlay_cls: Any = overlay.Overlay,
        tk_factory: Callable[[], Any] = tk.Tk,
    ) -> None:
        self._find_window = find_window
        self._overlay_cls = overlay_cls
        self._tk_factory = tk_factory
        self._q: queue.Queue[Any] = queue.Queue()
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._closed = False

    def handle(self, op: str, args: Any = None, account: int = 1) -> None:
        """Queue an overlay operation (`ov_*`) for `account`. Never blocks or raises."""
        with self._lock:
            if self._closed:
                return
            self._q.put((int(account), str(op), args))
            if self._thread is None:
                self._thread = threading.Thread(target=self._run, daemon=True, name="overlay-tk")
                self._thread.start()

    def close(self) -> None:
        """Stop the overlay thread and destroy its hidden Tk root."""
        with self._lock:
            if self._closed:
                return
            self._closed = True
            t = self._thread
        if t is None:
            return
        self._q.put(_STOP)
        if threading.current_thread() is not t:
            t.join(timeout=2.0)

    def _run(self) -> None:
        root = None
        overlays: dict[int, Any] = {}
        hide_after_ids: dict[int, Any] = {}
        try:
            root = self._tk_factory()
            root.withdraw()
        except Exception:
            return

        def get_overlay(account: int) -> Any:
            ov = overlays.get(account)
            if ov is None:
                if self._find_window is not None:
                    ov = self._overlay_cls(root, find_window=lambda idx=account: self._find_window(idx))
                else:
                    ov = self._overlay_cls(root)
                overlays[account] = ov
            return ov

        def cancel_hide(account: int) -> None:
            aid = hide_after_ids.pop(account, None)
            if aid is not None:
                try:
                    root.after_cancel(aid)
                except Exception:
                    pass

        def dispatch(account: int, op: str, args: Any) -> None:
            ov = get_overlay(account)
            if op != "ov_hide":
                cancel_hide(account)
            if op == "ov_banner":
                if isinstance(args, (tuple, list)):
                    ov.banner(*args)
                else:
                    ov.banner(args)
            elif op == "ov_guide":
                ov.guide(args)
            elif op == "ov_rect":
                ov.rect(args)
            elif op == "ov_marker":
                ov.marker(*args)
            elif op == "ov_saved":
                ov.saved_rect(*args)
            elif op == "ov_clear":
                ov.clear()
            elif op == "ov_hide":
                cancel_hide(account)
                delay = int(args or 0)
                if delay <= 0:
                    ov.hide()
                else:
                    hide_after_ids[account] = root.after(delay, ov.hide)

        def poll() -> None:
            stop = False
            while True:
                try:
                    item = self._q.get_nowait()
                except queue.Empty:
                    break
                if item is _STOP:
                    stop = True
                    break
                account, op, args = item
                try:
                    dispatch(account, op, args)
                except Exception:
                    pass
            if stop:
                for ov in overlays.values():
                    try:
                        ov.hide()
                    except Exception:
                        pass
                try:
                    root.quit()
                except Exception:
                    pass
                return
            try:
                root.after(_POLL_MS, poll)
            except Exception:
                pass

        try:
            root.after(_POLL_MS, poll)
            root.mainloop()
        except Exception:
            pass
        finally:
            if root is not None:
                try:
                    root.destroy()
                except Exception:
                    pass
