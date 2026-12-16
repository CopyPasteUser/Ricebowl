# Windows 10 Wayland Rice (`win10`) — Spec & Handoff

## 1. Approved 1:1 Design Decisions
- **Theme:** Dark Mode default (`#101010` taskbar, `#1f1f1f` windows/start/settings, `#0078d7` accent; Light Mode toggleable).
- **Taskbar (40px bottom):**
  - Left: 4-tile RiceBowl Start button, compact search magnifier icon (wide search box toggleable), Task View button.
  - Center: 48px icon-only app buttons (short bottom accent bar = open/inactive, full-width accent bar + `#2d2d2d` = active; labels toggleable).
  - Right: System tray icons (Wi-Fi, Volume, Battery, Language, 2-line clock `HH:MM` + `DD.MM.YYYY`), Action Center icon, 6px Show Desktop sliver.
- **Start Menu (Sprint B):** 3-column Win10 layout (48px left rail with `~/.face` + folders + settings + power; middle All Apps + instant search; right 3-column 1x1/2x1 accent tile grid).
- **Search & Action Center (Sprint B/C):** Dedicated Win10 Search flyout above taskbar (`Super+S` / magnifier) and 360px right-edge Action Center (`Super+A`, notifications top, 4x2 quick actions + brightness bottom).
- **Settings (Sprint A):** Authentic Win10 home grid (search box + category tiles) -> detail pages with left Win10 sidebar + `<- Home` + Win10 toggles.
- **Window Chrome & Desktop (Sprint C):** Dark `#1f1f1f` / Light `#ffffff`, 1px border, 0px radius, red close hover `#e81123`, optional titlebar accent; left-aligned desktop icon grid + flat Win10 context menu.

