# XP Luna: review and roadmap to a complete, daily-drivable session

Status: review and plan, 1 December 2026. Code base: `main` at `b143fec6`.
Scope: the opt-in native session (`ricebowl-wayland-session --native` →
labwc + `riceplate-native` + recipe `xp-luna-columns`). XFCE/X11 is out of
scope and must stay unchanged.

**Why this document exists.** The owner tried the native XP Luna session on a
ThinkPad X1 Yoga 2nd gen (14" 2560×1440 panel, German layout, touchscreen,
pen, TrackPoint, Mint/Ubuntu 24.04, labwc 0.7.1, SDDM) and reported that it
"still feels very unpolished". This review looks at the real frames, the code
and the earlier plans, and turns the result into an ordered roadmap.

**What this review is, and is not.**

* All screenshots are real compositor frames (`grim`) from a **full native
  login** (`launcher.py de start --panel native`, the same path SDDM uses),
  run under headless labwc 0.7.1 (pixman), as an unprivileged user, with a
  temporary `HOME`, `LANG=de_DE.UTF-8` and `XKB_DEFAULT_LAYOUT=de`. Input was
  driven with the repository's `wayland_pointer_click` example and `wtype`.
  `riceplate-native` was built from `b143fec6` with Rust 1.88.0.
* The container has no NetworkManager, PipeWire server, UPower, BlueZ,
  logind seat, polkit agent, `wlopm` or `fonts-wine`. "Unavailable" states in
  the frames are therefore expected here and are **not** counted as defects.
  Fonts fall back because Tahoma is absent (see D-T1).
* Nothing was run on the ThinkPad. No statement below is a hardware result.
  The owner's subjective report is the only physical-device evidence.
* The newest local CI receipt is still for `9163b1d`
  (`docs/evidence/local-ci/9163b1d9809f/`). About 30 later commits on `main`,
  including everything listed in §1, have no exact-main receipt.

Size scale: **S** ≤ 1 day, **M** 2–5 days, **L** > 1 week (includes unit
tests and the labwc smoke the governance contract requires).

Evidence images: `docs/evidence/luna-review-20261201/` (26 WebP files,
745 KiB). `[NN]` below means the file whose name starts with `NN-`, e.g.
`[21]` = [21-2560x1440-scale2-start.webp](evidence/luna-review-20261201/21-2560x1440-scale2-start.webp).
Key frames: [20 scale 1](evidence/luna-review-20261201/20-2560x1440-scale1-start.webp),
[22 scale 2 crops](evidence/luna-review-20261201/22-scale2-1to1-crops.webp),
[02 Start](evidence/luna-review-20261201/02-start-menu-de.webp),
[06 tray](evidence/luna-review-20261201/06-tray-volume-network-tooltip-calendar.webp),
[17 Control Panel](evidence/luna-review-20261201/17-control-panel-input-region-appearance-bluetooth.webp),
[26 Super](evidence/luna-review-20261201/26-physical-super-left-super-l.webp).

## 1. Current state (honest summary)

Since the 30 November audit (`docs/luna-daily-driver-audit.md`) a lot landed:
taskbar task menu with Restore/Minimize/Maximize/Close, middle-click close,
tooltips and volume wheel (`5000de03`); Start pin/unpin of installed apps
(`f7536290`); desktop `.desktop` launch (`908d787e`); German Start wording
(`6cadc63b`); XP hover delay and Tab between columns; Control Panel pages for
region, users, updates and printers plus master volume and an energy-policy UI
(`a527b694`); tray popups for volume, Wi-Fi and power (`dfb50aad`); Start
Settings/Documents flyouts and Help page (`174fd3fc`); energy policy, session
companions, "safe" log off, first-login Luna and Recommends (`7c939c03`); the
logout/login rice fix (`b492e8c2`); and the Super→Start / Ctrl+Alt key model
(`b143fec6`).

The shell now has most XP *surfaces*. It does not yet feel finished because of
six cross-cutting problems that every frame shows:

1. **HiDPI.** On the owner's 2560×1440 panel the session starts at scale 1
   (tiny UI, [20]). Scale only comes back through an opt-in 18-second trial at
   every login. At scale 2 or 1.5 only the Start menu is rendered sharply;
   taskbar, desktop, tray, dialogs, menus and tooltips are 1× buffers that the
   compositor upscales, so they are visibly soft next to sharp GTK windows
   ([21], [22], [24]).
2. **Language mix.** With `LANG=de_DE.UTF-8` the Start menu is German, but the
   desktop icons, desktop menu, task menu, tray popups, clock tooltip,
   calendar, Run/Turn Off/Log Off dialogs, Control Panel, setup balloon and
   "No recent documents" are English ([01], [02], [05], [06], [09], [11]–[15]).
3. **State that is not true.** The Control Panel's Appearance page says the
   desktop theme is `classic` while XP Luna is running, and it cannot offer XP
   Luna at all ([17]). Power offers a screen-off timeout although the session
   just reported that screen-off is unavailable ([16]).
4. **Typography and icon consistency.** The shell uses the embedded Liberation
   Sans, GTK and labwc ask for Tahoma, titles and balloon titles do not render
   bold, and the Start menu/All Programs use the same generic glyph for every
   program ([02], [03], [08], [14]).
5. **Keyboard collisions.** labwc's `<default/>` binds stay active: Alt+Left
   moves the focused window to the screen edge instead of reaching the app
   (browser/Thunar "Back") ([25]). A physical Super tap opens Start on
   *press*, so Super+Left / Super+L open Start and pass the second key to the
   focused app ([26]).
6. **Interaction details that read as "not XP".** Menus have titles and tall
   rows, dialogs do not dim the desktop, balloons never time out and cover the
   tray popups, the calendar is a flat Windows-10-style panel, Alt+Tab is a
   text list, Quick Launch icons look like buttons ([06], [09], [10], [12]).

Daily-use foundations are partly there: energy policy, power-key dialog,
low-battery watcher, polkit agent lookup in libexec dirs and the nm-applet /
blueman / update-notifier companions when installed. Still missing or risky:
"safe" log off sends SIGTERM, which ends most apps **without** a save prompt
(D-S1); no XDG autostart; no USB notification; no touch long-press, rotation
or on-screen keyboard for the Yoga; and the locker has no relaunch after a
crash ([19]).

## 2. Defects seen in the captures

Each defect names the frame, what is wrong, how XP behaves and the code
location. Severity: **B** = blocks comfortable daily use, **P** = polish that
users notice every day, **F** = fidelity detail.

### 2.1 HiDPI and scaling

| ID | Sev | Frame | Defect | XP / expected | Evidence |
| --- | --- | --- | --- | --- | --- |
| D-H1 | B | [20] | At login the 2560×1440 panel runs at scale 1: 30 px taskbar ≈ 3.6 mm high on a 14" panel, desktop labels ≈ 1 mm | XP at 96 dpi: 30 px ≈ 8 mm | labwc 0.7.1 has no output config; the only scale restore is the opt-in `auto_trial` with an 18 s confirm dialog at every login (`macrice/de/session.py:85-115`, `display_presets.py:66-69`) |
| D-H2 | B (stale, re-scoped 6 December) | [21], [22] | Captured before P0-1 (1 December). At HEAD every shell surface binds `wp_fractional_scale_v1` + `wp_viewporter` through `SurfaceScales` and attaches a `ceil(logical x scale)` buffer: taskbar and output mirrors, desktop icons, files and widgets, tooltip, task/desktop/file menus, tray cards, calendar, OSD, Luna dialogs, the empty-desktop rubber-band canvas and the 8x8 keyboard-focus marker (`main.rs` `redraw_*` call `surface_scales.prepare`/`apply`; `redraw_scaled_surface` repaints on a new preference). The last two were 1x buffers upscaled by the compositor until 6 December (idle canvas stays a 1x1 viewport-stretched buffer, no resident cost). 6 December (later): the Start / RicePop menu surfaces now go through `SurfaceScales` too (the duplicate `layer.scale120` path is deleted; Start captures at 2, 1.5 and 1.25 are pixel-identical before and after). Icon art is re-rasterised at the physical size where a source allows it: the procedural Luna pictograms (`style_art.rs`, rectangles drawn at `ceil(48 x scale)`), task-button icons (`app_icons.rs`: smallest theme PNG at least `ceil(16 x scale)`, a scalable SVG rendered at that exact size before a small PNG is enlarged, the generic glyph drawn natively, cached per (app, edge), 64 entries), SNI tray pixmaps (the item's largest pixmap is used when the scaled tile needs more pixels) and the Start launcher icons (already exact-size). Still resampled, by necessity: creator-pack 48 px PNG art and SNI items that ship one small pixmap (no larger source exists) | Every shell surface sharp at the output scale | Local CI `luna-hidpi` PASS at 2 and 1.5 on labwc 0.7.1 (receipt `docs/evidence/local-ci/a8f2f7f8e055/`): clock edge metric 106/95 vs 111 at 1x (old upscaled buffer 41/54), desktop label 198/206 vs 194. Headless pixman at 2560x1440; **not measured on the real 2560x1440 panel** (P3-2) |
| D-H3 | B (stale, re-scoped 6 December) | [23], [24] | Scale 1.5: same state as D-H2. Label shadows and the Turn Off dialog are painted at the 1.5 buffer now (glyphs are re-rasterised at the scaled size); the soft items listed under D-H2 apply equally. At 1.5 glyph edges have more partial coverage than at 1x, so the smoke's floor is 75% of the 1x edge metric there (85% at 2) | as above | as above. 6 December: `luna-hidpi` now also runs scale 1.25 and measures a desktop icon (fixed My Computer pictogram), the tray volume card text and the Turn Off dialog title against 1x captures of the same surfaces: painted/1x 91-99% at 2, 84-98% at 1.5, 97-110% at 1.25, identical on labwc 0.7.1 and the 0.7.2 pin (headless pixman). On 0.7.2 the unchanged Start step of that smoke (close Start, then the Start tooltip) already fails at HEAD, so the committed smoke is gated on 0.7.1 only (6 December diagnosis: it is not HiDPI-related, it reproduces at scale 1 and without the rubber-band step; on the 0.7.2 pin the Start surface receives `wl_keyboard.leave` right after it opens, in this smoke's flow after the desktop-icon and desktop-menu steps, and RicePlate closes Start on that leave (`KeyboardHandler::leave`), so the next Start click reopens it instead of closing it and no tooltip follows; `smoke_luna_start_menu.sh` passes on 0.7.2, so it depends on the prior keyboard-focus state; whether labwc 0.7.2 or RicePlate hands the focus away is not established); the sharpness numbers above were taken on 0.7.2 from a copy with that step removed. Rubber band (6 December): painted into the `ceil(logical x scale)` buffer (asserted from the RicePlate trace, with the 8x8 focus marker at `ceil(8 x scale)`); on labwc 0.7.1 and 0.7.2 its pixels land on the scaled logical rectangle and are whole pixels at 2 and 1.25, but at 1.5 the top and bottom edge rows are blended by the compositor (sub-pixel vertical offset, not diagnosed). Quick Launch (6 December): the three 16 px glyphs measured 98% / 70% / 80% of the 1x edge metric at 2 / 1.5 / 1.25 (1.34x and 1.20x the upscaled 1x capture at 1.5 and 1.25). Cause: the glyph rectangles are authored on half-pixel logical coordinates (0.5, 1.1, 1.6), which land on odd fractions of a physical pixel at 1.25 and 1.5 and blur every rectangle edge across two pixels; at 2 they land on whole pixels. Fix: at a fractional scale rectangle edges, outline thicknesses and stroke widths snap to the physical pixel grid (1x pixels unchanged, checked against 1x captures). Now 99% / 83% / 91% (1.58x at 1.5, 1.39x at 1.25), gated as the `quick` region of `luna_hidpi_check.py` with the same floors as every other region (75% fractional, 85% integer, 1.5x / 1.3x the upscaled capture); the old rendering fails it at 1.25 and 1.5. The terminal glyph alone is still 69-72% at 1.25 / 1.5 (its diagonal chevron cannot snap). Not pixel-gated: theme-icon task buttons, launcher icons and SNI tray icons (covered by unit tests of the size selection only; no theme icon capture was measured), creator-pack PNG art. Numbers are headless pixman on labwc 0.7.1 only |
| D-H4 | P | [23] | After a scale change an open window extends under the taskbar | windows stay inside the work area | labwc 0.7 does not re-clamp on output change; RicePlate cannot move windows (no protocol) |
| D-H5 | P | [16] | Display page shows `1280x800@60.000000Hz`, the connector name `HEADLESS-1`, scale presets 1/1.25/1.5/2 only, X/Y spin boxes | XP "Display Properties ▸ Settings": monitor picture, slider, "1280 by 800 pixels" | `macrice/de/settings.py:2178-2250`, `wayland_displays.py:32` |

### 2.2 Language

| ID | Sev | Frame | Defect | Evidence |
| --- | --- | --- | --- | --- |
| D-L1 | B | [01] | Desktop icons "My Computer / My Documents / My Network / Recycle Bin" stay English in a German session | labels are recipe literals, `examples/wayland/xp-luna-columns.json:163-205`; only the OSD has "Papierkorb" (`osd.rs:71`) |
| D-L2 | B | [06], [09] | Tray "Volume", "Wireless Networks", task menu "Restore/Minimize/Maximize/Close", desktop menu "Arrange Icons By Name…" English | `luna_popups.rs:905`, `task_menu.rs:32-33`, `desktop_context.rs:132` |
| D-L3 | B | [06] | Clock tooltip "Tuesday, December 1, 2026", calendar "December 2026 / Mo Tu We" | `panel_tooltip.rs:31`, `main.rs:6963` (`chrono` English names) |
| D-L4 | B | [11]–[13] | "Run", "Turn off computer", "Log Off RiceBowl", "Stand By/Turn Off/Restart/Cancel" | `main.rs:6848, 13795-13797, 13939` |
| D-L5 | B | [15]–[17] | Whole Control Panel English, including the window title | `settings.py:26-54, 429, 464` |
| D-L6 | P | [05] | "No recent documents" in the German flyout | `luna_start.rs:1044` |
| D-L7 | P | [02] | German strings truncated: "Zuletzt verwendete D…", "Dateiverwaltung Einstellu…" | right column width is fixed by the 320×304 logical layout (`native_menu.rs`) |

### 2.3 Truthful state and honesty

| ID | Sev | Frame | Defect | Evidence |
| --- | --- | --- | --- | --- |
| D-S1 | B | — (code) | "Safe" Log Off/Turn Off/Restart sends **SIGTERM** to every client. GTK editors such as gedit or Mousepad install no SIGTERM handler and exit without the "Save changes?" prompt; the module comment claims they "may ask to save" | `macrice/de/app_close.py:4-5, 93-102` |
| D-S2 | B | [17] | Appearance shows `classic` while Luna runs (no saved selection → first-login Luna) and offers only built-ins + imported recipes, never `xp-luna-columns`. "Use at next login" would switch the user to classic | `settings.py:2629-2660` (`choices = [name for name in recipes.BUILTINS]` at 2635) |
| D-S3 | P | [16] | Power page offers "Turn off the screen after 15 minutes" with only a static note "Screen off needs wlopm"; the session itself reported it unavailable | `settings.py:1877-1906`; `energy_policy.py:84-99` |
| D-S4 | P | [12] | Turn Off buttons are greyed without a visible reason in the dialog body (container has no logind; the reason is only in AT-SPI names) | `luna_dialog.rs` |
| D-S5 | P | [01] | Setup balloon ("RiceBowl setup … wlopm … polkit …") appears at every login, is truncated ("polic…") and never expires | `session.py:1365-1373`; Luna Mako style has no `default-timeout` (`notification_prefs.py:111-116`) |
| D-S6 | P | [19] | If the locker dies, the session stays locked on a black screen with no hint and no automatic relaunch (secure, but a dead end) | swayidle/`ricebowl de lock` start swaylock once (`session.py:1219-1222`, `lock.py`) |
| D-S7 | P | [01] | A `.desktop` file on the desktop is shown by file name "thunar.desktop" with a generic icon | desktop layout uses the file name, not `Name=`/`Icon=` |

### 2.4 Start menu

| ID | Sev | Frame | Defect | XP behaviour |
| --- | --- | --- | --- | --- |
| D-M1 | P | [02], [03] | Every program in MFU and All Programs has the same generic glyph; Internet/E-mail use a folder | 32 px app icons left, 16 px in All Programs. Task buttons already resolve icons (`app_icons.rs`, used only at `main.rs:11659-11665`) |
| D-M2 | P | [02] | Opening Start with the pointer pre-highlights "Internet" (disabled, grey text on blue: unreadable) | no selection until hover or arrow key |
| D-M3 | P | [04], [05] | Classic and XP structures are mixed: right column already has My Documents/My Pictures/My Music, the "Eigene Dateien ▸" flyout repeats them; "Systemsteuerung ▸" repeats Systemsteuerung | XP: My Documents opens the folder; only My Recent Documents is a flyout; Control Panel is a link (menu mode optional) |
| D-M4 | F | [02] | "Hilfe und Support" and "Suchen" share one icon; right-column entries of the first group are not bold; header has square corners | XP: distinct icons, bold first group, rounded top corners |
| D-M5 | P | [03] | All Programs auto-opens the first category ("Zubehör") without hover | XP opens a category only on hover/arrow |
| D-M6 | F | [02] | "Benachrichtigungen" row is not XP (known, gates RicePop) | — |

### 2.5 Taskbar, tray, balloons

| ID | Sev | Frame | Defect | XP behaviour |
| --- | --- | --- | --- | --- |
| D-T1 | P | [08], [14] | Titles and balloon titles render regular weight with wide letter spacing (Tahoma requested, absent here, fallback not bold). With `fonts-wine` installed GTK/labwc use Tahoma but RicePlate stays on Liberation Sans (`start_fonts.rs:6, 69`): two typefaces on one screen | Tahoma 8 pt UI, Trebuchet-style bold titles |
| D-T2 | P | [06] | Balloons stay on top of the tray popups and hide the volume card | balloon and popup never overlap; popup wins |
| D-T3 | P | [14] | Balloons: no icon, no close button, no tail to the tray icon, critical = normal look, no timeout | XP balloon: tail, icon, ✕, auto-hide ~10 s |
| D-T4 | F | [01] | Quick Launch icons drawn as raised buttons; no grip/separator before the task area | flat 16 px icons, dotted grip |
| D-T5 | F | [06] | Clicking the clock opens a large flat blue month panel | XP: tooltip on hover, "Date and Time Properties" on double-click |
| D-T6 | F | [01] | Start "seal" uses four red/green/blue/yellow tiles that read as the Windows flag | AGENTS.md: original artwork only (decision O-6) |
| D-T7 | F | [07] | Thunar icon resolves to a hammer glyph | real app icon |

### 2.6 Menus, dialogs, windows

| ID | Sev | Frame | Defect | XP behaviour |
| --- | --- | --- | --- | --- |
| D-W1 | P | [09] | Desktop menu has a blue "Desktop" title, 28 px rows, no separators, flat "New Folder / New Text Document" | no title, ~18 px rows, "Neu ▸" submenu, separators |
| D-W2 | P | [09] | Task menu has no icons, no bold default, first row pre-highlighted | XP system menu with glyphs, bold "Schließen" |
| D-W3 | F | [12], [13] | Turn Off / Log Off do not dim the desktop; buttons are grey, not yellow/red/green | XP fades the screen to grey behind the dialog |
| D-W4 | P | [11] | Run dialog: "Open:" label is half hidden behind the entry; developer wording ("No shell expansion", "Executes a command directly as your user"); no history; blue filled buttons | XP Run wording, combo with history, Browse… |
| D-W5 | F | [10] | Alt+Tab is a text list with a raised preview window | XP: 32 px icon grid, title underneath (platform limit, §4) |
| D-W6 | F | [07], [08] | Flat title colour, generic window-menu glyph instead of the app icon | platform limit on labwc 0.7 (§4) |
| D-W7 | P | [07] | RiceHub-Luna folder icons sit inside blue rounded tiles in Thunar | plain yellow folders |
| D-W8 | F (re-scoped 6 December) | [18] | Lock screen is a blue field with a swaylock ring: no user tile, name, clock or hint. **Fixed in software 6 December (P2-10 status line):** account name and avatar tile, "Computer locked" line, key hints, ring over the avatar; still no clock | XP "Welcome" style user tile |

