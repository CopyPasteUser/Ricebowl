#!/bin/sh
# Luna taskbar window preview card: real labwc + real foot windows + virtual
# pointer/keyboard gate. The card is an honest information card (full window
# title, application icon, real state, window count for a group), NOT a live
# thumbnail: the first block proves, on the labwc in use, that no per-window
# capture protocol exists to build one on (see docs/xp-luna-daily-driver-roadmap.md).
#  * the labwc globals: wlr-foreign-toplevel-management yes; ext-foreign-toplevel-
#    list, ext-image-copy-capture, ext-foreign-toplevel image capture source no;
#  * hover (500 ms one-shot): full title (longer than the 18 character button
#    label), Active, then Minimized after a real click, German strings in "de";
#  * a title change while the card is open re-renders it (event-driven);
#  * a group of two windows: "2 windows" and one row per window with its state;
#  * closing a window under the card removes the card;
#  * keyboard: Tab / Shift+Tab onto a task button shows the card, Tab away and
#    Escape drop it (nothing runs while no card is open);
#  * scale 2 (en only): the card buffer is 2x of its logical size;
#  * resident cost: PSS before / with the card / after 12 open-close cycles, and
#    CPU ticks over 3 s with the card open.
# Captures and a receipt go to OUTDIR. Only processes started here are stopped;
# HOME/XDG are a temp dir, no host config is touched.
# Usage: smoke_luna_task_preview.sh [OUTDIR] [en|de]   (labwc from PATH or LABWC_BIN)
set -eu
root=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd -P)
out=${1:-"$root/dist/riceplate-native-preview"}
variant=${2:-en}
case "$variant" in
    en) plate_env="LC_ALL=C.UTF-8"; tp_active=Active; tp_min=Minimized
        tp_group="2 windows" ;;
    de) plate_env="LC_ALL=de_DE.UTF-8"; tp_active=Aktiv; tp_min=Minimiert
        tp_group="2 Fenster" ;;
    *) echo "usage: $0 [OUTDIR] [en|de]" >&2; exit 2 ;;
esac
export TP_VARIANT=$variant TP_PLATE_ENV=$plate_env TP_ACTIVE=$tp_active TP_MIN=$tp_min
export TP_GROUP=$tp_group
native="$root/components/riceplate-wayland/target/release/riceplate-native"
clicker="$root/components/riceplate-wayland/target/release/examples/wayland_pointer_click"
test -x "$native" && test -x "$clicker" || { echo 'Build native RicePlate first' >&2; exit 1; }
labwc_bin=${LABWC_BIN:-$(command -v labwc)} || { echo 'labwc is required' >&2; exit 1; }
for tool in grim wlr-randr wtype foot wayland-info; do
    command -v "$tool" >/dev/null || { echo "$tool is required" >&2; exit 1; }
done
/usr/bin/python3 -c "import PIL" >/dev/null 2>&1 || { echo "python3-pil is required" >&2; exit 2; }
mkdir -p "$out"
runtime=$(mktemp -d -t ricebowl-luna-preview-XXXXXXXX)
chmod 0700 "$runtime"
mkdir -m 0700 "$runtime/config" "$runtime/home"
export XDG_RUNTIME_DIR="$runtime" XDG_CONFIG_HOME="$runtime/config" HOME="$runtime/home"
export WLR_BACKENDS=headless WLR_HEADLESS_OUTPUTS=1 WLR_RENDERER=pixman
export RICEBOWL_DE_NESTED=0 RICEBOWL_DE_TRACE_WINDOWS=1 RICEBOWL_DE_TRACE_ICONS=1
export RICEBOWL_DE_TRACE_MENU=1 RICEBOWL_DE_TRACE_SCALE=1 RICEBOWL_DE_TRACE_FOCUS=1
cp "$root/examples/wayland/xp-luna-columns.json" "$runtime/luna.json"
chmod 0600 "$runtime/luna.json"
# A foot window whose title follows lines written to a fifo (OSC 2).
cat >"$runtime/titler.sh" <<'TITLER'
#!/bin/sh
exec 3<>"$1"
while read -r title <&3; do printf '\033]2;%s\007' "$title"; done
TITLER
chmod 0700 "$runtime/titler.sh"
mkfifo "$runtime/t1" "$runtime/t2"
/usr/bin/python3 - "$root" "$runtime" <<'PY'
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

