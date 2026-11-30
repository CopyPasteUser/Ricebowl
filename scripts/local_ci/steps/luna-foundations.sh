#!/bin/bash
# local-ci step: luna-foundations
# Mirrors: (none) -- local-only addition (Lane B); no hosted workflow runs it.
# Ctrl+Alt+E/R/L/F exclusive, bare Super opens Start, power button asks, safe app close on labwc 0.7.1.
# Environment (set by scripts/local_ci.py): RUNNER_TEMP, GITHUB_SHA, TMPDIR, LCI_* ; cwd = fresh clone.
timeout -k 5s 90s sh scripts/smoke_luna_foundations.sh
