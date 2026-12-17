# Phase 2U handoff (owner notes of 2026-12-17)

Pick up here when a session ends mid-phase. Tick an item only when its test or
smoke passes. Owner decisions are in the "Decided" list; do not ask again.

## Decided

- Scope: only **Meridian**, **XP Luna** and the **Win10** rice are released for now,
  in RiceBowl, RiceField and Taskotto. Remove Classic, Chrome, Win7/Aero, Win98,
  ChromeOS and Frutiger from the Wayland shell and both apps. The XFCE/X11 path stays
  working (AGENTS.md).
- The Win10 rice is now called **Cobalt** (owner choice). Only shown names change
  (`settings.py` RICE_NAMES, `examples/wayland/win10.json` name); the recipe id
  `win10` and file names stay, so saved profiles keep working.
- Boot splash: the owner's Gemini logo (`assets/plymouth/source/ricebowl-logo.png`)
  in the Meridian Plymouth theme, rising and fading in, then breathing. Done.
- The Gemini pictures in ~/Downloads were deleted on request.

## Open items

| # | Item | Notes |
| --- | --- | --- |
| 1 | Rice switch refused: "RiceProfile changed outside RiceBowl" | **Fixed**: `ProfileSession.refresh()` before preflight in `session.py`; the live supervisor had rewritten the files since login. Test `test_refresh_accepts_a_rewrite_by_the_live_supervisor`. Also explains RiceField showing macOS in Win10. |
| 2 | Bluetooth cannot be switched on in Win10 | **Fixed** in the tray (`bluetooth.rs`) and in Settings (`settings_backend.set_bluetooth_power`, test `test_settings_bluetooth_unblock.py`): a soft rfkill block shows as Off and is lifted with `rfkill unblock bluetooth` before powering on. |
| 3 | Win10 tray popups look bare, not like Win10 | Owner meant the right-click menu of app tray icons (e.g. Claude). **Done**: `paint_ten_tray_menu` draws it flat in the Win10 context-menu colours (dark/light from Win10 prefs), 1 px frame, no coloured header bar, drawn check and radio marks, page line only when it pages; a short menu sits at the bottom next to the taskbar (`MenuPopup::compact_offset` / `hit_compact`), a click above it closes it. Not yet seen live on a real tray icon. The first build panicked on HiDPI (logical stride into a scaled canvas) and the session fell back to Waybar; fixed in `9f5c6768` with a scale-2 test. |
| 4 | Win10 charging icon: battery fill shifted left | **Fixed** in `win10_tray.rs::battery()`: body moves right and the plug no longer overlaps it. Not yet checked in a live screenshot. |
| 5 | Own profile-picture folders like the wallpaper galleries | **Done**: `profile_galleries.py` (folders in `profile-picture-galleries.json`, scanned on a worker, 48 pictures per folder) and "Your picture folders" with Add/Remove on the account page of every Settings look. Test `test_profile_galleries.py`, smoke `smoke_win10_settings.sh users`. |
| 6 | Win10 idle RAM 880 MB (goal < 300 MB PSS session + services) | **Measured, no regression**: `smoke_win10_session.sh` gives 78 MB PSS for the Win10 session; the live Meridian session is 194 MB with portals and PipeWire; root services 126 MB. Taskotto's "in use" is MemTotal − MemAvailable, which also counts the kernel (slab, page tables, about 400 MB) and every app. Possible later saving: the Python launcher (20-28 MB). |
| 7 | Claude desktop asks to log in every time | **Done (owner chose b)**: `--password-store=basic` added to the Exec lines of `~/.local/share/applications/com.anthropic.Claude.desktop`. Cause: Phase 1 disabled gnome-keyring on purpose (user units `gnome-keyring-daemon.service/.socket` masked, not in labwc autostart, `pam_gnome_keyring` off in `/etc/pam.d/sddm`). Claude's D-Bus request for `org.freedesktop.secrets` then fails (exit 1), so its login is never stored. Options: (a) unmask the keyring again (a fingerprint login leaves it locked, so one password prompt per login), or (b) start Claude with `--password-store=basic` (no keyring, token stored only lightly obfuscated). |
| 8 | RiceField network tabs do not match the originals | **Done, owner confirmed** (RiceField `44134e6` + `52927a2` for the native shells): Network opens in the main pane for Win10 ("Computer (n)" + rule, large tiles), XP ("Local Network" underline, name beside icon) and Meridian ("Network" title, icon grid); double click/Enter opens, context menu Open/New tab/Sign in, Refresh rescans. |
| 9 | RiceField Win10 Quick access: entries not clickable, they light up when hovering the matching Places entry | **Fixed** (RiceField `1152aaf`): Quick access rows get their own id scope. |
| 10 | RiceField properties dialogs do not match each rice | **Done, needs owner check** (RiceField, commit after `91647d3`): Win10/XP '<name> Properties' with General/Security/Details tabs, aligned facts, OK; Meridian '<name> Info' with collapsible General/More Info/Sharing & Permissions. Screenshots checked headless for all three; switching tabs by mouse not tested headless. |
| 11 | RiceField context menu lacks "Extract here" | **Fixed** (`1152aaf`): every skin says Extract Here. |
| 12 | RiceField drag and drop into another folder does not work | **Fixed** (`1152aaf`); dropping onto another tab added in RiceField `91647d3`, **owner confirmed**: drops copied by default, so the file stayed put. Now a drop moves on the same file system (Shift move, Ctrl copy). Not reproduced live. |
| 13 | RiceField Move to Trash very slow; no Delete entry | **Fixed** (`1152aaf`): `trash::os_limited::list` stat'ed `/mnt/medien`, an automount of an offline CIFS share (192.168.178.66), 2×10 s per call. New `trash_index.rs` skips waiting automounts and FUSE. Delete permanently is in the menus. Owner may also want `x-systemd.mount-timeout=3s` on that fstab line. |
| 14 | Taskotto has no dark/light mode | RiceBowl side done: the Taskotto RicePack carries `mode = "dark"/"light"/"auto"` (`taskotto.color_mode`: Win10 dark-mode switch, Meridian preference, others light). Taskotto side **done** (Taskotto `e9ab1f7`, Win10 and Mac looks; XP Luna stays light). A Win10 dark-mode toggle reaches Taskotto only at the next rice switch or login. |
| 15 | Scope cut (see Decided) | **Done as hiding (owner choice)**: only Meridian, XP Luna and Cobalt are offered in the RiceBowl rice choice (`settings.RELEASED_RICES`), RiceField's theme selector (`RELEASED_IDS`, RiceField `42379d1`) and Taskotto's picker (`Theme::OFFERED`, Taskotto `e74de93`, plus the neutral System look). The other rices stay bundled, so saved choices, ricepacks and the XFCE path keep working. |
| 16 | Distro question | answered in chat; no work |
| 17 | RAM: fingerprint stack on demand (owner approved) | **Done**: `/etc/systemd/system/open-fprintd.service.d/50-ricebowl-on-demand.conf` (`Wants=python3-validity.service`, `RuntimeMaxSec=600`) and `python3-validity.service.d/50-ricebowl-on-demand.conf` (`PartOf=open-fprintd.service`); `ricebowl-fprint-resume.service` now uses `try-restart`. Boot unchanged (greeter fingerprint), both stop 10 min after start (~40 MB), D-Bus brings them back. Measured: first request after a stop sees no device, the reader is there after 1.4 s; the lock screen retries every 2 s, a first sudo may ask for the password. Rollback: delete both drop-ins, `restart` in the resume unit, `systemctl daemon-reload`. |
