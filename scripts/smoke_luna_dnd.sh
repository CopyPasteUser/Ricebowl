#!/bin/sh
# Drag and drop from ANOTHER Wayland client onto the native XP Luna desktop, on
# a real, disposable, headless labwc with the real riceplate-native, a real
# drag source (examples/wayland_dnd_source: a separate xdg_toplevel client that
# calls wl_data_device.start_drag with the compositor's press serial) and the
# wlr virtual pointer (wayland_pointer_click --drag-to) as the only input:
#  * text/uri-list dropped on the empty desktop is received through the
#    compositor (enter, motion, drop, payload) and the file is COPIED into the
#    Desktop folder by gio, the source file stays;
#  * a second drop of the same name never overwrites ("name (2).ext");
#  * a symlink, a traversal URI, a remote-host URI and a MIME type other than
#    text/uri-list are refused: nothing is created and the failure is reported
#    on the existing desktop notice path;
#  * a move action negotiated by the source moves the file.
# Disposable HOME/XDG/runtime; only processes started here are stopped; every
# phase is bounded by timeout. Usage: smoke_luna_dnd.sh [OUTDIR]
set -eu
root=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd -P)
target="$root/components/riceplate-wayland/target/release"
native="$target/riceplate-native"
clicker="$target/examples/wayland_pointer_click"
source_bin="$target/examples/wayland_dnd_source"
test -x "$native" && test -x "$clicker" && test -x "$source_bin" || {
    echo 'Build native RicePlate and its examples first' >&2
    exit 1
}
labwc_bin=$(command -v labwc) || { echo 'labwc is required' >&2; exit 1; }
for tool in wlr-randr wtype gio timeout; do
    command -v "$tool" >/dev/null || { echo "$tool is required" >&2; exit 1; }
done
out=${1:-"$root/dist/riceplate-native-preview"}
mkdir -p "$out"
runtime=$(mktemp -d -t ricebowl-luna-dnd-XXXXXXXX)
chmod 0700 "$runtime"
mkdir -m 0700 "$runtime/config" "$runtime/home" "$runtime/home/Desktop" "$runtime/home/src"
printf 'XDG_DESKTOP_DIR="%s/home/Desktop"\n' "$runtime" > "$runtime/config/user-dirs.dirs"
export XDG_RUNTIME_DIR="$runtime" XDG_CONFIG_HOME="$runtime/config" HOME="$runtime/home"
export XDG_DESKTOP_DIR="$runtime/home/Desktop"
export WLR_BACKENDS=headless WLR_HEADLESS_OUTPUTS=1 WLR_RENDERER=pixman
export RICEBOWL_DE_NESTED=0 RICEBOWL_DE_TRACE_DESKTOP=1 RICEBOWL_DE_TRACE_DND=1
cp "$root/examples/wayland/xp-luna-columns.json" "$runtime/luna.json"
chmod 0600 "$runtime/luna.json"
python3 - "$root" "$runtime" <<'PY'
import sys
from pathlib import Path
root, runtime = map(Path, sys.argv[1:])
sys.path.insert(0, str(root))
from macrice.de import recipes, session
rice = recipes.parse((root / "examples/wayland/xp-luna-columns.json").read_bytes())
config = session._custom_labwc_config(rice, str(runtime), native_luna_hotkeys=True)
(runtime / "config-path").write_text(str(config))
PY
config=$(cat "$runtime/config-path")

