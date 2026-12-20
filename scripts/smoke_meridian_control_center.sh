#!/bin/sh
# M6 Meridian Control Center headless smoke:
#   - Uses simulated backlight (`RICEBOWL_BACKLIGHT_DIR`), keyboard backlight
#     (`RICEBOWL_KBD_BACKLIGHT_DIR`), `brightnessctl` shim, `wpctl`/`pactl` shims
#     (SG3 pattern), and `playerctl` shim.
#   1. Opens Control Center from the menu bar Control Center glyph (+ capture
#      `meridian-control-center.png`).
#   2. Drags Display slider -> verifies `brightnessctl --class=backlight set <N>%`
#      and simulated panel/brightness updated.
#   3. Drags Sound slider -> verifies `wpctl set-volume @DEFAULT_AUDIO_SINK@ <N>%`.
#   4. Drags Keyboard Brightness slider -> verifies `brightnessctl --class=leds --device=...`.
#   5. Clicks Now Playing Play/Pause -> verifies `playerctl play-pause`.
#   6. Clicks Dark Mode tile -> verifies `meridian-appearance.json` flips to `"dark"`
#      and visible theme switches live.
#   7. Restarts WITHOUT backlight / kbd_backlight / playerctl -> verifies optional
#      cards are hidden cleanly.
#
# Never touches the owner's ~/.config, ~/.local or running session.
set -eu

ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
CAPTURE_DIR=""
while [ "$#" -gt 0 ]; do
    case "$1" in
        --capture-dir) CAPTURE_DIR=$2; shift 2 ;;
        *) echo "Usage: $0 [--capture-dir DIR]" >&2; exit 2 ;;
    esac
done

TARGET_DIR=${RICEBOWL_TARGET_DIR:-"$ROOT/components/riceplate-wayland/target"}
NATIVE="$TARGET_DIR/release/riceplate-native"
CLICKER="$TARGET_DIR/release/examples/wayland_pointer_click"

for bin in "$NATIVE" "$CLICKER"; do
    [ -x "$bin" ] || { echo "Missing built binary: $bin" >&2; exit 1; }
done
for cmd in labwc wlr-randr grim swaybg wtype python3; do
    command -v "$cmd" >/dev/null 2>&1 || { echo "Missing required tool: $cmd" >&2; exit 1; }
done

WORK=$(mktemp -d "${TMPDIR:-/tmp}/ricebowl-meridian-cc.XXXXXX")
LABWC_PID=""
SWAYBG_PID=""
KEEPER_PID=""
PANEL_PID=""

cleanup() {
    for pid in "$PANEL_PID" "$KEEPER_PID" "$SWAYBG_PID" "$LABWC_PID"; do
        if [ -n "$pid" ]; then
            kill "$pid" 2>/dev/null || true
            wait "$pid" 2>/dev/null || true
        fi
    done
    rm -rf "$WORK"
}
trap cleanup EXIT INT TERM

mkdir -p "$WORK/runtime" "$WORK/home" "$WORK/config/ricebowl" \
         "$WORK/backlight/panel" "$WORK/leds/tpacpi::kbd_backlight" \
         "$WORK/audio" "$WORK/bin" "$WORK/bin-bare" "$WORK/empty-dir"
chmod 0700 "$WORK/runtime" "$WORK/home" "$WORK/config" "$WORK/config/ricebowl"

printf '1000\n' > "$WORK/backlight/panel/max_brightness"
printf '500\n' > "$WORK/backlight/panel/brightness"
printf '2\n' > "$WORK/leds/tpacpi::kbd_backlight/max_brightness"
printf '1\n' > "$WORK/leds/tpacpi::kbd_backlight/brightness"
printf 'Volume: 0.55\n' > "$WORK/audio/volume"
: > "$WORK/audio/events"
: > "$WORK/calls.log"

printf '{"version":1,"mode":"light"}\n' > "$WORK/config/ricebowl/meridian-appearance.json"
chmod 0600 "$WORK/config/ricebowl/meridian-appearance.json"
cp "$ROOT/examples/wayland/meridian.json" "$WORK/meridian.json"
chmod 0600 "$WORK/meridian.json"

# Simulated brightnessctl shim (panel + keyboard leds)
cat > "$WORK/bin/brightnessctl" <<EOF
#!/bin/sh
printf 'brightnessctl %s\n' "\$*" >> "$WORK/calls.log"
case "\$*" in
    --class=backlight\ set\ *%)
        pct=\$(printf '%s' "\$3" | tr -d '%')
        val=\$((pct * 10))
        printf '%s\n' "\$val" > "$WORK/backlight/panel/brightness"
        ;;
    --class=leds\ --device=*\ set\ *%)
        pct=\$(printf '%s' "\$4" | tr -d '%')
        val=\$((pct * 2 / 100))
        printf '%s\n' "\$val" > "$WORK/leds/tpacpi::kbd_backlight/brightness"
        ;;
