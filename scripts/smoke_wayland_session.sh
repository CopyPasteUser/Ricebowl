#!/bin/sh
# Linux CI: launch real labwc 0.7+ headless and require a responsive Wayland
# socket plus a live native panel. Runs only inside an isolated D-Bus session.
set -eu

project_root=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd -P)
recipe=${1:-}
runtime=$(mktemp -d)
chmod 0700 "$runtime"
cleanup_runtime() {
    # xdg-document-portal may asynchronously mount a FUSE doc directory in
    # this CI-only runtime. Unmount our own mountpoint before removing it.
    if command -v mountpoint >/dev/null 2>&1 && mountpoint -q "$runtime/doc"; then
        if command -v fusermount3 >/dev/null 2>&1; then
            fusermount3 -uz "$runtime/doc" 2>/dev/null || :
        elif command -v fusermount >/dev/null 2>&1; then
            fusermount -uz "$runtime/doc" 2>/dev/null || :
        fi
    fi
    # A still-busy desktop-portal mount is outside the tested compositor's
    # lifecycle; warn rather than turning a successful boot test into a fail.
    if ! rm -r -- "$runtime" 2>/dev/null; then
        echo "CI note: document portal left a busy runtime mount for runner cleanup" >&2
    fi
}
trap cleanup_runtime EXIT
export XDG_RUNTIME_DIR="$runtime"
export WLR_BACKENDS=headless
case "${RICEBOWL_SMOKE_OUTPUTS:-1}" in
    1|2) export WLR_HEADLESS_OUTPUTS="${RICEBOWL_SMOKE_OUTPUTS:-1}" ;;
    *) echo "Test output count must be 1 or 2" >&2; exit 2 ;;
esac
export WLR_RENDERER=pixman
export XDG_SESSION_TYPE=wayland

# Opt-in (set by smoke_real_mako_111.sh): a private session bus whose
# activation directory holds only the AT-SPI launcher and dconf, never the
# xdg-desktop-portal family. These smokes do not test portals (see
# smoke_wayland_portals.sh); Waybar/GTK would otherwise auto-activate
# xdg-desktop-portal -> xdg-document-portal (FUSE mount) -> wlr portal
# (PipeWire), which fails noisily wherever FUSE/PipeWire are absent and is a
# needless extra daemon set. The bus is still a brand-new private one.
bus_config=
if [ "${RICEBOWL_SMOKE_NO_PORTALS:-0}" = 1 ]; then
    mkdir -p "$runtime/bus/services"
    for service in org.a11y.Bus ca.desrt.dconf; do
        if [ -r "/usr/share/dbus-1/services/$service.service" ]; then
            ln -s "/usr/share/dbus-1/services/$service.service" \
                "$runtime/bus/services/$service.service"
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
  <limit name="max_message_size">1000000000</limit>
  <limit name="service_start_timeout">120000</limit>
  <limit name="auth_timeout">240000</limit>
</busconfig>
EOF_BUS
    bus_config="--config-file=$runtime/bus/session.conf"
fi

