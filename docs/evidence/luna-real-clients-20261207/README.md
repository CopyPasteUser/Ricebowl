# Real clients under the XP Luna session, Mako 1.8 Do Not Disturb, touch and pen (7 December 2026)

Container evidence, not hardware evidence. Everything below ran headless
(`WLR_BACKENDS=headless`, pixman, no GPU, no real input devices) on labwc 0.7.1 and
the 0.7.2 pin in the disposable Ubuntu 24.04 nspawn root `/var/lib/machines/rbci`, as the
unprivileged `rbdev` user. Nothing was run on the host compositor and nothing was
installed on the host. No P3 item is marked PASS by this evidence.

## What was installed in the container root (and only there)

`apt-get install` inside `rbci` on 7 December 2026 (43 new packages including
dependencies): `jq 1.7.1-3ubuntu0.24.04.3`, `gnome-text-editor 46.3-0ubuntu2` (GTK4 +
libadwaita), `featherpad 1.4.1-0ubuntu4` (Qt5), `qtwayland5 5.15.13-1`,
`gtk-4-examples 4.14.5+ds-0ubuntu0.10` (only for exploratory probing, not used by the
smoke), `evemu-tools 2.7.0-4build1` (only for the blocker probe). Thunar `4.18.8-1build3`
was already there (provisioned). `scripts/local_ci/provision.sh` now lists `jq`,
`gnome-text-editor`, `featherpad` and `qtwayland5` so a freshly provisioned root has them;
the two probe-only packages are not added.

## Gap 1: Do Not Disturb on Mako 1.8 (set, clear, readback)

Before: the distribution Mako 1.8.0's `makoctl` is a shell script that needs `jq`, the
root had none, so the card could only show "Do Not Disturb needs the jq tool for this
Mako version" and live Do Not Disturb was proven on the source-locked 1.11 only.

With `jq` installed, `scripts/smoke_luna_notification_card.sh OUT en` against the
**distribution Mako 1.8.0** passes every cell, live (`makoctl` is the 1.8-type shell script,
`jq` on PATH; receipt cell says so):

* real pointer click on the card's Do Not Disturb row sets Mako's `ricebowl-do-not-disturb`
  mode (read back with `makoctl mode`), the check box is drawn checked;
* a change made outside the card (`makoctl mode -r` / `-a`) is what the next open shows;
* the keyboard (Down to the row, Enter) clears the mode again (read back);
* three real notifications, Clear all (active list empty, history holds all three),
  Notification Center link, the labelled `ListHistory` shim, a killed Mako.

The named "needs jq" state must not rot, so the smoke has a new `nojq` variant (English
card, `jq` hidden from PATH by a symlink farm of every other PATH entry): the card says it,
the row is inert, nothing changes. Frames: `mako-1.8-dnd/` (live) and `mako-1.8-nojq/`.
Local CI step `luna-notification-card` now runs en, de, nested, nojq on 1.8 and en on 1.11.

## Gap 2: Thunar, a GTK4 editor and a Qt5 editor as real clients

Local CI step `luna-real-clients` (`scripts/smoke_luna_real_clients.sh`, `.py`), labwc 0.7.1
and the 0.7.2 pin. The smoke runs the **real full-login labwc launch** for the saved XP Luna
selection (the recorded exec also used by `smoke_luna_appearance.py`: Luna theme, rc.xml,
session-only GTK theme/icons/Tahoma/cursor and the Qt gtk3 platform theme in the
environment) and the real `riceplate-native` Luna panel, in a throw-away HOME and a private
D-Bus without portals. The supervisor, idle lock and polkit agent of a login are not
started. The three programs are the unmodified distribution packages; input is the virtual
pointer (`wayland_pointer_click`) and `wtype`; observation is `grim`, the panel's window
trace, AT-SPI (panel task buttons; Thunar's status bar and dialogs) and the files written.

| Client | Result (container, labwc 0.7.1 and 0.7.2) |
| --- | --- |
| Thunar (GTK3) | Server-side Luna title band of exactly the title height and a red close button; task button `files - Thunar, active` (panel trace and AT-SPI); Luna GTK theme as drawn (white base view, blue Places pane, themed menu) and in the process environment; pointer-select a file, F2, new name, Enter renamed the file on disk; Enter on a folder retitled the window and the task button followed; taskbar click minimised and restored it; Luna maximise button filled the work area and restored; Luna close button ended the process (exit 0) and removed the task button. |
| GNOME Text Editor (GTK4 + libadwaita) | **Client-side** decoration: labwc draws no title band; the header bar carries the Luna blue from the theme's `gtk-4.0`; typed text, Ctrl+S, the real GTK file chooser (themed), path typed, file on disk holds the text; the task button follows the file name; Alt+F4 with unsaved changes did not close it (the application's own "Save Changes?" prompt), Escape kept the window and left the file unchanged; after saving, Alt+F4 ended it (exit 0) and removed the task button. |
| FeatherPad (Qt5, Wayland plugin, gtk3 platform theme) | Server-side Luna title band (it negotiates xdg-decoration) and red close button; the GTK3 file chooser it opens through the platform theme is Luna-themed, its own tool bar and tab area only partly (grey, not Luna blue); save through the dialog verified on disk; the Luna close button with unsaved changes raised the application's own prompt, Escape kept window and file; after the save the close button ended it (exit 0). |
| Thunar again at 1024x768 | Same title band, task button, full-width maximise and restore, close. |

