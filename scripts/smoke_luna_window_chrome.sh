#!/bin/sh
# CI only: real headless labwc must draw RiceBowl's private XP Luna window
# chrome for the nested, full-login and live-switch start paths (LX1).
# Uses the first `labwc` on PATH; prefix /opt/labwc-sg5 to test the 0.7.2 pin.
# Optional $1: artifact directory (default dist/riceplate-native-preview).
set -eu

source_root=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd -P)
artifact=${1:-"$source_root/dist/riceplate-native-preview"}
native_dir="$source_root/components/riceplate-wayland/target/release"
test -x "$native_dir/riceplate-native" || { echo 'Build riceplate-native first' >&2; exit 1; }
PATH="$native_dir:$PATH"
export PATH
for executable in labwc foot grim swaybg wlr-randr wtype dbus-run-session riceplate-native; do
    command -v "$executable" >/dev/null || { echo "Missing test dependency: $executable" >&2; exit 1; }
done
runtime=$(mktemp -d)
chmod 0700 "$runtime"
trap 'rm -rf -- "$runtime"' EXIT
mkdir -p "$artifact"
# A brand-new private bus without the xdg-desktop-portal family (this smoke
# does not test portals; see smoke_wayland_session.sh RICEBOWL_SMOKE_NO_PORTALS).
mkdir -p "$runtime/bus/services"
for service in org.a11y.Bus ca.desrt.dconf; do
    if [ -r "/usr/share/dbus-1/services/$service.service" ]; then
        ln -s "/usr/share/dbus-1/services/$service.service" "$runtime/bus/services/$service.service"
    fi
done
cat >"$runtime/bus/session.conf" <<EOF_BUS
<!DOCTYPE busconfig PUBLIC "-//freedesktop//DTD D-Bus Bus Configuration 1.0//EN"
 "http://www.freedesktop.org/standards/dbus/1.0/busconfig.dtd">
<busconfig>
  <type>session</type>
  <keep_umask/>
  <listen>unix:tmpdir=/tmp</listen>
  <auth>EXTERNAL</auth>
  <servicedir>$runtime/bus/services</servicedir>
  <policy context="default">
    <allow send_destination="*" eavesdrop="true"/>
    <allow eavesdrop="true"/>
    <allow own="*"/>
  </policy>
</busconfig>
EOF_BUS
dbus-run-session --config-file="$runtime/bus/session.conf" -- \
    /usr/bin/python3 "$source_root/scripts/smoke_luna_window_chrome.py" "$runtime/phases" "$artifact"
