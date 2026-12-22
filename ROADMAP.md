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
- [ ] Multi-monitor and HDMI hot-plug, suspend/resume.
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

- [ ] Clipboard history UI (off until enabled, session-only by default),
  keyboard navigation, limits for large/image/URI payloads.
- [x] Screenshot annotation: crop, arrow, text, blur (RiceShot).
- [ ] Test matrix: denial/cancel, missing portal, multi-monitor.

## 6. Authoring: mockup → rice

- [x] Published recipe schema and agent-readable component catalog (stable
  ids, capabilities, states): `schemas/rice-recipe.schema.json`,
  `docs/component-catalog.json`, drift tests in `tests/test_rice_recipe_schema.py`.
- [x] Documented mockup-to-rice workflow with preview and restore:
  [`docs/mockup-to-rice.md`](docs/mockup-to-rice.md).
- [ ] Isolated visual QA loop in nested labwc with overlays/heatmaps at
  1024×768, 1366×768 and 1920×1080.
- Dropped by the owner on 22 December 2026: two extra demonstrator rices built
  only from the catalog. They are not part of 1.0.
- [ ] Malformed/oversized recipes, missing assets, unsupported components:
  tests and honest errors. Whole path works offline.

## 7. 1.0 hardening

- [x] Reproducible packages, uninstall/rollback docs.
- [ ] Arch Linux: DRAFT PKGBUILD and archiso profile in `packaging/arch/`
  (untested, never built on Arch).
- [ ] Failure modes: fresh login, corrupted config, missing backend, locked
  screen, killed helper.
- [x] Gate 1.0 authoring claims on the existing Heritage Composer and Orbit
  Composer templates (`scripts/smoke_sg4_imported_rices_labwc.sh`).
- [x] Settings that were missing for 1.0, done 22 December 2026 (tested with
  virtual screens and simulated services; device checks open under §1):
  - monitor on/off, external only and primary monitor (mirroring is not
    possible with labwc alone);
  - forget a Wi-Fi network, join a hidden one;
  - IP, DNS and Ethernet details;
  - Bluetooth pairing with a PIN or confirmation;
  - autostart programs in Luna and Phantom.

## 8. Apps

Companion apps, each riced per look:

| App | Repo | Open |
|-----|------|------|
| RiceField (files) | `CopyPasteUser/Ricefield` | default-file-manager integration after its 1.0; rebuild for the "Luna" rename |
| Taskotto (task manager) | `CopyPasteUser/Taskotto` | Win10/Luna/Meridian done; Startup impact, Services start/stop, header sorting |
| Ricepaper (text editor) | `CopyPasteUser/Ricepaper` | v1 done (syntax highlighting, dark mode, printing, encodings, EN/DE) |
| RiceView (image viewer) | `CopyPasteUser/Riceview` | v1 done (PNG/JPEG/WebP/GIF/BMP/SVG, EXIF, zoom/rotate/slideshow, EN/DE; wallpaper CLI pending) |
| RiceCalc (calculator) | `CopyPasteUser/Ricecalc` | v1 done (exact decimal standard + scientific mode, history, memory, EN/DE) |
| RiceBale (archive manager) | `CopyPasteUser/Ricebale` | v1 done (zip/tar/tar.gz/7z open/browse/extract/create, zip-slip protection, EN/DE) |
| RiceSack (disk usage) | `CopyPasteUser/Ricesack` | v1 done (squarified treemap + sunburst, cancellable background scanner, EN/DE) |
| RiceCooker (updates) | in RiceBowl | multi-distro backends done (apt via PackageKit, pacman, dnf, Flatpak) with protected system packages and update history; live checks open (§1) |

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
- **Terminal skins (chosen):** riced `foot` (planned: `kitty`, `alacritty`) + lightweight rice-fetch.
- **Calendar/clock app**: alarms and timers behind the widgets and the panel
  clock.

## 9. Hidden rices

The legacy XFCE/X11 suite was removed in commit `45cda0d0` (read it there).
The hidden rices (ChromeOS, Frutiger Aero, Windows 7, Classic 98) keep their
recipes; their old open lists are at commit `071bfc28` and come back here only
when a rice is picked up again for the Wayland engine.