### 2.7 Control Panel (GTK) versus shell

| ID | Sev | Frame | Defect |
| --- | --- | --- | --- |
| D-C1 | P | [15] | Developer subtitle "Real Linux settings · changes are applied only when confirmed"; title "Control Panel · RiceBowl Luna" (task button truncates at "·") |
| D-C2 | P | [15]–[17] | Left task pane repeats every category as a flat list and is clipped at the bottom; XP uses a blue gradient pane with "Switch to Classic View" and "See Also" boxes |
| D-C3 | P | [16], [17] | Pages are long settings forms with full-width combo boxes ("Pointer speed 0.0", "Keyboard repeats per second 25"), not XP property sheets with tabs |
| D-C4 | P | [17] | Mouse/keyboard, appearance and power say "applies at next login" |
| D-C5 | F | [15] | "Display" in the task pane uses the printer icon |

## 3. Workflow matrix (daily use)

Legend: **W** works (software path exists, headless test where noted) ·
**F** works with friction · **M** missing · **U** unverified on hardware
(applies to every row; marked only where hardware is the main unknown).

| Workflow | State | Evidence | What is missing / friction |
| --- | --- | --- | --- |
| Log in (SDDM) | F/U | `packaging/wayland/ricebowl-native.desktop`; first-login Luna (`session.py` `FIRST_LOGIN_RECIPE`) | Entry is still "RiceBowl (Native Wayland Preview)"; SDDM listing untested; scale 1 at login (D-H1); setup balloon every login (D-S5) |
| Start apps | F | Start MFU, All Programs, pins, search | generic icons (D-M1); no launch feedback |
| Files, trash | F | Recycle Bin → `gio open trash:///` (`luna_places.rs:58-64`); desktop Delete → Gio trash | "My Computer" opens `/` (`luna_places.rs:66-69`), no drive view; depends on an installed GVfs file manager |
| Wi-Fi with password | F/U | tray list (`luna_popups.rs`), Control Panel join with password (`settings.py:1473`) | tray says "a password may be needed: use Network Connections" (`luna_popups.rs:324`); re-auth relies on nm-applet's secret agent; nm-applet `--indicator` adds a second network icon next to the native one (`session_services.py:24-26`) |
| Bluetooth pairing | F/U | blueman-applet started when installed (`session_services.py:27-28`) | no native pairing UI or tray icon; blueman look is not Luna |
| Audio devices | F/U | volume card, Control Panel sound (`audio_devices.py`) | no output switch in the tray card; mic-mute key unbound |
| Brightness | F/U | keys → `brightnessctl` (`resources/labwc/rc.xml:31-36`); OSD polls sysfs every 800 ms (`main.rs:1665-1670`) | no slider anywhere |
| Display / scaling | M (B) | D-H1…D-H5 | persistent scale and sharp rendering missing |
| Keyboard, layout | F | `keyboard_layout.py` follows system layout | no indicator/switcher; region page changes the **system** layout via `localectl set-x11-keymap` (`daily_settings.py:239-256`), which also affects XFCE and the login screen |
| Touchpad / TrackPoint | F/U | `preferences.py:176-194` | next login only; one speed for both; no disable-while-typing |
| Touchscreen | F/U | labwc emulates pointer for non-touch surfaces (`/opt/labwc-sg5-src/src/input/touch.c:72-149`, 0.7.2 source; 0.7.1 to verify) | RicePlate has no touch handling (no `wl_touch` use): no long-press menu, small targets |
| Pen | U | labwc tablet support (`src/input/tablet.c`) | no RicePlate handling; untested |
| Rotation / tablet mode (Yoga) | M | no `iio-sensor-proxy` use in `macrice/de` or RicePlate | no auto-rotate, no on-screen keyboard |
| USB drive | M | no udisks code anywhere | no automount notification, no "Open" balloon |
| Printing | F/U | Printers page (`lpstat`), Start row enabled only with CUPS | adding printers needs `system-config-printer` |
| Screenshots | F | Print → `de shot --clipboard` (`rc.xml:16-21`, `capture.py:11-33`) | clipboard only, no file, no feedback |
| Clipboard | W | labwc + native `wl_data_device` | no history by default |
| Notifications | F | Mako Luna balloons (`notification_prefs.py:107-116`) | D-T2, D-T3, D-S5 |
| Suspend / resume / lid | W/U | Turn Off dialog via logind; swayidle `before-sleep` lock; lid via logind or inhibitor (`energy_policy.py:102-118`) | idle suspend 30 min on AC and battery alike; untested on hardware |
| Battery | W/U | sysfs + UPower `WarningLevel` watcher (`battery_watch.py`) | needs `gdbus`/`notify-send`; untested |
| Lock | F/U | Ctrl+Alt+L / Start Lock; Luna swaylock colours | idle lock fixed at 600 s (`session.py:1220`); D-S6; D-W8 |
| Log off / shut down | R | dialogs + `app_close` | D-S1 data-loss risk |
| Updates | F/U | `mintupdate-launcher` / `update-notifier` started when installed | tray visibility on Wayland unverified |
| Default apps | M | Start reads `mimeapps.list` | no page to change browser/mail/terminal; Terminal fixed to `foot` in base binds |
| App theming | F | GTK3 Luna via session-only env (LX2) | GTK4/libadwaita default look; Firefox draws CSD tabs; Ubuntu's snap Firefox cannot see the session-private theme dir (unverified) |
| Multi-monitor | F/U | mirror panels, hotplug | layout not persisted (same as D-H1) |
| Autostart | M | no XDG autostart runner; `ricebowl-session.target` only `PartOf=graphical-session.target` | user autostarts (cloud sync, chat) never start |
| Crash recovery | F | Waybar rescue on panel crash; logout/login fix `b492e8c2` | locker crash dead end (D-S6) |
| Performance / RAM | W | settled PSS 25 s after login, no apps, headless 1280×720: labwc 27.4 MB, Python supervisor 29.7 MB, riceplate-native 22.5 MB, mako 6.6 MB, swaybg 3.4 MB, total 92.6 MB | Python supervisor is the largest shell process; no audio server here, so `pactl` is respawned every 5 s (`main.rs:1671-1691`) |

## 4. Platform limits (labwc 0.7.x) and what would solve them

| Limit | Seen in | labwc 0.7.1 | Newer labwc | Small helper possible? | Recommendation |
| --- | --- | --- | --- | --- | --- |
| Release-only Super (tap Super = Start, Super+key = shortcut) | [26] | no `onRelease`; binds fire on press | release binds exist in newer upstream labwc (verify the first version before relying on it) | No: a global key-release watcher needs evdev access (`input` group), a security regression | keep Ctrl+Esc; mask conflicting defaults now (P0-3); decide the labwc path (O-2) |
| Title gradient, button size/spacing | [08] | one flat colour, fixed 26 px slots | newer upstream labwc added Openbox-style gradients and button geometry keys (verify version) | No (labwc draws SSD) | accept flat title until a newer labwc is available |
| App icon in the titlebar | [08] | not available | newer upstream has a window-icon button (verify) | No | accept |
| Alt+Tab icon grid | [10] | text list only | newer upstream adds icon/thumbnail styles (verify) | **Yes**: bind A-Tab to a RicePlate switcher (layer surface with exclusive keyboard, foreign-toplevel list, activate on Alt release from `wl_keyboard.modifiers`) | **P2-9 deferred (2026-12-03)**: Alt+Tab stays labwc's compositor-owned text list so switching stays reliable |
| Window move/size from the task menu | [09] | no foreign-toplevel move/size | — | No | keep omitted |
| Taskbar flash (urgency) | — | no urgency in `zwlr_foreign_toplevel` | — | No | document |
| Live window thumbnails on taskbar buttons (XP/Vista previews) | audit item 14 | **not possible.** Verified 7 December with `wayland-info` on the running compositor (labwc 0.7.1 and the 0.7.2 pin, both on wlroots 0.17): globals include `zwlr_foreign_toplevel_manager_v1` v3, `zwlr_screencopy_manager_v1` v3 and `zwlr_export_dmabuf_manager_v1` v1; there is **no** `ext_foreign_toplevel_list_v1`, `ext_image_copy_capture_manager_v1`, `ext_image_capture_source_manager_v1` or foreign-toplevel capture source. Screencopy and export-dmabuf name an output (screencopy also a rectangle of it), never a toplevel, and the foreign-toplevel handle carries no geometry, no buffer and no urgency state | `ext-image-copy-capture` + `ext-foreign-toplevel-image-capture-source` are, to the best of our knowledge, wlroots 0.19 features that a labwc built on it could expose (from memory, **not verified here**; 24.04 ships wlroots 0.17, so it would be a packaging lane like the labwc upgrade above) | **Not honestly.** A region cut from the output composite would show whatever covers the window (other windows, the panel, the card itself), nothing for a minimized window, and needs window geometry the protocol does not give; a per-client capture would need a custom compositor | **Done 7 December as an information card**, not a thumbnail: full title, icon, real state, window count and per-window rows (`task_preview.rs`). The smoke `luna-task-preview` fails if a labwc ever offers a per-toplevel capture protocol, so this row is revisited then |
| Output scale at login | [20] | no output config in rc.xml | newer labwc reads no output config either; kanshi/wlr-randr is the usual tool | **Yes**: apply the saved exact-match layout with `wlr-randr` before the panel starts | P0-2 |
| Screen dim behind Turn Off | [12] | — | — | **Yes**: an overlay layer surface | P2-3 |
| XP lock screen | [18] | swaylock options plus a rendered per-output backdrop (6 December, P2-10); no clock | — | Yes, but a new ext-session-lock client is security-critical | O-10 (swaylock kept) |
| Switch User | [13] | — | — | needs a display-manager API; SDDM offers none we can rely on | keep omitted |
| CSD apps (GTK4, libadwaita, browsers) | [07] | cannot be styled | same | No | document; Firefox "title bar" option gives SSD |
| Title-bar gradient (XP Luna blue gradient) | [08] | flat colour only | newer upstream only (verify) | No | documented limit, no gradient claimed |
| Windows after an output scale change | — | windows keep their logical size and position; labwc does not re-fit them | — | Not without a custom window manager | documented limit: move/resize a window that ends up off-screen (Super model: see O-2, press-fired on 0.7.1) |

Ubuntu 24.04 ships labwc 0.7.1 on wlroots 0.17. Newer labwc releases need a
newer wlroots, so an upgrade means packaging labwc **and** wlroots for 24.04.
That is a packaging lane, not a fork, and must stay optional (O-2).

## 5. Roadmap

Rules for every package: opt-in Luna/native session only; XFCE untouched; no
global defaults changed; `[skip ci]` commits; local CI receipt per
`docs/de-integration-governance.md`; labwc smokes on 0.7.1 (and 0.7.2 where the
compositor matters); a capture at 1280×800 and at 2560×1440 scale 2 and 1.5 for
every visible change; no hardware claims. "Glue" in a hotspot file
(`main.rs`, `session.py`, `settings.py`, `recipes.py`) is a handoff to the
integration lane, as the governance contract requires.

**Lanes** (chosen so lanes in the same phase do not edit the same files):

* **R** Rust render core: `main.rs` surface/buffer code, `raster.rs`,
  `text_render.rs`, `panel_chrome.rs`, `luna_chrome.rs`.
* **U** Rust Luna UI modules: `luna_start.rs`, `native_menu.rs`,
  `luna_dialog.rs`, `luna_popups.rs`, `task_menu.rs`, `desktop_context.rs`,
  `panel_tooltip.rs`, `calendar.rs`, `ui_language.rs`.
* **S** Python session: `session.py`, `lock.py`, `app_close.py`,
  `energy_policy.py`, `luna_hotkeys.py`, `notification_prefs.py`,
  `session_services.py`.
* **C** Control Panel: `settings.py`, `daily_settings.py`, `display_presets.py`,
  `display_restore.py`, `wayland_displays.py`.
* **A** Assets and recipe: `examples/wayland/xp-luna-columns.json`,
  `assets/icons/RiceHub-Luna-Icons`, `assets/themes`, artwork scripts,
  packaging.

### Phase 0: must-fix blockers for daily use

| WP | Lane | Size | Depends | Scope and files | Linux backend | Tests | Acceptance |
| --- | --- | --- | --- | --- | --- | --- | --- |
| **P0-1 Sharp shell at any scale** | R | L | — | Render panel, desktop, tray popups, task menu, tooltips, OSD, dialogs and RicePop at the preferred buffer scale: integer via `wl_surface.set_buffer_scale`, fractional via `wp_fractional_scale_v1` + `wp_viewporter` (already used for Start). Hit geometry stays logical. Files: `main.rs` (surface creation, `scale_factor_changed`, buffer sizing), `raster.rs`, `text_render.rs`, painters' scale parameter | wl_output scale, fractional-scale-v1 (labwc 0.7.1) | Unit: buffer size = ceil(logical × scale) for 1, 1.25, 1.5, 2; hit tests unchanged. Smoke `luna-hidpi`: 2560×1440 at 2 and 1.5, click Start/task/tray/desktop at logical coordinates. Capture: edge-sharpness metric on taskbar text (fail if below the 1× reference) | [21]–[24] re-captured with no soft shell text; same pointer coordinates work at every scale; PSS increase measured and recorded |
| **P0-2 Scale and layout survive login** | C (+S glue) | M | — | When the connected outputs match a saved layout exactly (names, modes available), apply it with `wlr-randr` before the panel starts, without the 18 s prompt; keep the prompt for first apply and changed hardware. First-login hint for panels ≥ 180 ppi suggesting 1.5× or 2×. Files: `display_presets.py`, `display_restore.py`, `wayland_displays.py`; hook in `session.py:85-115` (handoff) | `wlr-randr`, EDID physical size from `wlr-randr --json` | Unit: exact match / mismatch / missing tool; ppi calculation. Smoke: saved 2560×1440@1.5 applied at full-login start; mismatched output untouched | Owner's panel logs in at the saved scale with no dialog; a new monitor still gets the guarded trial |
| **P0-3 Keyboard collisions** | S | S | — | In the Luna rc mask labwc defaults that steal app keys or conflict with the press-fired Super: `A-Left/Right/Up/Down` (MoveToEdge), `W-a`, `W-Left/Right/Up/Down`, `W-Return` (or re-key to Ctrl+Alt like the other Super binds). Verify that Start takes keyboard focus on Super so the next key goes to Start search, not to the app. Files: `luna_hotkeys.py`, tests | labwc `None` action | Unit: every default key masked/re-keyed, restore on disable. Smoke (extend `smoke_luna_hotkeys.sh`): Alt+Left reaches a foot client unchanged; `wtype -P Super_L -k l` puts "l" in Start search, not in the app | [25]/[26] scenarios pass; other rices keep labwc defaults |
| **P0-4 Real "close windows" before Log Off / Turn Off** | U (+R glue) | M | — | Replace SIGTERM with a foreign-toplevel `close` request per window (the same as clicking ✕), wait (bounded), then show "Waiting for: Text Editor" with Cancel / End now; SIGTERM only after "End now". Files: new `window_close.rs`, `luna_dialog.rs`, small IPC verb in `luna_desktop_ipc.rs`; `app_close.py` calls it | `zwlr_foreign_toplevel_handle_v1.close` | Unit: state machine (all closed / one refuses / timeout / cancel). Smoke: a GTK3 test app with unsaved state shows its own save prompt and blocks log off; "End now" proceeds | No app loses unsaved work silently; `app_close.py:4-5` comment corrected |
| **P0-5 Truthful Appearance and Power pages** | C | S | — | Offer shipped presets (`xp-luna-columns`) in Appearance; show the *running* rice (`RICEBOWL_DE_RECIPE`) separately from the next-login choice. Power: disable the screen-off choice with the reason when `wlopm` is missing; add "Lock after" (replaces the fixed 600 s). Files: `settings.py:2629-2660, 1877-1906`, `energy_policy.py` (new `lock_s` field, migration) | `shutil.which("wlopm")`, energy.json | Unit: first-login Luna shows "XP Luna (running)"; selection round-trip; energy schema migration. GTK labwc page test | [17]/[16] re-captured truthful |
| **P0-6 Balloons that behave** | S | S | — | Luna Mako style gets `default-timeout=10000` (critical: none), a Mako `layer` below the layer RicePlate uses for tray popups (choose the pair that works on 0.7.1 and verify with a capture); setup notice only when the missing-tool set changes (owner-private state file); full text in the Control Panel instead of a truncated balloon. Files: `notification_prefs.py`, `session.py:1360-1375` (handoff) | Mako 1.8/1.11 keys | Unit: config keys parse on 1.8 and 1.11; notice once. Smoke: balloon gone after timeout; volume card above balloon | [06] without overlap; no balloon at the second login |
| **P0-7 Wi-Fi password from the tray** | U | M | P0-1 (rendering API) | Selecting a secured network in the tray card opens a Luna password field (existing text-input path from Run), connects through NetworkManager with the secret passed on stdin, shows connecting/failed/connected. Hide nm-applet's duplicate SNI icon only if the owner decides so (O-8). Files: `luna_popups.rs`, `system_status.rs` | `nmcli --ask` / `passwd-file` on a private fd; never argv | Unit: secret never in argv; states. Smoke with a fake `nmcli` recording stdin | joining WPA2 needs no Control Panel |
| **P0-8 Locker relaunch** | S | S | — | If swaylock exits non-zero while the session is locked, relaunch it (bounded), so the user sees a password field instead of black. Files: `lock.py`, supervisor block in `session.py` (handoff, after P0-6) | ext-session-lock: a new client may lock an abandoned locked session | Smoke: kill swaylock → new swaylock maps within 2 s; unlock never bypassed | [19] scenario recovers |

Status (lane C):

* 2026-12-01 **P0-5**: Appearance shows "Running now: XP Luna (running)"
  (from `RICEBOWL_DE_RECIPE`) separately from the next-login choice (default
  XP Luna when nothing is saved), offers `xp-luna-columns`, and can save an
  explicit Classic over the Luna default. Power adds "Lock the computer after"
  (`lock_s`, replaces the fixed 600 s in `session.py`), separate plugged-in and
  on-battery timers (O-12 defaults: battery 5 min screen off / 15 min standby,
  AC 15 min / never; chosen by power source at login) and disables the
  screen-off choices with the reason when `wlopm` is missing. `energy.json`
  is now versioned (schema 2); a schema-1 file keeps custom values and moves
  untouched 15/30 minute defaults to the new ones. Tested: unit tests
  (`tests/test_p0_lane_c_truthful_pages.py`) and the GTK page test under real
  labwc 0.7.1 (`tests/test_lane_c_pages_labwc.py`). Open: captures [16]/[17]
  re-taken truthful; no hardware claim.
* 2026-12-01 **P0-2**: `session._apply_saved_displays` re-applies the saved
  layout with `wlr-randr` before the panel starts when the connected enabled
  outputs match the saved ones exactly (names, saved modes advertised), with no
  18 s prompt; changed hardware, no tool or a failed apply (rolled back) leaves
  outputs untouched, the optional guarded trial remains the fallback. Panels
  >= 180 ppi (EDID size from `wlr-randr`) still at scale < 1.5 get a one-time
  notification and a Display-page hint suggesting 1.5x or 2x (never applied;
  the answer is remembered, O-11). Tested: unit tests as above and the smoke
  `tests/test_p0_2_login_display_smoke.py` (labwc 0.7.1 headless, saved
  2560x1440@1.5 applied at login start, mismatch and empty untouched). Open:
  owner's physical panel (P3-2); a new monitor is only offered the guarded
  trial from the Display page, not at login.

Status (lane R):

