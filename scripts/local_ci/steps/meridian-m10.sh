#!/bin/bash
# local-ci step: meridian-m10
# Mirrors: (none) -- local-only addition (Meridian M10); no hosted workflow runs it.
# Environment (set by scripts/local_ci.py): RUNNER_TEMP, GITHUB_SHA, TMPDIR, LCI_* ; cwd = fresh clone.
# Proves Meridian M10: 1366x768, 1920x1080, 2560x1440@1.6/@2, portrait 768x1366,
# squircle icon theme, and multi-display (menu bar on each, dock on primary, popup on clicked output).
set -e
timeout -k 5s 240s sh scripts/smoke_meridian_m10.sh
