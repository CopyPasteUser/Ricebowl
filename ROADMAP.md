# RiceBowl roadmap

Open work only. Finished work is in [CHANGELOG.md](CHANGELOG.md) and the git
history; the old per-rice roadmaps, plans and handoffs were folded in here on
19 December 2026 and can be read at commit `071bfc28`
(e.g. `git show 071bfc28:RICEBOWL_DE_ROADMAP.md`).

**Where things stand:** the native Wayland/labwc desktop (riceplate + RiceSpice
settings) ships four rices, **Meridian**, **Luna**, **Cobalt** and **Phantom**; the other
rices are hidden, not removed. The old XFCE/X11 prototype was removed in
commit `45cda0d0` and the Python package renamed `macrice` → `ricebowl`; the
only desktop path is now Wayland/labwc under `ricebowl/`. Evidence rules (local CI receipts, no GitHub Actions) are in
[docs/de-integration-governance.md](docs/de-integration-governance.md); the
physical 1.0 checklist is [RELEASE_1_0_GATES.md](RELEASE_1_0_GATES.md).
Nothing below is inferred from CI when it needs a real device.

## 0. Owner priorities (question round, 19 Dec 2026)

1. **Polish the three rices:** finish incomplete settings pages, then the start
   menu/launcher (search, categories, right-click menus). Order doesn't matter.
2. **Desktop widgets:** drag to move and show/hide/reset are done; next, choose
   individual widgets in Settings, then music control (MPRIS) and weather
   (Open-Meteo, no account; honest offline state).
3. Rice sounds start **on, at 50%** unless an older per-look switch says otherwise.
4. Start menu right-click **Uninstall** for real (apt via PackageKit, polkit
   password dialog; system packages protected).
5. Terminal skins: done (Cascadia Mono for Cobalt). **RiceView and RiceCalc stay plans** (owner, 19 Dec: depth before breadth); next: stabilize — green test suite, live checks of widgets and start menus.
6. Cobalt taskbar options (auto-hide, small buttons, position): **not wanted**.

## 1. Device sign-off (owner, physical ThinkPad)

- [ ] Input, focus and power on hardware; Full-HD Start-menu sizing.
- [ ] Login-manager discovery, compositor boot, XWayland apps.
- [ ] Fingerprint unlock, accessibility (Orca), input methods.
- [ ] Mint 22 dependency resolution of the packages; upgrade and rollback.
- [x] Multi-monitor daily use: the owner reports (30 Dec 2026) several days on a PC with
  several monitors (Intel i7 7770, Radeon RX 560), working well, no crashes.
- [ ] Monitor and HDMI hot-plug, suspend/resume.
- [ ] A real game controller (USB and Bluetooth), also next to a running game and Steam;
  a live wallpaper over a full day on battery.
- [ ] Mirroring on a real projector, swipes on a real touchpad, a real firmware update,
  and the firewall switch with the real password prompt.
- [ ] Live checks of the 19 Dec batch: Cobalt Task View, Meridian lock screen,
  Print key → area capture, VPN section, Cobalt shut down/restart, desktop
  item menus and "Change icon…", Meridian widgets, RiceCooker install with the
  polkit password prompt, Claude Desktop login kept after a reboot.

## 2. Lightness (measure before promising)

