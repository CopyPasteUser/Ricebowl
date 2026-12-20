#!/bin/sh
# Meridian M0-1 / Gate G-LUNA: deterministic XP Luna reference frames in a
# disposable headless labwc session (fixed clock, fixed battery/backlight/audio/
# app fixtures, private D-Bus + fake logind, no network, no host config touched).
#
# Captures 8 states at both 1024x768@1 and 2560x1440@1.6 (16 PNGs):
#   01-desktop, 02-start-menu, 03-all-programs, 04-task-menu,
#   05-volume-card, 06-power-card, 07-logoff-dialog, 08-lock-scene
#
# Usage:
#   sh scripts/capture_luna_reference.sh --output DIR
#   sh scripts/capture_luna_reference.sh --verify REF_DIR
set -eu

mode=
target=
while [ "$#" -gt 0 ]; do
    case "$1" in
        --output|--verify)
            [ "$#" -ge 2 ] || { echo "missing argument for $1" >&2; exit 2; }
            mode=$1; target=$2; shift 2 ;;
        *)
            echo "usage: $0 (--output DIR | --verify REF_DIR)" >&2; exit 2 ;;
    esac
done
[ -n "$mode" ] && [ -n "$target" ] || { echo "usage: $0 (--output DIR | --verify REF_DIR)" >&2; exit 2; }

root=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd -P)
native="$root/components/riceplate-wayland/target/release/riceplate-native"
clicker="$root/components/riceplate-wayland/target/release/examples/wayland_pointer_click"
test -x "$native" && test -x "$clicker" || { echo 'Build native RicePlate first' >&2; exit 1; }
labwc_bin=${LABWC_BIN:-$(command -v labwc)} || { echo 'labwc is required' >&2; exit 1; }
for tool in grim wlr-randr wtype foot swaybg cc dbus-daemon dbus-run-session sha256sum python3; do
    command -v "$tool" >/dev/null || { echo "$tool is required" >&2; exit 1; }
done

runtime=$(mktemp -d -t ricebowl-luna-ref-XXXXXXXX)
chmod 0700 "$runtime"
if [ "$mode" = "--output" ]; then
    mkdir -p "$target"
    outdir=$(CDPATH='' cd -- "$target" && pwd -P)
else
    test -f "$target/SHA256SUMS" || { echo "Missing $target/SHA256SUMS" >&2; rm -r -- "$runtime"; exit 1; }
    refdir=$(CDPATH='' cd -- "$target" && pwd -P)
    outdir="$runtime/captured"
    mkdir -p "$outdir"
fi

mkdir -p "$runtime/config" "$runtime/home/Desktop" \
    "$runtime/home/Documents" "$runtime/home/Pictures" "$runtime/home/Music" \
    "$runtime/data/applications" "$runtime/data/icons/hicolor/32x32/apps" \
    "$runtime/mock-bin" "$runtime/power_supply/BAT0" "$runtime/backlight/panel"
chmod 0700 "$runtime/config" "$runtime/home" "$runtime/data" "$runtime/mock-bin" \
    "$runtime/power_supply" "$runtime/backlight"

printf 'XDG_DESKTOP_DIR="%s/home/Desktop"\n' "$runtime" > "$runtime/config/user-dirs.dirs"

# Compile test-only LD_PRELOAD shims (fixed wall clock + fixed battery sysfs).
cc -shared -fPIC -o "$runtime/fixed_clock.so" "$root/scripts/fixed_clock_shim.c" -ldl
cc -shared -fPIC -o "$runtime/fixed_power.so" "$root/scripts/fixed_power_shim.c" -ldl

# Fixed battery fixture: 75%, Discharging, 3 hr 0 min remaining.
printf 'Battery\n'  > "$runtime/power_supply/BAT0/type"
printf '1\n'        > "$runtime/power_supply/BAT0/present"
printf 'System\n'   > "$runtime/power_supply/BAT0/scope"
printf 'Discharging\n' > "$runtime/power_supply/BAT0/status"
printf '75\n'       > "$runtime/power_supply/BAT0/capacity"
printf '30000000\n' > "$runtime/power_supply/BAT0/energy_now"
printf '40000000\n' > "$runtime/power_supply/BAT0/energy_full"
printf '10000000\n' > "$runtime/power_supply/BAT0/power_now"

