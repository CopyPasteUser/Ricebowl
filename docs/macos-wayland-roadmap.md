# Meridian: a macOS-inspired rice for the native Wayland session

**Audience:** an AI coding agent (Gemini) working alone in this repository, and the
owner who reviews its results. Written 8 December 2026 against `main` at the time
XP Luna was accepted for daily use. Status: **roadmap, nothing implemented.**

## Kurzfassung (für den Owner)

Meridian ist eine Mac-artige Oberfläche (Look von macOS Big Sur bis Sequoia) für die
optionale RiceBowl-Wayland-Sitzung, gebaut auf demselben Programm wie XP Luna. Zuerst
wird dieses Programm so umgebaut, dass es nicht mehr nur XP kennt (Phase M1, an XP
Luna ändert sich dabei kein Pixel). Danach folgen in dieser Reihenfolge: Dock,
Menüleiste oben, Fenster und Tastenkürzel, Kontrollzentrum, Spotlight und Launchpad,
Schreibtisch und Finder-Look, Systemeinstellungen, Feinschliff und dein Test am
Laptop. Was unter labwc 0.7 nicht geht, steht in §4 und wird nicht vorgetäuscht.
Offene Entscheidungen von dir stehen in §6.

---

## 1. What the owner decided

These are settled. Do not reopen them; if one turns out to be impossible, stop and
report instead of choosing something else.

| # | Decision |
| --- | --- |
| D1 | Target look: **macOS Big Sur to Sequoia** (rounded, flat, light and dark appearance, matte translucent surfaces). Not Tahoe "Liquid Glass", not classic Aqua. |
| D2 | Priority, in this order: **Dock**, **menu bar at the top**, **windows, shortcuts and gestures**. Spotlight and Launchpad follow; they are required but not first. |
| D3 | Menu bar: **bold name of the active app plus fixed menus** that work the same for every app (window and app commands RiceBowl can really perform). **No** per-application global menus (DBusMenu / appmenu): they work only for some toolkits, and Firefox and GTK4 apps never export them. |
| D4 | **Approach A:** generalize the existing native shell (RicePlate, `components/riceplate-wayland`) so it is no longer XP-only, then build Meridian as a second profile of the same program. No copy of the shell, no third-party dock or bar. |
| D5 | The agent works **in this repository, under the same rules as the agent that built XP Luna** (§2). |

My own calls (the owner may change them; nothing below depends on them being final):

- Working name **Meridian**, recipe id `meridian`. Never call it "macOS", never use
  Apple product, release or font names in ids, labels or assets.
