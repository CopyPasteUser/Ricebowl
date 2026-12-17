# Shared part of the Windows 10 smoke tests; source it, do not run it.
# Starts a private headless labwc and the shell with three mock applications.
# Only processes started here are stopped; no host config is touched.
# The caller sets: name (file prefix), out (output directory), prefs_json.
root=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd -P)
native="$root/components/riceplate-wayland/target/release/riceplate-native"
clicker="$root/components/riceplate-wayland/target/release/examples/wayland_pointer_click"
test -x "$native" && test -x "$clicker" || { echo 'Build native RicePlate first' >&2; exit 1; }
for tool in labwc grim wlr-randr wtype; do
    command -v "$tool" >/dev/null || { echo "$tool is required" >&2; exit 1; }
done
mkdir -p "$out"
runtime=$(mktemp -d -t ricebowl-win10-XXXXXXXX)
chmod 0700 "$runtime"
compositor=; plate=
cleanup() {
    for pid in "$plate" "$compositor"; do
        if [ -n "$pid" ]; then kill "$pid" 2>/dev/null || :; wait "$pid" 2>/dev/null || :; fi
    done
    rm -r -- "$runtime"
}
trap cleanup EXIT
fail() {
    echo "$name: $1" >&2
    sed -n '1,60p' "$runtime/native.log" >&2 || :
    grim "$out/$name-failure.png" 2>/dev/null || :
    exit 1
}
mkdir -p "$runtime/config/ricebowl" "$runtime/data/applications" "$runtime/labwc" \
    "$runtime/mock-bin" "$runtime/home"
chmod 0700 "$runtime/config/ricebowl"
unset WAYLAND_DISPLAY DISPLAY LABWC_PID
# A caller inside a RiceBowl session must not lend its pipes and recipe.
for variable in $(env | sed -n 's/^\(RICEBOWL_[A-Z0-9_]*\)=.*/\1/p'); do unset "$variable"; done
export XDG_RUNTIME_DIR="$runtime" XDG_CONFIG_HOME="$runtime/config" HOME="$runtime/home"
export XDG_DATA_HOME="$runtime/data" XDG_DATA_DIRS="$runtime/data" LC_ALL=C.UTF-8 RICEBOWL_APPS_HERMETIC=1
export WLR_BACKENDS=headless WLR_HEADLESS_OUTPUTS=1 WLR_RENDERER=pixman
export RICEBOWL_DE_TRACE_MENU=1 RICEBOWL_DE_TRACE_WINDOWS=1 RICEBOWL_DE_TRACE_DND=1 USER=win10user
app() { # id name
    printf '[Desktop Entry]\nType=Application\nName=%s\nExec=true\nCategories=Utility;\n' "$2" \
        > "$runtime/data/applications/$1.desktop"
}
app alpha Alpha
app beta Beta
app gamma Gamma
prefs="$runtime/config/ricebowl/win10_prefs.json"
printf '%s\n' "$prefs_json" > "$prefs"
printf '#!/bin/sh\nprintf "gio %%s\\n" "$*" >> "$XDG_RUNTIME_DIR/calls"\n' > "$runtime/mock-bin/gio"
chmod 0700 "$runtime/mock-bin/gio"
# Fixed devices: the smoke never reads or changes the real sound, network,
# Bluetooth or backlight. Writes land in small state files.
mkdir -p "$runtime/state" "$runtime/backlight/panel"
printf '0.65' > "$runtime/state/volume"
printf 'enabled\n' > "$runtime/state/wifi"
printf "${BLUETOOTH:-false}" > "$runtime/state/bluetooth"
printf '1000\n' > "$runtime/backlight/panel/max_brightness"
printf '600\n' > "$runtime/backlight/panel/brightness"
: > "$runtime/state/muted"
cat > "$runtime/mock-bin/wpctl" <<'SH'
#!/bin/sh
state=$XDG_RUNTIME_DIR/state
case "$1" in
    get-volume) printf 'Volume: %s%s\n' "$(cat "$state/volume")" "$(cat "$state/muted")" ;;
    set-mute)
        if [ -s "$state/muted" ]; then : > "$state/muted"; else printf ' [MUTED]' > "$state/muted"; fi ;;
    set-volume)
        for value in "$@"; do case "$value" in [0-9]*%) percent=${value%\%} ;; esac; done
        awk -v p="$percent" 'BEGIN { printf "%.2f", p / 100 }' > "$state/volume" ;;
    status) printf '%s\n' 'Audio' ' ├─ Sinks:' \
        ' │  *   42. Built-in Speakers                   [vol: 0.65]' \
        ' │      43. Headphones                          [vol: 0.50]' ' │' ' └─ Sources:' ;;
    *) exit 64 ;;
