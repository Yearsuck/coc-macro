# Damage misread, yellow loot, resource use

## 1. Surrender before the attack does anything (reported: damage reads "700%")
`decisions.should_surrender` accepts any `pct > surrender_pct`; `ocr.read_number` has no upper bound.
- Ignore damage readings above 100.
- Require two battle polls in a row over the threshold before surrendering.
- Tests: parametrized in `test_decisions.py` and one `FakeGame` battle in `test_bot.py`.

## 2. Loot unreadable with a bonus active (yellowish digits), on another device
Cause unknown. `ocr.YELLOW_BLUE` was measured on one machine. Needs crops of the failing numbers from
`data/debug` on that device (sent by the user, digits only), then a masked fixture, a failing test and the fix.
No threshold is changed without a sample.

## 3. Resource use
- `templates` reads each PNG from disk on every match: cache them.
- A battle poll captures the window once per check (screen, damage, clock): share one frame per poll.
- Measure CPU time per poll before and after. Measured: reading a PNG 0.45 ms (cached 0.03 ms), matching it on a
  full frame about 126 ms of CPU, so matching dominates and the cache alone saves little.

`fast-anything` (ports hot Python functions to Rust) is not used: the heavy work is OpenCV and Win32 calls,
already native, and it adds a Rust toolchain and agent runs.
