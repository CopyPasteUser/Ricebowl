<div align="center">

<img src="assets/ricebowl-symbolic.svg" alt="RiceBowl logo" width="76">

# RiceBowl

**A light Wayland desktop that can look and behave like the OS you miss.**

One shell on top of [labwc](https://github.com/labwc/labwc). Each *rice* brings its own
taskbar or dock, Start menu, dialogs, cursors, wallpapers and settings.

**Version 1.0**

[Rices](#four-rices) · [Apps](#the-riceware-apps) · [Install](#install) ·
[Status](#status-and-limits) · [Roadmap](ROADMAP.md)

</div>

## Four rices

| Win10 | XP Luna |
| :---: | :---: |
| [![Win10 rice with the Start menu open](screenshots/readme/win10-desktop-20261222.webp)](screenshots/readme/win10-desktop-20261222.webp) | [![XP Luna rice with the Start menu open](screenshots/readme/luna-desktop-20261222.webp)](screenshots/readme/luna-desktop-20261222.webp) |
| Start menu with tiles, Action Center, search and widgets | Two-column Start menu, tray balloons, classic Control Panel |
| **Meridian** | **Phantom** |
| [![Meridian rice with the control center open](screenshots/readme/meridian-desktop-20261222.webp)](screenshots/readme/meridian-desktop-20261222.webp) | [![Phantom rice with its application menu open](screenshots/readme/phantom-desktop-20261222.webp)](screenshots/readme/phantom-desktop-20261222.webp) |
| macOS-like menu bar, dock, control center and Mission Control | An original red, black and white comic look with its own icons, sounds and boot screen |

Switch in **Settings › Themes**. Panel, window frames, GTK/Qt look, cursors and companion
apps change without logging out.

### Wi‑Fi and Bluetooth, one click away in every rice

| Win10 | XP Luna | Meridian | Phantom |
| :---: | :---: | :---: | :---: |
| ![Win10 Wi-Fi list](screenshots/readme/win10-wifi-20261222.webp) | ![XP Luna Wi-Fi list](screenshots/readme/luna-wifi-20261222.webp) | ![Meridian Wi-Fi list](screenshots/readme/meridian-wifi-20261222.webp) | ![Phantom Wi-Fi list](screenshots/readme/phantom-wifi-20261222.webp) |

<sub>All pictures are captures of the running shell from 22 December 2026, taken in an isolated
headless session. Files, apps, networks and devices in them are examples.
[How they were made](screenshots/readme/README.md)</sub>

## What you get

- **Different desktops, not recoloured ones.** Every rice has its own panel, menus, Alt+Tab,
  window snapping, power and log-off dialogs, lock screen and wallpapers.
- **Real system state.** Wi‑Fi, Bluetooth, sound, brightness, night light, battery,
  notifications and removable drives are wired to the actual Linux services. If something is
  unavailable or fails, the control says so.
- **Settings included.** Displays (including external only and the main screen), sound, Wi‑Fi and
  wired networks with IP and DNS, Bluetooth pairing with a PIN, input, power, users, updates,
  default apps, startup programs, wallpapers and widgets, in English and German.
- **Rices are data, not code.** A rice is a validated recipe plus original assets.
  [Rice Creator](docs/creator-authoring-contract.md) previews and checks a recipe before you
  apply it; [this guide](docs/mockup-to-rice.md) leads from a mockup to a working rice.
- **Light by design.** A Rust shell, event-driven services, and only the parts the selected
  rice needs.

## The Riceware apps

Small Rust apps that follow the active rice. Each one also works without RiceBowl.

| App | What it does |
| :--- | :--- |
| [RiceField](https://github.com/CopyPasteUser/Ricefield) | File manager and Open/Save dialog |
| [Taskotto](https://github.com/CopyPasteUser/Taskotto) | Task manager and system monitor |
| [Ricepaper](https://github.com/CopyPasteUser/Ricepaper) | Text editor |
| [RiceView](https://github.com/CopyPasteUser/Riceview) | Image viewer |
| [RiceCalc](https://github.com/CopyPasteUser/Ricecalc) | Calculator |
| [RiceBale](https://github.com/CopyPasteUser/Ricebale) | Archive manager |
| [RiceSack](https://github.com/CopyPasteUser/Ricesack) | Disk usage analyzer |

## Install

RiceBowl targets Linux Mint 22 / Ubuntu 24.04 with labwc 0.7.

1. Download the four `.deb` files and `SHA256SUMS` from the
   [release page](https://github.com/CopyPasteUser/Ricebowl/releases/latest) into an empty
   folder, then run there:

   ```bash
   sha256sum -c SHA256SUMS
   sudo apt install ./ricebowl-*.deb
   ```

   To build them yourself, see the [installation guide](WAYLAND_SESSION.md).
2. Log out and choose **RiceBowl** at the login screen.
3. Your existing desktop stays installed. Choose it again at login to go back.

To look around first, start a [nested preview](WAYLAND.md#inspect-before-switching) inside
your current desktop.

## Status and limits

**1.0 is the first stable release.** The owner has used RiceBowl every day for a month on one
laptop (ThinkPad X1 Yoga, Linux Mint 22) and accepted it for 1.0. That month was with earlier builds; the latest changes were tested by
software only. Please read "stable" with these limits in mind:

- One laptop is not every laptop. Other graphics cards, touch screens and docks are untested.
- The newest settings (several monitors, Bluetooth PIN, hidden networks, IP and DNS) were tested
  against simulated screens and services, not yet with many real devices.
- Mirroring one screen to another is not possible with labwc alone.

What was checked, and how, is in the [release gates](RELEASE_1_0_GATES.md); open work is in the
[roadmap](ROADMAP.md).

Some limits come from the platform. labwc owns window management, so window buttons cannot move
to the left in Meridian, and apps that draw their own title bars keep them. GTK and Qt apps get
a matching theme where the toolkit allows it.

## More

[Wayland guide](WAYLAND.md) · [More screenshots](screenshots/wayland/README.md) ·
[Changelog](CHANGELOG.md) · [Contributing](CONTRIBUTING.md) · [License](LICENSE)

All artwork is original or licensed. RiceBowl is independent of Microsoft, Apple and Google
and ships none of their logos or assets.
