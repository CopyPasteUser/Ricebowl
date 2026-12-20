#!/bin/sh
# Meridian M1-4: real headless labwc + virtual pointer smoke proving that a
# schema v14 recipe with a top bar (24 px, all outputs) and a bottom bar
# (40 px, primary output) renders BOTH bars and BOTH receive and dispatch real
# pointer clicks. Only processes started here are stopped; no host config touched.
set -eu
root=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd -P)
native="$root/components/riceplate-wayland/target/release/riceplate-native"
clicker="$root/components/riceplate-wayland/target/release/examples/wayland_pointer_click"
test -x "$native" && test -x "$clicker" || { echo 'Build native RicePlate first' >&2; exit 1; }
labwc_bin=${LABWC_BIN:-$(command -v labwc)} || { echo 'labwc is required' >&2; exit 1; }
for tool in grim wlr-randr python3; do
    command -v "$tool" >/dev/null || { echo "$tool is required" >&2; exit 1; }
done

out=${1:-"$root/dist/riceplate-native-preview"}
mkdir -p "$out"
runtime=$(mktemp -d -t ricebowl-multi-bar-XXXXXXXX)
chmod 0700 "$runtime"
mkdir -p "$runtime/config" "$runtime/home" "$runtime/labwc" "$runtime/mock-bin"
chmod 0700 "$runtime/config" "$runtime/home" "$runtime/labwc" "$runtime/mock-bin"

cat > "$runtime/mock-bin/ricebowl" <<'SH'
#!/bin/sh
printf 'ricebowl %s\n' "$*" >> "$XDG_RUNTIME_DIR/calls"
SH
chmod 0700 "$runtime/mock-bin/ricebowl"
: > "$runtime/calls"

export XDG_RUNTIME_DIR="$runtime"
export XDG_CONFIG_HOME="$runtime/config"
export HOME="$runtime/home"
export LC_ALL=C.UTF-8 LANG=C.UTF-8
export WLR_BACKENDS=headless WLR_HEADLESS_OUTPUTS=1 WLR_RENDERER=pixman
export RICEBOWL_DE_NESTED=1 RICEBOWL_DE_TRACE_BARS=1 RICEBOWL_DE_TRACE_MENU=1
export PATH="$runtime/mock-bin:$root/components/riceplate-wayland/target/release:/usr/local/bin:/usr/bin:/bin"

python3 - "$root" "$runtime/multi-bar.json" <<'PY'
import json, os, sys
from pathlib import Path
root, dest = Path(sys.argv[1]), Path(sys.argv[2])
sys.path.insert(0, str(root))
from ricebowl.de import recipes
base = json.loads((root / "examples/wayland/xp-luna-columns.json").read_text(encoding="utf-8"))
base["schema_version"] = 14
base["id"] = "multi-bar-smoke"
base["name"] = "Multi Bar Smoke"
base["colors"] = {"background": "#2c3e50", "foreground": "#ffffff", "active": "#3498db"}
base["shell"] = {"profile": "meridian", "features": []}
base["bars"] = [
    {
        "id": "top-bar",
        "edge": "top",
        "height": 24,
        "exclusive_zone": 24,
        "outputs": "all",
        "layout": {
            "start": [{"type": "action", "id": "settings", "label": "TopBtn"}],
            "center": [],
            "end": [{"type": "widget", "id": "clock"}],
        },
    },
    {
        "id": "bottom-bar",
        "edge": "bottom",
        "height": 40,
        "exclusive_zone": 40,
        "outputs": "primary",
        "layout": {
            "start": [{"type": "widget", "id": "launcher"}],
            "center": [{"type": "widget", "id": "tasks"}],
            "end": [{"type": "action", "id": "terminal", "label": "BotBtn"}],
        },
    },
]
payload = (json.dumps(base, indent=2) + "\n").encode("utf-8")
parsed = recipes.parse(payload)
assert len(parsed.effective_bars) == 2
dest.write_bytes(payload)
os.chmod(dest, 0o600)
PY

