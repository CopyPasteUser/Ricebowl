#!/bin/sh
# Capture M2-3 Meridian skeleton evidence in a disposable headless labwc session:
#   - 1024x768 @ 1.0 light & dark
#   - 2560x1440 @ 1.6 light & dark
#   - `ricebowl de render --recipe meridian` preview
# Never touches the owner's ~/.config, ~/.local or running session.
set -eu

ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
OUT_DIR=${1:-"$ROOT/docs/evidence/meridian-2026-12-08"}
TARGET_DIR=${RICEBOWL_TARGET_DIR:-"$ROOT/components/riceplate-wayland/target"}
NATIVE="$TARGET_DIR/release/riceplate-native"

if [ ! -x "$NATIVE" ]; then
    echo "Missing native binary: $NATIVE" >&2
    exit 1
fi

for cmd in labwc wlr-randr grim swaybg python3; do
    if ! command -v "$cmd" >/dev/null 2>&1; then
        echo "Missing required tool: $cmd" >&2
        exit 1
    fi
done

mkdir -p "$OUT_DIR"
WORK=$(mktemp -d "${TMPDIR:-/tmp}/ricebowl-meridian-m2.XXXXXX")
LABWC_PID=""
SWAYBG_PID=""
PANEL_PID=""

cleanup() {
    for pid in "$PANEL_PID" "$SWAYBG_PID" "$LABWC_PID"; do
        if [ -n "$pid" ]; then
            kill "$pid" 2>/dev/null || true
            wait "$pid" 2>/dev/null || true
        fi
    done
    rm -rf "$WORK"
}
trap cleanup EXIT INT TERM

capture_case() {
    label=$1
    mode=$2
    scale=$3
    scheme=$4
    out_png=$5

    sub="$WORK/$label"
    mkdir -p "$sub/runtime" "$sub/home" "$sub/config/ricebowl"
    chmod 0700 "$sub/runtime" "$sub/home" "$sub/config" "$sub/config/ricebowl"

    if [ "$scheme" = "dark" ]; then
        printf '{"version":1,"mode":"dark"}\n' > "$sub/config/ricebowl/meridian-appearance.json"
        wp="$ROOT/assets/wallpapers/meridian-night.jpg"
    else
        printf '{"version":1,"mode":"light"}\n' > "$sub/config/ricebowl/meridian-appearance.json"
        wp="$ROOT/assets/wallpapers/meridian-day.jpg"
    fi
    chmod 0600 "$sub/config/ricebowl/meridian-appearance.json"

    LABWC_PID=""
    SWAYBG_PID=""
    PANEL_PID=""

    env -i \
        PATH="$PATH" \
        HOME="$sub/home" \
        XDG_CONFIG_HOME="$sub/config" \
        XDG_RUNTIME_DIR="$sub/runtime" \
        XDG_DATA_DIRS=/usr/local/share:/usr/share \
        LANG=C.UTF-8 \
        WLR_BACKENDS=headless \
        WLR_HEADLESS_OUTPUTS=1 \
        WLR_RENDERER=pixman \
        LABWC_UPDATE_ACTIVATION_ENV=0 \
        labwc --config-dir "$ROOT/ricebowl/de/resources/labwc" --startup true \
        >"$sub/labwc.log" 2>&1 &
    LABWC_PID=$!

    i=0
    while [ ! -S "$sub/runtime/wayland-0" ] && [ "$i" -lt 80 ]; do
        sleep 0.1
        i=$((i + 1))
    done
    [ -S "$sub/runtime/wayland-0" ] || { echo "labwc socket failed ($label)" >&2; exit 1; }

    out_name=""
    i=0
    while [ -z "$out_name" ] && [ "$i" -lt 40 ]; do
        out_name=$(XDG_RUNTIME_DIR="$sub/runtime" WAYLAND_DISPLAY=wayland-0 \
            wlr-randr 2>/dev/null | awk 'NR==1{print $1}') || true
        [ -n "$out_name" ] || sleep 0.1
        i=$((i + 1))
    done
    [ -n "$out_name" ] || { echo "wlr-randr failed ($label)" >&2; exit 1; }

    XDG_RUNTIME_DIR="$sub/runtime" WAYLAND_DISPLAY=wayland-0 \
        wlr-randr --output "$out_name" --custom-mode "$mode" --scale "$scale" >/dev/null 2>&1

    env -i \
        PATH="$PATH" \
        HOME="$sub/home" \
        XDG_RUNTIME_DIR="$sub/runtime" \
        WAYLAND_DISPLAY=wayland-0 \
        XDG_DATA_DIRS=/usr/local/share:/usr/share \
        swaybg --image "$wp" --mode fill >"$sub/swaybg.log" 2>&1 &
    SWAYBG_PID=$!

    env -i \
        PATH="$PATH" \
        HOME="$sub/home" \
        XDG_CONFIG_HOME="$sub/config" \
        XDG_RUNTIME_DIR="$sub/runtime" \
        WAYLAND_DISPLAY=wayland-0 \
        XDG_DATA_DIRS=/usr/local/share:/usr/share \
        LANG=C.UTF-8 \
        RICEBOWL_DE_NESTED=1 \
        "$NATIVE" --recipe meridian >"$sub/panel.log" 2>&1 &
    PANEL_PID=$!

    sleep 1.2
    kill -0 "$PANEL_PID" 2>/dev/null || { cat "$sub/panel.log" >&2; exit 1; }
    XDG_RUNTIME_DIR="$sub/runtime" WAYLAND_DISPLAY=wayland-0 grim "$out_png"

    for pid in "$PANEL_PID" "$SWAYBG_PID" "$LABWC_PID"; do
        kill "$pid" 2>/dev/null || true
        wait "$pid" 2>/dev/null || true
    done
    PANEL_PID=""
    SWAYBG_PID=""
    LABWC_PID=""
    echo "CAPTURED: $out_png"
}

capture_case "1024-light" "1024x768@60Hz" "1" "light" "$OUT_DIR/meridian-1024x768-light.png"
capture_case "1024-dark" "1024x768@60Hz" "1" "dark" "$OUT_DIR/meridian-1024x768-dark.png"
capture_case "2560-light" "2560x1440@60Hz" "1.6" "light" "$OUT_DIR/meridian-2560x1440-s1.6-light.png"
capture_case "2560-dark" "2560x1440@60Hz" "1.6" "dark" "$OUT_DIR/meridian-2560x1440-s1.6-dark.png"

# Also run the official `ricebowl de render` preview command with the built binary on PATH.
PREVIEW_OUT="$OUT_DIR/meridian-de-render-preview.png"
rm -f "$PREVIEW_OUT"
mkdir -p "$WORK/render-home" "$WORK/render-cfg"
chmod 0700 "$WORK/render-home" "$WORK/render-cfg"
env -i \
    PATH="$TARGET_DIR/release:$PATH" \
    HOME="$WORK/render-home" \
    XDG_CONFIG_HOME="$WORK/render-cfg" \
    XDG_DATA_DIRS=/usr/local/share:/usr/share \
    LANG=C.UTF-8 \
    python3 "$ROOT/launcher.py" de render --recipe meridian \
        --width 1366 --height 768 --scale 1.0 --output "$PREVIEW_OUT" --json
echo "CAPTURED: $PREVIEW_OUT"
