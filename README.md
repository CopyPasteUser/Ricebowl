<div align="center">

<img src="assets/ricebowl-symbolic.svg" alt="RiceBowl logo" width="76">

# RiceBowl

**A light Wayland desktop for Linux with four complete looks.**

[Download](https://github.com/CopyPasteUser/Ricebowl/releases/latest) · [Install](#install) ·
[Apps](#apps) · [Limits](#limits) · [Changelog](CHANGELOG.md)

</div>

## Rices

A *rice* is a whole desktop, not a colour theme: its own panel, menus, dialogs, cursors,
wallpapers and lock screen. Switch in **Settings › Themes** without logging out.

| Cobalt | Luna |
| :---: | :---: |
| [![Cobalt with the Start menu open](screenshots/readme/win10-desktop-20261222.webp)](screenshots/readme/win10-desktop-20261222.webp) | [![Luna with the Start menu open](screenshots/readme/luna-desktop-20261222.webp)](screenshots/readme/luna-desktop-20261222.webp) |
| Flat, with a tiled Start menu | Glossy, with a two-column Start menu |
| **Meridian** | **Phantom** |
| [![Meridian with the control center open](screenshots/readme/meridian-desktop-20261222.webp)](screenshots/readme/meridian-desktop-20261222.webp) | [![Phantom with its application menu open](screenshots/readme/phantom-desktop-20261222.webp)](screenshots/readme/phantom-desktop-20261222.webp) |
| Menu bar, dock and control center | Red, black and white comic style |

Want your own? See [Mockup to rice](docs/mockup-to-rice.md).

## Install

For Linux Mint 22 and Ubuntu 24.04 (64-bit PC).

1. Download the four `.deb` files and `SHA256SUMS` from the
   [latest release](https://github.com/CopyPasteUser/Ricebowl/releases/latest) into an empty folder.
2. Open a terminal in that folder and run:

   ```bash
   sha256sum -c SHA256SUMS
   sudo apt install ./ricebowl-*.deb
   ```

3. Log out and choose **RiceBowl** at the login screen.

Your current desktop stays installed. To go back, choose it at the login screen.

## Apps

Optional apps that follow the active rice. They also work without RiceBowl.

| App | Use |
| :--- | :--- |
| [RiceField](https://github.com/CopyPasteUser/Ricefield) | File manager |
| [Taskotto](https://github.com/CopyPasteUser/Taskotto) | Task manager |
| [Ricepaper](https://github.com/CopyPasteUser/Ricepaper) | Text editor |
| [RiceView](https://github.com/CopyPasteUser/Riceview) | Image viewer |
| [RiceCalc](https://github.com/CopyPasteUser/Ricecalc) | Calculator |
| [RiceBale](https://github.com/CopyPasteUser/Ricebale) | Archive manager |
| [RiceSack](https://github.com/CopyPasteUser/Ricesack) | Disk usage |

## Limits

- Used daily on two computers only: a laptop (ThinkPad X1 Yoga, Linux Mint 22, with builds
  before 1.0) and, for several days, a PC with several monitors (Intel i7 7770, Radeon
  RX 560). The owner reports that the PC runs well, without crashes.
- Plugging monitors in and out while running, Bluetooth PINs, hidden networks and IP/DNS
  settings were tested in simulation only. So were screen mirroring, touchpad gestures, game
  controllers, the firewall switch and installing firmware: not yet with real devices.
- Apps that draw their own title bar keep it.

Details: [what was tested](RELEASE_1_0_GATES.md).

## Development

[Build from source](WAYLAND_SESSION.md#complete-standalone-wayland-debian-preview-amd64) ·
[Contributing](CONTRIBUTING.md) · [Roadmap](ROADMAP.md) · [License](LICENSE)

All artwork is original or licensed. RiceBowl is not affiliated with Microsoft or Apple.