* 2026-12-01 **P0-1**: every XP Luna shell surface (taskbar and output
  mirrors, desktop icons/files/widgets, tooltip, task menu, desktop and file
  menus, tray cards/menus, calendar, OSD, Luna dialogs, RicePop in the menu
  surface) now binds `wp_fractional_scale_v1` + `wp_viewporter` and attaches
  a `ceil(logical × scale)` buffer (integer `set_buffer_scale` fallback,
  new `surface_scale.rs`). Painters keep logical coordinates; `raster`,
  `luna_chrome`, `style_art` (fonts re-rasterized at the scaled size) and the
  icon blits map them onto the buffer, so hit geometry is unchanged. Other
  rices stay 1:1 byte-for-byte; the empty-desktop rubber-band canvas and the 8x8
  keyboard-focus marker stayed 1x buffers (made scale-aware on 6 December, see
  D-H2). Tested: Rust unit tests (buffer sizes at 1,
  1.25, 1.5, 2; seamless tiling; scaled glyphs/capsule/task menu are
  re-rasterized; panel hit lists identical at every scale), new local CI step
  `luna-hidpi` (`scripts/smoke_luna_hidpi.sh`, labwc 0.7.1, 2560×1440 at 2 and
  1.5: Start, task-menu Minimize, tray volume, desktop icon and desktop menu at
  logical coordinates; clock edge metric 106/95 vs 111 at 1x and 41/54 for
  the old upscaled buffer; desktop label 198/206 vs 194), and luna-start-menu,
  -flyouts, -taskbar-menu, -tray-popups, -desktop-pointer still pass on 0.7.1.
  Settled PSS (25 s, 2560×1440): 1x unchanged (≈19.1–20.0 MB both), 2x
  19.6–20.0 → 24.7 MB (+≈5 MB, larger SHM buffers), 1.5x 19.1–19.7 → 21.7–22.2
  MB. Re-captured frames [21]–[24] (headless smoke, not a full login):
  `docs/evidence/luna-p01-hidpi-20261201/`. Open: theme icons are
  limited by the art the theme ships (6 December: sizes are now chosen
  at the physical size, see D-H2/D-H3; creator PNG art stays resampled); 0.7.2
  not run for this step; no physical-device check (P3-2).

* 2026-12-06 **P0-1 steps 4 and 5 (HiDPI icon sharpness, Start on
  `SurfaceScales`)**, two commits on top of `3f17c540`: icon art at the
  physical size and the Quick Launch pixel-grid fix (details and measurements
  in D-H2/D-H3 and audit item 1), then the Start menu surfaces moved from
  their own `layer.scale120` path onto the shared registry (pure refactor:
  Start captures at 2, 1.5 and 1.25 are pixel-identical before and after).
  Gates: `cargo test` (859 pass), `cargo fmt --check`, `cargo clippy
  --all-targets -D warnings` on 1.88.0; clean-container local-CI steps
  `rust-build`, `sg1-status`, `native-smoke`, `luna-start-menu` (0.7.1 and the
  0.7.2 pin), `luna-taskbar-menu`, `luna-desktop-pointer` and `luna-hidpi`
  (labwc 0.7.1, scales 1.25, 1.5, 2 against the 1x reference) all PASS, and `smoke_luna_tray_popups.sh` passes in the container with the host-built binary, on
  the exact commit of the refactor (`a974bae3`, scratch-clone run, no receipt
  committed; `complete=false`). Not done: `luna-hidpi` on 0.7.2 (its Start
  close and tooltip step fails at the parent commit already; diagnosed as a
  keyboard-focus leave that closes Start, independent of the scale, see
  D-H3; the `quick` region itself measures 99% at 2 on 0.7.2), any pixel
  measurement of theme-icon task buttons or SNI icons, and the real
  2560x1440 panel.

* 2026-12-06 **`luna-hidpi` and Start toggle on labwc 0.7.2: root cause and
  fix.** The failure was neither the scale nor a leave "right after opening".
  `WAYLAND_DEBUG=1` traces of `riceplate-native` under 0.7.2 and 0.7.1 show
  that Start opens and keeps the keyboard (`wl_keyboard.enter` on the menu) on
  both. The difference is the second click on the Start button: 0.7.2 gives
  the pressed on-demand taskbar the keyboard BEFORE it sends the button
  (`leave(menu)`, `enter(taskbar)`, then `button`); 0.7.1 does not move the
  keyboard on a press at all. RicePlate closes the menu on a keyboard leave
  and then handled the press as a toggle, so the click that should close Start
  closed and immediately reopened it (trace: `menu trace hide`, then `Luna
  pointer button`, then `menu trace show`), and the tooltip step never saw a
  closed Start. Cause on the compositor side: labwc 0.7.2 NEWS "Overhaul the
  logic for giving keyboard focus to layer-shell clients" (PR #1599) and
  `cursor_button_press()` calling `layer_try_set_focus()` for a press on a
  layer surface with keyboard interactivity (read in the pinned source). It is
  not caused by the Exclusive fallback of commit 398995f2 (that is armed only
  for a keyboard-opened menu; no `requesting Exclusive` line appears in these
  runs) and not by the scale. Fix (RicePlate, `input_core::
  press_ends_focus_dismissal`, `main.rs` Start press): a Start press within
  150 ms of a compositor focus-loss dismissal of the menu is the closing
  click and does not toggle again. Regression gate: `luna-start-menu` now
  holds a virtual keyboard (without one the seat has no keyboard focus and the
  race cannot happen, which is why that smoke never saw it) and asserts that a
  second click on Start closes and does not reopen it at all four modes; it
  fails on the unfixed binary under 0.7.2 (shows 1 -> 2) and passes on 0.7.1
  and 0.7.2 after the fix. Gates, clean-container (nspawn `rbci`, scratch
  clone, no receipt committed): `luna-hidpi` PASS on 0.7.1 and on the 0.7.2
  pin at scales 2, 1.5 and 1.25; `luna-start-menu` PASS on both;
  `luna-hotkeys` completes on both. Not covered: the same leave-then-toggle
  order for other panel toggles (calendar on non-Luna rices, tray overflow
  popup) is not changed or tested; no physical-device check.

* 2026-12-07 **Taskbar window previews (audit item 14): live thumbnails are a
  platform limit; an honest information card was built instead.** Established
  first, not assumed: `wayland-info` on the running labwc 0.7.1 and on the
  0.7.2 pin (both wlroots 0.17) lists `zwlr_foreign_toplevel_manager_v1`,
  `zwlr_screencopy_manager_v1` (output / output rectangle) and
  `zwlr_export_dmabuf_manager_v1` (output), and **no**
  `ext_foreign_toplevel_list_v1`, `ext_image_copy_capture_manager_v1` or
  per-toplevel capture source, so no protocol can give the pixels of one
  window (details in the §4 row and in
  `docs/evidence/luna-taskbar-preview-20261207/`). Built: the Luna taskbar
  button card (`task_preview.rs`, tooltip layer in `main.rs`): icon, full
  title, real state, "N windows" with per-window rows, on hover and on
  keyboard focus, EN/DE through the catalog, scale-aware, event-driven (one
  shot timers; a title/state event re-renders an open card; closing a window
  or leaving drops it). No urgency/"needs attention" state is shown: the
  protocol has none. Gates: `cargo +1.88.0 test` (885 pass, 7 new), `fmt
  --check`, `clippy --all-targets -D warnings` clean; new local CI step
  `luna-task-preview` (labwc 0.7.1 en + de, 0.7.2 en: hover, title change
  while open, minimized, two-window group, close under the card, Tab /
  Shift+Tab / Escape, scale 2 buffer, CPU 0 ticks in 3 s with the card open,
  PSS +4..+12 kB over 12 open/close cycles) PASS on commit `438e2b7a`,
  subset receipt `complete=false`. Also re-run directly in the same root on
  labwc 0.7.1 and PASS: `luna-taskbar-menu`, `luna-hidpi`, SG1 stages
  `windows panelnav quick kbfocus`. Not verified: scale 1.5 / 1.25, a second
  output, RTL titles, a screen reader (the card is not an AT-SPI node),
  physical keyboard/touch, labwc on newer wlroots.

* 2026-12-07 **Interaction states captured and dialog polish (audit items 5
  and 9).** Real captures of hover / pressed / keyboard focus / disabled for
  Start, Quick Launch, task buttons, status icons and the Turn Off, Log Off
  and Run dialogs, from headless labwc 0.7.1 at scale 1 and 1.5 (dialogs also
  in German), method and frames in `docs/evidence/luna-states-20261207/`
  (`scripts/capture_luna_states.sh`). Found and fixed in our code: the
  lowercase-"x" close glyph (now an original drawn close box with its own
  `Hit::Close`, hover and pressed state, so Cancel no longer lights up for it);
  one shared button painter with default / hover / pressed / dotted-focus /
  disabled states for every dialog button (cream for all, the Run family used
  blue), a pressed state and anti-aliased edges on the Turn Off tiles; the
  disabled reason shown at once when every action is disabled; the Run "Open:"
  label sitting under its field; **a real taskbar bug: the keyboard focus ring
  only survived the first Tab** of a panel lease (a throttled redraw painted
  with `focused_panel` already restored; the lease now owns the ring) **and
  Tab onto network, volume, battery or the clock drew no ring at all** (now
  drawn, Luna only); a lighter active-task hover. The audit's "dim overlay not
  visible" was stale: the scrim is drawn (also over the panel); it lifted a
  dark desktop to 17% grey, so it is 0x40 grey at 47% now, and
  `luna-power-dialog` asserts it. Gates: `cargo +1.88.0 test` (891 pass, 6 new
  tests, 1 changed), `fmt --check`, `clippy --all-targets -D warnings` clean;
  clean root `rbci`, labwc 0.7.1, exact commit `c89bf0cc`, subset receipts
  `complete=false` (`local-ci-subset/` in the evidence directory):
  `luna-power-dialog`, `luna-close-windows`, `luna-task-preview`,
  `luna-hidpi`, `sg1-interaction` (panel keyboard stages) and `luna-start-menu`
  PASS. **Left open (listed in the evidence README):** tray icons have no hover
  or pressed look (XP's do not either); Start hover is subtle; dialog frames
  are flat rectangles (no rounded XP title bar or frame shadow); tile glyphs
  are still jagged at 1x; the scrim cannot desaturate and was only seen over a
  black desktop and a dark window (the harness paints no wallpaper). Not
  verified: the 0.7.2 pin for these captures, scales other than 1 and 1.5, a
  second output, physical hardware, touch/pen, a screen reader.

* 2026-12-07 **Performance measured (audit item 19): startup, idle PSS/CPU/wakeups,
  interaction latency, 5 runs per configuration.** New harness
  `scripts/measure_luna_perf.py` (+ `examples/luna_latency_probe.rs`, a virtual-pointer
  and wlr-screencopy latency probe; `tests/test_measure_luna_perf.py`), data and method in
  `docs/evidence/luna-perf-20261207/` (README, four JSON files plus three wakeup series,
  captures taken only inside the nested compositor). Configurations: headless pixman full
  login and headless nested in the `rbci` root, and a **nested labwc window on the laptop's X
  display with the Mesa GLES renderer** (private temporary HOME, autostart off); the
  owner's running XFCE helpers were sampled read only. Medians of 5 runs: taskbar painted
  1.09 s (headless full), 0.52 s (headless nested), 0.76 s (GPU window); idle PSS 67.1,
  62.3 and 108.7 MiB (Pss_Anon 27.8, 23.8, 45.9); idle CPU about 0.08 % of one core
  (differs about 2x between series: read as "far below 1 %"); XFCE helper set read only
  73.7 MiB and 0.50 % (not an equal-function comparison). Findings: **the Python session
  supervisor wakes 5.0 times per second** (`panel.wait(timeout=0.2)` in
  `_wait_with_idle_guard`) and is the top idle consumer and wakeup source (about 0.06 to
  0.08 % of a core; an event-driven wait was done later the same day, see the next entry);
  **labwc on the GPU window path is 79 MiB PSS vs 25 MiB on pixman** (not broken down);
  a read-only checkout without a bytecode cache inflates the supervisor by about 13 MiB
  and the first frame by about 0.2 s (pitfall, kept out of the data). Latency
  (injection to compositor output, one-frame resolution): tray volume popup visible
  within the first frame in 150/150 trials (about 16 ms); taskbar hover card 516 to
  520 ms (a deliberate 500 ms delay plus about 15 to 20 ms); **Start 31 ms (headless full,
  steady) but 43 to 46 ms in four of five runs under host load and 36 to 58 ms on the GPU
  window, so no single number or nested/pixman difference is established**; the first
  Start open of a session paints in two steps (about 47 to 66 ms). Host: ThinkPad i7-7600U,
  power profile `balanced` (unchanged), governor powersave, owner's session running
  (load 0.0 to 1.0). **Not measured:** battery/power, a bare-metal full-login session
  (DRM scanout), photon latency, cold-cache startup, real-service state (PipeWire,
  NetworkManager, UPower, polkit agent, Mint autostart entries), resident cost with
  applications open, long soak, XFCE latency/startup. Gates: `python3 -m unittest
  tests.test_measure_luna_perf tests.test_measure_luna_startup` (24 pass), `cargo +1.88.0
  clippy --example luna_latency_probe` and `rustfmt --check` clean.

* 2026-12-08 **Power Meter brightness slider works (owner report: always "N/A").**
  Only the volume card was ever given the backlight level, and its click, drag, wheel,
  key and update paths were volume-only too. Both cards now share one rule; the Power
  Meter slider drags horizontally. The earlier unit test set the level by hand, so it
  could not see this. Seen in a private session with a simulated backlight (open, click,
  drag, wheel, arrows, outside change); not yet seen by the owner on the real panel.
* 2026-12-07 **Quick Launch is the user's list (owner request).** Right-click (or the
  Menu key) on a Quick Launch button opens, moves, removes or restores the defaults; on
  a Start or search application it pins to Start or adds to Quick Launch; on a task
  button it adds or removes that application. The default folder button now opens the
  home folder in the file manager instead of the application search. Up to 10 buttons,
  saved owner-private in `~/.config/ricebowl/native-quick-launch.json` (delete it to go
  back). Also: closed folder windows no longer stay as zombie processes. Seen in a
  private headless session (add, remove, launch, panel restart, restore); not yet seen
  by the owner. `dnd.rs` still treats Quick Launch as no drop target.
  Local CI: `14cd3ae9` 20 PASS / 1 FAIL (`luna-pin-launch` still expected the old
  right-click), test extended and 3 PASS at `c168c270` (both receipts `complete=false`).
* 2026-12-07 **Start search finds every installed application (owner report: ZapZap
  missing).** The native scan skipped symlinked `.desktop` files, which is how Flatpak
  exports every app, and refused file names with spaces, `;`, `+` or non-ASCII letters.
  Links are now followed (still regular files only, same 64 KiB cap; a dangling link
  neither lists nor hides anything) and a desktop ID only refuses paths and control
  characters (also for pins and recents). Icons shipped only at 96-512 px are now found.
  Checked read-only against the owner's installed entries: 134 listed before, 150 after.
  Entries hidden by `NoDisplay`, `OnlyShowIn` or a missing `TryExec` stay hidden by
  design. Open: apps whose icon exists only in another system theme keep the generic
  glyph. Gates: cargo test 901 PASS, clippy and fmt clean; not yet seen by the owner.
