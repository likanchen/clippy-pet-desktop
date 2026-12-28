# Clippy Desktop Pet

A desktop pet based on official assistant assets from **Office 2003 and Microsoft Bob**: water/exercise/eye-rest reminders, scheduled reminders, a to-do list, Pomodoro timer, global hotkey animations and custom action hotkeys, 10 official character skins, and three bubble themes. All animations are frame-by-frame reproductions of the originals with natural transitions.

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
- **Scheduled reminders**: right-click "Schedules" to add daily / weekday / weekend reminders (`HH:MM` + text, up to 20), toggle each one, remove or clear all; fires `Alert` with a desktop bubble
- **Health mode**: one click enables "water 45 min + exercise 60 min + eye rest 20 min"; eye rest follows the 20-20-20 rule (20 min by default; 20/30/45/60 min options) with snooze
- **To-do list**: add to-dos (up to 50), complete / reopen / clear completed / view; plays a happy animation when everything is done
- Silently skipped during fullscreen DND and deferred to the next cycle
- After lock/sleep resume, reminders are rescheduled, Pomodoro remaining time is corrected and DPI/window position refreshed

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

### 🎯 Custom Action Hotkeys
- Right-click "Window → Action hotkeys" to enable global action hotkeys and bind 8 actions:
  Pomodoro toggle, sound toggle, fullscreen DND toggle, screenshot (Win+PrintScreen), lock screen,
  open URL, open app/file, run local script (`.bat` / `.cmd` / `.ps1`)
- The settings bubble lists every action with its current hotkey ("Not set" when empty); the three
  target actions also show the current target and a "Set target" button (validate + return to the
  bubble automatically), plus a "Clear hotkeys" button and an inline usage hint
- Combos require at least one modifier; conflicts with animation hotkeys are reported inside the bubble;
  missing/invalid targets never run; script targets show an extra confirmation warning
- See [docs/action-hotkeys.md](docs/action-hotkeys.md) (Chinese)

![Action hotkey settings](docs/images/action_hotkeys.png)

### 🖥 Display Controls
- **Always on top** (default on)
- **Fullscreen DND**: auto-hides the pet and silences reminders when a true fullscreen app is detected (video/game/presentation), auto-restores on exit; **takes priority over always-on-top** — hides even when pinned, including Chrome F11 fullscreen
- **Launch at startup** (HKCU registry, user-level, no admin needed)
- **Resize**: 100% – 400%
- **Remember window position**: saved after dragging and restored at startup, clamped into the virtual desktop across monitors
- **High-DPI & multi-monitor**: per-monitor DPI awareness; bubbles always follow the monitor the pet is actually on; moving across monitors with different scaling or changing system scale recomputes sizes, frames and fonts automatically
- **Bubble themes**: Appearance → Bubble theme: classic cream / dark / light, applied to message, settings, input, hotkey bubbles and the context menu
- **System tray**: **left-click** the tray icon toggles show/hide (label switches between "Hide Clippy" and "Show Clippy"); the **right-click** menu starts with a checked "Click-through mode (quick)" switch, then embeds the complete right-click menu (reminders / pause / schedules / health mode / to-dos / Pomodoro / appearance / window / settings, etc.). While hidden, pure state switches (always on top, DND, pause reminders, health mode, water/exercise/eye, sound, update interval, etc.) stay hidden; actions needing UI or animation (settings, greet, history, skin switch, settings dialogs, etc.) show the pet first, and Exit stays silent. The tray menu is rebuilt only when state or menu structure changes; the tooltip reflects DND / paused / click-through / hidden state
- **Settings hub & keyboard**: the bubble settings hub now includes health mode / eye-rest switches and action-hotkey settings; the bubble menu supports `Tab` / `↑` `↓` to select, `Enter` / `Space` to activate, and `Esc` to close (with a highlight box); input boxes, hotkey dialogs and settings dialogs support `Enter` to confirm / `Esc` to cancel
- **Animation pauses while hidden in tray**: no per-frame decoding/rendering while hidden; resumes automatically from tray or after wake

