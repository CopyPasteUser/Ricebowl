# XP Luna on Wayland/labwc — gap inventory and feature-complete plan

Status: planning document (28 November 2026). Scope is the **opt-in**
`xp-luna-columns` rice on the native RicePlate/labwc path only. The XFCE/X11
Luna path (`macrice/heritage.py`, `assets/themes/RiceHub-Luna/xfwm4`, XFCE
panel/xfconf code) is not touched by any package below. Nothing here claims
pixel-identical XP, Microsoft artwork, or hardware success.

Evidence base: `main` at `e63d7f36`, pinned labwc source
`/opt/labwc-sg5-src` (`b41af54`, 0.7.2, built with `svg=disabled`,
`xwayland=disabled`), distro `/usr/bin/labwc` 0.7.1 (librsvg linked), and the
22 `screenshots/wayland/luna-*-20261128.webp` captures.

## 1. Verified platform facts (labwc 0.7.1 / 0.7.2)

| Fact | Evidence |
| --- | --- |
| Title background is **one flat colour**. No `Gradient`, `colorTo`, `window.button.width/height/spacing`, `window.titlebar.padding.*` keys exist. Unknown keys are silently ignored. | `/opt/labwc-sg5-src/src/theme.c:587-720` key table; `strings` on both binaries finds no `colorTo`/`window.button.width` |
| Supported keys that matter for Luna: `titlebar.height`, `padding.height`, `border.width`, `window.{active,inactive}.{title.bg.color,label.text.color,border.color}`, `window.label.text.justify`, per-button `*.unpressed.image.color`, `menu.*`, `osd.*` (window switcher), `window.*.shadow.{size,color}` (0.7.2 only; absent in 0.7.1 `strings`) | `theme.c:587-720`, `docs/labwc-theme.5.scd` |
| Button slot width is a compile-time **26 px** (`SSD_BUTTON_WIDTH`); layout is fixed: window-menu left, iconify/max/close right. No per-window app icon in the titlebar. | `include/ssd.h:9`, `src/ssd/ssd_titlebar.c:93-115` |
| Button images: `<name>-active.png`, `<name>-inactive.png`, `*_hover`, `max_toggled*`; SVG only with librsvg (pinned build has it **disabled**), XBM fallback. No `pressed` state. Images are looked up only in the **named theme dir** (`themes/<name>/openbox-3/`), never next to `themerc-override`. Larger images are scaled down, centred in 26 × `titlebar.height`. | `theme.c:176-345`, `src/button/common.c:9-26`, `src/ssd/ssd_part.c:118-170` |
| Theme search: `$XDG_DATA_HOME/themes`, `~/.themes`, `$XDG_DATA_DIRS/themes`; then `<config-dir>/themerc-override`. | `src/common/dir.c:28-51`, `theme.c:1370-1377` |
| rc.xml: `<theme><name>`, `<cornerRadius>` (default 8, top corners only), `<dropShadows>`, `<font place="ActiveWindow/InactiveWindow/MenuItem/OSD">`. | `src/config/rcxml.c:677-730, 881-896, 1198` |
| Alt+Tab OSD is a **text list** only (`fields`: type/identifier/title/workspace/state…); no icon field, no grid. Styled by `osd.*` keys. | `rcxml.c:182-241, 955-977`, `docs/rc.xml.all:59-78` |
| `client-menu` (Alt+Space / titlebar menu button) is overridable from `menu.xml`. | `src/menu/menu.c:831-860` |
| No `ToggleShowDesktop` action, no bare-modifier (Super-alone) binding, no `onRelease`. Defaults: A-Tab, A-F4, W-a, A-Space client-menu, W-arrows snap, W-Return, A-F3 `bemenu-run`. | `labwc-actions.5.scd`, `include/config/default-bindings.h`, `strings` on both binaries |
| `LABWC_PID` is exported to children. | `src/main.c:150-159` |

## 2. Contract errors found while checking (fix first)

1. `macrice/de/window_chrome.py:23-46` emits 7 keys labwc 0.7.x ignores
   (`Gradient Vertical`, `colorTo`, `window.titlebar.padding.*`,
   `window.button.*`). The result is the flat light-blue (#4b9bed, the
   gradient *start* colour) ~22 px titlebar seen in
   `luna-window-frame-luna-20261128.webp` (retired; superseded by the 29 Nov frame). Tests lock the dead keys in:
   `tests/test_de_session.py:72`, `tests/test_luna_visual_fidelity.py:19-24`,
   `scripts/smoke_luna_window_chrome.sh:32`. **Fixed by LX1.**
2. `macrice/de/luna_hotkeys.py:4-6` claims labwc's default W-d
   `ToggleShowDesktop`; neither binary has it. **Docstring fixed by LX1.**
3. Battery: `components/riceplate-wayland/src/power.rs:28-60` and
   `macrice/hardware_status.py:96-121` do not skip `scope=Device`
   (Bluetooth mouse/headset batteries count as the laptop battery); the Luna
   tray paints `N/A` on machines without a battery (`main.rs:8974-8995`),
   which XP never shows.
4. `swaylock -f` is invoked from two places with no shared argv builder
   (`macrice/de/lock.py:39-46`, `macrice/de/settings_backend.py:625-636`);
   any Luna lock styling must go through one builder.