- UI font **Inter** (SIL OFL, packaged by Debian/Ubuntu as `fonts-inter`; installed on
  the owner's laptop). It is a dependency, not a bundled copy.
- The "Apple menu" is the **RiceBowl mark** (`assets/ricebowl-symbolic.svg`), never an
  apple or any Apple glyph.

## 2. Rules you must follow

These come from `AGENTS.md`, `docs/de-integration-governance.md` and the owner. They
override anything else in this document.

**Repository and git**

1. Work on `main`. Before every push: `git fetch origin && git rebase origin/main`.
   Never `--force`. Never push to other branches unless the owner says so.
2. Every commit message contains `[skip ci]` and ends with an attribution trailer:
   `Co-Authored-By: Gemini 4 Neon <noreply@google.com>` unless the owner gives you
   another one. GitHub Actions are not used.
3. Small, focused commits. One work package can be several commits; never mix two
   packages in one commit.
4. Never commit secrets, owner screenshots or anything from `~/.config`.

**Safety of the owner's machine and session**

5. The owner uses the native Wayland session **daily with XP Luna**. XP Luna must keep
   working exactly as it does now at every commit you push (§5, gate G-LUNA).
6. The XFCE/X11 session is untouched: do not edit XFCE code paths, the default
   session, display-manager settings or global defaults.
7. Never touch the owner's real `~/.config`, `~/.local` or running session. Test only
   in disposable sessions (§7). Never `pkill labwc`, never kill processes you did not
   start.
8. Never install packages, change system settings or upgrade labwc without the owner's
   explicit OK in chat. Building `.deb` files is fine; installing them is not.
9. Never capture the owner's real screen. Screenshots come only from your own headless
   or nested compositors.

**Product rules**

10. No Apple assets: no logos, icons, wallpapers, cursors, sounds, SF fonts, or
    traced/recoloured copies of them. Every image is original (drawn or generated in
    this repo with its source) or appropriately licensed with recorded provenance.
11. Every control shows **real state**, including loading, unavailable, denied and
    error. Never fake Wi-Fi, Bluetooth, battery, volume or brightness. If Linux cannot
    do something, the control is absent or visibly unavailable with a reason.
12. Shared backends, different frontends: hardware and system access stays in the
    existing modules (`system_status.rs`, `brightness.rs`, `bluetooth.rs`, `power.rs`,
    `installed_apps.rs`, `helpers.rs`, `macrice/de/settings_backend.py`, …). Meridian
    adds new **views**, never a second backend for the same thing.
13. Missing tools (Rust 1.88.0, labwc, Mako, the CI container) are **blockers**: say so
    and stop that step. Never replace a real check with a mock to get a green result.
14. Never claim device success from CI. The owner tests on the laptop (§5, M14).
15. Keep `README.md` and the roadmaps truthful: no numbers that were not measured, no
    "done" for something only partly working.

**Per work package, before you call it done**

- `cargo +1.88.0 test`, `cargo +1.88.0 fmt --check` and
  `cargo +1.88.0 clippy --all-targets -- -D warnings` in
  `components/riceplate-wayland`.
- The matching `pytest` files, run with a clean environment (the shell you run in may
  be inside the owner's RiceBowl session and leak `RICEBOWL_*` variables):
  `T=$(mktemp -d); env -i PATH=/usr/bin:/bin HOME=$T LANG=C.UTF-8 python3 -m pytest -q tests/<file>.py`
- The local CI steps listed in the package, run on the **exact committed SHA** (§7),
  with the receipt committed under `docs/evidence/local-ci/<sha12>/`.
- A dated status line in §8 of this file: what changed, what was seen, what is still
  open.

## 3. How the shell works today (read this before changing anything)

| Area | Where | What to know |
| --- | --- | --- |
| Native shell | `components/riceplate-wayland/src/` (≈84 000 lines of Rust; `main.rs` alone ≈26 000) | One process draws panel, Start menu, desktop icons, popups, dialogs, OSDs, tooltips as `wlr-layer-shell` surfaces with software rendering into shm buffers. |
| Recipe (Rust) | `recipe.rs` | Parses and validates recipe JSON, schema versions **1–13**. `PanelStyle` is the parsed result; `Widget` enum lists panel widgets. **One panel only** (one layer surface plus per-output mirrors). |
| Recipe (Python) | `macrice/de/recipes.py` | Second, independent validator of the same schema; used by `ricebowl de` commands, Creator and the session. Both validators must accept and reject the same files. |
| Shipped recipes | `examples/wayland/*.json` (installed to `/usr/lib/ricebowl-wayland/examples/wayland/`) | `xp-luna-columns.json` is the live daily driver. |
| XP-only behaviour | about **200 places** compare the recipe id with `"xp-luna-columns"`: ≈113 in `main.rs`, the rest in `recipe.rs`, `native_menu.rs`, `menu_recents.rs`, `panel_chrome.rs`, `task_navigation.rs`, `text_render.rs`, `menu_chrome.rs`, and in Python (`session.py`, `window_chrome.py`, settings and Luna modules). | This is what Phase M1 replaces. `grep -n '"xp-luna-columns"'` finds them. |
| Session | `macrice/de/session.py`, `session_services.py`, `supervisor_wait.py` | Starts labwc with a private generated config (rc.xml, menu.xml, themerc-override, autostart), RicePlate, Mako, swayidle, locker. `FIRST_LOGIN_RECIPE = "xp-luna-columns"`. |
| Window decorations | `macrice/de/window_chrome.py` | Generates the labwc themerc from the recipe; only keys that **both** labwc 0.7.1 and 0.7.2 parse are allowed (unit-tested). |
| Hotkeys | `macrice/de/luna_hotkeys.py`, `session.py` | labwc keybinds; shell commands go through `riceplate-native --desktop-command <name>`. |
| Settings app | `macrice/de/settings.py` (GTK), `luna_control_panel.py`, `settings_backend.py`, `daily_settings.py` | The XP "Control Panel" is a view over shared backends. |
| File manager | external `ricefield`, themed per rice via `macrice/de/riceprofile.py` | Opened by `luna_places.rs`. |
| Strings | `components/riceplate-wayland/src/ui_language.rs`, `macrice/de/ui_catalog*.py` | Every visible string needs a German entry; a test fails on untranslated UI literals. |
| Tests | `tests/` (pytest), `#[cfg(test)]` in Rust, `scripts/smoke_*.sh` (real labwc, headless, virtual pointer/keyboard) | The `luna-*` smokes are the regression net for XP Luna. |
| Local CI | `scripts/local_ci.sh` (`--list` shows ≈95 steps) | Runs in the nspawn container `/var/lib/machines/rbci` (§7). |

## 4. Platform limits (labwc 0.7.1 on the owner's Mint 22.1, 0.7.2 in CI)

Verify each "no" yourself before building around it, and record the evidence (man
page section, labwc source file, or a failing experiment). If you find a way that works
on **both** 0.7.1 and 0.7.2 without forking labwc, use it and update this table.

| Mac behaviour | On labwc 0.7.x | What Meridian does |
| --- | --- | --- |
| Close/minimize/zoom buttons on the **left** of server-side titlebars | No: button order is fixed (min/max/close on the right, menu on the left); no layout key in 0.7.x | Mac colours and round "traffic light" images on the right until the owner decides O-M1. Client-side-decorated GTK apps *can* put them left via the GTK `gtk-decoration-layout` setting (`close,minimize,maximize:`). |
| Rounded window corners | Top corners only (`<theme><cornerRadius>`) | Use it; bottom corners stay square. |
| Window drop shadows | No | None. Do not fake them with extra surfaces. |
| Blur/vibrancy behind windows | No compositor blur | Translucency only where RicePlate draws over **its own wallpaper** (menu bar, dock, Spotlight over the desktop): blur the wallpaper pixels it already has. Over windows the surfaces become opaque-ish (tinted); document this. |
| Live window thumbnails (Mission Control, Dock previews) | No toplevel capture protocol in 0.7.x | Mission Control shows window **cards**: app icon, title, size proportion; same honest limit as the XP taskbar preview (`task_preview.rs`). |
| Three/four-finger touchpad gestures system-wide | No gesture bindings; gestures go only to the client under the pointer | Keyboard shortcuts and hot corners first. See O-M2. Never read `/dev/input` directly. |
| Global per-app menus | Out of scope (D3) | Fixed menus. |
| Spaces | labwc workspaces exist (`<desktops>`, `GoToDesktop`, `SendToDesktop`); foreign-toplevel does not report a window's workspace | Spaces via labwc keybinds and the OSD; Mission Control lists only the current workspace's windows. |
| Hide app (Cmd+H) | `ForEach` + `If` with an identifier match, then `Iconify` | Implement through generated labwc actions or foreign-toplevel minimize of all windows with that app id. |
| Minimize "genie", window open/close animations | No | None. Dock magnification and shell-owned fades are fine. |
| Cmd key in applications | Apps use Ctrl; remapping Ctrl↔Super system-wide breaks Linux apps | Super = Cmd **for shell shortcuts only** (§M5). Never remap keys inside apps. |
| Real "Quit app" | No protocol to quit an application | "Quit" = close all its windows (foreign-toplevel `close`); label it honestly if an app stays running. |

## 5. Phases and work packages

Each package lists: **goal**, **touches**, **done when**. "Seen" means a screenshot from
a disposable headless session (§7) committed under `docs/evidence/meridian-<date>/`.

### Gate G-LUNA (applies to every commit from M1 on)

- All `luna-*` local CI steps PASS, plus `native-smoke`, `py-tests`, `rust-test`,
  `rust-clippy`, `rust-fmt`, `sg1-status`, `sg3-ricepop`.
- **M0's reference frames are reproduced pixel-identically** with the
  `xp-luna-columns` recipe (same scale, same fixtures). Any pixel difference is a
  failure unless the owner approved it in chat.
- If G-LUNA fails, fix it before any other work. Do not weaken a Luna test.

### Phase M0: Baseline (no code changes to the shell)

**M0-1 Reference frames.** Script `scripts/capture_luna_reference.sh`, run as a new
local CI step `luna-reference-frames` **inside the CI container** (fonts and labwc
there are fixed; the owner's laptop is not a stable reference), that starts a
headless labwc (like `scripts/smoke_luna_taskbar_menu.sh`), runs RicePlate with
`examples/wayland/xp-luna-columns.json` at 1024×768 scale 1 and 2560×1440 scale 1.6,
and captures: desktop, Start menu open, All Programs open, a task button menu, the
Volume card, the Power Meter card, the Log Off dialog, the lock scene render. Fixed
clock (`RICEBOWL_DE_FIXED_TIME` or add one), fixed fixtures, no network. Commit the
frames and their SHA-256 list. *Done when* two runs give identical hashes.

**M0-2 Capability map.** `docs/meridian-capability-map.md`: every
`"xp-luna-columns"` comparison (Rust and Python), grouped into named behaviours, for
example `start_menu.columns`, `taskbar.quick_launch`, `tray.status_cards`,
`dialogs.xp_session`, `desktop.xp_icons`, `lock.xp_scene`, `hotkeys.luna`,
`clock.luna_format`, `menu.xp_context_menus`. One row per comparison: file, line,
behaviour name, what it does. *Done when* the count of rows equals
`grep -c` of the literal across the tree.

### Phase M1: Make the shell profile-driven (no visible change)

**M1-1 Shell profile in the recipe.** Recipe schema **14** adds an optional
`"shell": {"profile": "<name>", "features": [...]}` (bounded list of known feature
names from M0-2). Schema ≤13 recipes with id `xp-luna-columns` get the Luna profile
implicitly, so the owner's saved selection keeps working. Both validators (Rust and
Python) accept/reject the same files; add malformed-pack tests (unknown feature,
duplicates, too many, wrong types). *Touches* `recipe.rs`, `recipes.py`,
`tests/test_de_recipes.py`, recipe migration tests. About twenty other Python modules
read `schema_version` (`creator_schema.py`, `pack.py`, `catalog.py`, `review.py`,
`render.py`, `drafts.py`, `visual_qa.py`, …: `grep -l schema_version macrice/de/*.py`).
Each must either handle 14 or refuse it with a clear message; none may silently
drop the `shell` block. Creator does not need to edit `shell` in this phase.

**M1-2 Replace the id checks.** Replace every `recipe.id == "xp-luna-columns"` with
`recipe.has(Feature::…)` (Rust) / `recipe.has_feature("…")` (Python), one behaviour
group per commit, following the capability map. Add a test that fails if the literal
`"xp-luna-columns"` appears outside the profile mapping, fixtures and docs. *Done when*
G-LUNA passes after every commit and the literal count outside the mapping is zero.

**M1-3 Split `main.rs` where you touch it.** Only move code you need for M2–M5 into
modules (`panel_layers.rs`, `bars.rs`, …). Pure moves in their own commits, no
behaviour change, G-LUNA green.

**M1-4 Multiple bars.** Today there is one panel. Generalize to an ordered list of
**bars**, each with its own edge (top/bottom/left/right), height, exclusive zone,
layout sections and per-output policy (`all`, `primary`). XP Luna is one bottom bar,
unchanged. Input hit-testing, keyboard focus traversal, auto-hide and mirrors work per
bar. *Done when* a test recipe with a top and a bottom bar renders and both take
clicks in a headless session, and G-LUNA passes.

### Phase M2: Meridian skeleton and look

**M2-1 Design tokens.** Light and dark palettes, accent colour, corner radii, menu bar
height (24 logical px), dock tile size (48 default, 32–96 setting), spacing, Inter
weights. Follow the system colour-scheme preference (`org.freedesktop.appearance
color-scheme` via the portal) with a manual override; switching does not need a
restart. Put tokens in the recipe, not in code.

**M2-2 Original assets.** Wallpaper(s) in light and dark (original, generated from a
script in this repo with its source and licence recorded, like `scripts/build_heritage_assets.py`),
system glyphs (Wi-Fi, Bluetooth, battery, volume, brightness, Control Center, search,
trash empty/full, Launchpad, Finder-like file manager, settings gear), traffic-light
titlebar button images for the labwc theme. Record provenance in
`docs/sg4-asset-rights-audit.md`. App icons come from the installed icon theme (O-M3).

**M2-3 Recipe `examples/wayland/meridian.json`.** Top bar (menu bar) on every output,
bottom dock bar on the primary output, desktop with icons on the right, wallpaper, no
Start button, no taskbar task list. Installed with the other examples. It must load,
render and pass `ricebowl de review --recipe meridian --json`. The preview renderer
(`macrice/de/render.py`, `ricebowl de render`) must draw the top bar and the dock
well enough to judge the layout before applying (AGENTS.md: preview before apply);
it does not need magnification or popups. *Seen*: empty Meridian desktop at 1024×768
and 2560×1440@1.6, light and dark, from the real shell, plus the `de render` preview.

**M2-4 Window chrome.** labwc themerc for Meridian: Inter title font, centred title,
light/dark titlebar colours, traffic-light button images (right side, see §4), top
corner radius 10. Only keys from `LABWC_THEMERC_KEYS`. GTK settings for client-side
decorations: `gtk-decoration-layout=close,minimize,maximize:` written to the session's
**private** GTK config, never to `~/.config/gtk-*`. *Seen*: a GTK3 app (Thunar), a
GTK4 app and a Qt app.

### Phase M3: Dock (priority 1)

**M3-1 Pinned apps and running apps.** Pinned apps from an owner-private file
(`~/.config/ricebowl/meridian-dock.json`, same safety rules as `quick_launch.rs`:
private, `O_NOFOLLOW`, bounded, validated `desktop:<id>` entries). Running apps that
are not pinned appear after a separator. Running indicator dot under each app with
windows, from foreign-toplevel `app_id` matched through `installed_apps::app_for_app_id`.
Minimized windows are reached through their app's tile and menu (no separate
minimized tiles). Trash at the right end with real empty/full state (`gio` trash info), opening the trash
view. Default pins: file manager, web browser, terminal, settings — each only if the
app is really installed.

**M3-2 Interaction.** Click: launch, or activate the app's most recent window, or
minimize it when it is already active. Click on an app with several windows cycles
them. Right-click menu (reuse `task_menu.rs`): window list, *Keep in Dock* / *Remove
from Dock*, *Show in file manager* (only for apps with a desktop file), *Quit* (closes
its windows, §4). Drag to reorder pinned apps and out of the dock to remove (with the
existing `dnd.rs` patterns). Keyboard: a focusable dock (Ctrl+F3 like macOS's "move
focus to the Dock"), arrows, Enter, Menu key.

**M3-3 Magnification and motion.** Tiles grow around the pointer (cosine falloff over
~3 tiles, max 1.6× by default, setting 1.0–2.0, off by default if the owner prefers).
Redraw only while the pointer moves over the dock; no animation timer at rest. Launch
feedback: a short bounce or a pulsing dot until the first window appears or 10 s pass.
Measure the CPU of a 5 s pointer sweep and the idle wakeups (must be 0/s at rest).

**M3-4 Auto-hide and position.** Auto-hide (reveal at the screen edge, like the Luna
auto-hide handle), position bottom/left/right, size, magnification on/off and amount.
Stored in an owner-private `~/.config/ricebowl/meridian-dock-prefs.json` and applied
live through the existing inotify watch (`luna_live_prefs.rs` pattern). Until the
settings page exists (M8-3), the dock's empty-area right-click menu offers these
options directly (*Turn Hiding On/Off*, *Position on Screen*, *Magnification*).

**M3-5 Smoke `scripts/smoke_meridian_dock.sh`** + local CI step `meridian-dock`:
launch a pinned app (gio mock), see the running dot for a real `foot` window,
activate/minimize by click, pin/unpin via menu, reorder by drag, trash state, restart
keeps pins. *Seen*: dock at rest, magnified, with menu open.

### Phase M4: Menu bar (priority 2)

**M4-1 Left side.** RiceBowl mark menu: *About This Computer* (real data: hostname,
distro, kernel, CPU, memory, display, from existing backends), *System Settings…*,
*Force Quit…* (list of apps with windows; closes them), *Sleep*, *Restart…*, *Shut
Down…*, *Lock Screen*, *Log Out <user>…* — reuse the existing session actions and
their confirmation dialogs (`luna_dialog.rs` logic, Meridian look).

**M4-2 Active app and fixed menus (D3).** Bold name of the focused app (from its
desktop file name, else app id). Menus: **App** (About <app> → its desktop-file comment,
Hide <app>, Hide Others, Show All, Quit <app>), **File** (New Window only where the
desktop file has a `new-window` action; Close Window), **Window** (Minimize, Zoom,
Fill screen halves via `SnapToEdge`, Bring All to Front, list of its windows). Disabled
rows when nothing is focused (desktop) — then the name is the file manager's, like
Finder. No Edit/View menus (they would be fake).

**M4-3 Right side.** Status items reusing existing widgets and backends: battery with
percentage (only with a battery), Wi-Fi, Bluetooth (only with an adapter), volume,
keyboard layout (only with more than one layout), Control Center glyph (M6), clock
(`Mon 8 Dec 14:05` style, localized, 12/24 h from the existing clock setting). Click
opens the matching card (existing `luna_popups.rs` cards get a Meridian look; same
state code). Keep one state model and one hit/update path per card and give it a
second painter for Meridian (for example `meridian_cards.rs`); do not copy
`luna_popups.rs`. Where state and painting are still mixed, separate them first in a
pure refactor commit under G-LUNA. Clicking the clock opens Notification Center (M7).

**M4-4 Translucency and multi-display.** Menu bar on every output, wallpaper-blur
background where it is over the desktop; at full opacity when a maximized window
touches it (decide by window geometry from foreign-toplevel if available, else always
slightly opaque). Owner-menu popups open on the output where they were clicked.

**M4-5 Smoke `meridian-menubar`.** Open each menu with pointer and keyboard (F10 /
Ctrl+F2 moves focus to the menu bar like macOS), Hide/Quit act on a real `foot` window,
status cards open, German strings present. *Seen*: menu bar with App menu open.

### Phase M5: Windows, shortcuts, Spaces (priority 3)

**M5-1 Shell shortcuts with Super as Cmd.** Super+Space Spotlight, Super+Tab app
switcher (shell-drawn, app icons, by app not by window), Super+` next window of the
same app, Super+Q quit app, Super+W close window, Super+M minimize, Super+H hide,
Super+Option(Alt)+Esc Force Quit, Super+Ctrl+Q lock, Super+Shift+3/4 screenshots via
the existing `ricebowl de screenshot`, Ctrl+Up Mission Control, Ctrl+Left/Right
switch Space. All via the generated labwc keybinds for the Meridian profile only; XP
Luna keeps its own keybinds (G-LUNA). Document every shortcut in the Help page.

**M5-2 Mission Control without thumbnails.** Full-screen overlay listing the current
Space's windows as cards (icon, title, relative size), grouped by app, keyboard and
pointer selection, Esc to close; Spaces strip at the top with add/remove (labwc
workspaces). Hot corners (configurable, default off): Mission Control, Desktop,
Launchpad, Lock. *Seen* with 5 real windows.

**M5-3 Gestures.** Only after O-M2. Until then: two-finger scroll on the dock and
desktop surfaces does what is sensible there; nothing system-wide.

**M5-4 Window placement.** Zoom (green button and menu) = maximize toggle; tiling
halves via `SnapToEdge`; new windows centred (labwc `<placement>` center).

### Phase M6: Control Center

Big Sur layout: a card with tiles for **Wi-Fi**, **Bluetooth** (both open their lists,
reuse network/bluetooth cards), **Focus / Do Not Disturb** (existing Mako-backed
setting), **Display** brightness slider (reuse `brightness.rs`; hidden without a
backlight), **Sound** slider + output device list (reuse `system_status` sinks),
**Now Playing** (existing MPRIS media commands; hidden when nothing plays), **Keyboard
brightness** only if `/sys/class/leds/*kbd_backlight*` exists and a real write path is
available, else absent. No AirDrop, no Screen Mirroring tile (no real backend). Every
tile shows loading/unavailable/denied/error like the Luna cards. Unit tests for every
state; smoke with the simulated backlight and audio fixtures used by `sg3-ricepop`.
Lesson from XP Luna: one function decides which cards carry which slider, and every
read/update/input path uses it (see `luna_popups::has_brightness`).

### Phase M7: Spotlight, Launchpad, notifications

**M7-1 Spotlight.** Centered search window (Super+Space and the menu bar search
glyph if shown): installed apps (`installed_apps.rs` search, including Flatpak and
names with spaces — see the 7 December fix), Meridian settings pages, recent documents
(existing recents), simple arithmetic (own bounded parser, never `eval`, never a shell).
Keyboard-first, Enter launches, Esc closes, Super+Enter shows the file in the file
manager. No file-content or whole-disk search (do not claim it).

**M7-2 Launchpad.** Full-screen app grid over blurred wallpaper, pages with dots,
search field, keyboard and wheel paging, folders not required. Opened from the dock
tile, F4 and a hot corner. Same app list as Spotlight.

**M7-3 Notifications.** Banners top-right under the menu bar in Meridian style via the
existing Mako configuration generator (rounded, Inter, light/dark); Notification
Center panel from the clock with the existing history store (`ricepop` /
`notifications.py`), Do Not Disturb toggle. No widgets.

### Phase M8: Desktop, file manager, System Settings, lock

**M8-1 Desktop.** Icons right-aligned from the top, right-click menu: New Folder,
Get Info (existing Properties), Change Desktop Background, Use Stacks only if cheap
(else non-goal). Mounted removable drives as desktop icons (existing `udisks_watch.py`).

**M8-2 File manager look.** RiceField profile "meridian" via `riceprofile.py`:
sidebar Favorites/Locations, Inter, light/dark. If RiceField cannot do a sidebar look,
document the gap; do not write a new file manager.

**M8-3 System Settings.** A Meridian view over the existing settings backends:
sidebar list (Wi-Fi, Bluetooth, Network, Notifications, Sound, Focus, Display,
Wallpaper, Battery, Lock Screen, Keyboard, Trackpad, Date & Time, Dock & Menu Bar,
General → About), search field. Same real-state rules and tests as the Luna Control
Panel (`tests/test_p0_lane_c_truthful_pages.py` patterns). Reuse, do not duplicate,
`settings_backend.py`.

**M8-4 Lock screen.** Meridian lock scene for the existing locker (`lock_scene.py`):
centred user picture and name over the blurred wallpaper. swaylock still draws its own
input indicator; document that. No change to the locking mechanism itself.

### Phase M9: Theming of applications

GTK3/GTK4 light/dark with the Meridian accent through the **session-private** settings
(colour scheme via the portal, `gtk-decoration-layout`, Inter as interface font if
the owner agrees). No third-party macOS-clone GTK theme (licensing and Apple-derived
artwork). Qt: follow the colour scheme where `qt6ct`/platform theme allows; document
what stays unthemed. Cursor: keep the system cursor theme.

### Phase M10: Quality pass

- **German and English** for every string (`ui_language.rs`, catalogs, tests).
- **Keyboard and accessibility:** every shell surface reachable without a mouse;
  AT-SPI names as in XP Luna (`sg5-atspi` patterns); focus rings visible in light and
  dark; contrast ≥ 4.5:1 for text.
- **Sizes:** 1366×768 scale 1, 1920×1080 scale 1, 2560×1440 scale 1.6 and 2, a portrait
  output; dock and menu bar rules for narrow screens (menu bar drops the app menus
  before status items; dock shrinks tiles).
- **Multi-display:** menu bar on each, dock on primary, popups on the clicked output.
- **Performance:** adapt `scripts/measure_luna_perf.py` to Meridian; record cold start,
  settled PSS and idle wakeups of RicePlate with both profiles. No idle timers.
  Publish only measured numbers.
- **Rice switching:** `ricebowl de recipe-select meridian` and back to
  `xp-luna-columns` both work across log out/in; first login stays XP Luna
  (`FIRST_LOGIN_RECIPE` unchanged) until the owner says otherwise.

### Phase M11: Packaging and hand-over to the owner

Build the four packages from one commit (all must come from the same commit or
`scripts/verify_wayland_package_set.sh` rejects them):

```sh
umask 022 && D=dist/meridian-<date> && mkdir -p $D && \
bash scripts/build_wayland_core_deb.sh "$PWD/$D/ricebowl-wayland-core_0.1.0~preview2_all.deb" && \
sh scripts/build_wayland_session_deb.sh "$PWD/$D/ricebowl-wayland-session_0.1.0~preview3_all.deb" && \
cargo +1.88.0 build --release --manifest-path components/riceplate-wayland/Cargo.toml && \
sh scripts/build_riceplate_native_deb.sh "$PWD/components/riceplate-wayland/target/release/riceplate-native" "$PWD/$D/ricebowl-riceplate-native_0.1.0~preview2_amd64.deb" && \
sh scripts/build_wayland_desktop_deb.sh "$PWD/$D/ricebowl-wayland-desktop_0.1.0~preview3_amd64.deb" && \
bash scripts/verify_wayland_package_set.sh $D/*.deb
```

Then **ask the owner** before installing (`apt-get install --reinstall ./…`; versions
do not change, so `--reinstall` is needed). After installation the owner logs out and
in. Rollback: `ricebowl de recipe-select xp-luna-columns`, or reinstall the previous
`dist/fresh-*` set.

### Phase M12: Device acceptance (owner only)

A short German checklist in `docs/meridian-quicktest.md` like
`docs/xp-luna-p3-quicktest.md`: dock (launch, dots, pin, magnify, auto-hide), menu bar
(menus, Hide/Quit, status cards), shortcuts, Control Center sliders on the real
backlight and audio, Spotlight finds Flatpak apps, Mission Control, lock/unlock,
suspend/resume, scale 1.6, external monitor, switch back to XP Luna. Results are
**PASS/FAIL/NOT RUN from the owner's report only**.

## 6. Decisions only the owner can make

Ask in chat, one at a time, when you reach the phase. Until answered, use the default.

| # | Question | Default until answered |
| --- | --- | --- |
| O-M1 | Traffic lights on the **left** of server-side titlebars need a newer labwc (verify which version adds a titlebar layout) built and installed like the CI pin — a system change. Upgrade, or keep them on the right? | Right side, Mac colours. |
| O-M2 | System-wide touchpad gestures (Mission Control swipe, Space switching) need compositor support labwc 0.7 lacks. Upgrade labwc if a version supports gesture bindings, or live without gestures? | No gestures; shortcuts and hot corners. |
| O-M3 | App icon theme: keep the system theme (Mint-Y / Papirus …), or install a specific free theme? No Apple-derived icon packs. | System theme. |
| O-M4 | Final name instead of "Meridian"? | Meridian. |
| O-M5 | Should Inter also become the GTK application font inside the Meridian session? | Only the shell uses Inter. |
| O-M6 | Should Meridian ever become the first-login default? | No, XP Luna stays. |

**Owner decisions recorded on 2026-12-09:**
- **O-M1:** Keep traffic lights on the right in Mac colours (no labwc upgrade).
- **O-M2:** No system-wide touchpad gestures; shortcuts and hot corners suffice.
- **O-M3:** Use an original squircle icon theme (`RiceBowl-Meridian-Icons`, MIT provenance, zero Apple assets) inheriting `Papirus` / `Papirus-Dark` / `Adwaita` / `hicolor` (applied in M10).
- **O-M4:** Keep the name **Meridian**.
- **O-M5:** Enable **Inter** as the session-private GTK application font inside Meridian (`app_font_inter=True`, applied in M10; XP Luna untouched).
- **O-M6:** Keep `FIRST_LOGIN_RECIPE = "xp-luna-columns"` on first login; thereafter always keep whichever rice the user selected.

## 7. How to test without touching the owner's session

**Disposable headless session** (pattern from `scripts/smoke_luna_taskbar_menu.sh`):
private `XDG_RUNTIME_DIR`, `XDG_CONFIG_HOME`, `HOME` in `mktemp -d`;
`WLR_BACKENDS=headless WLR_RENDERER=pixman`; config from
`session._custom_labwc_config(recipe, runtime, native_luna_hotkeys=…)`; run labwc,
`wlr-randr --custom-mode 1024x768@60Hz`, then `riceplate-native --recipe <copy>`.
Drive it with `components/riceplate-wayland/target/release/examples/wayland_pointer_click`
(`--move-only`, `--right-click`, `--scroll-down`, `--drag-to`) and `wtype`; capture
with `grim`. Hardware is simulated: `RICEBOWL_BACKLIGHT_DIR` with a fixture
`panel/{max_brightness,brightness}` and a `brightnessctl` shim on `PATH`; audio via
the `wpctl`/`pactl` shims in `scripts/smoke_sg3_ricepop_native_labwc.sh`. Stop only
the processes you started.

**Local CI on the exact commit** (container exists on the owner's laptop; only one run
at a time; `sudo -n` works for `systemd-nspawn` there — if it asks for a password,
that is a blocker to report, not something to work around):

```sh
SHA=$(git rev-parse HEAD); S12=${SHA:0:12}
sudo -n systemd-nspawn -a -q -D /var/lib/machines/rbci --resolv-conf=bind-host \
  --bind-ro=$PWD:/work/repo --bind=$PWD/docs/evidence/local-ci:/out \
  --bind=/dev/dri --property='DeviceAllow=char-drm rw' \
  bash -c "git config --global --add safe.directory '*'; umask 022; \
  /work/repo/scripts/local_ci.sh --repo /work/repo --sha $SHA --steps <comma list> --out /out/$S12"
scripts/local_ci.sh --verify-receipt docs/evidence/local-ci/$S12/receipt.json
```

The receipt files are created as root: `sudo -n chown -R "$(id -u):$(id -g)"` them
before committing, and copy the `.gitignore` from an earlier receipt directory. Add new
smokes as steps in `scripts/local_ci.py` with their `requires=` tools. A full run
(all ≈95 steps) takes over an hour; known non-Meridian failures at the time of writing:
`creator-handoff-render` (needs owner re-approval of references) and `portal-gpu-frame`
(no ScreenCast frame on i915), plus Docker-dependent steps BLOCKED.

## 8. Status log

Add one dated line per finished package, newest first: what changed, commit, receipt,
what was seen, what is open.

* 2026-12-12 **Sprint 2 / S1 in progress** (bugs that break daily use; details in `docs/meridian-sprint2-spec.md`): S1.1 top-bar menu closes on an outside click via a transparent Overlay backdrop below the bar, Esc and hover switching verified headless (`85f5aaec`, `scripts/smoke_meridian_menubar_menu.sh`); S1.2/S1.3 bare `Super_L` bind removed (labwc 0.7.1 has no keybind `onRelease`), Spotlight = `W-space`, `W-Return` = ToggleMaximize, and a saved `Super_L` in `meridian-shortcuts.json` migrates to the default (`234b3574`, `53ff9df2`); S1.4 Dock reserves no exclusive zone, maximized windows end at the screen bottom (`15baf9d0`); S1.5 Dock autohide: 400 ms reveal grace + pointer-elsewhere sweep + edge input rect, headless reveal/re-hide proven (`1678f964`, `scripts/smoke_meridian_dock_autohide.sh`); S1.6 gnome-screenshot/xfce4-screenshooter launchers (X11-only, capture nothing under labwc) run `de screenshot` (grim/slurp, `~/Pictures/Screenshots`, notification) (`53ff9df2`); S1.7 (Claude login lost per session) and S1.8 (Wi-Fi) are diagnosed but not changed, awaiting the owner. Open: `Control_R` → Control Center has the same press-only combination problem as bare Super. Local CI on `3ae7c2b56d7f` (receipt `docs/evidence/local-ci/3ae7c2b56d7f/`): 100 PASS, 2 FAIL, 4 BLOCKED (Docker), complete=false. The 2 FAILs (`sg1-interaction` Luna quick-launch, `creator-handoff-render` Heritage/Orbit pixel tolerance) fail identically on the pre-Sprint-2 SHA `a08570b3`, so they are pre-existing, not caused by S1; they stay open.

* 2026-12-09 **M10 complete** (Quality Pass, O-M3 Squircle Icons, O-M5 Inter Font, Performance & M12 Checklist): O-M3 original MIT `assets/icons/RiceBowl-Meridian-Icons` (15 geometric squircle SVGs + `index.theme`, inheriting `Papirus`/`Papirus-Dark`/`Adwaita`/`hicolor`, wired in `meridian_appearance.py`, `app_icons.rs` for Meridian only, `build_meridian_assets.py`, `build_wayland_core_deb.sh`, and SG4 rights/inventory = 1127 assets); O-M5 `Inter 10` enabled by default for session-private GTK apps in Meridian (`prefers_inter_app_font` opt-out via `"app_font_inter": false`); DE/EN completeness (`macrice/de/meridian_settings.py` added to `CONTROL_PANEL_SOURCES` in `tests/test_de_ui_catalog.py`, missing German strings added to `ui_catalog.py` and `ui_language.rs`); AT-SPI accessibility subtree for Meridian surfaces (`append_meridian_accessibility` in `main.rs`, strictly gated on Meridian features so XP Luna's tree is untouched) + WCAG AA ≥ 4.5:1 text / ≥ 3.0:1 focus contrast unit test (`meridian_palette_meets_wcag_aa_contrast` in `recipe.rs`); `scripts/smoke_meridian_m10.sh` + local CI step `meridian-m10` covering `1366×768@1`, `1920×1080@1`, `2560×1440@1.6`, `2560×1440@2`, portrait `768×1366@1`, and dual-output multi-display (menu bar on both, dock on primary only, dropdown on clicked output); real headless performance measurements (`scripts/measure_luna_perf.py --backend headless --no-interaction --runs 2 --settle 4 --window 12`) recorded in `docs/meridian-performance.md` + `docs/evidence/meridian-2026-12-08/perf-{luna,meridian}.json` (Meridian: `0.927 s` first bar frame, `0.054 %` `riceplate-native` idle CPU, `0.99 /s` idle wakeups = 0 idle animation timers, `26.1 MiB` `riceplate-native` / `94.9 MiB` session PSS vs XP Luna `1.867 s` / `0.116 %` / `1.36 /s` / `12.0 MiB` / `58.1 MiB`; headless pixman, not laptop hardware); rice switching & rollback tests (`tests/test_meridian_m10.py`, `FIRST_LOGIN_RECIPE` unchanged = `"xp-luna-columns"`); German M12 device acceptance checklist written in `docs/meridian-quicktest.md` (`3a6597dc`, `ab5021c0`, `63970e04`). Local CI receipt `docs/evidence/local-ci/63970e04de60/receipt.json` (**38 PASS, 0 FAIL, 0 BLOCKED**: full Gate G-LUNA including pixel-identical `luna-reference-frames`, `multi-bar`, `meridian-dock`, `meridian-menubar`, `meridian-windows`, `meridian-control-center`, `meridian-m7`, `meridian-m8`, and `meridian-m10`). Seen (`docs/evidence/meridian-2026-12-08/`): audited all 5 M10 captures (`meridian-m10-1366x768.png`, `meridian-m10-1920x1080.png`, `meridian-m10-2560x1440-s2.png`, `meridian-m10-portrait.png`, `meridian-m10-multidisplay.png`) — all 7 pinned squircle icons + Trash, 24 px menu bar, HiDPI @2x, portrait 768 px fit, and dual-output layout PASS. Open: Phase M11 packaging next; physical laptop acceptance (M12) remains NOT RUN until owner installs and tests on ThinkPad X1 Yoga.
* 2026-12-09 **M9 complete** (Application Theming): `scripts/build_meridian_assets.py` deterministically generates and `--check`s 6 original MIT files `assets/themes/RiceBowl-Meridian{,-Dark}/{index.theme,gtk-3.0/gtk.css,gtk-4.0/gtk.css}` (built over GTK's built-in Adwaita with `#2b6ef2`/`#5a96ff` Meridian accent, zero third-party macOS theme), `macrice/de/meridian_appearance.py` installs private GTK3/GTK4 themes into `<config>/share/themes/` and exports session-private `GTK_THEME`, `XDG_CONFIG_DIRS`, `DCONF_PROFILE`, and `QT_QPA_PLATFORMTHEME` (`gtk3` when `libqgtk3.so` exists, else `qt6ct` when installed) while preserving `HighContrast`, keeping the system cursor (`XCURSOR_*` untouched), never touching `~/.config/gtk-*`, and honoring O-M5 (`app_font_inter` toggled in M10 per owner decision), plus SG4 rights/inventory update (1111 assets), `docs/meridian-app-theming.md`, and `tests/test_meridian_window_chrome.py` (`40b566f5`). Local CI receipt `docs/evidence/local-ci/40b566f5b83e/receipt.json` (37 PASS, 0 FAIL, 0 BLOCKED: full Gate G-LUNA including pixel-identical `luna-reference-frames`, `multi-bar`, `meridian-dock`, `meridian-menubar`, `meridian-windows`, `meridian-control-center`, `meridian-m7`, and `meridian-m8`). Seen (`docs/evidence/meridian-2026-12-08/`): audited 6 real-app light/dark captures — GTK3 `thunar` (luminance 201.3 → 45.4, `#2b6ef2` accent) and GTK4 `gnome-calculator` (186.7 → 46.6, left-side CSD buttons `× – □`, `#2b6ef2` accent) both switch light/dark cleanly; Qt5 `PyQt5` (`qt5-gtk-platformtheme` 5.15, no `qt5ct`/`qt6ct` installed) gets dark SSD titlebar while client interior stays `#efefef` Fusion — documented honestly in `docs/meridian-app-theming.md`. Open: O-M1..O-M6 settled by owner on 2026-12-09 (O-M3 original squircle icon theme + O-M5 `Inter` app font landing in M10); Phase M10 (Quality Pass & Perf) next; physical laptop checks remain open until M12.
* 2026-12-09 **M8 complete** (Desktop, File Manager, System Settings & Lock Screen): M8-1 `components/riceplate-wayland/src/meridian_desktop.rs` + `macrice/de/udisks_watch.py` (right-aligned Desktop file icons and mounted removable-drive desktop icons fed event-driven via `$XDG_RUNTIME_DIR/ricebowl-removable-drives.json` + inotify, zero polling; rounded Meridian desktop context menu with *New Folder*, *Get Info*, *Change Desktop Background…*, *Open*, *Move to Trash*, *Eject* via `de drive-eject`; read-only *Get Info* sheet; *Use Stacks* explicitly left out as non-goal), M8-2 `macrice/de/taskotto.py` & `macrice/de/riceprofile.py` (Meridian `base_theme = "macos"` with live Meridian light/dark palette validated by `ricefield --check-theme-file`; RiceProfile v1 font-key gap documented in `docs/meridian-file-manager.md`), M8-3 `macrice/de/meridian_settings.py` & `macrice/de/settings.py` (`ricebowl de settings --meridian` with live EN/DE search and all 15 sidebar categories over existing shared settings backends + truthful-state tests and German `ui_catalog.py`), M8-4 `macrice/de/lock_scene.py`, `macrice/de/lock.py`, `macrice/de/window_chrome.py`, and `macrice/de/resources/meridian_lock_scene.json` (blurred Meridian wallpaper with centred avatar and user name; `swaylock`'s own input indicator ring documented in `docs/meridian-lock.md`), `tests/test_meridian_m8.py`, `scripts/smoke_meridian_m8.sh`, and local CI step `meridian-m8` (`cd1dcf73`). Local CI receipt `docs/evidence/local-ci/cd1dcf73ec7d/receipt.json` (37 PASS, 0 FAIL, 0 BLOCKED: full Gate G-LUNA including pixel-identical `luna-reference-frames`, `multi-bar`, `meridian-dock`, `meridian-menubar`, `meridian-windows`, `meridian-control-center`, `meridian-m7`, and `meridian-m8`). Seen (`docs/evidence/meridian-2026-12-08/`): audited `meridian-desktop-menu.png` (right-aligned `Files`/`Trash`/`Travel USB` + rounded menu), `meridian-get-info.png` (4 non-overlapping right-aligned slots including newly created `New Folder`, centred Get Info sheet for `Travel USB` 16 GB), `meridian-settings.png` (all 15 sidebar items, search entry, active blue `Dock & Menu Bar` controls), and `meridian-lock-scene.png` (blurred Meridian wave, centred avatar silhouette, `Simon`, `Enter Password`). Open: Phase M9 (Application Theming) next; O-M1/O-M2 defaults active; physical laptop checks remain open until M12.
* 2026-12-09 **M7 complete** (Spotlight, Launchpad & Notifications): M7-1 `components/riceplate-wayland/src/meridian_spotlight.rs` (fixed-height floating Spotlight card with bounded recursive-descent arithmetic evaluator, installed/Flatpak symlink & spaces-in-name ranking, Settings pages, and recent documents via `recent_documents::uri_to_local_path`, plus menu bar magnifying glass button), M7-2 Launchpad full-screen paged app grid with live search filter, keyboard navigation, page indicator dots above the Dock, and frosted scrim, M7-3 `macrice/de/notification_prefs.py` Meridian light/dark top-right rounded Mako banners (`<=2048` B, Luna/default byte-identical) and `components/riceplate-wayland/src/meridian_notif_center.rs` right-hand rounded floating Notification Center drawer over the real RicePop/Mako inbox wiping private text on close (no widgets), `tests/test_meridian_m7_notifications.py`, `scripts/smoke_meridian_m7.sh`, and local CI step `meridian-m7` (`7c023426`). Local CI receipt `docs/evidence/local-ci/7c0234266137/receipt.json` (36 PASS, 0 FAIL, 0 BLOCKED: full Gate G-LUNA including pixel-identical `luna-reference-frames`, `multi-bar`, `meridian-dock`, `meridian-menubar`, `meridian-windows`, `meridian-control-center`, and `meridian-m7`). Seen (`docs/evidence/meridian-2026-12-08/`): audited `meridian-spotlight.png` (`Emerald Launcher` -> `LCE Emerald Launcher`), `meridian-spotlight-math.png` (`12*(3+4)` -> `= 84`), `meridian-launchpad.png` (6×4 grid, dots clearly above Dock), and `meridian-notif-center.png` (rounded drawer 8 px below intact 24 px menu bar displaying live Mako cards `Team Sync` & `Meridian Build Ready` with `×` dismiss buttons). Open: Phase M8 (Desktop, File Manager, System Settings, Lock) next; O-M1/O-M2 defaults active; physical laptop checks remain open until M12.
* 2026-12-09 **M6 complete** (Meridian Control Center): `components/riceplate-wayland/src/meridian_control_center.rs` (Big Sur floating matte sheet with single-source `Layout::compute` shared across paint/hit/drag/keyboard: Wi-Fi & Bluetooth radio toggle + shared card handoff, Focus/DND via `luna_notifications`, live Dark Mode via atomic `color_scheme::save_override`, Display brightness via `brightness.rs` hidden without backlight, Sound slider + mute + output device list via `system_status` sinks, Keyboard Brightness via `brightness::detect_kbd_backlight`/`set_kbd_percent` allowing 0% off and hidden without `*kbd_backlight*` + write path, Now Playing via `media_keys::read_now_playing` hidden when stopped/absent; no AirDrop or Screen Mirroring), `scripts/smoke_meridian_control_center.sh`, and local CI step `meridian-control-center` (`e4ced4cd`). Local CI receipt `docs/evidence/local-ci/e4ced4cdfdc6/receipt.json` (35 PASS, 0 FAIL, 0 BLOCKED: full Gate G-LUNA including pixel-identical `luna-reference-frames`, `multi-bar`, `meridian-dock`, `meridian-menubar`, `meridian-windows`, and `meridian-control-center`). Seen (`docs/evidence/meridian-2026-12-08/meridian-control-center.png`): audited top-right sheet with Wi-Fi/Bluetooth, Focus/Dark Mode, Display 50%, Sound 55% + 2 output sinks, Keyboard Brightness 50%, and Now Playing (`Nocturne` / `Meridian Trio`); smoke verified real `brightnessctl`, `wpctl`, `playerctl` invocations, live Dark Mode persistence, and hiding optional cards when hardware/media absent (`bot_diff=0`). Open: Phase M7 (Spotlight, Launchpad, Notifications) next; O-M1/O-M2 defaults active; physical laptop checks remain open until M12.
* 2026-12-09 **M5 complete** (Meridian Windows, Shortcuts, Spaces & Mission Control — Priority 3): M5-1..M5-4 `components/riceplate-wayland/src/meridian_windows.rs`, `macrice/de/window_chrome.py` Meridian-only shortcuts (`W-space`, `W-Tab`, `W-grave`, `W-q`, `W-w`, `W-m`, `W-h`, `W-A-Escape`, `W-C-q`, `W-S-3`/`W-S-4` via `ricebowl de screenshot`, `C-Up`, `C-Left`/`C-Right` `GoToDesktop`, `C-S-Left`/`C-S-Right` `SendToDesktop`, `W-A-Left`/`W-A-Right` `SnapToEdge`, `F4`), `<placement><policy>center</policy></placement>`, `<desktops number="4">`, `docs/meridian-shortcuts.md`, `luna_desktop_ipc` M5 commands, live-reloaded owner-private `meridian-hot-corners.json` (default all off), `scripts/smoke_meridian_windows.sh`, and local CI step `meridian-windows` (`a8fd0cc1`). Local CI receipt `docs/evidence/local-ci/a8fd0cc1da2b/receipt.json` (34 PASS, 0 FAIL, 0 BLOCKED: full Gate G-LUNA including pixel-identical `luna-reference-frames`, `multi-bar`, `meridian-dock`, `meridian-menubar`, and `meridian-windows`). Seen (`docs/evidence/meridian-2026-12-08/meridian-mission-control.png`): audited Mission Control with 5 real windows grouped by app (3 `Terminal` + 2 `Notes`), active selection ring, Spaces strip (`Space 1..4`, `+`, `-`), and Esc hint; App Switcher grouped by app, same-app cycling, Hide/Quit, and Hot Corner trigger verified in headless labwc. Open: Phase M6 (Control Center) next; O-M1 and O-M2 defaults active until owner answers; physical laptop checks remain open until M12.
* 2026-12-09 **M4 complete** (Meridian Menu Bar — Priority 2): M4-1..M4-5 `components/riceplate-wayland/src/meridian_menubar.rs`, `components/riceplate-wayland/src/meridian_cards.rs`, `[Desktop Action new-window]` + `Comment` parsing in `installed_apps.rs`, `Request::FocusMenubar` (`C-F2` / `F10` in Meridian labwc `rc.xml`), German strings in `ui_language.rs`, `scripts/smoke_meridian_menubar.sh`, and local CI step `meridian-menubar` (`4979a2e6`): 24 px top menu bar on every output (translucent over desktop, opaque when a maximized window touches it), RiceBowl mark menu (*About This Computer* from real `/etc/os-release`, `/proc`, hostname, display; *System Settings…*; *Force Quit…* modal; *Sleep*/*Restart…*/*Shut Down…*/*Lock Screen*/*Log Out…* over shared `luna_dialog.rs` state with Meridian look), bold active app name + fixed App/File/Window menus (D3; disabled rows on empty desktop; *New Window* enabled only when `.desktop` declares `new-window`), right-side status icons (Bluetooth only with adapter, Wi-Fi, Audio, Battery+% only with battery, Keyboard layout only with >1 layout, Control Center glyph, localized `Mon 8 Dec 14:05` / `Mo 8. Dez 14:05` clock) opening shared `luna_popups.rs` cards via second painter `meridian_cards.rs` (one state model and one hit/update path, XP Luna untouched). Local CI receipt `docs/evidence/local-ci/4979a2e636e5/receipt.json` (33 PASS, 0 FAIL, 0 BLOCKED: full Gate G-LUNA including pixel-identical `luna-reference-frames`, `multi-bar`, `meridian-dock`, and `meridian-menubar`). Seen (`docs/evidence/meridian-2026-12-08/meridian-menubar-app.png`): audited menu bar with real `foot` focused, blue accent pill on `Foot`, crisp rounded App dropdown (`About Foot`, `Hide Foot`, disabled `Hide Others`/`Show All`, `Quit Foot`), right-side status cluster and localized clock. Open: Phase M5 (Windows, Shortcuts, Spaces & Mission Control) next; O-M1 default active; physical laptop checks remain open until M12.
* 2026-12-08 **M3 complete** (Meridian Dock — Priority 1): M3-1..M3-4 `components/riceplate-wayland/src/meridian_dock.rs` + `app_icons::sized_bitmap` + `luna_desktop_ipc::Request::FocusDock` (`Ctrl+F3`) + German strings (`be0bcf3e`): owner-private `meridian-dock.json` (`O_NOFOLLOW`, `0o600`, atomic save, real-installed default pins), unpinned running apps after separator, running indicator dots, Trash empty/full state, click launch/activate/minimize/cycle, right-click menus (window list, Keep/Remove in Dock, Show in File Manager, Quit, empty-area prefs menu), drag reorder and drag-out-to-unpin, cosine pointer magnification (1.0–2.0× over ~3 tiles, 0 idle wakeups at rest, 10 s launch bounce/dot), and live inotify-reloaded `meridian-dock-prefs.json` (bottom/left/right edge, 32–96 px size, auto-hide, magnification); M3-5 `scripts/smoke_meridian_dock.sh` and local CI step `meridian-dock` (`be423450`). Local CI receipt `docs/evidence/local-ci/be423450b206/receipt.json` (32 PASS, 0 FAIL, 0 BLOCKED: full Gate G-LUNA including pixel-identical `luna-reference-frames`, `multi-bar`, and `meridian-dock`). Measured: 5 s magnification sweep CPU = 462 ticks (`CLK_TCK=100`, ~4.62 s software pixman over ~62 motion events); idle wakeups at rest = `0` in 2 s (`0/s`). Seen (`docs/evidence/meridian-2026-12-08/`): audited `meridian-dock-rest.png`, `meridian-dock-magnified.png`, `meridian-dock-menu.png` (clean rest baseline, smooth cosine magnification without clipping, context menu clearing magnified tiles cleanly). Open: Phase M4 (Menu Bar) next; O-M1 default (right-side traffic lights) active until owner answers; physical laptop checks remain open until M12.
* 2026-12-08 **M2 complete** (Meridian skeleton, assets, recipe & window chrome): M2-1 schema v14 `"theme"` design tokens (light/dark palettes, accent, radii, 24 px menubar / 48 px [32–96] dock metrics, Inter weights), trusted Inter loader with Liberation Sans fallback, and event-driven XDG Desktop Portal `org.freedesktop.appearance color-scheme` + private `meridian-appearance.json` live switching without restart (`b7b2b148`); M2-2 deterministic generator `scripts/build_meridian_assets.py` producing original light/dark wallpapers (`meridian-day.jpg`, `meridian-night.jpg`), 12 geometric SVG glyphs (`assets/status/meridian/`), and light/dark labwc themes (`RiceBowl-Meridian`, `RiceBowl-Meridian-Dark`), plus SG4 rights audit & `build_wayland_core_deb.sh` manifest (`c9f35c79`); M2-3 `examples/wayland/meridian.json` (24 px top menu bar on all outputs, 68 px floating bottom dock pill with 48 px skeleton tiles on primary, right-aligned desktop icons, no Start button or task list), passing `ricebowl de review --recipe meridian --json` and `ricebowl de render --recipe meridian` (`006858f1`); M2-4 Meridian labwc 0.7.x chrome (`LABWC_THEMERC_KEYS` only, Inter centered title, top corner radius 10, right-side traffic-light PNG buttons) and session-private `meridian_appearance.py` writing `gtk-decoration-layout=close,minimize,maximize:` to private session `gtk-{3,4}.0/settings.ini` + private dconf overlay, never touching `~/.config/gtk-*` (`dd7ba791`, guard-test registration `08105ffe`). Local CI receipt `docs/evidence/local-ci/08105ffe9dfc/receipt.json` (31 PASS, 0 FAIL, 0 BLOCKED: full Gate G-LUNA including pixel-identical `luna-reference-frames` + `multi-bar`). Seen (`docs/evidence/meridian-2026-12-08/`): audited headless captures at `1024×768` & `2560×1440@1.6` (light & dark), `ricebowl de render` preview, plus real GTK3 (`thunar`, SSD light+dark), GTK4 (`gnome-text-editor`, CSD with `close,minimize,maximize:` on far left; stayed light in headless container without portal daemon) and Qt5 (`featherpad`, SSD light+dark; client interior stayed light under default gtk3 theme). Open: owner decision O-M1 (keep traffic lights on right under labwc 0.7 or upgrade labwc; using default until answered); Phase M3 (Dock) next; physical laptop checks remain open until M12.
* 2026-12-08 **M1 complete** (profile-driven shell & multi-bar, zero visible change to XP Luna): M1-1 schema v14 `"shell": {"profile", "features"}` with Rust/Python validator parity and implicit v≤13 Luna mapping (`612d2ff4`); M1-2 replaced all runtime `"xp-luna-columns"` ID checks across 10 focused per-behaviour commits (`7e8ea855`, `a2012924`, `12708eb8`, `1f6ea0ed`, `68ffdbdb`, `ffbf8a00`, `07f339bd`, `2f014948`, `829eb27c`, `1305c2a4`) + guard test `tests/test_no_luna_id_checks.py`; M1-3 pure extraction of `components/riceplate-wayland/src/panel_layers.rs` (`a363cfdf`); M1-4 schema v14 `"bars"` array, `components/riceplate-wayland/src/bars.rs`, `scripts/smoke_multi_bar.sh` and local CI step `multi-bar` (`898a4d44`). Local CI receipt `docs/evidence/local-ci/898a4d44ca07/receipt.json` (31 PASS, 0 FAIL, 0 BLOCKED: full Gate G-LUNA — `py-tests`, `shell-syntax`, `rust-fmt`, `rust-test`, `rust-clippy`, `rust-build`, `sg1-status`, `mako-build`, `sg3-ricepop`, `native-smoke`, all 20 `luna-*` steps including pixel-identical `luna-reference-frames` across all 16 reference frames — plus `multi-bar`). Seen: `multi-bar` headless labwc smoke rendered both a 24 px top bar and a 40 px bottom bar and verified real pointer clicks on both; all 16 XP Luna reference frames reproduced byte-identically. Open: owner OK ("weiter") before Phase M2; physical laptop checks remain open until M12.
* 2026-12-08 **M0 complete** (baseline, no shell changes): M0-2 capability map `docs/meridian-capability-map.md` (`08acc41d`, 351/351 `"xp-luna-columns"` lines reconciled: 109 runtime comparisons + 6 indirect `LUNA_RECIPE_ID`/`RICE_ID` checks across 11 behaviour groups); M0-1 `scripts/capture_luna_reference.sh`, `scripts/fixed_power_shim.c`, local CI step `luna-reference-frames`, and 16 deterministic XP Luna reference frames (`1024×768@1` and `2560×1440@1.6`, 8 states each) with `SHA256SUMS` (`da66e8ca`). Local CI receipt `docs/evidence/local-ci/da66e8ca0b54/receipt.json` (7 PASS: `py-tests`, `shell-syntax`, `rust-fmt`, `rust-test`, `rust-clippy`, `rust-build`, `luna-reference-frames`). Seen: all 16 frames audited (Luna hills wallpaper, desktop icons, Start menu, All Programs cascade, `foot` task menu, Volume card 65%, Power Meter card 75%/60%, Log Off dialog over scrim, Welcome lock scene); two container runs + fresh CI build reproduced identical SHA-256 hashes. Open: owner OK ("weiter") before Phase M1; physical laptop checks remain open until M12.
* 2026-12-08 Roadmap written from the owner's decisions D1–D5. Nothing implemented.

* 2026-12-12 **S2 icons**: top-bar glyphs are now anti-aliased vector shapes (`meridian_glyphs.rs`) rendered at the surface scale (checked headless at 1x/1.5x/2x), Wi-Fi shows connected strength (procfs link quality)/linked/connecting/disconnected/off/no adapter, battery shows charging bolt, low and level, muted and unavailable audio are distinct. Device check and the app-menu scope question are open (see owner checklist).

* 2026-12-12 **S3 Dock (partly done)**: magnification now eases per frame (pointer follow plus fade-in/out envelope, no step changes); left and right Docks were rejected by the layer configure (thickness bound applied to the long axis) and now appear and switch live (new smoke `meridian-dock-prefs`); size, magnification and auto-hide already applied live. Still open: add-by-drag from Launchpad/RiceField, fade-out on removal (reorder and drag-off removal exist and are unit-tested), minimize effect.
* 2026-12-12 **S4 feasibility, window animations**: labwc 0.7.1 has no window open/close/minimize animation (nothing in `labwc-config`/`labwc-theme`), and an overlay layer cannot animate a toplevel because toplevel capture is not available. Real animations are therefore not possible today; S10.3 builds the shared engine for shell surfaces only (menus, Dock, HUD) and never fakes window animation.

* 2026-12-12 **Local CI `971b3cbcd2c9`** (after S2, S3, S4 HUD; receipt `docs/evidence/local-ci/971b3cbcd2c9/`): 100 PASS, 3 FAIL, 4 BLOCKED (Docker), complete=false. `sg1-interaction` and `creator-handoff-render` are the two pre-existing fails (also red on `a08570b3`). `x11-shell-smoke` failed once under load and passed on an isolated rerun of the same SHA (flake, Python/X11 code untouched).

* 2026-12-12 **S5 Hot Corners root cause**: the Settings app wrote `none`, `show-desktop`, `lock-screen`; the shell only knew `off`, `desktop`, `lock`, so one unknown name made the whole file unparseable and every corner stayed off. The shell now accepts the Settings vocabulary (unit test); headless check: bottom-right to Launchpad opens it. Modifier key, dwell time and drag-safe triggering from S5 are still open. Rest of S5 (Big Sur panes) and S7 (RiceField, a separate repository `~/Ricefield` with no dark palette or scheme following yet) are not started.

## 9. Sprint 2 (work packages S1..S10)

Binding spec: `docs/meridian-sprint2-spec.md`; start prompt: `docs/meridian-sprint2-start-prompt.md`.
Order: S1, S2, S3, S4, S5, S6, S7, S9, S10, then the final Big Sur comparison.

| Package | Scope |
|---|---|
| S1 | Bugs that break daily use: menu grab, Super combinations, Super+Enter, maximize vs Dock, Dock autohide, screenshot launcher, Claude login per session, flaky Wi-Fi |
| S2 | Honest status icons in the top bar |
| S3 | Dock |
| S4 | Control Center, volume/brightness HUD, Alt-Tab, menus (visual pass) |
| S5 | System Settings: Big Sur look and complete content |
| S6 | Lock screen, login screen, desktop, cursor, icons |
| S7 | RiceField (file manager) in Meridian |
| S9 | New features from the owner-approved list only |
| S10 | Look pass (appearance only, last) |