### 🌐 Misc
- **Chinese/English menu toggle**
- **Alert sounds**: selectable built-in chimes, **volume (25%–100%)** and a **custom WAV** (right-click → Sound)
- Left-drag / double-click surprise / hover wave
- **Exit animation**: plays the current skin's "Goodbye" before quitting
- **Settings persistence**: all settings auto-saved to `settings.json` next to the exe/script (with a `.bak` backup, restored automatically if corrupt)
- **Bubble priorities**: OTA prompts and button-bearing reminders / Pomodoro completion are not clobbered by ordinary toasts; ordinary messages wait in a queue
- **Auto update**: right-click "Check for updates" / "Auto-check for updates", with 6/12/24 h interval and mirror prefix; the OTA bubble offers "Update now / Release page / Later"
- **Update checks**: GitHub API supports ETag / `If-None-Match` (304 reuses cache); an API mirror is tried when direct access fails; stale cache is never served
- **Skin download verification**: prefers the Release asset SHA256 digest, falls back to `SHA256SUMS.txt`; fails closed if neither is available; hash mismatch removes the file and retries once
- **Automatic updates for onedir too**: downloads `-windows-dir.zip` → verifies → extracts → helper waits for the old process, backs up and replaces `_internal`/exe in place → verifies the new process starts; failure rolls back to the old version and writes a failure marker, success cleans up the old build
- **Export diagnostics**: Settings → "Export diagnostics…" produces a zip (version/platform/paths + redacted settings + rotated logs); custom sound keeps only its filename, mirror URL credentials stripped, reminder history excluded
- **Log rotation**: diagnostic log rotates to `.1` after 1 MiB
- Natural idle animation: each idle pose shows for 2.5–4.5 s, then transitions gracefully through the closing frames
- **Phrase packs**: drop `phrases_zh.json` / `phrases_en.json` next to the exe or in the user data dir to override greeting/water/exercise/eye-rest phrases; right-click "Reload phrase packs" applies instantly. See [docs/phrases.md](docs/phrases.md) (Chinese)

## 🚀 Run

### Option 1: Installer (recommended)
Run `ClippyPet-v0.2.25-setup.exe` (Inno Setup; per-user install into
`%LOCALAPPDATA%\Programs\ClippyPet`, no admin required): creates Start Menu shortcuts and
optional desktop shortcut / launch-at-startup; uninstall from Settings → Apps or the Start Menu.
The installed build uses the onedir layout: faster startup and automatic OTA updates.
Winget manifests are generated and locally validated — see
[packaging/winget/README.md](packaging/winget/README.md); once submitted to the winget
community repo, `winget install likanchen.ClippyPet` will work.

### Option 2: Portable builds
- `ClippyPet-v0.2.25.exe` (onefile): double-click to run, **no Python needed**
- `ClippyPet-v0.2.25-windows-dir.zip` (onedir): unzip and run; faster startup, in-place OTA updates

