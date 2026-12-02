# CoC Macro

Windows desktop bot (Python 3.12+, Tkinter) for Clash of Clans in Google Play Games for PC: search,
read loot by OCR, attack, surrender, upgrade between attacks. It works in the background through
Win32 (`PrintWindow` capture, `PostMessage` input). Supercell forbids bots: the README says so, keep it.
Commit messages and docs are in English; the maintainer talks to agents in Spanish.

## Commands

```powershell
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt -r requirements-build.txt
python -m cocmacro                         # run from source
python -m pytest                           # unit tests (766 collected, integration excluded)
python -m pytest -m integration            # needs the game window open: never in an agent run
powershell -File scripts\build_exe.ps1     # dist\CoCMacro.exe (PyInstaller, one file)
```

`test_gui_tabs.py::test_a_big_screen_gets_the_default_size` fails on `develop` on the maintainer's machine
(1 failed, 765 passed on 2026-12-02); it was not investigated. Check the untouched base before blaming a change.

## Layout

`cocmacro/`: `bot.py` state machine, `decisions.py` pure attack/surrender rules, `upgrades.py`,
`game.py` (`RealGame`, the only place that talks to Win32 and vision), `vision.py`/`ocr.py`/`templates.py`,
`gui.py` + `viewmodel.py` (pure formatting), `config.py`, `accounts.py`, `updater.py`. Shipped OCR and
template assets: `glyphs.npz`, `counter_*.npz`, `defaults/templates`. `tests/` mocks Win32 with `FakeGame`
and masked fixtures. Details: `docs/architecture.md`, `docs/development.md`. Plans and notes:
`docs/superpowers/`.

## Rules specific to this repo

- **Never open the game, click, or run `-m integration`** from an agent: it drives a real account. Unit
  tests only.
- `data/` (settings, calibration, recordings), `config.json`, `recordings/` and `tests/fixtures/raw/` hold
  screen crops of a personal game session and are gitignored: never read them into a prompt, never commit
  or share them. The repo is public: no account names, no screenshots of a real village.
- Logic goes in pure modules (`decisions.py`, `viewmodel.py`) with a test; `bot.py` talks to the world only
  through the `Game` protocol so it stays testable with `FakeGame`.
- New runtime assets must be added to `scripts\build_exe.ps1` (`--add-data`), or the exe misses them.
- Keep `docs/architecture.md` in step with structural changes (same PR).

## Git and releases

Gitflow is global (`develop` integration, `main` released, `feature|fix|chore/<slug>`, atomic Conventional
Commits, no trailers). Specific here: no CI exists, so run `python -m pytest` before every push. A release
commit `chore(release): X.Y.Z` bumps three places: `cocmacro/__init__.py` (`__version__`), `pyproject.toml`
and the `__version__` mention in `docs/architecture.md` (search for the old version); then merge to `main`, tag `vX.Y.Z`, build the exe and
publish it on GitHub Releases (the in-app updater reads Releases and checks the SHA-256). Always ask first.

<!-- ai-hub:delegation:start -->
## Delegation (orchestrating agents only)

If you are the orchestrating agent (Claude, Codex, ...) and not an `agy` agent launched from a
`.agy-spec-*.md` file: when the work is worth it (more than ~3 files, lots to read, or parallelisable; small edits stay inline) and the model quota is not exhausted, investigate and
implement through `agy` (or `copilot`) agents with the `agent-delegation` skill (`~/.claude/skills/agent-delegation/SKILL.md`).
agy models: `gemini-3.8-flash-high` (default) or `claude-opus-4-6-thinking`; one out of quota -> use
the other, or switch to `copilot` (model per subtask: skill `references/copilot-models.md`). Long prompts go in a spec `.md` inside the agent's worktree (templates in the skill),
never typed into the terminal. Full rule: `~/Documents/GitHub/ai-hub/rules/delegation.md`.
<!-- ai-hub:delegation:end -->