5. `luna-taskbar-windows-20261128.webp` (retired 28 Nov frame) showed default grey labwc chrome
   (terminal reports labwc 0.7.1) on the Luna panel: at least one Luna start
   path did not have a Luna `themerc-override`. The LX1 smoke must cover full
   login, nested `--recipe`, and live switch (`session.py:602`, `:780-856`).
   **LX1:** the grey frame came from `scripts/capture_wayland_windows_gallery.sh`
   using the bare shipped labwc config; it now uses the session's compiled config,
   and the LX1 smoke covers all three start paths.

## 3. Gap inventory

Legend: **E** = exists, **P** = partial, **M** = missing.

### 3.1 Window chrome (item 1)

| Aspect | State | Evidence / what is missing | Module · backend |
| --- | --- | --- | --- |
| Private, reversible labwc theme | E | `session.py:135-155` writes `themerc-override` into an owner-private, marked runtime dir; cleanup `:158-180` | — |
| Titlebar height | P | Not set; derived from default font (`theme.c:1276-1279`). Needs `titlebar.height` (≈ 28–30) + `padding.height` | `window_chrome.py` · themerc |
| Gradient title | M (platform) | Not possible on 0.7.x. Use a solid Luna mid-blue; record as unavoidable difference. Bumping labwc is an owner decision (D1) | docs |
| Luna button images | M | No openbox-3 theme dir exists for Wayland; only xfwm4 PNGs (`assets/themes/RiceHub-Luna/xfwm4/*`, X11 format, not reusable as-is). Need original PNGs: `menu`, `iconify`, `max`, `max_toggled`, `close` × active/inactive + `_hover` (22 px face in 26 px slot; red close) | new `assets/themes/RiceBowl-Luna/openbox-3/` · labwc named theme via private `XDG_DATA_DIRS` entry + `<theme><name>` |
| Active/inactive | P | Colours set, but inactive text/buttons tuned for a gradient that never renders | `window_chrome.py` |
| Corner radius | P | labwc default 8 applies implicitly; Luna should set it explicitly (≈ 7) in the private rc.xml | `session.py` rc.xml glue |
| Title font | M | No `<theme><font>` in `resources/labwc/rc.xml`; labwc default "sans 10". Needs Tahoma Bold (fallback Liberation Sans Bold) | rc.xml · fontconfig |
| Window menu (Alt+Space) labels | P | labwc default items (Fullscreen, Roll up/down, Decorations…); XP: Restore/Move/Size/Minimize/Maximize/Close | private `menu.xml` `client-menu` (`recipes.labwc_menu`) |
| CSD apps (GTK headerbar, libadwaita, Chromium/Firefox CSD) | platform limit | labwc cannot style them; document | docs |

### 3.2 App appearance (item 2) — **M**

No GTK/icon/cursor/font handoff on the Wayland path. `riceprofile.py`
covers only Taskotto/RiceField. `preferences.apply_session_environment`
(`preferences.py:197-203`) only sets `XCURSOR_SIZE`, `GDK_DPI_SCALE` and
`GTK_THEME=HighContrast`. `RiceHub-Luna` has only `gtk-3.0/gtk.css`
(123 lines, no `gtk-4.0`); icons are 68 SVGs inheriting Adwaita/hicolor.

| Toolkit | Real mechanism (private, reversible) | Limit |
| --- | --- | --- |
| GTK3 theme | `GTK_THEME=RiceHub-Luna` + prepend private `<runtime>/share` (symlinks to `assets/themes`, `assets/icons`) to `XDG_DATA_DIRS` | GTK3 on Wayland reads icon/cursor/font from GSettings, not `settings.ini` |
| GTK icons/cursor/font | `org.gnome.desktop.interface` keys via a **session-only dconf profile** (`DCONF_PROFILE` → `user-db:ricebowl-luna` over the user db) — must be proven (D2); fallback: journaled `gsettings` snapshot/restore with crash reconcile like `live_recovery` | global if fallback used |
| GTK4 / libadwaita | `gtk-4.0` CSS needed for GTK4; libadwaita ignores custom themes by design | documented difference |
| Qt5/Qt6 | `QT_QPA_PLATFORMTHEME=gtk3` only when `qt5-gtk-platformtheme` / `qt6-gtk-platformtheme` is installed; otherwise unstyled + diagnostics line | optional packages |
| Cursor | `XCURSOR_THEME` (labwc + clients) only for an installed, licensed theme (e.g. `dmz-cursor-theme`, white); no original Luna cursor exists | no XP cursor art |