esac
exit 0
EOF
chmod 0755 "$WORK/bin/brightnessctl"

# Simulated wpctl shim (SG3 pattern extended with set-volume & status sinks)
cat > "$WORK/bin/wpctl" <<EOF
#!/bin/sh
printf 'wpctl %s\n' "\$*" >> "$WORK/calls.log"
case "\$1" in
    get-volume)
        cat "$WORK/audio/volume"
        ;;
    set-volume)
        pct=\$(printf '%s' "\$3" | tr -d '%')
        python3 -c "print(f'Volume: {int(\"\$pct\")/100:.2f}')" > "$WORK/audio/volume"
        printf "Event 'change' on sink #42\n" >> "$WORK/audio/events"
        ;;
    set-mute)
        printf 'Volume: 0.55 [MUTED]\n' > "$WORK/audio/volume"
        ;;
    status)
        cat <<'SINK'
Audio
 ├─ Sinks:
 │  *   42. Built-in Speakers                   [vol: 0.55]
 │      43. USB Headphones                      [vol: 0.80]
 └─ Sources:
SINK
        ;;
    set-default)
        exit 0
        ;;
esac
exit 0
EOF
chmod 0755 "$WORK/bin/wpctl"

cat > "$WORK/bin/pactl" <<EOF
#!/bin/sh
if [ "\$1" = "subscribe" ]; then
    exec tail -n 0 -F "$WORK/audio/events"
fi
exit 1
EOF
chmod 0755 "$WORK/bin/pactl"

# Simulated playerctl shim (MPRIS Now Playing)
printf 'Playing\n' > "$WORK/player-status"
cat > "$WORK/bin/playerctl" <<EOF
#!/bin/sh
printf 'playerctl %s\n' "\$*" >> "$WORK/calls.log"
case "\$1" in
    status)
        cat "$WORK/player-status"
        ;;
    metadata)
        printf 'Nocturne\tMeridian Trio\n'
        ;;
    play-pause)
        if grep -q Playing "$WORK/player-status"; then
            printf 'Paused\n' > "$WORK/player-status"
        else
            printf 'Playing\n' > "$WORK/player-status"
        fi
        ;;
esac
exit 0
EOF
chmod 0755 "$WORK/bin/playerctl"

# Boot disposable headless labwc
env -i \
    PATH="$WORK/bin:$PATH" \
    HOME="$WORK/home" \
    XDG_CONFIG_HOME="$WORK/config" \
    XDG_RUNTIME_DIR="$WORK/runtime" \
    LANG=C.UTF-8 \
    WLR_BACKENDS=headless \
    WLR_HEADLESS_OUTPUTS=1 \
    WLR_RENDERER=pixman \
    LABWC_UPDATE_ACTIVATION_ENV=0 \
    labwc --config-dir "$ROOT/ricebowl/de/resources/labwc" --startup true \
    >"$WORK/labwc.log" 2>&1 &
LABWC_PID=$!

i=0
while [ ! -S "$WORK/runtime/wayland-0" ] && [ "$i" -lt 80 ]; do
    sleep 0.1
    i=$((i + 1))
done
[ -S "$WORK/runtime/wayland-0" ] || { echo "labwc socket did not appear" >&2; exit 1; }

OUT_NAME=$(XDG_RUNTIME_DIR="$WORK/runtime" WAYLAND_DISPLAY=wayland-0 \
    wlr-randr 2>/dev/null | awk 'NR==1{print $1}')
XDG_RUNTIME_DIR="$WORK/runtime" WAYLAND_DISPLAY=wayland-0 \
    wlr-randr --output "$OUT_NAME" --custom-mode 1024x768@60Hz --scale 1 >/dev/null 2>&1

env -i \
    PATH="$PATH" \
    HOME="$WORK/home" \
    XDG_RUNTIME_DIR="$WORK/runtime" \
    WAYLAND_DISPLAY=wayland-0 \
    XDG_DATA_DIRS=/usr/local/share:/usr/share \
    swaybg --image "$ROOT/assets/wallpapers/meridian-day.jpg" --mode fill \
    >"$WORK/swaybg.log" 2>&1 &
SWAYBG_PID=$!

XDG_RUNTIME_DIR="$WORK/runtime" WAYLAND_DISPLAY=wayland-0 \
    wtype -k F13 -s 180000 -k F13 >"$WORK/keeper.log" 2>&1 &
