#!/bin/sh
# CI only: P0-8 locker relaunch on real labwc + swaylock (see smoke_luna_locker.py).
# Optional $1: artifact directory (default dist/riceplate-native-preview).
set -eu
source_root=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd -P)
artifact=${1:-"$source_root/dist/riceplate-native-preview"}
for executable in labwc wlr-randr swaylock grim dbus-run-session; do
    command -v "$executable" >/dev/null || { echo "Missing test dependency: $executable" >&2; exit 1; }
done
runtime=$(mktemp -d)
chmod 0700 "$runtime"
trap 'rm -rf -- "$runtime"' EXIT
mkdir -p "$artifact"
dbus-run-session -- /usr/bin/python3 "$source_root/scripts/smoke_luna_locker.py" \
    "$runtime/phases" "$artifact"
