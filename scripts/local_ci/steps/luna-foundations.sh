#!/bin/bash
# local-ci step: luna-foundations (local-only; no hosted-workflow equivalent)
# Super+E/R/L exclusive, bare Super inert, power button asks, safe app close on labwc 0.7.1.
# Environment (set by scripts/local_ci.py): RUNNER_TEMP, GITHUB_SHA, TMPDIR, LCI_* ; cwd = fresh clone.
timeout -k 5s 90s sh scripts/smoke_luna_foundations.sh
