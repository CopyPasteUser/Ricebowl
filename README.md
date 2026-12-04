<div align="center">

<img src="assets/ricebowl-symbolic.svg" alt="RiceBowl logo" width="76">

# RiceBowl

**Build a desktop, not just a theme.**

A modular Linux desktop project: polished **XFCE/X11 rices** today, and an
**experimental native Wayland desktop** in development.

[**XFCE/X11 guide**](X11.md) · [**Wayland guide**](WAYLAND.md) ·
[Roadmap](RICEBOWL_DE_ROADMAP.md) · [Releases](https://github.com/CopyPasteUser/Ricebowl/releases)

</div>

## Choose your desktop

| | XFCE / X11 | Wayland / labwc |
| --- | --- | --- |
| **Status** | Supported default | Opt-in preview; **not 1.0** |
| **Desktop** | Existing XFCE + XFWM4 | labwc + native Rust RicePlate |
| **Styles** | Seven OS-inspired families | Recipe-driven shell; XP Luna in active development |
| **Start here** | [Install and restore](X11.md) | [Requirements and safe preview](WAYLAND.md) |

These are **separate implementations**. Installing or changing an XFCE rice
does not switch your login session to Wayland.

## Screenshots

| XFCE/X11 · XP Luna | Native Wayland · XP Luna preview |
| :---: | :---: |
| [![Actual XP Luna-style XFCE Start menu](screenshots/current/winxp-start.webp)](screenshots/current/README.md) | [![Actual Wayland labwc and RicePlate Luna Start menu, 29 November](screenshots/wayland/luna-start-menu-20261129.webp)](screenshots/wayland/README.md) |
| [X11 gallery](screenshots/current/README.md) | [Wayland gallery](screenshots/wayland/README.md) |

Both screenshots come from real automated desktop sessions, **not mockups**.
The Wayland image is a headless labwc compositor capture, not evidence of a finished
or hardware-approved desktop. The [64-frame native Wayland gallery](screenshots/wayland/README.md)
(28 November 2026, with the XP Luna frames re-captured on 29 November 2026) also shows **Chrome and XP Luna with real app windows, the calendar and tray
popups, visible failure notices, two outputs, RiceSpice denied/unavailable pages, RicePop
(including German and right-to-left text), the Run field with Hindi/CJK/RTL text, Rice Creator,
two imported rices, a 640×480 frame and a 1.25-scale frame**, with per-image provenance.

### Live Wayland file desktop

[![Real native XP Luna XDG desktop after an external file appeared through inotify](screenshots/wayland/luna-file-desktop-live-20261128.webp)](screenshots/wayland/README.md#xp-luna-file-desktop)

The [four-frame native file-desktop section](screenshots/wayland/README.md#xp-luna-file-desktop) shows real, compositor-rendered XDG files, selection, and an added folder on the **experimental** XP Luna desktop. It was captured from a local headless labwc run (no wallpaper in that harness), not a mockup or physical-hardware sign-off. Folder-opening is tested through an isolated argv shim; no file manager GUI is pictured.

## XFCE/X11 · use it now

Choose from **Windows 98, XP Luna, Windows 7 Aero, Windows 10, ChromeOS,
Frutiger Aero and macOS-inspired** styles. RiceBowl Hub provides previews,
explicit apply/restore actions and optional shell components while keeping
XFCE underneath.

**[Installation, daily use and recovery →](X11.md)**

## Wayland · build the next desktop

**labwc** handles windows; **RicePlate** renders native panels, Start menus,
tasks, tray and desktop surfaces. **RiceSpice** provides settings,
**RicePop** handles notifications, and **Rice Creator** edits and previews
validated recipes. XP Luna is an actively developed Wayland rice, not an
exact Windows XP replica.

Use the [Wayland setup guide](WAYLAND.md) to check prerequisites and try a
**nested session** without replacing XFCE. Automated compositor tests cover
many behaviors, but **physical login, suspend/resume, device integration,
mixed-DPI and accessibility acceptance remain open**.

**XP Luna status (4 December 2026):** the software scope of the "Luna 1.0
Release Candidate" is implemented and tested in software (local CI receipts in
`docs/evidence/local-ci/`). **Nothing is signed off on real hardware**: login,
HiDPI, input, power, connectivity, app theming and soak (P3-1..P3-7) are
*NOT RUN* in the [acceptance record](docs/xp-luna-first-acceptance.md).
Alt+Tab stays labwc's text list, title bars have no gradient, and no
performance or battery figure is claimed without a measurement
([details](docs/xp-luna-daily-driver-roadmap.md#9-luna-10-release-candidate-status-and-evidence-2026-12-04)).

[**See Wayland screenshots**](screenshots/wayland/README.md) ·
[Feature parity](WAYLAND_XP_LUNA_PARITY.md) ·
[Engineering status](DESKTOP_ENVIRONMENT_STATUS.md) ·
[1.0 release gates](RELEASE_1_0_GATES.md)

## Project

[RiceField file manager](https://github.com/CopyPasteUser/Ricefield) ·
[Taskotto task manager](https://github.com/CopyPasteUser/Taskotto) ·
[Contributing](CONTRIBUTING.md) · [License](LICENSE)

RiceBowl is independent of Microsoft, Apple and Google. The Wayland
desktop is **not yet a stable 1.0 release**.
