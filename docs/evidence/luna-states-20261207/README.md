# Luna interaction states: hover, pressed, keyboard focus, disabled (7 December 2026)

Closes roadmap section 9, audit item 9 (hover / pressed / focus states "never
seen") for the taskbar and the native dialogs, and audit item 5 (dialog polish).
Everything here is a **real capture of the running native shell on headless
labwc**, not a mockup. What was found, fixed and left open is listed below; the
unchecked parts are listed last.

## Method

- `scripts/capture_luna_states.sh OUTDIR SCALE WIDTHxHEIGHT` (new, evidence
  only, not a CI gate). It starts a private labwc 0.7.1 (headless, pixman) with
  the real Luna labwc config, a private D-Bus, the fake logind fixture of the
  power dialog smoke (it records `Can*`/`PowerOff`/`Reboot`/`Suspend` and does
  nothing; `swaylock`, `pw-play` and `labwc` are recording mocks), the real
  `riceplate-native` with `xp-luna-columns.json`, and two real `foot` windows
  with different app ids (one active, one inactive task button).
- Input is real: the wlr virtual pointer (`wayland_pointer_click --move-only`
  for hover; a drag-to-self with `WAYLAND_CLICK_DRAG_HOLD_MS` holds the button
  down for **pressed**) and `wtype` keys. Keyboard focus on the taskbar uses the
  product's own path: a click on neutral taskbar space grants a 5 s panel
  keyboard lease, then Tab walks the controls. Frames are `grim -g` crops of the
  compositor output (physical pixels). The captured cursor is labwc's default.
- Run in the clean nspawn root `rbci` (Ubuntu 24.04), never on the host
  compositor; 1366x768 at scale 1 and at scale 1.5 (logical 910x512), plus the
  dialogs again with `LC_ALL=de_DE.UTF-8` at scale 1. Release build of the
  committed tree by the pinned 1.88.0 toolchain.
- The release of a held button runs its normal action; the script undoes it
  (Show Desktop is toggled back, the dialog is reopened). The fixture only
  records the Restart request, which it denies.
- `scripts/luna_states_sheet.py` makes the contact sheets (review aid).

## Layout

| Path | Content |
| --- | --- |
| `before/` | contact sheets of the **unfixed** HEAD (scale 1): flat "x" close glyph, no pressed state on the Turn Off tiles, taskbar keyboard ring on the first Tab only, no ring on status icons |
| `sheets/` | contact sheets after the fix: `sheet-taskbar-*` and `sheet-dialogs-*` for scale 1 (`-s1-`), scale 1.5 (`-s1.5-`) and the German dialogs at scale 1 (`de-` prefix) |
| `after-scale1/`, `after-scale1.5/` | every raw frame (taskbar strip: the 30 px panel plus 2 px; dialog: the 448x232 dialog with a 56 px margin, the surround shows the scrim) |
| `local-ci-subset/` | receipts of the gate runs (subsets, `complete=false`) |

Frame names: `start-hover|pressed`, `quick-<id>-hover|pressed`,
`task-inactive|active-hover`, `task-inactive-pressed`, `tray-<icon>-hover`,
`tray-volume-pressed`, `focus-N` (Tab N from the neutral click: 1 Start, 2-4
Quick Launch, 5-6 the two task buttons, 7 notifications, 8 network, 9 volume,
10 battery), `dialog-turnoff-*` (idle, hover of every tile, Cancel and the close box,
pressed, keyboard focus on each button, disabled in a nested preview),
`dialog-logoff-*`, `dialog-run-*`, `dialog-turnoff-fullscreen` (the scrim over
the whole output).

## Findings and what changed

Real defects found in the captures, fixed in this change (all in our code):

1. **Close glyph.** The close box was a flat red square with a lowercase "x"
   text glyph and had no state of its own (hovering it highlighted the Cancel
   button because both shared one hit). Now an original drawn box (white edge,
   red-orange rounded face, anti-aliased white X from two line segments,
   lighter on hover, darker and shifted one pixel when pressed) with its own
   `Hit::Close`. Cancel no longer lights up for it (unit test).
2. **Inconsistent buttons.** Turn Off / Log Off had cream buttons, Run / Rename /
   Trash / Help had blue ones, Browse had its own greyed blue, End Now had no
   pressed state, the Turn Off tiles had no pressed state, and no button showed
   a default or a disabled look. All buttons now use one painter with the five
   XP states: default (blue inner ring, the button Enter activates), hover
   (amber ring), pressed (sunken, label nudged), keyboard focus (dotted
   rectangle; the tiles keep their white halo, now anti-aliased) and disabled
   (flat, grey, embossed label, never reacts to the pointer).
3. **Disabled reasons only on hover.** When every action is disabled (nested
   preview, logind unavailable) the reason is now shown at once in the status
   line; a partly usable dialog keeps its normal hint and explains each greyed
   button on hover or focus as before.
4. **"Open:" label under the Run field.** The label was drawn into the top of
   the text field (the capture shows it half hidden); moved up. German fits.
5. **Taskbar keyboard focus ring (real bug).** The panel keyboard lease only
   borrows `focused_panel` while one key is handled, so a redraw that the frame
   throttle deferred painted no ring: the ring showed on the first Tab only.
   `RICEBOWL_DE_TRACE_FOCUS=1` showed `selected=Some(..)` once and then
   `selected=None`. The lease now owns the ring until it ends (and one repaint
   removes it).
6. **No ring on status icons or the clock.** Tab reaches network, volume, battery
   and the clock (Enter opens their card) but nothing was drawn. They now get
   the same focus ring as every other control (Luna only; other recipes keep
   their pixels). Unit test over Network, Audio, Battery and Clock.
7. **Active task button hover** was +9 levels lighter than the pressed-in look
   and read as unchanged; it is lighter now.
8. **Dim scrim.** The audit's "not visible in the captures" was **stale**: the
   scrim is drawn (neutral grey 0x2a over the black headless desktop, a tinted
   grey over a window, and it covers the panel too; see `dialog-turnoff-fullscreen`).
   It did lift a dark desktop (0x60 grey), so it is now 0x40 grey at 47%
   (0x1e over black). `luna-power-dialog` asserts a neutral dark grey in the
   corner of both the full and the nested dialog (it would have failed with no
   scrim).

## Remaining defects (not fixed, listed honestly)

- **Tray icons show no hover or pressed state** (`tray-*-hover`, `tray-volume-pressed`).
  XP's notification area does not either (the tooltip and the card are the
  feedback), so this was left alone; a populated SNI tray was not captured (no
  SNI items in the container).