Frames: `labwc-0.7.1/` and `labwc-0.7.2/` (`luna-clients-*.png`), each with
`luna-clients-receipt.txt` (the PASS cells) and `luna-clients-receipt.json`.

### Findings (observed, not fixed here)

* **Application dialogs get their own task buttons.** "Save As", "Save Changes?", Thunar's
  "Create/Rename" and FeatherPad's prompt each appear as a second button (grouped as
  "(2)" for the same application where the panel groups). XP does not give owned dialogs a
  taskbar button. Not changed here; it is a panel policy question.
* **GTK4/libadwaita windows keep client-side decorations** (header bar with a close mark,
  no minimise/maximise marks in this app): labwc cannot give them the Luna title band. This
  is the documented platform limit, now measured on a real GTK4 application.
* Long window titles are cut in the task button (`New Document (Draf`).
* The task-button icon of Thunar is a generic tool glyph in the frames.

### What this smoke needed to be deterministic (test-harness facts)

* GDK3 never matches the highest keycode of `wtype`'s throw-away keymap, so every named
  key carries an unbound pad key (`scripts/gtk_keyboard.py`, as the other GTK smokes).
* A pointer click on a GTK3 menu item, and Shift+Ctrl chords, were not delivered through
  the virtual devices, so menus are only opened and the file operation is F2/rename.
* **labwc 0.7.2 lost keys intermittently until `wtype` stayed alive 400 ms after its last
  key.** Measured on the otherwise identical smoke: without the hold 0.7.2 passed 0 of 3
  runs (typed text in Thunar's rename dialog, Ctrl+S in FeatherPad did not arrive)
  while 0.7.1 passed 2 of 2; with the hold 0.7.2 passed 3 of 3 and 0.7.1 1 of 1 (and the
  exact-commit CI run below). The
  mechanism (the virtual keyboard, and with it its keymap, is destroyed when `wtype`
  exits, while GTK and Qt translate queued key events late) is a hypothesis that fits the
  A/B result; it was not isolated further. Real keyboards are not affected by this.
* Typed paths: GNOME Text Editor and the GTK file chooser preselect part of the suggested
  name, so the field is selected completely (Ctrl+A) before the path is typed.

## Local CI (exact commit)

`scripts/local_ci.sh --steps luna-real-clients,luna-notification-card` on commit
`1a7bb6daadbd290129978be664ccf3cb87c88721`, run in the `rbci` root as `rbdev`: `rust-build`
PASS (186 s), `mako-build` PASS (cache), `luna-notification-card` PASS (99 s),
`luna-real-clients` PASS (158 s) = 4 PASS, 90 SKIPPED, `complete=false`. Receipt:
`docs/evidence/local-ci/1a7bb6daadbd/` (a partial receipt, not a release receipt). A second
run of `luna-real-clients` on the same commit passed again (165 s; receipt kept outside the
repository). Every frame in `labwc-0.7.1/`, `labwc-0.7.2/`, `mako-1.8-*` and `mako-1.11-en/`
comes from the first run.

## Gap 3: touch and pen, a documented blocker (nothing was faked)

`scripts/probe_luna_virtual_input.sh` (not a CI step; it only records facts) output is
`touch-pen-blocker-probe.txt`:

* The container has no `/dev/uinput` and no `/dev/input`; opening `/dev/uinput` fails with
  ENOENT; `evemu-device` with a minimal absolute-touch description ends with
  "could not create device: -1". The host does have `/dev/uinput` (root, 0600) but it was
  **deliberately not bound into the container**: a uinput device is a global kernel input
  device, so the host's own session would pick it up and receive the injected touches.
* labwc 0.7.1 advertises `zwlr_virtual_pointer_manager_v1` and
  `zwp_virtual_keyboard_manager_v1` only. There is no virtual-touch or virtual-tablet
  global (none exists in wlroots), `wl_seat` advertises no touch capability and no tablet
  manager is offered while no tablet exists. labwc 0.7.2's `src/seat.c` implements the
  same two virtual devices. wlroots' headless backend can create touch devices
  (`wlr_headless_add_input_device`) but only from code linked into the compositor process,
  which labwc does not expose.
* The only remaining ways would be a stub compositor that sends `wl_touch` to RicePlate (a
  partial-function mock of the thing under test, which this repository forbids as evidence)
  or a VM/machine with a real or virtual touch input device and labwc's libinput backend.

So P1-8 (tap, 500 ms long-press, drag, finger reach, rotation) remains software-tested only
(pure state machine unit tests) and stays open for P3-3 on the ThinkPad. Pen has no
RicePlate handling at all and was not tested.

## What was NOT verified

* Anything on the ThinkPad: real keyboard, touch and pen, GPU rendering, the 2560x1440
  panel, Wi-Fi/Bluetooth/audio state in these clients, suspend/lid/lock.
* Applications beyond these three (Firefox, LibreOffice, Nautilus, Dolphin, Kate), GVfs
  mounts, thumbnails, trash, portals (the private bus has none, so GTK and Qt used their
  own file chooser and prompts, not the portal ones).
* Drag and drop to or from these windows (see the roadmap `luna-dnd` note).
* Mako versions other than 1.8.0 and 1.11.0; the Do Not Disturb Mako 1.8 run uses the
  `jq` of Ubuntu 24.04 (1.7.1).
* Visual comparison against a real Windows XP capture; the frames show the Luna rice
  as rendered here, not a claim of pixel fidelity.
