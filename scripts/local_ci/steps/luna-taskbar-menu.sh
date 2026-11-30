#!/bin/bash
# local-ci step: luna-taskbar-menu
# Mirrors: (none) -- local-only addition (LX5 + LX6); no hosted workflow runs it.
# Environment (set by scripts/local_ci.py): RUNNER_TEMP, GITHUB_SHA, TMPDIR, LCI_* ; cwd = fresh clone.
# LX5: foot task-button PNG icon, task right-click menu Restore/Minimize/Maximize/Close,
# left-click toggle, middle-click close, Start and clock (full date) tooltips,
# on a real window, hidden battery on a desktop. LX6: labwc desktop root menu
# (Arrange Icons By, Refresh, New > Folder/Text Document, Properties) and real
# New Folder / New Text Document in a temp XDG_DESKTOP_DIR, on labwc 0.7.1 and
# the 0.7.2 pin.
set -e
timeout -k 5s 220s sh scripts/smoke_luna_taskbar_menu.sh
PATH="/opt/labwc-sg5:$PATH" timeout -k 5s 220s sh scripts/smoke_luna_taskbar_menu.sh
