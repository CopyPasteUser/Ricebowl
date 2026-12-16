#!/bin/sh
# Build the optional ricebowl-wlroots package: Ubuntu 24.04's wlroots 0.17.1
# with the drag-and-drop crash fix, installed beside the system library.
# Usage: build_ricebowl_wlroots_deb.sh /path/to/wlroots_0.17.1.orig.tar.gz /absolute/output.deb
set -eu
[ "$#" -eq 2 ] || { echo "Usage: $0 wlroots_0.17.1.orig.tar.gz /absolute/output.deb" >&2; exit 1; }
source=$(readlink -f -- "$1")
output=$2
case "$output" in /*.deb) ;; *) echo "Output must be an absolute .deb path." >&2; exit 1 ;; esac
[ ! -e "$output" ] || { echo "Refusing to overwrite $output" >&2; exit 1; }
for tool in meson ninja patch dpkg-deb strip sha256sum; do
    command -v "$tool" >/dev/null 2>&1 || { echo "$tool is required." >&2; exit 1; }
done
root=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd -P)
echo "b4b1b08daf0728cd2648fb57660493e5b3eafe4fcc081c138de864895181cdfe  $source" |
    sha256sum --check --quiet || { echo "Unexpected wlroots source archive." >&2; exit 1; }
stage=$(mktemp -d)
trap 'rm -r -- "$stage"' EXIT
mkdir "$stage/src" "$stage/pkg"
tar -xzf "$source" -C "$stage/src" --strip-components=1
for change in ubuntu-layer-shell drag-source-reuse; do
    patch -s -d "$stage/src" -p1 < "$root/packaging/wlroots/$change.patch"
done
meson setup "$stage/build" "$stage/src" --buildtype=release -Dexamples=false \
    -Dwerror=false -Dbackends=drm,libinput,x11 >"$stage/log" 2>&1 &&
    ninja -C "$stage/build" libwlroots.so.12 >>"$stage/log" 2>&1 ||
    { tail -n 30 "$stage/log" >&2; exit 1; }
install -D -m 0644 "$stage/build/libwlroots.so.12" "$stage/pkg/usr/lib/ricebowl-wlroots/libwlroots.so.12"
strip --strip-unneeded "$stage/pkg/usr/lib/ricebowl-wlroots/libwlroots.so.12"
doc="$stage/pkg/usr/share/doc/ricebowl-wlroots"
install -D -m 0644 "$stage/src/LICENSE" "$doc/copyright"
install -m 0644 "$root"/packaging/wlroots/*.patch "$doc/"
mkdir -m 0755 "$stage/pkg/DEBIAN"
cat > "$stage/pkg/DEBIAN/control" <<CONTROL
Package: ricebowl-wlroots
Version: 0.17.1+ricebowl1
Section: x11
Priority: optional
Architecture: $(dpkg --print-architecture)
Maintainer: CopyPasteUser
Depends: libwlroots12t64 (>= 0.17.1)
Description: wlroots 0.17.1 with a drag-and-drop crash fix for RiceBowl
 Used by the RiceBowl session compositor only. The system library and other
 sessions stay unchanged; removing this package restores the system library.
CONTROL
find "$stage/pkg" -type d -exec chmod 0755 {} +
dpkg-deb --build --root-owner-group "$stage/pkg" "$output" >/dev/null
echo "Built $output"
