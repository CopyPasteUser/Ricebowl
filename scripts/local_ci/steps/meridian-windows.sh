#!/bin/bash
# local-ci step: meridian-windows
# Mirrors: (none) -- local-only addition (Meridian M5); no hosted workflow runs it.
# Environment (set by scripts/local_ci.py): RUNNER_TEMP, GITHUB_SHA, TMPDIR, LCI_* ; cwd = fresh clone.
# Proves Meridian M5: labwc rc placement/desktops/shortcuts, Mission Control with 5 real windows,
# App Switcher grouped by app, next-app-window, hide-app, quit-app, and configurable Hot Corners.
set -e
timeout -k 5s 240s sh scripts/smoke_meridian_windows.sh
