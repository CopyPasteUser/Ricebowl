#!/bin/bash
# local-ci step: meridian-dock-prefs
# Mirrors: (none) -- local-only addition (Meridian Sprint 2 S3); no hosted workflow runs it.
# Environment (set by scripts/local_ci.py): RUNNER_TEMP, GITHUB_SHA, TMPDIR, LCI_* ; cwd = fresh clone.
# Proves Dock position, size and magnification preferences apply live, including left and right Docks (virtual pointer, headless labwc).
set -e
timeout -k 5s 120s sh scripts/smoke_meridian_dock_prefs.sh