**LX2 (29 Nov 2026):** implemented session-only. The private dconf profile
(user's `user-db:user` + a locked private `file-db`) is proven by unit and
labwc smoke tests; a private `settings.ini` is ignored by GTK3 on Wayland.
No `gtk-4.0` CSS (GTK4/libadwaita get icons/font/cursor only); dmz is a
Suggests, not a Recommends (it would change the system default cursor).
See the roadmap LX2 entry.

### 3.3 Font (item 3) — **M**

* RicePlate embeds Liberation Sans for `builtin-luna-ui`
  (`style_art.rs:248-320`); labwc/GTK use host defaults.
* Debian/Ubuntu `fonts-wine` (9.0, LGPL-2.1+, 211 kB, in noble) ships
  `Tahoma` Regular/Bold at **`/usr/share/wine/fonts/tahoma{,bd}.ttf`** —
  *outside* fontconfig's default dirs (verified with `dpkg -c`/`fc-scan`).
  Metric equivalence to the Microsoft face is not established; measure, do
  not claim.
* Plan: private `fonts.conf` (`<include>/etc/fonts/fonts.conf</include>`,
  `<dir>/usr/share/wine/fonts</dir>`, alias Tahoma → Liberation Sans → DejaVu
  Sans) exported as `FONTCONFIG_FILE` for labwc and children; RicePlate adds
  the two absolute paths to its compile-time trusted table
  (`system_fallback.rs` pattern: `O_NOFOLLOW`, size cap, rustybuzz parse) and
  keeps the embedded Liberation fallback. Do **not** embed LGPL Tahoma in the
  binary.

**LX2:** the private fonts.conf is done (labwc titles and GTK use Tahoma when
`fonts-wine` is installed). The RicePlate trusted-table part moves to LX4.

### 3.4 Taskbar (item 4)

| Aspect | State | Evidence / gap | Module · backend |
| --- | --- | --- | --- |
| Task buttons, grouping, raised/pressed/active | E | `panel_chrome.rs:495-625`, `main.rs:8881-8930`, `task_groups.rs` | — |
| App icons on task buttons | M | Label only (`main.rs:8905`); no XDG icon lookup anywhere (`grep Icon=` empty in `installed_apps.rs`) | new `app_icons.rs`: `app_id` → desktop id (basename/`StartupWMClass`) → `Icon=` → PNG in theme dirs (Luna → hicolor 16/24/32/48); no SVG renderer in tree (no resvg) → generic glyph fallback |
| Flash/attention on tasks | platform limit | `zwlr_foreign_toplevel` has no urgency state; labwc 0.7.x exposes none. Tray SNI attention exists (`main.rs:9079`) | docs |
| Task right-click window menu | M | Right click = left click (`main.rs:14961-14967`). XP subset available via foreign-toplevel: Restore, Minimize, Maximize, Close (Move/Size not available → omit) | `main.rs` glue + `window_lifecycle.rs` |
| Quick Launch | P | Fixed `applications/terminal/show-desktop` glyphs (`main.rs:8745-8790`, `luna_taskbar.rs:97`); no browser/user items | recipe vocabulary (LX0) + `desktop:` ids |
| Tray (SNI) | E | `tray.rs`, popup `luna-tray-popup` capture | — |
| Clock | P | 12/24 h `luna_clock.rs:36-40`, calendar popup on click `main.rs:14956`; no hover date tooltip (no tooltip primitive in RicePlate) | `main.rs` + small `tooltip` primitive in core |
| Start button | E | 94 px full-height anti-aliased capsule (flat left, round right), tilted four-colour RiceBowl seal, bold-italic `start` label with shadow, distinct hover/pressed faces; 30 Nov 2026 Lane V | `luna_chrome.rs` |
| Panel height | P | 40 px (recipe allows 28–64, `recipes.py:621`); XP is 30 px. Owner decision D3 (touch targets vs fidelity) | recipe |

### 3.5 Start menu (item 5)

**LX4 (29 Nov 2026): the table below is the pre-LX4 audit; see the LX4 status.** Was: logical 320 × 304 raster smoothed up to 400–560 px
(`native_menu.rs:17-75`, `main.rs:6840-6858`), so text is resampled, not
rendered at output size. Header has `Find`/`Saved` buttons
(`native_menu.rs:23-29`, `main.rs:10137, 10382`); footer Lock / Log off /
Close (`native_menu.rs:20-23`, `main.rs:10816-10832`).

| XP element | State | Evidence / gap | Backend |
| --- | --- | --- | --- |
| User tile + name | E | capture `luna-start-menu` | — |
| Pinned Internet / E-mail | P | Hard-coded Firefox/Chromium/Thunderbird/Evolution preference in apps-list (`native_menu.rs:440-460`); not the *default* handler, no "Internet"/"E-mail" captions | `gio mime x-scheme-handler/https` and `…/mailto` (GLib, already used for `gio launch`); `xdg-settings` not installed by default. Hide row when no handler |
| Pinned user items | P | "Saved" view + F2 pins (`menu_pins.rs:103`), but in a separate view, not the XP pinned area | `menu_pins.rs` |
| Most frequently used | P | MRU of 8 (`menu_recents.rs:21, 229`), disabled in nested; XP uses frequency | extend private JSON to bounded counts + decay (schema bump, migration test) |
| All Programs categories / cascade | M | Flat searchable list; no `Categories=` parsing (`installed_apps.rs`) | XDG `Categories=` → freedesktop main categories; cascading flyout in RicePlate |
| My Documents / Pictures / Music / Computer | E | `luna_places.rs:50-80` (`xdg-user-dir`, `gio open`) | — |
| My Recent Documents ▸ | M | none | read-only bounded parse of `$XDG_DATA_HOME/recently-used.xbel`; `gio open`; hidden/empty state |
| Control Panel | E | `settings` → Luna Control Panel (`main.rs:6677`, `luna_control_panel.py`) | — |
| Printers and Faxes | M | none | show only if `lpstat` / CUPS socket and `system-config-printer` desktop entry exist |
| Help and Support / Run… | E | `luna_dialog.rs:14-19` | — |
| Search | P | `Find` header view searches apps only | move to right column; files only via an installed search tool's desktop entry, else apps-only label |
| My Network Places | P | desktop icon only (`luna_places.rs:51-55`, `network:///`) | add as menu action |
| Section headings "Places"/"Session", "Notifications" row | non-XP | recipe groups (`xp-luna-columns.json:96-125`) | recipe v13 |
| Log Off / Turn Off Computer footer | M | Lock / Log off / Close; `Log out (N/A)` (`native_menu.rs:385`) | see 3.6 |

### 3.6 Session dialogs (item 6)

* **"Log out (N/A)"** comes from `logout_available()` (`main.rs:9791-9801`):
  false whenever `RICEBOWL_DE_NESTED=1` (all nested previews and the
  captures) or `LABWC_PID` is missing. In a full login it is enabled and
  runs `labwc --exit` (`main.rs:6681`) with no confirmation. Expected, but
  the label should read "Log Off (unavailable in preview)".
* **Log Off dialog** — M. XP: "Switch User / Log Off / Cancel". Honest
  mapping: Lock (existing `ricebowl de lock`), Log Off (`labwc --exit`),
  Cancel. No "Switch User" (needs DM `SwitchToGreeter`; out of scope).
* **Turn Off Computer dialog** — M. Existing adapter only does
  lock + `loginctl suspend` (`settings_backend.py:613-646`) with denial
  detection (`macrice/authorization.py:33`). Needed: query
  `org.freedesktop.login1.Manager.Can{Suspend,PowerOff,Reboot,Hibernate}`
  (`yes`/`challenge`/`no`/`na`) and call `Suspend/PowerOff/Reboot(true)`;
  `challenge` → polkit agent (already supervised in `session.py`), `no/na` →
  disabled button with reason, denial → visible message, nested → all
  disabled. Hibernate only on Shift and only if `CanHibernate=yes`.

### 3.7 Desktop (item 7)

| Aspect | State | Evidence / gap |
| --- | --- | --- |
| Label style white + shadow, cobalt selection | E | `main.rs:11474-11520`; captures confirm white labels |
| Right-click menu | P | (now the native RicePlate desktop menu, same rows as LX6, see D4 note; was) labwc root menu: Arrange Icons, New Folder, Refresh, Properties (`recipes.py:1476-1495`) **followed by the rice's Programs/Places/Session submenus** (`:1496-1518`) — not XP. Missing: Arrange Icons By ▸ (Name/Type/Modified, Auto Arrange), New ▸ Shortcut/Text Document, Paste. Properties → Luna settings `appearance` (`main.rs:3750`) — E |
| Selection rectangle | E | `desktop_pointer.rs` + a transparent per-output Bottom layer under the icons (D4 reversed, below); left-drag on empty desktop draws the XP rectangle and selects the icons it covers; Escape cancels |
| Keyboard nav / type-to-select / multi-select | E | `desktop_selection.rs`, roadmap :394, :642 |

### 3.8 Alt+Tab and lock (item 8)

* Alt+Tab — P: works (labwc default), unstyled: no `osd.*` keys, no
  `<windowSwitcher>` fields, no OSD font. Icon grid impossible (3.1).
* Lock — P: `swaylock -f` with defaults (white). Luna: `--color`,
  `--inside-color`, `--ring-color`, `--key-hl-color`, `--font` from a fixed,
  validated palette, one shared argv builder (§2.4).

### 3.9 Notifications / OSD (item 9)

* Volume/brightness OSD, notification centre (RicePop): E (`osd.rs`,
  `ricepop.rs`).
* Popup balloons: P — Mako uses `resources/mako.conf` (DND mode only) or
  user font/timeout prefs (`notification_prefs.py:105-113`); no Luna
  balloon style (pale-yellow `#ffffe1`, 1 px dark border, Tahoma, anchored
  bottom-right above the taskbar).

### 3.10 Tray status (item 10)

* Network (nmcli, 30 s worker, `system_status.rs:290-320`,
  `main.rs:1284`) and volume (event-driven `pactl subscribe`,
  `system_status.rs:353`) — E.
* Battery — P: sysfs once per minute on the clock tick (`main.rs:1528-1531`),
  no UPower (`upower` not installed in CI; standard on Mint), no
  `scope` filter, `N/A` shown without battery, no low/critical warning, no
  AC plug/unplug event. Plan: UPower `DisplayDevice` via D-Bus
  (`zbus`/`dbus` already in `Cargo.lock` transitively — confirm features),
  sysfs fallback, hide widget when no system battery, RicePop warning at
  UPower `WarningLevel` Low/Critical.

### 3.11 Sounds (item 11) — M (optional)

No sound code or assets. Only original sounds, off by default, played via
`pw-play`/`canberra-gtk-play` if present; never block logout/shutdown.

### 3.12 Shortcuts (item 12)

| Key | State | Evidence |
| --- | --- | --- |
| Win+D Show Desktop | E | `luna_hotkeys.py:14` → `luna_desktop_ipc.rs:37` (native, non-nested only) |
| Win+E My Computer | E | `luna_hotkeys.py:15`, `main.rs:3755` |
| Win+R Run | E | `luna_hotkeys.py:16` |
| Win+L Lock | E | `resources/labwc/rc.xml:12` |
| Alt+Tab, Alt+F4, Alt+Space | E | labwc defaults via `<default />` (`rc.xml:5`) |
| Print / Shift+Print | E | `rc.xml:16-21` (keybinds at :16, :19) |
| Ctrl+Esc open Start | M | no IPC request; add `start-menu` to `luna_desktop_ipc.rs:20-41` |
| Super alone | platform limit | labwc 0.7.x has no bare-modifier/onRelease binding |
| Win+M / Win+Shift+M | M | reuse `window_lifecycle::ShowDesktop` minimise set |
| Win+F Search, Win+Pause System, Ctrl+Shift+Esc | M | Find view; Luna settings `system`; installed task manager desktop entry only |
| A-F3 `bemenu-run` default | defect | dead default when bemenu absent; override in private rc.xml |

## 4. Work packages (hotspot-risky first)

All packages: opt-in Luna only, XFCE untouched, `[skip ci]` commits, local
CI receipt per `docs/de-integration-governance.md`, labwc smokes on **both**
`/usr/bin/labwc` 0.7.1 and `/opt/labwc-sg5/labwc` 0.7.2. Hotspots:
`main.rs`, `session.py`, `recipe.rs`, `recipes.py`, `settings.py`.

### LX0 — Recipe schema v13 for XP Start/Quick Launch vocabulary (shell + integration) · M
* Files: `macrice/de/recipes.py` (MENU_ACTIONS, group limits, migration
  12→13), `components/riceplate-wayland/src/recipe.rs`, `macrice/de/creator_schema.py`,
  `examples/wayland/xp-luna-columns.json`, `RICEPACK_SPEC.md`.
* New fixed actions: `internet`, `email` (resolved default handlers),
  `recent-documents`, `printers`, `search`, `network`, `turn-off`, `log-off`;
  new content kinds `pinned`, `frequent`; Luna right-column limit ≈ 12;
  no free-form commands.
* Tests: Python/Rust parity tests on the same fixtures; v12 files still
  load unchanged; malformed/duplicate/oversize rejected; Creator round-trip.
* Accept: one shared vocabulary in both validators; all other rices
  byte-identical output; `local_ci` green.

### LX1 — Real labwc Luna window chrome (system lane owns `session.py` glue) · M
* Files: `macrice/de/window_chrome.py`, new `assets/themes/RiceBowl-Luna/openbox-3/{themerc,*.png}`
  (original art + provenance in `assets/trusted-*.json`), `session.py`
  (private `XDG_DATA_DIRS` prepend, `<theme><name>`, `<cornerRadius>`,
  `<font place=…>`, `<windowSwitcher>`), `recipes.labwc_menu` (XP
  `client-menu`; drop rice groups from the desktop root menu for Luna),
  fix §2.1/§2.2 tests and `smoke_luna_window_chrome.sh`.
* Backend: labwc named theme + `themerc-override`, `osd.*`, `menu.*`.
* Tests: unit — every emitted key ∈ the 0.7.x key set (table copied from
  `theme.c`, fail on unknown key); PNG sizes/alpha; rollback restores
  non-Luna config byte-identically. Smoke — grim pixel probes of titlebar
  height, button hover, inactive colour, Alt+Tab OSD and client-menu on both
  labwc versions, for full-login, nested and live-switch start paths (§2.5).
* Accept: no ignored keys; 28–30 px titlebar with Luna PNG buttons; documented
  flat-title limit.

### LX2 — Private app appearance + Tahoma font (system lane) · M/L
* Files: new `macrice/de/luna_appearance.py` (env + fontconfig + dconf
  overlay), `session.py` glue, `assets/themes/RiceHub-Luna/gtk-4.0/gtk.css`,
  `macrice/de/diagnostics.py` (report missing `fonts-wine`,
  Qt platformtheme, cursor theme), RicePlate trusted font table
  (`system_fallback.rs`/`style_art.rs`), packaging Recommends
  (`fonts-wine`, `qt5/qt6-gtk-platformtheme`, `dmz-cursor-theme`).
* Backend: `GTK_THEME`, `XDG_DATA_DIRS`, `FONTCONFIG_FILE`,
  `XCURSOR_THEME/SIZE`, `QT_QPA_PLATFORMTHEME`, dconf profile or journaled
  gsettings (D2).
* Tests: unit — env only set for Luna, absent tools → no variable and a
  diagnostics row, user `~/.config` untouched (tmp HOME hash before/after),
  crash-reconcile restores. Smoke — GTK3 test window under labwc reports
  `gtk-theme-name`, `gtk-icon-theme-name`, font family via GI; Thunar
  capture; `fc-match Tahoma` inside vs outside session.
* Accept: GTK3/Qt apps themed when packages exist, honest "unstyled"
  otherwise; logout leaves no persistent change.
* **Status (29 Nov 2026): DONE** except the Thunar capture (LX10 gallery)
  and the RicePlate Tahoma table (moved to LX4); see the roadmap entry.

### LX3 — Turn Off Computer / Log Off dialogs (system backend + shell UI) · M
* Files: `settings_backend.py` (`power_query()` +
  `power_action(suspend|poweroff|reboot|hibernate)`), `macrice/cli.py`
  (`ricebowl de` dispatch) `ricebowl de power --query|--action` (fixed argv, JSON), Rust
  `luna_dialog.rs` (`Kind::TurnOff`, `Kind::LogOff`), `menu_chrome.rs`
  footer, small `main.rs` glue.
* Backend: logind `Can*`/`Suspend`/`PowerOff`/`Reboot` over D-Bus
  (`busctl`/`gdbus` or Python `Gio`), polkit agent, lock before suspend.
* Tests: unit — yes/challenge/no/na → enabled/auth/disabled; denial and
  timeout surface errors; nested → all disabled; no call without
  confirmation. Smoke — nested dialog keyboard (Tab/Enter/Esc), private
  bus with a fake `org.freedesktop.login1` *test fixture* asserting the
  exact method called (never real poweroff in CI).
* Accept: XP footer "Log Off" / "Turn Off Computer"; no fake power actions.
* **Status (29 Nov 2026): DONE.** logind via `busctl` (fixed argv) and the
  `ricebowl de power` JSON CLI; Turn Off and Log Off dialogs with keyboard,
  AT-SPI and real disabled reasons; the LX9 log-off chime is wired in. No
  Switch User (no DM backend). The `luna-power-dialog` smoke uses a fake
  login1 fixture and passed on labwc 0.7.1 and 0.7.2. Start's footer has no
  Close button any more (Esc or an outside click closes it). Physical
  suspend/poweroff/polkit checks stay open (§6).

### LX4 — XP Start menu structure at native resolution (shell lane; needs LX0, LX3) · L
* Files: `native_menu.rs` (new Luna layout, remove Find/Saved header for
  Luna, pinned/frequent/All Programs), `menu_chrome.rs`, `menu_recents.rs`
  (bounded counts, schema migration), `installed_apps.rs` (`Categories=`),
  new `recent_documents.rs` (xbel, read-only, size/entry caps),
  `main.rs` painter (render at output size; keep hit-geometry tests).
* Backend: `gio mime`, XDG desktop entries/categories,
  `recently-used.xbel`, `xdg-user-dir`, CUPS presence.
* Tests: unit — default handler absent/present, MFU ordering and decay,
  category mapping, xbel malformed/huge/symlink, right-column keyboard
  order. Smoke — virtual-pointer cascade into All Programs ▸ Accessories,
  Recent Documents flyout, captures at 1024×768/1366×768/1920×1080/1.25×.
* Accept: XP two-column layout with real items, sharp text at each size,
  AT-SPI names updated.
* From LX2: prefer Wine's Tahoma (`/usr/share/wine/fonts/tahoma{,bd}.ttf`,
  trusted-table rules of `system_fallback.rs`) over the embedded Liberation
  Sans for `builtin-luna-ui`, with an injectable font source so visual tests
  stay deterministic and a measured PSS cost for fontdue's eager glyphs.
