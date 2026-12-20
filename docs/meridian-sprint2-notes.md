# Sprint 2 scratch notes (untracked)
- Tools map: Haiku general-purpose subagents = read-only locate/log triage; me = root cause, edits, verify. caveman voice, ctx tools for big output.
- Repro scripts: /tmp/claude-1000/s/873766699054/scratchpad/{superrepro,superrepro2,verify}.sh (headless labwc + wtype -P Super_L -M logo ...)
- S1.2/S1.3 DONE 234b3574: labwc 0.7.1 no onRelease -> bare Super_L bind removed (Spotlight=W-space), W-Return=ToggleMaximize (your call: maximize not fullscreen). Control_R->control-center has same press-bug (open question to owner).
- Keybind code: ricebowl/de/window_chrome.py:376-470 (MERIDIAN_EXECUTE_KEYBINDS, MERIDIAN_LABWC_KEYBINDS, _apply_meridian_keybinds); defaults ricebowl/de/meridian_settings.py:518
- S1.7 diag: session script only sets PATH, no keyring; session.py:452 dbus-run-session fallback; autostart lacks gnome-keyring; sddm-autologin has no pam_gnome_keyring. Fix = session-private (ask first).
- S1.8 diag: iwlwifi 8265, powersave=3, 29x deauth reason 3 local; shell polls nmcli every 30s main.rs:1853.
