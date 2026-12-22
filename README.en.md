# Clippy Desktop Pet

A desktop pet based on official assistant assets from **Office 2003 and Microsoft Bob**: water/exercise reminders, Pomodoro timer, global hotkey animations, and 10 official character skins. All animations are frame-by-frame reproductions of the originals with natural transitions.

> [简体中文](README.md) | English

## 🤖 Development Note

This project uses **DeepSeekV4-Flash-0731** for vibe coding.

## ✨ Features

### 🐱 Skins (10 official characters)

![Skin styles](docs/images/skins_preview.png)

- Assets from the official `agents/` directory of [clippyjs/clippy.js](https://github.com/clippyjs/clippy.js), 10 characters: **Clippy** (classic paperclip), Merlin (wizard), Genie (genie), Bonzi (gorilla), Peedy (parrot), Rover (dog), Links (cat), Rocky (rock star), F1 (race driver), Genius (prodigy)
- Right-click menu → "Skin": each skin shows a **thumbnail preview** (scaled by DPI, sharper on high-DPI screens), current skin checked
- **Skin-switch transition animation**: old skin plays "Goodbye" → new skin plays "Hello" → back to idle
- **Per-skin perform-action menus**: only actions that have real animations for that skin are shown (e.g. Rover has the smallest set, its menu shrinks automatically)
- Semantic mapping falls back automatically (e.g. Rover uses `Money` when `Save` is missing), so every skin can perform actions

### 💧 Reminders
- **Water reminder**: every 45 minutes by default (interval editable in settings), `Alert` animation + classic yellow bubble + chime
- **Exercise reminder**: every 60 minutes by default, `GetAttention` animation + bubble
- Right-click menu to **toggle**, **set the interval** (Clippy-style bubble dialog), and configure the **snooze duration** (1–180 min)
- **Quiet hours**: configurable start/end hour (across midnight, e.g. 22:00–08:00); reminders are silently deferred. Also supports a temporary pause for 30 min / 1 h / 2 h
- **Reminder history**: right-click "Reminder history" lists the last 6 reminders/update notices (last 30 kept across restarts)
- Silently skipped during fullscreen DND and deferred to the next cycle

### 🍅 Pomodoro
- 25 min work + 5 min break by default (configurable 1–180 min)
- Work plays `Thinking`, the last minute plays `Writing`, completion plays `Congratulate`, break plays `IdleSnooze` — each animation **plays once and returns to idle naturally** (no more infinite looping)

### ⌨ Global Hotkey Animations
- Press a hotkey and the pet plays the matching animation (**observe-only, never intercepts** — other apps still receive the key):
  | Hotkey | Action |
  |---|---|
  | Ctrl+S | Save |
  | Ctrl+P | Print |
  | Ctrl+F | Search |
  | Ctrl+Shift+M | Send mail |
  | Ctrl+Delete | Delete |
  | Ctrl+Shift+P | Processing |
- Toggle via right-click "⌨Global hotkey animations" (off by default); animations have a timeout guard so they never loop forever

### 🖥 Display Controls
- **Always on top** (default on)
- **Fullscreen DND**: auto-hides the pet and silences reminders when a true fullscreen app is detected (video/game/presentation), auto-restores on exit; **takes priority over always-on-top** — hides even when pinned, including Chrome F11 fullscreen
- **Launch at startup** (HKCU registry, user-level, no admin needed)
- **Resize**: 100% – 400%
- **Remember window position**: saved after dragging and restored at startup, clamped into the virtual desktop across monitors
- **High-DPI & multi-monitor**: per-monitor DPI awareness; bubbles always follow the monitor the pet is actually on; moving across monitors with different scaling or changing system scale recomputes sizes, frames and fonts automatically

### 🌐 Misc
- **Chinese/English menu toggle**
- **Alert sounds**: selectable built-in chimes, **volume (25%–100%)** and a **custom WAV** (right-click → Sound)
- Left-drag / double-click surprise / hover wave
- **Exit animation**: plays the current skin's "Goodbye" before quitting
- **Settings persistence**: all settings auto-saved to `settings.json` next to the exe/script (with a `.bak` backup, restored automatically if corrupt)
- **Bubble priorities**: OTA prompts and button-bearing reminders / Pomodoro completion are not clobbered by ordinary toasts; ordinary messages wait in a queue
- **Auto update**: right-click "Check for updates" / "Auto-check for updates", with 6/12/24 h interval and mirror prefix; the OTA bubble offers "Update now / Release page / Later"
- Natural idle animation: each idle pose shows for 2.5–4.5 s, then transitions gracefully through the closing frames

## 🚀 Run

### Option 1: Run the exe (recommended)
Build output is the single file `dist/ClippyPet-v0.2.18.exe` (onefile) — double-click to run. **No Python needed**; the single file runs directly.

### Option 2: Run from source
```bash
pip install pillow pyinstaller
python clippy_pet.py
```
Or double-click `run_clippy-pet.bat` (no console window; launches via Task Scheduler to avoid being killed by the terminal's cleanup).

## 📖 Usage

Right-click the pet to open the context menu, structured as shown:

![Context menu](docs/images/context_menu.png)

Water/exercise reminders (toggle + settings), Pomodoro (start/stop/settings), perform actions (filtered per skin), skin switcher, greet, about, always on top, fullscreen DND, launch at startup, global hotkey animations, language toggle, exit.

## 🛠 Build the exe

```bash
python -m PyInstaller --noconfirm --clean ClippyPet-v0.2.18.spec
```
- Output: `dist/ClippyPet-v0.2.18.exe` (onefile, bundles all skin assets)
- Generate icon: `python make_icon.py` (creates `clippy.ico` from Clippy's first frame)
- Settings and rotating error logs live in `%LOCALAPPDATA%\ClippyPet\`. On first launch, legacy settings beside the exe/source are migrated; the old file is retained.

## 📁 Project Layout

```
clippy-pet/
├── clippy_pet.py            # Main program (animation engine + reminders + Pomodoro + hotkeys + menus)
├── assets/
│   ├── <skin>/        # 10 skins: frames/*.png sprite frames + animations.json
│   └── dl/skins/<skin>/     # Original official assets (agent.js + map.png)
├── extract_skins.py         # Skin extraction script (rebuilds assets/<skin>/ from raw assets)
├── ClippyPet-v0.2.18.spec   # PyInstaller build config
├── make_icon.py             # exe icon generator
├── launch.py                # Background launcher (Task Scheduler based, survives terminal cleanup)
├── run_clippy-pet.bat       # No-console startup script (via Task Scheduler)
└── tests/
    ├── test_optimizations.py  # Desktop-free regression tests (unittest, 23 cases)
    ├── smoke_test.py          # Desktop smoke test (assets/animation FSM/reminders/Pomodoro)
    └── *_test.py              # Other Windows/Tk desktop tests (hotkey, dnd, skin switch, frozen, ...)
```

## ⚙️ Configuration

All settings are saved to `settings.json` **next to the program** automatically when changed via menus or reminder bubbles (next to the exe for packaged builds, next to the script for source runs; language, skin, zoom, pin, DND, hotkey toggle, notification sounds, reminder intervals, Pomodoro durations, etc.). You may also edit the file directly (quit the app first). Settings from older versions stored in `%LOCALAPPDATA%\ClippyPet\settings.json` are migrated automatically on first launch; logs still go to `clippy.log` in that directory.

## 📦 Asset Source

- Repository: [clippyjs/clippy.js](https://github.com/clippyjs/clippy.js) (MIT License)
- Assets: `agents/<name>/agent.js` (animation definitions) + `map.png` (sprite sheet)

## Performance and regression checks

Switch/exit animations take priority over ordinary actions. Failed skin loads restore the previous skin. Hotkeys are polled on the Tk thread every 15 ms only while enabled; very short presses or a busy UI can still be missed. The frame LRU uses at most 200 frames and a 64 MiB RGBA pixel budget (not a whole-process memory limit).

Fullscreen DND pauses animation decoding/rendering and dismisses bubbles while reminder/Pomodoro timers continue. Animation resumes on restore. Asset tools and the app use `assets/<skin>/`; releases bundle only the ten runtime `frames/` directories and animation JSON files, excluding originals, legacy copies and HD intermediates. Invalid settings fall back to defaults, saves use atomic replacement, and failures are logged to `clippy.log` in the user data directory.

Run deterministic tests without a desktop:

```bash
python -m unittest discover -s tests -v
```

Run the `*_test.py` Windows/Tk desktop scripts under `tests/` as separate processes (e.g. `python tests\smoke_test.py`).

## Dual packages & update notes

- **Dual packages**: `ClippyPet-v0.2.18-windows.zip` is the single-file onefile build (double-click to run; the OTA upgrade target); `ClippyPet-v0.2.18-windows-dir.zip` is the onedir build (no per-launch extraction, faster startup). **Recommended for daily use: the onedir build** — onefile extracts ~24 MB to a temp dir on every launch (2–4 s extra on slow disks), while onedir unpacks once and starts noticeably faster; downloaded skins also sit next to the exe. Pick onefile only when you truly need a single portable file.
- **Update mirror**: If GitHub is unreachable, set a mirror prefix in `settings.json`, e.g. `"update_mirror": "https://ghproxy.net"`; downloads fall back to the mirror automatically.
- **Community translation**: Drop `tr_zh.json` / `tr_en.json` next to the exe (or in the user data dir) to override built-in strings.
- **Signing notice**: Builds are unsigned by default; SmartScreen/Defender may warn on first run - choose "Run anyway" or allow-list it. Unrelated to file integrity. If the repository configures `WINDOWS_CERT_PFX` (base64 `.pfx`) and `WINDOWS_CERT_PASSWORD` secrets, the release workflow signs the builds with Authenticode automatically.
