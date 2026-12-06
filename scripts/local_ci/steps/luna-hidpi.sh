#!/bin/bash
# local-ci step: luna-hidpi
# Mirrors: (none) -- local-only addition (P0-1); no hosted workflow runs it.
# Environment (set by scripts/local_ci.py): RUNNER_TEMP, GITHUB_SHA, TMPDIR, LCI_* ; cwd = fresh clone.
# P0-1: XP Luna shell at the preferred buffer scale on labwc 0.7.1, 2560x1440
# at scale 2, 1.5 and 1.25: every surface gets wp_fractional_scale_v1, Start /
# task button / tray / desktop answer at logical coordinates, and taskbar clock,
# desktop label, desktop icon, tray volume card and Turn Off dialog title edges
# are not an upscaled 1x buffer (scripts/luna_hidpi_check.py).
set -e
timeout -k 5s 300s sh scripts/smoke_luna_hidpi.sh
