#!/bin/bash
# local-ci step: luna-appearance
# Mirrors: (none) -- local-only addition (LX2); no hosted workflow runs it.
# Environment (set by scripts/local_ci.py): RUNNER_TEMP, GITHUB_SHA, TMPDIR, LCI_* ; cwd = fresh clone.
# LX2: session-only XP Luna GTK theme/icons/Tahoma/cursor on labwc 0.7.1 and the 0.7.2 pin.
set -e
timeout -k 5s 150s sh scripts/smoke_luna_appearance.sh
PATH="/opt/labwc-sg5:$PATH" timeout -k 5s 150s sh scripts/smoke_luna_appearance.sh \
    dist/riceplate-native-preview/labwc-0.7.2
