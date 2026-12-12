#!/bin/bash
# local-ci step: meridian-dock-autohide
# Mirrors: (none) -- local-only addition (Meridian Sprint 2 S1.5); no hosted workflow runs it.
# Environment (set by scripts/local_ci.py): RUNNER_TEMP, GITHUB_SHA, TMPDIR, LCI_* ; cwd = fresh clone.
# Proves the auto-hide Dock reveals at the screen edge and hides again (virtual pointer, headless labwc).
set -e
timeout -k 5s 120s sh scripts/smoke_meridian_dock_autohide.sh
