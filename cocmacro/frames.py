"""Frames at a fixed reference size, whatever the size of the game window.

Button templates and OCR glyphs are pixel-scale dependent and were cut at 1296 px wide.
The window can be resized (same aspect ratio), so every capture is rescaled to that width
before matching or reading.
"""
import cv2
import numpy as np

from cocmacro import winctl

REF_W = 1296


def normalize(frame: np.ndarray) -> np.ndarray:
    h, w = frame.shape[:2]
    if w == REF_W:
        return frame
    interp = cv2.INTER_AREA if w > REF_W else cv2.INTER_CUBIC
    return cv2.resize(frame, (REF_W, round(h * REF_W / w)), interpolation=interp)


def grab(win: winctl.GameWindow) -> np.ndarray:
    """A capture that failed is a black frame: nothing matches, nothing reads, and whoever is polling looks again.
    Raising here would surrender a live battle over one bad frame. The launch check asks winctl.capture itself."""
    try:
        frame = winctl.capture(win)
    except winctl.CaptureFailed:
        frame = np.zeros((max(1, win.client_h or 729), max(1, win.client_w or REF_W), 3), dtype=np.uint8)
    return normalize(frame)
