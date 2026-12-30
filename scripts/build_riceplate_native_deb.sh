#!/bin/sh
# Package an already compiled native RicePlate; never install it on the builder.
set -eu
# Package modes must not depend on the umask of whoever builds.
umask 022

if [ "$#" -ne 2 ]; then
    echo "Usage: $0 /absolute/path/to/riceplate-native /absolute/output.deb" >&2
    exit 1
fi
source_binary=$1
output=$2
project_root=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd -P)
if ! command -v dpkg-deb >/dev/null 2>&1 || \
   ! command -v dpkg-shlibdeps >/dev/null 2>&1 || \
   ! command -v readelf >/dev/null 2>&1 || \
   ! command -v sha256sum >/dev/null 2>&1; then
    echo "dpkg-deb, dpkg-shlibdeps, readelf and sha256sum are required." >&2
    exit 1
fi
if [ ! -f "$source_binary" ] || [ -L "$source_binary" ] || [ ! -x "$source_binary" ]; then
    echo "Source must be a real, executable native RicePlate binary." >&2
    exit 1
fi
if ! readelf -h "$source_binary" 2>/dev/null | grep -q 'Machine:.*Advanced Micro Devices X86-64'; then
    echo "Only x86-64 ELF binaries can enter this amd64 preview package." >&2
    exit 1
fi
if [ "$(dpkg --print-architecture)" != amd64 ]; then
    echo "Build the amd64 preview package on an amd64 Debian host." >&2
    exit 1
fi
if [ -e "$output" ] || [ -L "$output" ]; then
    echo "Refusing to overwrite an existing package: $output" >&2
    exit 1
fi
case "$output" in
    /*.deb) ;;
    *) echo "Output must be an absolute .deb file path." >&2; exit 1 ;;
esac

if [ -n "${SOURCE_DATE_EPOCH:-}" ]; then
    package_epoch=$SOURCE_DATE_EPOCH
elif command -v git >/dev/null 2>&1 && \
    git -C "$project_root" rev-parse --is-inside-work-tree >/dev/null 2>&1; then
    package_epoch=$(git -C "$project_root" log -1 --format=%ct HEAD)
else
    package_epoch=1704067200
fi
case "$package_epoch" in
    ''|*[!0-9]*) echo "Invalid SOURCE_DATE_EPOCH" >&2; exit 1 ;;
esac
SOURCE_DATE_EPOCH=$package_epoch
export SOURCE_DATE_EPOCH
LC_ALL=C
export LC_ALL

mkdir -p -- "$(dirname -- "$output")"
stage=$(mktemp -d)
trap 'rm -r -- "$stage"' EXIT
package_root="$stage/debian/ricebowl-riceplate-native"
install -D -m 0755 "$source_binary" "$package_root/usr/bin/riceplate-native"

# dpkg-shlibdeps derives the actual versioned shared-library requirements
# from the supplied ELF on the build host; no guessed ABI floors.
mkdir -p "$stage/debian"
printf '%s\n' 'Source: ricebowl-riceplate-native' \
    'Section: x11' 'Priority: optional' 'Maintainer: CopyPasteUser' \
    '' 'Package: ricebowl-riceplate-native' 'Architecture: amd64' \
    'Description: Native RicePlate preview' > "$stage/debian/control"
dependencies=$(cd "$stage" && dpkg-shlibdeps -O -e"$package_root/usr/bin/riceplate-native" |
    sed -n 's/^shlibs:Depends=//p')
if [ -z "$dependencies" ]; then
    echo "Could not derive dynamic dependencies for the native binary." >&2
    exit 1
fi
mkdir -p "$package_root/DEBIAN"
control="$project_root/packaging/wayland/native-control.in"
# The binary embeds Liberation Sans (SIL OFL 1.1) via include_bytes!, so the
# package must carry the copyright notice and the licence text (OFL condition 2).
copyright_file="$project_root/packaging/wayland/native-copyright"
font_licence="$project_root/assets/fonts/LiberationSans-LICENSE.txt"
touchpad_rule="$project_root/packaging/wayland/70-ricebowl-touchpad.rules"
if command -v git >/dev/null 2>&1 && \
   git -C "$project_root" rev-parse --is-inside-work-tree >/dev/null 2>&1; then
    command -v tar >/dev/null 2>&1 || { echo "tar is required" >&2; exit 1; }
    git -C "$project_root" archive -o "$stage/control.tar" HEAD -- \
        packaging/wayland/native-control.in packaging/wayland/native-copyright \
        packaging/wayland/70-ricebowl-touchpad.rules \
        assets/fonts/LiberationSans-LICENSE.txt
    mkdir -p -- "$stage/source"
    tar -xf "$stage/control.tar" -C "$stage/source"
    control="$stage/source/packaging/wayland/native-control.in"
    copyright_file="$stage/source/packaging/wayland/native-copyright"
    font_licence="$stage/source/assets/fonts/LiberationSans-LICENSE.txt"
    touchpad_rule="$stage/source/packaging/wayland/70-ricebowl-touchpad.rules"
fi
if [ ! -f "$control" ] || [ -L "$control" ]; then
    echo "Native control source is missing or a symlink" >&2; exit 1
fi
for notice in "$copyright_file" "$font_licence" "$touchpad_rule"; do
    if [ ! -f "$notice" ] || [ -L "$notice" ]; then
        echo "Native package file is missing or a symlink: $notice" >&2; exit 1
    fi
done
doc_dir="$package_root/usr/share/doc/ricebowl-riceplate-native"
install -D -m 0644 "$copyright_file" "$doc_dir/copyright"
install -D -m 0644 "$font_licence" "$doc_dir/LiberationSans-LICENSE.txt"
install -D -m 0644 "$touchpad_rule" \
    "$package_root/usr/lib/udev/rules.d/70-ricebowl-touchpad.rules"
awk -v depends="$dependencies" \
    '/^Description:/ {print "Depends: " depends} {print}' \
    "$control" > "$package_root/DEBIAN/control"
source_commit=unverified
if command -v git >/dev/null 2>&1 && \
   git -C "$project_root" rev-parse --is-inside-work-tree >/dev/null 2>&1; then
    source_commit=$(git -C "$project_root" rev-parse --verify HEAD)
fi
case "$source_commit" in
    unverified) ;;
    *[!0-9a-f]*|'') echo "Invalid package source commit" >&2; exit 1 ;;
esac
if [ "$source_commit" != unverified ] && [ "${#source_commit}" -ne 40 ]; then
    echo "Invalid package source commit length" >&2
    exit 1
fi
printf 'X-RiceBowl-Source-Commit: %s\n' "$source_commit" >> "$package_root/DEBIAN/control"
# Bind the stamped native payload to the exact staged bytes, not to a
# potentially changed caller-supplied binary path. This is package integrity,
# not evidence that an arbitrary ELF was built from the recorded Git commit.
native_digest=$(sha256sum -- "$package_root/usr/bin/riceplate-native")
native_digest=${native_digest%% *}
case "$native_digest" in
    ''|*[!0-9a-f]*) echo "Invalid native binary SHA-256" >&2; exit 1 ;;
esac
if [ "${#native_digest}" -ne 64 ]; then
    echo "Invalid native binary SHA-256 length" >&2
    exit 1
fi
printf 'X-RiceBowl-Native-SHA256: %s\n' "$native_digest" >> "$package_root/DEBIAN/control"
find "$package_root" -exec touch -h -d "@$package_epoch" -- {} +
dpkg-deb --build --root-owner-group "$package_root" "$output"
echo "Built $output (not installed)"
