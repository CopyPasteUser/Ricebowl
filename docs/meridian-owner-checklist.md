# Meridian owner checklist (Sprint 2)

What the owner checks on the real device after installing the new packages. Each package gets
a block when it is finished. "Proven" means seen in a disposable headless labwc session with
a script in `scripts/`; real-hardware checks stay open until the owner confirms them.

## S1 Bugs that break daily use

| # | What to try | Expected | Proven headless |
|---|---|---|---|
| S1.1 | Open a top-bar menu (RiceBowl logo, app name, File, Window). Click into a window. Reopen, press Esc. Open one, move over another title. | Outside click closes the menu (the click does not reach the window below). Esc closes. Hover or click on another title switches the menu. | `scripts/smoke_meridian_menubar_menu.sh` |
| S1.2 | Press Super+Left / Super+Right. | Window snaps, no Spotlight. Spotlight is Super+Space. If your saved shortcut was bare Super, it is replaced by Super+Space. | `tests/test_meridian_window_chrome.py` |
| S1.3 | Press Super+Enter. | Focused window maximizes (not real fullscreen). | keybind test |
| S1.4 | Maximize any window. | It ends at the screen bottom; the Dock floats over it. | `meridian_dock::dock_never_reserves_screen_space` |
| S1.5 | Turn on Dock auto-hide, move the pointer to the bottom edge, then away. | Dock appears after the pointer rests at the edge and hides again. | `scripts/smoke_meridian_dock_autohide.sh` |
| S1.6 | Click Screenshot in Launchpad/Spotlight/Dock; press Super+Shift+3 and Super+Shift+4. | A PNG appears in `~/Pictures/Screenshots` with a notification. Without grim you get an error notification. | `ricebowl de screenshot` and Dock tile launch checked headless |
| S1.7 | (diagnosed, not changed) | Needs your OK: start the keyring inside the RiceBowl session only. | n/a |
| S1.8 | (diagnosed, not changed) | Needs your OK: NetworkManager `wifi.powersave=2` for the Intel 8265. | n/a |

Decided by owner: `Control_R` → Control Center stays unchanged. Known limitation: on labwc 0.7.1
it fires on press, so any Control_R combination also triggers it.

Local CI `3ae7c2b56d7f`: 100 PASS, 2 FAIL, 4 BLOCKED (Docker, not faked), complete=false.
The 2 FAILs (`sg1-interaction`, `creator-handoff-render`) also fail on pre-Sprint-2 `a08570b3`: pre-existing, open.
