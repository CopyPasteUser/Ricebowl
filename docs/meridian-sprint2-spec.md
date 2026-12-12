# Meridian Sprint 2 — binding specification

Owner notes were written 2026-12-10 while using Meridian on the real laptop. This file is
the single source of truth for the sprint; the short start prompt is
`docs/meridian-sprint2-start-prompt.md`. The owner wrote "Tahoe" by mistake in several
notes: the target is **macOS Big Sur** everywhere. Ignore every mention of Tahoe.

---

The agent works in the git repository /home/simon/Ricebowl on the owner's own laptop
(Linux Mint 22.1, ThinkPad X1 Yoga). Meridian, the macOS **Big Sur**-inspired rice for the
native RiceBowl Wayland/labwc session, is built through M10 and had live fixes since.
Today the owner used it for a day and wrote the notes below. Your task is **Meridian
Sprint 2**: turn all of them into finished, tested work, then run a full Big Sur comparison.

## 0. Read first, then obey
1. AGENTS.md
2. docs/macos-wayland-roadmap.md (rules §2, labwc limits §4, status log §8). The roadmap is
   binding. Add a "Sprint 2" section with work packages S1..S10 below and a dated line in
   §8 per finished package.
3. docs/de-integration-governance.md

Rules that must never break (repeated):
- XP Luna and the XFCE/X11 path keep working at every commit (gate G-LUNA).
- Never touch the owner's real ~/.config, ~/.local or running session. Never kill foreign
  processes, never `pkill labwc`, never capture the real screen. Test only in disposable
  headless/nested sessions (roadmap §7). Never install packages or change system settings
  without the owner's explicit OK in chat. Building .deb is fine, installing is not.
- No Apple assets of any kind: no logos, icons, wallpapers, fonts (SF Pro), sounds, cursors.
  Original or properly licensed only, with provenance. Inter is the font.
- Every control shows real state. Never fake connectivity, volume, Wi-Fi or settings.
  Unsupported = visibly unavailable with a reason, not a dead button.
- labwc limits are real (roadmap §4): no compositor blur, no toplevel thumbnails, fixed
  titlebar button order, top-only corner radius, no shadows. Do not invent labwc/rc.xml/
  themerc syntax. Check against the installed labwc version. Where a wish is impossible,
  say so, give the closest honest approximation, and ask the owner.
- Commits on main, `[skip ci]` in every message, trailer
  `Co-Authored-By: Gemini 4 Neon <noreply@google.com>` (if you are Claude, use the trailer
  your harness gives you), `git fetch && git rebase origin/main`
  before every push, never --force.
- Per finished package: cargo +1.88.0 test / fmt --check / clippy -D warnings, matching
  pytest with a clean env, listed local CI steps on the exact SHA in the nspawn root
  /var/lib/machines/rbci with the receipt committed, dated roadmap line. Missing tooling is
  a blocker to report, never a reason for mocks. Hardware results come only from the owner.
- Only one agent works in this checkout at a time. If `git status` shows changes you did
  not make, stop and ask the owner.
- Weekly usage is limited: work one package at a time, commit and push after each, keep
  tool output small, stop and report if you run low.

