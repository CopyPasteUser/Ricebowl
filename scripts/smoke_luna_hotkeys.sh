#!/bin/sh
# Real labwc + virtual keyboard gate: XP Super shortcuts must reach native IPC.
# No host Wayland/XFCE config changes and no fake screenshots.
set -eu
root=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd -P)
native="$root/components/riceplate-wayland/target/release/riceplate-native"
test -x "$native" || { echo 'Build native RicePlate first' >&2; exit 1; }
runtime=$(mktemp -d -t ricebowl-luna-hotkeys-XXXXXXXX)
chmod 0700 "$runtime"
trap 'rm -r -- "$runtime"' EXIT
mkdir -m 0700 "$runtime/config" "$runtime/mock-bin" "$runtime/home"
export HOME="$runtime/home"
export XDG_RUNTIME_DIR="$runtime" XDG_CONFIG_HOME="$runtime/config"
export WLR_BACKENDS=headless WLR_HEADLESS_OUTPUTS=1 WLR_RENDERER=pixman
export PATH="$runtime/mock-bin:$root/components/riceplate-wayland/target/release:$PATH"
export RICEBOWL_DE_NESTED=0 RICEBOWL_DE_TRACE_SHORTCUTS=1

# Explorer must be a real fixed native action, but do not launch a user's
# file-manager during CI: intercept that executable in the private PATH.
cat > "$runtime/mock-bin/ricefield" <<'SH'
#!/bin/sh
printf "%s\n" "$@" > "$XDG_RUNTIME_DIR/explorer-args"
SH
chmod 0700 "$runtime/mock-bin/ricefield"
# With GVfs installed (desktop hosts) My Computer is `gio open computer:///`; record that
# too so the check does not depend on which backend the host has (never opens a window).
cat > "$runtime/mock-bin/gio" <<'SH'
#!/bin/sh
printf "%s\n" "$@" > "$XDG_RUNTIME_DIR/explorer-args"
SH
chmod 0700 "$runtime/mock-bin/gio"
# LX8: record (never run) the Control Panel, a task manager and bemenu-run.
for tool in ricebowl gnome-system-monitor bemenu-run; do
    cat > "$runtime/mock-bin/$tool" <<SH
#!/bin/sh
printf "%s\\n" "\$@" > "\$XDG_RUNTIME_DIR/$tool-args"
SH
    chmod 0700 "$runtime/mock-bin/$tool"
done

cp "$root/examples/wayland/xp-luna-columns.json" "$runtime/luna.json"
chmod 0600 "$runtime/luna.json"
python3 - "$root" "$runtime" <<'PY'
from pathlib import Path
import sys
root, runtime = map(Path, sys.argv[1:])
sys.path.insert(0, str(root))
from macrice.de import luna_hotkeys, recipes, session
rice = recipes.parse((root / "examples/wayland/xp-luna-columns.json").read_bytes())
config = session._custom_labwc_config(rice, str(runtime), native_luna_hotkeys=True)
commands = luna_hotkeys.commands((config / "rc.xml").read_text())
assert commands["C-A-d"] == "riceplate-native --desktop-command show-desktop"
assert commands["C-A-e"] == "riceplate-native --desktop-command explorer"
assert commands["C-A-r"] == "riceplate-native --desktop-command run"
assert commands["Super_L"] == "riceplate-native --desktop-command start-menu"
assert commands["C-Escape"] == "riceplate-native --desktop-command start-menu"
assert commands["C-A-f"] == "riceplate-native --desktop-command search"
assert commands["C-A-Pause"] == "ricebowl de settings --luna"
assert commands["C-S-Escape"] == "gnome-system-monitor"  # the PATH mock above
actions = luna_hotkeys.actions((config / "rc.xml").read_text())
assert actions["C-A-m"] == ["ForEach", "Iconify"] and actions["C-A-S-m"] == ["ForEach", "Focus"]
assert actions["A-F3"] == ["None"]
(runtime / "config-path").write_text(str(config))
PY
config=$(cat "$runtime/config-path")
artifact="$root/dist/riceplate-native-preview"
mkdir -p "$artifact"

