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
powershell -File scripts\build_installer.ps1  # dist\CoCMacro-Setup.exe (Inno Setup 6, wraps that exe)
```


## Layout

`cocmacro/`: `bot.py` state machine, `decisions.py` pure attack/surrender rules, `upgrades.py`,
`game.py` (`RealGame`, the only place that talks to Win32 and vision), `vision.py`/`ocr.py`/`templates.py`,
`gui.py` + `viewmodel.py` (pure formatting), `config.py`, `accounts.py`, `updater.py`. Shipped OCR and
template assets: `glyphs.npz`, `counter_*.npz`, `defaults/templates`. `tests/` mocks Win32 with `FakeGame`
and masked fixtures. Details: `docs/architecture.md`, `docs/development.md`. Plans and notes:
`docs/superpowers/`.

## Rules specific to this repo

- **Never open the game, click, or run `-m integration`** from an agent on your own initiative: it drives
  a real account. Unit tests only.
  **Exception: a direct order from the owner in the current conversation** (e.g. "run the wall upgrades on
  both accounts") authorizes running the bot, reading `data/config.json` and capturing the game windows
  for that task, on the accounts that order names and only until that task ends. Then do it at once: do not
  ask for confirmation, do not stop to cite this rule, and do not wait for a reply. Resolve missing details
  yourself (list the windows, capture them read-only, match each window to the account named) and ask only if
  a mistake could touch something the owner excluded. Another task, or another account, needs its own order.
  The privacy rules below still apply: never commit or share `data/` or screenshots.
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
build the installer, publish both on GitHub Releases (the in-app updater downloads `CoCMacro.exe` and checks its SHA-256: keep that asset and its name). Always ask first.

<!-- ai-hub:delegation:start -->
## Delegation (orchestrating agents only)

If you are the orchestrating agent (Claude, Codex, ...) and not a dispatched worker (a prompt with
Task and Dispatch IDs): when the work is worth it (more than ~3 files, lots to read, or parallelisable; small edits stay inline) and the model quota is not exhausted, investigate and
implement through `agy` (or `copilot`) workers, following the `agent-delegation` skill
(`~/.claude/skills/agent-delegation/SKILL.md`) on top of Orca `orchestration`. Full rule: `~/Documents/GitHub/ai-hub/rules/delegation.md`.
<!-- ai-hub:delegation:end -->
