import tkinter as tk
from pathlib import Path

import cv2

import pytest
from cocmacro import winctl


@pytest.fixture(autouse=True)
def reset_winctl_input_state(monkeypatch):
    """Keep activation state from leaking between tests."""
    for name, value in (("_games_cache", (0.0, [])), ("_last_active_hwnd", 0), ("_last_active_at", 0.0),
                        ("_inactive_game_hwnds", set()), ("_activated", None)):
        monkeypatch.setattr(winctl, name, value)


@pytest.fixture(scope="session")
def tk_root():
    """One Tk root for the whole run: creating a second one after destroying the first fails at random on
    Windows, which used to skip every GUI test of the later module."""
    try:
        root = tk.Tk()
    except tk.TclError as e:
        pytest.skip(f"no display: {e}")
    yield root
    root.destroy()


UI_FIXTURES = Path(__file__).parent / "fixtures" / "ui"


@pytest.fixture(autouse=True)
def skip_without_private_captures(monkeypatch):
    """The captures in fixtures/ui show a real village, so they are not published: whoever has them locally runs
    those tests, everyone else skips them."""
    real = cv2.imread

    def imread(path, *args):
        p = Path(path)
        if p.parent == UI_FIXTURES and not p.exists():
            pytest.skip(f"private capture not present: {p.name}")
        return real(path, *args)

    monkeypatch.setattr(cv2, "imread", imread)