* **Status (29 Nov 2026): DONE** (local evidence, no hardware claim).
  `luna_start.rs` paints the v13 Start menu at output resolution: text,
  panels, rules and highlights are drawn at output pixels (the old 320×304
  bitmap upscaling is no longer used for Start); only the small original
  pixel-art pictograms are resampled. At fractional scales the Start surface
  uses `wp_fractional_scale_v1` + `wp_viewporter` (both in labwc 0.7.1/0.7.2),
  so text is sharp at 1.25×. Hit geometry stays in the 320×304 logical units
  (pointer automation and keyboard order unchanged); base sizes per output are
  unchanged. Header: avatar + `$USER`, no Find/Saved buttons (typing and F3
  still work). Left: Internet/E-mail with the default handler's name
  (XDG `mimeapps.list` `[Default Applications]`, the lookup `gio mime` does,
  in-process; then the fixed list; disabled with reason if none), MFU from
  `menu_recents.rs` schema 2 (bounded launch scores, ~14-day half-life,
  schema-1 migration), All Programs ▸ category ▸ program cascade from
  `Categories=` (`installed_apps::Category`; typing still filters in the same
  editable view, IME/AT-SPI unchanged). Right: My Recent Documents ▸ from
  `recently-used.xbel` (`recent_documents.rs`: `O_NOFOLLOW`, 1 MiB, 2000
  bookmarks scanned, 15 shown, `file://` only, opened with `gio open`),
  Printers and Faxes enabled only when CUPS (`lpstat -e`, 400 ms bound, only
  if the CUPS socket exists) lists a queue *and* a printer settings tool is
  installed, else greyed with the reason. Cascades grow the surface to the
  right (transparent outside the columns) and shift left on narrow outputs.
  Font: the already-parsed embedded Liberation Sans by default. Wine Tahoma
  was measured at +6.9 MB PSS (fontdue geometry for both faces; 18.6 vs
  25.5 MB, labwc 0.7.1, 1024×768, Start opened), over the few-MB budget, so it
  is opt-in only (`RICEBOWL_START_FONT=tahoma`, trusted paths, never
  embedded). Tests: Rust unit (geometry per size/scale, default
  handler, MFU decay/migration, categories, xbel malformed/huge/symlink,
  cascade keyboard/hits, painter crispness/transparency) and the
  `luna-start-menu` local CI step (`scripts/smoke_luna_start_menu.sh`) on
  labwc 0.7.1 and 0.7.2: hover-open cascade, launch through it, Recent
  Documents open, keyboard Down/Right/Right/Enter, captures at
  1024×768/1366×768/1920×1080/1.25×. Not done: user pins in the pinned area,
  My Network Places in the recipe, XP's multi-column overflow (cascades scroll
  instead, 14 rows), hover-open delay. Printers with a real CUPS queue were not
  exercised (no CUPS here); Orca reading of the cascade is a physical check.

