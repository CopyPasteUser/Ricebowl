#!/bin/bash
# local-ci step: luna-reference-frames
# Mirrors: (none) -- local-only addition (Meridian M0-1 / G-LUNA); no hosted workflow runs it.
# Environment (set by scripts/local_ci.py): RUNNER_TEMP, GITHUB_SHA, TMPDIR, LCI_* ; cwd = fresh clone.
# Verifies that XP Luna reproduces all 16 M0 reference frames (8 states x 2 scales)
# pixel-identically (exact SHA-256 match) in a disposable headless labwc session.
set -e
timeout -k 5s 300s sh scripts/capture_luna_reference.sh --verify "$PWD/docs/evidence/luna-reference"
