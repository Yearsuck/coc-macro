# CoC Macro

Windows desktop automation app for Clash of Clans running in **Google Play Games for PC**. The tool operates quietly in the background using Win32 window capture and input message posting, allowing you to use your computer normally while the bot manages attacks, troop deployments, and village upgrades.

> **Research project. Do not use it to farm.**
> This is a personal challenge and a study of screen reading and input automation. It must not be used to farm for real, or for any long period.
> Supercell's Terms of Service forbid automating the game with macros or bots, and accounts that do it can be banned. If you run it at all, the risk is entirely yours.
>
> **Proyecto de investigación. No lo uses para farmear.**
> Es un reto personal y un estudio sobre lectura de pantalla y automatización. No debe usarse para farmear de verdad ni durante un tiempo largo.
> Las normas de Supercell prohíben automatizar el juego con macros o bots y la cuenta puede acabar baneada. Si lo ejecutas, es bajo tu entera responsabilidad.

## Features

- **Multi-Account Tabs**: Run up to 4 accounts concurrently in separate tabs, each driving its own game window with independent settings.
- **Automated Farming Loop**: Clicks `Batalla` (Battle) → `Buscar batalla` (Find a Match) → `Atacar` (Attack), reads enemy gold and elixir, and skips with `Siguiente` (Next) until targets meet your minimums.
- **Automatic Deployment** (default, `Automático`): reads your troop bar and deploys whatever army is loaded with the in-game keyboard shortcuts, just outside the red zone line, then casts the spells. No recording needed.
- **Recorded Deployments**: or record your own deployment and replay it (clicks, drags, mouse-wheel turns and pauses).
- **Smart Surrender**: Surrenders when battle destruction reaches a target damage percentage or when the countdown clock drops below a set cutoff.
- **Village** (`¿Dónde ataca?`): main village, Builder Base, or both (main first; when nothing is left to do there, the Builder Base until its gold is full).
- **Between attacks** (`Entre ataques`):
  - `Solo atacar` (attack only).
  - `Mejorar muros` (walls): attacks until gold or elixir is full, then upgrades walls, keeping one builder for them.
  - `Mejorar lo más barato` / `lo más caro` / `héroes`: attacks until a storage is full, then starts that upgrade, or any other one if none of that kind can start. With nothing to start it looks again every 5 minutes.
- **Storage Protection**: Optionally pauses attacks when gold and elixir storages are completely full (`Parar cuando los depósitos estén llenos`).
- **Resilience**: Presses system dialogs (inactivity, server errors: `VOLVER A CARGAR` / Reload), dismisses star bonus or gem dialog popups, and gets back to the village and carries on after a step times out.
- **Background Execution**: Works with the game window behind other applications without requiring window focus.
- **In-App Updater**: Checks the project's GitHub Releases page for new versions, verifies SHA-256 hashes, and safely updates the executable.
- **Global Hotkeys**: `F8` stops all running accounts immediately; `F9` ends an active deployment recording.

## Requirements

- Windows 10 or 11 (64-bit)
- Python >= 3.12 (if running from source)
- Google Play Games for PC running Clash of Clans

## Quick Start

1. Download `CoCMacro-Setup.exe` from the project's GitHub Releases page and run it: it installs the app for your user, with Start menu and desktop shortcuts (no administrator rights). `CoCMacro.exe` is the same app without installing. Or run from source with `python -m cocmacro`; the old window is available with `--tk`.
2. Open Clash of Clans in Google Play Games for PC. Keep the window restored (not minimized).
3. Select your game window under `Cambiar ventana` (Change window).
4. **Calibration**: Shipped templates support standard 16:9 Spanish game windows out of the box. For other languages or window shapes, click `Volver a calibrar` (Calibrate again) and follow the on-screen prompts.
5. **Deployment**: leave `Automático`, or click `Grabar otro` (record another), deploy your army in-game and press `F9`.
6. Set loot minimums and surrender conditions, then click `Empezar` (Start). Test your settings first with `Solo simular` (Simulate only).

Settings, calibration templates, and recordings are stored in a `data/` folder next to the program (to keep the ones of a copy you already use, choose its folder in the installer). They contain screen crops from your personal game session: **never share this folder**.

## How It Works

- **Capture**: Captures the game window in the background via Win32 `PrintWindow` without bringing it to the front.
- **OCR**: Segments near-white pixel clusters and matches digits against pre-learned glyph templates (`glyphs.npz`) to read loot, damage %, and the battle timer.
- **Decisions**: Evaluates loot readings to decide attack versus skip, and monitors combat damage and clock time against surrender thresholds.
- **Input**: Dispatches clicks, drags, and mouse-wheel events via Win32 `PostMessage` directly to the window client area.

## Development

Set up a virtual environment and install dependencies:

```bash
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
```

Run unit tests:

```bash
python -m pytest
```

Run integration tests (requires an open game window):

```bash
python -m pytest -m integration
```

Build the standalone executable:

```powershell
python -m pip install -r requirements.txt -r requirements-build.txt
powershell -File scripts\build_exe.ps1
```

Test fixtures are masked screen captures; see [tests/fixtures/README.md](tests/fixtures/README.md).

## Documentation

- [User Guide](docs/user-guide.md): Comprehensive setup, multi-account tabs, modes, calibration, and troubleshooting.
- [Architecture](docs/architecture.md): System architecture, vision pipeline, and background input model.
- [Development](docs/development.md): Development setup, testing guidelines, and release builds.
- [Superpowers Specs](docs/superpowers/): Feature specifications and implementation notes.