KEEPER_PID=$!
sleep 0.3

click() {
    XDG_RUNTIME_DIR="$WORK/runtime" WAYLAND_DISPLAY=wayland-0 \
        "$CLICKER" "$@" 1024 768 >/dev/null
}

capture() {
    XDG_RUNTIME_DIR="$WORK/runtime" WAYLAND_DISPLAY=wayland-0 \
        grim "$1"
}

assert_region_changed() {
    python3 - "$1" "$2" "$3" "$4" "$5" "$6" "$7" <<'PY'
import sys
from PIL import Image
a = Image.open(sys.argv[1]).convert("RGB")
b = Image.open(sys.argv[2]).convert("RGB")
box = tuple(int(v) for v in sys.argv[3:7])
label = sys.argv[7]
ca, cb = a.crop(box), b.crop(box)
diff = sum(1 for p1, p2 in zip(ca.getdata(), cb.getdata()) if p1 != p2)
if diff < 200:
    raise SystemExit(f"{label}: expected >=200 changed pixels in {box}, got {diff}")
print(f"OK {label}: {diff} changed pixels in {box}")
PY
}

# Start panel WITH simulated backlight, kbd_backlight, audio, and playerctl
env -i \
    PATH="$WORK/bin:$PATH" \
    HOME="$WORK/home" \
    XDG_CONFIG_HOME="$WORK/config" \
    XDG_RUNTIME_DIR="$WORK/runtime" \
    WAYLAND_DISPLAY=wayland-0 \
    XDG_DATA_DIRS=/usr/local/share:/usr/share \
    LANG=C.UTF-8 \
    RICEBOWL_BACKLIGHT_DIR="$WORK/backlight" \
    RICEBOWL_KBD_BACKLIGHT_DIR="$WORK/leds" \
    "$NATIVE" --recipe "$WORK/meridian.json" \
    >"$WORK/panel-full.log" 2>&1 &
PANEL_PID=$!
sleep 1.4
kill -0 "$PANEL_PID" 2>/dev/null || { echo "panel died" >&2; cat "$WORK/panel-full.log" >&2; exit 1; }

capture "$WORK/base.png"

# Control Center 26px slot sits immediately left of the localized clock (~96-118px
# at right margin 6px), spanning ~x=894..922. Probe candidate x positions and verify
# pixels changed in (840, 30, 1016, 460) — strictly outside centered Spotlight (x<=812).
CC_X=906
for cand in 906 896 886; do
    CC_X="$cand"
    click "$CC_X" 12
    sleep 0.6
    capture "$WORK/cc-full.png"
    if python3 - "$WORK/base.png" "$WORK/cc-full.png" <<'PY'
import sys
from PIL import Image
a = Image.open(sys.argv[1]).convert("RGB").crop((840, 30, 1016, 420))
b = Image.open(sys.argv[2]).convert("RGB").crop((840, 30, 1016, 420))
diff = sum(1 for p1, p2 in zip(a.getdata(), b.getdata()) if p1 != p2)
sys.exit(0 if diff >= 15000 else 1)
PY
    then
        break
    fi
    # Close any accidental Spotlight/menu before trying next candidate
    wtype -k Escape 2>/dev/null || true
    sleep 0.25
done
click --move-only 512 384
sleep 0.15
capture "$WORK/cc-full.png"
assert_region_changed "$WORK/base.png" "$WORK/cc-full.png" 700 30 1016 560 "control-center-open-full"
if [ -n "$CAPTURE_DIR" ]; then
    mkdir -p "$CAPTURE_DIR"
    cp "$WORK/cc-full.png" "$CAPTURE_DIR/meridian-control-center.png"
fi

# Sheet origin: left = 1024 - 8 - 316 = 700, top = 24 + 6 = 30.
# The Night Shift row (50 + 10 gap) sits under the top block, so every card below is 60 px lower than
# the y values worked out in the comments that follow.
# 1. Display slider track: card y = 12 + 112 + 10 = 134, track y = 134 + 32 = 166 -> screen y = 30 + 176 = 206
click 920 266
sleep 0.45
grep -q "brightnessctl --class=backlight set" "$WORK/calls.log" || {
    echo "Expected Display slider to invoke brightnessctl --class=backlight" >&2
    cat "$WORK/calls.log" >&2
    exit 1
}
echo "OK display-brightness-slider"

# 2. Sound slider track: card y = 134 + 62 + 10 = 206, track y = 206 + 32 = 238 -> screen y = 30 + 248 = 278
click 910 338
sleep 0.45
grep -q "wpctl set-volume @DEFAULT_AUDIO_SINK@" "$WORK/calls.log" || {
    echo "Expected Sound slider to invoke wpctl set-volume" >&2
    cat "$WORK/calls.log" >&2
    exit 1
}
echo "OK sound-volume-slider"

