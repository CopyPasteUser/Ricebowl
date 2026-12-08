#!/bin/bash
# local-ci step: meridian-dock
# Mirrors: (none) -- local-only addition (Meridian M3-5); no hosted workflow runs it.
# Environment (set by scripts/local_ci.py): RUNNER_TEMP, GITHUB_SHA, TMPDIR, LCI_* ; cwd = fresh clone.
# Proves Meridian Dock launch (gio shim), running dot on real foot, click minimize/activate,
# magnification + 0 idle wakeups, right-click pin/unpin, drag reorder, trash state, and restart persistence.
set -e
timeout -k 5s 240s sh scripts/smoke_meridian_dock.sh