## 2. Sprint Status
| Sprint | Scope | Status | Key Files |
| :--- | :--- | :--- | :--- |
| **Sprint A** | Handoff doc, 1:1 Win10 taskbar (`main.rs`), 1:1 Win10 Settings (`ten_settings.py`, `settings.py`, `cli.py`) | `DONE` | `components/riceplate-wayland/src/main.rs`, `macrice/de/ten_settings.py`, `macrice/de/settings.py`, `macrice/cli.py` |
| **Sprint B** | 3-column Start Menu & Search flyout | `DONE` | `components/riceplate-wayland/src/win10_start_menu.rs`, `components/riceplate-wayland/src/main.rs` |
| **Sprint C** | Win10 Settings home tile grid (`_win10_home`), 2-line taskbar clock (`HH:MM` + `DD.MM.YYYY`), status icons | `DONE` | `macrice/de/settings.py`, `macrice/de/ten_settings.py`, `components/riceplate-wayland/src/main.rs` |
| **Sprint D** | Win10 `win10_prefs.json`, Dark/Light CSS, `← Home` sidebar button, `titlebar_accent` | `DONE` | `macrice/de/ten_settings.py`, `macrice/de/settings.py`, `macrice/de/window_chrome.py` |
| **Sprint E** | Live `win10_prefs.json` wiring in Rust taskbar (`dark_mode`) & `session.py` (`titlebar_accent`) | `DONE` | `components/riceplate-wayland/src/win10_taskbar.rs`, `components/riceplate-wayland/src/main.rs`, `macrice/de/session.py` |
| **Sprint F** | Win10 Action Center 4×2 quick-action drawer (`Super+A`), icon-only taskbar mode, Bluetooth/Tray in taskbar | `DONE` | `components/riceplate-wayland/src/main.rs`, `examples/wayland/win10.json` |
| **Phase 1A** | Action Center 8 quick-action click handlers + real Bluetooth/ThemeMode states | `DONE` | `components/riceplate-wayland/src/main.rs` |
| **Phase 1B** | Clickable Win10 Start Menu tiles (`default_win10_tiles()` hit-testing + app launch) | `DONE` | `components/riceplate-wayland/src/main.rs` |
| **Phase 3D** | Lock screen: clock page with large time and date over the wallpaper, then (any key or click) the sign-in page with round picture, name, password box and softened wallpaper. Typing on the clock page already counts, Escape returns. The screen locks first; the wallpaper is decoded afterwards. PAM and fingerprint code unchanged. Smoke without password check or fingerprint reader: `scripts/smoke_win10_lock.sh`. | `DONE` | `components/riceplate-wayland/src/{win10_lock,lock_screen,raster}.rs`, `macrice/de/lock.py` |
| **Phase 1C** | Win10 Settings `← Home` button, live search box, 8 accent swatches | `DONE` | `macrice/de/settings.py`, `macrice/de/ten_settings.py` |
| **Phase 1D** | Action Center brightness slider + 8 accent color buttons in Settings | `DONE` | `components/riceplate-wayland/src/main.rs`, `macrice/de/settings.py` |
| **Phase 2A** | Dynamic Win10 accent color (`win10_prefs.json`) across taskbar, start tiles & Action Center | `DONE` | `components/riceplate-wayland/src/win10_taskbar.rs`, `components/riceplate-wayland/src/main.rs` |
| **Phase 2B** | Dynamic accent & Dark/Light live reload in Win10 Settings CSS & `window_chrome.py` | `DONE` | `macrice/de/ten_settings.py`, `macrice/de/settings.py`, `macrice/de/window_chrome.py` |
| **Phase 2C** | Show Desktop sliver click + Start Menu left rail (`Doc`/`Pic`/`Set`/`Pwr`) | `DONE` | `components/riceplate-wayland/src/main.rs` |
| **Phase 3A** | Win10 desktop context menu (`recipes.py`) + dynamic Lockscreen accent (`lock_screen.rs`) | `DONE` | `macrice/de/recipes.py`, `components/riceplate-wayland/src/lock_screen.rs` |
| **Phase 3B** | Flat `0px` Win10 `Alt+Tab`, Action Center taskbar icon (`notifications`), German context menu labels | `DONE` | `components/riceplate-wayland/src/meridian_windows.rs`, `examples/wayland/win10.json`, `macrice/de/ui_catalog.py` |
| **Phase 3C** | Flat `0px` Win10 Search flyout (`Super+S`) & Win10 Task View (`Super+Tab`) | `DONE` | `components/riceplate-wayland/src/meridian_spotlight.rs`, `components/riceplate-wayland/src/meridian_windows.rs` |
| **Fix 3C.1** | Shared `win10_prefs.json`: Settings values reach the Rust shell (missing keys use defaults), both writers keep each other's keys; `win10_action_center.rs` added to Git so a fresh clone builds | `DONE` | `components/riceplate-wayland/src/win10_taskbar.rs`, `components/riceplate-wayland/src/win10_action_center.rs`, `macrice/de/ten_settings.py`, `tests/test_win10_prefs.py` |
| **Phase 2D** | Taskbar search control (48px magnifier, 220px box with `search_bar_mode`, icon on screens up to 1024px) opening the `Super+S` flyout; `win10_prefs.json` changes redraw the taskbar live; Start button shows tiles only | `DONE` | `components/riceplate-wayland/src/win10_taskbar.rs`, `components/riceplate-wayland/src/main.rs`, `components/riceplate-wayland/src/recipe.rs`, `components/riceplate-wayland/src/luna_live_prefs.rs` |
| **Phase 2E** | Taskbar Task View button (same overview as `Super+Tab`); `pinned_apps` from `win10_prefs.json` shown first, a running app takes the place of its pin; window buttons are 48px icons, 160px with `taskbar_labels` | `DONE` | `components/riceplate-wayland/src/win10_taskbar.rs`, `components/riceplate-wayland/src/main.rs`, `components/riceplate-wayland/src/recipe.rs` |
| **Phase 2F** | Flat Win10 right-click menu on taskbar buttons (also the Menu key): Open, Pin/Unpin, Restore, Minimize, Maximize, Close, Close all windows; pins are saved atomically and a broken `win10_prefs.json` is never overwritten by the shell | `DONE` | `components/riceplate-wayland/src/task_menu.rs`, `components/riceplate-wayland/src/win10_taskbar.rs`, `components/riceplate-wayland/src/main.rs` |
| **Phase 2G** | Real three-column Start menu. Before this phase the three columns were never painted: `win10.json` has no menu palette, so the shared tab menu showed and invisible tile areas took clicks. Now an own 640x560 surface (shrinks with the screen) with rail, lettered app list, inline search, keyboard and AT-SPI access. Tiles come from `tiles` in `win10_prefs.json`; right-click or the Menu key on an app or tile offers pin, unpin, wide/medium and taskbar pin | `DONE` | `components/riceplate-wayland/src/win10_start_menu.rs`, `components/riceplate-wayland/src/main.rs`, `components/riceplate-wayland/src/task_menu.rs`, `scripts/smoke_win10_start.sh` |
| **Phase 4A** | Windows 10 Settings window: category home with live search, one sidebar per category, 23 pages, own pages for Background, Colors, Taskbar and Keyboard; the shell opens it with `de settings --win10` (it opened the XP Control Panel before). Restores the Meridian settings style and search that the first Windows 10 sprint had removed | `DONE` | `macrice/de/ten_settings.py`, `macrice/de/ten_settings_view.py`, `macrice/de/settings.py`, `scripts/smoke_win10_settings.sh` |
| **Phase 2H** | Menu of the empty taskbar (right-click, or the Menu key on Start, Search and Task View): search box and window labels with check marks, Show desktop, Task Manager when a system monitor is installed, Taskbar settings. Choices are saved to `win10_prefs.json` and apply at once. Smoke: `scripts/smoke_win10_taskbar.sh`. | `DONE` | `components/riceplate-wayland/src/{win10_taskbar,task_menu,main}.rs` |
| **Phase 2I** | Notification area: monochrome status icons with hover and tooltips, Action Center button, flat volume, network, battery and calendar flyouts flush to the taskbar, working Show desktop strip. Action Center tiles show and switch the real state (a tile without a backend is disabled) and the brightness slider sets the real backlight. Dark and light. Smoke with fixed devices: `scripts/smoke_win10_tray.sh`. | `DONE` | `components/riceplate-wayland/src/{win10_tray,win10_action_center,meridian_cards,meridian_notif_center,main}.rs`, `examples/wayland/win10.json` |
| **Phase 1B** | Window frames: thin one-pixel buttons (original XBM glyphs written into the private session folder), red close button under the pointer, valid themerc keys only, one theme for dark, light and accent title bars. Changes of dark mode, accent or accent title bars apply to open windows at once (`ricebowl de win10-chrome`). Also fixes a `NameError` that stopped a Win10 session from starting at login. labwc 0.7.x limits: buttons are 26px wide instead of 46px and there is no app icon in the title bar. Smoke: `scripts/smoke_win10_chrome.sh`. | `DONE` | `macrice/de/ten_chrome.py`, `macrice/de/{window_chrome,session,rust_supervisor}.py`, `components/riceplate-wayland/src/main.rs` |
| **Phase 2J** | Taskbar polish and RAM check: original rice-bowl Start mark in a 48 px button (instead of four squares, which came too close to the Windows logo), 24 px task icons, readable dark marks and labels on the light taskbar, painting that follows fractional scaling. The taskbar, Start and tray smokes also pass at 150 % (`HIDPI=1`). A complete private nested session uses **76 MB PSS** (limit 300 MB; without Mako and Xwayland, software rendering). | `DONE` | `win10_taskbar.rs`, `app_icons.rs`, `main.rs`, `scripts/win10_smoke_common.sh`, `scripts/smoke_win10_session.sh` |
| **Phase 2K** | Desktop: own flat icon set for shortcuts, folders and file types (`RiceBowl-Ten-Desktop`), no longer shared with XP Luna, and a second own set for Meridian (`RiceBowl-Meridian-Desktop`, also used for the Trash in the Dock). The bin shows whether it is full, icons have hover and selection frames, and the user folder is on the desktop. Flat menus with submenus for the empty desktop, shortcuts and files (View, Sort by, New, Display settings, Personalize; Empty Recycle Bin asks first), also by keyboard. Square Rename, Delete, Properties and Run dialogs; `Win+R` opens Run. New settings page Personalization > Desktop icons, applied live. Fixed: the Win key, `Win+D` and New Folder were blocked by a guard for XP Luna, and Sort by Size or Date sorted by name (Meridian too). A complete private nested session uses **83 MB PSS**. | `DONE` | `desktop_art.rs`, `ten_menu.rs`, `meridian_desktop.rs`, `main.rs`, `ten_settings_view.py`, `scripts/build_desktop_icons.py`, `scripts/smoke_win10_desktop.sh` |