# Fixed backlight fixture: 60%.
printf '1000\n' > "$runtime/backlight/panel/max_brightness"
printf '600\n'  > "$runtime/backlight/panel/brightness"

# Fixed fixture applications and icons (deterministic Start menu / All Programs / foot icon).
app() { # id name categories
    printf '[Desktop Entry]\nType=Application\nName=%s\nExec=true\nCategories=%s\n' "$2" "$3" \
        > "$runtime/data/applications/$1.desktop"
}
app ref-notes 'Reference Notes' 'Utility;TextEditor;'
printf 'Icon=ref-notes\n' >> "$runtime/data/applications/ref-notes.desktop"
app ref-calc 'Reference Calculator' 'Utility;Calculator;'
app ref-browser 'Reference Browser' 'Network;WebBrowser;'
app ref-mail 'Reference Mail' 'Network;Email;'
app ref-player 'Reference Player' 'AudioVideo;Player;'
app ref-chess 'Reference Chess' 'Game;BoardGame;'
printf '[Default Applications]\nx-scheme-handler/http=ref-browser.desktop\nx-scheme-handler/mailto=ref-mail.desktop\n' \
    > "$runtime/config/mimeapps.list"

python3 - "$runtime/data/icons/hicolor/32x32/apps" <<'PY'
import struct, sys, zlib
from pathlib import Path

def write_png(path: Path, left_rgb: bytes, right_rgb: bytes) -> None:
    def chunk(kind: bytes, data: bytes) -> bytes:
        body = kind + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body) & 0xffffffff)
    rows = b"".join(b"\x00" + (left_rgb * 16 + right_rgb * 16) for _ in range(32))
    png = (b"\x89PNG\r\n\x1a\n"
           + chunk(b"IHDR", struct.pack(">IIBBBBB", 32, 32, 8, 2, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(rows))
           + chunk(b"IEND", b""))
    path.write_bytes(png)

icons = Path(sys.argv[1])
write_png(icons / "ref-notes.png", b"\x2a\x68\xc4", b"\xe8\xb0\x24")
write_png(icons / "foot.png", b"\x20\x30\x40", b"\x5c\xa8\xe6")
PY

cat > "$runtime/data/recently-used.xbel" <<'XBEL'
<?xml version="1.0" encoding="UTF-8"?>
<xbel version="1.0" xmlns:bookmark="http://www.freedesktop.org/standards/desktop-bookmarks">
  <bookmark href="file:///tmp/ref/Quarterly%20Report.odt" added="2026-11-20T10:00:00Z" modified="2026-11-20T10:00:00Z" visited="2026-11-20T10:00:00Z"/>
  <bookmark href="file:///tmp/ref/holiday.png" added="2026-11-28T10:00:00Z" modified="2026-11-28T10:00:00Z" visited="2026-11-28T10:00:00Z"/>
</xbel>
XBEL

# Fixed audio / network / backlight / session shims (no real audio/network/logind touched).
: > "$runtime/audio-events"
cat > "$runtime/mock-bin/wpctl" <<'SH'
#!/bin/sh
case "$*" in
    "get-volume @DEFAULT_AUDIO_SINK@")
        printf 'Volume: 0.65\n' ;;
    "status")
        cat <<'EOF'
Audio
 ├─ Sinks:
 │  *   42. Built-in Speakers                   [vol: 0.65]
 │      43. Headphones                          [vol: 0.50]
 │
 └─ Sources:
EOF
        ;;
    *) exit 64 ;;
esac
SH
cat > "$runtime/mock-bin/pactl" <<'SH'
#!/bin/sh
case "$*" in
    subscribe) exec tail -n 0 -F "$XDG_RUNTIME_DIR/audio-events" ;;
    *) exit 64 ;;
