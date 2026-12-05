#!/bin/bash
# local-ci step: luna-dnd
# Mirrors: (none) -- local-only addition; no hosted workflow runs it.
# Environment (set by scripts/local_ci.py): RUNNER_TEMP, GITHUB_SHA, TMPDIR, LCI_* ; cwd = fresh clone.
# Drag and drop on real labwc 0.7.1 and the 0.7.2 pin with the real
# riceplate-native, a separate wl_data_device source client, a separate
# layer-shell sink client and the virtual pointer: drops on the empty desktop,
# folder icons, the Recycle Bin (separate confirmation) and the taskbar (task
# button launch, Start/taskbar pin), the refusals (symlink, traversal, remote
# host, wrong MIME, file icons, unwritable folders) and dragging a Desktop file
# icon into the taskbar band (sink receives text/uri-list, Escape cancels).
set -e
timeout -k 5s 420s sh scripts/smoke_luna_dnd.sh
PATH="/opt/labwc-sg5:$PATH" timeout -k 5s 420s sh scripts/smoke_luna_dnd.sh