* 2026-12-07 **Supervisor idle wakeups removed (audit item 19): event-driven wait.**
  `macrice/de/supervisor_wait.py` + `session.py` (live loop and `_wait_with_idle_guard`):
  one epoll set over pidfds (panel, swayidle/lock watcher, every background child), the
  signal wakeup fd, the live control socket, the output-watcher pipe, a
  `CLOCK_REALTIME` timerfd (`TFD_TIMER_CANCEL_ON_SET`, suspend/resume) and the next
  deadline; a 60 s backstop only repairs a missed notification. Every wake runs the
  same full pass the tick ran; the reasons the tick woke the loop and the fallback
  rules are listed in item 19 below. Measured on the headless full path (2 series x 5
  runs per side, interleaved, same binary, same conditions): supervisor wakeups 4.99/s
  to 0.00/s (0.01/s in a 150 s window = the backstop), whole-session idle CPU 0.083 to
  0.034 % of one core, supervisor +0.3 MiB PSS. **No energy saving is claimed** (context
  switches, not joules). Rollback: `RICEBOWL_DE_SUPERVISOR_POLL=1` (old tick), or revert
  the commit. Gates: `tests/test_de_supervisor_wait.py` (30 tests: real children,
  signals, descriptors, fallbacks, the real `shell()` live loop with a real control
  socket, output debounce and resume plumbing) plus the existing `test_de_session`
  suite unchanged; local CI subset at `8362fc14` (receipt
  `docs/evidence/local-ci/8362fc1472a1/`, `complete=false`, 12 PASS: session-unit,
  session-boot, sg1-window-recovery, sg1-status, native-smoke, luna-hotkeys,
  portal-crash-recovery, creator-teardown, shared-engine-smoke, luna-balloons-lock,
  sg4-imported-rices, rust-build). **Open:** a real suspend/resume of the laptop
  (the kernel's clock-set notification on resume is not exercised here), physical-device
  checks.

Status (lane U):
Status (lane U):

* 2026-12-01 **P0-4**: Log Off / Turn Off / Restart no longer SIGTERM first.
  `app_close.py` sends the new `close-windows` verb (private reply socket next
  to the panel socket) to RicePlate, which sends `zwlr_foreign_toplevel_handle_v1.close`
  to every window (new `window_close.rs`, a pure state machine), waits 6 s,
  then shows "Waiting for: <program>" with Cancel / End Now (`luna_dialog.rs`
  `CloseApps`, placed high, keyboard on demand so the program's own save prompt
  stays usable). Cancel aborts the request (no failure banner); SIGTERM is sent
  only after End Now; with no panel or window list nothing is signalled and the
  open programs block the request unless `--force`. The `app_close.py` header no
  longer claims SIGTERM makes editors ask to save. Tested: Rust unit tests (all
  closed / one refuses / timeout / cancel, IPC path confinement, dialog),
  `tests/test_app_close_windows.py`, and the local CI step `luna-close-windows`
  (`scripts/smoke_luna_close_windows.sh`, labwc 0.7.1 and 0.7.2: GTK3 app with
  unsaved state shows its own prompt and blocks Log Off; Cancel keeps it
  running; saving closes it without a signal; End Now alone ends it); the
  `luna-power-dialog` smoke still passes on 0.7.1. Open: windowless background
  processes are not waited on (they cannot show a prompt; logind ends them);
  Python GUI clients are not recognised by `app_close.open_apps` so End Now
  does not SIGTERM them (the session exit still ends them); no capture at
  scale 2/1.5 and no physical-device check.
* 2026-12-01 **P0-7**: selecting a secured Wi-Fi network with no saved NM
  profile opens a Luna network-key field (masked, Enter/Esc); the key goes to
  `nmcli --ask dev wifi connect` on stdin only (never argv/env/logs, stderr
  discarded, buffers zeroed); states connecting / "check the password" / connected
  come from the real result. Tray popups of the Luna rice are on the layer-shell
  OVERLAY layer, so `BALLOON_REQUIRE_CARD_ABOVE` now passes (default-on;
  negative control with Mako on overlay fails as it should; the check box was
  narrowed to the painted card). O-8: nm-applet's SNI item (`Id=nm-applet`) is
  filtered from RicePlate's tray when Luna's network icon is present; the
  process is untouched. Tested: unit (secret absent from argv/env of a real
  child recording stdin, layer, connect plan, SNI filter), `smoke_luna_balloon.sh`
  and `smoke_luna_tray_popups.sh` on labwc 0.7.1. Open: real `nmcli` is not
  installed here, so `--ask` on piped stdin and a real WPA join are untested
  (physical/NM check); a saved profile with a wrong key reports failure but
  does not re-prompt; no capture of the key field; `cargo clippy -D warnings` is
  red on the base (66 pre-existing errors, none in these files).
* 2026-12-01 **P1-9** (Lane U, code complete, physical checks open): the
  volume card is now 232x238 with a volume and a brightness column and an
  "Output device" radio list (`wpctl status` Sinks, `pactl --format=json` as
  fallback, `set-default`; real states Loading / unavailable / none found /
  switching / refused; default first, 4 shown). Brightness: slider, wheel and
  keys through `brightnessctl --class=backlight`, then logind `SetBrightness`
  over `busctl`; never below 1 %; "No backlight device" when absent. External
  changes come from kernel backlight uevents (netlink, one sleeping thread);
  only the fixture directory seam `RICEBOWL_BACKLIGHT_DIR` (no uevents) keeps
  the 800 ms poll. Bluetooth: Luna tray icon + card from BlueZ over `busctl`
  (power switch, connected devices, settings link, dimmed badge when off); the
  icon is removed at panel start when there is no adapter/bluetoothd and takes
  no space. Fn keys bound for Luna: `XF86AudioMicMute`, `XF86AudioPlay/Pause/
  Next/Prev/Stop` (playerctl), `XF86Bluetooth` and `XF86Tools` (Control Panel);
  each answers with an OSD built from the read-back state (mic muted/on,
  playing/paused, Bluetooth on/off) or the honest reason (no microphone,
  "playerctl not installed", "No player running", "No adapter"). Volume and
  brightness keys already had OSDs. Tested: unit (parsers, argv safety, rows,
  hits, paint, notices), `smoke_luna_tray_popups.sh` extended (new card
  geometry, honest unavailable states, three Fn-key notices) on labwc 0.7.1.
  Open: no real BlueZ, backlight, PipeWire or playerctl here, so BlueZ JSON,
  uevent delivery, logind `SetBrightness` and media-key readback are untested on
  hardware; Bluetooth state refreshes on open, on its key and on the 30 s
  status poll (no BlueZ signal subscription); airplane-mode (`XF86RFKill`/
  `XF86WLAN`) and `XF86Display` Fn keys are not bound (firmware/other owner),
  so "every X1 Yoga Fn key" is NOT yet met; a Bluetooth adapter plugged in
  after panel start shows no icon until the next panel start; no per-device
  connect/pair (P3-5).

Order: P0-3, P0-5, P0-6 first (small, independent lanes S/C), P0-1 and P0-2
in parallel (R and C), then P0-4 and P0-8 (session.py handoff after P0-6),
then P0-7 (needs P0-1's rendering changes merged).

Status (lane S):

* P0-3, 2026-12-01: done. Luna rc masks `A-Left/Right/Up/Down`, `W-a`,
  `W-Left/Right/Up/Down` (with `A-F3`) via `None`; `W-Return`/`W-l`/`W-space`
  stay re-keyed to Ctrl+Alt; disable removes every mask. Unit tests plus
  `smoke_luna_hotkeys.sh` on labwc 0.7.1: Alt+Left/Right reach a foot client
  as `ESC[1;3D/C`; Super then `l` goes to Start (Find view), not the app.
* P0-6, 2026-12-01: done except the balloon/volume-card order. Luna Mako gets
  `default-timeout=10000` (a saved RicePop timeout replaces it) and
  `[urgency=critical] default-timeout=0`; keys parse with real Mako (unit,
  also in the 1.8/1.11 subset). The setup balloon shows once per missing-tool
  set (`$XDG_STATE_HOME/ricebowl/setup-notice.json`, 0600; stderr still lists
  all). New `smoke_luna_balloon.sh` on labwc 0.7.1: balloon gone after the
  timeout, critical stays. **Open:** a Mako layer below the tray popups does
  not exist: popups are `Top`, Mako `top` and `overlay` both paint over the
  volume card, `bottom` is under the card but behind every app window. Needs
  lane U to move tray popups to `Overlay`; then run the smoke with
  `BALLOON_REQUIRE_CARD_ABOVE=1` (capture `xp-luna-balloon-under-volume.png`).
* P0-8, 2026-12-01: done for `ricebowl de lock` (idle, Ctrl+Alt+L, lock
  icon). `swaylock -f` now runs under a short-lived guard (`lock.guard_main`,
  child subreaper, no polling) that sees the daemon's real exit status and
  relaunches swaylock only after a signal or non-zero end while locked
  (max 5 per 60 s); exit 0 (authenticated unlock) ends the guard.
  `smoke_luna_locker.sh` on labwc 0.7.1: SIGKILL of the swaylock it started ->
  new Luna lock in 0.1 s, still locked; SIGUSR1 unlock -> no relaunch, guard
  gone. No `session.py` change was needed. **Open:** the suspend/Turn Off lock
  in `settings_backend.power_action` still uses an unsupervised `swaylock -f`.

### Phase 1: core comfort

| WP | Lane | Size | Depends | Scope and files | Backend | Tests | Acceptance |
| --- | --- | --- | --- | --- | --- | --- | --- |
| **P1-1 German everywhere** | U + C (+A) | L | P0 merged | One catalog per runtime: Rust `ui_language.rs` for every shell string (D-L1…D-L6), Python catalog for the Control Panel, recipe labels resolved by key, dates via a fixed German month/day table. XP-era terms per O-3 | `LANG`/`LC_MESSAGES` | Unit: no English literal in Luna UI paths under `de` (string-table test); widths fit (truncation test at 1024×768) | every frame of §2 re-captured German, no truncation |
| **P1-2 Start correctness** | U | M | P0-1 | App icons in MFU/All Programs (reuse `app_icons.rs`, add 32 px), no pre-highlight on pointer open, no auto-opened category, XP structure (My Documents opens the folder; only Recent Documents is a flyout; Control Panel a link), distinct Search icon, bold first group, rounded header, wider right column. Files: `luna_start.rs`, `native_menu.rs` | XDG desktop entries, icon themes (PNG) | Unit per item; `smoke_luna_start_menu.sh`/`smoke_luna_start_flyouts.sh` updated | [02]–[05] re-captured; keyboard walk unchanged |
| **P1-3 Desktop correctness** | A + U | M | P1-1 | Default icons per O-7; `.desktop` shows `Name=`/`Icon=`; desktop menu without title, XP rows/separators, "Neu ▸" submenu, "Symbole anordnen nach ▸". Files: `xp-luna-columns.json`, `desktop_context.rs`, `desktop_layout/*` | XDG desktop entries | Unit + `smoke_luna_desktop_pointer.sh` | [01]/[09] match XP structure |
| **P1-4 Live settings** | C (+S) | M | P0-5 | Input, repeat, taskbar, clock apply now: private rc.xml + `labwc --reconfigure`; RicePlate re-reads its private JSON. Separate TrackPoint/touchpad speed, disable-while-typing. Files: `settings.py`, `preferences.py`, `session.py` (handoff) | libinput via labwc rc | Unit; smoke: changed repeat rate measurable without re-login | no "next login" text except where unavoidable |
| **P1-5 Keyboard layout, session-only** | C + U | M | P1-4 | Layout list and switch key that apply to *this session only* (private rc `XKB_*` + reconfigure); taskbar "DE" indicator with menu; the system-wide `localectl` change only behind an explicit option (O-4) | XKB, labwc reconfigure | Unit; smoke: indicator toggles de↔us, `wtype` output changes | XFCE layout untouched by default |
| **P1-6 USB drives** | S (new module) | M | — | Watch udisks2 over D-Bus (event-driven), balloon "Wechseldatenträger erkannt" with Open/Eject; My Computer opens a drive view (`computer:///` when GVfs provides it) | udisks2, GIO | Unit with a fake bus; no polling | plug → balloon within 2 s (hardware check in P3-5) |
| **P1-7 Screenshots** | S | S | P0-6 | Print saves to `XDG_PICTURES_DIR/Bildschirmfotos/` and copies; balloon with Open; Alt+Print active window. Files: `capture.py`, Luna rc binds | grim, slurp | Unit; smoke file exists | visible confirmation |
| **P1-8 Touch, pen, rotation** | U + S | L | P0-1 | Long-press (500 ms) = right-click and larger hit slop on touch in RicePlate; auto-rotate from `iio-sensor-proxy` via `wlr-randr --transform` (opt-in, O-9); optional on-screen keyboard launch when installed | `wl_touch`, iio-sensor-proxy D-Bus | Unit: gesture state machine; smoke with a virtual touch device where available | usable Start/taskbar by finger (hardware P3-3) |
| **P1-9 Tray completeness** | U | M | P0-7 | Output device rows in the volume card, brightness slider, Bluetooth icon/card (BlueZ), mic-mute and media keys, event-driven backlight (udev) | wpctl/pactl, sysfs+udev, BlueZ D-Bus | Unit; tray smoke extended | all ThinkPad Fn keys do something visible |
| **P1-10 Defaults and autostart** | C + S | M | O-1 | Default-apps page (browser, mail, file manager, terminal via `mimeapps.list` and `x-terminal-emulator`); XDG autostart for `OnlyShowIn`/`NotShowIn`-filtered entries if O-1 says yes | XDG specs | Unit: filter matrix | user's own autostarts run (or a documented "no") |
| **P1-11 Single-instance Control Panel** | C | S | — | A second `--page` request re-points the open window | private socket | Unit + GTK test | one window |

Status (lane C, Phase 1):

* P1-1, 2026-12-02: done in software. One catalog per runtime: `ui_language.rs` (English msgid -> XP-era German per O-3, translated at the paint/AT-SPI boundary; fixed German month/weekday tables for clock tooltip and calendar; recipe desktop labels resolved by catalog key, custom labels kept) covers D-L1...D-L6 (desktop icons, task/desktop/file menus, tray popups and their service reasons, Turn Off/Log Off/Run/file dialogs, Start notes and AT-SPI names); `macrice/de/ui_catalog.py` covers the Control Panel (LC_ALL > LC_MESSAGES > LANGUAGE > LANG; exact, template and prefix lookup; one widget-tree pass per view; Luna search also matches German titles). D-L7 fixed: the Start split moves to 136 and the right column is 174 px, so bold "Zuletzt verwendete Dokumente" (140 px at 1024x768) fits; dialog buttons centre their measured label. Tests: string-table tests in Rust and Python (no untranslated UI literal in Luna/Control Panel sources under `de`), German boundary test, truncation test at 1024x768/1366x768/1920x1080 (`german_start_labels_fit_without_truncation_at_1024x768`); start/flyout/tray/taskbar/power smokes pass on headless labwc 0.7.1 in English and German. German frames: `docs/evidence/luna-p11-german-20261202/`. Open: Control Panel combo-box values, GTK page capture (no typelib here), backend-only messages of `settings_backend.py`/`audio_devices.py`, the painted "start" button art and the "New Folder" file names stay English; physical-device check not done.
* P1-3, 2026-12-02: done in software. Default desktop is the classic O-7 set (Arbeitsplatz, Eigene Dateien, Netzwerkumgebung, Papierkorb; Programs/Terminal/Lock dropped from `xp-luna-columns.json`). XDG `.desktop` files show their (localized, `Name[de]`) `Name=` instead of the file name and draw the theme's PNG `Icon=` (bounded, no-follow read; inert, never executed; own glyph when no PNG). The empty-desktop menu has no title strip: 22 px rows, 9 px separators, cobalt highlight, "Symbole anordnen nach >" and "Neu >" flyouts (Ordner, Textdokument), Aktualisieren, Eigenschaften, a pure tested model (`desktop_context::RootMenu`: hit-test, Up/Down/Left/Right/Enter/Esc, hover-open) and an input region clipped to the visible rectangles. Tests: unit (geometry, hit, keyboard, launcher name/symlink) and `smoke_luna_desktop_pointer.sh` on headless labwc 0.7.1 (Refresh, Neu > Ordner for real); frames in `docs/evidence/luna-p13-desktop-20261202/` (English and German). File-drop now emits the layout trace so the one-model smoke sees it. **Open:** the "Internet" default icon needs a new desktop-icon action in the recipe schema (Rust and Python allowlists, artwork keys), outside this WP's files; "Symbole anordnen nach" offers only Name (no Size/Type/Modified sort exists); flyout opens right only (menu is shifted left near the screen edge); physical-device check not done.
* P1-10, 2026-12-01: done in software, O-1 = yes. Control Panel "Standardprogramme" (`default_apps.py`) sets browser, mail, file manager and terminal in `~/.config/mimeapps.list` (other entries kept, atomic) and `xdg-terminals.list`; candidates are installed `.desktop` files, "none installed" is shown honestly. The native session runs `~/.config/autostart` and `/etc/xdg/autostart` entries (`autostart.py`: user overrides system, Hidden, OnlyShowIn/NotShowIn against `XDG_CURRENT_DESKTOP`, TryExec; RiceBowl-owned services such as nm-applet, polkit agents and xfce4-* are skipped; `RICEBOWL_DE_AUTOSTART=0` opts out). XFCE session untouched. Tested: filter matrix, mimeapps round-trip, dedupe; GTK page test skipped here (no typelib). Open: terminal choice is not yet read by the Rust launcher; Terminal=true entries skipped.
* P1-11, 2026-12-01: done. The first `ricebowl de settings` takes a lock and
  listens on a 0600 socket in `XDG_RUNTIME_DIR` (`settings_instance.py`); a
  later request sends one validated page ID (peer uid checked, nothing
  executed), the open window re-points and raises, and the second process
  exits. A stale socket from a crash is replaced; without a safe runtime dir a
  window opens as before. RicePlate no longer suppresses a click while the
  panel is open, it starts that forwarder, so a tray or Start link re-points the
  one window. Tested: unit (`tests/test_p1_11_single_instance.py`, hostile
  payloads, stale socket, GTK window re-point through the main loop) and the
  labwc 0.7.1 driver (second `settings.launch(page="audio")` exits, one Control
  Panel toplevel, page changed).
* P1-4, 2026-12-01: done in software, hardware check open (P3-3). Mouse and
  Keyboard now has separate mouse, touchpad and TrackPoint speeds and
  disable-while-typing (`ricespice.json` schema 3; v1/v2 migrate, one speed
  copied to all). Inside a session, Apply rewrites the session's private
  `rc.xml` and the pre-rice baseline (session.py re-reads the baseline before a
  live rice switch, the only session.py change), runs `labwc --reconfigure`,
  restores both files and says so if labwc refuses. The page says "Applied to
  this session" only after that; outside a session it keeps the next-login
  wording. A TrackPoint is addressed by its device name from
  `/proc/bus/input/devices` (labwc has no TrackPoint category) and its control
  is disabled with a note when none is connected. RicePlate watches
  `~/.config/ricebowl` with one inotify fd (no polling, `luna_live_prefs.rs`)
  and re-reads the clock format, auto-hide and Quick Launch live; enabling
  auto-hide collapses at once unless the pointer is on the panel. Accessibility
  (cursor size, GTK text scale, high contrast, Orca) stays at the next login:
  those are environment variables fixed at client start. Tested: unit
  (`tests/test_p1_live_input.py`: schema, rendering, idempotence, rollback,
  GTK pages in a fake live session), `tests/test_p1_live_input_labwc.py`
  (labwc 0.7.1 nested in a headless host labwc for a real, non-virtual
  keyboard: `wayland-info` reports repeat 15/300 before and 50/300 after
  pressing Apply in the same session, 25/600 after Restore) and
  `tests/test_p1_riceplate_live_prefs_smoke.py` (real RicePlate: auto-hide,
  Quick Launch and 12 h clock change in captures without restart). Open:
  `wtype` virtual keyboards ignore rc repeat in labwc 0.7.1, so a typed-key
  measurement needs a physical keyboard (P3-3); TrackPoint/touchpad speed and
  disable-while-typing are applied through the same reload but only verified
  as rc content here; labwc 0.7.2 not run; the full suite on this root host with
  python3.13 (no PyGObject) shows 123 failures in other files (for example
  "sessions must run as an unprivileged user"); not compared with a clean
  baseline.

* P1-5, 2026-12-02: done in software, hardware check open (P3-3). The layout
  applies to this session only (O-4): `ricebowl de keyboard [--layout CODE |
  --cycle]` writes labwc's private `environment` file (XKB_DEFAULT_* in the
  session config dir; labwc 0.7.1 re-reads it on `--reconfigure`, which
  rebuilds the keymap) and a private `keyboard-layout.json`, then reloads;
  both files are restored if labwc refuses. A leaving variant is reset with
  `XKB_DEFAULT_VARIANT=,` because labwc skips empty values and `us(nodeadkeys)`
  does not compile. The session starts on the detected layout (ring: it plus
  `us`); nothing is written to XFCE, `/etc/default/keyboard` or `localectl`.
  Control Panel Language and Regional: "Keyboard layout for this session"
  (applies now) above a separate, explicitly labelled "System-wide" `localectl`
  action (polkit, unchanged). Switch key Ctrl+Alt+K (luna_hotkeys). Taskbar:
  a "DE" indicator (new `Widget::Keyboard`, injected only into the Luna panel
  when the session records a layout; `luna_keyboard.rs`) opens a radio menu of
  the ring plus "Keyboard Settings..."; the label follows
  `keyboard-layout.json` through the existing inotify fd (one more watched
  directory, no polling). German strings in `ui_catalog.py` and
  `ui_language.rs`. Tested: unit (`tests/test_keyboard_layout.py`, Rust
  `luna_keyboard`, indicator inject/hit/paint), `scripts/smoke_luna_keyboard_layout.sh`
  (headless labwc: the compositor's own environment goes de -> us -> de via the
  CLI and the real C-A-k bind) and `scripts/smoke_luna_keyboard_keymap.sh`
  (labwc nested for a real wl_keyboard: the key that types y on de and z on us
  flips live). Open: `wtype` brings its own keymap, so a typed `wtype`
  character cannot show the layout (replaced by the real-keymap probe above);
  indicator click on a real pointer, AltGr (EUR, @, |) and the physical keyboard
  are P3-3; layouts with a comma list (`de,us`) or `de_CH`-style codes get no
  indicator (plain 2-3 letter codes only); the ring is session memory, not saved.
* P1-8, 2026-12-02: done in software, smoke and hardware open (P3-3). RicePlate
  binds `wl_touch` (`touch_input.rs`, pure state machine folded into the
  existing pointer paths, so taskbar, Start, tray and desktop share one tested
  behaviour): tap = left click on lift, 500 ms still hold = right click fired
  while the finger is down, leaving a 16 px slop = drag (left press at the
  origin, then motion; moves desktop icons). Only the first finger is tracked;
  a compositor cancel releases any press and never clicks. Hit slop: a touch
  anywhere in the taskbar's height is treated as on the button row (vertical
  only; horizontal targets are the painted controls). Auto-rotate (O-9: off by
  default) is `touch.json` `{"version":1,"auto_rotate":bool}`, watched with the
  other private prefs (live for the Luna rice); when on, RicePlate runs
  `monitor-sensor` (iio-sensor-proxy's D-Bus client, blocking pipe, no polling)
  and applies `wlr-randr --output <eDP/LVDS/DSI> --transform` (normal, bottom-up
  180, right-up 90, left-up 270; unknown orientations and external displays are
  never rotated; turning it off restores normal). Control Panel Input: "Bildschirm
  automatisch drehen" with honest unavailable reasons (no monitor-sensor,
  wlr-randr, service or accelerometer) and "Bildschirmtastatur öffnen"
  (wvkbd/squeekboard/onboard, disabled when none is installed). Tests: gesture
  state machine, rotation mapping, line/prefs parsing (Rust), preference and
  availability (`tests/test_touch_settings.py`), German catalog. Open: no
  virtual touch device is possible here (no `/dev/uinput`, labwc 0.7.1 has no
  virtual-touch protocol; re-measured 7 December in
  `docs/evidence/luna-real-clients-20261207/touch-pen-blocker-probe.txt`), so the live smoke is a blocker; the rotation
  direction table and touch-to-output mapping after rotation, long-press feel
  and finger reach are unverified on the X1 Yoga; the OSK is launched on
  request only (no automatic show/hide on text focus); live auto-rotate toggle
  works for the Luna rice, other rices read `touch.json` at start.

Status (lane U, Phase 1):