esac
SH
cat > "$runtime/mock-bin/pactl" <<'SH'
#!/bin/sh
exit 64
SH
cat > "$runtime/mock-bin/nmcli" <<'SH'
#!/bin/sh
wifi=$XDG_RUNTIME_DIR/state/wifi
case "$*" in
    *"STATE general") if grep -q enabled "$wifi"; then echo connected; else echo disconnected; fi ;;
    *"radio wifi off") echo disabled > "$wifi" ;;
    *"radio wifi on") echo enabled > "$wifi" ;;
    *"radio wifi") cat "$wifi" ;;
    *"dev wifi list"*) printf '%s\n' '*:Example Home:82:WPA2' ' :Example Cafe:54:' ' :Example Office:31:WPA2' ;;
    *"connection show") printf 'Example Home:802-11-wireless\n' ;;
    *) exit 1 ;;
esac
SH
cat > "$runtime/mock-bin/busctl" <<'SH'
#!/bin/sh
power=$XDG_RUNTIME_DIR/state/bluetooth
case "$*" in
    *GetManagedObjects)
        [ "$(cat "$power")" != none ] || exit 1
        printf '{"type":"x","data":[{"/org/bluez/hci0":{"org.bluez.Adapter1":{"Powered":{"type":"b","data":%s}}}}]}\n' "$(cat "$power")" ;;
    *"Powered b true") printf true > "$power" ;;
    *"Powered b false") printf false > "$power" ;;
    *) exit 1 ;;
esac
SH
cat > "$runtime/mock-bin/brightnessctl" <<'SH'
#!/bin/sh
for value in "$@"; do case "$value" in [0-9]*%) percent=${value%\%} ;; esac; done
echo $((percent * 10)) > "$XDG_RUNTIME_DIR/backlight/panel/brightness"
SH
cat > "$runtime/mock-bin/bluetoothctl" <<'SH'
#!/bin/sh
exit 1
SH
chmod 0700 "$runtime/mock-bin/"*
export RICEBOWL_BACKLIGHT_DIR="$runtime/backlight"
export PATH="$runtime/mock-bin:$PATH"
: > "$runtime/calls"
install -m 0600 "$root/examples/wayland/${recipe_file:-win10.json}" "$runtime/win10.json"
if command -v prepare >/dev/null; then prepare; fi

labwc --config-dir "$runtime/labwc" >"$runtime/labwc.log" 2>&1 &
compositor=$!
count=0
while [ ! -S "$runtime/wayland-0" ]; do
    count=$((count + 1)); [ "$count" -lt 40 ] || { cat "$runtime/labwc.log" >&2; exit 1; }
    sleep 0.25
done
export WAYLAND_DISPLAY=wayland-0
output=$(wlr-randr | sed -n '1s/[[:space:]].*//p')
# HIDPI=1 shows the same 1280x800 layout at 150 percent.
if [ "${HIDPI:-0}" = 1 ]; then mode="1920x1200@60Hz --scale 1.5"; else mode="1280x800@60Hz --scale 1"; fi
wlr-randr --output "$output" --custom-mode $mode
"$native" --recipe "$runtime/win10.json" >"$runtime/native.log" 2>&1 &
plate=$!
sleep 4
kill -0 "$plate" 2>/dev/null || fail 'RicePlate exited'

click() { "$clicker" "$@" 1280 800 >/dev/null; sleep 0.8; }
# The checks count logical pixels; at 150 percent the true picture is kept too.
shot() {
    grim -s 1 "$out/$name-$1.png"
    [ "${HIDPI:-0}" != 1 ] || grim "$out/$name-$1-150.png"
}
