# Luna taskbar window preview card (7 December 2026)

What this shows: hovering a taskbar button, or moving keyboard focus onto it,
opens a card with the application icon, the window's **full** title, its real
state and, for a grouped button, the number of windows with one row each. It is
an **information card, not a live thumbnail**. Live thumbnails are not possible
on the compositor RiceBowl runs on; the evidence is below, and no frame in this
directory shows window contents inside the card.

## What the platform offers (checked, not assumed)

`luna-task-preview-wayland-globals-<ver>.txt` in `labwc-0.7.1/` and
`labwc-0.7.2/` is the sorted global list of the running compositor
(`wayland-info` against a headless labwc 0.7.1 from Ubuntu 24.04 and the 0.7.2
pin in `/opt/labwc-sg5`, both on wlroots 0.17):

| Protocol | labwc 0.7.1 | labwc 0.7.2 | Use for a preview |
| --- | --- | --- | --- |
| `zwlr_foreign_toplevel_manager_v1` v3 | yes | yes | title, app id, state (maximized, minimized, active, fullscreen), output enter/leave, activate/close requests. **No geometry, no buffer, no urgency.** This is what RicePlate already uses |
| `ext_foreign_toplevel_list_v1` | **no** | **no** | would only give identifiers/titles anyway |
| `ext_image_copy_capture_manager_v1` | **no** | **no** | would capture a source |
| `ext_image_capture_source` / foreign-toplevel capture source manager | **no** | **no** | would name a toplevel as that source |
| `zwlr_screencopy_manager_v1` v3 | yes | yes | captures an **output** (or a rectangle of one), not a window |
| `zwlr_export_dmabuf_manager_v1` v1 | yes | yes | an **output** frame as dmabuf |

So no protocol on this compositor can produce the pixels of one window. A
rectangle cut from an output capture would contain whatever lies on top of the
window (other windows, the panel, the card itself) and nothing for a minimized
window, and the foreign-toplevel protocol does not even say where a window is.
The smoke fails (with a message to revisit the design) if a labwc ever offers a
per-toplevel capture protocol. A labwc built on a newer wlroots may; that was
**not** tested here (24.04 ships wlroots 0.17).

"Needs attention" is not shown for the same reason: the foreign-toplevel
protocol has no urgency state, and the card does not invent one.

## Method (how every frame was captured)

- Local CI step `luna-task-preview`
  (`scripts/local_ci/steps/luna-task-preview.sh`), commit
  `438e2b7a7b04a70c9e2aa40f0e5c200d64c2e6fa`, run as
  `scripts/local_ci.sh --steps luna-task-preview` (which adds `rust-build`) in
  the clean nspawn root `rbci` (Ubuntu 24.04, headless pixman, unprivileged
  `rbdev`). Never on the host compositor. Receipt of that run:
  `local-ci-subset/` (`complete=false`, 2 PASS of 94: a **subset** receipt, not a
  complete-catalog receipt, and nothing is committed under
  `docs/evidence/local-ci/`).
- `scripts/smoke_luna_task_preview.sh` starts a private labwc (0.7.1, then the
  0.7.2 pin), a private D-Bus and the real `riceplate-native` with
  `xp-luna-columns.json`. The windows are real `foot` terminals (their title is
  set with OSC 2 through a fifo, so title changes are real compositor events).
  The pointer is the real virtual pointer; keys are real `wtype` key events
  (Tab, ISO_Left_Tab, Escape) with a keeper virtual keyboard held open. Frames
  are `grim` captures of the compositor output at 1024x768 (scale 1), and for
  one run 2048x1536 at scale 2.
- `scripts/luna_task_preview_check.py` checks each capture by pixels: the exact
  XP tooltip yellow bounds the card, its size equals the logical size reported
  by RicePlate (times the scale), it sits right above the 30 px panel, is
  centred on the button, has a black border, a painted icon (at least 6
  colours) and ink where the title is. A leave or close must leave **no** card.
- The frames below were taken by running the same smoke again with the same
  sources (release build by the pinned 1.88.0 toolchain; the CI step above
  rebuilt the exact commit and passed the same assertions on all three runs).
- Rows in the log are RicePlate's own trace (`RICEBOWL_DE_TRACE_WINDOWS=1`);
  titles appear there only because this smoke sets them itself.

## Frames

| File | State shown |
| --- | --- |
| `*/luna-task-preview-en-1-hover-active-*.png` | hover: icon, the 30 character title ("Quarterly budget summary draft"; the button shows 18), "Active" |
| `*/luna-task-preview-en-2-title-changed-*.png` | the title changed while the card was open ("... final"); the card re-rendered |
| `*/luna-task-preview-en-3-minimized-*.png` | after a real click on the button the window is minimized: grey title, "Minimized" |
| `*/luna-task-preview-en-4-group-*.png` | two windows with one app id: "Notes", "2 windows", one row per window, the focused one marked blue and "Active" |
| `*/luna-task-preview-en-5-keyboard-*.png` | the same card after Tab x5 from the panel keyboard lease, pointer parked on empty taskbar |
| `*/luna-task-preview-en-6-scale2-*.png` | 2048x1536 output at scale 2: the card is a 2x buffer, same logical place |
| `labwc-0.7.1/luna-task-preview-de-*.png` | German ("Aktiv", "Minimiert", "2 Fenster") |
| `*/luna-task-preview-en-receipt-*.txt` | the PASS cells and resident numbers of that run |

## Results (all PASS; 0.7.1 English and German, 0.7.2 English)

- Hover (500 ms one-shot) and keyboard focus (300 ms one-shot) cards; both
  appear, are centred on the button, and drop on leave, on a click, on
  Escape, on Tab to the next control and when a window of the group closes.
- A title change while a card is open re-renders it; a state change does too (a
  window losing focus under an open card was observed re-rendering the group
  rows before the close event removed the card).
- Cost: nothing runs while no card is open. With the card open, CPU was 0 ticks
  in 3 s (10 ms resolution). PSS of `riceplate-native` was 13.1 MB before the
  first card, 13.0 MB with a card open (the difference is allocator noise, not a
  saving), and 12 open/close cycles changed it by +4 to +12 kB (0.7.1 en/de and
  0.7.2 en). There is no thumbnail cache because there are no thumbnails; the
  card owns one shared-memory pool (about 75 kB for the single-window card at
  1x, at most twice its buffer size) that is freed when the card closes.
- Same results on labwc 0.7.1 and the 0.7.2 pin.

## What was and was not exercised

- Exercised for real: every state above with real windows under real labwc and
  real pointer/keyboard events; German text; a 2x buffer.
- Related existing smokes re-run in the same nspawn root on the same tree
  (labwc 0.7.1 only; run directly, not as a local CI receipt): `luna-taskbar-menu`
  (task menu, click toggle, Start and clock tooltips), `luna-hidpi` (all scales)
  and the SG1 `windows panelnav quick kbfocus` stages (panel keyboard lease,
  Tab+Return, focus theft) all PASS. They are the ones the changed code can
  affect (tooltip layer, `handle_panel_key`, focus-loss paths).
- **Not verified**: scale 1.5 and 1.25 (only 1 and 2 were captured, though the
  card uses the same `SurfaceScales` path as the existing tooltip); more than
  one output (the mirror-panel path compiles and uses the same geometry, but no
  second-output capture); right-to-left titles; a screen reader (the card is not
  an AT-SPI node; the button's accessible name still carries only title and
  ", active"); a physical keyboard or touch screen; the card when the panel
  takes keyboard focus on its initial button (it appears only after a Tab step
  by design, so a neutral click does not pop a card); labwc releases built on
  wlroots newer than 0.17.