* P1-2, 2026-12-01: done (software). Start paints each installed program with
  its real PNG icon from the XDG theme at exactly the output pixel size
  (`app_icons::start_icon`, 32 px+ sources, crisp at scale 1/1.5/2; SVG-only
  icons fall back to the original glyph). Pointer-opened Start has no
  pre-highlight (`selection_hidden`); All Programs opens the category column
  only and a category on hover/click/key (keyboard walk unchanged). XP
  structure: Eigene Dateien/Bilder/Musik/Arbeitsplatz open the folder, only
  Zuletzt verwendete Dokumente is a flyout, Systemsteuerung is a link (the
  Documents/Settings flyouts and their Network/Taskbar rows are removed; a
  missing Pictures/Music folder is stated, not opened). Distinct Search
  magnifier, bold first right-hand group, rounded top corners, right column
  140 -> 160 logical px. Evidence: `docs/evidence/luna-p12-start-20261201/`;
  `smoke_luna_start_menu.sh`, `smoke_luna_start_flyouts.sh`, `smoke_luna_hidpi.sh`
  pass on labwc 0.7.1. **Open:** "Zuletzt verwendete Dokumente" still truncates
  at 10 px in German (needs ~139 px, has ~124; WIDTH is shared); the first
  Down after a pointer open moves 0->1 (kept for an unchanged walk); clippy
  `-D warnings` already fails on baseline files outside this WP.

Status (lane S, Phase 1):

* P1-7, 2026-12-01: done. Luna rc binds `Print` -> `ricebowl de screenshot` (the
  base-rc `Print` clipboard bind is replaced and restored on disable) and
  `A-Print` -> `--window`. The shot is saved to
  `XDG_PICTURES_DIR/Bildschirmfotos/Bildschirmfoto <date> <time>.png` (from
  `user-dirs.dirs`, else `~/Pictures`), copied to the clipboard (a missing
  `wl-copy` is stated in the balloon) and announced by a "Bildschirmfoto
  gespeichert" balloon whose Open action opens the picture. Unit tests plus
  `smoke_luna_screenshot.sh` on labwc 0.7.1 (temp HOME, headless): Print via
  `wtype` produces a PNG, the same bytes on the clipboard, the balloon request.
  **Platform difference:** labwc 0.7.1 exposes no active-window geometry, so
  Alt+Print is a `slurp` rectangle the user drags over the window (silent on
  cancel, a critical balloon when `slurp` is missing; `slurp` is not installed
  on the CI host, so that path is unit-tested only). Open action on a real
  Mako click is not captured in the smoke (notify-send is a recording shim).
* P1-6, 2026-12-01: done in software, hardware check open (P3-5).
  `ricebowl de drive-watch` (`udisks_watch.py`, started by `session.py` when
  `session_services.drive_watch` finds udisks2, gdbus, busctl, notify-send;
  otherwise a setup notice) blocks on `gdbus monitor` for udisks2
  `InterfacesAdded/Removed`: no timer. A removable filesystem (not system or
  hidden) gets "Wechseldatenträger erkannt" with Open (udisks Mount, then
  `gio open`) and Eject (Unmount, then Eject/PowerOff; a refusal such as busy is
  shown). `ricebowl de computer` and RicePlate's My Computer open
  `computer:///` when GVfs ships its computer backend, else `/` with an honest
  "not available" balloon on the CLI path. Unit tests use a fake bus; **open:**
  no real udisksd or stick here, so the 2 s plug-to-balloon acceptance, the real
  `busctl --json` reply shapes and the Mako Open/Eject click are unverified;
  the Rust `luna_places.rs` tweak was only compiled/tested where noted in the
  commit message.

Parallel set after Phase 0: P1-2 (U), P1-4 (C), P1-6 (S), P1-7 (S, different
files from P1-6), then P1-1 (touches U and C files, so it runs alone or is
split by file owner), then P1-3, P1-5, P1-8, P1-9, P1-10, P1-11.

### Phase 2: XP fidelity polish

| WP | Lane | Size | Depends | Scope | Tests / acceptance |
| --- | --- | --- | --- | --- | --- |
| **P2-1 One typeface** | A + R | M | O-5 | Same family for RicePlate, GTK, labwc and Mako (Tahoma from `fonts-wine` when installed, else one fallback everywhere); bold titles verified; measured PSS (LX4 measured +6.9 MB) | capture: bold title pixel probe; `fc-match` inside session |
| **P2-2 Original Start seal, Quick Launch, clock** | A + R | S | O-6 | New original seal not resembling the Windows flag; flat Quick Launch icons with grip; XP clock padding | provenance in `docs/evidence/sg4/asset-inventory.json`; capture |
| **P2-3 XP dialogs** | U | M | P1-1 | Grey fade overlay behind Turn Off/Log Off; coloured buttons; Run with XP wording, history and Browse…; visible disabled reasons | dialog smokes + captures |
| **P2-4 XP menus** | U | M | P1-3 | Shared menu painter: 18–22 px rows at 96 dpi, separators, drop shadow, no titles, mnemonic underline, icons in the task menu | unit geometry; captures |
| **P2-5 Tray popups and clock** | U | M | P1-9 | XP volume (vertical slider, "Ton aus"), "Drahtlose Netzwerkverbindung" list look, clock: tooltip + double-click "Datum und Uhrzeit" instead of the flat month panel | tray smoke + captures |
| **P2-6 Control Panel look** | C + A | L | P1-1 | Blue gradient task pane with collapsible boxes, property sheets with tabs for Display/Sound/Mouse/Power (Power: "Netzbetrieb"/"Akku" columns), correct icons, plain-language subtitles | GTK page tests on labwc; captures at 1024×768 and 2560×1440@1.5 |
| **P2-7 Icon theme cleanup** | A | M | — | Plain XP-style folder icons (no blue tile), PNG renditions 16/24/32/48 for task and Start icons | asset inventory; Thunar capture |
| **P2-8 Balloon look** | S + A | S | P0-6 | icon, close button, critical style; tail only if Mako supports it (else documented) | Mako 1.8/1.11 smoke |
| **P2-9 Alt+Tab grid** | U (+R glue) | M | P0-1 | RicePlate switcher bound to Alt+Tab (helper path in §4) | smoke: Alt held, Tab cycles, release activates; labwc OSD remains the fallback |
| **P2-10 Lock screen look** | S | M/L | O-10 | **Richer swaylock chosen (O-10 stands, no native locker, so no security review was needed):** per-output backdrop with the real account name and avatar, state line and key hints, swaylock's ring over the avatar (status line below). A clock is not drawn: a static image cannot tick and a wrapper that redraws it would be a resident process | lock smoke (`luna-balloons-lock`, now with a real wrong-password check) |

* P2-8, 2026-12-02: done in software, Mako smoke on 1.8/1.11 open. Luna balloons
  now show the app icon at the left (`icons=1`, `max-icon-size=32`), close on
  click (`on-button-left=dismiss`) and critical balloons get a red 2 px border on
  top of P0-6's no-timeout rule (`notification_prefs.py`, keys common to Mako
  1.8/1.11). Documented platform limits: Mako has no separate close button and
  no speech-bubble tail, so neither is faked.
