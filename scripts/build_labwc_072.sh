#!/bin/sh
# Build labwc 0.7.2 from an unpacked source tree into a private prefix.
#
# This is the only way RiceBowl gets window shadows and the newer theme keys
# (see docs/meridian-window-chrome-limits.md). It never installs into /usr
# and never replaces the distribution labwc: the result lives in PREFIX, and
# a RiceBowl session uses it only when PREFIX/bin comes first in PATH.
#
# Usage: build_labwc_072.sh /path/to/labwc-0.7.2-source /absolute/private/prefix
# Source: the upstream release tarball, https://github.com/labwc/labwc/releases
# (verify its signature or checksum yourself; this script downloads nothing).
set -eu

src=${1:-}
prefix=${2:-}
if [ -z "$src" ] || [ -z "$prefix" ]; then
    echo "Usage: $0 /path/to/labwc-0.7.2-source /absolute/private/prefix" >&2
    exit 2
fi
case "$prefix" in
    /usr|/usr/*|/bin|/bin/*|/sbin|/sbin/*|/lib|/lib/*|/etc|/etc/*|/opt|/var|/boot)
        echo "Refusing system prefix: $prefix" >&2
        exit 2 ;;
    /*) ;;
    *) echo "Prefix must be absolute: $prefix" >&2; exit 2 ;;
esac
[ -f "$src/meson.build" ] || { echo "No meson.build in $src" >&2; exit 2; }
version=$(sed -n "s/.*version: *'\([0-9.]*\)'.*/\1/p" "$src/meson.build" | head -n 1)
if [ "$version" != "0.7.2" ]; then
    echo "Expected labwc 0.7.2 source, found '${version:-unknown}'" >&2
    exit 2
fi
for tool in meson ninja pkg-config; do
    command -v "$tool" >/dev/null 2>&1 || { echo "Missing build tool: $tool" >&2; exit 2; }
done

build=$(mktemp -d "${TMPDIR:-/tmp}/labwc-072-build.XXXXXX")
trap 'rm -rf "$build"' EXIT
meson setup "$build" "$src" --prefix="$prefix" --buildtype=release \
    -Dxwayland=enabled -Dsvg=enabled -Dnls=disabled -Dman-pages=disabled
ninja -C "$build"
ninja -C "$build" install
echo "labwc 0.7.2 installed into $prefix only."
echo "Try: PATH=$prefix/bin:\$PATH $prefix/bin/labwc --version"
echo "Remove again: rm -rf $prefix"
