#!/bin/bash
# local-ci step: luna-power-dialog
# Mirrors: (none) -- local-only addition (LX3); no hosted workflow runs it.
# Environment (set by scripts/local_ci.py): RUNNER_TEMP, GITHUB_SHA, TMPDIR, LCI_* ; cwd = fresh clone.
# LX3: XP Luna Turn Off / Log Off dialogs driven by keyboard against a fake
# org.freedesktop.login1 on a private bus (never real power) on labwc 0.7.1
# and the 0.7.2 pin.
set -e
timeout -k 5s 220s sh scripts/smoke_luna_power_dialog.sh
PATH="/opt/labwc-sg5:$PATH" timeout -k 5s 220s sh scripts/smoke_luna_power_dialog.sh
