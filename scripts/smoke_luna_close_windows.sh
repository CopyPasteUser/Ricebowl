#!/bin/sh
# P0-4: real labwc + real RicePlate gate for "close windows before Log Off".
# A GTK3 test app (scripts/luna_unsaved_app.py) refuses to close while it has
# "unsaved" work and shows its own save prompt, like a real editor. Log Off
# (`ricebowl de power --action log-off`, labwc --exit is a recording mock) must:
#   0. finish at once for a window that closes when asked (no dialog);
#   A. block on the unsaved app, show "Waiting for: <app>", and abort on Cancel
#      (the app is still running, labwc --exit never called);
#   C. continue by itself when the owner saves and closes the app meanwhile,
#      without SIGTERM (the app exits through its normal path);
#   B. SIGTERM the app and proceed only after End Now.
# Isolated temp HOME/runtime; only processes started here are stopped.
set -eu
root=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd -P)
target="${RICEBOWL_TARGET_DIR:-$root/components/riceplate-wayland/target}"
native="$target/release/riceplate-native"
clicker="$target/release/examples/wayland_pointer_click"
test -x "$native" && test -x "$clicker" || { echo 'Build native RicePlate first' >&2; exit 1; }
labwc_bin=$(command -v labwc) || { echo 'labwc is required' >&2; exit 1; }
for tool in grim wlr-randr; do
    command -v "$tool" >/dev/null || { echo "$tool is required" >&2; exit 1; }
done
/usr/bin/python3 -c 'import gi; gi.require_version("Gtk", "3.0"); from gi.repository import Gtk' \
    || { echo 'python3-gi (GTK3) is required' >&2; exit 1; }
runtime=$(mktemp -d -t ricebowl-close-XXXXXXXX)
chmod 0700 "$runtime"
mkdir -m 0700 "$runtime/config" "$runtime/labwc-config" "$runtime/mock-bin" "$runtime/home"
export XDG_RUNTIME_DIR="$runtime" XDG_CONFIG_HOME="$runtime/config" HOME="$runtime/home"
export WLR_BACKENDS=headless WLR_HEADLESS_OUTPUTS=1 WLR_RENDERER=pixman
export PYTHONPATH="$root" RICEBOWL_DE_TRACE_MENU=1 GDK_BACKEND=wayland
export UNSAVED_LOG="$runtime/app.log"
unset RICEBOWL_DE_NESTED RICEBOWL_DE_SESSION_CONFIG
cat > "$runtime/mock-bin/ricebowl" <<'SH'
#!/bin/sh
exec /usr/bin/python3 -m macrice "$@"
SH
cat > "$runtime/mock-bin/labwc" <<'SH'
#!/bin/sh
printf "labwc %s\n" "$*" >> "$XDG_RUNTIME_DIR/calls"
SH
chmod 0700 "$runtime/mock-bin/"*
export PATH="$runtime/mock-bin:$target/release:$PATH"
cp "$root/examples/wayland/xp-luna-columns.json" "$runtime/luna.json"
chmod 0600 "$runtime/luna.json"
artifact="$root/dist/riceplate-native-preview"
mkdir -p "$artifact"
: > "$runtime/calls"; : > "$runtime/app.log"; : > "$runtime/native.log"

compositor=; plate=; app=; helper=
cleanup() {
    for pid in "$helper" "$app" "$plate" "$compositor"; do
        if [ -n "$pid" ]; then kill "$pid" 2>/dev/null || :; fi
    done
    for pid in "$helper" "$app" "$plate" "$compositor"; do
        if [ -n "$pid" ]; then wait "$pid" 2>/dev/null || :; fi
    done
    rm -r -- "$runtime"
}
trap cleanup EXIT
fail() {
    echo "$1" >&2
    cp "$runtime/native.log" "$artifact/xp-luna-close-windows-failure.log" 2>/dev/null || :
    cp "$runtime/app.log" "$artifact/xp-luna-close-windows-app.log" 2>/dev/null || :
    WAYLAND_DISPLAY=wayland-0 grim "$artifact/xp-luna-close-windows-failure.png" 2>/dev/null || :
    exit 1
}
wait_for() { # file pattern message [tenths]
    count=0; limit=${4:-150}
    while ! grep -q -- "$2" "$1" 2>/dev/null && [ "$count" -lt "$limit" ]; do
        count=$((count + 1)); sleep 0.1
    done
    grep -q -- "$2" "$1" || fail "$3"
}
nth() { grep -c -- "$2" "$1" 2>/dev/null || :; }

