# Night village mode

Goal: a mode of its own that only farms the Builder Base (night village). Today the Builder Base is visited
only by `walls` mode while it waits for a free builder. Nothing is attacked in the main village.

## Behaviour

- New mode `"night"`, label **"Solo aldea nocturna"**, in `viewmodel.MODES` after "Mejorar muros".
- `Bot.run()` in this mode loops: leave results/menus, `_farm_builder_base()`, repeat. No `spend_free_slots`,
  no `wait_if_full`, no `run_once` (no main-village search or attack).
- Ends when the visit says `full` (Builder Base gold storage full: nothing left to farm) or after
  `FARM_FAIL_LIMIT` failures in a row (existing `_farm_off`). Both log the reason and stop the run.
  A `_Stuck` goes through the existing `_recover` path.
- `dry_run`: no clicks, the loop logs once and stops (same as other modes).
- The GUI needs no new widget: the combo lists `MODES`. `hero_option_applies` stays `busy` only.
  Add the help text: "Solo farmea la aldea pequena: ataca, recoge el carro y vuelve. Para al llenarse el oro de la aldea pequena."
- Old `config.json` files load unchanged (`mode` stays a string; unknown modes already fall back to "none").

## Code

1. `viewmodel.py`: add `("night", "Solo aldea nocturna")` to `MODES`, its `MODE_HELP` entry.
2. `bot.py`: extract the main-loop body into `_night_loop()`; `run()` calls it first when `cfg.mode == "night"`.
   Reuse `_farm_builder_base`, `_leave_builder_base`, `_reload_if_disconnected`, `_recover`.
   `_farm_builder_base` returns False when full/failing: the loop stops there.
3. `docs/architecture.md`: one line for the mode (same PR).

## Tests (lean, parametrized, `FakeGame`)

- `test_bot_modes.py`: night mode makes no main-village search/attack/upgrade calls, visits until `full`, then stops.
- Three failed visits in a row stop the run with the log line.
- `test_viewmodel.py`: `mode_label` / `mode_from_label` round trip includes `night`.

## Not verified

Live run on the real game: never done from an agent (AGENTS.md). The user runs one visit by hand.

## Open decisions

- When the Builder Base gold is full: stop (planned) or wait and check again every N minutes.