### Option 3: Run from source
Requires **Python 3.11+** (the minimum Python version for Pillow 13.0.0):
```bash
python -m pip install -r requirements.txt
python clippy_pet.py
```
Or double-click `run_clippy-pet.bat` (no console window; launches via Task Scheduler to avoid being killed by the terminal's cleanup).

## 📖 Usage

Right-click the pet to open the context menu, structured as shown:

![Context menu](docs/images/context_menu.png)

Top-level menu order: Reminders, Pause reminders, Schedules, Health mode, To-do list, Pomodoro, Appearance, Window, then Settings, Greet, Reminder history, Reload phrase packs, About, Language, Exit.
- **Reminders**: snooze, quiet hours, second quiet period
- **Pause reminders**: pause 30 min / 1 h / 2 h, resume reminders
- **Health mode**: one-click enable/disable; water reminder/settings, exercise reminder/settings, eye-rest reminder/interval
- **Schedules / To-do list**: their own action submenus (add, toggle, remove, complete/view, etc.)
- **Pomodoro**: start / stop / settings
- **Appearance**: perform actions (filtered per skin), size, skin, bubble theme, reset window position
- **Window**: always on top, click-through, fullscreen DND, launch at startup, global hotkey animation + settings, action hotkeys, sound + volume, auto-check/check now/mirror/update interval
- **Tray menu**: starts with "Hide/Show Clippy" (left-click default) and the checked "Click-through mode (quick)" switch, followed by the complete right-click menu above (including "Check for updates" and "Exit"); shares the same declarative menu tree as the right-click menu, so submenus and check/radio states stay in sync
- **Settings**: reminder and Pomodoro settings, hotkeys, mirror, check updates, reset position, **Export diagnostics…**
- Others: greet, reminder history, reload phrase packs, about, language toggle, exit

## 🛠 Build the exe

```bash
python -m PyInstaller --noconfirm --clean ClippyPet-v0.2.25.spec
python -m PyInstaller --noconfirm --clean --distpath dist-dir ClippyPet-v0.2.25-dir.spec
python make_installer.py --require      # requires Inno Setup 6 (ISCC.exe)
python make_winget_manifest.py          # generate + locally validate winget manifests
```
- Outputs: `dist/ClippyPet-v0.2.25.exe` (onefile), `dist-dir/ClippyPet-v0.2.25/` (onedir),
  `dist/ClippyPet-v0.2.25-setup.exe` (~47 MB installer)
- Generate icon: `python make_icon.py` (creates `clippy.ico` from Clippy's first frame)
- Settings and rotating error logs live in `%LOCALAPPDATA%\ClippyPet\`. On first launch, legacy settings beside the exe/source are migrated; the old file is retained.
- Quality gates: `ruff check .` (E9/F/B, runtime/build scripts + tests), `mypy` on 12 pure-logic/script modules (`clippy_settings`, `clippy_ota`, `clippy_sound`, `clippy_update_helper`, `clippy_session`, `clippy_win`, `make_*`, `make_release_notes`, `bump_version`; Tk app modules will be added incrementally), branch-coverage gate ≥ 40%, real tray regression `tests/tray_smoke.py`, and a **Python 3.11 + 3.13** test matrix; Dependabot checks pip and Actions weekly.
- Release automation: CI and Release share `test-suite.yml`; Release extracts notes from `CHANGELOG.md`, builds and validates winget manifests then commits them to main via a bot, pins Actions to commit SHAs, and attaches best-effort build provenance. Local version bumps use `bump_version.py --version X.Y.Z` (reused by `make_release.py`).

## 📁 Project Layout

```
clippy-pet/
├── clippy_pet.py            # Main program (window/animation engine + hotkeys/OTA/appearance)
├── clippy_tray.py           # System tray (icon/badge, menu refresh, show/hide, click-through, action pump)
├── clippy_ui_settings.py    # Settings hub bubble menu and secondary settings entry points (health/eye/action hotkeys)
├── clippy_reminders.py      # Reminders/Pomodoro/health mode/eye rest/schedules/to-dos (mixin)
├── clippy_actions.py        # Custom action hotkeys (target validation/config/execution)
├── clippy_menu.py           # Shared declarative menu model (Tk right-click menu + pystray tray menu)
├── clippy_session.py        # Lock/sleep/wake listener (dedicated thread)
├── clippy_settings.py       # Settings validation, migration, atomic write/backup
├── clippy_ota.py            # Update checks (ETag/mirror/version compare/digest parsing)
├── clippy_update_helper.py  # onefile/onedir OTA helper script generators
├── clippy_sound.py          # Notification sound synthesis
├── clippy_bubble.py         # Bubble/menu/input/hotkey/settings UI and themed rendering
├── packaging/clippy_pet.iss # Inno Setup installer script
├── make_installer.py        # Installer build
├── make_winget_manifest.py  # Winget manifest generation/validation
├── make_release_notes.py    # Extract current-version release notes from CHANGELOG
├── bump_version.py          # Single-source version bump (APP_VERSION/spec/README/tests/iss)
├── assets/
│   ├── <skin>/        # 10 skins: frames/*.png sprite frames + animations.json
│   └── dl/skins/<skin>/     # Original official assets (agent.js + map.png)
├── extract_skins.py         # Skin extraction script (rebuilds assets/<skin>/ from raw assets)
├── ClippyPet-v0.2.25.spec   # PyInstaller build config
├── ClippyPet-v0.2.25-dir.spec  # onedir build config
├── make_icon.py             # exe icon generator
├── launch.py                # Background launcher (Task Scheduler based, survives terminal cleanup)
├── run_clippy-pet.bat       # No-console startup script (via Task Scheduler)
├── docs/                    # Screenshots, action-hotkey/phrase docs, phrase pack examples
├── packaging/winget/        # Winget manifests and submission notes
└── tests/
    ├── test_*.py              # Desktop-free regression tests (unittest, 210 cases)
    ├── smoke_test.py          # Desktop smoke test (assets/animation FSM/reminders/Pomodoro)
    ├── visual_regression.py   # 1x–2x + three themes visual regression (26 baselines, incl. action hotkeys)
    ├── ota_e2e.py             # Real-exe OTA end-to-end (onefile success/rollback + onedir)
    ├── new_features_ui.py     # New-feature real Tk regression (session/schedules/health/todos/action hotkeys/theme/phrases/settings-hub keyboard/diagnostics)
    ├── tray_smoke.py          # Real pystray tray regression (create/rebuild/checked sync/hidden action rules)
    └── *_test.py              # Other Windows/Tk desktop tests (hotkey, dnd, skin switch, frozen, ...)
```

## ⚙️ Configuration

All settings are saved to `settings.json` **next to the program** automatically when changed via menus or reminder bubbles (next to the exe for packaged builds, next to the script for source runs, `%LOCALAPPDATA%\Programs\ClippyPet` for the installer). Fields include language, skin, zoom, pin, DND, hotkey/action-hotkey config, sounds, reminder intervals, eye-rest interval, Pomodoro durations, bubble theme, schedules and to-dos; values are validated by type/range before saving. You may also edit the file directly (quit the app first). Settings from older versions stored in `%LOCALAPPDATA%\ClippyPet\settings.json` are migrated automatically on first launch; logs go to `clippy.log` and `pet_diag.log` in that directory (rotated after 1 MiB).

## 📦 Asset Source

- Repository: [clippyjs/clippy.js](https://github.com/clippyjs/clippy.js) (MIT License)
- Assets: `agents/<name>/agent.js` (animation definitions) + `map.png` (sprite sheet)

## Performance and regression checks

Switch/exit animations take priority over ordinary actions. Failed skin loads restore the previous skin. Hotkeys are polled on the Tk thread every 15 ms only while enabled; very short presses or a busy UI can still be missed. The frame LRU uses at most 200 frames and a 64 MiB RGBA pixel budget (not a whole-process memory limit).

Fullscreen DND pauses animation decoding/rendering and dismisses bubbles while reminder/Pomodoro timers continue. Animation resumes on restore. Asset tools and the app use `assets/<skin>/`; releases bundle only the ten runtime `frames/` directories and animation JSON files, excluding originals, legacy copies and HD intermediates. Invalid settings fall back to defaults, saves use atomic replacement, and failures are logged to `clippy.log` in the user data directory.

While hidden in the tray, `_step` returns immediately without per-frame decoding/rendering; it resumes on unhide, wake, or unlock. Lock/sleep time does not count toward Pomodoro work: on resume `pomo_end_ts` is shifted by the elapsed suspension, reminders are rescheduled, and DPI/position are refreshed. Update checks use an ETag cache with an API mirror; failed checks never serve stale cache; skin downloads enforce SHA256 (fail closed if unavailable). Schedules and to-dos are capped at 20 / 50; settings validation filters invalid times, duplicate/out-of-range weekdays and corrupt entries.

Run deterministic tests without a desktop:

```bash
python -m unittest discover -s tests -v
python -m ruff check .
python -m mypy
python -m coverage run -m unittest discover -s tests
python -m coverage report -m
```

Run the `*_test.py` Windows/Tk desktop scripts under `tests/` as separate processes (e.g. `python tests\smoke_test.py`).

Real-window / packaged regressions (desktop session required):

```bash
python -X utf8 tests\smoke_test.py
python -X utf8 tests\tray_smoke.py         # real pystray tray (create/rebuild/check sync/hidden rules)
python -X utf8 tests\run_legacy_ui.py       # 13 Tk regression scripts (incl. new feature probe)
python -X utf8 tests\visual_regression.py   # 26 baselines at 1x/1.25x/1.5x/2x + themes
python -X utf8 tests\ota_e2e.py             # needs built dist/ClippyPet-vX.exe (and onedir)
```

## Dual packages & update notes

- **Dual packages**: `ClippyPet-v0.2.25-windows.zip` is the single-file onefile build (double-click to run; supports versioned-exe OTA); `ClippyPet-v0.2.25-windows-dir.zip` is the onedir build (no per-launch extraction, faster startup; supports in-place OTA). **Recommended for daily use: the onedir build or the installer** — onefile extracts ~24 MB to a temp dir on every launch (2–4 s extra on slow disks), while onedir unpacks once and starts noticeably faster; downloaded skins also sit next to the exe. Pick onefile only when you truly need a single portable file.
- **Installer**: `ClippyPet-v0.2.25-setup.exe` (Inno Setup) installs the same content to `%LOCALAPPDATA%\Programs\ClippyPet`, per-user with optional launch-at-startup; uninstall removes Start Menu/desktop shortcuts and the startup entry. Silent install/uninstall tested locally.
- **Automatic updates for both packages**: onefile downloads and replaces a versioned exe; onedir downloads `-windows-dir.zip`, verifies it, replaces `_internal` in place, and rolls back on failure with `update_failed.txt`; old exe / staging dirs are cleaned after success.
- **Update mirror**: If GitHub is unreachable, set a mirror prefix in `settings.json`, e.g. `"update_mirror": "https://ghproxy.net"`; update checks fall back to `<mirror>/<api-url>` and downloads / `SHA256SUMS` retry via the mirror automatically.
- **Community translation**: Drop `tr_zh.json` / `tr_en.json` next to the exe (or in the user data dir) to override built-in strings; `phrases_zh.json` / `phrases_en.json` override phrase lists (see [docs/phrases.md](docs/phrases.md), Chinese).
- **winget**: manifests live in `packaging/winget/` and pass local `winget validate`; submission to the upstream repo requires a PR from your own fork per [packaging/winget/README.md](packaging/winget/README.md) (not auto-submitted).
- **Signing notice**: Builds are unsigned by default; SmartScreen/Defender may warn on first run - choose "Run anyway" or allow-list it. Unrelated to file integrity. If the repository configures `WINDOWS_CERT_PFX` (base64 `.pfx`) and `WINDOWS_CERT_PASSWORD` secrets, the release workflow signs the builds with Authenticode automatically.