### LX5 — Taskbar polish (shell + core) · M
* Files: new `app_icons.rs`, `panel_chrome.rs`, `main.rs` (task right-click
  menu, tooltip primitive, Start button), `luna_taskbar.rs`, `power.rs`
  (scope filter, hide when absent, UPower), `hardware_status.py` (scope).
* Backend: XDG icon theme spec (PNG only), foreign-toplevel, UPower D-Bus.
* Tests: unit — icon resolution chain/size caps/fallback, battery scope and
  no-battery hiding, UPower absent → sysfs. Smoke — task button icon probe
  with `foot`, right-click Minimize/Close on a real window, tooltip appears
  after hover delay.
* Accept: icons on tasks, XP task menu subset, no `N/A` battery on desktops.
* **Status (29 Nov 2026): DONE except UPower and the clock tooltip.** Battery
  scope filter; battery item hidden when no system battery exists; task-button
  PNG icons (`app_icons.rs`: desktop `Icon=` -> RiceHub-Luna-Icons / hicolor /
  Adwaita PNG -> generic glyph; no SVG); task right-click menu with Minimize or
  Restore and Close only (`task_menu.rs`). Smoke `luna-taskbar-menu` on labwc
  0.7.1 and 0.7.2. Not done: UPower (no cheap D-Bus helper; sysfs stays), clock
  hover tooltip (no tooltip primitive), Start button font.

