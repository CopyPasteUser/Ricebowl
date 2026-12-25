#!/usr/bin/env bash
# Reproducible, no-install core package from tracked project files.
# Restrict the source manifest to git-tracked Wayland runtime files.
set -euo pipefail
# Package modes must not depend on the umask of whoever builds.
umask 022
project_root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)
version='1.0.0'
output=${1:-"$project_root/dist/ricebowl-wayland-core_${version}_all.deb"}
if [[ "$output" != /*.deb ]]; then
    echo "Output must be an absolute .deb path" >&2; exit 2
fi
if [[ -e "$output" || -L "$output" ]]; then
    echo "Refusing to overwrite existing package: $output" >&2; exit 1
fi
for binary in git dpkg-deb tar; do
    command -v "$binary" >/dev/null || { echo "$binary is required" >&2; exit 1; }
done
if ! git -C "$project_root" rev-parse --is-inside-work-tree >/dev/null 2>&1; then
    echo "Wayland core packaging requires a tracked Git checkout" >&2; exit 1
fi
if [[ -n ${SOURCE_DATE_EPOCH:-} ]]; then
    package_epoch=$SOURCE_DATE_EPOCH
else
    package_epoch=$(git -C "$project_root" log -1 --format=%ct HEAD)
fi
if [[ ! "$package_epoch" =~ ^[0-9]+$ ]]; then
    echo "Invalid SOURCE_DATE_EPOCH" >&2; exit 1
fi
export SOURCE_DATE_EPOCH="$package_epoch"
export LC_ALL=C
mkdir -p -- "$(dirname -- "$output")"
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
stage="$work/package"
snapshot="$work/source"
mkdir -p -- "$stage" "$snapshot"
# Build from the named Git commit, never from mutable checkout/index files.
# Otherwise BUILDINFO would claim HEAD even when an uncommitted source edit
# actually ended up in the package.
git -C "$project_root" archive -o "$work/source.tar" HEAD -- \
    packaging/wayland/core-control packaging/wayland/ricebowl-wayland-app \
    packaging/wayland/ricebowl-wayland-command \
    packaging/wayland/ricebowl-fingerprint-pam packaging/wayland/ricebowl-plymouth packaging/wayland/ricebowl-bluetooth-default \
    packaging/wayland/ricebowl-settings.desktop \
    packaging/wayland/ricebowl-clock.desktop \
    packaging/wayland/ricebowl-color-picker.desktop \
    packaging/wayland/ricebowl-font-viewer.desktop \
    packaging/wayland/ricebowl-welcome.desktop \
    packaging/wayland/ricebowl-clip.desktop \
    packaging/wayland/ricebowl-emoji.desktop \
    packaging/wayland/ricebowl-screenshot.desktop \
    launcher.py ricebowl assets/wallpapers assets/avatars assets/icons/RiceHub-Luna-Icons \
    assets/icons/RiceHub-Ten-Penguin \
    assets/icons/RiceBowl-Meridian-Icons assets/cursors/RiceBowl-Meridian-Cursors assets/cursors/RiceBowl-Win10-Cursors assets/cursors/RiceBowl-Luna-Cursors assets/sounds assets/plymouth \
    assets/fonts/phantom assets/icons/phantom assets/icons/RiceBowl-Phantom-Icons \
    assets/cursors/RiceBowl-Phantom-Cursors assets/status/phantom assets/themes/RiceBowl-Phantom \
    assets/status/meridian \
    assets/themes/RiceBowl-Luna assets/themes/RiceBowl-Meridian \
    assets/themes/RiceBowl-Meridian-Dark \
    assets/ricebowl-symbolic.svg assets/macrice-symbolic.svg \
    assets/ricehub-symbolic.svg examples/wayland
tar -xf "$work/source.tar" -C "$snapshot"
for relative in packaging/wayland/core-control \
    packaging/wayland/ricebowl-wayland-app \
    packaging/wayland/ricebowl-wayland-command; do
    if [[ ! -f "$snapshot/$relative" || -L "$snapshot/$relative" ]]; then
        echo "Committed package source is missing or a symlink: $relative" >&2
        exit 1
    fi
done
payload="$stage/usr/lib/ricebowl-wayland"
install -D -m 0644 "$snapshot/packaging/wayland/core-control" "$stage/DEBIAN/control"
source_commit=$(git -C "$project_root" rev-parse --verify HEAD)
if [[ ! "$source_commit" =~ ^[0-9a-f]{40}$ ]]; then
    echo "Invalid package source commit" >&2; exit 1
fi
printf 'X-RiceBowl-Source-Commit: %s\n' "$source_commit" >> "$stage/DEBIAN/control"
install -D -m 0755 "$snapshot/packaging/wayland/ricebowl-wayland-app" \
    "$stage/usr/bin/ricebowl-wayland-app"
install -D -m 0755 "$snapshot/packaging/wayland/ricebowl-wayland-command" \
    "$stage/usr/lib/ricebowl-wayland/bin/ricebowl"
install -D -m 0755 "$snapshot/packaging/wayland/ricebowl-fingerprint-pam" \
    "$stage/usr/lib/ricebowl-wayland/bin/ricebowl-fingerprint-pam"
install -D -m 0755 "$snapshot/packaging/wayland/ricebowl-plymouth" \
    "$stage/usr/lib/ricebowl-wayland/bin/ricebowl-plymouth"
install -D -m 0755 "$snapshot/packaging/wayland/ricebowl-bluetooth-default" \
    "$stage/usr/lib/ricebowl-wayland/bin/ricebowl-bluetooth-default"
install -D -m 0644 "$snapshot/packaging/wayland/ricebowl-settings.desktop" \
    "$stage/usr/share/applications/ricebowl-settings.desktop"
for desk in ricebowl-clock.desktop ricebowl-color-picker.desktop ricebowl-font-viewer.desktop ricebowl-welcome.desktop ricebowl-clip.desktop ricebowl-emoji.desktop ricebowl-screenshot.desktop; do
    install -D -m 0644 "$snapshot/packaging/wayland/$desk" \
        "$stage/usr/share/applications/$desk"
done
for font in Anton-Regular.ttf OFL.txt; do
    install -D -m 0644 "$snapshot/assets/fonts/phantom/$font" \
        "$stage/usr/share/fonts/truetype/ricebowl-phantom/$font"
done
for ico in ricebowl-settings ricebowl-clock ricebowl-color-picker ricebowl-font-viewer ricebowl-welcome ricebowl-screenshot ricebowl-clip ricebowl-emoji; do
    install -D -m 0644 "$snapshot/assets/icons/RiceBowl-Meridian-Icons/scalable/apps/${ico}.svg" \
        "$stage/usr/share/icons/hicolor/scalable/apps/${ico}.svg"
done

# Only committed files can enter the package; Python __file__ paths still
# point to a real tree so recipes, wallpapers and Creator work.
manifest="$work/tracked-files"
git -C "$project_root" ls-tree -r -z --name-only HEAD -- \
    launcher.py ricebowl assets/wallpapers assets/avatars assets/icons/RiceHub-Luna-Icons \
    assets/icons/RiceHub-Ten-Penguin \
    assets/icons/RiceBowl-Meridian-Icons assets/cursors/RiceBowl-Meridian-Cursors assets/cursors/RiceBowl-Win10-Cursors assets/cursors/RiceBowl-Luna-Cursors assets/sounds assets/plymouth \
    assets/fonts/phantom assets/icons/phantom assets/icons/RiceBowl-Phantom-Icons \
    assets/cursors/RiceBowl-Phantom-Cursors assets/status/phantom assets/themes/RiceBowl-Phantom \
    assets/status/meridian \
    assets/themes/RiceBowl-Luna assets/themes/RiceBowl-Meridian \
    assets/themes/RiceBowl-Meridian-Dark \
    assets/ricebowl-symbolic.svg assets/macrice-symbolic.svg \
    assets/ricehub-symbolic.svg examples/wayland > "$manifest"
count=0
while IFS= read -r -d '' relative; do
    source="$snapshot/$relative"
    # The generated XCursor theme names its aliases (arrow, hand, ...) as
    # symlinks to a sibling file. Package them as plain copies, and only
    # when the target is a regular file in the very same directory.
    if [[ -L "$source" && "$relative" == assets/cursors/*/cursors/* ]]; then
        link_target=$(readlink "$source")
        if [[ "$link_target" == */* || "$link_target" == .* || \
              ! -f "$(dirname "$source")/$link_target" || \
              -L "$(dirname "$source")/$link_target" ]]; then
            echo "Unsafe cursor alias: $relative -> $link_target" >&2
            exit 1
        fi
        source="$(dirname "$source")/$link_target"
    fi
    if [[ ! -f "$source" || -L "$source" ]]; then
        echo "Tracked application source is missing or a symlink: $relative" >&2
        exit 1
    fi
    case "$relative" in
        *.pyc|*.pyo|*/__pycache__/*)
            echo "Refusing tracked bytecode in core package: $relative" >&2
            exit 1 ;;
    esac
    mode=0644
    [[ -x "$source" ]] && mode=0755
    install -D -m "$mode" "$source" "$payload/$relative"
    count=$((count + 1))
done < "$manifest"
if (( count < 40 )) || [[ ! -f "$payload/ricebowl/de/session.py" ||
    ! -f "$payload/ricebowl/de/resources/labwc/rc.xml" ||
    ! -f "$payload/ricebowl/creator_gui.py" ||
    ! -f "$payload/examples/wayland/heritage-modern-v10.json" ||
    ! -f "$payload/launcher.py" ]]; then
    echo "Incomplete tracked Wayland application payload" >&2
    exit 1
fi
# Preview2 records package/source provenance inside the installed package.
# The former preview1 omitted this immutable file. Upgrade/downgrade QA
# checks both its addition and removal, not just dpkg's version string.
buildinfo="$stage/usr/lib/ricebowl-wayland/BUILDINFO"
install -d -m 0755 "$(dirname -- "$buildinfo")"
printf 'format=1\nversion=%s\nsource_commit=%s\nsource_date_epoch=%s\n' \
    "$version" "$source_commit" "$package_epoch" > "$buildinfo"
chmod 0644 "$buildinfo"

find "$stage" -exec touch -h -d "@$package_epoch" -- {} +
dpkg-deb --build --root-owner-group "$stage" "$output"
echo "Built $output from $count tracked runtime files (not installed)"