dbus-run-session -- sh -eu -c '
    config=$1; runtime=$2; native=$3; out=$4; clicker=$5; labwc_bin=$6; root=$7
    compositor=; plate=; window=; window2=; keeper=
    cleanup() {
        for pid in "$window2" "$window" "$keeper" "$plate" "$compositor"; do
            if [ -n "$pid" ]; then kill "$pid" 2>/dev/null || :; fi
        done
        for pid in "$window2" "$window" "$keeper" "$plate" "$compositor"; do
            if [ -n "$pid" ]; then wait "$pid" 2>/dev/null || :; fi
        done
        rm -r -- "$runtime"
    }
    trap cleanup EXIT
    fail() {
        echo "luna-task-preview ($TP_VARIANT): $1" >&2
        sed -n "1,80p" "$runtime/native.log" >&2 || :
        cp "$runtime/native.log" "$out/luna-task-preview-$TP_VARIANT-failure.log" 2>/dev/null || :
        grim "$out/luna-task-preview-$TP_VARIANT-failure.png" 2>/dev/null || :
        exit 1
    }
    count_log() { grep -c -- "$1" "$runtime/native.log" 2>/dev/null || :; }
    wait_log() { # pattern minimum-count message
        n=0
        while [ "$(count_log "$1")" -lt "$2" ] && [ "$n" -lt 80 ]; do
            n=$((n + 1)); sleep 0.1
        done
        [ "$(count_log "$1")" -ge "$2" ] || fail "$3"
    }
    check() { /usr/bin/python3 "$root/scripts/luna_task_preview_check.py" "$@" || fail "pixel check $* failed"; }
    away() { "$clicker" --move-only 600 400 1024 768 >/dev/null; sleep 0.3; }
    hover() { away; "$clicker" --move-only "$1" 753 1024 768 >/dev/null; }
    shown() { count_log "task preview shown"; }
    # Logical card size from the last "shown" line.
    last_size() { grep "task preview shown" "$runtime/native.log" | tail -n 1 | sed -n "s/.*size=\([0-9]*\)x\([0-9]*\)$/\1 \2/p"; }
    verify_card() { # image scale center_x
        set -- "$1" "$2" "$3" $(last_size)
        [ -n "${5:-}" ] || fail "no card size in the log"
        check card "$1" "$2" "$4" "$5" "$3"
    }
    pss() { sed -n "s/^Pss:[[:space:]]*\([0-9]*\) kB/\1/p" "/proc/$plate/smaps_rollup"; }
    ticks() { /usr/bin/python3 -c "f=open(\"/proc/$plate/stat\").read().rsplit(\")\",1)[1].split(); print(int(f[11])+int(f[12]))"; }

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
    version=$("$labwc_bin" --version | sed -n 1p)
    tag=$(printf "%s" "$version" | sed "s/[^0-9.]//g")
    # A seat only has a keyboard once a (virtual) one exists; keep one alive.
    wtype -k F13 -s 400000 -k F13 >"$runtime/keeper.log" 2>&1 &
    keeper=$!
    receipt="$out/luna-task-preview-$TP_VARIANT-receipt-$tag.txt"
    : > "$receipt"
    note() { echo "$1" | tee -a "$receipt"; }
    note "luna-task-preview $TP_VARIANT on $version"

    start_plate() {
        : > "$runtime/native.log"
        env $TP_PLATE_ENV "$native" --recipe "$runtime/luna.json" >>"$runtime/native.log" 2>&1 &
        plate=$!
        n=0
        until [ -S "$runtime/riceplate-luna-desktop.sock" ]; do
            kill -0 "$plate" 2>/dev/null || fail "RicePlate exited before binding IPC"
            n=$((n + 1)); [ "$n" -lt 60 ] || fail "Luna IPC never started"
            sleep 0.2
        done
        sleep 1.5
    }
    stop_plate() {
        kill "$plate" 2>/dev/null || :; wait "$plate" 2>/dev/null || :; plate=
        rm -f "$runtime/riceplate-luna-desktop.sock"
    }
    wlr-randr --output "$output" --custom-mode 1024x768@60Hz --scale 1
    sleep 0.5

    # ---- Platform evidence: which protocols this labwc offers.
    wayland-info > "$runtime/globals.txt" 2>&1 || fail "wayland-info failed"
    sed -n "s/^interface: \x27\([^\x27]*\)\x27, *version: *\([0-9]*\).*/\1 v\2/p" "$runtime/globals.txt" | sort \
        > "$out/luna-task-preview-wayland-globals-$tag.txt"
    grep -q "^zwlr_foreign_toplevel_manager_v1 " "$out/luna-task-preview-wayland-globals-$tag.txt" \
        || fail "this labwc has no wlr-foreign-toplevel-management"
    if grep -E "^(ext_foreign_toplevel_list_v1|ext_image_copy_capture_manager_v1|ext_image_capture_source|ext_foreign_toplevel_image_capture)" \
        "$out/luna-task-preview-wayland-globals-$tag.txt"; then
        fail "this labwc now offers a toplevel capture protocol: real window thumbnails became possible, revisit task_preview.rs and the roadmap"
    fi
    grep -E "^zwlr_(screencopy|export_dmabuf)_" "$out/luna-task-preview-wayland-globals-$tag.txt" | tr "\n" " " > "$runtime/capture-globals"
    note "platform: wlr-foreign-toplevel yes; ext-foreign-toplevel-list no; ext-image-copy-capture no; per-toplevel capture source no; output-only capture: $(cat "$runtime/capture-globals")"

    start_plate
    # ---- Window 1: a title longer than the 18 character task button label.
    title1="Quarterly budget summary draft"
    foot --app-id foot -T "$title1" -o colors.background=203040 sh "$runtime/titler.sh" "$runtime/t1" >"$runtime/foot.log" 2>&1 &
    window=$!
    wait_log "task icon app_id=foot" 1 "no foot task button"
    sleep 1.0
    bx=282
    pss_idle=$(pss)
    ticks_idle=$(ticks)

    # ---- 1. Hover: full title, icon, Active.
    hover $bx; sleep 1.2
    wait_log "task preview shown title=\"$title1\" status=\"$TP_ACTIVE\" rows=0" 1 "hover card with the full title did not appear"
    sleep 0.4
    grim "$out/luna-task-preview-$TP_VARIANT-1-hover-active-$tag.png"
    verify_card "$out/luna-task-preview-$TP_VARIANT-1-hover-active-$tag.png" 1 $bx
    note "PASS hover: full title (30 characters, button shows 18), icon, \"$TP_ACTIVE\", centred on the button, painted at 1x"
    # Resident cost with the card open: PSS and CPU over 3 s of rest.
    pss_open=$(pss)
    t0=$(ticks); sleep 3; t1=$(ticks)
    cpu_open=$((t1 - t0))
    note "resident: PSS idle=${pss_idle} kB, card open=${pss_open} kB, CPU ticks in 3 s with the card open=${cpu_open} (100 ticks = 1 s)"
    [ "$cpu_open" -le 5 ] || fail "an open card used $cpu_open CPU ticks in 3 s"

    # ---- 2. Live update while open: a new title re-renders the card.
    echo "Quarterly budget summary final" > "$runtime/t1"
    wait_log "task preview shown title=\"Quarterly budget summary final\"" 1 "a title change did not re-render the open card"
    sleep 0.4
    grim "$out/luna-task-preview-$TP_VARIANT-2-title-changed-$tag.png"
    verify_card "$out/luna-task-preview-$TP_VARIANT-2-title-changed-$tag.png" 1 $bx
    note "PASS live: a title change while the card is open re-rendered it from the new foreign-toplevel event"

    # ---- 3. Leaving drops the card.
    away; sleep 0.4
    grim "$runtime/gone.png"; check absent "$runtime/gone.png"
    note "PASS leave: the card is gone after the pointer leaves"

    # ---- 4. Minimized after a real click (XP toggle), hover again.
    "$clicker" "$bx" 753 1024 768 >/dev/null
    wait_log "taskbar action=minimize" 1 "click did not minimize"
    sleep 0.8
    "$clicker" --move-only 290 753 1024 768 >/dev/null; sleep 1.3
    wait_log "task preview shown title=\"Quarterly budget summary final\" status=\"$TP_MIN\" rows=0" 1 "minimized state was not shown"
    sleep 0.4
    grim "$out/luna-task-preview-$TP_VARIANT-3-minimized-$tag.png"
    verify_card "$out/luna-task-preview-$TP_VARIANT-3-minimized-$tag.png" 1 $bx
    note "PASS state: a really minimized window says \"$TP_MIN\""
    "$clicker" "$bx" 753 1024 768 >/dev/null
    wait_log "taskbar action=restore" 1 "click did not restore"
    sleep 0.8; away

    # ---- 5. A group of two windows: count and one row per window.
    foot --app-id foot -T "Notes" -o colors.background=402030 sh "$runtime/titler.sh" "$runtime/t2" >"$runtime/foot2.log" 2>&1 &
    window2=$!
    wait_log "visible_windows=2" 1 "second foot window never became a task"
    sleep 1.0
    hover $bx; sleep 1.3
    wait_log "task preview shown title=\"Notes\" status=\"$TP_GROUP\" rows=2" 1 "group card did not appear"
    wait_log "task preview row title=\"Quarterly budget summary final\" state=\"\"" 1 "group row for window 1 is wrong"
    wait_log "task preview row title=\"Notes\" state=\"$TP_ACTIVE\"" 1 "group row for window 2 is wrong"
    sleep 0.4
    grim "$out/luna-task-preview-$TP_VARIANT-4-group-$tag.png"
    verify_card "$out/luna-task-preview-$TP_VARIANT-4-group-$tag.png" 1 $bx
    note "PASS group: \"$TP_GROUP\", one row per window, the focused one marked \"$TP_ACTIVE\""

    # ---- 6. Closing a window under an open card removes the card.
    kill "$window2" 2>/dev/null || :; wait "$window2" 2>/dev/null || :; window2=
    wait_log "window event=closed" 1 "window close event not seen"
    sleep 0.6
    grim "$runtime/closed.png"; check absent "$runtime/closed.png"
    note "PASS close: the card is dropped when a window of the group closes"

    # ---- 7. Keyboard. A neutral click gives the panel a keyboard lease that the
    # shell drops after 5 s, so each phase takes a fresh lease and stays short.
    lease() {
        away
        before=$(count_log "compositor confirmed panel keyboard focus")
        "$clicker" 600 753 1024 768 >/dev/null
        wait_log "compositor confirmed panel keyboard focus" $((before + 1)) "neutral panel click did not get keyboard focus"
    }
    tab_n() { # press Tab N times quickly, then let the 300 ms card timer run
        j=0
        while [ "$j" -lt "$1" ]; do wtype -k Tab; sleep 0.12; j=$((j + 1)); done
        sleep 0.7
    }
    # Phase A: find how many Tabs reach the task button (no pointer involved).
    lease
    base=$(shown)
    tabs=0
    while [ "$(shown)" -le "$base" ] && [ "$tabs" -lt 10 ]; do
        wtype -k Tab; sleep 0.45; tabs=$((tabs + 1))
    done
    [ "$(shown)" -gt "$base" ] || fail "tabbing through the panel never showed the task preview card"
    grim "$out/luna-task-preview-$TP_VARIANT-5-keyboard-$tag.png"
    verify_card "$out/luna-task-preview-$TP_VARIANT-5-keyboard-$tag.png" 1 $bx
    note "PASS keyboard: Tab x$tabs onto the task button showed the card (pointer parked on empty taskbar)"
    # Phase B: one more Tab leaves the button and drops the card; Shift+Tab brings it back.
    lease; tab_n "$tabs"
    wtype -k Tab; sleep 0.6
    grim "$runtime/tab-away.png"; check absent "$runtime/tab-away.png"
    note "PASS keyboard: Tab to the next control dropped the card"
    wtype -k ISO_Left_Tab; sleep 0.8
    grim "$runtime/tab-back.png"; check card "$runtime/tab-back.png" 1 $(last_size) $bx
    # Phase C: Escape drops it.
    lease; tab_n "$tabs"
    wtype -k Escape; sleep 0.6
    grim "$runtime/escape.png"; check absent "$runtime/escape.png"
    note "PASS keyboard: Shift+Tab back showed it again; Escape dropped it"
    away

    # ---- 8. Bounded cost: 12 open-close cycles.
    pss_before=$(pss)
    i=0
    while [ "$i" -lt 12 ]; do
        i=$((i + 1))
        cycle=$(shown)
        hover $bx
        wait_log "task preview shown" $((cycle + 1)) "cycle $i: the card did not appear"
        away
    done
    sleep 0.5
    pss_after=$(pss)
    note "resident: PSS before 12 open-close cycles=${pss_before} kB, after=${pss_after} kB"
    [ $((pss_after - pss_before)) -le 3000 ] || fail "PSS grew by $((pss_after - pss_before)) kB over 12 card cycles"
    kill -0 "$plate" || fail "RicePlate died"
    kill "$window" 2>/dev/null || :; wait "$window" 2>/dev/null || :; window=
    stop_plate

    # ---- 9. Scale 2 (English only): the card buffer is twice its logical size.
    if [ "$TP_VARIANT" = en ]; then
        wlr-randr --output "$output" --custom-mode 2048x1536@60Hz --scale 2
        sleep 0.8
        start_plate
        foot --app-id foot -T "$title1" -o colors.background=203040 sh "$runtime/titler.sh" "$runtime/t1" >"$runtime/foot3.log" 2>&1 &
        window=$!
        wait_log "task icon app_id=foot" 1 "no foot task button at scale 2"
        sleep 1.5
        hover $bx; sleep 1.4
        wait_log "task preview shown title=\"$title1\"" 1 "scale 2: hover card did not appear"
        sleep 0.5
        grim "$out/luna-task-preview-en-6-scale2-$tag.png"
        verify_card "$out/luna-task-preview-en-6-scale2-$tag.png" 2 $bx
        note "PASS scale 2: card painted at a 2x buffer (2048x1536 output), same logical placement"
        stop_plate
    fi
    note "luna-task-preview $TP_VARIANT PASS ($version)"
' sh "$config" "$runtime" "$native" "$out" "$clicker" "$labwc_bin" "$root"
