# Luna Control Panel as an XP property sheet (2026-12-06)

Real captures of the genuine GTK Control Panel (`RiceSpiceWindow`, Luna
profile), not mock-ups.

## Method

`scripts/capture_luna_control_panel_sheets.sh <out> [WxH] [scale]` starts a
private headless labwc (`WLR_BACKENDS=headless`, pixman renderer, config
`macrice/de/resources/labwc`, own `XDG_RUNTIME_DIR`, own `HOME` and
`XDG_CONFIG_HOME`, own session bus; nothing of the user's session or
`~/.config` is read or written), sets the output mode with `wlr-randr`, then
runs `scripts/capture_luna_control_panel_sheets.py` once with `LANG=en_US.UTF-8`
and once with `LANG=de_DE.UTF-8`. The Python side opens the window maximized,
opens each sheet page, selects each tab and saves one `grim` frame. Only page and
tab navigation: no setting is changed. Whatever a service says is shown as the
page renders it (here: no audio server access, no `wlopm`, no on-screen
keyboard, no iio-sensor-proxy; the battery line is the real laptop battery).
Host: Linux Mint laptop, labwc 0.7.x, GTK 3.24, Wayland backend. Font: Tahoma is
not installed, so the `"Tahoma", "Liberation Sans"` stack resolved to Liberation
Sans.

## Files

* `{en,de}-1024x768-s1-*.png`: every sheet tab (power 0/1, input 0/1/2,
  displays, audio 0/1, date and time, regional, appearance) plus the category
  view; 1024x768 at scale 1.
* `{en,de}-1366x768-s1-*.png` and `{en,de}-2560x1440-s1.5-*.png`: category view
  was dropped; power "Energieschemas", mouse "Zeigeroptionen" and display
  "Einstellungen" kept (the other frames were pruned to keep the repository
  small, but `*-measurements.json` still lists all of them).
* `*-measurements.json`: task-pane width, window size, window minimum width and
  drop-down widths per frame, plus the button row (`sheet_buttons`,
  `buttons_sensitive`).

## What the captures show / measure

* Property sheet: XP tab strip with the orange selected-tab line, group boxes
  (labelled frame, blue title) inside each tab, a fixed-size sheet whose tab
  scrolls inside itself, OK / Cancel / the page's own commit (or a disabled
  "Apply") under the sheet, always in view.
* Task pane: 216 px wide in English and German at every size
  (`task_pane_width`).
* Drop-downs keep their natural width (200 px minimum for stand-alone
  drop-downs, 98 to 118 px in the Power grid); none stretches across the pane.
* German fit: the longest label, "Energieoptionen für die nächste Anmeldung
  speichern", wraps to three lines inside its button; the largest window
  minimum width is 695 px (German date and time page; English 624 px) against
  the 960 px default and the 1024 px smallest capture.

## Not covered

No physical-device run; no hover, pressed or focus-ring frames; the German
frames still show backend-only English words such as "Discharging"; non-sheet
pages are unchanged (flat Explorer-style form); Tahoma itself was not available.
