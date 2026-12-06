# Nested Luna session on the ThinkPad (6 December 2026)

What this is: the fresh build (HEAD ccbf491d, release `riceplate-native` built on the laptop)
run as a nested `ricebowl de start --nested --panel native --recipe xp-luna-columns` window
on the real XFCE/X11 desktop (eDP-1 1920x1080, i915), with a temporary private HOME so the
real `~/.config` was not touched. The picture is a `grim` capture taken inside the nested
compositor only (no other screen content).

Seen: desktop icons, wallpaper, taskbar, tray with the real battery state (100 %), a network
icon and the DE keyboard indicator.
Measured once, not a settled measurement: labwc 57 MB PSS, riceplate-native 11.5 MB PSS.

NOT proof of: login, relogin, XFCE rollback, suspend, lid, HiDPI on the real panel,
audio/Wi-Fi/Bluetooth popups, touch, pen, 8 h use. `qa_xp_luna_first_pass.py` correctly
reported `ready_for_manual_checks: false` here because this was not a native login session.
All P3-1..P3-7 stay NOT RUN.