### LX6 — Desktop context menu + optional selection rectangle (desktop lane) · M (+L if D4 = yes)
* Files: `recipes.labwc_menu` (Luna root menu: Arrange Icons By ▸, Refresh,
  New ▸ Folder/Shortcut/Text Document, Properties), `luna_desktop_ipc.rs`,
  `desktop_layout/actions.rs`. Rubber band only if RicePlate takes over the
  wallpaper on a background layer (D4).
* Tests: unit — IPC parse of new commands, nested hides writes. Smoke —
  root menu items exist and act on a temp `XDG_DESKTOP_DIR`.
* **Status (29 Nov 2026): DONE (D4 = no).** Root menu: Arrange Icons By >
  Name, Refresh, New > Folder / Text Document, Properties. New real IPC
  `new-text-document` (`O_EXCL|O_NOFOLLOW`); Arrange orders shortcut icons by
  name. Absent by design: Type/Size/Modified, Auto Arrange, New > Shortcut,
  Paste. (The selection rectangle was added later, see D4.) Smoke `luna-taskbar-menu` on labwc 0.7.1/0.7.2.

### LX7 — Balloons, lock screen, Alt+Tab font (system lane) · S
* Files: `notification_prefs.py`/`session.py` (Luna Mako section),
  `lock.py` + `settings_backend.py` (shared swaylock argv builder).
