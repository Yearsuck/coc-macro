# Web UI redesign

Status: mockup and icon approved by the maintainer on 2026-12-25.
Branch `feature/ui-redesign`, worktree `coc-macro-public.wt/ui-redesign`.

Goal: easier to understand, better looking, simpler icon. No bot behaviour changes. `--tk` is not touched.

## Direction

- One question per screen: setup (what is missing), ready (what will it do), attacking (what is it doing).
- The rules read as sentences with the values inside them. Village is chosen with four tiles.
- Dusk-blue shell, light board for content, gold only for the main action and accents, red only for Stop.
- Rubik (OFL), bundled in `webui/` with its licence. No Supercell art or fonts.
- Icon: gold tower with a play triangle cut out. `scripts/make_icon.py` generates `logo.png` and `icon.ico`.

## Where every control goes

| Today | New place |
|---|---|
| Sidebar accounts, add account | Tabs in the top bar (max 4) |
| Atascos | Top bar |
| Window select, refresh | "Cambiar ventana" under the title; open by itself when the game is not found |
| Chips | Connection line; missing calibration or deployment is shown by the setup screen |
| Start, Stop | One button in one place: Empezar or Parar |
| Dry run | Under Empezar |
| Hint, attack count, recoveries | Line under the title |
| Phase stepper | Attacking screen; hidden in phases that are not steps |
| Reading tiles | Attacking screen; when ready, behind "Ver lo que lee el bot" with "Leer ahora" |
| Gold, elixir, damage, clock, upgrade, deployment, stop when full | Sentences on the ready screen |
| Record deployment | Next to the deployment select |
| Calibrate, calibrate clock | "Volver a calibrar" |
| Log | Last lines while attacking, full log behind "Actividad" |
| Logs folder, updates, close account | Ajustes |
| Modals: notice, record, close account, update | Same, restyled |

## Rules hidden per village

A hidden field keeps its value, because Start sends all of them.

- `builder`: loot, surrender, deployment and stop-when-full (its loop does not read them).
- `clan_games`: between attacks and stop-when-full. Loot and surrender stay: main-village attacks use them.

## Constraints

- `rule-village` and `rule-upgrade` stay as `<select>`; the tiles drive the select (tests pin ids and `.value`).
- No `innerHTML`, no dialogs, no `http(s)://` in HTML or CSS.
- `int("500.000")` fails in the controller: show separators, strip them before sending.
- State refreshes every 2 s: cache by signature so focus, edits and transitions survive.
- `viewmodel.py`: fix missing accents in labels and help only. Log texts and `_LOG_*` prefixes stay.
- A live bot runs from the main checkout: work only in the worktree, never launch the app against `data/`.

## Commits

1. `feat(ui): simpler icon`
2. `fix(ui): accents in the labels and help`
3. `feat(ui): redesign the web interface` (with tests)
4. `docs: user guide and architecture for the new interface`

## Verification

- Real `index.html` in a browser with a fake `pywebview.api` (harness outside `webui/`, invented names).
- Screenshots at 1040x780 and 800x600: setup, ready, attacking, stopping, phase without step, game not found,
  each village, rule error, every modal, stuck history empty and filled.
- Keyboard focus, and typing in a rule across a state refresh.
- Full `python -m pytest`. Independent PR review before merging into `develop`.
- Not covered: the packaged exe and a real run on the game.
