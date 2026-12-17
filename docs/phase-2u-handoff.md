# Phase 2U handoff (owner notes of 2026-12-17)

Pick up here when a session ends mid-phase. Tick an item only when its test or
smoke passes. Owner decisions are in the "Decided" list; do not ask again.

## Decided

- Scope: only **Meridian**, **XP Luna** and the **Win10** rice are released for now,
  in RiceBowl, RiceField and Taskotto. Remove Classic, Chrome, Win7/Aero, Win98,
  ChromeOS and Frutiger from the Wayland shell and both apps. The XFCE/X11 path stays
  working (AGENTS.md).
- The Win10 rice gets a new name. The owner rejected Tessera, Nimbus, Quartz and
  Polaris; offer new ones.
- Boot splash: one still logo (owner makes it with Gemini, prompt given in chat)
  plus a light animation in a Plymouth script theme. No video frames.
- The Gemini pictures in ~/Downloads were deleted on request.

## Open items

| # | Item | Notes |
| --- | --- | --- |
| 1 | Rice switch refused: "RiceProfile changed outside RiceBowl" | **Fixed**: `ProfileSession.refresh()` before preflight in `session.py`; the live supervisor had rewritten the files since login. Test `test_refresh_accepts_a_rewrite_by_the_live_supervisor`. Also explains RiceField showing macOS in Win10. |
| 2 | Bluetooth cannot be switched on in Win10 | **Fixed** in the tray: a soft rfkill block removes the BlueZ adapter; `bluetooth.rs` now shows that as Off and runs `rfkill unblock bluetooth` before powering on. Open: the Python Settings page (`settings_backend.set_bluetooth_power`) still only reports the rfkill error. |
| 3 | Win10 tray popups look bare, not like Win10 | network, volume, battery flyouts |
| 4 | Win10 charging icon: battery fill shifted left | **Fixed** in `win10_tray.rs::battery()`: body moves right and the plug no longer overlaps it. Not yet checked in a live screenshot. |
| 5 | Own profile-picture folders like the wallpaper galleries | reuse `wallpaper_galleries.py` model |
| 6 | Win10 idle RAM 880 MB (goal < 300 MB PSS session + services) | measure per process first |
| 7 | Claude desktop asks to log in every time | likely the keyring is not unlocked at fingerprint login |
| 8 | RiceField network tabs do not match the originals | |
| 9 | RiceField Win10 Quick access: entries not clickable, they light up when hovering the matching Places entry | **Fixed** (RiceField `1152aaf`): Quick access rows get their own id scope. |
| 10 | RiceField properties dialogs do not match each rice | |
| 11 | RiceField context menu lacks "Extract here" | **Fixed** (`1152aaf`): every skin says Extract Here. |
| 12 | RiceField drag and drop into another folder does not work | **Fixed, needs owner check** (`1152aaf`): drops copied by default, so the file stayed put. Now a drop moves on the same file system (Shift move, Ctrl copy). Not reproduced live. |
| 13 | RiceField Move to Trash very slow; no Delete entry | **Fixed** (`1152aaf`): `trash::os_limited::list` stat'ed `/mnt/medien`, an automount of an offline CIFS share (192.168.178.66), 2×10 s per call. New `trash_index.rs` skips waiting automounts and FUSE. Delete permanently is in the menus. Owner may also want `x-systemd.mount-timeout=3s` on that fstab line. |
| 14 | Taskotto has no dark/light mode | follow the rice/GTK preference |
| 15 | Scope cut (see Decided) | three repos |
| 16 | Distro question | answered in chat; no work |