esac
SH
cat > "$runtime/mock-bin/nmcli" <<'SH'
#!/bin/sh
case "$*" in
    "--wait 1 -t -f STATE general") printf 'disconnected\n' ;;
    "--wait 1 radio wifi") printf 'disabled\n' ;;
    *) exit 1 ;;
esac
SH
cat > "$runtime/mock-bin/bluetoothctl" <<'SH'
#!/bin/sh
exit 1
SH
cat > "$runtime/mock-bin/brightnessctl" <<'SH'
#!/bin/sh
exit 0
SH
cat > "$runtime/mock-bin/gio" <<'SH'
#!/bin/sh
exit 0
SH
cat > "$runtime/mock-bin/ricebowl" <<'SH'
#!/bin/sh
exit 0
SH
chmod 0700 "$runtime/mock-bin/"*

# Clean environment: never inherit host RICEBOWL_* or locale variables.
export XDG_RUNTIME_DIR="$runtime"
export XDG_CONFIG_HOME="$runtime/config"
export HOME="$runtime/home"
export XDG_DESKTOP_DIR="$runtime/home/Desktop"
export XDG_DATA_HOME="$runtime/data"
export XDG_DATA_DIRS="$runtime/data"
export LC_ALL=C.UTF-8
export LANG=C.UTF-8
export LANGUAGE=en
export TZ=UTC
export USER=xpuser
export WLR_BACKENDS=headless
export WLR_HEADLESS_OUTPUTS=1
export WLR_RENDERER=pixman
export RICEBOWL_DE_NESTED=0
export RICEBOWL_DE_TRACE_MENU=1
export RICEBOWL_DE_TRACE_TRAY=1
export RICEBOWL_DE_TRACE_WINDOWS=1
export RICEBOWL_DE_TRACE_DESKTOP=1
export RICEBOWL_DE_TRACE_ICONS=1
export RICEBOWL_DE_TRACE_SCALE=1
export RICEBOWL_BACKLIGHT_DIR="$runtime/backlight"
export RICEBOWL_TEST_FIXED_EPOCH=1796466600
export RICEBOWL_TEST_POWER_SUPPLY_DIR="$runtime/power_supply"
export PATH="$runtime/mock-bin:$root/components/riceplate-wayland/target/release:/usr/local/bin:/usr/bin:/bin"
unset RICEBOWL_START_FONT RICEBOWL_SYSTEM_FONT_FALLBACK RICEBOWL_DE_SCREEN_READER RICEBOWL_LUNA_NOTIFICATION_ICON || :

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
(runtime / "config-path").write_text(str(config), encoding="utf-8")
wp = recipes.wallpaper_path(rice)
(runtime / "wallpaper-path").write_text(str(wp) if wp and wp.is_file() else "", encoding="utf-8")
PY
config=$(cat "$runtime/config-path")
wallpaper=$(cat "$runtime/wallpaper-path")
export RICEBOWL_DE_SESSION_CONFIG="$config"

