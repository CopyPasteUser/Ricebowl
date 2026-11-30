#!/bin/bash
# local-ci step: luna-desktop-pointer
# Mirrors: (none) -- local-only addition; no hosted workflow runs it.
# Environment (set by scripts/local_ci.py): RUNNER_TEMP, GITHUB_SHA, TMPDIR, LCI_* ; cwd = fresh clone.
# XP Luna desktop pointer behaviour on real labwc 0.7.1 and the 0.7.2 pin with
# the real riceplate-native, swaybg and the virtual pointer: wallpaper visible,
# left vs right click (icon menu vs desktop menu), rubber-band selection,
# Escape cancel, icon drag + Luna grid snap persisted to the private layout.
set -e
timeout -k 5s 220s sh scripts/smoke_luna_desktop_pointer.sh
PATH="/opt/labwc-sg5:$PATH" timeout -k 5s 220s sh scripts/smoke_luna_desktop_pointer.sh