dbus-run-session -- sh -eu -c '
    config=$1; runtime=$2; native=$3; artifact=$4; root=$5
    labwc --config-dir "$config" >"$runtime/labwc.log" 2>&1 &
    compositor=$!
    wallpaper=; plate=
    cleanup() {
        for pid in "$plate" "$wallpaper" "$compositor"; do
            if [ -n "$pid" ]; then kill "$pid" 2>/dev/null || :; fi
        done
        for pid in "$plate" "$wallpaper" "$compositor"; do
            if [ -n "$pid" ]; then wait "$pid" 2>/dev/null || :; fi
        done
    }
    trap cleanup EXIT
    count=0
    while [ "$count" -lt 40 ] && [ ! -S "$runtime/wayland-0" ]; do
        if ! kill -0 "$compositor" 2>/dev/null; then
            sed -n "1,90p" "$runtime/labwc.log" >&2
            exit 1
        fi
        sleep 0.25; count=$((count + 1))
    done
    test -S "$runtime/wayland-0" || { echo "No labwc socket" >&2; exit 1; }
    output=$(WAYLAND_DISPLAY=wayland-0 wlr-randr | sed -n "1s/[[:space:]].*//p")
    test -n "$output" || { echo "No active wl_output" >&2; exit 1; }
    WAYLAND_DISPLAY=wayland-0 wlr-randr --output "$output" --custom-mode 1366x768@60Hz --scale 1
    WAYLAND_DISPLAY=wayland-0 swaybg --image "$root/assets/wallpapers/luna-hills.jpg" \
        --mode fill >"$runtime/wallpaper.log" 2>&1 &
    wallpaper=$!
    WAYLAND_DISPLAY=wayland-0 "$native" --recipe "$runtime/luna.json" \
        >"$runtime/native.log" 2>&1 &
    plate=$!
    count=0
    while [ "$count" -lt 50 ] && [ ! -S "$runtime/riceplate-luna-desktop.sock" ]; do
        if ! kill -0 "$plate" 2>/dev/null; then
            sed -n "1,100p" "$runtime/native.log" >&2
            echo "Native RicePlate exited before binding IPC" >&2; exit 1
        fi
        count=$((count + 1)); sleep 0.2
    done
    test -S "$runtime/riceplate-luna-desktop.sock" || {
        echo "Luna IPC socket never started" >&2; exit 1;
    }
    sleep 1
    WAYLAND_DISPLAY=wayland-0 grim - > "$artifact/xp-luna-hotkeys-before.png"
    WAYLAND_DISPLAY=wayland-0 wtype -M ctrl -M alt -k d -m alt -m ctrl
    sleep 0.3
    grep -q "Luna private IPC ShowDesktop" "$runtime/native.log" || {
        echo "Ctrl+Alt+D did not reach the RicePlate Show Desktop action" >&2
        sed -n "1,100p" "$runtime/native.log" >&2; exit 1;
    }
    WAYLAND_DISPLAY=wayland-0 wtype -M ctrl -M alt -k e -m alt -m ctrl
    count=0
    while [ ! -s "$runtime/explorer-args" ] && [ "$count" -lt 20 ]; do
        count=$((count + 1)); sleep 0.1
    done
    test -s "$runtime/explorer-args" || {
        echo "Ctrl+Alt+E did not reach the existing My Computer action" >&2; exit 1;
    }
    grep -q "Luna private IPC Explorer" "$runtime/native.log"
    WAYLAND_DISPLAY=wayland-0 wtype -M ctrl -M alt -k r -m alt -m ctrl
    sleep 0.7
    grep -q "Luna private IPC Run" "$runtime/native.log" || {
        echo "Ctrl+Alt+R did not reach RicePlate Run" >&2; exit 1;
    }
    WAYLAND_DISPLAY=wayland-0 grim - > "$artifact/xp-luna-hotkeys-run.png"
    # Owner decision A: a bare Super tap opens Start (press-fired bind).
    grep -c "Luna private IPC StartMenu" "$runtime/native.log" > "$runtime/start-before" || :
    WAYLAND_DISPLAY=wayland-0 wtype -k Escape
    sleep 0.6
    wait_file() {
        count=0
        while [ ! -e "$runtime/$1" ] && [ "$count" -lt 30 ]; do
            count=$((count + 1)); sleep 0.1
        done
        test -e "$runtime/$1" || { echo "$2" >&2; exit 1; }
    }
    WAYLAND_DISPLAY=wayland-0 wtype -k Super_L
    sleep 0.6
    test "$(grep -c "Luna private IPC StartMenu" "$runtime/native.log" || :)" -gt \
        "$(cat "$runtime/start-before")" || {
        echo "A bare Super tap did not open Start" >&2; exit 1;
    }
    WAYLAND_DISPLAY=wayland-0 wtype -k Super_L
    sleep 0.6
    # LX8 Ctrl+Esc: the real Start menu (IPC), toggled closed again.
    WAYLAND_DISPLAY=wayland-0 grim - > "$artifact/xp-luna-hotkeys-closed.png"
    WAYLAND_DISPLAY=wayland-0 wtype -M ctrl -k Escape -m ctrl
    sleep 0.8
    grep -q "Luna private IPC StartMenu" "$runtime/native.log" || {
        echo "Ctrl+Esc did not reach the RicePlate Start menu" >&2; exit 1;
    }
    WAYLAND_DISPLAY=wayland-0 grim - > "$artifact/xp-luna-hotkeys-start.png"
    WAYLAND_DISPLAY=wayland-0 wtype -M ctrl -k Escape -m ctrl
    sleep 0.6
    # LX8 Ctrl+Alt+F: Start opened on its Find view.
    WAYLAND_DISPLAY=wayland-0 wtype -M ctrl -M alt -k f -m alt -m ctrl
    sleep 0.8
    grep -q "Luna private IPC Search" "$runtime/native.log" || {
        echo "Ctrl+Alt+F did not reach the RicePlate Find view" >&2; exit 1;
    }
    WAYLAND_DISPLAY=wayland-0 grim - > "$artifact/xp-luna-hotkeys-find.png"
    WAYLAND_DISPLAY=wayland-0 wtype -M ctrl -k Escape -m ctrl
    sleep 0.6
    # LX8 Win+Pause / Ctrl+Shift+Esc: fixed commands through labwc.
    WAYLAND_DISPLAY=wayland-0 wtype -M ctrl -M alt -k Pause -m alt -m ctrl
    wait_file ricebowl-args "Super+Pause did not open the Luna Control Panel"
    WAYLAND_DISPLAY=wayland-0 wtype -M ctrl -M shift -k Escape -m shift -m ctrl
    wait_file gnome-system-monitor-args "Ctrl+Shift+Esc did not start the task manager"
    # Alt+F3 must no longer run the labwc default bemenu-run.
    WAYLAND_DISPLAY=wayland-0 wtype -M alt -k F3 -m alt
    sleep 0.8
    test ! -e "$runtime/bemenu-run-args" || { echo "Alt+F3 still runs bemenu-run" >&2; exit 1; }
    # Keyboard snapping (roadmap audit item 12): Ctrl+Alt+arrows are labwc
    # SnapToEdge on a real magenta foot window; the Python half below checks
    # where its pixels ended up. Runs while Start is closed (an open Start
    # menu holds exclusive keyboard focus on labwc 0.7.2, so no window is
    # the active view then). No tool is mocked: labwc itself resizes it.
    WAYLAND_DISPLAY=wayland-0 foot -o colors.background=ff00ff --app-id snap-window \
        sh -c "sleep 30" >"$runtime/foot-snap.log" 2>&1 &
    snapwin=$!
    sleep 1.5
    for dir in Left Right Up Down; do
        WAYLAND_DISPLAY=wayland-0 wtype -M ctrl -M alt -k "$dir" -m alt -m ctrl
        sleep 1.2
        WAYLAND_DISPLAY=wayland-0 grim - > "$artifact/xp-luna-hotkeys-snap-$dir.png"
    done
    kill "$snapwin" 2>/dev/null || :
    sleep 0.5
    if grep -qi "unknown action\|invalid action\|no such action\|not a valid action" \
        "$runtime/labwc.log"; then
        echo "labwc rejected an action in the generated rc.xml" >&2
        sed -n "1,60p" "$runtime/labwc.log" >&2; exit 1
    fi
    # P0-3: masked labwc defaults. A real foot client records raw input bytes;
    # Alt+Left must reach it unchanged (no MoveToEdge) and, after a bare Super,
    # the next key must go to Start search, not to the app.
    WAYLAND_DISPLAY=wayland-0 foot --app-id p03-input sh -c \
        "stty raw -echo; dd bs=1 count=64 of=\"$runtime/p03-input\" 2>/dev/null" \
        >"$runtime/foot-p03.log" 2>&1 &
    p03=$!
    sleep 1.5
    WAYLAND_DISPLAY=wayland-0 wtype -M alt -k Left -m alt
    sleep 0.5
    WAYLAND_DISPLAY=wayland-0 wtype -M alt -k Right -m alt
    sleep 0.5
    od -An -c "$runtime/p03-input" | tr -s " " > "$runtime/p03-got"
    grep -q "033 \[ 1 ; 3 D" "$runtime/p03-got" || {
        echo "Alt+Left did not reach the client unchanged: $(cat "$runtime/p03-got")" >&2; exit 1;
    }
    grep -q "033 \[ 1 ; 3 C" "$runtime/p03-got" || {
        echo "Alt+Right did not reach the client unchanged: $(cat "$runtime/p03-got")" >&2; exit 1;
    }
    WAYLAND_DISPLAY=wayland-0 wtype -k Super_L
    sleep 0.8
    WAYLAND_DISPLAY=wayland-0 grim - > "$artifact/xp-luna-hotkeys-p03-start.png"
    bytes_before=$(wc -c < "$runtime/p03-input")
    WAYLAND_DISPLAY=wayland-0 wtype -k l
    sleep 0.6
    WAYLAND_DISPLAY=wayland-0 grim - > "$artifact/xp-luna-hotkeys-p03-typed.png"
    test "$(wc -c < "$runtime/p03-input")" -eq "$bytes_before" || {
        echo "Super then l leaked the key to the app instead of Start search" >&2; exit 1;
    }
    WAYLAND_DISPLAY=wayland-0 wtype -k Escape
    sleep 0.5
    kill "$p03" 2>/dev/null || :
    # LX8 Win+M / Win+Shift+M on a real magenta foot window.
    WAYLAND_DISPLAY=wayland-0 foot -o colors.background=ff00ff --app-id lx8-window \
        sh -c "sleep 60" >"$runtime/foot.log" 2>&1 &
    window=$!
    sleep 1.5
    WAYLAND_DISPLAY=wayland-0 grim - > "$artifact/xp-luna-hotkeys-window.png"
    WAYLAND_DISPLAY=wayland-0 wtype -M ctrl -M alt -k m -m alt -m ctrl
    sleep 0.8
    WAYLAND_DISPLAY=wayland-0 grim - > "$artifact/xp-luna-hotkeys-minimized.png"
    WAYLAND_DISPLAY=wayland-0 wtype -M ctrl -M alt -M shift -k m -m shift -m alt -m ctrl
    sleep 0.8
    WAYLAND_DISPLAY=wayland-0 grim - > "$artifact/xp-luna-hotkeys-restored.png"
    kill "$window" 2>/dev/null || :
    kill -0 "$plate"
