#!/bin/bash
# local-ci step: meridian-m7
# Mirrors: (none) -- local-only addition (Meridian M7); no hosted workflow runs it.
# Environment (set by scripts/local_ci.py): RUNNER_TEMP, GITHUB_SHA, TMPDIR, LCI_* ; cwd = fresh clone.
# Proves Meridian M7: Spotlight (bounded math + Flatpak app with spaces + launch),
# Launchpad (full-screen paged app grid + Page_Down + Escape), and Notification Center drawer.
set -e
timeout -k 5s 240s sh scripts/smoke_meridian_m7.sh