"$labwc_bin" --config-dir "$runtime/labwc-config" >"$runtime/labwc.log" 2>&1 &
compositor=$!
count=0
while [ "$count" -lt 40 ] && [ ! -S "$runtime/wayland-0" ]; do
    kill -0 "$compositor" 2>/dev/null || { sed -n 1,60p "$runtime/labwc.log" >&2; exit 1; }
    sleep 0.25; count=$((count + 1))
done
test -S "$runtime/wayland-0" || { echo "No labwc socket" >&2; exit 1; }
export WAYLAND_DISPLAY=wayland-0 LABWC_PID=$compositor
output=$(wlr-randr | sed -n "1s/[[:space:]].*//p")
wlr-randr --output "$output" --custom-mode 1024x768@60Hz --scale 1
"$labwc_bin" --version | sed -n 1p > "$runtime/labwc-version"

"$native" --recipe "$runtime/luna.json" >>"$runtime/native.log" 2>&1 &
plate=$!
count=0
until [ -S "$runtime/riceplate-luna-desktop.sock" ]; do
    kill -0 "$plate" 2>/dev/null || fail "RicePlate exited before binding IPC"
    count=$((count + 1)); [ "$count" -lt 50 ] || fail "Luna IPC never started"
    sleep 0.2
done
sleep 1.5

start_app() { # unsaved|clean
    : > "$runtime/app.log"
    /usr/bin/python3 "$root/scripts/luna_unsaved_app.py" "$1" >"$runtime/app.out" 2>&1 &
    app=$!
    wait_for "$runtime/app.log" "mapped" "test app never mapped (see app.out)" 100
    # RicePlate learns of the window through foreign-toplevel; let it settle.
    sleep 1
}
log_off() {
    : > "$runtime/helper.out"
    ricebowl de power --action log-off >"$runtime/helper.out" 2>&1 &
    helper=$!
}
helper_done() { # message ; waits for the helper to exit and reaps it
    count=0
    while kill -0 "$helper" 2>/dev/null && [ "$count" -lt 150 ]; do
        count=$((count + 1)); sleep 0.1
    done
    ! kill -0 "$helper" 2>/dev/null || fail "$1 ($(cat "$runtime/helper.out"))"
    status=0; wait "$helper" || status=$?
    helper=
}
click() { # screen x y
    "$clicker" --move-only "$1" "$2" 1024 768 >/dev/null; sleep 0.4
    "$clicker" "$1" "$2" 1024 768 >/dev/null
}
dialogs() { nth "$runtime/native.log" "Luna dialog opened CloseApps"; }
# The waiting dialog sits at (288,12); Cancel and End Now are on its bottom row.
cancel_click() { click 673 215; }
endnow_click() { click 585 215; }

# --- 0. a window that closes when asked: no dialog, no signal ---------------
start_app clean
log_off
helper_done "log off did not finish for a window that closes when asked"
test "$status" = 0 || fail "log off with a clean window failed ($status): $(cat "$runtime/helper.out")"
grep -q "^labwc --exit" "$runtime/calls" || fail "clean window: log off did not proceed"
test "$(dialogs)" = 0 || fail "clean window must not show the waiting dialog"
grep -q "exited-clean" "$runtime/app.log" || fail "clean window did not exit through its normal path"
app=
: > "$runtime/calls"