' sh "$config" "$runtime" "$native" "$artifact" "$root"

python3 - "$runtime" "$artifact" <<'PY'
import sys
from pathlib import Path
from PIL import Image, ImageChops
runtime, artifact = map(Path, sys.argv[1:])
# RicePlate uses GVfs' drive view when that backend is installed (P1-6), else RiceField at /.
expected = (["open", "computer:///"]
            if Path("/usr/share/gvfs/mounts/computer.mount").is_file()
            else ["--theme", "xp-luna", "--separate-window", "/"])
assert (runtime / "explorer-args").read_text().splitlines() == expected, \
    "Ctrl+Alt+E must navigate only to the fixed Computer location"
before = Image.open(artifact / "xp-luna-hotkeys-before.png").convert("RGB")
after = Image.open(artifact / "xp-luna-hotkeys-run.png").convert("RGB")
assert before.size == after.size == (1366, 768)
diff = ImageChops.difference(before.crop((410, 160, 980, 560)),
                             after.crop((410, 160, 980, 560)))
changed = sum(pixel != (0, 0, 0) for pixel in diff.getdata())
assert changed > 2000, f"Ctrl+Alt+R did not display the real native Run dialog ({changed} pixels)"
print(f"Native labwc Ctrl+Alt+D/E/R dispatched; Run changed {changed} real compositor pixels")

