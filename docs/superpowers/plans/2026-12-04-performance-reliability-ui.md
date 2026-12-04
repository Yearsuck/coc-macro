# Performance, reliability and UI (approved 2026-12-04)

## Decision: stay in Python, no Rust rewrite

- The heavy work is OpenCV `matchTemplate` and Win32 calls, both native already. Rust would call the same code.
- The failures fixed lately are lost taps, unexpected popups, unrecognised screens and OCR readings. They come
  from the game and from perception logic, not from the language.
- A rewrite throws away behaviour that was verified live and about 6 k lines of tests.
- Revisit only if, after phase 1, profiling shows Python code itself as the hot spot.

## Measurements (2026-12-04)

Synthetic 1296x729 noise frame, shipped `next` template (78x52), 16 cores, OpenCV 5.0.0. Capture time with the
real window was not measured.

| Operation | Time per match |
|---|---|
| Full frame, colour (today) | 133 ms |
| Full frame, grayscale | 29 ms |
| Region of template + 80 px, colour | 2.3 ms |
| Resize 1920x1080 to 1296 wide | 4.5 ms |

`screen_is("battle")` can run three full-frame matches, about 400 ms, inside loops that poll every 500 ms.

## Phase 1: performance

1. Add a per-template search region for buttons the game draws at a fixed place; `templates.score` searches only
   there. Moving things (list rows, boat, cart, wall bar, popups) keep the full frame. No full-frame fallback for
   fixed ones: "not there" is the common answer while waiting.
2. One capture per decision: waits and recovery pass a single frame to every check.
3. Measure before and after: time per poll and process CPU.

Acceptance: fixed-button checks at least 20x faster; unit tests pass; region positions checked against masked
fixtures, then one supervised live run by the maintainer (small and large window).

Grayscale is not used: some templates differ only in colour.

## Phase 2: reliability

1. Write the log to a rotating file per account in `data/logs/`. Today it only lives in the window and is lost on
   close or crash.
2. Record every `_Stuck` with its reason and the screen scores; a small script counts the causes.
3. Check the result of `PrintWindow` and treat a failed or black capture as its own error; declare ctypes
   `argtypes`/`restype` for the GDI calls.
4. After one or two weeks of logs, fix the top causes, each with a regression test. If they are screen-detection
   ones, replace the scattered checks with a single pure "which screen is this" classifier.

## Phase 3: UI

1. Mockup in Claude Design first: account tab (state, readings, rules, log), setup steps, stuck history. No real
   village screenshots and no account names.
2. Then choose the toolkit:
   - `pywebview` + HTML/CSS (recommended): the mockup becomes the UI, and the manual relayout code in `gui.py`
     goes away. Needs the WebView2 runtime.
   - PySide6: native widgets, much larger exe than today's 68 MB.
   - Stay on Tk and restyle: cheapest, limited result.
3. Move the worker, window claiming and message queue out of `gui.py` into a UI-free controller with tests, then
   build the new view on it. Add new assets to `scripts\build_exe.ps1`.

## Order

Phases 1 and 2 are independent (`feature/template-regions`, `feature/run-logs`). Phase 3 follows, so the new UI
can show what phase 2 records.