# --- A. unsaved app blocks log off; Cancel aborts it -------------------------
start_app unsaved
log_off
wait_for "$runtime/app.log" "prompt-shown" "the app never showed its own save prompt"
wait_for "$runtime/native.log" "Luna dialog opened CloseApps" "waiting dialog never appeared" 200
sleep 0.8
grim "$artifact/xp-luna-close-windows.png"
kill -0 "$helper" 2>/dev/null || fail "log off did not wait for the unsaved app"
test ! -s "$runtime/calls" || fail "log off proceeded while a program was still open"
kill -0 "$app" 2>/dev/null || fail "app was ended before the owner chose End Now"
cancel_click
helper_done "Cancel did not end the log off request"
test "$status" = 0 || fail "cancelled log off exited $status"
grep -q '"cancelled"' "$runtime/helper.out" || fail "cancel was not reported: $(cat "$runtime/helper.out")"
test ! -s "$runtime/calls" || fail "Cancel still logged off"
kill -0 "$app" 2>/dev/null || fail "Cancel killed the app (unsaved work lost)"
grep -q "close-windows finished Cancelled" "$runtime/native.log" || fail "panel did not record Cancel"
kill "$app" 2>/dev/null || :; wait "$app" 2>/dev/null || :; app=
sleep 0.5

# --- C. owner saves and closes meanwhile: proceeds without any signal --------
start_app unsaved
before=$(dialogs)
log_off
wait_for "$runtime/app.log" "prompt-shown" "the app never showed its own save prompt"
count=0
while [ "$(dialogs)" -le "$before" ] && [ "$count" -lt 200 ]; do count=$((count + 1)); sleep 0.1; done
test "$(dialogs)" -gt "$before" || fail "waiting dialog never appeared (C)"
kill -USR1 "$app"
helper_done "log off did not continue after the app saved and closed"
test "$status" = 0 || fail "log off after save failed ($status): $(cat "$runtime/helper.out")"
grep -q "^labwc --exit" "$runtime/calls" || fail "save and close: log off did not proceed"
grep -q "exited-clean" "$runtime/app.log" || fail "app did not leave through its own save path"
grep -q "close-windows finished Closed" "$runtime/native.log" || fail "panel did not record Closed"
app=
: > "$runtime/calls"
sleep 0.5

# --- B. End Now: only then SIGTERM, and the log off proceeds -----------------
start_app unsaved
before=$(dialogs)
log_off
wait_for "$runtime/app.log" "prompt-shown" "the app never showed its own save prompt"
count=0
while [ "$(dialogs)" -le "$before" ] && [ "$count" -lt 200 ]; do count=$((count + 1)); sleep 0.1; done
test "$(dialogs)" -gt "$before" || fail "waiting dialog never appeared (B)"
sleep 0.8
kill -0 "$app" 2>/dev/null || fail "app died before End Now"
test ! -s "$runtime/calls" || fail "log off proceeded before End Now"
endnow_click
helper_done "End Now did not let the log off proceed"
test "$status" = 0 || fail "log off after End Now failed ($status): $(cat "$runtime/helper.out")"
grep -q "^labwc --exit" "$runtime/calls" || fail "End Now: log off did not proceed"
count=0
while kill -0 "$app" 2>/dev/null && [ "$count" -lt 50 ]; do count=$((count + 1)); sleep 0.1; done
if kill -0 "$app" 2>/dev/null; then fail "End Now did not end the app"; fi
wait "$app" 2>/dev/null || :
! grep -q "exited-clean" "$runtime/app.log" || fail "app exited through its save path, not SIGTERM"
grep -q "close-windows finished EndNow" "$runtime/native.log" || fail "panel did not record End Now"
app=
kill -0 "$plate" || fail "RicePlate exited during the close-windows smoke"
echo "P0-4 close windows on $(cat "$runtime/labwc-version"): clean/cancel/save/end-now OK"
