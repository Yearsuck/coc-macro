import tkinter as tk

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