* P2-6, 2026-12-02: done in software. Luna-only Control Panel look (`macrice/de/luna_control_panel.py`, CSS loaded into the app's own provider only when the Luna rice is active): blue gradient task pane with collapsible boxes (toggle-button headers with chevron; "Systemsteuerung", the three page groups, "Siehe auch"), category view with "oder wählen Sie ein Systemsteuerungssymbol", property sheets with tabs for Anzeige (Einstellungen/Gespeicherte Anordnung), Sounds (Lautstärke/Audio/Medien), Maus (Zeigeroptionen/Geräteeinstellungen/Tastatur) and Energieoptionen (Energieschemas/Erweitert) that regroup the same service-backed controls; Energieschemas shows a "Netzbetrieb"/"Akku" grid on the real `energy_policy` AC/battery fields; plain-language subtitles for every page; page icons re-mapped to bundled original RiceBowl SVGs (provenance: `docs/evidence/luna-p26-cpl-20261202/icon-provenance.json`). P1-1 open drop-down values (idle times, custom, power profiles, clock formats, Keep current, On/Off) and "◀ Back"/breadcrumbs now German. Tests: `tests/test_luna_p26_control_panel.py` (tab assignment, CSS scoping, catalog, power fields, GTK power sheet on headless labwc). Captures (real GTK on headless labwc 0.7.1, German) at 1024x768 and 2560x1440@1.5: `docs/evidence/luna-p26-cpl-20261202/`. Open: sandbox has no audio/power-profile service or wlopm (tabs show honest unavailable states); `ricehub-luna-task-video-display.svg` depicts a printer (Display uses the monitor icon); 18 px nav icons are blurry at scale 1.5 (pixbuf not scale-aware); backend-only English errors remain; physical-device check not done.
* P2-6 (property-sheet pass), 2026-12-06: done in software, physical-device check
  open. On the seven sheet pages (Display, Sounds, Mouse, Power, Date and Time,
  Appearance, Regional) every section heading is now an XP group box (a labelled
  frame, blue title) inside its tab, each tab scrolls inside a fixed-size sheet,
  and an XP button row sits under the sheet: OK, Cancel and the page's own
  commit in the Apply place. Honest semantics: the commit ("Apply" on live input,
  otherwise "Save for next RiceBowl login" / "Save power options for next
  login") stays disabled until a control of the page changed; OK commits only a
  changed page and then closes the sheet (a refused or failed commit keeps it
  open and shows the real error in the status strip); Cancel and Esc close
  without committing and say in the tooltip that settings already applied stay
  applied; a page whose settings apply through their own buttons (Display,
  Sounds, Date and Time, Appearance, Regional) shows a disabled "Apply" whose
  tooltip says so. Nothing is applied implicitly. Also: the task pane is 216 px
  in English and German; combos no longer stretch; consecutive command buttons
  share a row; Power gets a "Lock or stand by now" group. Tahoma-first font
  unchanged (`"Tahoma", "Liberation Sans", sans-serif`, Liberation Sans when
  Tahoma is not installed, as here). All rules are `.ricespice-luna`-scoped;
  non-Luna windows and the XFCE/X11 path are untouched. Tests:
  `tests/test_luna_control_panel_sheet.py` (17: group boxes, commit/OK/Cancel/Esc,
  failed commit, disabled Apply tips, keyboard reach, widths, German wrap, plain
  window unchanged) plus the updated `tests/test_luna_p26_control_panel.py`;
  `scripts/smoke_luna_settings_labwc.sh` passes. Captures (real GTK on headless
  labwc 0.7.x, grim, English and German at 1024x768, 1366x768, 2560x1440@1.5)
  and measurements: `docs/evidence/luna-control-panel-20261206/`. Open: the
  other (non-sheet) pages keep the flat Explorer-style form with section rules;
  no real audio or power-profile service here (tabs show honest denied or
  unavailable states); German window minimum width 695 px on Date and Time;
  Alt+letter mnemonics are not added; physical-device check not done.
  (Superseded on the same day for pages, mnemonics and German words by the
  second pass below.)
* P2-6 (second property-sheet pass), 2026-12-06: done in software, physical-device
  check open. (1) **Every page is a property sheet now** (all 18 Luna Control
  Panel pages): Network (Wireless / Connections / Advanced), Bluetooth (Devices /
  Options), Notifications (General / Appearance), User Accounts (Account /
  Password), Automatic Updates (Updates / Install), Printers and Faxes (Printers /
  Hardware), Default Programs (Web and e-mail / Files and terminal), Keyboard
  Shortcuts, Help and Support (Start menu / Tools and settings), Taskbar and Start
  Menu (Taskbar, with the clock group and the behavior group / Related) and Accessibility (Display / Screen reader),
  each with group boxes and the OK / Cancel / Apply row. Every control is still the
  real service-backed control of the page (same widgets, regrouped): the Wi-Fi and
  Bluetooth toggles read and write the real radio state with the stale-state
  guard, the default-printer drop-down starts on the real default, the shortcut
  entries show the saved keys, unavailable and denied states still show their
  reason. Where a page has one save (default printer, keyboard shortcuts,
  notification appearance, accessibility) it is the sheet's Apply: disabled until
  something changed, and OK commits only a changed page and then closes; a page of
  single-button commands (Network, Bluetooth, Users, Updates, Default Programs,
  Help, Taskbar) shows the disabled "Apply" with the same honest tooltip. A group
  box now lives and dies with its heading (the notification inbox replaces part of
  its page). (2) **Alt+letter mnemonics** on every sheet's tab labels and OK /
  Cancel / Apply-place button, planned together per sheet and language so a letter
  never reaches two controls (`cpl.with_mnemonics`: first free word-initial ASCII
  letter, then any free letter; OK, Cancel and the commit first, then the tabs; the
  letters follow the translated labels, so German differs from English). The
  underline sits in the button's own label (`Gtk.Button.get_label()` still returns
  the plain text); GTK decides when it is drawn (it showed in every capture, also
  where the script asked for it hidden, so "hidden until Alt" is not verified). In-page command
  buttons (Refresh, Connect, Set as default ...), the task pane and modal dialogs
  keep no mnemonic on purpose. (3) **German backend words:** `Discharging`,
  `Charging`, `Fully charged`, printer queue states, saved-profile types
  (`802-11-wireless` -> "WLAN"), `connected`/`disconnected`, `enabled`, the
  keyboard-shortcut names, the remaining untranslated notes and about 150 messages
  of `settings_backend`, `hardware_status`, `energy_policy` and `preferences` are in
  `ui_catalog` (`ui_catalog_backend.py`); the catalog string-table test now also
  scans `settings_backend.py`, `energy_policy.py` and `hardware_status.py`. English
  stays byte-identical, except that a Wi-Fi network without security reads "Open
  (no password)" instead of "Open". (3b) The selected task-pane entry is no longer bold (two CSS rules): bold is wider, and a long
  German word ("Internetverbindungen", "Standardprogramme") pushed the pane to 220-229 px
  on that page; it is 216 px on every page now. (4) The flaky
  `test_gtk_task_pane_scrolls_and_never_clips_at_768_height` waits for the
  resize, the allocation and the scroll-to-focus result (a real condition, up to
  10 s) instead of pumping 200 main-loop turns (the original failure could not be
  reproduced here, 0 of about 30 runs even with 8 busy loops; after the change 15 of
  15 runs pass under the same load, so this removes the race by construction rather
  than by a before/after reproduction). Tests:
  `tests/test_luna_control_panel_pages.py` (60: every page as a sheet in English
  and German, real state kept, commit/OK/Cancel, unique mnemonics on seven sheets
  in both languages and for every possible commit label of every sheet, real
  `mnemonic_activate` of Alt+letter, no English word left on any German page, the
  battery and printer words, shortcut names, the 216 px task pane on every page in both languages). Captures and method:
  `docs/evidence/luna-control-panel-pages-20261206/`. Open: modal dialogs (Wi-Fi
  password, enterprise profile, VPN import, confirmations) were not touched: no
  mnemonics, and their German was not re-checked; the in-page command buttons have no mnemonic; the
  Display page is still short; physical-device check not done.
* P2-3, 2026-12-02: done in software, captures open. Turn Off/Log Off map a
  `riceplate-luna-dim` overlay first (`luna_dim.rs`): a translucent neutral-grey
  scrim fading in over 4 steps, no keyboard, empty input region, destroyed with
  the dialog (a client cannot read screen pixels, so XP's desaturation is
  approximated, not copied). Coloured session buttons were already in place;
  hovering a disabled one now shows its reason. Run uses XP-style wording, keeps
  a 26-entry history in `$XDG_STATE_HOME/ricebowl/run-history` (Up/Down), opens a
  single absolute folder/document with `gio open`, and has Browse... (Alt+B)
  backed by a real zenity/kdialog chooser; without one the button is grey with
  its reason. German strings via `ui_language.rs`. **Open:** dialog smokes and
  real captures; a chosen path containing spaces is accepted only as an
  argument, not as the program word (existing `parse_argv` rule).
* P2-4, 2026-12-02: done in software, captures open. `xp_menu.rs` is the shared
  painter: 22 px rows (18–22 px range, unit-tested), 9 px separators, 1 px
  frame, 3 px drop shadow, no title, `&` mnemonics underlined and active as
  plain letter keys (German letters in the catalog). The taskbar window menu
  (original Restore/Minimize/Maximize/Close glyphs, separator above Close) and
  the empty-desktop menu with its flyouts use it. **Open:** the desktop
  file/Properties menu still has its titled 29 px layout; captures.
* P2-1, 2026-12-03: done in software. One typeface everywhere (O-5): when
  `fonts-wine` is installed, RicePlate's `style_art` loads Wine's LGPL Tahoma
  Regular from `/usr/share/wine/fonts` (reused unparsed by `start_fonts`, which
  adds only `tahomabd.ttf` for real bold titles) and `luna_appearance.py`
  configures a private fontconfig preferring Tahoma strongly for `sans-serif`.
  Without `fonts-wine` (or with `RICEBOWL_START_FONT=liberation`), both
  RicePlate and the private fontconfig map `Tahoma` and `sans-serif` to the
  single fallback Liberation Sans. Verified: `fc-match sans-serif`/`Tahoma`/
  `Tahoma:bold` resolve to `tahoma.ttf`/`tahomabd.ttf` with `fonts-wine` and to
  `LiberationSans-Regular.ttf`/`LiberationSans-Bold.ttf` without it; settled
  `riceplate-native` PSS with Start opened on headless labwc 0.7.1: Tahoma
  14.59 MB vs Liberation 15.74 MB (-1.14 MB, reusing the parsed face); Rust
  unit tests (`luna_ui_face_prefers_installed_tahoma_and_falls_back_to_liberation`,
  `german_start_labels_fit_with_installed_tahoma`), `tests/test_luna_appearance.py`,
  `smoke_luna_hidpi.sh` (2560×1440 at scale 1/1.5/2, clock/label sharpness
  verified) and `smoke_luna_start_menu.sh` pass on labwc 0.7.1. **Open:**
  physical-device check (P3-2).
* P2-2, 2026-12-03: done in software. Original round Start seal (blue bowl with
  three golden rice mounds drawn from SDF circles/half-planes in `luna_chrome.rs`,
  sharp at 1×/1.5×/2×, no four-pane flag, provenance in
  `docs/evidence/sg4/asset-inventory.json`), localized `"start"` → `"Start"`
  label, flat 16 px Quick Launch glyphs with hover/press XP bevels and dotted
  toolbar grips before and after the Quick Launch band (`panel_chrome.rs`), and
  right-aligned XP clock padding (~11 px). Tested: Rust unit tests in
  `luna_chrome.rs` (seal colors/no-red-pane/1.5×/2× sharpness, flat Quick
  Launch rest/hover/press, dotted grip, catalog label) plus real 2× captures
  via `smoke_luna_hidpi.sh` on labwc 0.7.1. **Open:** physical-device check.
* P2-5, 2026-12-03: done in software. XP Luna tray popups and clock (`luna_popups.rs`,
  `main.rs`, `ui_language.rs`): volume card paints XP's tapered volume wedge and
  beveled slider thumb alongside P1-9's brightness slider and output device list,
  with `"Ton aus"` checkbox and bounded `"Soundeinstellungen"` link; network card
  uses `"Drahtlose Netzwerkverbindung"` (`"Wireless Network Connection"`), a
  beveled XP red close button (shared with Bluetooth), a soft Luna info sub-strip,
  subtle row dividers and selection focus rings, and XP beveled footer buttons
  (keeping P0-7's password prompt intact). XP Luna clock: hover shows the localized
  yellow XP date tooltip, single left-click no longer opens the flat month panel,
  and double-click (<= 500 ms on the same panel, plus keyboard Enter/Space and
  AT-SPI) opens `"Datum und Uhrzeit"` (`de settings --luna --page timezone`);
  right-click clock menu `"Datum/Uhrzeit ändern..."` is now localized; non-Luna
  rices keep their calendar behavior. Tested: Rust unit tests (802/802 incl.
  `luna_clock_double_click_requires_two_clicks_on_same_panel`), `cargo fmt --check`,
  and `smoke_luna_tray_popups.sh` on labwc 0.7.1 (captures verified). Updated
  `smoke_sg1_interaction_labwc.sh` stage 5a to test the Luna clock context menu
  across output removal. **Open:** live audio/Wi-Fi slider & list captures on a
  host with PipeWire/NetworkManager; physical-device check (P3-5).
* P2-10, 2026-12-06: done in software for the picture, keyboard path and
  failure notice; **not on the laptop**. The Luna lock is still real swaylock
  (ext-session-lock, PAM, the P0-8 guard); no password, PAM or unlock code was
  added and no option that weakens it (`--ignore-empty-password`,
  `--no-unlock-indicator`, `--disable-caps-lock-text`) is passed. New
  `macrice/de/lock_scene.py` plus validated data `macrice/de/resources/luna_lock_scene.json`
  (version 1; colours, fractions and string keys, malformed files rejected) render one
  PNG per active output (`wlr-randr`, 2 s cap) into the session's private
  0700 config directory, cached by content and pruned: **account display name**
  (GECOS first field, else login name), **avatar** from `~/.face` /
  `~/.face.icon` (regular, non-symlink, owner-only, <= 1 MiB, PNG/JPEG, <= 4096 px) or the
  AccountsService icon, else a **generated original silhouette**; an honest static
  "Computer locked / Type your password and press Enter." line, "Your programs are
  still running.", and a footer naming the keys (Enter unlocks, Esc clears) and
  where state shows. swaylock's own ring is placed over the avatar
  (`--indicator-x/y-position`, radius from the output height, 48 to 96 px), so the
  live states are swaylock's truth, not drawn by us: typing segments, "Verifying"
  (green), "Wrong" (red), "Cleared" and, new, **Caps Lock** (orange, from swaylock's xkb
  state via `--indicator-caps-lock`). The centre is see-through while idle or typing so the
  avatar shows and opaque in the states that carry words. Identical outputs get the XP
  split layout (wordmark left of a divider, tile right); differing outputs get a centred
  layout (swaylock's one global ring position cannot suit two sizes). The image is rendered
  at `logical x ceil(scale)` pixels, so it is not resampled by swaylock. Unavailable
  locker: `ricebowl de lock` (idle, Start, Ctrl+Alt+L) now also posts a critical
  notification "Screen not locked: swaylock is unavailable; screen not locked" (German
  catalog entries added) in addition to the non-zero exit; it never claims a lock. Any
  failure (no Pillow, no `wlr-randr`, bad scene data, unwritable dir) returns to the
  previous static backdrop. Tests: `tests/test_lock_scene.py` (38: scene validation,
  identity and avatar hardening, output planning, pixel-exact sizes at 1366x768, 2560x1440
  and 1707x960@2, long names, cache/prune, fallbacks, argv, nothing-weakened, failure
  notice), existing lock tests updated, `scripts/smoke_luna_balloons_lock.py` gained a
  `welcome` phase (real swaylock at 1366x768 with a `~/.face` avatar and 2560x1440 with the
  placeholder: capture equals the scene PNG named in swaylock's own argv outside the ring,
  avatar colour at the ring centre, text right of the avatar, a **wrong password typed
  through a virtual keyboard turns the ring red and the session stays locked**) and the
  stale exact-colour check of `smoke_luna_locker.py` (relaunch still passes) was replaced.
  Local CI step `luna-balloons-lock` PASS on labwc 0.7.1 and the 0.7.2 pin at `57febc1f`.
  Real captures (method in its README): `docs/evidence/luna-lock-20261206/`. Measured in the
  headless container (not a laptop): the first lock of a session renders the scene, 0.26 to
  0.56 s to a confirmed lock at scale 1 (1366x768 and 2560x1440) and 0.67 to 1.06 s at
  scale 1.5 on 2560x1440 (two runs; about 0.1 to 0.4 s of it is rendering on the dev host);
  later locks in the same session reuse the cache. Single runs, no statistics. **Not verified:** Caps Lock ring in a
  compositor (`wtype` cannot set a lock modifier; the options are asserted in argv only),
  keyboard layout display (`-k` not enabled), the ring wording in German (swaylock's
  "Wrong"/"Verifying"/"Caps Lock" are fixed English), right-to-left or CJK names (no font
  fallback check), more than two outputs or a hot-plug while locked (a new output gets the
  static backdrop), rotated outputs, a real fractional-scale panel and the ThinkPad
  (P3-2). **Open:** no clock or date on the lock screen, no Switch User / Turn Off buttons
  (the locker is deliberately only a password field), avatar changes apply at the next
  lock only.
* P2-7, 2026-12-03: done in software. Icon theme cleanup (`assets/icons/RiceHub-Luna-Icons/`,
  `scripts/build_luna_control_icons.py`, `scripts/build_luna_icon_pngs.py`,
  `macrice/de/settings.py`, `components/riceplate-wayland/src/app_icons.rs`):
  `scalable/places/folder.svg` is now a plain XP-style yellow manila folder
  without a blue tile (matching `folder-documents.svg`); `ricehub-luna-task-video-display.svg`
  now uses a dedicated XP monitor base instead of the hardware printer base
  (`settings.py` and `icon-provenance.json` updated to use it directly);
  reproducible `scripts/build_luna_icon_pngs.py` rendered 232 fixed-size PNG
  renditions (`16x16`, `24x24`, `32x32`, `48x48` for `apps` and `places`,
  declared in `index.theme`); Control Panel `_luna_icon` now renders at
  `pixels * scale_factor` into a scale-aware Cairo surface (`Gdk.cairo_surface_create_from_pixbuf`)
  with `notify::scale-factor` refresh and PNG/non-cairo fallbacks so 18 px
  sidebar icons stay sharp at scale 1.5/2; `app_icons.rs` resolves SVG-only
  app icons via bounded `rsvg-convert` fallback when no PNG exists (cached).
  Tested: Rust unit tests (803/803 incl. `svg_only_app_icons_resolve_and_rasterize`),
  `cargo fmt --check`, and `pytest tests/test_xp_luna.py tests/test_luna_p26_control_panel.py tests/test_luna_appearance.py`
  (42 passed, 1 skipped). **Open:** Thunar capture and physical-device HiDPI
  visual check (P3-2).
* Cleanup round, 2026-12-03: done in software. Addressed all 11 open polish
  items: (1) `RUSTUP_TOOLCHAIN=1.88.0 cargo clippy --all-targets -- -D warnings`
  passes with 0 warnings/errors; (2) remaining German strings added for backend
  service errors (`ui_catalog.py`) and localized New Folder / New Text Document
  file creation names (`luna_desktop_ipc.rs`); (3) `"internet"` desktop icon
  action allowed in Rust/Python recipe schemas, painted as an original globe in
  `main.rs`, and added to `xp-luna-columns.json`; (4) "Symbole anordnen nach"
  submenu offers Name, Größe, Typ and Geändert am for both shortcut and file
  desktop items; (5) empty-desktop submenus flip left near the right screen edge
  with mirrored Left/Right navigation; (6) `XF86WLAN`/`XF86RFKill` (`wifi-toggle`
  with read-back OSD) and `XF86Display` (Display Properties) bound in
  `luna_hotkeys.py`/`media_keys.rs`; (7) Run dialog `parse_argv` accepts spaces
  in quoted/escaped program paths; (8) desktop File/Properties menu migrated to
  shared `xp_menu` 22 px layout without title strip; (9) Wi-Fi saved profile
  auth failures re-prompt for a fresh password and clear stale profiles before
  joining; (10) event-driven `BluetoothWatcher` subscribes to `org.bluez` D-Bus
  signals via `busctl --system monitor`; (11) Rust `"terminal"` launcher honors
  `xdg-terminals.list` / `mimeapps.list` with `foot` fallback. Tested: Rust
  `cargo fmt --check`, `cargo clippy --all-targets -- -D warnings`, `cargo test`
  (803/803), `tests/test_luna_hotkeys.py`, `tests/test_luna_p26_control_panel.py`,
  `tests/test_wayland_xp_luna_v12.py`, `tests/test_creator_layout.py`. **Open:**
  physical-device verification of Wi-Fi re-auth, BlueZ D-Bus signals and
  ThinkPad Fn keys (Phase 3).

### Phase 3: hardware sign-off (owner time, ThinkPad X1 Yoga Gen 2)

Each item records PASS/FAIL/NOT RUN in `docs/xp-luna-first-acceptance.md`
with the commit, `ricebowl-wayland-app de check --json` and photos or `grim`
frames. Nothing here may be inferred from CI.

| WP | Covers | Needs |
| --- | --- | --- |
| P3-1 Login | SDDM lists the session, first login reaches Luna, log off → log in again keeps Luna, way back to XFCE | Phase 0 |
| P3-2 HiDPI | 2560×1440 at the chosen scale is sharp in shell and apps; external monitor at a different scale | P0-1, P0-2 |
| P3-3 Input | German layout incl. AltGr (€, @, \|), TrackPoint and its middle-button scroll, touchpad, touchscreen taps/long-press, pen | P0-3, P1-4, P1-8 |
| P3-4 Power | suspend/resume, lid, power key dialog, low battery warning, idle lock/screen off, locker relaunch | P0-5, P0-8 |
| P3-5 Connectivity | Wi-Fi join with password and re-auth, Bluetooth pairing and audio, output switching, USB stick, printer | P0-7, P1-6, P1-9 |
| P3-6 Apps | Firefox (Mint deb and Ubuntu snap), LibreOffice, Thunar, a GTK4 app, a Qt app: theming and save prompt on log off | P0-4 |
| P3-7 Soak | 8 h use: PSS/CPU at idle, battery drain versus XFCE, no stuck popups | all P0 |

## 6. Owner decisions needed

| ID | Question | Options | Recommendation |
| --- | --- | --- | --- |
| O-1 | Run XDG autostart entries in the Luna session? | yes (filtered by `OnlyShowIn`/`NotShowIn`) / no | **Yes**, filtered, with a list in the Control Panel; without it cloud-sync and chat apps never start |
| O-2 | Super key model on labwc 0.7 | (a) keep press-fired Start + Ctrl+Alt shortcuts and mask conflicts (P0-3); (b) Super only as modifier, Start on Ctrl+Esc; (c) optional newer labwc + wlroots packages for release binds | **(a) now**, evaluate (c) as a separate optional packaging lane; never a fork |
| O-3 | German wording | XP-era ("Arbeitsplatz", "Eigene Dateien", "Netzwerkumgebung", "Papierkorb") / modern ("Computer", "Dokumente") | **XP-era**, already used by the Start menu |
| O-4 | Keyboard layout changes | session-only / system-wide `localectl` | **session-only by default**; system-wide only behind an explicit "also for login screen and other desktops" choice (today's page changes XFCE too) |
| O-5 | Shell font | Tahoma when `fonts-wine` is installed (≈ +6.9 MB PSS) / one bundled fallback everywhere | **Tahoma when installed, everywhere**, and make `fonts-wine` a Recommends that the trial plan installs (it already is) |
| O-6 | Start button seal | keep / replace | **Replace** with an original mark that does not read as the Windows flag |
| O-7 | Default desktop icons | XP default (Recycle Bin only) / classic set (My Computer, My Documents, My Network Places, Recycle Bin) / today's set incl. Programs, Terminal, Lock | **Classic set**, drop Programs/Terminal/Lock |
| O-8 | nm-applet next to the native network icon | show both / hide nm-applet's SNI item and keep it only as secret agent | **Hide the duplicate icon** once P0-7 works |
| O-9 | Yoga tablet features | auto-rotate, on-screen keyboard, both, none | **Auto-rotate opt-in first**, on-screen keyboard later |
| O-10 | Lock screen | richer swaylock / native ext-session-lock client | **Keep swaylock** until a security review approves a native locker |
| O-11 | Default scale for ≥ 180 ppi panels | suggest only / apply 1.5× at first login | **Suggest** at first login (no silent change), remember the answer |
| O-12 | Idle defaults | today: lock 10 min, screen off 15 min, standby 30 min on AC and battery | XP-like laptop defaults: battery screen off 5 min / standby 15 min, AC screen off 15 min / standby never |

## 7. How the frames were captured (reproducible)

1. `RUSTUP_TOOLCHAIN=1.88.0 cargo build --release --bins --examples` in
   `components/riceplate-wayland` (separate target dir, not committed).
2. As an unprivileged user with an empty temporary `HOME`/`XDG_CONFIG_HOME`/
   `XDG_RUNTIME_DIR`: `WLR_BACKENDS=headless WLR_RENDERER=pixman
   RICEBOWL_DM_SESSION=1 LANG=de_DE.UTF-8 XKB_DEFAULT_LAYOUT=de timeout 2400
   dbus-run-session -- python3 launcher.py de start --panel native` with the
   built binaries first on `PATH`.
3. Clients get the environment of the running `riceplate-native`
   (`/proc/<pid>/environ`), as `scripts/smoke_luna_appearance.py` does; input
   via `wayland_pointer_click` (move before click; a long-lived `wtype` keeps a
   seat keyboard, as `smoke_luna_desktop_pointer.sh` does) and `wtype`; mode and
   scale via `wlr-randr`; frames via `grim`. Sessions were ended with
   `labwc --exit` from inside the session.
4. Frames: 1280×800 scale 1; 2560×1440 at scale 1, 2 and 1.5 (live change, the
   same path the Display page uses). PSS from `/proc/<pid>/smaps_rollup` 25 s
   after login.

Only processes started for this review were stopped. No host configuration was
changed.

## 8. Final Sprint Status (2026-12-03)

Completed and pushed on `main` following the priority order **(1) full functionality, (2) XP Luna lookalike, (3) minimal RAM**:

- **Milestones 1–5 (`6e34d70`, `9f1fdfb`, `6fb7c85`, `b5860ba`, `0cd765d`):**
  - HiDPI logical resolutions (`1.0×`–`2.0×`, EDID deduplication, guarded rotation, XP monitor preview), live Desktop wallpaper picker (`reload-wallpaper`), XP Date & Time calendar tabs, Bluetooth scan/pair/remove, GTK4/libadwaita XP Luna stylesheet + `prefer-light` + `serverDecoration=server`, Night Light, Safely Remove Hardware (USB), Screenshot tools, 1-click tablet rotation.
- **Hardware & Launcher Fixes (`913cedd`):**
  - `wp_cursor_shape_v1` default pointer shape on Enter, `Terminal=true` + `gtk-launch`/direct-`Exec=` launch fallbacks, auto-save confirmed display preset for next login, GTK3/GTK4 Open With (`appchooserwidget`) polish.
- **Neon Audit Sprint (`498908e`, `a92fa5f`, final commit):**
  - **AP-2:** XP taskbar & tray tooltips (Quick Launch, Tasks, Audio/Network/Battery/Bluetooth/Keyboard, SNI tray).
  - **AP-3:** Consolidated `RiceHub-Luna/gtk-3.0/gtk.css` (removed conflicting legacy blocks, preserved Thunar XP chrome).
  - **AP-4:** File-type-aware icons in Recent Documents flyout (`pictures`/`music`/`internet`/`documents`).
  - **AP-5:** Empty/full Recycle Bin indicator via bounded `read_dir` (no polling), dotted XP focus border on selected Luna desktop icons, Internet globe icon fix.
  - **AP-6:** Concise Control Panel & per-applet window titles, clean resolution/Hz display strings, `appearance` & `region` XP Property Sheets.
  - **AP-7:** XP-welcome-style center divider and user silhouette card in `luna-lock.png`.
  - **AP-8 (sounds):** Added original synthesized `error.wav` and `recycle.wav` event chimes (off by default, zero resident RAM).
- **Deferred (platform limit / Phase 3):**
  - **AP-1 (P2-9 XP `Alt+Tab` icon grid):** Deferred on `labwc 0.7.1` to preserve reliable compositor-owned `Alt+Tab` switching (Priority 1).
  - **Phase 3 (`P3-1`..`P3-7`):** Physical ThinkPad X1 Yoga Gen 2 sign-off remains open and is never inferred from CI.


## 9. Luna 1.0 Release Candidate: status and evidence (2026-12-04)

Name to use: **"Luna 1.0 Release Candidate"**, not "Luna 1.0". The stable name
needs P3-1..P3-7 below to be PASS on the ThinkPad.

**Software state.** P0 (8/8), P1 (11/11) and P2-1..P2-8 are implemented
(P2-9, the Alt+Tab icon grid, is deliberately deferred). This says "implemented
and tested in software", not "works on the laptop".

**6 December 2026 (language coverage and measurable accessibility, software only).**
Audit items 20 and 23 above. Verification at commit `53395fb2` (branch
`worktree-agent-a9b53e544b857ea76`, not yet on `main`): host `pytest` with
umask 022 and a temp HOME 2587 passed, 7 failed, 127 skipped; the 7 failures
are host artefacts, not this change (5 in `test_local_ci.py` need `/root`
rustup access, `test_wayland_bundle.py` rejects the 0664 files a umask-0002
checkout creates, and `test_lane_s_pages_labwc.py` passes when run alone);
`cargo +1.88.0 test` 865 passed, `fmt --check` and `clippy -D warnings`
clean; a partial local CI run (receipt kept outside the repository, not
committed because 82 of 92 steps were skipped, `complete=false`) of
`rust-fmt`, `rust-test`, `rust-clippy`, `rust-build`, `sg1-status`,
`native-smoke`, `luna-power-dialog`, `luna-start-menu`, `luna-hidpi` and
`py-native-unit`: all PASS on labwc 0.7.1 in the nspawn root.
`smoke_luna_screenshot.sh` was run in the same root after it was changed to
pin a German session. **Not verified:** the Luna look after the `MUTED` grey
change was not compared with a capture (only the contrast number and the smokes
above), the reduced-motion path was unit-tested but not run under labwc, and
nothing was tried with Orca or on the laptop.

**6 December 2026 (Control Panel property sheets, second pass; software only).**
All 18 Luna Control Panel pages are now property sheets; Alt+letter mnemonics, German
backend state words and the flaky task-pane test are done (P2-6 second-pass line in
§5 has the detail, `docs/evidence/luna-control-panel-pages-20261206/` the captures
and what was not verified). This is a software result on headless labwc in the
nspawn root; nothing was checked on the ThinkPad, with a screen reader or with
Alt-key use on real keyboards.

**7 December 2026 (real clients, Mako 1.8 Do Not Disturb, touch and pen; container only).**
Three evidence gaps, worked in the disposable nspawn root (packages installed inside it
only; list in the README): captures and method in
`docs/evidence/luna-real-clients-20261207/`. (1) *Do Not Disturb on Mako 1.8:* with `jq`
installed, the distribution Mako 1.8.0 passes the whole `luna-notification-card` smoke live:
pointer click sets Mako's `ricebowl-do-not-disturb` mode, read back with `makoctl mode`,
a change made outside the card shows on the next open, the keyboard clears it; the named
"needs jq" state stays covered by a new `nojq` variant (jq hidden from PATH). (2) *Real
clients:* new local CI step `luna-real-clients` runs Thunar (GTK3), GNOME Text Editor
(GTK4 + libadwaita) and FeatherPad (Qt5 Wayland) as unmodified clients of the real Luna
login launch on labwc 0.7.1 and the 0.7.2 pin: Luna title band and red close button for
the server-side-decorated ones (Thunar, FeatherPad), no labwc title band but a Luna-blue
header bar for the client-side GTK4 editor, task buttons (panel trace and AT-SPI), Luna GTK
theme as drawn and in the environment, a real rename and two real saves checked on disk,
the close path with unsaved work (the application's own prompt, Escape keeps the window,
saving then closing exits it), the task button leaving, Thunar again at 1024x768. 0.7.2
needed `wtype` to stay alive 400 ms after its last key (0 of 3 runs passed without it,
3 of 3 with it). Observed, not fixed: application dialogs get their own task buttons, GTK4
windows keep client-side decoration, long titles are cut. (3) *Touch and pen:* still a
**blocker**, now measured: the root has no `/dev/uinput` (binding the host's would inject
into the host session, so it was not done), labwc offers virtual pointer and keyboard only
(no virtual touch or tablet in labwc 0.7.1/0.7.2 or wlroots), `wl_seat` has no touch
capability; nothing was faked (`scripts/probe_luna_virtual_input.sh`, output in the
evidence directory). P1-8 stays software-tested only. This is container evidence: nothing
was run on the ThinkPad, no P3 item is PASS, and nothing was compared with a real Windows
XP capture.

**Local CI (exact commit).** Receipt `docs/evidence/local-ci/5f91a0e15a54/` (commit `5f91a0e1`, 7 December 2026):
**90 PASS, 2 FAIL, 3 BLOCKED of 95 steps, `complete=false`.** Run in a clean Ubuntu 24.04
systemd-nspawn root (debootstrap + `scripts/local_ci/provision*.sh`) on the
ThinkPad, because the Docker daemon is not available and a desktop host
contaminates the compositor smokes (GVfs, `systemd-coredump`, a live X0).
BLOCKED: `pkg-docker-install`, `pkg-upgrade-rollback`, `mint-compat` (no Docker
daemon). FAIL, open work: `creator-handoff-render` (visual references need the
repository owner's re-approval, not re-approved here) and `portal-gpu-frame`
(on the real i915 render node the ScreenCast stream delivers no frame; the step
is dispatch-only and does not gate `complete`). History: `7f96d2b4` 52 PASS /
22 FAIL / 17 BLOCKED, `f6a62e17` 72/15/4, `25ecfa33` 81/7/3, `835f8641` 86/2/3,
`a8f2f7f8` 87/2/3 (the new `luna-dnd` step is the 92nd), `e9376bda` 87/2/3, `7eb21605` 87/2/3 (includes HiDPI icon sharpness, Start on SurfaceScales, keyboard snapping, IME and the support bundle), `fbc098ad` 87/2/3 (includes the labwc 0.7.2 Start fix, Control Panel property sheets, lock screen, contrast and translation work), `6f495f17` 83/7/3 (host on the power-saver profile turned test-harness races into failures; see the 7 December status line), `8eac1621` 88/2/3 (93rd step `luna-notification-card`; includes the notification bell and card, all 18 Control Panel pages as property sheets, and the smoke and Creator canvas fixes). Step 94 `luna-real-clients` was added on 7 December: partial receipt `docs/evidence/local-ci/1a7bb6daadbd/` (commit `1a7bb6da`; `rust-build`, `mako-build`, `luna-notification-card` and `luna-real-clients` 4 PASS, 90 SKIPPED, `complete=false`, not a release receipt). Full run `9ff58d04` 88/3/4 (95 steps; adds `luna-task-preview`, `luna-real-clients`): the third FAIL was `native-smoke` (a log-line race: the Escape-cancel line was written after the single grep; two single-step reruns on the exact SHA passed) and `capture-validation` was BLOCKED only because it depends on it. Fixed in `a341409c`; partial receipt `docs/evidence/local-ci/a341409cc24f/` (`native-smoke` and `capture-validation` PASS, 91 SKIPPED, `complete=false`). Full run `a20d317b` 90/2/3 (the full receipt above; includes the dialog polish and focus-ring fixes, the validated helper table and the `native-smoke` race fix). Full run `5f91a0e1` 90/2/3 again (adds the event-driven supervisor wait and the performance harness).
This is **not** a complete receipt and not a release approval.

**Measured** (headless labwc 0.7.1, no hardware; see §1, P0-1 and P2-1 status
lines for method and dates): settled PSS of the shell processes after login,
the PSS change at scale 2 and 1.5, and Tahoma versus Liberation Sans in
`riceplate-native`. No other number in this repository is a measurement.

**Not measured, so no figure is claimed:** startup time, idle CPU, wake-ups,
interaction latency, battery drain versus XFCE, anything on real hardware.
P3-7 is the first place these will be recorded.

**Software-tested only (never run on the device):** login and the way back to
XFCE, HiDPI sharpness at 2560×1440, AltGr/TrackPoint/touch/pen input, suspend,
lid and lock, Wi-Fi/Bluetooth/USB/output devices, and Firefox and LibreOffice
window behaviour. Thunar, GNOME Text Editor (GTK4) and FeatherPad (Qt5) ran as real
clients in the container on 7 December, never on the device. The Wi-Fi re-query, Bluetooth signals,
Fn keys and similar paths run against fakes or the compositor smokes, not
against the laptop's radios and keys.

**Open gaps found while preparing this status:**

* The new *Keyboard shortcuts* page has unit coverage only; it is not part of
  the compositor GUI smoke yet.
* Screen dimming behind Turn Off / Log Off is an approximation of XP, not a
  copy: it is an overlay surface, not a palette fade.
* Dialog (P2-3), menu (P2-4) and Mako 1.8/1.11 balloon (P2-8) smokes depend on
  the compositor steps of the local CI receipt above; Thunar and a GTK4 and Qt
  editor were captured as real clients on 7 December (container only); touch and
  pen captures are still a blocker (no virtual touch device, see the 7 December
  status line). Sound, Wi-Fi, power popup and Fn-key notice
  captures were made on 5 December (`docs/evidence/luna-tray-popups-20261205/`,
  unavailable states only: no WirePlumber or NetworkManager in the container).

**Audit of what still feels unfinished (5 December 2026, read-only code and
capture review, nothing run on the laptop; items 2 and 3 were re-checked in the
clean container the same day and corrected below).** Ranked; S/M/L is a rough effort
guess. Items marked *owner* need a repository-owner decision.

*Experience and polish*

1. **HiDPI softness (M), corrected 6 December.** The earlier "only the Start
   menu renders at native scale" is stale (written from the 1 December
   pre-P0-1 captures): all shell surfaces except the two listed here bind
   `wp_fractional_scale_v1` + `wp_viewporter` and paint at the output scale
   (code and the `luna-hidpi` receipt, see D-H2). What was still soft and is
   fixed (6 December): the empty-desktop rubber-band canvas and the 8x8
   keyboard-focus marker (1x buffers). Fixed later the same day (separate commits): icon
   art is re-rasterised at the physical size where a source allows it
   (procedural Luna pictograms from rectangles, task-button icons from the
   smallest theme PNG or an SVG at least that large, SNI pixmaps), the 16 px
   Quick Launch glyphs snap to the physical pixel grid at fractional scales
   (70% to 83% of the 1x edge metric at 1.5, 80% to 91% at 1.25; found cause:
   half-pixel logical coordinates; gated as the `quick` region), and the Start
   menu now paints through `SurfaceScales` (its own `layer.scale120` path is
   gone). Still soft by necessity: creator-pack 48 px PNG art and SNI items
   that ship a single small pixmap. Unmeasured: everything above is headless
   pixman at 2560x1440 on labwc 0.7.1 and no theme-icon capture was
   measured (unit tests only); the real 2560x1440 panel (and the 0.7.2 pin for
   this step) has not been checked (P3-2).
2. **Tray popups (M), corrected and partly fixed 5 December.** The "beige
   two-column volume card" came from stale captures
   (`docs/evidence/luna-p11-german-20261202/`, now removed): at HEAD the
   brightness slider already lives in the Power card, and the volume card is
   the XP shape (title, vertical slider with tick scale, Mute checkbox, Sound
   link) plus an output-device list. Fixed now: the Wi-Fi card's status line
   wraps to two lines instead of being clipped, an empty list explains itself
   (no adapter, Wi-Fi off, scanning, nothing in range) instead of a blank white
   box, each network row carries signal bars, a padlock and the words
   Secured / Open network, the row state words "(unavailable)", "(applying)",
   "(failed)" are translated, and the volume card was re-spaced so four output
   devices no longer touch the rule above Mute. Tests: no card text is elided
   in English or German (`card_texts_fit_whole_in_english_and_german`). Still
   open: the captures show the unavailable states only, because the clean
   container has no WirePlumber or NetworkManager; a populated card on real
   audio/Wi-Fi state and a greyed disabled slider are not done; physical check.
   Captures: `docs/evidence/luna-tray-popups-20261205/` (English and German
   volume, Wi-Fi, power, Fn-key notice, plus the Mako balloon; the two stale
   P11 popup captures were deleted). The pixel smokes that click tray icons
   (`smoke_luna_tray_popups.sh`, `smoke_luna_balloon.sh`,
   `smoke_sg1_status_labwc.sh`, `smoke_luna_hidpi.sh`) now follow whether the
   host has a battery, because the icons sit 72 px further right without one;
   the old fixed offsets made the tray-popup smoke open the wrong card.
3. **Balloons (M), corrected and partly fixed 5 December.** Two different
   things were mixed up. The Mako balloon already has the XP fill, border,
   rounded corners, bold title, the sender's icon when it sends one, 10 s timeout and a red 2 px critical
   border; Mako cannot draw a close mark or a speech-bubble tail, so those stay
   a documented platform limit (a click dismisses it). The blue "Bluetooth
   balloon" in the audit was RicePop's own status notice (`osd.rs`, fed by
   `media_keys.rs` for Fn keys and by failures), not Mako. On Luna it now
   draws as a balloon-style card: pale-yellow fill, dark border (red 2 px for a
   failure, as Mako's critical style), round "i" or "!" icon and a bold title,
   with wrapped text that is never cut. It has no tail and no close mark (it is
   input-transparent by design). The volume and brightness level notices keep
   their stripe-and-bar layout because the SG3 RicePop driver reads those
   pixels. Captures: same evidence directory.
4. **Control Panel reads like a form, not an XP property sheet (M), partly
   fixed 5 December.** Fixed: the developer-style subtitle ("Real Linux
   settings ...") is now plain wording, German and English through
   `ui_catalog` ("Pick a task below. Changes are applied after you confirm
   them." / "Wählen Sie unten eine Aufgabe. ..."), and it wraps. The task pane
   was re-checked at 1366x768 (window 738 px high, English and German): the
   pane scrolls, nothing is cut, "Datum, Uhrzeit und Regionaleinstellungen"
   wraps to two lines and is reachable with Tab (test
   `test_gtk_task_pane_scrolls_and_never_clips_at_768_height`). Fixed 6
   December: the task pane is 216 px in English and German (caption and box
   headings wrap), drop-downs keep their natural width (at least 200 px, never
   across the pane), the stacked touch commands share one wrapping row, and the
   seven property-sheet pages have group boxes and an OK / Cancel / Apply row
   (see the 6 December P2-6 status line). Still open: an almost empty Display
   page.
5. **Dialogs (S-M), fixed 7 December (details in the status line of that
   date).** The lowercase "x" is now an original drawn close box (red-orange
   rounded square, white anti-aliased X, own hover and pressed state); every
   dialog button shares one set of states (default, hover, pressed, dotted
   keyboard focus, disabled) and the Turn Off tiles gained a pressed state;
   when every action is disabled the reason is shown at once instead of only
   on hover or Tab. The dim overlay claim was **stale**: real captures show the
   scrim (grey 0x2a over the black headless desktop, a tinted grey over a
   window); it is now also asserted by `luna-power-dialog`. Still open: flat
   rectangular dialog frames (no rounded XP title bar, no frame shadow) and a
   scrim that cannot desaturate.
6. **Disabled Start entries give no reason (S), partly fixed 5 December.**
   My Pictures, My Music and Printers and Faxes now carry a short, honest
   note on their own row (no hover): "No folder" / "Kein Ordner" for a
   missing Pictures or Music folder; for printers "Checking...", "No service",
   "No printers" or "No tool" (German "Prüfe...", "Kein Dienst", "Keine",
   "Kein Tool"), following the real printing probe. It is painted small and
   grey at the right end of the row, the label keeps priority and the German
   labels still fit (tests `disabled_*` in `luna_start.rs`); the long reason
   stays in the notice and AT-SPI. Capture (English, clean container, no
   Pictures/Music folder, no printing service):
   `docs/evidence/luna-start-disabled-reasons-20261205/`. Still open: a non-XP "Notifications" row and
   most MFU items sharing one generic glyph.
7. **Lock screen is a blue field with a ring (S), fixed 6 December.** The
   capture that showed no user tile or hint and the unverified silhouette AP-7
   claimed are replaced by a per-output Welcome scene with the real account
   name and avatar; real captures at 1366x768 and 2560x1440 are in
   `docs/evidence/luna-lock-20261206/` (P2-10 status line, no clock yet).
8. **Typography (S), fixed 5 December.** The Control Panel and the Luna
   dialogs now ask for `"Tahoma", "Liberation Sans", sans-serif`, so Tahoma is
   used when installed (`fonts-wine`) and Liberation Sans remains the fallback
   (it is also what the Tahoma alias resolves to without `fonts-wine`).
9. **Not seen at all:** hover/pressed states of the taskbar, focus rings in the
   Control Panel, the cursor theme, real login/logout and startup sounds, tray
   popups with real audio and Wi-Fi state, touch behaviour. *Taskbar and
   dialog states captured 7 December* (`docs/evidence/luna-states-20261207/`,
   scales 1 and 1.5, English and German dialogs): Start, Quick Launch, task
   button, status icon and dialog button hover / pressed / keyboard focus. Not
   yet seen: Control Panel focus rings, the cursor theme, sounds, populated
   tray popups, touch.

*Functionality*

10. **Drag and drop from/to other apps (L) - mostly done, 5 December
    (WP-A, `dnd.rs`, `dnd_wayland.rs`, `smoke_luna_dnd.sh`, local-CI step
    `luna-dnd`).** Works, proven on headless labwc 0.7.1 and the 0.7.2 pin with
    a separate source client, a separate layer-shell sink client and the
    virtual pointer: a `text/uri-list` drop on the empty desktop copies (or
    moves, when the source negotiates Move) into the Desktop, never
    overwriting; on a **folder icon** the same into that folder; on the
    **Recycle Bin** it opens the existing separate trash confirmation (Enter
    runs `gio trash`, Escape keeps the file, an unwritable folder is refused
    before any dialog; the source is only ever told Copy so it cannot delete
    its original before the answer); on a **file icon or any other shortcut**
    it is refused with a notice; on a **task button** it runs
    `gio launch <desktop-file> <file>` for the installed app of that
    `app_id` (refused when no installed app matches or its `Exec=` has no
    file field code); a **`.desktop` file on Start or the empty taskbar** pins
    the installed app with that ID to the Start Pinned list (contents never
    read; refused when unknown or the Pinned budget is full); and dragging a
    **Desktop file icon into the taskbar band** starts a real `wl_data_source`
    drag (Copy only, press serial) that the sink received; the icon stays in
    its cell. The hostile-URI policy is unchanged (traversal, symlinks,
    remote hosts, wrong MIME, byte/URI caps). **Not done / not verified:**
    (a) **Escape does not cancel a drag out** on labwc 0.7.1 or 0.7.2 (the
    wlroots drag grab gives a source no key events; probed by the smoke);
    dropping on a declining target or back on the desktop cancels instead.
    (b) A drag out starts **only in the taskbar band**: dragging a Desktop
    icon onto an application *window* (for example Thunar) is not supported,
    because the icon reorder owns the pointer over the desktop and labwc
    exposes no window geometry; supporting it needs the owner decision to let
    the reorder become a self-drop (an architecture change). Dropping a file
    icon onto the Recycle Bin icon by the internal reorder does not trash it
    either. (c) **Quick Launch is a fixed recipe list: no user Quick Launch
    model was invented**; a drop there is not a target. Whether Quick Launch
    should become user-editable is an owner decision. (d) Directories cannot
    be dropped (only regular files); Shift/Ask are not detected by the target
    (the source decides Move); a Move source sees "finished" before gio has
    finished. (e) **No real file-manager (Thunar, Nautilus, Dolphin), no GTK
    or Qt source, no physical-device or multi-monitor check** was done; only
    the synthetic clients above.
    The three drop-target notices (`DropNotHere`, `DropOpen`, `PinItem`) are
    proven like every other failure notice: stage `notices` of
    `smoke_sg1_interaction_labwc.sh` drives the real `wayland_dnd_source`
    onto a desktop shortcut icon, onto the task button of the source window
    (app id of no installed application) and onto Start (a non-launcher file),
    and asserts the painted error notice (grim pixels), exactly one AT-SPI
    alert with the exact text, that it clears, and that nothing was launched,
    copied, pinned or created; in English and German
    (`LC_ALL=de_DE.UTF-8`). `tests/test_sg1_interaction_smoke.py` no longer
    has a `log_only` exemption. Not covered: a task-button drop on an
    installed app that takes no files (`NotFileApp`) and a full Pinned list
    (`Full`) still reach the same notice texts but are asserted only by the
    log lines in `smoke_luna_dnd.sh`.
11. **Input-method environment for apps (M), fixed in software 6 December
    (mechanism only).** `macrice/de/input_method.py` exports
    `GTK_IM_MODULE`, `QT_IM_MODULE` and `XMODIFIERS` (fcitx5: `fcitx`,
    `@im=fcitx`; IBus: `ibus`, `@im=ibus`) to a full login only when the
    daemon (`fcitx5` or `ibus-daemon`) is installed AND the user picked it in
    Control Panel, Language and Regional Settings (`~/.config/ricebowl/
    input-method.json`) or already starts it from an XDG autostart entry. With
    a setting and no autostart entry the session starts the daemon (supervised,
    one retry); with an autostart entry it does not start a second one. No
    daemon, "None", nothing chosen, a nested preview or a malformed file:
    nothing is set. Variables the user exported themselves are kept. Tests:
    `tests/test_input_method.py`, the supervisor case in `test_de_session.py`,
    the Region page in `test_de_settings_gui.py`. Not done: a real fcitx5 or
    IBus engine was never run against this session (stock labwc 0.7.1 has no
    input-method-v2, so apps depend on these variables and the daemon's
    D-Bus frontend); no physical check; IME in apps is not claimed to work.
12. **Keyboard window snapping (S-M), fixed in software 6 December.**
    Super+Left/Right/Up/Down are labwc `SnapToEdge` binds (half the output;
    labwc 0.7.1 supports left/right/up/down/center, only the first four are
    bound) in `luna_hotkeys.py`, listed and rebindable on the Keyboard
    shortcuts page, removed again when Luna is disabled. Owner decision
    2026-12-17: snapping moved from Ctrl+Alt+arrows to Super+arrows, and
    Ctrl+Alt+arrows are free for apps again. Bare Super now opens Start on
    release (`onRelease`, labwc 0.7.2 and later), so Super can be held as a
    modifier; on older labwc it still fires on press. No `<snapping>` section is
    written: labwc 0.7.1 has one, but its options (`range`, `topMaximize`,
    `notifyClient`) only tune drag-to-edge snapping, so the default stays.
    Tests: `tests/test_luna_hotkeys.py` (rc content, no key clash, rollback,
    overrides, malformed hotkeys.json and rc.xml); `smoke_luna_hotkeys.sh` now
    sends the four chords to a real foot window under real labwc and checks
    where its pixels land (labwc 0.7.1 and the pinned 0.7.2). The local-CI
    step `luna-hotkeys` passed in the clean container on `1b0c0347`
    (subset run, so not a `complete` receipt; none committed). Not done: a
    "center" bind and a physical keyboard check. Note from the 0.7.2 run: an open Start menu keeps
    keyboard focus there, so no window is the active view and a snap chord does
    nothing until Start is closed.
13. **No notification history (M), corrected and partly fixed 6 December.** The
    audit line was stale: the Start "Notifications" row already opens the native
    RicePop inbox (Active / Past tabs, detail, per-row dismiss, owner-guarded;
    `ricepop.rs`), so history existed but was reachable only from Start, had no
    Do Not Disturb state and no Clear all. Added: a **notification-area bell**
    (leftmost icon, original brass glyph, injected like the layout indicator so
    no other icon moves; `RICEBOWL_LUNA_NOTIFICATION_ICON=0` opts out) that opens
    a native XP card, read **once when it opens** (no poller, no new daemon;
    one `ricebowl de notification-card` call on a worker thread, state dropped
    when the card closes). The card shows loading, "no RiceBowl notification
    service" (named, not an empty list), failed reads in red, the real count of
    new notifications, the newest two, the number held in Mako history, a
    **Do Not Disturb** check row that is Mako's real `ricebowl-do-not-disturb`
    mode (compare-and-set, then read back), **Clear all (N)** (one
    `makoctl dismiss --all` guarded by the owner PID; Mako cannot erase its
    history, so only the active list is cleared and the notices stay in Past)
    and a link to the full center. Version differences are queried, not assumed:
    a Mako without `ListHistory` says "History is not available in this Mako
    version"; Mako 1.8's `makoctl` is a shell script that needs `jq`, so without
    it Do Not Disturb is shown unavailable with that reason (Mako 1.10+ has a C
    `makoctl`); outside a full RiceBowl login (nested/private bus) it says
    "needs a full RiceBowl login". English and German through `ui_language.rs`;
    AT-SPI exposes the status lines and rows; keyboard: the bell joins the
    panel's Tab order (unit-tested; opening it from the keyboard is not in the
    smoke, which opens it with the pointer), and inside the card Up/Down + Enter
    operate Do Not Disturb and Clear all (smoke-verified on both Mako versions; the 1.8 run
    was live only from 7 December, once the CI root had `jq`, before that it showed the
    named "needs jq" state).
    Local CI step `luna-notification-card`
    (labwc 0.7.1; Mako 1.8 and the source-locked 1.11; real pointer, wtype,
    AT-SPI, effects checked on the real Mako); captures in
    `docs/evidence/luna-notification-history-20261206/`. Not done: the card
    opens above the tray, but "Notification Center" still opens the old
    Start-position inbox (labwc layer anchoring, not moved); no per-notification
    detail in the card; the center keeps its existing 3 s refresh lease while
    open (existing behaviour); labwc 0.7.2, a physical keyboard/hardware pass and
    Orca speech are not verified.
14. **No taskbar window previews (M); Switch User absent by design (M);**
    minimize/maximize animations are a labwc 0.7 platform limit.
    *7 December: live thumbnails are a platform limit (verified, see the §4
    row); the honest part was built instead.* A taskbar button now shows an
    information card on hover (500 ms) and on keyboard focus (Tab / Shift+Tab
    onto the button, 300 ms): the application icon, the window's **full** title
    (the button clips at 18 characters), the real state (Active, Minimized,
    Maximized, otherwise Running) and, for a grouped button, "N windows" with
    one row per window (title, state, marker on the focused one, "+N more"
    after six). Every fact is a `zwlr_foreign_toplevel_handle_v1` event; **no
    "needs attention" state is shown because the protocol has none**, and no
    pixels of any window are captured. English and German through the existing
    catalog (`Aktiv`, `Minimiert`, `Maximiert`, `Läuft`, `N Fenster`), original
    plain XP tooltip styling, painted at the surface's scale (`SurfaceScales`).
    Event-driven: one-shot calloop timer, no resident poller, a title or state
    event re-renders an open card only if its content changed, closing a window
    drops it, activation / Escape / leaving drop it. Code: `task_preview.rs`
    (pure model, sizing, painter, 7 unit tests) plus the existing tooltip layer
    in `main.rs`; the one-line text tooltip stays for every other button.
    Local CI step `luna-task-preview` (`scripts/smoke_luna_task_preview.sh`,
    real labwc 0.7.1 and the 0.7.2 pin, real `foot` windows, real pointer and
    `wtype` keys); captures and method in
    `docs/evidence/luna-taskbar-preview-20261207/`. Not done: the card is not an
    AT-SPI node (the button's accessible name still carries only title and
    ", active"); no card when the panel takes keyboard focus on its initial
    button (only after a Tab step); Luna only, other rices unchanged; no
    physical-device check.
15. **Hard-wired helpers (S).** `foot`/`fuzzel` are bound directly and are hard
    dependencies; no terminal default; `wlopm`, `slurp`, `wl-clipboard`,
    `wlr-randr` and others are only `Recommends`. Alt+Print needs `slurp`.
    *Status 7 December (partly fixed):* the terminal, the application launcher
    and the file/URL opener now come from ONE validated data table
    (`macrice/de/resources/helpers.json`, read by `macrice/de/helpers.py` and by
    `components/riceplate-wayland/src/helpers.rs`; both resolvers run the same
    `tests/fixtures/helpers-conformance.json`). Defaults keep today's behaviour
    (`foot`, `fuzzel`, `gio open`), then fall back through `xdg-terminal-exec`,
    `x-terminal-emulator` and other real alternatives; a user file
    `~/.config/ricebowl/helpers.json` (strict schema: argv arrays, allowlisted
    whole-element placeholders, existing non-shell executable) overrides them,
    and a rice can at most suggest a built-in candidate id. Hotkeys, the labwc
    fallback menu and rc, Waybar, the password terminal, the removable-drive
    opener, `ricebowl de check` and the native shell (launcher, terminal
    action, terminal-flagged `.desktop` apps) use it. A missing program is an
    honest unavailable state (greyed native menu entry with a reason, a
    "Launcher: Not available" / "Command: Could not run" notice, "(unavailable)" labwc/Waybar entries that run
    `ricebowl de helper --helper-id <id>` and raise an EN/DE balloon); a
    missing terminal or launcher no longer blocks the login
    (`REQUIRED_TOOLS` is `labwc`, `waybar`, `swaylock`). Docs:
    `docs/mockup-to-rice.md` "Helper programs", `SECURITY.md`. Not done:
    `packaging/wayland/control` still `Depends: foot, fuzzel` (defaults);
    `swaylock`, `grim`, `slurp`, `wl-copy` have a fixed protocol and are not
    overridable (reported by `ricebowl de helper`); the Rust `gio open` calls
    for GVfs locations (`luna_places.rs`, run dialog, drag and drop) are
    unchanged; the recipe schema has no field for a rice's helper suggestion
    yet; no smoke runs a non-default terminal or launcher end to end.

*Release and robustness*

16. **The release gate cannot accept local-CI evidence (M, owner).**
    `scripts/check_release_workflows.py:20-27` requires hosted Actions runs;
    `check_release_contract.py:55-62` lets any later docs/evidence commit void
    the sign-off. `.github/release-signoff-1.0.json` is still `pending`;
    on 7 December P3-1 (login) and P3-3 (input) are PASS from the owner's report, P3-2 and
    P3-4..P3-7 are NOT RUN (partial observations in `xp-luna-first-acceptance.md`).
17. **No notification daemon in package dependencies (S).** *Fixed 5 December:*
    `mako-notifier` is now a `Recommends` of `ricebowl-wayland-session`
    (`packaging/wayland/control`). It is not a `Depends`: `session.py` skips an
    absent Mako and the session still starts, with no balloons.
18. **Packaging unverified at HEAD (M).** `pkg-docker-install`,
    `pkg-upgrade-rollback`, `mint-compat` BLOCKED (no Docker daemon); no
    prebuilt .deb or apt repo; the XFCE installer has no uninstall.
    *6 December: uninstall deliberately NOT added.* `macrice/installer.py`
    creates only the marker-checked bundle (`~/.local/share/macrice`, its
    `macrice-versions` archive) and eight launchers/desktop entries itself;
    everything else is written by the three component installers it runs
    (MacMenu, Control Center, MacBar), including autostart entries in the
    user's `~/.config/autostart`. There is no install manifest, MacMenu has no
    uninstaller, and Control Center's stops running instances. Removing "exactly
    what install created" therefore needs a manifest and orchestration of those
    component uninstallers, which touches the user's XFCE session
    configuration; a manager-only removal would strand the components and the
    bundle copy of `components/macbar/uninstall.sh`. Not a small change, so
    it stays open (each component's own `uninstall.sh` works on its own).
19. **Performance: measured in part, 7 December (M).**
    `scripts/measure_luna_startup.py` (6 December) starts the real full-login
    session under headless labwc; `scripts/measure_luna_perf.py` (7 December) adds
    a nested labwc window on the laptop's X display with the GPU renderer,
    schedstat CPU, per-process PSS and wakeups, and input-to-output latency for
    open Start, the tray volume popup and the taskbar hover card, 5 runs each.
    Values, conditions and the full list of what was not measured are in
    `docs/evidence/luna-perf-20261207/README.md` (see the 2026-12-07 status line
    above); none are repeated here. **Still not measured:** battery and power,
    a bare-metal full-login session (DRM scanout, a second output, HiDPI),
    photon latency, cold-cache startup, real-service state, resident cost with
    applications open. **Open candidate found:** the 79 MiB PSS of labwc on the GPU
    window path (not broken down). **Done 7 December (later):** the Python supervisor's
    0.2 s tick (5 wakeups/s) is replaced by an event-driven wait,
    `macrice/de/supervisor_wait.py` (pidfd per child, `signal.set_wakeup_fd` self-pipe,
    the control socket and the output-watcher pipe, a `CLOCK_REALTIME` timerfd armed
    with `TFD_TIMER_CANCEL_ON_SET` for suspend/resume, the next debounce/settle
    deadline as the timeout, and a 60 s backstop that is not a poll). **What the tick
    used to do** (the production loop is the live loop of `shell()`, whose tick is
    `serve_once`'s `select(timeout=0.2)`; `_wait_with_idle_guard`'s
    `panel.wait(timeout=0.2)` is the non-live fallback and ticked the same way): every
    wake re-ran one idempotent pass, which looked at (1) the shutdown flag set by the
    SIGTERM/SIGINT handler, (2) the swayidle/lock watcher (death ends the session,
    never a Waybar rescue), (3) the `CLOCK_BOOTTIME` resume gap and (4) its 1.5 s
    settle deadline before one Waybar output refresh, (5) the panel's exit status
    (restart/restore/rescue policy; the compositor-gone grace loop of
    `_SHUTDOWN_GRACE_TICKS` runs only after a panel exit and keeps its own sleeps),
    (6) `check_optional_services` (one bounded restart of Mako/Orca/polkit/IME/applets,
    and reaping of autostart and other background children), (7) the output
    watcher pipe and its 0.65 s debounce deadline, (8) the control socket
    (status/apply/restore/refresh-outputs/reload-wallpaper). Each now has a wake
    source: 1 the wakeup fd (a signal just before the sleep is held in the pipe), 2, 5
    and 6 a pidfd on the panel, the idle watcher and every `background` child, 3 the
    clock timerfd (also a clock step; spurious wakes are harmless), 4 and 7 the
    deadline as the timeout plus the pipe as a descriptor, 8 the listening socket.
    Compositor-gone detection was never tick-driven (it is judged after the panel
    exits) and is unchanged. **Fallback to the old 0.2 s code**: no `os.pidfd_open`
    or it fails, another owner of the signal wakeup fd, not the main thread,
    `RICEBOWL_DE_SUPERVISOR_POLL=1`, no control-socket descriptor, and per iteration a
    child without a watchable pid (then the sleep is capped at 0.2 s); if the clock
    timer cannot be created, only the resume check keeps a 0.2 s tick. Measured
    (`docs/evidence/luna-perf-20261207/README.md`, "Supervisor wait", headless full
    path, 2 series x 5 runs per side): supervisor wakeups 4.99/s to 0.00/s, whole
    session idle CPU about 0.083 % to 0.034 % of one core, +0.3 MiB PSS in the
    supervisor, start-up unchanged. **Not verified:** that the kernel wakes the clock
    timer when the laptop actually resumes from suspend (source reading only, the
    tests use a stand-in), battery or package-power effect, the GPU window path, a
    bare-metal login. The soak harness is headless and not in any workflow.
20. **Accessibility (L), measurable parts done in software 6 December.**
    *Contrast:* `tests/test_luna_contrast.py` computes WCAG 2.x ratios from the
    real sources (shipped recipe tokens, `window_chrome.LUNA_THEMERC_VALUES`,
    the Mako balloon style, and the colour constants of `luna_popups.rs` /
    `luna_chrome.rs`): 22 pairs meet AA (4.5:1 text, 3:1 focus/indicator).
    One real fix: informational text in the tray cards ("Audio service
    unavailable", the volume and brightness readouts, "+N more", the Wi-Fi key
    hint, the Bluetooth/output status lines) used XP's disabled grey `#808080`
    (3.24:1 on the beige card, 3.95:1 on white); it now uses `MUTED` `#5f5d52`
    (5.42:1 / 6.62:1), while genuinely disabled rows keep `#808080`.
    **Documented exceptions, not fixed because the Luna look would change**
    (each is pinned by a floor and fails if it starts passing or gets worse):
    white clock text on the bright tray gradient (3.5:1 at the middle stop,
    2.8 to 5.1:1 across it), the white "start" word on the green capsule
    (about 3.4:1), the inactive window title (2.3:1), the popup title bar top
    rows (3.8:1; the text row is near the middle, 5.1:1), disabled text
    (4.2 and 3.2:1; WCAG exempts inactive controls), and two recipe tokens that
    only drive the Waybar/CSS fallback and generic panels, not the native Luna
    paint: launcher `#ffffff` on `#398c29` (4.24:1) and hover `#ffffff` on
    `#3c7bda` (4.17:1). Those two tokens were not changed: the v12 parity
    contract freezes them and nobody sees them in the native session. Not
    measured: text over wallpaper, application windows, GTK Control Panel
    colours, the lock screen, and the real display (no photometry).
    *Keyboard:* new tests prove that the Luna taskbar has one closed keyboard
    cycle (Start, every task group, tray slots, Network/Audio/Battery,
    clock) at 800/1024/1366/1920 px, that every enabled row of every tray card
    (volume, network, Bluetooth, power, and their unavailable states) is
    reached by Down/Up on the same `MenuPopup::select` the keys call, and that
    every Luna Start item is reachable by arrows and Tab with Escape leaving
    the cascade (unit level; the real-labwc key smokes were already in place).
    *Reduced motion:* the only animation in the native shell is the 5-step,
    about 360 ms grey fade behind the Turn Off / Log Off dialog (`luna_dim.rs`).
    It now starts at its final opacity, with no timer, when
    `RICEBOWL_REDUCE_MOTION=1` is set or the GTK setting
    `gtk-enable-animations=false` is in `gtk-4.0/settings.ini` or
    `gtk-3.0/settings.ini` (read once at the first dialog). GSettings/dconf and
    the XDG portal `reduced-motion` setting are NOT read, and there is no
    Control Panel switch (that page is another lane's file). GTK windows
    (Control Panel) follow GTK's own animation setting; Mako and the lock
    screen have no animation we control. *Not claimed:* Orca support beyond
    the existing AT-SPI smokes (`smoke_luna_atspi.sh`, SG5), IME acceptance
    (`docs/sg5-text-input-atspi-acceptance.md:67`), "high contrast" is still
    only `GTK_THEME=HighContrast` for GTK apps (the native shell has no
    high-contrast palette), and nothing here was tried with a screen reader on
    the laptop.
21. **No first-run guidance (M), fixed in software 5 December.** After the first
    full Luna login `macrice/de/first_run.py` sends one balloon through the
    session's own `notify-send`/Mako path: how to open Start and the Control
    Panel, and how to return to XFCE (Start > Log Off, then Xfce Session at the
    login screen), in German or English. The once-flag
    `$XDG_STATE_HOME/ricebowl/first-run-hint.json` (0600) is written only after
    the notification service accepted it; without `notify-send` or a notification
    service the text goes to stderr, nothing is flagged and the next login tries
    again. Nested previews and other rices never show it. Physical login check
    still open.
22. **No session log or support-bundle command (S-M), fixed 5 December.**
    `ricebowl-wayland-app de support-bundle --out FILE` writes one new owner-only
    JSON file: a redacted excerpt of this boot's `journalctl --user` lines for
    RiceBowl components, `de check --json`, versions, and the active rice id.
    It refuses to include secrets, Wi-Fi passwords or home-directory contents
    and masks the home path, account and host name, SSIDs, e-mail, MAC and IP
    addresses (best-effort; documented in `docs/laptop-trial-plan.md` section 6).
    No persistent session log file was added; the journal remains the log.
23. **Language coverage (S-M), fixed in software 6 December.** German and
    English only (no other language was added). The Rust literal scan already
    existed (`ui_language.rs`, 11 explicit sources); it now also scans every
    other `src/*.rs` file automatically, so a new module with an untranslated
    literal fails `no_english_literal_in_the_rest_of_the_shell_under_german`
    (reviewed internal-error files are listed with a reason). It found real gaps,
    now translated: status words in the generic panel and tooltips
    ("On/Off/Local/Wait/N/A", "Mute"), the generic-panel accessible names
    ("mute", "volume change", "ready"), printer-state notices in Start
    ("No printers found" and three more), Bluetooth card errors and "Unnamed
    device", the audio output errors, "Unnamed program" in the close-programs
    dialog, the "Window" task fallback and the AT-SPI desktop name. Python:
    new `macrice/de/session_text.py` (same msgid-in-English rule as
    `ui_catalog`; `ui_catalog.py` itself was not touched) now carries the
    "RiceBowl setup" balloon (polkit, drive, low-battery, energy-policy and
    applet notices; the English line stays the dedupe state key and the stderr
    log), the display-scale hint, the low-battery warning, and the removable
    drive and Print Screen balloons, which were hard-coded German and showed
    German in English sessions. A Python lint
    (`tests/test_session_text.py`) fails on any new user-looking literal in the
    session modules without an entry; technical logs and exception texts stay
    English by design. Behaviour change to know: in an English session the
    screenshot folder and files are now `Screenshots/Screenshot <date>.png`
    (German sessions keep `Bildschirmfotos/Bildschirmfoto ...`), and the
    drive size uses a decimal point in English. Not covered: `first_run.py`
    keeps its own two-language table (already tested); `clip_ui.py` (RiceClip,
    not in the Luna session), the lock screen and `settings.py` (other lanes),
    third-party Mako content and application names stay untranslated.
24. **Mockup-to-rice guide is scattered (M)** across `WAYLAND_SESSION.md`
    (lines 521, 676, 740, 1972); `RICEBOWL_DE_ROADMAP.md:2257` is still open.
    *5 December:* `docs/mockup-to-rice.md` now links the existing material in
    workflow order; it adds no new feature.
25. **Security docs and fuzzing (S-M), fixed in software 6 December.**
    `SECURITY.md` now has a Wayland session and rice-pack threat model (no
    scripts in packs, bounds, `O_NOFOLLOW`, the `trusted_source` rule, and a
    list of what is NOT protected). `tests/test_asset_robustness.py` runs
    deterministic fuzz-style cases (all truncations, seeded mutations with and
    without recomputed CRCs, hostile headers, decompression bombs, malformed
    ZIPs, hostile file paths) against pack, PNG, icon and TTF parsing and
    requires a clean module error within a time bound. It found one real
    defect, fixed with it: five readers (`assets.py`, `style_assets.py` x3,
    `pack.py`, `creator_reference.py` x2) opened user-chosen paths without
    `O_NONBLOCK`, so a FIFO named `x.png`/`x.ttf` hung the import; they now
    reject it as not a regular file. Not done: coverage-guided fuzzing
    (libFuzzer/AFL), the Rust recipe reader, an external review.

*Stale documents to correct (S), corrected 5 December with a dated note or a fixed claim (`DESKTOP_ENVIRONMENT_STATUS.md` stays a dated snapshot):* `docs/luna-daily-driver-audit.md` (says
Luna is unreachable on first run), `docs/laptop-trial-plan.md:44-45`,
`WAYLAND_XP_LUNA_PARITY.md:16` (Recent documents "not implemented"),
`DESKTOP_ENVIRONMENT_STATUS.md` (10 November), `WAYLAND_SESSION.md:2103-2116`
(Waybar-era), `CHANGELOG.md` (nothing since 11 November),
`RELEASE_1_0_GATES.md:166-190` (hosted attestation).

**Platform differences that are not bugs** (details in §4): Alt+Tab stays
labwc's text list; titlebars are a flat colour with no gradient and no app icon;
CSD apps (GTK4/libadwaita, browsers) keep their own decorations; windows are
not re-fitted after a scale change; the Super key is press-fired on labwc 0.7.1
(O-2 (a)).
