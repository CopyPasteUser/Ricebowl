#!/bin/bash
# local-ci step: luna-balloons-lock
# Mirrors: (none) -- local-only addition (LX7); no hosted workflow runs it.
# Environment (set by scripts/local_ci.py): RUNNER_TEMP, GITHUB_SHA, TMPDIR, LCI_* ; cwd = fresh clone.
# LX7: XP Luna Mako balloons (notify-send capture) and the shared Luna swaylock argv
# (ext-session-lock capture) on labwc 0.7.1 and the 0.7.2 pin.
set -e
timeout -k 5s 140s sh scripts/smoke_luna_balloons_lock.sh
PATH="/opt/labwc-sg5:$PATH" timeout -k 5s 140s sh scripts/smoke_luna_balloons_lock.sh \
    dist/riceplate-native-preview/labwc-0.7.2