* Tests: unit — rendered Mako config/argv exact strings; prefs override
  order. Smoke — `notify-send` capture; swaylock colours via nested
  ext-session-lock capture.
* **Status (29 Nov 2026): DONE** (LX7 balloons + shared Luna swaylock argv, real
  `notify-send` and ext-session-lock captures on 0.7.1/0.7.2). Not done: Alt+Tab
  font beyond LX1's OSD font; the balloon style follows the login rice, not a
  live switch.

### LX8 — XP shortcuts (shell; `luna_hotkeys.py`, `luna_desktop_ipc.rs`) · S
* Ctrl+Esc → `start-menu`, Win+M / Win+Shift+M, Win+F, Win+Pause,
  Ctrl+Shift+Esc (only with installed task manager), override A-F3.
* Tests: `test_luna_hotkeys.py` render/rollback; `smoke_luna_hotkeys.sh`
  via `wtype`.
* **Status (29 Nov 2026): DONE.** Win+M/Win+Shift+M use labwc `ForEach`
  (restore brings back every minimized window). Win+Pause opens the Control
  Panel overview (no System Properties page). Ctrl+Shift+Esc is bound only
  with an installed task manager. Win+F is the apps/actions Find view.

### LX9 — Optional original sounds · S
* Off by default; original assets with provenance; `pw-play` if present.
* **Status (29 Nov 2026): DONE**; the log-off chime is wired into LX3's
  Log Off dialog. Not verified audibly (no audio device in CI).

### LX10 — Acceptance and docs (integration) · S
* Re-capture the gallery, update `WAYLAND_XP_LUNA_PARITY.md`,
  `RICEBOWL_DE_ROADMAP.md`, README status, `docs/xp-luna-first-acceptance.md`
  (manual matrix), list platform differences (§1, §3).

