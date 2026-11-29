#!/bin/bash
# local-ci step: luna-taskbar-menu
# Mirrors: (none) -- local-only addition (LX5); no hosted workflow runs it.
# Environment (set by scripts/local_ci.py): RUNNER_TEMP, GITHUB_SHA, TMPDIR, LCI_* ; cwd = fresh clone.
# LX5: foot task-button PNG icon, task right-click menu Minimize/Restore/Close
# on a real window and a hidden battery item on a desktop, on labwc 0.7.1 and
# the 0.7.2 pin.
set -e
timeout -k 5s 220s sh scripts/smoke_luna_taskbar_menu.sh
PATH="/opt/labwc-sg5:$PATH" timeout -k 5s 220s sh scripts/smoke_luna_taskbar_menu.sh