assert (runtime / "ricebowl-args").read_text().splitlines() == ["de", "settings", "--luna"]


def shot(name):
    return Image.open(artifact / f"xp-luna-hotkeys-{name}.png").convert("RGB")


def differing(first, second, box):
    diff = ImageChops.difference(first.crop(box), second.crop(box))
    return sum(pixel != (0, 0, 0) for pixel in diff.getdata())


menu_box = (0, 300, 560, 730)
closed, start, find = shot("closed"), shot("start"), shot("find")
opened = differing(closed, start, menu_box)
assert opened > 5000, f"Ctrl+Esc did not show the Start menu ({opened} px)"
found = differing(start, find, menu_box)
assert found > 100, f"Ctrl+Alt+F did not show the Find view ({found} px)"


def magenta(image):
    return sum(pixel == (255, 0, 255) for pixel in image.getdata())


window, minimized, restored = (magenta(shot(name)) for name in
                               ("window", "minimized", "restored"))
assert window > 20000, f"test window not visible ({window} px)"
assert minimized < 50, f"Ctrl+Alt+M did not minimize the window ({minimized} px)"
assert restored > 20000, f"Super+Shift+M did not restore the window ({restored} px)"


def magenta_box(image):
    px = image.load()
    xs, ys = [], []
    for y in range(image.size[1]):
        for x in range(image.size[0]):
            if px[x, y] == (255, 0, 255):
                xs.append(x)
                ys.append(y)
    assert xs, "snapped test window not visible"
    return min(xs), min(ys), max(xs), max(ys)


snap = {name: magenta_box(shot(f"snap-{name}")) for name in ("Left", "Right", "Up", "Down")}
assert snap["Left"][2] < 700, f"Ctrl+Alt+Left did not snap to the left half: {snap['Left']}"
assert snap["Right"][0] > 660, f"Ctrl+Alt+Right did not snap to the right half: {snap['Right']}"
assert snap["Up"][3] < 400, f"Ctrl+Alt+Up did not snap to the top half: {snap['Up']}"
assert snap["Down"][1] > 340, f"Ctrl+Alt+Down did not snap to the bottom half: {snap['Down']}"
print(f"Keyboard snapping on real labwc: {snap}")
p03_start, p03_typed = shot("p03-start"), shot("p03-typed")
typed = differing(p03_start, p03_typed, menu_box)
assert typed > 30, f"Start search did not change after Super then l ({typed} px)"
print(f"P0-3: Alt+Left/Right reach the client; Super then l edits Start search ({typed} px)")
print(f"LX8: Ctrl+Esc Start {opened} px, Ctrl+Alt+F Find {found} px, Ctrl+Alt+M "
      f"{window}->{minimized}->{restored} magenta px, Super+Pause, Ctrl+Shift+Esc, "
      "Alt+F3 masked")
PY
