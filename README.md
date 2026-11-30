# SOULKILLER

<p align="center">
  <img src="assets/social_preview.png" alt="SOULKILLER // Kiroshi Holo-Call HUD & Lossless Deck" width="100%">
</p>

<p align="center">
  <a href="https://github.com/antrikshidk/SOULKILLER/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/antrikshidk/SOULKILLER/actions/workflows/ci.yml/badge.svg"></a>
  <a href="https://github.com/antrikshidk/SOULKILLER/releases/tag/v1.0.0"><img alt="Release" src="https://img.shields.io/github/v/release/antrikshidk/SOULKILLER?color=ff2a4b&label=release"></a>
  <a href="LICENSE"><img alt="License: AGPL-3.0" src="https://img.shields.io/github/license/antrikshidk/SOULKILLER?color=00f0ff"></a>
</p>

> **Unofficial, fan-made Cyberpunk 2077-inspired local lossless music player, native Windows desktop deck, and Kiroshi Holo-Call HUD overlay.**

SOULKILLER wraps a local FastAPI music server and Vue 3 netrunner interface inside a standalone Windows 10/11 desktop host (`pywebview` + Edge WebView2) paired with a native `PySide6` translucent always-on-top mini-player HUD (`SOULKILLER // HOLO-CALL`).

<p align="center">
  <img src="assets/preview_hud.png" alt="SOULKILLER Kiroshi Holo-Call HUD — 0% Transparent Glass & 50% Ghost Mode" width="100%">
</p>

<p align="center">
  <img src="assets/preview_deck.png" alt="SOULKILLER Main Desktop Deck Interface" width="100%">
</p>

---

## Key Features

- **Native Windows Desktop Deck (`desktop_app.py`)**
  - Runs the local FastAPI/Uvicorn backend (`127.0.0.1`) inside a background thread—no browser tab clutter.
  - System tray integration (`pystray`) with **Show Main Window**, **Toggle Holo-Call HUD**, **Play / Pause**, and **Quit**.
  - Closing the main window minimizes smoothly to the system tray while keeping playback running.

- **Per-Pixel Translucent `PySide6` Holo-Call HUD (`hud_overlay.py`)**
  - True per-pixel desktop transparency (`Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool` + `Qt.WA_TranslucentBackground`) with zero opaque backing box.
  - **Adjustable Glass Backing (`0% / 25% / 50% / 75% / 90%`)**—changes only the glass card tint while keeping cover art, Kiroshi crimson/cyan corner brackets, typography, and controls razor sharp.
  - **Ghost Mode + Global Hotkeys**: Click-through overlay toggle via the system tray or global `Alt+Shift+G` (plus `Alt+P` / HUD button toggle), with a neon Ghost Mode indicator badge on hover/active.
  - **60 FPS Frameless Dragging & Interactive Scrubbing**: Drag anywhere on the HUD background, seek directly along the track progress bar, toggle Repeat (`off` / `all` / `one`), Like tracks, and jump back to the main player (`Back to Player`).

- **Netrunner Audio Deck & FX**
  - Web Audio reactive frequency waveform, synced lyrics/karaoke view, equalizer, loudness normalization, and Relic glitch visual accents.
  - Local FLAC / MP3 / M4A / OGG / Opus playback, metadata tagging (`mutagen`), library discovery, watchlists, and optional `slskd` / YouTube Music / SoundCloud plugin configuration.

---

## 1-Click Windows Installation (Recommended)

1. Download or clone this repository.
2. Double-click **`Install_SOULKILLER.bat`** in the project root.
3. In the **SOULKILLER Setup Wizard**:
   - Choose your **Install Directory** (defaults to `%LOCALAPPDATA%\SOULKILLER`).
   - Choose your **Local Music Library Folder** (defaults to `%USERPROFILE%\Music`).
   - Click **INSTALL** — the wizard automatically checks/installs Python 3.10+ (and Node.js LTS via `winget` if building the web bundle), creates `.venv`, installs dependencies, generates `.env` and `config.json`, builds `frontend/dist` if needed, and creates Desktop + Start Menu shortcuts with the Relic icon.
4. Launch **SOULKILLER** from your Desktop or Start Menu shortcut (or `Start_SOULKILLER.bat`).

*(Optional)* If you have **Inno Setup 6** installed, you can also compile a standalone redistributable installer from `installer/soulkiller_setup.iss` (`SOULKILLER_Setup.exe`).

---

## Manual / Developer Setup

### Prerequisites
- Windows 10 / 11 with Microsoft Edge WebView2 Runtime (built into modern Windows)
- Python 3.10+
- Node.js 18+ (for building or developing `frontend/`)

### Setup & Run

```powershell
# 1. Create and activate virtual environment
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# 2. Install Python dependencies
pip install -r requirements.txt

# 3. Copy environment and config templates
Copy-Item .env.example .env
Copy-Item config.example.json config.json
# Edit .env / config.json to set DOWNLOAD_DIR to your music folder

# 4. Build frontend web bundle
Push-Location frontend
npm install
npm run build
Pop-Location

# 5. Launch SOULKILLER desktop host
.\Start_SOULKILLER.bat
```

### Running Tests

```powershell
# Frontend unit & component tests (Vitest)
Push-Location frontend
npm test
Pop-Location
```

---

## Configuration

Copy `.env.example` to `.env` (and optionally `config.example.json` to `config.json`) before running manually. Both files are gitignored so personal paths, cookies, and API keys stay strictly local:

- `DOWNLOAD_DIR` — Path to your local music library (defaults to `%USERPROFILE%\Music`).
- `DATABASE_DIR` — Local SQLite database directory (defaults to `./data`).
- `SLSKD_URL` / `SLSKD_API_KEY` — Optional local `slskd` instance settings.
- `YTMUSIC_COOKIES_FILE` / `SOUNDCLOUD_COOKIES_FILE` — Optional local cookie files stored under `./data/`.

---

## License & Disclaimer

- Built on top of [Downtify](https://github.com/henriquesebastiao/downtify) and licensed under **[AGPL-3.0](LICENSE)**.
- Cyberpunk 2077, Arasaka, Kiroshi, Relic, and Soulkiller visual inspiration are fan-made tributes and are not affiliated with CD PROJEKT RED.
- Intended strictly for **personal and educational use** with music you legally own or are authorized to access. Users are solely responsible for complying with applicable copyright laws and third-party service terms.