dbus-run-session ${bus_config:+"$bus_config"} -- sh -eu -c '
    # This marker is set *inside* a brand-new dbus-run-session, not copied
    # from the test runner or an existing XFCE login session.
    RICEBOWL_DE_PRIVATE_BUS=1
    export RICEBOWL_DE_PRIVATE_BUS
    project_root=$1
    runtime=$2
    recipe=$3
    if [ -n "$recipe" ]; then
        set -- --recipe "$recipe"
    else
        set --
    fi
    /usr/bin/python3 "$project_root/launcher.py" de start --nested "$@" >"$runtime/labwc.log" 2>&1 &
    compositor=$!
    trap "kill $compositor 2>/dev/null || :; wait $compositor 2>/dev/null || :" EXIT
    ready=0
    count=0
    while [ "$count" -lt 80 ]; do
        if ! kill -0 "$compositor" 2>/dev/null; then
            echo "labwc exited before its Wayland socket was ready" >&2
            sed -n "1,100p" "$runtime/labwc.log" >&2
            exit 1
        fi
        if [ -S "$runtime/wayland-0" ]; then
            ready=1
            break
        fi
        count=$((count + 1))
        sleep 0.25
    done
    if [ "$ready" -ne 1 ]; then
        echo "No Wayland socket after 20 seconds" >&2
        sed -n "1,100p" "$runtime/labwc.log" >&2
        exit 1
    fi
    export WAYLAND_DISPLAY=wayland-0
    if ! timeout 8s wayland-info >/dev/null 2>"$runtime/info.log"; then
        echo "Wayland compositor did not answer protocol discovery" >&2
        sed -n "1,100p" "$runtime/info.log" >&2
        sed -n "1,100p" "$runtime/labwc.log" >&2
        exit 1
    fi
    if [ "${RICEBOWL_SMOKE_RICEPOP:-0}" = 1 ]; then
        # This test driver is a sibling of the nested shell (not its child):
        # it shares the disposable compositor socket and private D-Bus but
        # cannot inherit the shell supervisor environment. Pass the exact
        # CI-owned markers *only* to this notification smoke process.
        RICEBOWL_DE_NESTED=1 XDG_SESSION_DESKTOP=ricebowl \
            /usr/bin/python3 "$project_root/scripts/smoke_wayland_ricepop.py"
    fi
    if [ "${RICEBOWL_SMOKE_LIVE:-0}" = 1 ]; then
        # Real Mako 1.11 only: direct Notify/replace-ID via the private bus,
        # with an actual mapped GTK inbox and external AT-SPI consumer.
        RICEBOWL_DE_NESTED=1 XDG_SESSION_DESKTOP=ricebowl \
            /usr/bin/python3 "$project_root/scripts/smoke_ricepop_live_updates.py"
    fi
    if [ "${RICEBOWL_SMOKE_RECOVERY:-0}" = 1 ]; then
        # Only a source-locked Mako 1.11 CI run may deliberately crash a
        # verified private notification host. This smoke launches its own
        # real GTK RiceSpice inbox, never the logged-in XFCE session bus.
        RICEBOWL_DE_NESTED=1 XDG_SESSION_DESKTOP=ricebowl \
            /usr/bin/python3 "$project_root/scripts/smoke_ricepop_recovery.py"
    fi
    # The nested session must not import or override the parent activation
    # environment. A native panel still needs to start successfully.
    ready=0
    count=0
    while [ "$count" -lt 40 ]; do
        if pgrep -u "$(id -u)" -x waybar >/dev/null 2>&1; then
            ready=1
            break
        fi
        count=$((count + 1))
        sleep 0.25
    done
    if [ "$ready" -ne 1 ]; then
        echo "Waybar did not start in the labwc preview session" >&2
        sed -n "1,100p" "$runtime/labwc.log" >&2
        exit 1
    fi
    # Exercise the actual supervisor socket, labwc menu reconfigure and both
    # shell processes. Nested preview must not persist the next-login choice.
    if [ "${WLR_HEADLESS_OUTPUTS:-1}" -eq 1 ]; then
        count=0
        while [ ! -S "$runtime/ricebowl-live-wayland-0.sock" ] && [ "$count" -lt 40 ]; do
            count=$((count + 1))
            sleep 0.25
        done
        if [ ! -S "$runtime/ricebowl-live-wayland-0.sock" ]; then
            echo "Live RiceBowl supervisor socket missing" >&2
            sed -n "1,100p" "$runtime/labwc.log" >&2
            exit 1
        fi
        current=${recipe:-classic}
        target=chrome
        [ "$current" = chrome ] && target=classic
        digest=$(PYTHONPATH="$project_root" /usr/bin/python3 -c "from ricebowl.de.staging import _hash; print(_hash(\"$target\"))")
        /usr/bin/python3 "$project_root/launcher.py" de creator-live-apply \
            --recipe "$target" --expect-sha256 "$digest" --expect-active "$current" \
            --json >"$runtime/live-apply.json"
        /usr/bin/python3 -c "import json,sys; x=json.load(open(sys.argv[1])); assert x[\"ok\"] and x[\"active\"]==sys.argv[2] and not x[\"next_login_persisted\"]" \
            "$runtime/live-apply.json" "$target"
        if /usr/bin/python3 "$project_root/launcher.py" de creator-live-apply \
                --recipe "$current" --expect-sha256 "$(printf %064d 0)" \
                >"$runtime/bad-hash.log" 2>&1; then
            echo "Unreviewed recipe was incorrectly accepted" >&2
            exit 1
        fi
        /usr/bin/python3 "$project_root/launcher.py" de creator-live-restore \
            --expect-active "$target" --json >"$runtime/live-restore.json"
        /usr/bin/python3 -c "import json,sys; x=json.load(open(sys.argv[1])); assert x[\"ok\"] and x[\"active\"]==sys.argv[2]" \
            "$runtime/live-restore.json" "$current"
        echo "Live Rice apply/reject/restore worked in isolated labwc"
    fi
    # A live Waybar PID does not mean the layer surface has rendered yet.
    # Retry *real pixel validation* for at most four seconds per output;
    # never accept a missing panel merely because the process exists.
    wait_for_panel_pixels() {
        output=$1
        capture=$2
        attempt=0
        while [ "$attempt" -lt 16 ]; do
            if grim -o "$output" "$capture" \
                    && /usr/bin/python3 "$project_root/scripts/check_wayland_panel_outputs.py" \
                        "$capture" >/dev/null 2>&1; then
                return 0
            fi
            attempt=$((attempt + 1))
            sleep 0.25
        done
        /usr/bin/python3 "$project_root/scripts/check_wayland_panel_outputs.py" "$capture"
    }
    if [ "${WLR_HEADLESS_OUTPUTS:-1}" -eq 2 ]; then
        # The supported Waybar fallback must provide a real, usable taskbar
        # on both monitors, including after a compositor output is unplugged
        # and reattached. The opt-in Rust preview is not certified by this.
        set -- $(wlr-randr | sed -n "/^[A-Za-z0-9_.-][A-Za-z0-9_.-]*[[:space:]]/s/[[:space:]].*//p")
        if [ "$#" -ne 2 ]; then
            echo "Expected two distinct headless Wayland outputs, got $#" >&2
            exit 1
        fi
        first=$1
        second=$2
        wait_for_panel_pixels "$first" "$runtime/first.png"
        wait_for_panel_pixels "$second" "$runtime/second.png"
        /usr/bin/python3 "$project_root/scripts/check_wayland_panel_outputs.py" \
            "$runtime/first.png" "$runtime/second.png"
        wlr-randr --output "$second" --off
        wait_for_panel_pixels "$first" "$runtime/first-after-off.png"
        /usr/bin/python3 "$project_root/scripts/check_wayland_panel_outputs.py" \
            "$runtime/first-after-off.png"
        wlr-randr --output "$second" --on
        wait_for_panel_pixels "$second" "$runtime/second-restored.png"
        /usr/bin/python3 "$project_root/scripts/check_wayland_panel_outputs.py" \
            "$runtime/second-restored.png"
        echo "Waybar fallback stayed visible across two outputs and one hotplug cycle"
    fi
    # After a live switch the first unexpected exit must restore the previous
    # rice once. An additional crash may rescue the current verified recipe
    # with Waybar *once*, then the next exit must terminate the compositor.
    # Multi-output smoke does not live-switch; its first crash starts rescue.
    pkill -TERM -u "$(id -u)" -x waybar
    if [ "${WLR_HEADLESS_OUTPUTS:-1}" -eq 1 ]; then
        recovered=0
        count=0
        while [ "$count" -lt 20 ]; do
            if /usr/bin/python3 "$project_root/launcher.py" de creator-live-status --json 2>/dev/null | \
                    /usr/bin/python3 -c "import json,sys; x=json.load(sys.stdin); assert x[\"active\"]==sys.argv[1]" "$target" 2>/dev/null; then
                recovered=1
                break
            fi
            count=$((count + 1))
            sleep 0.25
        done
        if [ "$recovered" -ne 1 ]; then
            echo "Live panel crash was not automatically restored" >&2
            exit 1
        fi
        echo "Live panel crash automatically restored the previous rice"
        pkill -TERM -u "$(id -u)" -x waybar
    fi
    rescued=0
    count=0
    while [ "$count" -lt 20 ]; do
        if /usr/bin/python3 "$project_root/launcher.py" de creator-live-status --json 2>/dev/null | \
                /usr/bin/python3 -c "import json,sys; x=json.load(sys.stdin); assert x[\"panel\"]==\"waybar-fallback\"" 2>/dev/null; then
            rescued=1
            break
        fi
        count=$((count + 1))
        sleep 0.25
    done
    if [ "$rescued" -ne 1 ]; then
        echo "Live panel crash did not start one bounded Waybar rescue" >&2
        exit 1
    fi
    echo "Live panel crash recovered once with Waybar"
    pkill -TERM -u "$(id -u)" -x waybar
    count=0
    while [ "$count" -lt 40 ]; do
        if ! kill -0 "$compositor" 2>/dev/null; then
            echo "labwc and Waybar started, then exited cleanly together"
            exit 0
        fi
        # A terminated child remains visible to kill -0 until the EXIT trap
        # reaps it. A zombie here also proves that labwc has shut down.
        state=$(ps -o stat= -p "$compositor" 2>/dev/null || :)
        case "$state" in
            *Z*) echo "labwc and Waybar started, then exited cleanly together"; exit 0 ;;
        esac
        count=$((count + 1))
        sleep 0.25
    done
    echo "labwc stayed alive after the panel exited" >&2
    sed -n "1,100p" "$runtime/labwc.log" >&2
    exit 1
' sh "$project_root" "$runtime" "$recipe"