## 1. Design guide (from the owner, keep)
Strictly minimal, Apple HIG / Big Sur: corner radius 10–14 px, soft drop shadows, 1 px
hairline borders, calm typography (Inter). Milky semi-transparency (about
rgba(30,30,32,0.82) dark, accent #0A84FF) with high contrast and clear spacing. Window
decoration: traffic lights in #FF5F56 / #FFBD2E / #27C93F as clean original assets, subtle
active/inactive states, thin frame (border.width 1). Owner says the current window
decoration is good: keep it and make it look the same in as many apps as technically
possible (GTK/Qt/CSD limits: document honestly). Avoid: neon glows, thick colored frames,
sharp corners, ASCII art, permanent CPU/RAM graphs in the top bar. No compositor blur
exists: get the look from rgba, 1 px inner borders, soft shadows, and (S10.1) a
pre-blurred wallpaper crop drawn behind our own translucent surfaces. Never claim real
blur and never invent blur parameters for labwc or GTK CSS.

**RAM is a top requirement** ("ganz wichtig"): beautiful but as little memory as
possible. Before and after every package measure settled PSS, startup time and idle CPU of
each resident Meridian process (method in roadmap §7/M10). No new resident daemon without
a measured justification. Reuse buffers, draw only on damage, event-driven not polling.
Put numbers in the roadmap log. Do not promise savings without measuring.

## 1b. Token economy (minimax: fewest tokens, best result)
Goal: the best result for the fewest tokens. Never save tokens by skipping a rule, a test,
a measurement or a root-cause analysis; save them on waste. Spend tokens where risk is
high (S1 root causes, PAM/fingerprint, Display apply with auto-revert, drag and drop,
anything touching the session or the owner's data) and be frugal on mechanical work.

Reading:
- `main.rs` in components/riceplate-wayland has about 26k lines. Never read it whole.
  `grep -n` the symbol, then read only the needed line range. Same for any file over 300
  lines. Do not read `docs/evidence/`, `target/`, generated assets or lock files.
- Read each file once per package. Keep the facts you need in a short scratch note
  (`docs/meridian-sprint2-notes.md`, untracked, 30 lines max: paths, line numbers,
  decisions) and use it instead of re-reading after the context is compacted.
- Do not re-derive what the roadmap, the spec or the capability map
  (`docs/meridian-capability-map.md`) already state.

Running:
- Run the narrowest check that proves the change: one `cargo test <name>` or
  `cargo check`, one pytest file, one smoke script. Full cargo test + clippy + fmt +
  local CI run once per package, on the final SHA, not after every edit.
- Always filter output: `| tail -n 20`, `grep -E 'error|warning|FAILED|test result'`,
  `--quiet`, `git diff --stat`, `git status --short`. Never print a whole log, a whole
  diff of generated files or a long listing. On failure show only the first error and
  the lines around it.
- Batch independent commands into one call. Reuse the headless test session and the
  build artifacts instead of restarting and rebuilding; keep the incremental target dir.
- Screenshots and captures: crop to the area under test, lowest resolution that still
  shows the defect, one per state. Compare numerically (pixel diff, color at a point)
  where possible instead of looking at images.
- Two failed attempts at the same fix: stop retrying, diagnose with a minimal
  reproduction (one log line, one print), then change code. No blind retry loops.

Writing:
- Design the change in your head or in 3 lines first, then edit once. Prefer small precise
  edits over rewriting files. Reuse the existing helpers (`quick_launch`, `task_menu`,
  `luna_popups`, animator, theme tokens) instead of new code.
- Data-driven beats code: new panes, menus, rows and shortcuts as tables/recipes that
  existing code renders, not new hand-written widgets, wherever the schema allows it.
- No explanatory prose in code or chat that the code and the roadmap line already say. No
  recap of what you just did. Commit messages: one subject line plus at most three
  lines.

Talking:
- Reports to the owner: at most 8 short German lines per package (works, verified, open
  device checks, next). No code in reports unless asked. Ask a question only when the
  answer changes what you build, and offer your recommendation with it.
- At each package boundary, compact: write the 5-line result into the roadmap log, drop
  details from the working context, continue from the notes file.

Measure it: put one line per package in the roadmap log: tokens or tool calls used (if
your harness shows them), PSS before/after. If a package costs far more than planned,
stop at the next sensible point and report instead of pushing on.

## 1c. Subagents, plugins and skills (use them, within the rules)
At the start, list what your harness offers (subagent types, skills, plugins, MCP tools)
and write a 10-line map into the scratch note: which tool for which job. Use every useful
one; a tool that saves tokens or raises quality should not be skipped out of habit.
Installing a new plugin or MCP server means running third-party code: never do that
yourself, ask the owner first with name, source and why.

Subagents (when the harness has them):
- Delegate work that is read-heavy or output-heavy and needs only a conclusion: locating
  code (`where is X, what calls Y`), reading large files or logs, triaging a long test or
  CI log, researching Big Sur / Apple HIG details and labwc/Wayland protocol facts,
  inspecting capture images, and independent code review of a finished diff. Rule of
  thumb: more than about 10 tool calls or more than about 300 lines to read means
  delegate. Below that, do it yourself: a cold start costs tokens too.
- Brief each subagent completely and self-contained: goal, exact files/area, what to
  ignore, the hard rules that apply (no real ~/.config, no installs, read-only unless
  stated), and the answer format: at most 15 lines, `path:line` references, the decisive
  error only, no code dumps. Several independent read-only questions go out in parallel.
- Never run two writers on the same files, never run two local CI runs at once (one
  nspawn container), never let a subagent push, install, start the owner's session or
  take the final decision. Verify a subagent's claim yourself before relying on it
  (open the cited line, rerun the one failing check).
- Do not delegate design decisions, root-cause conclusions for S1, safety-relevant code
  (PAM, fingerprint, display apply/revert, clipboard secrecy) or the final verification
  of a package. Review subagents only look; you decide.

Skills and plugins (use the ones that exist in your harness; names as in Claude Code,
Gemini equivalents are fine):
- Process: debugging (systematic root-cause before fixes), test-driven development for
  logic (animator curves, settings validation, shortcut parsing, Exec field codes),
  verification-before-completion before every "done", code review before every push of a
  package, plan before multi-file work.
- Quality: design critique and accessibility review on each finished surface (contrast,
  focus, target sizes), frontend/design guidance for the visual packages, security review
  for S1.7, S9.7 and anything touching credentials, sessions or the clipboard,
  simplify pass on every diff to remove duplication.
- Token savers: context-mode style tools (run large output through a sandboxed script
  and print only the answer; index big output and search it instead of reading it),
  terse-output modes for your own chat, and project-memory/notes files instead of
  re-reading. If such a plugin is installed, use it by default for anything over about
  20 lines of output.
- Running the app: use the project's own launch/headless scripts (roadmap §7); do not
  invent new ones.
Every skill/plugin result still has to satisfy the spec: a tool never overrides a rule.

## 2. Work packages (owner priority order)

### S1 Bugs that break daily use (do first)
1. **Top-bar menu grabs all input:** while a menu from the top bar is open every other
   mouse input is ignored until it closes. Fix: click outside closes it and the click
   passes through (or at least closes), Esc closes, opening another top-bar menu by hover
   or click switches.
2. **Super+Left/Right snaps windows but also opens Finder** because the Super key alone is
   bound. Bind the Super-alone action on key release only when no other key was pressed in
   between. Same check for Super+Enter, Spotlight and every other Super combination.
3. **New keybind Super+Enter:** maximize/fullscreen the focused window (analogous to snap).
   Pick the right behavior (maximize vs real fullscreen), ask if unclear.
4. **Maximized/fullscreen windows must not end at the Dock height.** Windows use the full
   screen except the menu bar. The Dock floats over windows (or autohide). No cut-off
   area at the bottom.
5. **Dock autohide still does not work.** Find the real cause, test with the virtual
   pointer in a headless session, add a test.
6. **Screenshot button does nothing.** Make it work through a real capture tool already
   available (e.g. grim/slurp or compositor method), save to ~/Pictures or ask the user,
   show feedback, honest error when no tool is present. Also keyboard shortcut.
7. **"I must log in to Claude again in every Wayland session"** (only Claude, not
   Antigravity), in all Wayland sessions. Diagnose before changing: where Claude stores
   its token (keyring/libsecret/Secret Service, file), what the Wayland session lacks
   compared to the X11 one (gnome-keyring or other secret service not started or unlocked,
   missing DBUS_SESSION_BUS_ADDRESS / XDG_RUNTIME_DIR / SSH_AUTH_SOCK, PAM keyring unlock
   at login). Report the cause. Fix it inside the RiceBowl session startup only
   (session-private), without touching the owner's real keyring data. Ask before any
   system change.
8. **Wi-Fi is flaky:** often shows connected, random disconnects, reconnect rarely works.
   Diagnose with NetworkManager logs (`nmcli`, `journalctl -u NetworkManager`), power
   save setting, band/roaming, and whether the Meridian shell fights NetworkManager
   (e.g. repeated scans or connect calls). Fix what is ours. Report system causes
   (driver, power save) to the owner with a proposal, do not change them silently.

### S2 Honest status icons (top bar)
- Wi-Fi icon must show the real state: connected with strength, disconnected (with the
  "unavailable/not connected" glyph), connecting, no adapter. Same for Bluetooth, volume
  (muted), brightness, battery. Battery icon must show **charging** clearly (bolt) plus
  charge level, low and full states.
- **Top-bar icons look pixelated.** Re-render at the right pixel sizes for the output
  scale (HiDPI), use vector-based rasterization at final size, no upscaled bitmaps.
- Menu-bar items (File, Edit, View, Go, Window, Help) are missing for apps. Evaluate
  honestly what Linux can do: global menu via DBusMenu/appmenu (com.canonical.dbusmenu,
  GTK `gtk-shell`/appmenu, Qt platform-theme appmenu) works only for apps that export a
  menu; most Wayland apps do not. Proposal expected: real menus for our own apps
  (RiceField: File/Edit/View/Go/Window/Help bound to real actions) and the app-menu
  protocol where an app exports one; for other apps a minimal honest set (app name, About
  if known, Hide, Quit, Window menu from real window state). Ask the owner which scope
  before building the large part.

### S3 Dock
- Magnification is good but **snaps/jumps**: make it smooth (continuous function of
  cursor distance, interpolation per frame, no step changes). Keep 60 fps and low CPU.
- Reorder entries by dragging, remove entries by dragging them off the Dock (plain fade,
  no cloud animation, honest removal), add by drag from Launchpad/RiceField. Persist in a validated file.
- **Dock settings do nothing today**: size (smaller/larger), position (left/bottom/right),
  magnification on/off and strength, autohide, minimize effect if feasible. Every setting
  must really apply live and persist. Layout rules for left/right docks and for
  reserved screen areas (see S1.4).

### S4 Control Center, volume, brightness, Alt-Tab, menus (visual pass)
- **Control Center:** cleaner, Big Sur design language, better submenus (Wi-Fi,
  Bluetooth, Sound, Display brightness, Dark mode, Do Not Disturb, Keyboard brightness
  where real). **Wi-Fi submenu: simplify and improve UI/UX** (known networks first, signal,
  lock icon, connect/disconnect, clear error text, honest scanning state).
- **Volume and brightness sliders** (in the Control Center and as the pop-up when using
  keys) look like a boring box. Redo as Big Sur sliders and HUD (rounded translucent
  panel, centered icon, segmented or smooth bar), with real values from the audio and
  backlight backends.
- **Top-bar menus** (Apple menu, app menu, status menus) look unpolished: padding, row
  height, separators, hover highlight (accent), shortcuts right-aligned, disabled states,
  submenu arrows, corner radius, shadow.
- **Alt-Tab** does not look like macOS yet: Big Sur app switcher (centered rounded
  translucent bar with app icons and the selected name, Cmd-Tab behavior mapped to
  Alt+Tab, Alt+` for windows of the same app if feasible). Honest limit: no live
  thumbnails (labwc cannot capture toplevels): use icons.
- **Window animations (feasibility only here):** find out whether open/close/minimize
  animations are really possible with labwc and our overlay layers. Check labwc docs and
  the installed version first and write the result into the roadmap. The shared animation
  engine and any opt-in setting are built in S10.3. If not possible, say so, do not fake
  it with bugs. Never default on if it costs RAM/CPU.
- Optional **Widgets** (Big Sur style widget area on the desktop or side panel): strictly
  optional, off by default, nothing resident when disabled, real data only (calendar,
  weather only if a real provider is configured, battery, notes). Propose a minimal
  design and ask before building beyond a first widget.

### S5 System Settings: Big Sur look and complete content
The Settings app must follow **macOS Big Sur System Preferences**, in layout (icon grid
home, then pane with a back button and a search field), in every submenu, not only the
sidebar. "General" is currently generic, says nothing and is ugly: replace with
meaningful Big Sur panes.
Required content, all bound to real backends with honest unavailable states:
- **Settings reachable from Finder (RiceField)** as well as the Apple menu and Spotlight.
- **Users & Groups / Preferences:** profile picture (real, via AccountsService or a
  validated user file and the lock screen/login screen picture), full name, user name,
  password change (open the system dialog, do not handle passwords yourself), login items
  (real autostart entries) and more of what Big Sur offers that Linux can do.
- **Keyboard:** layouts (add/remove/order, switch shortcut, show in menu bar), key repeat,
  delay, shortcuts pane with **custom and additional keyboard shortcuts** (user-defined
  bindings written to a validated Meridian file and applied to labwc without touching
  the user's real config), Modifier key mapping.
- **Language & Region:** system language, region/format, time format, first day of week.
  Real locale handling, with a clear note when a re-login is needed.
- **Dock & Menu Bar:** see S3, plus menu bar items shown/hidden, clock options.
- **Displays:** Big Sur layout. Preset resolutions per output (a list of real modes from
  the compositor, "Default for display" and "Scaled" like macOS), **refresh rate
  selection**, scale, arrangement/mirroring for multiple outputs, rotation if supported.
  Apply via wlr-output-management (or wlr-randr), with a 15 s "Keep these settings?"
  confirmation and automatic revert, never leave the owner with a dead screen.
- **Sound:** Output/Input/Sound Effects tabs, device lists, balance, input level meter
  that really measures, alert volume. No barebones list.
- **Battery:** design polish only (function is good): Big Sur battery pane look, usage
  graph only if real data exists.
- **Desktop & Screen Saver:** easy wallpaper change (Finder/desktop right-click ->
  "Change Desktop Background..." opens this pane directly), wallpaper grid, dynamic
  light/dark variants, fit options. Currently too awkward to reach.
- **Mission Control / Hot Corners:** hot corners do nothing today. Implement real
  hot-corner actions (Mission Control, Desktop, Launchpad, Lock, Display Sleep,
  Do Not Disturb) with modifier key option, edge-trigger dwell time, no false triggers
  while dragging windows.
- **Appearance:** Light/Dark/Auto with accent color; the toggle must also reach GTK/Qt apps
  and RiceField (see S7).
Each pane: loading / unavailable / denied / error states, keyboard navigation, tests.

### S6 Lock screen, login screen, desktop, cursor, icons
- **Login screen** should look more like macOS Big Sur: centered round profile picture,
  user name, a rounded password field with an arrow button, subtle status line, power
  buttons at the bottom. Owner likes the existing **ring** (keep that motif, e.g. as
  activity/progress/focus ring around the avatar). The same for the lock scene. Real PAM
  authentication stays untouched and correct, test with the existing lock tests.
- **Desktop right-click menu:** redo completely in Big Sur style: New Folder, Get Info,
  Change Desktop Background..., Use Stacks if feasible, Sort By, Clean Up, Show View
  Options, exact order and wording as in Big Sur (translated with our own German
  strings) and each entry real or visibly disabled.
- **Desktop files and folders:** drag and drop and general interaction do not work as
  intended. List real failures with the virtual pointer in a headless session
  (select, rubber-band selection, multi-select, move, copy with modifier, drop onto
  folder, drop onto Trash, rename in place, open by double-click) and fix them to match
  Finder behavior on the desktop.
- **Mouse cursor:** Big Sur-like, original artwork (no Apple cursor files). Create an
  original XCursor theme (arrow, I-beam, pointer hand, resize, wait, grab) with provenance,
  white fill, black outline, soft shadow. Applied only in the Meridian session.
- **Meridian icons/pictures:** "the pictures are not beautiful enough, they must look
  premium". Redo the icon set and the shipped wallpapers (original, MIT/CC0) at higher
  quality: consistent squircle grid, gradients, subtle highlights, readable at 16-512 px.
  Show the owner a contact sheet render before replacing the shipped set.

### S7 RiceField (file manager) in Meridian
- **Dark mode:** selected files/folders are highlighted in white and the text becomes
  white on white. Fix selection colors, focus rings, hover, rename field, path bar,
  sidebar, tooltips, context menus for dark mode, with contrast checks (WCAG AA) per
  state in tests.
- **Light/dark toggle does not affect RiceField.** Make RiceField follow the Meridian
  appearance live (gsettings color-scheme / xdg-desktop-portal setting / our own signal),
  without restart, and add a test.
- **Launch failures from RiceField:** some apps do not open from RiceField, e.g. PDFs
  with "PDF Craft" and PowerPoint files with "Artcraft" (names as the owner wrote them,
  verify real application names). Reproduce, find the cause (MIME association, .desktop
  Exec field codes %f %F %u %U, Flatpak/Snap/AppImage launcher, working directory,
  environment), fix generally, not per app. Add tests with synthetic .desktop files for
  each Exec variant.
- **Open With:** the default "Open With" dialog looks bad: redo as a Big Sur style list
  (app icon, name, "Always Open With", default marker, "Other..." with real app search).
- **More Finder-like interaction in general:** every context menu, sub-menu and dialog in
  RiceField in Big Sur style and wording (Get Info, Quick Look if feasible, Duplicate,
  Make Alias, Compress, Move to Trash, Tags only if real).
- **Drag and drop to other applications** (e.g. a file from RiceField into WhatsApp Web
  in a browser, other Wayland clients) does not work. Implement or fix the Wayland data
  source properly: `text/uri-list` plus a `x-special/gnome-copied-files`/file path variant
  where common, correct serial from the pointer button press, drag icon surface, cancel
  and finish handling. Test with a second client that records the offer. Document
  what remains impossible (sandboxed browsers may refuse file URIs).

### S9 New features (owner-approved list, nothing beyond it)
1. **Screenshot tool** (extends S1.6): Shift+Super+5 style panel: selection, window, full
   screen, timer, small preview thumbnail bottom right (click to open, swipe/timeout to
   save), save location choice, copy to clipboard option. Real capture only.
2. **Night Shift + automatic dark mode:** warm color temperature on a schedule or sunset
   (real gamma control, e.g. wlsunset-like via wlr-gamma-control; honest unavailable state
   if the compositor lacks it), strength slider, manual toggle in the Control Center.
   Appearance "Auto" switches light/dark by sunrise/sunset or a fixed schedule.
3. **Clipboard history:** opens with a shortcut and from Spotlight, last N entries (text,
   images as thumbnails, files), paste on select, clear all, pause, never store entries
   marked sensitive (password managers use the clipboard-manager hint). Bounded memory,
   stored only in RAM unless the owner enables persistence. No extra resident daemon if the
   shell can own it; measure RAM.
4. **Emoji & Symbols picker:** own window (shortcut like Ctrl+Cmd+Space mapped to a free
   key combo), search, categories, recently used, skin tones, insert into the focused app
   (via clipboard + paste or wtype-style input where available; honest note when an app
   blocks it). Emoji font: an openly licensed one already on the system or shipped with
   provenance.
5. **AirDrop replacement on the local network:** a "Share nearby" feature built on an
   existing open tool/protocol (e.g. LocalSend). Do not write a new network protocol.
   Check availability first; if the tool is not installed, show an honest "not installed"
   state with an install hint, never install it yourself. Receiver always confirms.
6. **Share menu in RiceField** (right-click > Share, and a toolbar button): real targets
   only (nearby devices from S9.5, mail compose with attachment, copy path, "Open With…"
   apps that accept files). Each target hidden or disabled with a reason when not
   available.
7. **Fingerprint login:** use fprintd/PAM where the sensor is supported. Add a login
   screen and lock screen fingerprint prompt (wording "Fingerprint", never Apple's product names),
   enrollment in Settings (pane named "Fingerprint") through fprintd D-Bus.
   Password always remains possible. Do not change PAM files in the real system: ship
   the change as an opt-in package script and ask the owner before activating it.
   Hardware result is the owner's to confirm.
8. **Printers and Bluetooth settings panes:** Big Sur-style panes backed by CUPS
   (list printers, default printer, add via system dialog/IPP discovery, queue) and BlueZ
   (paired devices, connect/disconnect, pair with PIN confirmation, battery level where
   exposed). Real states and errors, no fake devices.
9. **System sounds:** original generated sounds (alert, screenshot, login, trash empty,
   volume feedback), with provenance and CC0/MIT license, a Sound Effects tab in Sound
   settings with alert volume and "play feedback when volume is changed". Quiet by default
   is acceptable, owner decides defaults.
10. **Boot splash (Plymouth theme):** simple clean boot screen, original artwork. This is
    a **system change**: build the theme into the .deb, never activate it yourself, give the
    owner the exact command to enable it and the exact command to roll back, test the
    package in the rbci container (not on the host) and list the physical boot check as
    open.

### S10 Look pass (appearance only, last big package)
Goal: the shell feels like Big Sur at first sight. Everything is measured against the RAM
budget (§1) and every effect has an off switch ("Reduce motion" and "Reduce transparency"
in Settings > Appearance, no separate accessibility pane) plus a hard fallback when it
costs too much.
1. **Pre-blurred wallpaper "vibrancy" for our own surfaces** (menu bar, Dock, Control
   Center, Spotlight, Launchpad, notification banners, menus, popovers). This is NOT
   compositor blur and must be described as such. Method: when the wallpaper changes,
   compute one downscaled, Gaussian-blurred, slightly saturated copy (once, in a worker,
   not per frame), keep it at low resolution, and draw the matching crop behind each
   translucent surface with the rgba tint on top and a 1 px inner border. Rules: only
   valid for the static wallpaper (document that windows behind a surface are not blurred,
   the surface then shows the tinted wallpaper blur); free the buffer when no surface that
   uses it is visible; measure PSS before/after and report; the setting "Reduce
   transparency" switches to opaque tint.
2. **Window corners and shadows:** find what the installed labwc (0.7.1 on the device,
   0.7.2 pin in CI) really supports for corner radius, shadows and borders (read its docs
   and source/man pages, test in a nested session). Use every supported option (e.g.
   rounded corners if available, border color, titlebar tint). Do not fake shadows with
   always-on extra surfaces unless measured cheap. Write an honest note on what is
   impossible, and, if a newer labwc would fix a visible gap, tell the owner the exact
   version and what it fixes and **ask**; never upgrade it yourself.
3. **Animation engine (one shared module, no per-widget timers):** a frame-clock driven
   animator with spring and ease curves, used by Dock (launch bounce, magnification,
   hide/reveal), menus and popovers (short fade+scale), Control Center, Spotlight,
   Launchpad, Mission Control, notification banners, volume/brightness HUD, and
   window open/close/minimize overlays where S4 found it possible. Idle = zero timers,
   zero wakeups. 60 fps target on the X1 Yoga, drop effects when frame time is missed.
   "Reduce motion" turns everything into instant or a plain fade. Tests for easing
   functions and for "no wakeups when idle".
4. **GTK/Qt polish for other apps** (extends M9): thin overlay scrollbars, Big Sur
   switches, checkboxes, radio buttons, buttons, segmented controls, text fields, menus and
   popovers, sidebars, toolbars, tooltips, focus ring in the accent color, selection
   colors in light and dark, text selection color. Test with real GTK3, GTK4 and Qt
   apps in the headless session with screenshots (the owner's own apps: Firefox/Chromium
   limits documented). Keep the CSS small (no big resident theme engines).
5. **Icon unification:** for installed apps without a matching Meridian icon, generate
   a consistent squircle fallback (app icon scaled and centered on a neutral gradient
   tile) at runtime, cached on disk in one validated cache, bounded size. Provide matching
   folder icons, document/file-type icons, trash full/empty, drive icons, all original.
6. **Typography pass:** Inter with the right weights and sizes per role (menu bar 13 px
   medium, menus 13 px regular, titles 13 px semibold, secondary 11 px), tabular numbers
   in clock and battery, tuned letter-spacing, consistent baseline in the menu bar,
   subpixel/greyscale antialiasing set for HiDPI.
7. **Pixel review:** take real captures in the headless session (1x and 2x scale, light
   and dark, 3 screen sizes) of every surface, check alignment on the pixel grid, equal
   paddings, consistent radii (10-14 px), hairline borders, shadow softness. Fix the
   differences. The captures go into docs/evidence as the owner's before/after set.

### Cross-cutting rules (apply to every package, this is not a package)
- All Big Sur wording: German strings via the existing ui_language mechanism,
  keyboard shortcuts shown with the right glyphs.
- Keyboard access: every new control reachable with the keyboard and a visible focus ring.
- **Reproduce first:** before each fix, reproduce the owner's note in a headless session.
  Some notes may already be fixed by recent commits (e.g. Dock input region, power menu).
  If it is already fixed, say so with evidence and move on; never "fix" what works.
- **Persistent settings:** every new settings file is owner-private, versioned, validated,
  written atomically, ignores/repairs malformed content, and has migration and malformed-file
  tests. Settings that are not applied live say so in the UI.
- **Multi-output:** every new surface (menus, HUDs, Dock, Settings pages for Displays)
  is tested with one and two outputs in a headless session; per-output mirrors must not
  steal focus or duplicate resident memory.
- **Big packages are split:** S5, S7, S9 and S10 contain many independent items. Commit and
  push per item or per Settings pane, with its tests; report after each package, but
  never leave main broken between items.
- **Owner checklist:** keep `docs/meridian-owner-checklist.md` with a short test list per
  package for the real device (what to click, what you should see). Only the owner ticks it.
- **Delivery to the owner:** after each package build the four .deb files with the existing
  script, verify them with `scripts/verify_wayland_package_set.sh`, and give the owner the
  exact install command. Never install them yourself.
- Docs: README status stays short and truthful, roadmap §8 dated lines, physical-device
  checks listed as open.

## 2b. Explicit non-goals (owner decided; do not build, do not offer again)
Notification Center side panel (keep the existing notifications and Do Not Disturb),
Quick Look, extra bundled apps (Activity Monitor, software store, Preview/TextEdit),
KDE Connect, tablet mode and on-screen keyboard, trackpad gestures, backup UI, Focus
modes, accessibility pane, screen saver pane, dynamic wallpaper scheduling, file-content
search and dictionary in Spotlight. Optional widgets (S4) stay opt-in and minimal. If a
non-goal turns out to be required by an approved package, ask first.

## 3. How to work
Autonomy: **independent, report after every package.** Decide small things yourself and
mark them as "your call" in the roadmap; ask the owner only for real decisions (scope, a
platform limit, a system change). When visuals and RAM conflict, keep RAM in budget first,
then maximize the look inside that budget, and report the numbers.
Order: S1, S2, S3, S4, S5, S6, S7, S9, S10 (S7 launch/dark-mode fixes may move up if
cheap). Per package: implement, test, CI receipt, commit, push, then report in German
in a few lines (what works, what you verified, what only the owner can check on the
device) and continue with the next package unless the owner says stop. Do not start a
package before the previous one passes its gates. System changes (Plymouth, PAM,
installing tools) are never done by you: prepare, document, ask.

## 4. Final pass (after S1..S10): Big Sur comparison
Also write a final "Meridian is complete" checklist: every package S1..S10 with its
evidence (tests, CI receipt, measured RAM/CPU), the open physical checks for the owner,
and known platform limits. Then check everything against macOS Big Sur (research the
Apple HIG for Big Sur and Big Sur screenshots; your own searches). Go through the whole shell including small submenus:
spacing, radii, icon sizes, row heights, animations, wording, and states. Write the
result as a table: item, Big Sur behavior, Meridian now, gap, effort, proposed change.
**Then ask the owner in chat what to change and what to keep before you change anything**
("ich werde nicht alles hier sagen können"). Implement only what the owner approves.

Talk to the owner in German, short and plain. Say what you verified and what not. Never
claim device results from tests.

Start with S1 as described in the start prompt: reproduce each note first, then fix.