## 5. Owner decisions

* **D1** Stay on labwc 0.7.x (flat titles, 26 px buttons, text Alt+Tab) or
  plan a separate pin bump (gradients/title icons need ≥ 0.8; not
  verified here). Default: stay.
* **D2** GTK icon/cursor/font: dconf profile overlay (private, preferred,
  needs proof) vs journaled global gsettings with restore.
* **D3** Taskbar 30 px (XP) vs current 40 px.
* **D4** RicePlate-owned wallpaper surface to enable the selection rectangle.
* **D5** Accept LGPL Wine Tahoma as a runtime Recommends (not embedded).

### Decisions taken (28 Nov 2026, delegated by the owner)

* **D1 = stay on labwc 0.7.x.** It is what Ubuntu 24.04 / Mint 22 ship (0.7.1)
  and what local CI pins (0.7.2). Flat titlebars, 26 px button slots and the
  text-only Alt+Tab list are documented platform differences.
* **D2 = session-only, no global writes.** Use `GTK_THEME`, `XCURSOR_*`, a
  private `XDG_CONFIG_DIRS`/`XDG_DATA_DIRS`/fontconfig prepend and, only if
  proven by a test, a private dconf profile. Never run global `gsettings set`.
  Whatever cannot be applied session-only is reported honestly as unstyled.
* **D3 = 30 px taskbar** for Luna at scale 1 (scaled with the output).
* **D4 = no (superseded 30 Nov 2026, see below).** No RicePlate-owned wallpaper surface and no selection
  rectangle in this phase; documented as a platform difference.
* **D4 reversed (30 Nov 2026, owner request): XP desktop pointer behaviour.**
  The wallpaper stays `swaybg`'s; RicePlate instead adds one fully transparent
  Bottom-layer surface per output, created BELOW the icons, that receives
  empty-desktop input (its buffer is never written except while a band is
  drawn, so no resident memory). Consequences: left-drag draws the selection
  rectangle and selects every icon it overlaps (Ctrl keeps the old selection);
  right-click on empty desktop opens the native Luna desktop menu (Arrange
  Icons By Name, Refresh, New Folder, New Text Document, Properties; same
  handlers as the private IPC) and replaces the labwc root menu in the native
  Luna session; right-click on an icon still opens the shortcut menu. Icon drag
  snaps on drop to the layout grid (112x96 cells, origin 8 px / panel+8 px,
  nearest FREE cell; XP's own 75x75 grid does not fit the 104x88 icon
  surfaces) and persists in the private layout file; a release beyond the
  output edge cancels. Escape cancels a band or drag through a bounded 8x8
  keyboard witness that lives only for the gesture (needs a seat keyboard).
  Not done: middle-click labwc client list on the desktop, Auto Arrange, grid
  toggle, and a wallpaper drawn by RicePlate (needs a JPEG decoder; swaybg is
  still required, see the session warning when it is missing). Smoke
  `luna-desktop-pointer` on labwc 0.7.1/0.7.2.
* **D5 = yes.** Wine's LGPL Tahoma (`fonts-wine`) is a runtime Recommends,
  never embedded, with Liberation Sans fallback.

Execution lanes (each package lands on `main` separately, after its tests):
* **System lane (Python):** LX1 → LX2 → LX7 → LX8 → LX9.
* **Shell lane (Rust):** LX0 → LX3 → LX4 → LX5 → LX6.
* **Integration:** LX10 plus the full local CI receipt after both lanes.

## 6. Still open regardless of software

Physical Mint/ThinkPad sign-off (`RELEASE_1_0_GATES.md`): real suspend /
poweroff / reboot via the new dialog, polkit prompts, battery/AC events,
HiDPI, Orca, multi-monitor. Never inferred from local CI.

### Status note (29 Nov 2026): native smoke
* Fixed on main (13937fc4): RiceClip pinned to Gdk 3.0 (an installed `gir1.2-gtk-4.0` made it load Gdk 4 and exit); Luna icon-surface leave no longer resets the double-click timer on labwc 0.7.2.
* **Open, pre-existing, not covered by the `native-smoke` CI step (it runs labwc 0.7.1):** on labwc 0.7.2 the Type-to-Select check fails because the shortcut/file focus surface drops from Exclusive to OnDemand and labwc moves the keyboard away (same cause as the SG1 panel-lease fix 4ab62570). Candidate fix: keep that focus Exclusive for its bounded 5 s life and release it on pointer leave. Not done; would also change 0.7.1 behaviour.

### Final status (29 Nov 2026)
LX0–LX10 are on main. Exact-main evidence: local CI [receipt](evidence/local-ci/9163b1d9809f/summary.md) on `9163b1d` (85 PASS, 0 FAIL, only dispatch-only `portal-gpu-frame` BLOCKED), two-session byte-identical packages ([comparison](evidence/local-ci/9163b1d9809f/sg6-comparison.json)), SG7 [dossier](evidence/sg7/9163b1d9809f.md). Open: labwc 0.7.2 type-to-select focus; Start-menu keyboard focus only unit-tested under headless labwc; 12 older Luna gallery frames still show the 40 px taskbar; UPower/clock tooltip/arrange-by-type skipped; all physical-device checks (see `docs/laptop-trial-plan.md`).