- **Start hover is subtle** (a brighter gloss, no colour shift); pressed is clear.
- **Dialog frames are flat rectangles**: no rounded XP title bar, no frame
  shadow, plain fills instead of the gradient title. A frame redesign was out of
  scope for "cheap".
- **Tile glyphs** (power ring, restart arrow, key) are still the old integer
  circle mask and look jagged at 1x; only the tile edges are anti-aliased.
- **The scrim cannot desaturate** (a layer-shell client cannot read pixels). It
  was only looked at over a black desktop and over a dark window; **a bright
  wallpaper was not captured** because this headless harness does not start the
  wallpaper helper, so how much a real Luna wallpaper dims is not shown here.
- Keyboard focus rings on non-session dialogs: the Run family has one focus
  owner (the text field), so only the default ring appears; Tab behaviour is
  unchanged.

## What was and was not verified

- Gates (clean root `rbci`, labwc 0.7.1, subset receipts `complete=false`):
  see `local-ci-subset/` (`c89bf0cc0897`: luna-power-dialog, luna-close-windows,
  luna-task-preview, luna-hidpi; `c89bf0cc0897-b`: sg1-interaction, luna-start-menu; all PASS). Host: `cargo +1.88.0 test` (891 pass), `fmt --check`,
  `clippy --all-targets -D warnings` clean.
- **Not verified**: the labwc 0.7.2 pin for these captures; scales other than 1
  and 1.5; a second output; a physical display, keyboard, touch or pen; real
  wallpaper under the scrim; keyboard-initiated "pressed" (Space held); right-to-left
  UI; a screen reader (the dialog buttons are not AT-SPI-checked here).