dbus-run-session -- sh -eu -c '
    config=$1; runtime=$2; native=$3; outdir=$4; clicker=$5; labwc_bin=$6; root=$7; wallpaper=$8
    bus=; fixture=; compositor=; bg=; plate=; window=; keeper=
    cleanup() {
        for pid in "$window" "$plate" "$bg" "$keeper" "$compositor" "$fixture" "$bus"; do
            if [ -n "$pid" ]; then kill "$pid" 2>/dev/null || :; fi
        done
        for pid in "$window" "$plate" "$bg" "$keeper" "$compositor" "$fixture" "$bus"; do
            if [ -n "$pid" ]; then wait "$pid" 2>/dev/null || :; fi
        done
    }
    trap cleanup EXIT

    fail() {
        echo "capture_luna_reference: $1" >&2
        sed -n "1,80p" "$runtime/native.log" >&2 || :
        exit 1
    }
    count_log() { grep -c -- "$1" "$runtime/native.log" 2>/dev/null || :; }
    wait_log() { # pattern min-count message
        n=0
        while [ "$(count_log "$1")" -lt "$2" ] && [ "$n" -lt 80 ]; do
            n=$((n + 1)); sleep 0.1
        done
        [ "$(count_log "$1")" -ge "$2" ] || fail "$3"
    }

    # Private system bus + fake logind fixture so Log Off dialog never touches host logind/BlueZ.
    dbus-daemon --session --nofork --address="unix:path=$runtime/system-bus" \
        >"$runtime/bus.log" 2>&1 &
    bus=$!
    n=0
    while [ ! -S "$runtime/system-bus" ] && [ "$n" -lt 40 ]; do
        n=$((n + 1)); sleep 0.1
    done
    test -S "$runtime/system-bus" || fail "private system bus did not start"
    export DBUS_SYSTEM_BUS_ADDRESS="unix:path=$runtime/system-bus"
    python3 "$root/scripts/fake_login1_fixture.py" --address "$DBUS_SYSTEM_BUS_ADDRESS" \
        --log "$runtime/login1.calls" --ready "$runtime/login1.ready" \
        --can suspend=yes,poweroff=yes,reboot=yes,hibernate=na \
        >"$runtime/fixture.log" 2>&1 &
    fixture=$!
    n=0
    while [ ! -e "$runtime/login1.ready" ] && [ "$n" -lt 50 ]; do
        n=$((n + 1)); sleep 0.1
    done
    test -e "$runtime/login1.ready" || { cat "$runtime/fixture.log" >&2; fail "fake logind failed"; }

    # Headless labwc compositor.
    "$labwc_bin" --config-dir "$config" >"$runtime/labwc.log" 2>&1 &
    compositor=$!
    n=0
    while [ "$n" -lt 40 ] && [ ! -S "$runtime/wayland-0" ]; do
        kill -0 "$compositor" 2>/dev/null || { sed -n "1,60p" "$runtime/labwc.log" >&2; fail "labwc exited"; }
        sleep 0.25; n=$((n + 1))
    done
    test -S "$runtime/wayland-0" || fail "No labwc socket"
    export WAYLAND_DISPLAY=wayland-0
    output=$(wlr-randr | sed -n "1s/[[:space:]].*//p")

    # Keep one inert keyboard attached to the seat for dialogs/menus.
    wtype -k F13 -s 300000 -k F13 >"$runtime/keeper.log" 2>&1 &
    keeper=$!
    sleep 0.3

    start_bg() {
        if [ -n "$wallpaper" ]; then
            XDG_DATA_DIRS=/usr/local/share:/usr/share \
                swaybg --image "$wallpaper" --mode fill >"$runtime/swaybg.log" 2>&1 &
            bg=$!
            sleep 0.6
            kill -0 "$bg" 2>/dev/null || { cat "$runtime/swaybg.log" >&2; fail "swaybg exited"; }
        fi
    }
    stop_bg() {
        if [ -n "$bg" ]; then
            kill "$bg" 2>/dev/null || :; wait "$bg" 2>/dev/null || :; bg=
        fi
    }

    start_plate() {
        : > "$runtime/native.log"
        LD_PRELOAD="$runtime/fixed_clock.so:$runtime/fixed_power.so" \
            LABWC_PID=$compositor \
            "$native" --recipe "$runtime/luna.json" >>"$runtime/native.log" 2>&1 &
        plate=$!
        n=0
        until [ -S "$runtime/riceplate-luna-desktop.sock" ] && [ "$(count_log "desktop layout icons=")" -ge 1 ]; do
            kill -0 "$plate" 2>/dev/null || fail "RicePlate exited before binding IPC"
            n=$((n + 1)); [ "$n" -lt 60 ] || fail "Luna IPC/desktop never settled"
            sleep 0.2
        done
        sleep 1.6
    }
    stop_plate() {
        if [ -n "$plate" ]; then
            kill "$plate" 2>/dev/null || :; wait "$plate" 2>/dev/null || :; plate=
        fi
        rm -f "$runtime/riceplate-luna-desktop.sock"
    }

    for spec in "1024x768:1:1024:768:1024x768-s1" "2560x1440:1.6:1600:900:2560x1440-s1.6"; do
        oldifs=$IFS; IFS=:; set -- $spec; IFS=$oldifs
        res=$1; scale=$2; lw=$3; lh=$4; prefix=$5
        wlr-randr --output "$output" --custom-mode "${res}@60Hz" --scale "$scale"
        sleep 0.6
        start_bg

        park_x=$((lw - 40))
        park_y=40
        park() { "$clicker" --move-only "$park_x" "$park_y" "$lw" "$lh" >/dev/null; sleep 0.25; }
        click() { "$clicker" --move-only "$1" "$2" "$lw" "$lh" >/dev/null; sleep 0.15; "$clicker" "$1" "$2" "$lw" "$lh" >/dev/null; }
        rclick() { "$clicker" --move-only "$1" "$2" "$lw" "$lh" >/dev/null; sleep 0.15; "$clicker" --right-click "$1" "$2" "$lw" "$lh" >/dev/null; }

        start_plate
        if [ "$scale" != 1 ]; then
            s120=$(printf "%s\n" "$scale" | awk "{printf \"%d\", \$1*120}")
            wait_log "surface preferred scale $s120/120" 2 "shell surfaces did not get preferred scale $s120/120"
        fi

        # 1. Clean desktop
        park
        sleep 0.3
        grim "$outdir/${prefix}-01-desktop.png"

        # 2. Start menu open
        click 30 $((lh - 12))
        wait_log "menu trace show Some" 1 "$prefix: Start did not open"
        sleep 0.6
        park
        sleep 0.3
        grim "$outdir/${prefix}-02-start-menu.png"

        # 3. All Programs open (hover All Programs -> hover Accessories -> programs column)
        geom=$(sed -n "s/.*menu trace show Some(((\([0-9]*\), \([0-9]*\)), true)).*/\1 \2/p" "$runtime/native.log" | tail -n 1)
        [ -n "$geom" ] || fail "$prefix: could not parse Start menu geometry"
        set -- $geom; mw=$1; mh=$2
        top=$((lh - 30 - mh))
        "$clicker" --move-only $((60 * mw / 320)) $((top + 256 * mh / 304)) "$lw" "$lh" >/dev/null
        sleep 0.8
        "$clicker" --move-only $((220 * mh / 304)) $((top + (270 - 3 - 4 * 20 + 10) * mh / 304)) "$lw" "$lh" >/dev/null
        wait_log "menu trace start cascade" 1 "$prefix: All Programs category cascade did not open"
        sleep 0.6
        grim "$outdir/${prefix}-03-all-programs.png"
        # Close Start menu cleanly
        click "$park_x" "$park_y"
        sleep 0.6

        # 4. Volume card (battery is present -> Volume at lw - 282)
        click $((lw - 282)) $((lh - 15))
        wait_log "Luna status card Some(Volume)" 1 "$prefix: Volume card did not open"
        sleep 0.8
        park
        sleep 0.3
        grim "$outdir/${prefix}-05-volume-card.png"
        click "$park_x" "$park_y"
        sleep 0.6

        # 5. Power Meter card (Battery at lw - 252)
        click $((lw - 252)) $((lh - 15))
        wait_log "Luna status card Some(Power)" 1 "$prefix: Power Meter card did not open"
        sleep 0.8
        park
        sleep 0.3
        grim "$outdir/${prefix}-06-power-card.png"
        click "$park_x" "$park_y"
        sleep 0.6

        # 6. Task button menu (fixed non-blinking foot window + right-click task button)
        foot --app-id foot --title "Reference Terminal" -o cursor.blink=no \
            -o colors.background=203040 -o colors.foreground=d8e2ec \
            -w 480x300 sh -c "printf \"\033[?25l\"; sleep 120" >"$runtime/foot.log" 2>&1 &
        window=$!
        wait_log "task icon app_id=foot" 1 "$prefix: foot task never appeared"
        sleep 0.8
        rclick 282 $((lh - 15))
        sleep 0.8
        park
        sleep 0.3
        grim "$outdir/${prefix}-04-task-menu.png"
        wtype -k Escape; sleep 0.4
        kill "$window" 2>/dev/null || :; wait "$window" 2>/dev/null || :; window=
        sleep 0.6

        # 7. Log Off dialog (open Start -> click FooterLogout)
        before_dlg=$(count_log "Luna dialog opened")
        click 30 $((lh - 12))
        sleep 0.9
        logoff_x=$((134 * mw / 320))
        logoff_y=$((top + 288 * mh / 304))
        click "$logoff_x" "$logoff_y"
        wait_log "Luna dialog opened" $((before_dlg + 1)) "$prefix: Log Off dialog did not open"
        sleep 0.8
        park
        sleep 0.3
        grim "$outdir/${prefix}-07-logoff-dialog.png"
        wtype -k Escape; sleep 0.4

        stop_plate
        stop_bg

        # 8. Lock scene render (exact real macrice.de.lock_scene.prepare at this output mode)
        python3 - "$root" "$outdir/${prefix}-08-lock-scene.png" <<'PY'
