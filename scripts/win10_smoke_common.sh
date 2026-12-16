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
unset WAYLAND_DISPLAY DISPLAY LABWC_PID
# A caller inside a RiceBowl session must not lend its pipes and recipe.
for variable in $(env | sed -n 's/^\(RICEBOWL_[A-Z0-9_]*\)=.*/\1/p'); do unset "$variable"; done
export XDG_RUNTIME_DIR="$runtime" XDG_CONFIG_HOME="$runtime/config" HOME="$runtime/home"
export XDG_DATA_HOME="$runtime/data" XDG_DATA_DIRS="$runtime/data" LC_ALL=C.UTF-8
export WLR_BACKENDS=headless WLR_HEADLESS_OUTPUTS=1 WLR_RENDERER=pixman
export RICEBOWL_DE_TRACE_MENU=1 RICEBOWL_DE_TRACE_WINDOWS=1 USER=win10user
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
export PATH="$runtime/mock-bin:$PATH"
: > "$runtime/calls"
install -m 0600 "$root/examples/wayland/win10.json" "$runtime/win10.json"

labwc --config-dir "$runtime/labwc" >"$runtime/labwc.log" 2>&1 &
compositor=$!
count=0
while [ ! -S "$runtime/wayland-0" ]; do
    count=$((count + 1)); [ "$count" -lt 40 ] || { cat "$runtime/labwc.log" >&2; exit 1; }
    sleep 0.25
done
export WAYLAND_DISPLAY=wayland-0
output=$(wlr-randr | sed -n '1s/[[:space:]].*//p')
wlr-randr --output "$output" --custom-mode 1280x800@60Hz --scale 1
"$native" --recipe "$runtime/win10.json" >"$runtime/native.log" 2>&1 &
plate=$!
sleep 4
kill -0 "$plate" 2>/dev/null || fail 'RicePlate exited'

click() { "$clicker" "$@" 1280 800 >/dev/null; sleep 0.8; }
shot() { grim "$out/$name-$1.png"; }