## 3. Build, Test & Package Commands
- **Python tests:** `env -u LABWC_PID -u WAYLAND_DISPLAY -u DISPLAY python3 -m pytest -q tests/test_de_ui_catalog.py tests/test_recipe_v13_parity.py tests/test_de_recipes*.py tests/test_wayland_luna_desktop_root.py tests/test_meridian*.py`
- **Rust release:** `cd components/riceplate-wayland && cargo fmt && cargo test --release && cargo build --release`
- **CLI check:** `env -u LABWC_PID -u WAYLAND_DISPLAY -u DISPLAY ./target/release/riceplate-native --print-layout win10 1920 1080 2`
- **Packages (`umask 022`):** `bash scripts/build_wayland_core_deb.sh`, `build_riceplate_native_deb.sh`, `build_wayland_session_deb.sh`, `build_wayland_desktop_deb.sh`, `verify_wayland_package_set.sh`, `sudo dpkg -i ...`

## 4. 100% Roadmap — all phases built
Checked against the code after Phase 2K. No roadmap phase is open. What tests in
a private session cannot show, the owner still has to check on the laptop:

1. Log out and in to the Windows 10 session on the real screen.
2. Unlock the new lock screen with the password and with the fingerprint.
3. RAM of that real session, with Mako and Xwayland running.

Known limits:

- labwc 0.7.x draws window buttons 26 px wide (Windows: 46) and no application
  icon in the title bar.
- Lock surfaces do not set the output buffer scale, so they are less sharp on
  scaled screens.
