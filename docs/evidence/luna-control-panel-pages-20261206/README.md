# Luna Control Panel: the remaining pages as property sheets (2026-12-06)

Real captures of the genuine GTK Control Panel (`RiceSpiceWindow`, Luna profile),
not mock-ups. Second pass after `docs/evidence/luna-control-panel-20261206/`:
every page that was still a flat form is now an XP property sheet, the sheets
have Alt+letter mnemonics, and the German frames no longer show backend English.
Code state of the frames and of the checks below: commit `05c95ae5` (branch
`worktree-agent-ac0c0abc40735eee6`).

## Method

`scripts/capture_luna_control_panel_sheets.sh <out> [WxH] [scale] pages [mnemonics]`
starts a private headless labwc (`WLR_BACKENDS=headless`, pixman renderer,
config `macrice/de/resources/labwc`, own `XDG_RUNTIME_DIR`, `HOME`,
`XDG_CONFIG_HOME` and session bus) and runs
`scripts/capture_luna_control_panel_sheets.py --frames pages` once with
`LANG=en_US.UTF-8` and once with `LANG=de_DE.UTF-8`. It opens the window
maximized, opens each page, selects each tab and saves one `grim` frame. Only
page and tab navigation; no setting is changed.

The run was done **inside the clean Ubuntu 24.04 nspawn root** (`rbci`, user
`rbdev`, no network service, no printer, no Bluetooth adapter, no audio server),
not on the laptop: nmcli, BlueZ, CUPS and the laptop's own network names would
otherwise have ended up in the frames. So the pages show what a real service
layer reports on a machine without those services (honest unavailable states,
e.g. "Wi-Fi radio/scan unavailable: NetworkManager nmcli is not installed",
the container's real pending apt updates on the Updates page). Pages whose
controls are only drawn when a service answers (Wi-Fi toggle, network and
Bluetooth device rows, printer drop-down) are therefore **not in the frames**;
the unit tests cover them with fake services (below). Font: Tahoma is not
installed; the stack resolved to the container's fallback sans.

Commands: `sudo systemd-nspawn -a -q -D /var/lib/machines/rbci --user=rbdev
--bind-ro=<worktree>:/work/repo --bind=<scratch>:/out sh -c 'umask 022; cd
/work/repo && sh scripts/capture_luna_control_panel_sheets.sh /out/<dir> 1024x768 1
pages mnemonics'`, then the same with `1366x768 1 pages none` and
`2560x1440 1.5 pages none`.

## Files

* `{en,de}-1024x768-s1-<page>-<tab>.png`: every tab of Network (3), Bluetooth (2),
  Notifications (2), User Accounts (2), Automatic Updates (2), Printers and Faxes
  (2), Default Programs (2), Keyboard Shortcuts (1), Help and Support (2), Taskbar
  and Start Menu (2), Accessibility (2), plus Power and Mouse (first tab) to show
  the mnemonics on the first-pass sheets. 1024x768 at scale 1, underlines visible.
* `{en,de}-1366x768-s1-*` (network, keyboard shortcuts, printers, taskbar) and
  `{en,de}-2560x1440-s1.5-*` (network, keyboard shortcuts): kept frames; the other
  frames were pruned to keep the repository small.
* `*-measurements.json`: per frame the tab labels, the button row, the mnemonic
  labels and letters (`mnemonic_letters`, `mnemonics_unique`), the task-pane
  width, the window minimum width and every text the page showed (`texts`).
  All frames of all runs are listed there, also the pruned ones.

## What the captures show / measure

* Property sheet on every page: XP tab strip with the orange selected-tab line,
  group boxes with blue titles, and OK / Cancel / the page's own commit (or a
  disabled "Apply") under the sheet.
* Task pane: 216 px on every page, in English and German, at 1024x768,
  1366x768 and 2560x1440@1.5 (`task_pane_width`, 24 frames per run). A first
  run measured 220 px (Default Programs) and 229 px (German Network) because the
  selected entry was bold; it is not bold any more.
* Mnemonics: every footer button and every tab of every frame has a letter and no
  letter repeats on a sheet (`mnemonics_unique` true in all 144 frames); German
  letters differ from English because they follow the translated labels.
* German fit: the largest window minimum width is 732 px (German) and 683 px
  (English), against the 960 px default window.
* German text: a search of the `texts` of the German frames for common English
  words (the, and, is, are, not, with, can, may, use, set, current, unavailable,
  failed, connected, Discharging, ...) finds only the apt package named `login` in
  the Updates list; the container's unavailable states ("nicht installiert",
  "nicht verfügbar") are German too. The search is a heuristic, not a proof. The unit test `test_no_page_of_the_german_control_panel_shows_english_service_words`
  does the same search over all 18 pages with fake services.

## Checks on the same code

* `scripts/local_ci.sh --steps luna-settings-labwc,sg2-settings-gui` on the exact
  commit in the nspawn root (`rbdev`, labwc 0.7.1; `rust-build` ran as the
  prerequisite): 3 PASS, 0 FAIL, `complete=false` (89 steps not selected). The
  receipt is not committed (partial). `sg2-settings-gui` drives the real window with
  AT-SPI and real pointer and keyboard events. It failed twice during this pass and
  found two real layout problems that the unit tests did not: the Taskbar clock
  "unavailable" label sat on a tab nobody had opened, and a Save button sat below the
  fold of its tab. Both are fixed (the Taskbar sheet keeps both groups on its first
  tab, behavior group first, as XP's Taskbar tab does).
* The host `pytest` run on this exact code (umask 022, temp HOME, private headless
  labwc, whole `tests/`): 2816 passed, 13 skipped, 8 failed. The 8 failures are not
  from this change: `test_p1_missing_profile_service_offers_no_selector`,
  `test_d1_d4_trial_start_is_shown_then_kept_only_after_guard_confirms` and
  `test_read_only_package_set_gate_and_tampering` fail the same way on the untouched
  base commit `3a60cc95` (run in a separate worktree), and 5 in `test_local_ci.py`
  need `/root/.rustup` access on this host (known host artefact, see the P2 notes).

## Not covered

No physical-device run; no hover, pressed or focus-ring frames; the underline of
the mnemonics is drawn in all runs (also those that ask GTK to hide it), so
"hidden until Alt is pressed" is not verified; no real key presses of Alt+letter
(the unit tests use GTK's own `mnemonic_activate`); pages with a running
service (connected Wi-Fi, paired Bluetooth device, CUPS printers, DND on) are not
in the frames; empty tabs (Printers, Bluetooth devices, Visible networks) are the
honest unavailable state, not a layout defect; modal dialogs (Wi-Fi password,
enterprise profile, VPN import, confirmations) have no mnemonics and were not
re-checked in German; in-page command buttons have no mnemonics; Tahoma itself
was not available.
