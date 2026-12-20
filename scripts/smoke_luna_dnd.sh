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
#  * a move action negotiated by the source moves the file;
#  * (WP-A step 1-4) a drop on the Recycle Bin icon opens the SAME separate
#    trash confirmation (Return trashes through gio, Escape keeps the file, an
#    unwritable folder is refused before any dialog); a drop on a folder icon
#    copies into that folder without overwriting; a drop on a file icon or any
#    other shortcut is refused with a notice; a drop on a task button runs
#    gio launch DESKTOP FILE for the installed app (refused when the app is
#    unknown or takes no files); a .desktop file dropped on Start or the empty
#    taskbar is pinned to the Start Pinned list (an unknown one or a non-desktop
#    file is refused); and dragging a Desktop file icon into the taskbar band
#    starts a real wl_data_source drag whose text/uri-list a separate sink
#    client receives (Escape cancels it, the icon stays in its cell, and a
#    dragged .desktop launcher dropped on Start is pinned).
# Disposable HOME/XDG/runtime; only processes started here are stopped; every
# phase is bounded by timeout. Usage: smoke_luna_dnd.sh [OUTDIR]
set -eu
root=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd -P)
target="$root/components/riceplate-wayland/target/release"
native="$target/riceplate-native"
clicker="$target/examples/wayland_pointer_click"
source_bin="$target/examples/wayland_dnd_source"
sink_bin="$target/examples/wayland_dnd_sink"
test -x "$native" && test -x "$clicker" && test -x "$source_bin" && test -x "$sink_bin" || {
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
# Installed-app fixtures (discovered through XDG_DATA_HOME-less ~/.local/share).
# The launcher records its arguments, so a drop on a task button is observable.
apps="$runtime/home/.local/share/applications"
mkdir -p "$apps"
launch_log="$runtime/launched.log"
cat > "$runtime/dnd-launcher.sh" <<LAUNCHER
#!/bin/sh
printf '%s\n' "\$@" >> "$launch_log"
LAUNCHER
chmod 0755 "$runtime/dnd-launcher.sh"
printf '[Desktop Entry]\nType=Application\nName=DnD Source\nExec=%s %%F\n' "$runtime/dnd-launcher.sh" > "$runtime/source-files.desktop"
printf '[Desktop Entry]\nType=Application\nName=DnD Source\nExec=%s\n' "$runtime/dnd-launcher.sh" > "$runtime/source-nofiles.desktop"
cp "$runtime/source-nofiles.desktop" "$apps/ricebowl-dnd-source.desktop"
for id in pinme pinout pinvia; do
    printf '[Desktop Entry]\nType=Application\nName=Pin %s\nExec=%s\n' "$id" "$runtime/dnd-launcher.sh" > "$apps/$id.desktop"
done
printf 'XDG_DESKTOP_DIR="%s/home/Desktop"\n' "$runtime" > "$runtime/config/user-dirs.dirs"
export XDG_RUNTIME_DIR="$runtime" XDG_CONFIG_HOME="$runtime/config" HOME="$runtime/home"
export XDG_DESKTOP_DIR="$runtime/home/Desktop"
export WLR_BACKENDS=headless WLR_HEADLESS_OUTPUTS=1 WLR_RENDERER=pixman
export RICEBOWL_DE_NESTED=0 RICEBOWL_DE_TRACE_DESKTOP=1 RICEBOWL_DE_TRACE_DND=1 RICEBOWL_DE_TRACE_FILES=1
cp "$root/examples/wayland/xp-luna-columns.json" "$runtime/luna.json"
chmod 0600 "$runtime/luna.json"
python3 - "$root" "$runtime" <<'PY'
import sys
from pathlib import Path
root, runtime = map(Path, sys.argv[1:])
sys.path.insert(0, str(root))
from ricebowl.de import recipes, session
rice = recipes.parse((root / "examples/wayland/xp-luna-columns.json").read_bytes())
config = session._custom_labwc_config(rice, str(runtime), native_luna_hotkeys=True)
(runtime / "config-path").write_text(str(config))
PY
config=$(cat "$runtime/config-path")

timeout -k 5s 420s dbus-run-session -- sh -eu -c '
    config=$1; runtime=$2; native=$3; out=$4; clicker=$5; labwc_bin=$6; source_bin=$7; sink_bin=$8; root=$9
    apps="$runtime/home/.local/share/applications"; launch_log="$runtime/launched.log"
    sink=
    compositor=; plate=; keeper=; held=; src=
    cleanup() {
        for pid in "$sink" "$src" "$held" "$keeper" "$plate" "$compositor"; do
            if [ -n "$pid" ]; then kill "$pid" 2>/dev/null || :; fi
        done
        for pid in "$sink" "$src" "$held" "$keeper" "$plate" "$compositor"; do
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
        for f in "$runtime"/sink-*.log; do echo "--- $f" >&2; sed -n "1,30p" "$f" >&2 || :; done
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

    drop_to="900 650"
    lay() { python3 "$root/scripts/luna_desktop_layout_check.py" "$@" || fail "layout model: $*"; }
    # The Desktop files drawn after the latest inventory refresh, as "X Y KIND"
    # lines (the file layers are not reported in the shortcut layout trace).
    files_now() {
        awk "/XDG inventory refreshed/{buf=\"\"; next} /XDG mapped/{buf=buf \$0 \"\\n\"} END{printf \"%s\", buf}" "$runtime/native.log" \
            | sed -n "s/.*XDG mapped x=\([0-9]*\) y=\([0-9]*\) kind=\(.*\)/\1 \2 \3/p"
    }
    # center_of KIND: pointer position over the first drawn Desktop item of KIND.
    center_of() {
        files_now | awk -v kind="$1" "\$3 == kind {print \$1 + 52, \$2 + 44; exit}"
    }
    # drag_case EXPECT_END ARGS...  EXPECT_END is finished or cancelled; the
    # drop point is $drop_to (default: an empty part of the desktop).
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
        # The drop point must not lie under the source window itself.
        ex=$(sed -n "s/.*pointer-enter \([0-9]*\) \([0-9]*\)/\1/p" "$slog" | sed -n 1p)
        ey=$(sed -n "s/.*pointer-enter \([0-9]*\) \([0-9]*\)/\2/p" "$slog" | sed -n 1p)
        set -- $drop_to
        if [ "$1" -ge $((px - ex)) ] && [ "$1" -lt $((px - ex + 480)) ] && [ "$2" -ge $((py - ey)) ] && [ "$2" -lt $((py - ey + 320)) ]; then
            fail "drop point $drop_to lies under the source window at $((px - ex)),$((py - ey)) (case $case_no)"
        fi
        WAYLAND_CLICK_DRAG_HOLD_MS=800 "$clicker" --drag-to $drop_to "$px" "$py" 1024 768 >"$runtime/drag-$case_no.log" 2>&1 &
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

    # ---- 6. Recycle Bin: the SAME separate confirmation, then gio trash.
    log="$runtime/native.log"
    printf trash-me > "$srcdir/trashme.txt"
    printf keep-me > "$srcdir/keepme.txt"
    drop_to=$(lay center "$log" 4)
    drag_case finished --actions copy "file://$srcdir/trashme.txt"
    grep -q "dnd-source: target text/uri-list" "$runtime/src-$case_no.log" || fail "the Recycle Bin did not accept text/uri-list"
    wait_log "dnd bin: confirmation open" 1 "no trash confirmation after a drop on the Recycle Bin"
    [ -f "$srcdir/trashme.txt" ] || fail "the file was trashed before the user confirmed"
    wtype -k Return
    n=0; while [ -e "$srcdir/trashme.txt" ] && [ "$n" -lt 50 ]; do n=$((n + 1)); sleep 0.1; done
    [ ! -e "$srcdir/trashme.txt" ] || fail "the confirmed drop was not trashed"
    [ "$(cat "$HOME/.local/share/Trash/files/trashme.txt" 2>/dev/null)" = trash-me ] || fail "the file is not in the Trash"
    # Escape on the confirmation keeps the file.
    drag_case finished --actions copy "file://$srcdir/keepme.txt"
    wait_log "dnd bin: confirmation open" 2 "no second trash confirmation"
    wtype -k Escape
    sleep 1.5
    [ "$(cat "$srcdir/keepme.txt" 2>/dev/null)" = keep-me ] || fail "cancelling the confirmation lost the file"
    # A folder this user cannot modify is refused before any dialog opens.
    mkdir "$runtime/home/ro"; printf locked > "$runtime/home/ro/locked.txt"; chmod 0500 "$runtime/home/ro"
    drag_case cancelled --actions copy "file://$runtime/home/ro/locked.txt"
    wait_log "dnd refused: Folder is not writable" 1 "an unwritable folder was not refused"
    chmod 0700 "$runtime/home/ro"
    [ -f "$runtime/home/ro/locked.txt" ] || fail "a refused trash lost the file"
    [ "$(count_log "dnd bin: confirmation open")" -eq 2 ] || fail "a refused trash still opened a dialog"

    # ---- 7. Folder icon, file icon and other shortcuts.
    mkdir "$desk/0-Stuff"
    printf other-two > "$srcdir/moveme.txt"
    sleep 2.5
    drop_to=$(center_of Directory)
    [ -n "$drop_to" ] || fail "the Desktop folder was never drawn"
    drag_case finished --actions copy "file://$srcdir/other.txt"
    wait_log "target=folder" 1 "no drop target on the folder icon (is it the first Desktop item?)"
    n=0; while [ ! -f "$desk/0-Stuff/other.txt" ] && [ "$n" -lt 50 ]; do n=$((n + 1)); sleep 0.1; done
    [ "$(cat "$desk/0-Stuff/other.txt" 2>/dev/null)" = other ] || fail "the folder icon did not receive the file"
    [ -f "$srcdir/other.txt" ] || fail "a copy into the folder removed the source"
    printf edited > "$desk/0-Stuff/other.txt"
    drag_case finished --actions copy "file://$srcdir/other.txt"
    n=0; while [ ! -f "$desk/0-Stuff/other (2).txt" ] && [ "$n" -lt 50 ]; do n=$((n + 1)); sleep 0.1; done
    [ "$(cat "$desk/0-Stuff/other (2).txt" 2>/dev/null)" = other ] || fail "a second drop on the folder did not get a unique name"
    [ "$(cat "$desk/0-Stuff/other.txt")" = edited ] || fail "a drop on the folder overwrote a file"
    drag_case finished --actions move "file://$srcdir/moveme.txt"
    n=0; while [ ! -f "$desk/0-Stuff/moveme.txt" ] && [ "$n" -lt 50 ]; do n=$((n + 1)); sleep 0.1; done
    [ "$(cat "$desk/0-Stuff/moveme.txt" 2>/dev/null)" = other-two ] || fail "a move into the folder did not arrive"
    n=0; while [ -e "$srcdir/moveme.txt" ] && [ "$n" -lt 30 ]; do n=$((n + 1)); sleep 0.1; done
    [ ! -e "$srcdir/moveme.txt" ] || fail "a move into the folder left the source"
    # The same hostile-URI policy as the canvas applies on a folder icon.
    before=$(ls "$desk/0-Stuff" | wc -l)
    drag_case cancelled --actions copy "file://$srcdir/link.txt"
    wait_log "dnd refused: Symlink" 2 "a symlink dropped on a folder was not refused"
    drag_case cancelled --actions copy "file://$srcdir/../src/other.txt"
    wait_log "dnd refused: Traversal" 2 "a traversal URI dropped on a folder was not refused"
    [ "$(ls "$desk/0-Stuff" | wc -l)" -eq "$before" ] || fail "a refused drop created files in the folder"
    # A file icon and another shortcut accept the wire drop only to refuse it.
    refusals=$(count_log "dnd drop refused: nothing can be dropped here")
    drop_to=$(center_of File)
    [ -n "$drop_to" ] || fail "no Desktop file icon was drawn"
    drag_case cancelled --actions copy "file://$srcdir/other.txt"
    wait_log "target=refused" 1 "no refused target on a file icon"
    drop_to=$(lay center "$log" 0)
    drag_case cancelled --actions copy "file://$srcdir/other.txt"
    wait_log "dnd drop refused: nothing can be dropped here" $((refusals + 2)) "a drop on a file icon or shortcut was not refused with a notice"
    [ ! -e "$desk/other.txt" ] || fail "a refused drop on an icon created a file"

    # ---- 8. Taskbar: task button opens with the app, Start/taskbar pin.
    printf open-me > "$srcdir/open-me.txt"
    drop_to="282 753"
    drag_case cancelled --actions copy "file://$srcdir/open-me.txt"
    wait_log "dnd refused: NotFileApp" 1 "an app that takes no files was launched or not refused"
    [ ! -s "$launch_log" ] || fail "an app without a file field code was launched"
    cp "$runtime/source-files.desktop" "$apps/ricebowl-dnd-source.desktop"
    drag_case finished --actions copy "file://$srcdir/open-me.txt"
    wait_file "$launch_log" "open-me.txt" "gio launch did not hand the dropped file to the application"
    grep -q "$srcdir/open-me.txt" "$launch_log" || fail "the launcher did not receive the full file path"
    drag_case cancelled --actions copy --app-id no-such-app "file://$srcdir/open-me.txt"
    wait_log "dnd refused: NoApplication" 1 "a task button with no installed app was not refused"
    # Only a regular canonical file is ever handed to an app.
    drag_case cancelled --actions copy "file://$srcdir/link.txt"
    wait_log "dnd refused: Symlink" 3 "a symlink dropped on a task button was not refused"
    [ "$(grep -c . "$launch_log")" -eq 1 ] || fail "a refused drop still launched the app"

    pins="$XDG_CONFIG_HOME/ricebowl/native-menu-pins/xp-luna-columns.json"
    for id in pinme pinout unknown; do
        printf "[Desktop Entry]\nType=Application\nName=X\nExec=/bin/false\n" > "$srcdir/$id.desktop"
    done
    drop_to="30 753"
    drag_case finished --actions copy "file://$srcdir/pinme.desktop"
    wait_file "$pins" "desktop:pinme.desktop" "a .desktop file dropped on Start was not pinned"
    drag_case finished --actions copy "file://$srcdir/pinme.desktop"
    [ "$(grep -o "desktop:pinme.desktop" "$pins" | wc -l)" -eq 1 ] || fail "a second drop pinned a duplicate"
    drop_to="30 753"
    drag_case cancelled --actions copy "file://$srcdir/unknown.desktop"
    wait_log "dnd refused: NotAnInstalledApp" 1 "an unknown .desktop file was not refused"
    drag_case cancelled --actions copy "file://$srcdir/other.txt"
    wait_log "dnd refused: NotDesktopFile" 1 "a plain file dropped on Start was not refused"
    ! grep -q "unknown.desktop\|other.txt" "$pins" || fail "a refused drop changed the pins"
    # The tray area (the clock) is not a target and Quick Launch is a fixed list.
    drop_to="985 753"
    drag_case cancelled --actions copy "file://$srcdir/pinme.desktop"
    wait_log "target=none .* verdict=Decline" 1 "the tray area was a drop target"

    # ---- 9. Drag a Desktop file icon out: a separate sink client receives it.
    # A launcher file is the only DesktopFile kind drawn, so its icon is found
    # unambiguously (cells of the other files shift as names are added).
    printf "[Desktop Entry]\nType=Application\nName=Out\nExec=/bin/false\n" > "$desk/outbound.desktop"
    sleep 2.5
    cell=$(center_of DesktopFile)
    [ -n "$cell" ] || fail "the dragged launcher was never drawn"
    # Where the launcher was last drawn (x y of its cell).
    last_cell() { sed -n "s/.*XDG mapped x=\([0-9]*\) y=\([0-9]*\) kind=DesktopFile.*/\1 \2/p" "$runtime/native.log" | tail -n 1; }
    home_cell=$(last_cell)
    "$sink_bin" >"$runtime/sink-1.log" 2>&1 &
    sink=$!
    wait_file "$runtime/sink-1.log" "dnd-sink: ready" "the sink never mapped"
    "$clicker" --move-only 600 300 1024 768 >/dev/null; sleep 0.3
    WAYLAND_CLICK_DRAG_HOLD_MS=1200 "$clicker" --drag-to 900 753 $cell 1024 768 >"$runtime/drag-out-1.log" 2>&1 &
    held=$!
    wait "$held" || fail "virtual pointer drag-out failed"; held=
    wait_file "$runtime/sink-1.log" "dnd-sink: finished" "the sink never received the dragged file"
    grep -q "dnd-sink: enter .*text/uri-list" "$runtime/sink-1.log" || fail "the sink did not see text/uri-list offered"
    grep -q "dnd-sink: payload file://$desk/outbound.desktop" "$runtime/sink-1.log" || fail "the sink payload is not the dragged file URI"
    wait_log "dnd drag out " 1 "RicePlate did not start a drag out"
    [ -f "$desk/outbound.desktop" ] || fail "a drag out (Copy only) removed the file"
    [ "$(last_cell)" = "$home_cell" ] || fail "the dragged icon did not return to its cell ($(last_cell) vs $home_cell)"
    wait "$sink" 2>/dev/null || :; sink=
    # Cancelling a drag out: a sink that declines gets no drop, the source
    # learns it was cancelled, the icon stays and no failure is shown.
    fails=$(count_log "dnd failure notice")
    "$sink_bin" --decline >"$runtime/sink-2.log" 2>&1 &
    sink=$!
    wait_file "$runtime/sink-2.log" "dnd-sink: ready" "the declining sink never mapped"
    "$clicker" --move-only 600 300 1024 768 >/dev/null; sleep 0.3
    WAYLAND_CLICK_DRAG_HOLD_MS=1000 "$clicker" --drag-to 900 753 $cell 1024 768 >"$runtime/drag-out-2.log" 2>&1 &
    held=$!
    wait "$held" || fail "virtual pointer drag-out (decline) failed"; held=
    sleep 1
    grep -q "dnd-sink: enter" "$runtime/sink-2.log" || fail "the declining sink never saw the drag"
    ! grep -q "dnd-sink: payload\|dnd-sink: drop" "$runtime/sink-2.log" || fail "a declined drag out still dropped"
    [ "$(last_cell)" = "$home_cell" ] || fail "a declined drag out left the icon moved ($(last_cell) vs $home_cell)"
    [ "$(count_log "dnd failure notice")" -eq "$fails" ] || fail "cancelling a drag out showed a failure notice"
    kill "$sink" 2>/dev/null || :; wait "$sink" 2>/dev/null || :; sink=
    # Escape: labwc 0.7.x gives a drag source no key events, so it may not
    # cancel; probe and report only, never claim it works.
    "$sink_bin" >"$runtime/sink-3.log" 2>&1 &
    sink=$!
    wait_file "$runtime/sink-3.log" "dnd-sink: ready" "the escape sink never mapped"
    "$clicker" --move-only 600 300 1024 768 >/dev/null; sleep 0.3
    WAYLAND_CLICK_DRAG_HOLD_MS=3000 "$clicker" --drag-to 900 753 $cell 1024 768 >"$runtime/drag-out-4.log" 2>&1 &
    held=$!
    wait_file "$runtime/sink-3.log" "dnd-sink: enter" "the escape drag never reached the sink"
    wtype -k Escape
    wait "$held" || fail "virtual pointer drag-out (escape) failed"; held=
    sleep 1
    if grep -q "dnd-sink: leave" "$runtime/sink-3.log" && ! grep -q "dnd-sink: payload" "$runtime/sink-3.log"; then
        escape_result="Escape cancels a drag out on this labwc"
    else
        escape_result="Escape does not cancel a drag out on this labwc (platform limit)"
    fi
    echo "dnd ($tag): $escape_result"
    kill "$sink" 2>/dev/null || :; wait "$sink" 2>/dev/null || :; sink=
    # A dragged .desktop launcher dropped on the empty taskbar is pinned (drag
    # out -> Pins); then the Pinned budget is full and the next pin is refused.
    rm "$desk/outbound.desktop"
    printf "[Desktop Entry]\nType=Application\nName=Via\nExec=/bin/false\n" > "$desk/pinvia.desktop"
    sleep 2.5
    cell=$(center_of DesktopFile)
    [ -n "$cell" ] || fail "the dragged launcher was never drawn"
    WAYLAND_CLICK_DRAG_HOLD_MS=1200 "$clicker" --drag-to 600 753 $cell 1024 768 >"$runtime/drag-out-3.log" 2>&1 &
    held=$!
    wait "$held" || fail "virtual pointer drag-out (pin) failed"; held=
    wait_file "$pins" "desktop:pinvia.desktop" "a dragged .desktop launcher dropped on Start was not pinned"
    [ -f "$desk/pinvia.desktop" ] || fail "pinning a dragged launcher removed it"
    drop_to="30 753"
    drag_case cancelled --actions copy "file://$srcdir/pinout.desktop"
    wait_log "dnd refused: Full" 1 "a pin beyond the Start Pinned budget was not refused"
    ! grep -q "pinout.desktop" "$pins" || fail "a refused pin was saved"

    kill -0 "$plate" 2>/dev/null || fail "RicePlate died during drag and drop"
    grep -E "dnd " "$runtime/native.log" > "$out/xp-luna-dnd-$tag.log" || :
    for f in "$runtime"/sink-*.log; do { echo "--- $(basename "$f")"; cat "$f"; } >> "$out/xp-luna-dnd-$tag.log" 2>/dev/null || :; done
    for f in "$runtime"/src-*.log; do { echo "--- $(basename "$f")"; cat "$f"; } >> "$out/xp-luna-dnd-$tag.log"; done
    echo "dnd ($tag): enter/motion/drop, copy, no-overwrite, refusals, MIME decline, move, Recycle Bin confirm/cancel/refuse, folder and file icons, task-button launch, Start/taskbar pin, drag out (sink, decline cancel, pin, budget) PASS"
' sh "$config" "$runtime" "$native" "$out" "$clicker" "$labwc_bin" "$source_bin" "$sink_bin" "$root"