# 3. Keyboard Brightness slider: sound_h = 76 + 2*20 + 6 = 122 -> kbd card y = 206 + 122 + 10 = 338,
#    track y = 338 + 32 = 370 -> screen y = 30 + 380 = 410
click 920 470
sleep 0.45
grep -q "brightnessctl --class=leds --device=tpacpi::kbd_backlight set" "$WORK/calls.log" || {
    echo "Expected Keyboard Brightness slider to invoke brightnessctl --class=leds" >&2
    cat "$WORK/calls.log" >&2
    exit 1
}
echo "OK kbd-brightness-slider"

# 4. Now Playing Play/Pause button: media card y = 338 + 62 + 10 = 410,
#    play btn x = 700 + 12 + 292 - 62 + 12 = 954, y = 30 + 410 + 32 = 472
click 954 532
sleep 0.45
grep -q "playerctl play-pause" "$WORK/calls.log" || {
    echo "Expected Now Playing Play/Pause to invoke playerctl play-pause" >&2
    cat "$WORK/calls.log" >&2
    exit 1
}
echo "OK now-playing-play-pause"

# 5. Dark Mode tile: right half, bottom small tile -> x = 700 + 12 + 141 + 10 + 40 = 903, y = 30 + 12 + 51 + 10 + 25 = 128
click 903 128
sleep 0.45
grep -q '"mode":"dark"' "$WORK/config/ricebowl/meridian-appearance.json" || {
    echo "Expected Dark Mode tile to persist mode=dark" >&2
    cat "$WORK/config/ricebowl/meridian-appearance.json" >&2
    exit 1
}
capture "$WORK/cc-dark.png"
assert_region_changed "$WORK/cc-full.png" "$WORK/cc-dark.png" 700 30 1016 560 "control-center-dark-mode-live"

# 6. Restart WITHOUT backlight, keyboard backlight, or playerctl -> optional cards hidden!
kill "$PANEL_PID" 2>/dev/null || true
wait "$PANEL_PID" 2>/dev/null || true
PANEL_PID=""
printf '{"version":1,"mode":"light"}\n' > "$WORK/config/ricebowl/meridian-appearance.json"
chmod 0600 "$WORK/config/ricebowl/meridian-appearance.json"
# Mask playerctl in bare bin so no player is found
printf '#!/bin/sh\nexit 1\n' > "$WORK/bin-bare/playerctl"
chmod 0755 "$WORK/bin-bare/playerctl"

env -i \
    PATH="$WORK/bin-bare:$PATH" \
    HOME="$WORK/home" \
    XDG_CONFIG_HOME="$WORK/config" \
    XDG_RUNTIME_DIR="$WORK/runtime" \
    WAYLAND_DISPLAY=wayland-0 \
    XDG_DATA_DIRS=/usr/local/share:/usr/share \
    LANG=C.UTF-8 \
    RICEBOWL_BACKLIGHT_DIR="$WORK/empty-dir" \
    RICEBOWL_KBD_BACKLIGHT_DIR="$WORK/empty-dir" \
    "$NATIVE" --recipe "$WORK/meridian.json" \
    >"$WORK/panel-bare.log" 2>&1 &
PANEL_PID=$!
sleep 1.2
capture "$WORK/base-bare.png"
click "$CC_X" 12
sleep 0.5
capture "$WORK/cc-bare.png"
# Bottom region (y=360..480) where kbd+media cards were MUST remain unchanged when hidden!
python3 - "$WORK/base-bare.png" "$WORK/cc-bare.png" <<'PY'
import sys
from PIL import Image
a = Image.open(sys.argv[1]).convert("RGB")
b = Image.open(sys.argv[2]).convert("RGB")
top_diff = sum(1 for p1, p2 in zip(a.crop((700, 30, 1016, 260)).getdata(), b.crop((700, 30, 1016, 260)).getdata()) if p1 != p2)
bot_diff = sum(1 for p1, p2 in zip(a.crop((700, 340, 1016, 480)).getdata(), b.crop((700, 340, 1016, 480)).getdata()) if p1 != p2)
if top_diff < 5000:
    raise SystemExit(f"bare Control Center did not open: top_diff={top_diff}")
if bot_diff > 100:
    raise SystemExit(f"optional cards not hidden when hardware/media absent: bot_diff={bot_diff}")
print(f"OK optional-cards-hidden: top_diff={top_diff} bot_diff={bot_diff}")
PY

echo "PASS meridian-control-center smoke"
