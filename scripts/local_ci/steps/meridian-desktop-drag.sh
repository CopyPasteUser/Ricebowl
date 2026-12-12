#!/bin/bash
# local-ci step: meridian-desktop-drag
# Mirrors: (none) -- local-only addition (Meridian Sprint 2 S6); no hosted workflow runs it.
# Environment (set by scripts/local_ci.py): RUNNER_TEMP, GITHUB_SHA, TMPDIR, LCI_* ; cwd = fresh clone.
# Proves a Desktop file icon follows the pointer on the right-aligned Meridian desktop and a drop on a folder moves the file (virtual pointer, headless labwc).
set -e
timeout -k 5s 120s sh scripts/smoke_meridian_desktop_drag.sh