import os, shutil, sys
from pathlib import Path
root, dest = Path(sys.argv[1]), Path(sys.argv[2])
sys.path.insert(0, str(root))
from ricebowl.de import lock_scene
scene = lock_scene.prepare(os.environ)
assert scene is not None and len(scene.images) == 1, f"lock_scene.prepare returned {scene!r}"
shutil.copyfile(scene.images[0][1], dest)
PY
    done
' sh "$config" "$runtime" "$native" "$outdir" "$clicker" "$labwc_bin" "$root" "$wallpaper"

(cd "$outdir" && sha256sum ./*.png | sed 's| \./| |' | LC_ALL=C sort -k2,2 > SHA256SUMS)

if [ "$mode" = "--verify" ]; then
    python3 - "$refdir" "$outdir" <<'PY'
import hashlib, sys
from pathlib import Path
from PIL import Image, ImageChops

refdir, outdir = Path(sys.argv[1]), Path(sys.argv[2])
def parse_sums(path: Path) -> dict[str, str]:
    out = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            digest, name = line.split(None, 1)
            out[name.strip()] = digest.strip()
    return out

expected = parse_sums(refdir / "SHA256SUMS")
actual = parse_sums(outdir / "SHA256SUMS")
problems = []
if set(expected) != set(actual):
    problems.append(f"file set mismatch: missing={sorted(set(expected) - set(actual))}, extra={sorted(set(actual) - set(expected))}")
for name in sorted(set(expected) & set(actual)):
    if expected[name] != actual[name]:
        ref_img = Image.open(refdir / name).convert("RGBA")
        act_img = Image.open(outdir / name).convert("RGBA")
        if ref_img.size != act_img.size:
            problems.append(f"{name}: size mismatch ref={ref_img.size} actual={act_img.size}")
        else:
            diff = ImageChops.difference(ref_img, act_img)
            bbox = diff.getbbox()
            if bbox is None:
                problems.append(f"{name}: PNG bytes differ (sha256 {actual[name][:12]} != {expected[name][:12]}) but pixels match")
            else:
                changed = sum(1 for px in diff.getdata() if px != (0, 0, 0, 0))
                problems.append(f"{name}: {changed} differing pixels, bbox={bbox} (sha256 {actual[name][:12]} != {expected[name][:12]})")
if problems:
    for p in problems:
        print(f"G-LUNA reference mismatch: {p}", file=sys.stderr)
    sys.exit(1)
print(f"luna-reference-frames: all {len(expected)} XP Luna reference frames match pixel-identically (SHA-256 verified) PASS")
PY
else
    echo "Captured $(wc -l < "$outdir/SHA256SUMS") reference frames into $outdir"
fi

rm -r -- "$runtime"
