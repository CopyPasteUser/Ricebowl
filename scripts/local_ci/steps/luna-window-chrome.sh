#!/bin/bash
# local-ci step: luna-window-chrome
# Mirrors: riceplate-native.yml / native-layer-shell / Capture reversible Luna compositor window decorations
# Environment (set by scripts/local_ci.py): RUNNER_TEMP, GITHUB_SHA, TMPDIR, LCI_* ; cwd = fresh clone.
# LX1: real XP Luna chrome on the distro labwc 0.7.1 and the pinned 0.7.2 build.
set -e
timeout -k 5s 150s sh scripts/smoke_luna_window_chrome.sh
PATH="/opt/labwc-sg5:$PATH" timeout -k 5s 150s sh scripts/smoke_luna_window_chrome.sh \
    dist/riceplate-native-preview/labwc-0.7.2
