#!/usr/bin/env bash
# Disposable headless smoke test for the Rust session supervisor + PSS comparison.
set -euo pipefail

ROOT=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd -P)
BIN_DIR="$ROOT/components/riceplate-wayland/target/release"
[ -x "$BIN_DIR/riceplate-native" ] || { echo "Missing release riceplate-native" >&2; exit 1; }

WORK=$(mktemp -d)
cleanup() {
    if [ -n "${WORK:-}" ] && [ -d "$WORK" ]; then
        pkill -TERM -f "$WORK" 2>/dev/null || true
        sleep 0.2
        pkill -KILL -f "$WORK" 2>/dev/null || true
    fi
    for mnt in "$WORK"/*/rt/gvfs "$WORK"/*/rt/doc; do
        [ -e "$mnt" ] || continue
        fusermount3 -uz "$mnt" 2>/dev/null || fusermount -uz "$mnt" 2>/dev/null || true
    done
    sleep 0.1
    rm -rf -- "$WORK" 2>/dev/null || true
}
trap cleanup EXIT

run_case() {
    local mode=$1
    local case_dir="$WORK/$mode"
    local home="$case_dir/home"
    local rt="$case_dir/rt"
    mkdir -p "$home/.config" "$home/.local/share" "$home/.cache" "$rt"
    chmod 0700 "$home/.config" "$rt"

    env -u LABWC_PID -u WAYLAND_DISPLAY -u DISPLAY \
        HOME="$home" \
        XDG_CONFIG_HOME="$home/.config" \
        XDG_DATA_HOME="$home/.local/share" \
        XDG_CACHE_HOME="$home/.cache" \
        XDG_RUNTIME_DIR="$rt" \
        PATH="$BIN_DIR:$PATH" \
        WLR_BACKENDS=headless \
        WLR_RENDERER=pixman \
        RICEBOWL_DE_SUPERVISOR="$mode" \
        dbus-run-session -- bash -c '
set -euo pipefail
ROOT="'"$ROOT"'"
RT="'"$rt"'"
MODE="'"$mode"'"

python3 "$ROOT/launcher.py" de start --panel native --recipe meridian --nested >"$RT/session.log" 2>&1 &
SESS_PID=$!

for _ in $(seq 1 50); do
    if ls "$RT"/ricebowl-live-*.sock >/dev/null 2>&1; then
        break
    fi
    sleep 0.1
done
ls "$RT"/ricebowl-live-*.sock >/dev/null 2>&1 || { cat "$RT/session.log" >&2; exit 1; }

SOCK=$(ls "$RT"/ricebowl-live-*.sock | head -n 1)
WDISP=${SOCK##*ricebowl-live-}
WDISP=${WDISP%.sock}
export WAYLAND_DISPLAY="$WDISP"

STATUS=$(python3 -c "import json; from ricebowl.de import live; print(json.dumps(live.request(\"status\")))")
echo "[$MODE] initial status: $STATUS"
python3 -c "import json,sys; d=json.loads(sys.argv[1]); assert d[\"ok\"] and d[\"active\"]==\"meridian\"" "$STATUS"

if [ "$MODE" = "rust" ]; then
    if ! pgrep -f "riceplate-native --supervise-session $RT/" >/dev/null; then
        echo "Rust supervisor not running" >&2; exit 1
    fi
    SUP_PID=$(pgrep -f "riceplate-native --supervise-session $RT/" | head -n 1)
    SUP_PSS=$(awk "/^Pss:/ {print \$2}" "/proc/$SUP_PID/smaps_rollup")
    echo "[$MODE] supervisor PSS=${SUP_PSS} KiB (PID=$SUP_PID)"

    # Live switch -> reload-wallpaper -> restore
    python3 -c "from ricebowl.de import live, staging; h=staging._hash(\"xp-luna-columns\"); r=live.request(\"apply\", recipe=\"xp-luna-columns\", sha256=h); assert r[\"ok\"], r"
    ST2=$(python3 -c "import json; from ricebowl.de import live; print(json.dumps(live.request(\"status\")))")
    python3 -c "import json,sys; d=json.loads(sys.argv[1]); assert d[\"active\"]==\"xp-luna-columns\" and d[\"previous\"]==\"meridian\"" "$ST2"
    python3 -c "from ricebowl.de import live; r=live.request(\"reload-wallpaper\"); assert r[\"ok\"], r"
    python3 -c "from ricebowl.de import live; r=live.request(\"restore\"); assert r[\"ok\"], r"
    ST3=$(python3 -c "import json; from ricebowl.de import live; print(json.dumps(live.request(\"status\")))")
    python3 -c "import json,sys; d=json.loads(sys.argv[1]); assert d[\"active\"]==\"meridian\"" "$ST3"
    echo "[$MODE] live apply/reload-wallpaper/restore: OK"

    # Crash recovery: 1st kill -9 triggers auto-restore to previous, 2nd triggers Waybar rescue
    PANEL_PID=$(pgrep -P "$SUP_PID" -f "riceplate-native --recipe" | head -n 1)
    kill -9 "$PANEL_PID"
    sleep 1
    PANEL_PID2=$(pgrep -P "$SUP_PID" -f "riceplate-native --recipe" | head -n 1)
    kill -9 "$PANEL_PID2"
    for _ in $(seq 1 30); do
        ST4=$(python3 -c "import json; from ricebowl.de import live; print(json.dumps(live.request(\"status\")))" 2>/dev/null || true)
        if echo "$ST4" | grep -q "waybar-fallback"; then
            break
        fi
        sleep 0.2
    done
    echo "[$MODE] after crash status: $ST4"
    python3 -c "import json,sys; d=json.loads(sys.argv[1]); assert d[\"panel\"]==\"waybar-fallback\"" "$ST4"
else
    SUP_PID=$(pgrep -f "$ROOT/launcher.py de shell" | head -n 1)
    SUP_PSS=$(awk "/^Pss:/ {print \$2}" "/proc/$SUP_PID/smaps_rollup")
    echo "[$MODE] supervisor PSS=${SUP_PSS} KiB (PID=$SUP_PID)"
fi

# Clean logout (SESS_PID is labwc itself via os.execvp)
kill -TERM "$SESS_PID" 2>/dev/null || true
wait "$SESS_PID" || true
sleep 0.3
if ls "$RT"/ricebowl-live-*.sock >/dev/null 2>&1; then
    echo "[$MODE] stale live socket left behind" >&2
    exit 1
fi
if ls -d "$RT"/ricebowl-labwc-* >/dev/null 2>&1; then
    echo "[$MODE] stale labwc config dir left behind" >&2
    exit 1
fi
echo "[$MODE] clean logout: OK"
'
}

run_case rust
run_case python
echo "smoke_rust_supervisor: PASS"
