#!/bin/bash
# local-ci step: multi-bar
# Mirrors: (none) -- local-only addition (Meridian M1-4); no hosted workflow runs it.
# Environment (set by scripts/local_ci.py): RUNNER_TEMP, GITHUB_SHA, TMPDIR, LCI_* ; cwd = fresh clone.
# Proves a schema v14 recipe with both a top bar (24 px) and a bottom bar (40 px)
# renders both bars and handles real Wayland pointer clicks on each in headless labwc.
set -e
timeout -k 5s 180s sh scripts/smoke_multi_bar.sh
