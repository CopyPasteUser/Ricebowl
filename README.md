<div align="center">

<img src="assets/ricebowl-symbolic.svg" alt="RiceBowl logo" width="76">

# RiceBowl

**A light Wayland desktop that can look and behave like the OS you miss.**

One shell on top of [labwc](https://github.com/labwc/labwc). Each *rice* brings its own
taskbar or dock, Start menu, dialogs, cursors, wallpapers and settings.

[Wayland guide](WAYLAND.md) · [XFCE/X11 guide](X11.md) ·
[Roadmap](RICEBOWL_DE_ROADMAP.md) · [Releases](https://github.com/CopyPasteUser/Ricebowl/releases)

</div>

| Windows 10 | XP Luna | Meridian |
| :---: | :---: | :---: |
| [![Win10 rice with the Start menu open](screenshots/readme/win10-start-20261217.webp)](screenshots/readme/win10-start-20261217.webp) | [![XP Luna rice with the Start menu open](screenshots/readme/luna-start-hills-20261217.webp)](screenshots/readme/luna-start-hills-20261217.webp) | [![Meridian rice in Mission Control](screenshots/readme/meridian-mission-control-20261217.webp)](screenshots/readme/meridian-mission-control-20261217.webp) |

All pictures are real captures of the shell in a private headless labwc
(17 December 2026), not mockups. Their apps are test fixtures.

## What you get

- **Three full rices.** Windows 10, XP Luna and Meridian (macOS-like) each have their own
  panel, menus, Alt+Tab, window snapping, power and log-off dialogs, wallpapers and
  pointer cursors. Classic and Chrome recipes exist as lighter variants.
- **Live switching.** Pick another rice in Settings › Themes: panel, window frames,
  GTK/Qt look, cursors and companion apps change without logging out, and Settings
  reopens where you were.
- **Real system state.** Wi‑Fi, Bluetooth, sound, brightness, battery, notifications,
  removable drives and the lock screen are wired to the actual Linux services.
  Controls show unavailable, denied and error states instead of pretending.
- **Companion apps that follow the rice.**
  [RiceField](https://github.com/CopyPasteUser/Ricefield) (file manager and the file-open
  dialog of every app) and [Taskotto](https://github.com/CopyPasteUser/Taskotto)
  (task manager, Ctrl+Shift+Esc) switch their look with the session.
- **Data-first rices.** A rice is a validated recipe plus original assets, not code.
  [Rice Creator](docs/creator-authoring-contract.md) previews and checks a recipe before you apply it.
- **Light by design.** A Rust shell (RicePlate), event-driven services and only the
  selected rice's components are loaded.

<img src="screenshots/readme/win10-shut-down-dialog-20261217.webp" alt="Win10 Shut Down dialog" width="360" align="right">

## Install

RiceBowl targets Linux Mint 22 / Ubuntu 24.04 with labwc 0.7.

1. Build and install the packages as described in the [Wayland guide](WAYLAND.md).
2. Log out and choose **RiceBowl** at the login screen.
3. Your XFCE session stays installed; choose it again at login to go back.

The [XFCE/X11 guide](X11.md) covers the older XFCE rices, which still work.

## Status and limits

- **Not 1.0.** The Wayland desktop is used daily on one laptop and covered by automated
  compositor tests, but it is not signed off across hardware.
- labwc owns window management. Apps that draw their own title bars (some GTK4 and
  Electron apps) keep them.
- GTK and Qt apps get a matching theme where the toolkit allows it; full visual control
  over every app is not possible on Wayland.
- All artwork is original or licensed. RiceBowl is independent of Microsoft, Apple and
  Google and ships none of their logos or assets.

## More

[Wayland screenshots](screenshots/wayland/README.md) ·
[Win10 spec and handoff](docs/win10-spec-and-handoff.md) ·
[Engineering status](DESKTOP_ENVIRONMENT_STATUS.md) ·
[1.0 release gates](RELEASE_1_0_GATES.md) ·
[Contributing](CONTRIBUTING.md) · [License](LICENSE)
