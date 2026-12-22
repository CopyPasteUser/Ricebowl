#!/bin/sh
# Build labwc 0.7 with the fix for the crash without an active monitor: with
# every output off or unplugged, closing a menu or a window ended the whole
# session. Nothing is installed; the script only writes the finished program.
# Usage: build_labwc.sh /path/to/labwc-0.7.4.tar.gz /absolute/output/labwc
set -eu
[ "$#" -eq 2 ] || { echo "Usage: $0 labwc-0.7.4.tar.gz /absolute/output/labwc" >&2; exit 1; }
source=$(readlink -f -- "$1")
output=$2
[ -f "$source" ] || { echo "No such source archive: $1" >&2; exit 1; }
case "$output" in /*) ;; *) echo "Output must be an absolute path." >&2; exit 1 ;; esac
[ ! -e "$output" ] || { echo "Refusing to overwrite $output" >&2; exit 1; }
for tool in meson ninja patch strip; do
    command -v "$tool" >/dev/null 2>&1 || { echo "$tool is required." >&2; exit 1; }
done
root=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd -P)
stage=$(mktemp -d)
trap 'rm -r -- "$stage"' EXIT
mkdir "$stage/src"
tar -xzf "$source" -C "$stage/src" --strip-components=1
version=$(sed -n "s/^ *version: '\(0\.7\.[0-9]*\)',*$/\1/p" "$stage/src/meson.build" | head -n 1)
[ -n "$version" ] || { echo "This is not a labwc 0.7 source archive." >&2; exit 1; }
for change in "$root"/packaging/labwc/*.patch; do
    patch -s -d "$stage/src" -p1 < "$change"
done
meson setup "$stage/build" "$stage/src" --buildtype=release --prefix=/usr/local \
    -Dwerror=false -Dnls=disabled >"$stage/log" 2>&1 &&
    ninja -C "$stage/build" labwc >>"$stage/log" 2>&1 ||
    { tail -n 30 "$stage/log" >&2; exit 1; }
strip --strip-unneeded "$stage/build/labwc"
install -D -m 0755 "$stage/build/labwc" "$output"
echo "Built $output (labwc $version)"