dbus-run-session -- sh -eu -c '
    runtime=$1; native=$2; clicker=$3; labwc_bin=$4; out=$5
    compositor=; plate=
    cleanup() {
        for pid in "$plate" "$compositor"; do
            if [ -n "$pid" ]; then kill "$pid" 2>/dev/null || :; fi
        done
        for pid in "$plate" "$compositor"; do
            if [ -n "$pid" ]; then wait "$pid" 2>/dev/null || :; fi
        done
    }
    trap cleanup EXIT
    fail() {
        echo "multi-bar smoke: $1" >&2
        sed -n "1,80p" "$runtime/native.log" >&2 || :
        grim "$out/multi-bar-failure.png" 2>/dev/null || :
        exit 1
    }
    "$labwc_bin" --config-dir "$runtime/labwc" >"$runtime/labwc.log" 2>&1 &
    compositor=$!
    n=0
    while [ "$n" -lt 40 ] && [ ! -S "$runtime/wayland-0" ]; do
        kill -0 "$compositor" 2>/dev/null || { cat "$runtime/labwc.log" >&2; fail "labwc exited"; }
        sleep 0.25; n=$((n + 1))
    done
    test -S "$runtime/wayland-0" || fail "no labwc socket"
    export WAYLAND_DISPLAY=wayland-0
    output=$(wlr-randr | sed -n "1s/[[:space:]].*//p")
    wlr-randr --output "$output" --custom-mode 1024x768@60Hz --scale 1
    sleep 0.5

    "$native" --recipe "$runtime/multi-bar.json" >"$runtime/native.log" 2>&1 &
    plate=$!
    sleep 1.6
    kill -0 "$plate" 2>/dev/null || fail "riceplate-native exited early"

    grim "$runtime/dual-bars.png"
    cp "$runtime/dual-bars.png" "$out/multi-bar-smoke.png"

    # Verify BOTH top bar (y=0..24) and bottom bar (y=728..768) rendered non-black background.
    python3 - "$runtime/dual-bars.png" <<'"'"'PY'"'"'
import sys
from PIL import Image
img = Image.open(sys.argv[1]).convert("RGB")
assert img.size == (1024, 768), img.size
top_px = img.getpixel((512, 12))
mid_px = img.getpixel((512, 384))
bot_px = img.getpixel((512, 748))
def near(px, target):
    return all(abs(a - b) <= 16 for a, b in zip(px, target))
assert near(top_px, (0x2c, 0x3e, 0x50)), f"top bar not painted: {top_px}"
assert near(bot_px, (0x2c, 0x3e, 0x50)), f"bottom bar not painted: {bot_px}"
assert mid_px == (0, 0, 0), f"middle should be empty desktop: {mid_px}"
PY

    # Click top bar action button ("TopBtn" at x=36, y=12).
    "$clicker" --move-only 36 12 1024 768 >/dev/null; sleep 0.2
    "$clicker" 36 12 1024 768 >/dev/null; sleep 0.6
    grep -q "bar=top-bar .*hit=Some(Action(" "$runtime/native.log" \
        || fail "top-bar click did not hit TopBtn action"
    grep -q "ricebowl de settings" "$runtime/calls" \
        || fail "top-bar settings action did not launch"

    # Click bottom bar launcher button (x=40, y=748).
    "$clicker" --move-only 40 748 1024 768 >/dev/null; sleep 0.2
    "$clicker" 40 748 1024 768 >/dev/null; sleep 0.6
    grep -q "bar=bottom-bar .*hit=Some(Launcher)" "$runtime/native.log" \
        || fail "bottom-bar click did not hit Launcher"
    grep -q "menu trace show Some" "$runtime/native.log" \
        || fail "bottom-bar Launcher click did not open native menu"

    kill -0 "$plate" 2>/dev/null || fail "riceplate-native crashed during clicks"
    echo "multi-bar: top bar (24px) + bottom bar (40px) rendered and both handled real clicks PASS"
' sh "$runtime" "$native" "$clicker" "$labwc_bin" "$out"

rm -r -- "$runtime"