timeout -k 5s 240s dbus-run-session -- sh -eu -c '
    config=$1; runtime=$2; native=$3; out=$4; clicker=$5; labwc_bin=$6; source_bin=$7
    compositor=; plate=; keeper=; held=; src=
    cleanup() {
        for pid in "$src" "$held" "$keeper" "$plate" "$compositor"; do
            if [ -n "$pid" ]; then kill "$pid" 2>/dev/null || :; fi
        done
        for pid in "$src" "$held" "$keeper" "$plate" "$compositor"; do
            if [ -n "$pid" ]; then wait "$pid" 2>/dev/null || :; fi
        done
        rm -r -- "$runtime"
    }
    trap cleanup EXIT
    tag=$(printf %s "$("$labwc_bin" --version | sed -n 1p)" | sed "s/[^0-9.]//g")
    fail() {
        echo "dnd ($tag): $1" >&2
        sed -n "1,80p" "$runtime/native.log" >&2 || :
        for f in "$runtime"/src-*.log; do echo "--- $f" >&2; sed -n "1,30p" "$f" >&2 || :; done
        cp "$runtime/native.log" "$out/xp-luna-dnd-failure.log" 2>/dev/null || :
        exit 1
    }
    count_log() { grep -c -- "$1" "$runtime/native.log" 2>/dev/null || :; }
    wait_log() { # pattern minimum-count message
        n=0
        while [ "$(count_log "$1")" -lt "$2" ] && [ "$n" -lt 80 ]; do n=$((n + 1)); sleep 0.1; done
        [ "$(count_log "$1")" -ge "$2" ] || fail "$3"
    }
    wait_file() { # file pattern message
        n=0
        while ! grep -q -- "$2" "$1" 2>/dev/null && [ "$n" -lt 100 ]; do n=$((n + 1)); sleep 0.1; done
        grep -q -- "$2" "$1" || fail "$3"
    }
    "$labwc_bin" --config-dir "$config" >"$runtime/labwc.log" 2>&1 &
    compositor=$!
    n=0
    while [ "$n" -lt 40 ] && [ ! -S "$runtime/wayland-0" ]; do
        kill -0 "$compositor" 2>/dev/null || { sed -n "1,40p" "$runtime/labwc.log" >&2; exit 1; }
        sleep 0.25; n=$((n + 1))
    done
    test -S "$runtime/wayland-0" || { echo "No labwc socket" >&2; exit 1; }
    export WAYLAND_DISPLAY=wayland-0
    output=$(wlr-randr | sed -n "1s/[[:space:]].*//p")
    wlr-randr --output "$output" --custom-mode 1024x768@60Hz --scale 1
    # A seat only has a keyboard once a (virtual) one exists; RicePlate attaches
    # its wl_data_device on that keyboard capability.
    wtype -k F13 -s 200000 -k F13 >"$runtime/keeper.log" 2>&1 &
    keeper=$!
    sleep 0.3
    : > "$runtime/native.log"
    "$native" --recipe "$runtime/luna.json" >>"$runtime/native.log" 2>&1 &
    plate=$!
    n=0
    until [ -S "$runtime/riceplate-luna-desktop.sock" ]; do
        kill -0 "$plate" 2>/dev/null || fail "RicePlate exited before binding IPC"
        n=$((n + 1)); [ "$n" -lt 50 ] || fail "Luna IPC never started"
        sleep 0.2
    done
    sleep 2

    srcdir="$runtime/home/src"; desk="$XDG_DESKTOP_DIR"; case_no=0
    printf hello > "$srcdir/report.txt"
    printf secret > "$srcdir/target.txt"
    ln -s "$srcdir/target.txt" "$srcdir/link.txt"
    printf move-me > "$srcdir/move.txt"
    printf other > "$srcdir/other.txt"

    # drag_case EXPECT_END ARGS...  EXPECT_END is finished or cancelled.
    drag_case() {
        expect=$1; shift
        case_no=$((case_no + 1)); slog="$runtime/src-$case_no.log"
        "$clicker" --move-only 1000 10 1024 768 >/dev/null; sleep 0.3
        "$source_bin" "$@" >"$slog" 2>&1 &
        src=$!
        wait_file "$slog" "dnd-source: ready" "source window never became ready (case $case_no)"
        # The window position is the compositor placement policy; probe a few
        # points until the source reports the pointer inside its surface.
        px=; py=
        for p in "512 384" "300 250" "200 150" "620 300" "150 120"; do
            set -- $p
            "$clicker" --move-only "$1" "$2" 1024 768 >/dev/null; sleep 0.35
            if grep -q "pointer-enter" "$slog"; then px=$1; py=$2; break; fi
        done
        [ -n "$px" ] || fail "pointer never entered the source window (case $case_no)"
        WAYLAND_CLICK_DRAG_HOLD_MS=800 "$clicker" --drag-to 900 650 "$px" "$py" 1024 768 >"$runtime/drag-$case_no.log" 2>&1 &
        held=$!
        wait "$held" || fail "virtual pointer drag failed (case $case_no)"; held=
        n=0
        while ! grep -q -E "dnd-source: (finished|cancelled)" "$slog" && [ "$n" -lt 80 ]; do n=$((n + 1)); sleep 0.1; done
        grep -q "dnd-source: drag-started" "$slog" || fail "source never started a drag (case $case_no)"
        grep -q "dnd-source: $expect" "$slog" || fail "case $case_no: source did not end $expect"
        # A refused or declined drop must never be reported to the source as done.
        if [ "$expect" = cancelled ] && grep -q "dnd-source: finished" "$slog"; then
            fail "case $case_no: a refused drop was reported finished"
        fi
        wait "$src" 2>/dev/null || :; src=
    }

    # ---- 1. Accepted drop: copy into the Desktop, source untouched.
    drag_case finished --actions copy "file://$srcdir/report.txt"
    grep -q "dnd-source: target text/uri-list" "$runtime/src-1.log" || fail "RicePlate did not accept text/uri-list"
    grep -q "dnd-source: action copy" "$runtime/src-1.log" || fail "negotiated action was not copy"
    grep -q "dnd-source: drop-performed" "$runtime/src-1.log" || fail "source saw no drop"
    wait_log "dnd enter at .* on_desktop=true .* verdict=Accept" 1 "no accepted Enter on the desktop canvas"
    wait_log "dnd motion at" 1 "no Motion on the desktop canvas"
    wait_log "dnd payload [0-9]* bytes" 1 "no payload received"
    n=0; while [ ! -f "$desk/report.txt" ] && [ "$n" -lt 50 ]; do n=$((n + 1)); sleep 0.1; done
    [ -f "$desk/report.txt" ] || fail "dropped file was not copied to the Desktop"
    [ "$(cat "$desk/report.txt")" = hello ] || fail "copied content differs"
    [ -f "$srcdir/report.txt" ] || fail "a copy removed the source"

    # ---- 2. Never overwrite: the Desktop copy was edited; a second drop of the
    # same name must land beside it.
    printf edited > "$desk/report.txt"
    drag_case finished --actions copy "file://$srcdir/report.txt"
    n=0; while [ ! -f "$desk/report (2).txt" ] && [ "$n" -lt 50 ]; do n=$((n + 1)); sleep 0.1; done
    [ -f "$desk/report (2).txt" ] || fail "second drop did not get a unique name"
    [ "$(cat "$desk/report.txt")" = edited ] || fail "second drop overwrote an existing Desktop file"
    [ "$(cat "$desk/report (2).txt")" = hello ] || fail "unique-name copy has the wrong content"

    # ---- 3. Refusals: nothing is created, a failure is reported.
    before=$(ls "$desk" | wc -l)
    fails=$(count_log "dnd failure notice")
    drag_case cancelled --actions copy "file://$srcdir/link.txt"
    wait_log "refused: Symlink" 1 "a symlink was not refused"
    drag_case cancelled --actions copy "file://$srcdir/../src/other.txt"
    wait_log "refused: Traversal" 1 "a traversal URI was not refused"
    drag_case cancelled --actions copy "file://evil.example/etc/passwd"
    wait_log "refused: not an accepted file URI: remote host" 1 "a remote-host URI was not refused"
    drag_case cancelled --actions copy "file://$srcdir/report.txt" "http://example.com/x"
    wait_log "refused: not an accepted file URI: scheme" 1 "a mixed list with a non-file URI was not refused"
    [ "$(ls "$desk" | wc -l)" -eq "$before" ] || fail "a refused drop created files"
    [ "$(count_log "dnd failure notice")" -ge $((fails + 4)) ] || fail "refusals were not reported on the notice path"

    # ---- 4. A source that does not offer text/uri-list is declined.
    drag_case cancelled --actions copy --no-uri-list --also-offer text/plain "file://$srcdir/other.txt"
    grep -q "dnd-source: target none" "$runtime/src-$case_no.log" || fail "a text/plain-only offer was not declined"
    wait_log "verdict=Decline" 1 "no Decline for a foreign MIME type"
    [ ! -e "$desk/other.txt" ] || fail "a declined drop created a file"

    # ---- 5. A negotiated move action moves the file (no copy left behind).
    drag_case finished --actions move "file://$srcdir/move.txt"
    grep -q "dnd-source: action move" "$runtime/src-$case_no.log" || fail "negotiated action was not move"
    n=0; while [ ! -f "$desk/move.txt" ] && [ "$n" -lt 50 ]; do n=$((n + 1)); sleep 0.1; done
    [ "$(cat "$desk/move.txt" 2>/dev/null)" = move-me ] || fail "move did not arrive on the Desktop"
    n=0; while [ -e "$srcdir/move.txt" ] && [ "$n" -lt 30 ]; do n=$((n + 1)); sleep 0.1; done
    [ ! -e "$srcdir/move.txt" ] || fail "move left the source behind"

    kill -0 "$plate" 2>/dev/null || fail "RicePlate died during drag and drop"
    grep -E "dnd " "$runtime/native.log" > "$out/xp-luna-dnd-$tag.log" || :
    for f in "$runtime"/src-*.log; do { echo "--- $(basename "$f")"; cat "$f"; } >> "$out/xp-luna-dnd-$tag.log"; done
    echo "dnd ($tag): enter/motion/drop, copy, no-overwrite, refusals, MIME decline, move PASS"
' sh "$config" "$runtime" "$native" "$out" "$clicker" "$labwc_bin" "$source_bin"