- [x] Memory and idle CPU of all four rices: 124–162 MB PSS for the whole
  session, taskbar visible after 0.7–1.0 s (headless, 22 Dec 2026). The real
  session in use: about 53 MB for the RiceBowl processes. Table in
  [RELEASE_1_0_GATES.md](RELEASE_1_0_GATES.md#owner-decision-for-100-22-december-2026).
- [ ] Wakeups and battery drain on real hardware.
- [ ] Cold start, relogin and long-running drift numbers.
- [x] Rust session supervisor active for all three rices (Meridian, Luna,
  Cobalt); measured locally 2.18 ms for `--check` and 56.5 MiB
  PSS. Device numbers stay open under §1.
- [ ] Remove further redundant processes only after measurement.

## 3. Shell and rices

- [ ] **Luna:** Control Panel and Help depth (start menu filter, footer,
  places, recent documents verified 19 Dec).
- [ ] **Widgets** (drag, show/hide, per-widget choice, media and weather done
  19 Dec): live check on device. Luna (glossy gadgets) and Cobalt (flat live tiles) widget
  styles are in via `composition.widget_style`; their on-device check is open.
- [ ] **System sounds** (per-rice OGG sets done 19 Dec): hook Python error
  dialogs; listen on device (inventory done 19 Dec).
- [ ] **Desktop icons:** icon-theme choice applies to riceplate surfaces;
  extend to GTK apps where the toolkit allows it.
- [ ] Responsive layouts on every surface; extreme sizes below 168×144.
- [ ] Native settings depth for screens, input, network, audio; privileged
  actions only through polkit/system services.
- [ ] Notifications: live updates, native delivery and history owner.

## 4. Text and input

- [ ] Full script shaping, bidirectional text, variable font metrics.
- [ ] IME candidate windows across all native surfaces.

## 5. RiceClip and RiceShot

- [x] Clipboard history UI (`Super+V`, active-rice themed, keyboard nav `Down`/`Return`/`Esc`, session-only by default, limits for large payloads).
- [x] Screenshot annotation: crop, arrow, rect, highlight, text, blur, redo (RiceShot).
- [ ] Test matrix: denial/cancel, missing portal, multi-monitor.

## 6. Authoring: mockup → rice

- [x] Published recipe schema and agent-readable component catalog (stable
  ids, capabilities, states): `schemas/rice-recipe.schema.json`,
  `docs/component-catalog.json`, drift tests in `tests/test_rice_recipe_schema.py`.
- [x] Documented mockup-to-rice workflow with preview and restore:
  [`docs/mockup-to-rice.md`](docs/mockup-to-rice.md).
- [x] One-command multi-resolution visual QA runner (`ricebowl de qa-rice`:
  `1024×768`, `1366×768`, `1920×1080`, WCAG contrast audit, region bounds,
  optional diff heatmaps, JSON/Markdown report).
- Dropped by the owner on 22 December 2026: two extra demonstrator rices built
  only from the catalog. They are not part of 1.0.
- [ ] Malformed/oversized recipes, missing assets, unsupported components:
  tests and honest errors. Whole path works offline.

## 7. 1.0 hardening

- [x] Reproducible packages, uninstall/rollback docs.
- [x] Arch Linux packaging hardened (`PKGBUILD`, `PKGBUILD.riceware` with `ricefield-picker` + `libarchive`, `packages.x86_64`, `build-iso-docker.sh` + static validation tests). Real Arch ISO boot test stays open until run on Docker/Arch host.
- [x] First-run Welcome wizard (`ricebowl de welcome` / `ricebowl-welcome.desktop`).
- [x] Toolkit bridges from `active-theme.toml`: GTK3, GTK4/Libadwaita, Qt5/Qt6 (`qt5ct`/`qt6ct`), Waterfox/Firefox (Light/Dark + live accent + Meridian left traffic lights), and Chromium/Brave theme export.
- [x] RiceBowl and the Riceware programs update from the Updates page, with
  checksums, one password request and a way back (`ricebowl/de/self_update.py`).
- [ ] A first self-update between two published releases on a real installation.
- [ ] Signed releases: checksums protect against damage, not against a taken-over account.
- [ ] Failure modes: fresh login, corrupted config, missing backend, locked
  screen, killed helper.
- [x] Gate 1.0 authoring claims on the existing Heritage Composer and Orbit
  Composer templates (`scripts/smoke_sg4_imported_rices_labwc.sh`).
- [x] Settings that were missing for 1.0, done 22 December 2026 (tested with
  virtual screens and simulated services; device checks open under §1):
  - monitor on/off, external only and primary monitor;
  - forget a Wi-Fi network, join a hidden one;
  - IP, DNS and Ethernet details;
  - Bluetooth pairing with a PIN or confirmation;
  - autostart programs in Luna and Phantom.

## 8. Apps

Companion apps, each riced per look:

| App | Repo | Open |
|-----|------|------|
| RiceField (files) | `CopyPasteUser/Ricefield` | v1.1 done (unified 10-language i18n, 100% EN/DE/RO, `components/riceware-core`); default-file-manager integration after 1.0 |
| Taskotto (task manager) | `CopyPasteUser/Taskotto` | v1.1 done (unified 10-language i18n, Services Start/Stop/Restart, column sorting, `components/riceware-core`) |
| Ricepaper (text editor) | `CopyPasteUser/Ricepaper` | v1 done (syntax highlighting, dark mode, printing, encodings, unified 10-language i18n) |
| RiceView (image viewer) | `CopyPasteUser/Riceview` | v1 done (PNG/JPEG/WebP/GIF/BMP/SVG, EXIF, zoom/rotate/slideshow, unified 10-language i18n) |
| RiceCalc (calculator) | `CopyPasteUser/Ricecalc` | v1 done (exact decimal standard + scientific mode, history, memory, unified 10-language i18n) |
| RiceBale (archive manager) | `CopyPasteUser/Ricebale` | v1 done (zip/tar/tar.gz/7z open/browse/extract/create, zip-slip protection, unified 10-language i18n) |
| RiceSack (disk usage) | `CopyPasteUser/Ricesack` | v1 done (squarified treemap + sunburst, cancellable background scanner, unified 10-language i18n) |
| RiceCooker (updates) | in RiceBowl | 6 distro backends (apt/PackageKit, pacman, dnf, zypper, apk, xbps) + Flatpak + RiceBowl and the Riceware programs from their GitHub releases + 4 rice-native UIs; live checks open (§1) |

Arch packaging: `packaging/arch/PKGBUILD` (RiceBowl) and
`packaging/arch/PKGBUILD.riceware` (the seven Riceware apps above: RiceField,
Taskotto, Ricepaper, RiceView, RiceCalc, RiceBale, RiceSack), plus an `archiso`
live profile (`packaging/arch/archiso`, `packaging/arch/build-iso.sh`). Booting
the ISO on real hardware is not yet checked.

Suggested basic apps still missing (none started). Owner picked the terminal
skins (19 Dec); other names are proposals:

- **Media player** (RiceReel / RiceTune): video and music on top of GStreamer
  or mpv, MPRIS so the panels' media controls work.
- **Document viewer**: PDF viewing and printing.
- **Paint** (RiceSketch): a simple bitmap editor for the Paint/Preview niche.
- **Terminal skins (done):** riced `foot`, `kitty`, and `alacritty` + rice-fetch banners in all 9 languages.
- **Calendar/clock, Color Picker, Font Viewer (done):** `de clock`, `de color-picker`, `de font-viewer` on-demand GTK3 utilities.

## 9. Hidden rices

The legacy XFCE/X11 suite was removed in commit `45cda0d0` (read it there).
The hidden rices (ChromeOS, Frutiger Aero, Windows 7, Classic 98) keep their
recipes; their old open lists are at commit `071bfc28` and come back here only
when a rice is picked up again for the Wayland engine.
