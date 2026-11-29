#!/bin/sh
# CI-only: real headless labwc plus one separately launched native layer surface.
set -eu

source_root=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd -P)
native="$source_root/components/riceplate-wayland/target/release/riceplate-native"
clicker="$source_root/components/riceplate-wayland/target/release/examples/wayland_pointer_click"
if [ ! -x "$native" ]; then
    echo "Native RicePlate binary is not built" >&2
    exit 1
fi
if [ ! -x "$clicker" ]; then
    echo "CI native virtual-pointer example is not built" >&2
    exit 1
fi
"$native" --version
if "$native" --recipe ../classic >/dev/null 2>&1; then
    echo "Native RicePlate accepted an unsupported external recipe" >&2
    exit 1
fi

runtime=$(mktemp -d)
chmod 0700 "$runtime"
cp "$source_root/macrice/de/resources/recipes/classic.json" "$runtime/custom.json"
cp "$source_root/tests/fixtures/riceplate-nested-v3.json" "$runtime/nested.json"
cp "$source_root/tests/fixtures/riceplate-shell-v4.json" "$runtime/shell-v4.json"
cp "$source_root/tests/fixtures/riceplate-desktop-v5.json" "$runtime/desktop-v5.json"
cp "$source_root/tests/fixtures/riceplate-sidebar-v6.json" "$runtime/sidebar-v6.json"
cp "$source_root/tests/fixtures/riceplate-composed-v6.json" "$runtime/composed-v6.json"
cp "$source_root/tests/fixtures/riceplate-actions-v6.json" "$runtime/actions-v6.json"
cp "$source_root/tests/fixtures/riceplate-clip-actions-v6.json" "$runtime/riceclip-actions.json"
cp "$source_root/tests/fixtures/riceplate-controls-v7.json" "$runtime/controls-v7.json"
cp "$source_root/examples/wayland/quick-controls.json" "$runtime/quick-controls.json"
cp "$source_root/tests/fixtures/riceplate-layout-v8.json" "$runtime/layout-v8.json"
cp "$source_root/tests/fixtures/riceplate-components-v9.json" "$runtime/components-v9.json"
cp "$source_root/tests/fixtures/riceplate-desktop-actions-v9.json" "$runtime/desktop-actions-v9.json"
cp "$source_root/tests/fixtures/riceplate-appearance-v10.json" "$runtime/appearance-v10.json"
cp "$source_root/examples/wayland/xp-luna-columns.json" "$runtime/xp-luna-columns.json"
cp "$source_root/tests/fixtures/riceplate-desktop-v5-overflow.json" "$runtime/overflow-v5.json"
chmod 0600 "$runtime/custom.json"
chmod 0600 "$runtime/nested.json"
chmod 0600 "$runtime/shell-v4.json"
chmod 0600 "$runtime/desktop-v5.json"
chmod 0600 "$runtime/sidebar-v6.json"
chmod 0600 "$runtime/composed-v6.json"
chmod 0600 "$runtime/actions-v6.json"
chmod 0600 "$runtime/riceclip-actions.json"
chmod 0600 "$runtime/controls-v7.json"
chmod 0600 "$runtime/quick-controls.json"
chmod 0600 "$runtime/layout-v8.json"
chmod 0600 "$runtime/components-v9.json"
chmod 0600 "$runtime/desktop-actions-v9.json"
chmod 0600 "$runtime/appearance-v10.json"
chmod 0600 "$runtime/xp-luna-columns.json"
chmod 0600 "$runtime/overflow-v5.json"
# Exercise the real private Creator font import and native font path in CI.
# The fixture is freely redistributable and never installed into the host's
# font directories or used by any existing rice/profile.
test_font=/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf
if [ ! -f "$test_font" ]; then
    echo "Native font smoke requires the DejaVu Sans Mono fixture" >&2
    exit 1
fi
mkdir -m 0700 "$runtime/config" "$runtime/fuzzel-cache" "$runtime/ci-data"
mkdir -m 0700 "$runtime/ci-data/applications"
export XDG_CONFIG_HOME="$runtime/config"
export XDG_DATA_HOME="$runtime/ci-data"
export XDG_CACHE_HOME="$runtime/fuzzel-cache"
export RICEBOWL_CI_CHROME_LAUNCH_LOG="$runtime/chrome-launch.log"
export RICEBOWL_CI_FUZZEL_BIN=$(command -v fuzzel)
export RICEBOWL_CI_FUZZEL_WL_LOG="$runtime/chrome-fuzzel-wayland.log"
test -x "$RICEBOWL_CI_FUZZEL_BIN"
python3 - "$source_root" "$runtime" "$test_font" <<'PY'
import json
from pathlib import Path
import sys

root, runtime, fixture = map(Path, sys.argv[1:])
sys.path.insert(0, str(root))
from macrice.de import style_assets

source = runtime / "font-fixture.ttf"
source.write_bytes(fixture.read_bytes())
source.chmod(0o600)
asset = style_assets.import_asset(source, kind="font", label="DejaVu CI",
    provenance={"author": "DejaVu contributors", "license": "custom",
                "origin": "adapted", "source_reference": "DejaVu Fonts license"})
recipe = json.loads((runtime / "xp-luna-columns.json").read_text())
recipe["id"] = "xp-luna-font-preview"
recipe["name"] = "XP Luna Font Preview"
recipe["artwork"]["font"] = asset.identifier
target = runtime / "xp-luna-font.json"
target.write_text(json.dumps(recipe), encoding="utf-8")
target.chmod(0o600)
baseline = json.loads((runtime / "xp-luna-columns.json").read_text())
baseline["id"] = "xp-luna-default-icons"
baseline["name"] = "XP Luna Default Icons"
baseline["artwork"]["icons"] = {name: "builtin" for name in
                                  ("applications", "terminal", "lock")}
target = runtime / "xp-luna-default-icons.json"
target.write_text(json.dumps(baseline), encoding="utf-8")
target.chmod(0o600)
PY
ln -s "$runtime/custom.json" "$runtime/symlink.json"
if "$native" --recipe "$runtime/symlink.json" >"$runtime/rejected.log" 2>&1; then
    echo "Native RicePlate accepted a symlinked recipe" >&2
    exit 1
fi
chmod 0644 "$runtime/custom.json"
if "$native" --recipe "$runtime/custom.json" >"$runtime/rejected.log" 2>&1; then
    echo "Native RicePlate accepted an overly public recipe" >&2
    exit 1
fi
if ! grep -q "owner-private" "$runtime/rejected.log"; then
    echo "Native RicePlate did not reject unsafe permissions at validation" >&2
    exit 1
fi
chmod 0600 "$runtime/custom.json"
cleanup_runtime() {
    if ! rm -r -- "$runtime" 2>/dev/null; then
        echo "CI note: temporary runtime mount remained for runner cleanup" >&2
    fi
}
trap cleanup_runtime EXIT
# A private fake Gio is visible only to this specific Luna test process.
# Never open the runner home trash or change installed desktop settings.
mkdir -m 0700 "$runtime/mock-bin"
cat >"$runtime/mock-bin/gio" <<'GIO'
#!/bin/sh
set -eu
[ "$#" -eq 2 ] || exit 64
printf '%s\n' "$1" "$2" >"$RICEBOWL_CI_TRASH_LOG"
GIO
chmod 0700 "$runtime/mock-bin/gio"
# A private .desktop entry exercises real Chrome -> fuzzel -> keyboard Enter
# -> process execution. The wrapper writes only into this disposable runtime.
cat >"$runtime/mock-bin/ci-chrome-launch" <<'CI_CHROME'
#!/bin/sh
set -eu
[ "$#" -eq 0 ] || exit 64
[ -n "${RICEBOWL_CI_CHROME_LAUNCH_LOG:-}" ] || exit 64
printf '%s\n' keyboard-launch-received >"$RICEBOWL_CI_CHROME_LAUNCH_LOG"
CI_CHROME
chmod 0700 "$runtime/mock-bin/ci-chrome-launch"
cat >"$runtime/mock-bin/fuzzel" <<'REAL_FUZZEL'
#!/bin/sh
set -eu
exec env WAYLAND_DEBUG=1 "$RICEBOWL_CI_FUZZEL_BIN" "$@" \
    2>>"$RICEBOWL_CI_FUZZEL_WL_LOG"
REAL_FUZZEL
chmod 0700 "$runtime/mock-bin/fuzzel"
cat >"$XDG_DATA_HOME/applications/ricebowl-ci-chrome.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=RiceBowl CI Chrome Witness
Exec=$runtime/mock-bin/ci-chrome-launch
Terminal=false
Categories=Utility;
EOF
chmod 0600 "$XDG_DATA_HOME/applications/ricebowl-ci-chrome.desktop"
# Real pointer-to-RiceField dispatch is captured as argv, without ever
# launching a file manager on the CI runner or touching user files.
cat >"$runtime/mock-bin/ricefield" <<'RICEFIELD'
#!/bin/sh
set -eu
[ "$#" -eq 4 ] || exit 64
printf '%s\n' "$1" "$2" "$3" "$4" >"$RICEBOWL_CI_RICEFIELD_LOG"
RICEFIELD
chmod 0700 "$runtime/mock-bin/ricefield"
# The disposable shim records exact native argv and execs the real GTK CLI.
# No watcher starts and no host clipboard content is read.
cat >"$runtime/mock-bin/ricebowl" <<"CLIP_CLI"
#!/bin/sh
set -eu
# This test-only stub records the exact command dispatched by a genuine
# Wayland keyboard Enter on XP Luna's local clock menu. No settings GUI,
# host timezone, or network provider is modified in CI.
if [ "$#" -eq 5 ] && [ "$1" = de ] && [ "$2" = settings ] \
    && [ "$3" = --luna ] && [ "$4" = --page ] && [ "$5" = timezone ]; then
    printf '%s\n' "$@" >"$RICEBOWL_CI_STATUS_LOG"
    exit 0
fi
[ "$#" -eq 4 ] && [ "$1" = de ] && [ "$2" = clip ] \
    && [ "$3" = --clip-op ] && [ "$4" = gui ] || exit 64
# The wrapper shell becomes this Python process. Record the actual PID
# directly, without relying on shell PID expansion in a generated script.
exec /usr/bin/python3 -B -c '
import os
import sys
from pathlib import Path
Path(os.environ["RICEBOWL_CI_CLIP_PID"]).write_text(str(os.getpid()) + "\n")
Path(os.environ["RICEBOWL_CI_CLIP_LOG"]).write_text("\n".join(sys.argv[1:]) + "\n")
os.execv(sys.executable, [sys.executable, "-B",
         os.environ["RICEBOWL_CI_SOURCE_ROOT"] + "/launcher.py", *sys.argv[1:]])
' "$@"
CLIP_CLI
chmod 0700 "$runtime/mock-bin/ricebowl"
export XDG_RUNTIME_DIR="$runtime"
export WLR_BACKENDS=headless
export WLR_HEADLESS_OUTPUTS=1
export WLR_RENDERER=pixman
export RICEBOWL_DE_NESTED=1

# Stream the literal CI compositor script on stdin, not in one sh -c argv.
# Linux MAX_ARG_STRLEN caps each execve argument at ~128 KiB; the full native
# E2E acceptance suite is already larger. The quoted delimiter keeps all
# $HOME, $runtime and nested shell expressions private to the child shell.
dbus-run-session -- sh -eu -s -- "$source_root" "$runtime" "$native" "$clicker" <<'RICEBOWL_CI_LABWC_BODY'
    source_root=$1
    runtime=$2
    native=$3
    clicker=$4
    labwc --config-dir "$source_root/macrice/de/resources/labwc" \
        --startup true >"$runtime/labwc.log" 2>&1 &
    compositor=$!
    plate=
    wallpaper=
    keyboard_keeper=
    focus_typer=
    # The inert keeper below keeps seat capabilities stable, but once the
    # *active* wtype keyboard disconnects labwc 0.7.1 has no active keymap and
    # still sends a new client wl_keyboard.enter/modifiers without a keymap.
    # Fuzzel 1.9.2 then crashes (SIGSEGV in xkb_state_update_mask) before its
    # first frame. Before re-opening a launcher, attach a fresh self-expiring
    # virtual keyboard (becomes the active keymap, sends no key), as a
    # physical keyboard would be. No RicePlate behavior is changed.
    attach_seat_keyboard() {
        WAYLAND_DISPLAY=wayland-0 wtype -s 2500 >/dev/null 2>&1 &
        sleep .15
    }
    cleanup() {
        if [ -s "$runtime/clip-action-gui.pid" ]; then
            clip_pid=$(cat "$runtime/clip-action-gui.pid" 2>/dev/null || :)
            case "$clip_pid" in
                ""|*[!0-9]*) : ;;
                *) kill "$clip_pid" 2>/dev/null || : ;;
            esac
        fi
        if [ -n "$wallpaper" ]; then
            kill "$wallpaper" 2>/dev/null || :
            wait "$wallpaper" 2>/dev/null || :
        fi
        if [ -n "$focus_typer" ]; then
            kill -TERM "$focus_typer" 2>/dev/null || :
            wait "$focus_typer" 2>/dev/null || :
        fi
        if [ -n "$keyboard_keeper" ]; then
            kill -TERM "$keyboard_keeper" 2>/dev/null || :
            wait "$keyboard_keeper" 2>/dev/null || :
        fi
        if [ -n "$plate" ]; then
            kill "$plate" 2>/dev/null || :
            wait "$plate" 2>/dev/null || :
        fi
        kill "$compositor" 2>/dev/null || :
        wait "$compositor" 2>/dev/null || :
    }
    trap cleanup EXIT
    count=0
    while [ "$count" -lt 40 ]; do
        if ! kill -0 "$compositor" 2>/dev/null; then
            echo "labwc stopped before creating the Wayland socket" >&2
            sed -n "1,70p" "$runtime/labwc.log" >&2
            exit 1
        fi
        if [ -S "$runtime/wayland-0" ]; then break; fi
        count=$((count + 1))
        sleep 0.25
    done
    if [ ! -S "$runtime/wayland-0" ]; then
        echo "No headless Wayland socket" >&2
        sed -n "1,70p" "$runtime/labwc.log" >&2
        exit 1
    fi
    # An actual connected keyboard is persistent in a desktop session. Keep
    # this inert, private virtual keyboard connected to headless labwc across
    # every test. Without it, wtype disconnect/reconnect changes wl_seat
    # capabilities and races pointer focus. F13 has no desktop side effects.
    # Long sleep is bounded by owning this exact PID and terminating on EXIT.
    WAYLAND_DISPLAY=wayland-0 wtype -k F13 -s 1800000 -k F13 \
        > "$runtime/keyboard-keeper.log" 2>&1 &
    keyboard_keeper=$!
    sleep 0.3
    kill -0 "$keyboard_keeper" || {
        echo "Private persistent keyboard failed to connect" >&2
        cat "$runtime/keyboard-keeper.log" >&2
        exit 1
    }
    for recipe in classic chrome "$runtime/custom.json" "$runtime/nested.json" "$runtime/shell-v4.json" "$runtime/desktop-v5.json" "$runtime/actions-v6.json" "$runtime/riceclip-actions.json" "$runtime/controls-v7.json" "$runtime/quick-controls.json" "$runtime/layout-v8.json" "$runtime/components-v9.json" "$runtime/desktop-actions-v9.json" "$runtime/appearance-v10.json" "$runtime/xp-luna-columns.json" "$runtime/xp-luna-default-icons.json" "$runtime/xp-luna-columns-menu" "$runtime/xp-luna-font-menu" "$runtime/xp-luna-columns-calendar" "$runtime/xp-luna-font-calendar" "$runtime/xp-luna-columns-osd" "$runtime/xp-luna-font-osd" "$runtime/xp-luna-columns-notifications" "$runtime/xp-luna-columns-notifications-scroll" "$runtime/xp-luna-font-notifications" "$runtime/xp-luna-columns-notification-detail" "$runtime/xp-luna-font-notification-detail" "$runtime/overflow-v5.json" "$runtime/desktop-v5-menu" "$runtime/sidebar-v6-menu" "$runtime/composed-v6-menu" "$runtime/desktop-v5-calendar"; do
        case "$recipe" in
            */desktop-v5-calendar) label=calendar-v5 ;;
            */desktop-v5-menu) label=menu-v5 ;;
            */sidebar-v6-menu) label=menu-sidebar-v6 ;;
            */composed-v6-menu) label=menu-composed-v6 ;;
            */xp-luna-columns-menu) label=xp-luna-columns-menu ;;
            */xp-luna-font-menu) label=xp-luna-font-menu ;;
            */xp-luna-columns-calendar) label=xp-luna-columns-calendar ;;
            */xp-luna-font-calendar) label=xp-luna-font-calendar ;;
            */xp-luna-columns-osd) label=xp-luna-columns-osd ;;
            */xp-luna-font-osd) label=xp-luna-font-osd ;;
            */xp-luna-columns-notifications) label=xp-luna-columns-notifications ;;
            */xp-luna-columns-notifications-scroll) label=xp-luna-columns-notifications-scroll ;;
            */xp-luna-font-notifications) label=xp-luna-font-notifications ;;
            */xp-luna-columns-notification-detail) label=xp-luna-columns-notification-detail ;;
            */xp-luna-font-notification-detail) label=xp-luna-font-notification-detail ;;
            */xp-luna-columns.json) label=xp-luna-columns ;;
            */xp-luna-default-icons.json) label=xp-luna-default-icons ;;
            */overflow-v5.json) label=overflow-v5 ;;
            */desktop-v5.json) label=desktop-v5 ;;
            */actions-v6.json) label=actions-v6 ;;
            */riceclip-actions.json) label=riceclip-actions ;;
            */controls-v7.json) label=controls-v7 ;;
            */quick-controls.json) label=quick-controls ;;
            */layout-v8.json) label=layout-v8 ;;
            */components-v9.json) label=components-v9 ;;
            */desktop-actions-v9.json) label=desktop-actions-v9 ;;
            */appearance-v10.json) label=appearance-v10 ;;
            */shell-v4.json) label=shell-v4 ;;
            */nested.json) label=nested-v3 ;;
            /*) label=custom ;;
            *) label=$recipe ;;
        esac
        if [ "$label" = xp-luna-columns ] || [ "$label" = xp-luna-default-icons ] || [ "$label" = xp-luna-columns-menu ] || [ "$label" = xp-luna-font-menu ] || [ "$label" = xp-luna-columns-calendar ] || [ "$label" = xp-luna-font-calendar ] || [ "$label" = xp-luna-columns-osd ] || [ "$label" = xp-luna-font-osd ] || [ "$label" = xp-luna-columns-notifications ] || [ "$label" = xp-luna-columns-notifications-scroll ] || [ "$label" = xp-luna-font-notifications ] || [ "$label" = xp-luna-columns-notification-detail ] || [ "$label" = xp-luna-font-notification-detail ]; then
            # Actual Wayland sessions run swaybg separately. Mirror that real
            # compositor process for Luna only; avoid altering legacy captures.
            WAYLAND_DISPLAY=wayland-0 swaybg \
                --image "$source_root/assets/wallpapers/luna-hills.jpg" --mode fill \
                >"$runtime/swaybg-$label.log" 2>&1 &
            wallpaper=$!
            sleep 0.5
            if ! kill -0 "$wallpaper" 2>/dev/null; then
                echo "XP Luna wallpaper process exited before capture" >&2
                sed -n "1,60p" "$runtime/swaybg-$label.log" >&2
                exit 1
            fi
        fi
        if [ "$label" = menu-v5 ]; then
            WAYLAND_DISPLAY=wayland-0 "$native" --recipe "$runtime/desktop-v5.json" --preview-menu >"$runtime/plate-$label.log" 2>&1 &
        elif [ "$label" = menu-sidebar-v6 ]; then
            WAYLAND_DISPLAY=wayland-0 "$native" --recipe "$runtime/sidebar-v6.json" --preview-menu >"$runtime/plate-$label.log" 2>&1 &
        elif [ "$label" = menu-composed-v6 ]; then
            WAYLAND_DISPLAY=wayland-0 "$native" --recipe "$runtime/composed-v6.json" --preview-menu >"$runtime/plate-$label.log" 2>&1 &
        elif [ "$label" = xp-luna-columns-menu ]; then
            WAYLAND_DISPLAY=wayland-0 "$native" --recipe "$runtime/xp-luna-columns.json" --preview-menu >"$runtime/plate-$label.log" 2>&1 &
        elif [ "$label" = xp-luna-font-menu ]; then
            WAYLAND_DISPLAY=wayland-0 "$native" --recipe "$runtime/xp-luna-font.json" --preview-menu >"$runtime/plate-$label.log" 2>&1 &
        elif [ "$label" = xp-luna-columns-calendar ]; then
            WAYLAND_DISPLAY=wayland-0 "$native" --recipe "$runtime/xp-luna-columns.json" --preview-calendar >"$runtime/plate-$label.log" 2>&1 &
        elif [ "$label" = xp-luna-font-calendar ]; then
            WAYLAND_DISPLAY=wayland-0 "$native" --recipe "$runtime/xp-luna-font.json" --preview-calendar >"$runtime/plate-$label.log" 2>&1 &
        elif [ "$label" = xp-luna-columns-osd ]; then
            WAYLAND_DISPLAY=wayland-0 "$native" --recipe "$runtime/xp-luna-columns.json" --preview-osd >"$runtime/plate-$label.log" 2>&1 &
        elif [ "$label" = xp-luna-font-osd ]; then
            WAYLAND_DISPLAY=wayland-0 "$native" --recipe "$runtime/xp-luna-font.json" --preview-osd >"$runtime/plate-$label.log" 2>&1 &
        elif [ "$label" = xp-luna-columns-notifications ]; then
            WAYLAND_DISPLAY=wayland-0 "$native" --recipe "$runtime/xp-luna-columns.json" --preview-notifications >"$runtime/plate-$label.log" 2>&1 &
        elif [ "$label" = xp-luna-columns-notifications-scroll ]; then
            WAYLAND_DISPLAY=wayland-0 "$native" --recipe "$runtime/xp-luna-columns.json" --preview-notifications-scroll >"$runtime/plate-$label.log" 2>&1 &
        elif [ "$label" = xp-luna-font-notifications ]; then
            WAYLAND_DISPLAY=wayland-0 "$native" --recipe "$runtime/xp-luna-font.json" --preview-notifications >"$runtime/plate-$label.log" 2>&1 &
        elif [ "$label" = xp-luna-columns-notification-detail ]; then
            WAYLAND_DISPLAY=wayland-0 "$native" --recipe "$runtime/xp-luna-columns.json" --preview-notification-detail >"$runtime/plate-$label.log" 2>&1 &
        elif [ "$label" = xp-luna-font-notification-detail ]; then
            WAYLAND_DISPLAY=wayland-0 "$native" --recipe "$runtime/xp-luna-font.json" --preview-notification-detail >"$runtime/plate-$label.log" 2>&1 &
        elif [ "$label" = calendar-v5 ]; then
            WAYLAND_DISPLAY=wayland-0 "$native" --recipe "$runtime/desktop-v5.json" --preview-calendar >"$runtime/plate-$label.log" 2>&1 &
        elif [ "$label" = riceclip-actions ]; then
            PATH="$runtime/mock-bin:$PATH" GDK_BACKEND=wayland \
                RICEBOWL_CI_CLIP_LOG="$runtime/clip-action-argv.log" \
                RICEBOWL_CI_CLIP_PID="$runtime/clip-action-gui.pid" \
                RICEBOWL_CI_SOURCE_ROOT="$source_root" \
                WAYLAND_DISPLAY=wayland-0 "$native" --recipe "$recipe" \
                >"$runtime/plate-$label.log" 2>&1 &
        elif [ "$label" = xp-luna-columns ]; then
            RICEBOWL_CI_STATUS_LOG="$runtime/tray-settings-argv.log" \
                RICEBOWL_DE_SHELL_CHILD=1 RICEBOWL_DE_READY_FD=3 \
                RICEBOWL_DE_TRACE_FOCUS=1 RICEBOWL_DE_TRACE_MENU=1 PATH="$runtime/mock-bin:$PATH" \
                RICEBOWL_CI_TRASH_LOG="$runtime/trash-gio.log" \
                RICEBOWL_CI_RICEFIELD_LOG="$runtime/ricefield-argv.log" \
                WAYLAND_DISPLAY=wayland-0 "$native" --recipe "$recipe" \
                3>"$runtime/frame-$label.ready" >"$runtime/plate-$label.log" 2>&1 &
        elif [ "$label" = classic ] || [ "$label" = chrome ]; then
            # The owner supervisor passes a descriptor, not a writable
            # untrusted path. Verify two structurally distinct recipes each
            # acknowledge a genuine compositor frame (never startup alone).
            RICEBOWL_DE_SHELL_CHILD=1 RICEBOWL_DE_READY_FD=3 \
                RICEBOWL_DE_TRACE_MENU=1 RICEBOWL_DE_TRACE_FOCUS=1 \
                PATH="$runtime/mock-bin:$PATH" WAYLAND_DISPLAY=wayland-0 "$native" --recipe "$recipe" \
                3>"$runtime/frame-$label.ready" >"$runtime/plate-$label.log" 2>&1 &
        else
            WAYLAND_DISPLAY=wayland-0 "$native" --recipe "$recipe" >"$runtime/plate-$label.log" 2>&1 &
        fi
        plate=$!
        sleep 1
        if [ "$label" = classic ] || [ "$label" = chrome ] \
            || [ "$label" = xp-luna-columns ]; then
            count=0
            until [ "$(cat "$runtime/frame-$label.ready")" = RICEPLATE_READY_V1 ] \
                || [ "$count" -ge 25 ]; do
                kill -0 "$plate" || break
                count=$((count + 1))
                sleep 0.1
            done
            if [ "$(cat "$runtime/frame-$label.ready")" != RICEPLATE_READY_V1 ]; then
                echo "Native rice did not acknowledge a compositor frame: $label" >&2
                tail -n 60 "$runtime/plate-$label.log" >&2
                exit 1
            fi
            echo "Native rice $label acknowledged compositor-frame readiness"
        fi
        state=$(ps -o stat= -p "$plate" 2>/dev/null || :)
        case "$state" in
            ""|*Z*)
                echo "Native RicePlate ($label) exited unexpectedly" >&2
                sed -n "1,80p" "$runtime/plate-$label.log" >&2
                sed -n "1,80p" "$runtime/labwc.log" >&2
                exit 1 ;;
        esac
        echo "Native RicePlate $label layer surface remained alive"
        if [ "$label" = shell-v4 ] || [ "$label" = desktop-v5 ] || [ "$label" = actions-v6 ] || [ "$label" = riceclip-actions ] || [ "$label" = controls-v7 ] || [ "$label" = quick-controls ] || [ "$label" = layout-v8 ] || [ "$label" = components-v9 ] || [ "$label" = desktop-actions-v9 ] || [ "$label" = appearance-v10 ] || [ "$label" = xp-luna-columns ] || [ "$label" = xp-luna-default-icons ] || [ "$label" = xp-luna-columns-menu ] || [ "$label" = xp-luna-font-menu ] || [ "$label" = xp-luna-columns-calendar ] || [ "$label" = xp-luna-font-calendar ] || [ "$label" = xp-luna-columns-osd ] || [ "$label" = xp-luna-font-osd ] || [ "$label" = xp-luna-columns-notifications ] || [ "$label" = xp-luna-columns-notifications-scroll ] || [ "$label" = xp-luna-font-notifications ] || [ "$label" = xp-luna-columns-notification-detail ] || [ "$label" = xp-luna-font-notification-detail ] || [ "$label" = menu-v5 ] || [ "$label" = menu-sidebar-v6 ] || [ "$label" = menu-composed-v6 ] || [ "$label" = calendar-v5 ]; then
            WAYLAND_DISPLAY=wayland-0 grim - > "$runtime/$label.png"
            cp "$runtime/$label.png" "$source_root/dist/riceplate-native-preview/$label.png"
            echo "Captured real native RicePlate $label framebuffer"
        fi
        if [ "$label" = chrome ]; then
            # The Chrome recipe deliberately has no native menu: its validated
            # applications action launches the real external fuzzel fallback.
            # Check the actual compositor-dispatched process and Escape
            # lifecycle rather than waiting for an unrelated native-menu trace.
            output=$(WAYLAND_DISPLAY=wayland-0 wlr-randr | sed -n "1s/[[:space:]].*//p")
            test -n "$output"
            WAYLAND_DISPLAY=wayland-0 wlr-randr --output "$output" \
                --custom-mode 1366x768@60Hz --scale 1
            sleep 0.35
            test -z "$(pgrep -u "$(id -u)" -x fuzzel || :)" || {
                echo "Unexpected pre-existing fuzzel process in isolated CI" >&2
                exit 1
            }
            WAYLAND_DISPLAY=wayland-0 "$clicker" 28 746 1366 768
            count=0
            launcher_pid=
            while [ "$count" -lt 30 ]; do
                launcher_pid=$(pgrep -u "$(id -u)" -x fuzzel | head -n 1 || :)
                [ -n "$launcher_pid" ] && break
                count=$((count + 1))
                sleep 0.1
            done
            [ -n "$launcher_pid" ] || {
                echo "Chrome pointer did not launch real fuzzel under labwc" >&2
                tail -n 35 "$runtime/plate-$label.log" >&2
                exit 1
            }
            state=$(ps -o stat= -p "$launcher_pid" 2>/dev/null || :)
            case "$state" in
                ""|*Z*) echo "Chrome fuzzel did not remain running" >&2; exit 1 ;;
            esac
            # Busy: a second real compositor pointer must not create a
            # competing Fuzzel keyboard grab while the first is alive.
            WAYLAND_DISPLAY=wayland-0 "$clicker" 28 746 1366 768
            sleep .2
            launcher_pids=$(pgrep -u "$(id -u)" -x fuzzel || :)
            [ "$launcher_pids" = "$launcher_pid" ] || {
                echo "Chrome duplicate pointer opened multiple/stale launchers: $launcher_pids" >&2
                exit 1
            }
            mkdir -p "$source_root/dist/riceplate-native-preview/creator-output-matrix"
            WAYLAND_DISPLAY=wayland-0 grim - >"$source_root/dist/riceplate-native-preview/creator-output-matrix/chrome-first-open.png"
            # Exercise the FIRST real, compositor-painted Fuzzel instance.
            # The former second opening could exit before its initial frame;
            # only the real keyboard-selection-to-Exec flow is the SG1 gate.
            test ! -e "$RICEBOWL_CI_CHROME_LAUNCH_LOG"
            WAYLAND_DISPLAY=wayland-0 wtype -d 25 "RiceBowl CI Chrome Witness" \
                -s 1500 -k Return >"$runtime/chrome-wtype.log" 2>&1 &
            focus_typer=$!
            sleep 1
            WAYLAND_DISPLAY=wayland-0 grim - \
                >"$source_root/dist/riceplate-native-preview/creator-output-matrix/chrome-fuzzel-filtered.png"
            if ! wait "$focus_typer"; then
                echo "Chrome compositor virtual keyboard failed" >&2
                cat "$runtime/chrome-wtype.log" >&2 || :
                exit 1
            fi
            focus_typer=
            count=0
            while [ ! -s "$RICEBOWL_CI_CHROME_LAUNCH_LOG" ] && [ "$count" -lt 40 ]; do
                count=$((count + 1))
                sleep 0.1
            done
            if [ "$(cat "$RICEBOWL_CI_CHROME_LAUNCH_LOG" 2>/dev/null || :)" != keyboard-launch-received ]; then
                echo "Chrome real Fuzzel keyboard Enter did not execute private app" >&2
                ps -o pid,ppid,stat,cmd -p "$launcher_pid" >&2 || :
                cat "$runtime/chrome-wtype.log" >&2 || :
                tail -n 60 "$RICEBOWL_CI_FUZZEL_WL_LOG" >&2 || :
                tail -n 50 "$runtime/plate-$label.log" >&2 || :
                WAYLAND_DISPLAY=wayland-0 grim - \
                    >"$source_root/dist/riceplate-native-preview/creator-output-matrix/chrome-after-enter.png" || :
                exit 1
            fi
            count=0
            while kill -0 "$launcher_pid" 2>/dev/null && [ "$count" -lt 30 ]; do
                state=$(ps -o stat= -p "$launcher_pid" 2>/dev/null || :)
                case "$state" in ""|*Z*) break ;; esac
                count=$((count + 1))
                sleep 0.1
            done
            state=$(ps -o stat= -p "$launcher_pid" 2>/dev/null || :)
            case "$state" in
                ""|*Z*) : ;;
                *) echo "Chrome Fuzzel remained open after app keyboard launch" >&2; exit 1 ;;
            esac
            # Empty search cannot execute the prior selected desktop entry.
            # Escape must discard the transient focus/child; a fresh actual
            # compositor pointer+keyboard gesture must execute again.
            rm -f "$RICEBOWL_CI_CHROME_LAUNCH_LOG"
            # Each CI virtual pointer is a short-lived client. After
            # Fuzzel destroys its layer surface, a stationary pointer at
            # its former position does not necessarily receive a fresh
            # compositor enter. Model a real user returning the pointer
            # to the shelf, NOT a blind second activation click.
            attach_seat_keyboard
            WAYLAND_DISPLAY=wayland-0 "$clicker" --move-only 500 500 1366 768
            sleep .12
            WAYLAND_DISPLAY=wayland-0 "$clicker" 28 746 1366 768
            count=0
            empty_launcher=
            while [ "$count" -lt 30 ]; do
                # pgrep may still report an unreaped zombie from the first
                # launch. It is not the newly mapped Fuzzel instance.
                for candidate in $(pgrep -u "$(id -u)" -x fuzzel || :); do
                    [ "$candidate" != "$launcher_pid" ] || continue
                    state=$(ps -o stat= -p "$candidate" 2>/dev/null || :)
                    case "$state" in
                        ""|*Z*) continue ;;
                    esac
                    empty_launcher=$candidate
                    break
                done
                [ -n "$empty_launcher" ] && break
                count=$((count + 1))
                sleep .1
            done
            [ -n "$empty_launcher" ] || {
                echo "Chrome Fuzzel failed to open a fresh process for empty-result test" >&2
                tail -n 65 "$runtime/plate-$label.log" >&2 || :
                tail -n 35 "$RICEBOWL_CI_FUZZEL_WL_LOG" >&2 || :
                ps -o pid,ppid,stat,comm -p "$launcher_pid" >&2 || :
                exit 1;
            }
            WAYLAND_DISPLAY=wayland-0 wtype -d 25 "ricebowl-sg1-missing-xyz987" -s 350 -k Return
            sleep .3
            test ! -e "$RICEBOWL_CI_CHROME_LAUNCH_LOG" || {
                echo "Chrome empty result executed stale app" >&2; exit 1;
            }
            WAYLAND_DISPLAY=wayland-0 wtype -k Escape
            sleep .3
            state=$(ps -o stat= -p "$empty_launcher" 2>/dev/null || :)
            case "$state" in
                ""|*Z*) : ;;
                *) echo "Chrome empty-result Escape left launcher active" >&2; exit 1 ;;
            esac
            attach_seat_keyboard
            WAYLAND_DISPLAY=wayland-0 "$clicker" --move-only 500 500 1366 768
            sleep .12
            WAYLAND_DISPLAY=wayland-0 "$clicker" 28 746 1366 768
            count=0
            recovery_launcher=
            while [ "$count" -lt 30 ]; do
                for candidate in $(pgrep -u "$(id -u)" -x fuzzel || :); do
                    [ "$candidate" != "$launcher_pid" ] || continue
                    [ "$candidate" != "$empty_launcher" ] || continue
                    state=$(ps -o stat= -p "$candidate" 2>/dev/null || :)
                    case "$state" in
                        ""|*Z*) continue ;;
                    esac
                    recovery_launcher=$candidate
                    break
                done
                [ -n "$recovery_launcher" ] && break
                count=$((count + 1))
                sleep .1
            done
            [ -n "$recovery_launcher" ] || {
                echo "Chrome launcher did not create a fresh live process after empty/escape" >&2
                ps -o pid,ppid,stat,cmd -p "$empty_launcher" >&2 || :
                tail -n 55 "$runtime/plate-$label.log" >&2 || :
                exit 1
            }
            # Process existence precedes the Wayland layer's keyboard-enter.
            # The first launch already uses this compositor focus-settle budget;
            # require the same real mapped-seat path on the recovery launch.
            sleep .65
            WAYLAND_DISPLAY=wayland-0 wtype -d 25 "RiceBowl CI Chrome Witness" -s 1500 -k Return \
                >"$runtime/chrome-recovery-wtype.log" 2>&1
            count=0
            while [ ! -s "$RICEBOWL_CI_CHROME_LAUNCH_LOG" ] && [ "$count" -lt 40 ]; do
                count=$((count + 1))
                sleep .1
            done
            [ "$(cat "$RICEBOWL_CI_CHROME_LAUNCH_LOG" 2>/dev/null || :)" = keyboard-launch-received ] || {
                echo "Chrome normal app action not restored after empty/error" >&2
                ps -o pid,ppid,stat,cmd -p "$recovery_launcher" >&2 || :
                cat "$runtime/chrome-recovery-wtype.log" >&2 || :
                tail -n 65 "$RICEBOWL_CI_FUZZEL_WL_LOG" >&2 || :
                tail -n 50 "$runtime/plate-$label.log" >&2 || :
                WAYLAND_DISPLAY=wayland-0 grim - \
                    >"$source_root/dist/riceplate-native-preview/creator-output-matrix/chrome-recovery-failed.png" || :
                exit 1;
            }
            kill -0 "$plate"
            echo "SG1 Chrome real busy/empty/Escape/recovery launcher receipts PASS"
            echo "Verified Chrome Fuzzel pointer, real keyboard search, Enter, and private Exec under labwc"
            # Launcher unavailable/error (SG1 Top gap 2). A process's PATH is
            # fixed at start, so run a second Chrome shell whose private PATH
            # holds only $runtime/fz-bin; fuzzel is genuinely absent from it
            # (ENOENT), then replaced by a crashing stub, then the real
            # binary, all without restarting RicePlate.
            kill "$plate"
            wait "$plate" 2>/dev/null || :
            plate=
            fz_log="$runtime/plate-chrome-fz.log"
            mkdir -m 0700 "$runtime/fz-bin"
            RICEBOWL_DE_SHELL_CHILD=1 RICEBOWL_DE_READY_FD=3 \
                PATH="$runtime/fz-bin" WAYLAND_DISPLAY=wayland-0 "$native" --recipe "$recipe" \
                3>"$runtime/frame-chrome-fz.ready" >"$fz_log" 2>&1 &
            plate=$!
            count=0
            until [ "$(cat "$runtime/frame-chrome-fz.ready" 2>/dev/null || :)" = RICEPLATE_READY_V1 ] \
                || [ "$count" -ge 50 ]; do
                kill -0 "$plate" || break
                count=$((count + 1))
                sleep .1
            done
            [ "$(cat "$runtime/frame-chrome-fz.ready" 2>/dev/null || :)" = RICEPLATE_READY_V1 ] || {
                echo "Chrome (no-fuzzel PATH) shell did not become ready" >&2
                tail -n 40 "$fz_log" >&2 || :
                exit 1
            }
            chrome_click() {
                WAYLAND_DISPLAY=wayland-0 "$clicker" --move-only 500 500 1366 768
                sleep .12
                WAYLAND_DISPLAY=wayland-0 "$clicker" 28 746 1366 768
            }
            fz_count() {
                n=$(grep -c "$1" "$fz_log" || :)
                echo "${n:-0}"
            }
            crash_count() {
                n=$(grep -c started "$runtime/fz-crash.log" 2>/dev/null || :)
                echo "${n:-0}"
            }
            # 1. Fuzzel binary absent: each click reports ENOENT, nothing is
            # started, no launcher is ever considered busy, shell stays up.
            for attempt in 1 2; do
                chrome_click
                count=0
                while [ "$count" -lt 30 ] \
                    && [ "$(fz_count "cannot open application launcher: No such file")" -lt "$attempt" ]; do
                    count=$((count + 1))
                    sleep .1
                done
                [ "$(fz_count "cannot open application launcher: No such file")" -eq "$attempt" ] || {
                    echo "Chrome click $attempt with fuzzel absent was not reported as unavailable" >&2
                    tail -n 30 "$fz_log" >&2 || :
                    exit 1
                }
                test -z "$(pgrep -u "$(id -u)" -x fuzzel || :)" || {
                    echo "Chrome started a launcher although fuzzel is absent" >&2; exit 1; }
                kill -0 "$plate"
            done
            [ "$(fz_count "external launcher already active")" -eq 0 ] || {
                echo "Chrome failed spawn left the launcher falsely busy" >&2; exit 1; }
            # 2. Fuzzel starts but dies at once (non-zero exit, then SIGSEGV
            # like the labwc 0.7.1 keymap crash). Every click must start a new
            # attempt: a dead child must be reaped, never held as busy.
            cat >"$runtime/fz-bin/fuzzel" <<EOF
#!/bin/sh
echo started >>"$runtime/fz-crash.log"
if [ -e "$runtime/fz-crash.mark" ]; then
    ulimit -c 0
    kill -SEGV \$\$
fi
: >"$runtime/fz-crash.mark"
exit 70
EOF
            chmod 0700 "$runtime/fz-bin/fuzzel"
            for attempt in 1 2; do
                chrome_click
                count=0
                while [ "$count" -lt 30 ] \
                    && [ "$(crash_count)" -lt "$attempt" ]; do
                    count=$((count + 1))
                    sleep .1
                done
                [ "$(crash_count)" -eq "$attempt" ] || {
                    echo "Chrome click $attempt after a crashed launcher did not start a fresh one" >&2
                    tail -n 30 "$fz_log" >&2 || :
                    exit 1
                }
                sleep .4
                kill -0 "$plate"
            done
            [ "$(fz_count "external launcher already active")" -eq 0 ] || {
                echo "Chrome crashed launcher left the launcher falsely busy" >&2; exit 1; }
            test -z "$(pgrep -u "$(id -u)" -x fuzzel || :)"
            # 3. Real Fuzzel restored: the same running shell opens it.
            rm -f "$runtime/fz-bin/fuzzel"
            printf '#!/bin/sh\nexec "%s" "$@"\n' "$RICEBOWL_CI_FUZZEL_BIN" >"$runtime/fz-bin/fuzzel"
            chmod 0700 "$runtime/fz-bin/fuzzel"
            attach_seat_keyboard
            chrome_click
            count=0
            restored=
            while [ "$count" -lt 30 ]; do
                for candidate in $(pgrep -u "$(id -u)" -x fuzzel || :); do
                    state=$(ps -o stat= -p "$candidate" 2>/dev/null || :)
                    case "$state" in ""|*Z*) continue ;; esac
                    restored=$candidate
                    break
                done
                [ -n "$restored" ] && break
                count=$((count + 1))
                sleep .1
            done
            [ -n "$restored" ] || {
                echo "Chrome did not open Fuzzel after it was restored" >&2
                tail -n 40 "$fz_log" >&2 || :
                exit 1
            }
            sleep .65
            WAYLAND_DISPLAY=wayland-0 wtype -k Escape
            count=0
            while [ "$count" -lt 30 ]; do
                state=$(ps -o stat= -p "$restored" 2>/dev/null || :)
                case "$state" in ""|*Z*) break ;; esac
                count=$((count + 1))
                sleep .1
            done
            state=$(ps -o stat= -p "$restored" 2>/dev/null || :)
            case "$state" in
                ""|*Z*) : ;;
                *) echo "Restored Chrome Fuzzel ignored Escape" >&2; exit 1 ;;
            esac
            kill -0 "$plate"
            echo "SG1 Chrome launcher absent/crashing/restored receipts PASS"
        fi
        if [ "$label" = riceclip-actions ]; then
            # A real Wayland virtual-pointer click crosses the native panel,
            # the fixed action dispatcher and the GTK3 browser entrypoint.
            # The only shim logs argv before execing the real Python GUI.
            output=$(WAYLAND_DISPLAY=wayland-0 wlr-randr | sed -n "1s/[[:space:]].*//p")
            test -n "$output"
            WAYLAND_DISPLAY=wayland-0 wlr-randr --output "$output" \
                --custom-mode 1366x768@60Hz --scale 1
            sleep 0.35
            WAYLAND_DISPLAY=wayland-0 grim - >"$runtime/riceclip-panel-before.png"
            test ! -e "$runtime/clip-action-argv.log"
            WAYLAND_DISPLAY=wayland-0 "$clicker" 135 20 1366 768
            count=0
            while [ ! -s "$runtime/clip-action-argv.log" ] && [ "$count" -lt 30 ]; do
                count=$((count + 1))
                sleep 0.1
            done
            expected=$(printf "de\nclip\n--clip-op\ngui")
            actual=$(cat "$runtime/clip-action-argv.log" 2>/dev/null || :)
            if [ "$actual" != "$expected" ] || [ ! -s "$runtime/clip-action-gui.pid" ]; then
                echo "RiceClip panel click did not dispatch the exact safe GUI command" >&2
                exit 1
            fi
            clip_pid=$(cat "$runtime/clip-action-gui.pid")
            case "$clip_pid" in
                ""|*[!0-9]*) echo "Invalid RiceClip GUI PID" >&2; exit 1 ;;
            esac
            count=0
            while [ "$count" -lt 30 ]; do
                kill -0 "$clip_pid" 2>/dev/null || {
                    echo "RiceClip GTK client exited before compositor capture" >&2
                    exit 1
                }
                sleep 0.15
                WAYLAND_DISPLAY=wayland-0 grim - >"$runtime/riceclip-panel-after.png"
                if /usr/bin/python3 - "$runtime/riceclip-panel-before.png" \
                    "$runtime/riceclip-panel-after.png" <<"PY"
from PIL import Image, ImageChops
import sys
with Image.open(sys.argv[1]) as before, Image.open(sys.argv[2]) as after:
    before.load()
    after.load()
    if before.size != (1366, 768) or after.size != before.size:
        raise SystemExit(1)
    diff = ImageChops.difference(before.convert("RGB"), after.convert("RGB"))
    raise SystemExit(0 if sum(any(pixel) for pixel in diff.getdata()) > 15000 else 1)
PY
                then
                    break
                fi
                count=$((count + 1))
            done
            if [ "$count" -eq 30 ]; then
                echo "RiceClip GTK window did not appear on the compositor output" >&2
                exit 1
            fi
            kill -0 "$plate"
            artifact="$source_root/dist/riceplate-native-preview"
            cp "$runtime/riceclip-panel-after.png" \
                "$artifact/riceclip-panel-action-1366x768.png"
            /usr/bin/python3 - "$artifact/riceclip-panel-action-1366x768.png" \
                "$artifact/riceclip-panel-action-1366x768.json" <<"PY"
import hashlib
import json
import os
from pathlib import Path
import sys
from PIL import Image
image, manifest = map(Path, sys.argv[1:])
with Image.open(image) as screenshot:
    screenshot.load()
    dimensions = screenshot.size
manifest.write_text(json.dumps({
    "source": "real headless labwc compositor, grim",
    "renderer": "pixman",
    "wayland_pointer_click": [135, 20],
    "action": "clip-history",
    "gui": "real GTK3 RiceClip client, watcher absent",
    "command_verified": ["de", "clip", "--clip-op", "gui"],
    "resolution": dimensions,
    "sha256": hashlib.sha256(image.read_bytes()).hexdigest(),
    "commit": os.environ.get("GITHUB_SHA", "unavailable"),
    "run_id": os.environ.get("GITHUB_RUN_ID", "unavailable"),
}, indent=2) + "\n")
PY
            kill "$clip_pid" 2>/dev/null || :
            rm -f "$runtime/clip-action-gui.pid"
            echo "Real native RicePlate click launched the on-demand GTK RiceClip browser"
        fi
        if [ "$label" = xp-luna-columns-notifications-scroll ]; then
            # A real Wayland virtual pointer must change the visible RicePop
            # page, then restore it with the opposite axis. The preview has
            # seven offline sample notices and never reads the host Mako log.
            WAYLAND_DISPLAY=wayland-0 "$clicker" --move-only 100 600 1366 768
            sleep 0.25
            WAYLAND_DISPLAY=wayland-0 grim - > "$runtime/$label-hover.png"
            cp "$runtime/$label-hover.png" "$source_root/dist/riceplate-native-preview/$label-hover.png"
            WAYLAND_DISPLAY=wayland-0 "$clicker" --scroll-down 100 600 1366 768
            sleep 0.25
            WAYLAND_DISPLAY=wayland-0 grim - > "$runtime/$label-paged.png"
            cp "$runtime/$label-paged.png" "$source_root/dist/riceplate-native-preview/$label-paged.png"
            WAYLAND_DISPLAY=wayland-0 "$clicker" --scroll-up 100 600 1366 768
            sleep 0.25
            WAYLAND_DISPLAY=wayland-0 grim - > "$runtime/$label-restored.png"
            cp "$runtime/$label-restored.png" "$source_root/dist/riceplate-native-preview/$label-restored.png"
            kill -0 "$plate"
            echo "Native RicePop notification wheel paged and reversed in labwc"
        fi
        if [ "$label" = desktop-v5 ]; then
            # Exercise output reconfiguration while the SAME native shell is
            # running. These are actual compositor screenshots, not mockups.
            # The surrounding sh -c payload is single-quoted: use only
            # double quotes here so no part is evaluated by the parent shell.
            output=$(WAYLAND_DISPLAY=wayland-0 wlr-randr | sed -n "1s/[[:space:]].*//p")
            if [ -z "$output" ]; then
                echo "No headless output found for multi-size Wayland capture" >&2
                exit 1
            fi
            for mode in 1024x768 1366x768 1920x1080; do
                WAYLAND_DISPLAY=wayland-0 wlr-randr --output "$output" --custom-mode "${mode}@60Hz" --scale 1
                sleep 0.5
                WAYLAND_DISPLAY=wayland-0 grim - > "$runtime/desktop-v5-$mode.png"
                cp "$runtime/desktop-v5-$mode.png" \
                   "$source_root/dist/riceplate-native-preview/desktop-v5-$mode.png"
                echo "Captured native desktop-v5 at $mode"
            done
            WAYLAND_DISPLAY=wayland-0 wlr-randr --output "$output" --custom-mode 1366x768@60Hz --scale 1.25
            sleep 0.5
            WAYLAND_DISPLAY=wayland-0 grim - > "$runtime/desktop-v5-scale-125.png"
            cp "$runtime/desktop-v5-scale-125.png" \
               "$source_root/dist/riceplate-native-preview/desktop-v5-scale-125.png"
            echo "Captured native desktop-v5 at fractional scale 1.25"
            # A fractional-scale screenshot must not silently contaminate all
            # later recipe captures. In particular, the nominal Luna 1x menu,
            # icons and OSD need their own explicit output geometry.
            WAYLAND_DISPLAY=wayland-0 wlr-randr --output "$output" --custom-mode 1366x768@60Hz --scale 1
            sleep 0.5
        fi
        if [ "$label" = xp-luna-columns ]; then
            # Capture closed AND opened menus from the same running native
            # shell and swaybg process. Comparing two separately launched
            # wallpaper sessions can report irrelevant panel/background diffs
            # instead of the actual menu change. The virtual pointer provides
            # a genuine compositor-delivered Start click at each geometry.
            output=$(WAYLAND_DISPLAY=wayland-0 wlr-randr | sed -n "1s/[[:space:]].*//p")
            if [ -z "$output" ]; then
                echo "No headless output for Luna live-geometry capture" >&2
                exit 1
            fi
            for mode in 1024x768 1366x768 1920x1080; do
                WAYLAND_DISPLAY=wayland-0 wlr-randr --output "$output" --custom-mode "${mode}@60Hz" --scale 1
                sleep 0.65
                WAYLAND_DISPLAY=wayland-0 grim - > "$runtime/$label-$mode.png"
                cp "$runtime/$label-$mode.png" \
                   "$source_root/dist/riceplate-native-preview/$label-$mode.png"
                height=${mode#*x}
                WAYLAND_DISPLAY=wayland-0 "$clicker" 35 "$((height - 20))" "${mode%x*}" "$height"
                sleep 0.35
                WAYLAND_DISPLAY=wayland-0 grim - > "$runtime/xp-luna-columns-menu-$mode.png"
                cp "$runtime/xp-luna-columns-menu-$mode.png" \
                   "$source_root/dist/riceplate-native-preview/xp-luna-columns-menu-$mode.png"
                WAYLAND_DISPLAY=wayland-0 "$clicker" 35 "$((height - 20))" "${mode%x*}" "$height"
                sleep 0.25
                echo "Captured live Luna closed/open pair at $mode scale 1"
            done
            WAYLAND_DISPLAY=wayland-0 wlr-randr --output "$output" --custom-mode 1366x768@60Hz --scale 1.25
            sleep 0.65
            WAYLAND_DISPLAY=wayland-0 grim - > "$runtime/$label-scale-125.png"
            cp "$runtime/$label-scale-125.png" \
               "$source_root/dist/riceplate-native-preview/$label-scale-125.png"
            WAYLAND_DISPLAY=wayland-0 "$clicker" 35 748 1366 768
            sleep 0.35
            WAYLAND_DISPLAY=wayland-0 grim - > "$runtime/xp-luna-columns-menu-scale-125.png"
            cp "$runtime/xp-luna-columns-menu-scale-125.png" \
               "$source_root/dist/riceplate-native-preview/xp-luna-columns-menu-scale-125.png"
            # Emit only menu-geometry diagnostics for the direct Full-HD ->
            # fractional-scale transition. No user data or full logs are
            # archived; this identifies whether the pending layer configure
            # or the virtual-pointer delivery made an opened frame invisible.
            echo "Luna 125% live output:"
            WAYLAND_DISPLAY=wayland-0 wlr-randr | sed -n "1,9p"
            grep -E "RicePlate: (menu trace|ignoring superseded native menu|compositor proposed unsupported native menu|native menu buffer unavailable|cannot allocate native menu)" \
                "$runtime/plate-$label.log" | tail -n 22 || true
            WAYLAND_DISPLAY=wayland-0 "$clicker" 35 748 1366 768
            sleep 0.25
            echo "Captured live Luna closed/open pair at 1366x768 scale 1.25"
            WAYLAND_DISPLAY=wayland-0 wlr-randr --output "$output" --custom-mode 1366x768@60Hz --scale 1
            sleep 0.5
        fi
        if [ "$label" = xp-luna-columns ]; then
            # In contrast to --preview-menu, these are real compositor pointer
            # clicks on the green Start button of a running native shell.
            # Preserve genuine open and closed frames as CI evidence.
            for geometry in 1024x768 1920x1080 scale-125; do
                case "$geometry" in
                    1024x768) mode=1024x768; width=1024; height=768; scale=1 ;;
                    1920x1080) mode=1920x1080; width=1920; height=1080; scale=1 ;;
                    scale-125) mode=1366x768; width=1366; height=768; scale=1.25 ;;
                esac
                WAYLAND_DISPLAY=wayland-0 wlr-randr --output "$output" \
                    --custom-mode "${mode}@60Hz" --scale "$scale"
                sleep 0.65
                kill -0 "$plate"
                button_y=$((height - 20))
                if [ "$geometry" = 1024x768 ]; then
                    # Real compositor-delivered motion, with no click:
                    # two screenshots prove Start has an interactive hover
                    # face independently of opening the menu. Grim excludes
                    # the cursor itself; a no-op hover yields equal PNGs.
                    WAYLAND_DISPLAY=wayland-0 "$clicker" --move-only 250 "$button_y" "$width" "$height"
                    sleep 0.35
                    WAYLAND_DISPLAY=wayland-0 grim - > "$runtime/xp-luna-pointer-start-idle-$geometry.png"
                    cp "$runtime/xp-luna-pointer-start-idle-$geometry.png" \
                       "$source_root/dist/riceplate-native-preview/xp-luna-pointer-start-idle-$geometry.png"
                    WAYLAND_DISPLAY=wayland-0 "$clicker" --move-only 35 "$button_y" "$width" "$height"
                    sleep 0.35
                    WAYLAND_DISPLAY=wayland-0 grim - > "$runtime/xp-luna-pointer-start-hover-$geometry.png"
                    cp "$runtime/xp-luna-pointer-start-hover-$geometry.png" \
                       "$source_root/dist/riceplate-native-preview/xp-luna-pointer-start-hover-$geometry.png"
                    if cmp -s "$runtime/xp-luna-pointer-start-idle-$geometry.png" \
                              "$runtime/xp-luna-pointer-start-hover-$geometry.png"; then
                        echo "Native Luna Start hover produced no compositor-visible state" >&2
                        exit 1
                    fi
                    echo "Captured native Luna idle/hover pointer frames at $geometry"
                fi
                WAYLAND_DISPLAY=wayland-0 "$clicker" 35 "$button_y" "$width" "$height"
                sleep 0.35
                WAYLAND_DISPLAY=wayland-0 grim - > "$runtime/xp-luna-pointer-open-$geometry.png"
                cp "$runtime/xp-luna-pointer-open-$geometry.png" \
                   "$source_root/dist/riceplate-native-preview/xp-luna-pointer-open-$geometry.png"
                if [ "$geometry" = 1024x768 ]; then
                    # Exercise real header and list hits through labwc. The
                    # logical menu is 320x304, but 1024px Luna presents it at
                    # a larger compositor-confirmed size (normally 400x380).
                    # Derive pointer axes from the real visible surface.
                    menu_size=$(sed -n "s/.*menu trace show Some(((\([0-9][0-9]*\), \([0-9][0-9]*\)), true)).*/\1 \2/p" \
                        "$runtime/plate-$label.log" | tail -n 1)
                    case "$menu_size" in
                        "320 304"|"360 342"|"400 380"|"480 456"|"560 532") ;;
                        *)
                            echo "Native Luna menu geometry trace is missing or unsupported: $menu_size" >&2
                            tail -n 25 "$runtime/plate-$label.log" >&2
                            exit 1 ;;
                    esac
                    menu_width=${menu_size% *}
                    menu_height=${menu_size#* }
                    luna_pointer_x() {
                        printf "%s\n" "$(($1 * menu_width / 320))"
                    }
                    luna_pointer_y() {
                        # Schema-v13 Luna has a 30 px taskbar (decision D3).
                        printf "%s\n" "$((height - 30 - menu_height + $1 * menu_height / 304))"
                    }
                    header_y=$(luna_pointer_y 16)
                    WAYLAND_DISPLAY=wayland-0 "$clicker" "$(luna_pointer_x 220)" "$header_y" "$width" "$height"
                    sleep 0.35
                    WAYLAND_DISPLAY=wayland-0 grim - > "$runtime/xp-luna-pointer-find-$geometry.png"
                    cp "$runtime/xp-luna-pointer-find-$geometry.png" \
                       "$source_root/dist/riceplate-native-preview/xp-luna-pointer-find-$geometry.png"
                    # A compositor-delivered wheel axis must page long search
                    # results while the popup remains open and interactive.
                    # Capture hover separately so highlight-only motion cannot
                    # masquerade as successful paging in the pixel assertion.
                    # Match the wheel-event coordinates so pointer motion
                    # cannot change the selected search row between the hover
                    # baseline and the reverse-wheel restoration. This matters
                    # now that Luna searches eight rather than six actions.
                    WAYLAND_DISPLAY=wayland-0 "$clicker" --move-only "$(luna_pointer_x 220)" "$(luna_pointer_y 261)" "$width" "$height"
                    sleep 0.35
                    WAYLAND_DISPLAY=wayland-0 grim - > "$runtime/xp-luna-pointer-find-hover-$geometry.png"
                    cp "$runtime/xp-luna-pointer-find-hover-$geometry.png" \
                       "$source_root/dist/riceplate-native-preview/xp-luna-pointer-find-hover-$geometry.png"
                    WAYLAND_DISPLAY=wayland-0 "$clicker" --scroll-down "$(luna_pointer_x 220)" "$(luna_pointer_y 176)" "$width" "$height"
                    sleep 0.35
                    WAYLAND_DISPLAY=wayland-0 grim - > "$runtime/xp-luna-pointer-find-paged-$geometry.png"
                    cp "$runtime/xp-luna-pointer-find-paged-$geometry.png" \
                       "$source_root/dist/riceplate-native-preview/xp-luna-pointer-find-paged-$geometry.png"
                    # Reverse the real wheel axis without closing the menu.
                    # Land on the last selected row of the scrolled page:
                    # pointer motion alone must NOT restore the first page.
                    # Only the negative compositor axis event can do that.
                    WAYLAND_DISPLAY=wayland-0 "$clicker" --scroll-up "$(luna_pointer_x 220)" "$(luna_pointer_y 261)" "$width" "$height"
                    sleep 0.35
                    WAYLAND_DISPLAY=wayland-0 grim - > "$runtime/xp-luna-pointer-find-restored-$geometry.png"
                    cp "$runtime/xp-luna-pointer-find-restored-$geometry.png" \
                       "$source_root/dist/riceplate-native-preview/xp-luna-pointer-find-restored-$geometry.png"
                    WAYLAND_DISPLAY=wayland-0 "$clicker" "$(luna_pointer_x 220)" "$header_y" "$width" "$height"
                    sleep 0.35
                    WAYLAND_DISPLAY=wayland-0 "$clicker" "$(luna_pointer_x 284)" "$header_y" "$width" "$height"
                    sleep 0.35
                    WAYLAND_DISPLAY=wayland-0 grim - > "$runtime/xp-luna-pointer-saved-$geometry.png"
                    cp "$runtime/xp-luna-pointer-saved-$geometry.png" \
                       "$source_root/dist/riceplate-native-preview/xp-luna-pointer-saved-$geometry.png"
                    WAYLAND_DISPLAY=wayland-0 "$clicker" "$(luna_pointer_x 284)" "$header_y" "$width" "$height"
                    sleep 0.35
                    WAYLAND_DISPLAY=wayland-0 grim - > "$runtime/xp-luna-pointer-return-$geometry.png"
                    cp "$runtime/xp-luna-pointer-return-$geometry.png" \
                       "$source_root/dist/riceplate-native-preview/xp-luna-pointer-return-$geometry.png"
                    # All Programs is now the actual bottom-left XP tile;
                    # click its moved real hitbox, then test the real Back action.
                    WAYLAND_DISPLAY=wayland-0 "$clicker" "$(luna_pointer_x 60)" "$(luna_pointer_y 256)" "$width" "$height"
                    sleep 0.35
                    WAYLAND_DISPLAY=wayland-0 grim - > "$runtime/xp-luna-pointer-programs-$geometry.png"
                    cp "$runtime/xp-luna-pointer-programs-$geometry.png" \
                       "$source_root/dist/riceplate-native-preview/xp-luna-pointer-programs-$geometry.png"
                    WAYLAND_DISPLAY=wayland-0 "$clicker" "$(luna_pointer_x 220)" "$header_y" "$width" "$height"
                    sleep 0.35
                    WAYLAND_DISPLAY=wayland-0 grim - > "$runtime/xp-luna-pointer-programs-back-$geometry.png"
                    cp "$runtime/xp-luna-pointer-programs-back-$geometry.png" \
                       "$source_root/dist/riceplate-native-preview/xp-luna-pointer-programs-back-$geometry.png"
                    # The real full-size XP footer now has three independent
                    # hit boxes. Move without clicking: do not lock CI or log
                    # out the isolated labwc session during visual QA.
                    WAYLAND_DISPLAY=wayland-0 "$clicker" --move-only "$(luna_pointer_x 45)" "$(luna_pointer_y 289)" "$width" "$height"
                    sleep 0.25
                    WAYLAND_DISPLAY=wayland-0 grim - > "$runtime/xp-luna-footer-lock-hover-$geometry.png"
                    cp "$runtime/xp-luna-footer-lock-hover-$geometry.png" \
                       "$source_root/dist/riceplate-native-preview/xp-luna-footer-lock-hover-$geometry.png"
                    WAYLAND_DISPLAY=wayland-0 "$clicker" --move-only "$(luna_pointer_x 138)" "$(luna_pointer_y 289)" "$width" "$height"
                    sleep 0.25
                    WAYLAND_DISPLAY=wayland-0 grim - > "$runtime/xp-luna-footer-logout-hover-$geometry.png"
                    cp "$runtime/xp-luna-footer-logout-hover-$geometry.png" \
                       "$source_root/dist/riceplate-native-preview/xp-luna-footer-logout-hover-$geometry.png"
                    if cmp -s "$runtime/xp-luna-footer-lock-hover-$geometry.png" \
                              "$runtime/xp-luna-footer-logout-hover-$geometry.png"; then
                        echo "XP Luna native Lock footer hover did not redraw independently" >&2
                        exit 1
                    fi
                    # Exercise real labwc pointer motion across the new XP
                    # places and existing Session rows on 1024x768. The popup
                    # has compositor-reported geometry; hit centers remain
                    # logical y=70 (My Recent Documents) and y=241 (Run)
                    # at every presentation size.
                    WAYLAND_DISPLAY=wayland-0 "$clicker" --move-only "$(luna_pointer_x 190)" "$(luna_pointer_y 70)" "$width" "$height"
                    sleep 0.35
                    WAYLAND_DISPLAY=wayland-0 grim - > "$runtime/xp-luna-pointer-places-documents-$geometry.png"
                    cp "$runtime/xp-luna-pointer-places-documents-$geometry.png" \
                       "$source_root/dist/riceplate-native-preview/xp-luna-pointer-places-documents-$geometry.png"
                    WAYLAND_DISPLAY=wayland-0 "$clicker" --move-only "$(luna_pointer_x 190)" "$(luna_pointer_y 241)" "$width" "$height"
                    sleep 0.35
                    WAYLAND_DISPLAY=wayland-0 grim - > "$runtime/xp-luna-pointer-session-logout-$geometry.png"
                    cp "$runtime/xp-luna-pointer-session-logout-$geometry.png" \
                       "$source_root/dist/riceplate-native-preview/xp-luna-pointer-session-logout-$geometry.png"
                    if cmp -s "$runtime/xp-luna-pointer-places-documents-$geometry.png" \
                              "$runtime/xp-luna-pointer-session-logout-$geometry.png"; then
                        echo "XP Luna Places and Session hover did not alter the native compositor frame" >&2
                        exit 1
                    fi
                    # Pin one validated action with a real compositor
                    # right-button press, open Saved, then unpin it there.
                    # This must work without any keyboard-only F2 shortcut.
                    WAYLAND_DISPLAY=wayland-0 "$clicker" "$(luna_pointer_x 220)" "$header_y" "$width" "$height"
                    sleep 0.2
                    WAYLAND_DISPLAY=wayland-0 "$clicker" --right-click "$(luna_pointer_x 60)" "$(luna_pointer_y 256)" "$width" "$height"
                    sleep 0.2
                    WAYLAND_DISPLAY=wayland-0 "$clicker" "$(luna_pointer_x 284)" "$header_y" "$width" "$height"
                    sleep 0.35
                    WAYLAND_DISPLAY=wayland-0 grim - > "$runtime/xp-luna-pointer-saved-pinned-$geometry.png"
                    cp "$runtime/xp-luna-pointer-saved-pinned-$geometry.png" \
                       "$source_root/dist/riceplate-native-preview/xp-luna-pointer-saved-pinned-$geometry.png"
                    WAYLAND_DISPLAY=wayland-0 "$clicker" --right-click "$(luna_pointer_x 60)" "$(luna_pointer_y 128)" "$width" "$height"
                    sleep 0.35
                    WAYLAND_DISPLAY=wayland-0 grim - > "$runtime/xp-luna-pointer-saved-unpinned-$geometry.png"
                    cp "$runtime/xp-luna-pointer-saved-unpinned-$geometry.png" \
                       "$source_root/dist/riceplate-native-preview/xp-luna-pointer-saved-unpinned-$geometry.png"
                    WAYLAND_DISPLAY=wayland-0 "$clicker" "$(luna_pointer_x 284)" "$header_y" "$width" "$height"
                    sleep 0.2
                    kill -0 "$plate"
                    echo "Clicked native Luna Find/Back, Saved/Back and right-click pin/unpin at $geometry"
                fi
                WAYLAND_DISPLAY=wayland-0 "$clicker" 35 "$button_y" "$width" "$height"
                sleep 0.35
                WAYLAND_DISPLAY=wayland-0 grim - > "$runtime/xp-luna-pointer-closed-$geometry.png"
                cp "$runtime/xp-luna-pointer-closed-$geometry.png" \
                   "$source_root/dist/riceplate-native-preview/xp-luna-pointer-closed-$geometry.png"
                kill -0 "$plate"
                echo "Clicked Luna Start open/closed at $geometry scale $scale"
            done
            WAYLAND_DISPLAY=wayland-0 wlr-randr --output "$output" --custom-mode 1366x768@60Hz --scale 1
            sleep 0.5
            # Restore a neutral desktop state after opening and closing the
            # Start menu at three resolutions. The new larger Luna menu can
            # otherwise still own input while the compositor finishes its
            # output reconfiguration, invalidating a desktop-icon click test.
            WAYLAND_DISPLAY=wayland-0 wtype -k Escape
            sleep 0.9
            # SG1: a genuine compositor-delivered secondary press on the XP clock
            # opens the local tray menu. A secondary press on an open menu row
            # must NEVER activate it (the legacy handler accepted both buttons).
            # Finally, a primary pointer press on X must close the menu.
            # Keep all clicks and screenshots in disposable headless labwc.
            WAYLAND_DISPLAY=wayland-0 grim - > "$runtime/xp-luna-tray-closed-before.png"
            WAYLAND_DISPLAY=wayland-0 "$clicker" --right-click 1320 748 1366 768
            sleep 0.35
            WAYLAND_DISPLAY=wayland-0 grim - > "$runtime/xp-luna-tray-open.png"
            WAYLAND_DISPLAY=wayland-0 "$clicker" --right-click 1100 540 1366 768
            sleep 0.35
            WAYLAND_DISPLAY=wayland-0 grim - > "$runtime/xp-luna-tray-after-right.png"
            /usr/bin/python3 - "$runtime/xp-luna-tray-closed-before.png" \
                "$runtime/xp-luna-tray-open.png" \
                "$runtime/xp-luna-tray-after-right.png" <<"PY"
from PIL import Image, ImageChops
import sys

with Image.open(sys.argv[1]) as original, \
     Image.open(sys.argv[2]) as opened, \
     Image.open(sys.argv[3]) as secondary:
    assert original.size == opened.size == secondary.size == (1366, 768)
    # Output-right/bottom tray popup: 288x240, right 8, bottom panel+8.
    popup = (1070, 480, 1358, 720)
    header = (1078, 486, 1312, 514)
    initial = ImageChops.difference(
        original.convert("RGB").crop(popup),
        opened.convert("RGB").crop(popup))
    changed = sum(max(pixel) > 20 for pixel in initial.getdata())
    assert changed > 2000, f"Clock context menu did not open: {changed} pixels"
    stable = ImageChops.difference(
        opened.convert("RGB").crop(header),
        secondary.convert("RGB").crop(header))
    changed = sum(max(pixel) > 20 for pixel in stable.getdata())
    assert changed < 50, (
        f"Secondary click dismissed/replaced the live tray menu: {changed} header pixels")
PY
            WAYLAND_DISPLAY=wayland-0 "$clicker" 1335 495 1366 768
            sleep 0.3
            WAYLAND_DISPLAY=wayland-0 grim - > "$runtime/xp-luna-tray-closed-after.png"
            /usr/bin/python3 - "$runtime/xp-luna-tray-open.png" \
                "$runtime/xp-luna-tray-closed-after.png" <<"PY"
from PIL import Image, ImageChops
import sys

with Image.open(sys.argv[1]) as opened, Image.open(sys.argv[2]) as closed:
    assert opened.size == closed.size == (1366, 768)
    header = (1078, 486, 1312, 514)
    delta = ImageChops.difference(
        opened.convert("RGB").crop(header),
        closed.convert("RGB").crop(header))
    changed = sum(max(pixel) > 20 for pixel in delta.getdata())
    assert changed > 500, f"Primary click did not close Luna tray menu: {changed} pixels"
PY
            cp "$runtime/xp-luna-tray-open.png" \
               "$source_root/dist/riceplate-native-preview/xp-luna-tray-real-open.png"
            cp "$runtime/xp-luna-tray-after-right.png" \
               "$source_root/dist/riceplate-native-preview/xp-luna-tray-real-secondary.png"
            cp "$runtime/xp-luna-tray-closed-after.png" \
               "$source_root/dist/riceplate-native-preview/xp-luna-tray-real-closed.png"
            echo "Verified native Luna tray secondary-click no-activation and primary close via labwc"
            # A fresh clock context menu is activated using the actual
            # compositor-delivered keyboard Return. The fixed GUI entrypoint
            # is intercepted by a process-private argv witness (never a
            # test of real host settings or timezone).
            test ! -e "$runtime/tray-settings-argv.log"
            WAYLAND_DISPLAY=wayland-0 "$clicker" --right-click 1320 748 1366 768
            sleep 0.55
            WAYLAND_DISPLAY=wayland-0 wtype -k Return
            count=0
            while [ ! -s "$runtime/tray-settings-argv.log" ] && [ "$count" -lt 30 ]; do
                count=$((count + 1))
                sleep 0.1
            done
            expected=$(printf "%s\n" de settings --luna --page timezone)
            actual=$(cat "$runtime/tray-settings-argv.log" 2>/dev/null || :)
            if [ "$actual" != "$expected" ]; then
                echo "Luna clock tray keyboard Enter did not dispatch exact settings argv" >&2
                tail -n 40 "$runtime/plate-$label.log" >&2
                exit 1
            fi
            kill -0 "$plate"
            echo "Verified Luna clock tray keyboard action through real labwc and exact argv"
            WAYLAND_DISPLAY=wayland-0 wtype -k Escape
            sleep 0.2
            # XP semantics: first compositor-delivered click selects;
            # two subsequent clicks within 650 ms activate the safe Gio target.
            # All events run in isolated labwc with a private Gio stand-in.
            test ! -e "$runtime/trash-gio.log"
            WAYLAND_DISPLAY=wayland-0 "$clicker" 68 435 1366 768
            sleep 0.2
            if [ -e "$runtime/trash-gio.log" ]; then
                echo "Luna single-select unexpectedly opened a desktop location" >&2
                echo "Unexpected Gio argv:" >&2
                cat "$runtime/trash-gio.log" >&2
                tail -n 35 "$runtime/plate-$label.log" >&2
                exit 1
            fi
            WAYLAND_DISPLAY=wayland-0 grim - > "$runtime/xp-luna-icon-selected.png"
            cp "$runtime/xp-luna-icon-selected.png" \
               "$source_root/dist/riceplate-native-preview/xp-luna-icon-selected.png"
            # Expire the initial click, then immediately perform a fresh pair.
            sleep 0.85
            WAYLAND_DISPLAY=wayland-0 "$clicker" 68 435 1366 768
            WAYLAND_DISPLAY=wayland-0 "$clicker" 68 435 1366 768
            count=0
            while [ ! -s "$runtime/trash-gio.log" ] && [ "$count" -lt 25 ]; do
                count=$((count + 1))
                sleep 0.1
            done
            expected=$(printf "open\ntrash:///")
            actual=$(cat "$runtime/trash-gio.log" 2>/dev/null || :)
            if [ "$actual" != "$expected" ]; then
                echo "Luna Recycle Bin compositor click did not issue safe Gio open" >&2
                exit 1
            fi
            kill -0 "$plate"
            WAYLAND_DISPLAY=wayland-0 grim - > "$runtime/xp-luna-recycle-bin-click.png"
            cp "$runtime/xp-luna-recycle-bin-click.png" \
               "$source_root/dist/riceplate-native-preview/xp-luna-recycle-bin-click.png"
            echo "Verified Luna single-select and double-open through real pointer/Gio events"
            # Regression for issue #328: Bottom-layer native shortcuts must
            # become keyboard-reachable after an intentional, real pointer
            # selection. The shared 8px focus overlay requires a genuine
            # labwc wl_keyboard.enter; pure Rust selectors cannot fake this.
            rm -f "$runtime/trash-gio.log"
            WAYLAND_DISPLAY=wayland-0 grim - > "$runtime/luna-shortcut-before-prefix.png"
            cp "$runtime/luna-shortcut-before-prefix.png" \
                "$source_root/dist/riceplate-native-preview/luna-shortcut-before-prefix.png"
            # The persistent keyboard must have been announced to this
            # RicePlate instance before the pointer initiates keyboard focus.
            # Only the real compositor keyboard Enter authorizes typing.
            test "$(grep -Fc "RicePlate: XDG seat keyboard announced" \
                "$runtime/plate-$label.log" || :)" -gt 0 || {
                echo "Persistent keyboard was not announced to native shortcuts" >&2
                tail -n 40 "$runtime/plate-$label.log" >&2
                exit 1
            }
            shortcut_confirms_before=$(grep -Fc \
                "RicePlate: compositor confirmed Luna shortcut keyboard focus" \
                "$runtime/plate-$label.log" || :)
            shortcut_preserved_before=$(grep -Fc \
                "RicePlate: preserved compositor-confirmed Luna shortcut keyboard focus" \
                "$runtime/plate-$label.log" || :)
            # Maintain one real Wayland pointer connection while labwc moves
            # keyboard focus. Disconnecting immediately after pointer up can
            # remove the only CI pointer device and revoke a pending lease.
            # The selected icon still requires genuine same-seat wl_keyboard.enter.
            WAYLAND_DISPLAY=wayland-0 "$clicker" --hold-ms 12000 68 435 1366 768 \
                >"$runtime/luna-shortcut-pointer.log" 2>&1 &
            shortcut_clicker=$!
            count=0
            while [ "$count" -lt 30 ]; do
                shortcut_confirms_after=$(grep -Fc \
                    "RicePlate: compositor confirmed Luna shortcut keyboard focus" \
                    "$runtime/plate-$label.log" || :)
                shortcut_preserved_after=$(grep -Fc \
                    "RicePlate: preserved compositor-confirmed Luna shortcut keyboard focus" \
                    "$runtime/plate-$label.log" || :)
                # A prior, same-seat compositor confirmation remains valid when
                # selecting the same target: expect either NEW real Enter or
                # explicit reuse of that ALREADY confirmed lease.
                test "$shortcut_confirms_after" -gt "$shortcut_confirms_before" && break
                test "$shortcut_preserved_after" -gt "$shortcut_preserved_before" && break
                count=$((count + 1))
                sleep 0.1
            done
            test "$shortcut_confirms_after" -gt "$shortcut_confirms_before" ||
                test "$shortcut_preserved_after" -gt "$shortcut_preserved_before" || {
                echo "Compositor did not grant or retain real shortcut keyboard focus" >&2
                cat "$runtime/luna-shortcut-pointer.log" >&2
                tail -n 50 "$runtime/plate-$label.log" >&2
                exit 1
            }
            WAYLAND_DISPLAY=wayland-0 wtype -d 120 p \
                > "$runtime/luna-shortcut-wtype.log" 2>&1 || {
                echo "Typing via connected virtual keyboard failed" >&2
                cat "$runtime/luna-shortcut-wtype.log" >&2
                exit 1
            }
            sleep 0.35
            WAYLAND_DISPLAY=wayland-0 grim - > "$runtime/luna-shortcut-after-prefix.png"
            cp "$runtime/luna-shortcut-after-prefix.png" \
                "$source_root/dist/riceplate-native-preview/luna-shortcut-after-prefix.png"
            grep -Fq "RicePlate: compositor confirmed Luna shortcut keyboard focus" \
                "$runtime/plate-$label.log" || {
                echo "Real compositor never assigned focus to the native Luna shortcut" >&2
                tail -n 50 "$runtime/plate-$label.log" >&2
                exit 1
            }
            grep -Fq "RicePlate: Luna shortcut prefix selected index=" \
                "$runtime/plate-$label.log" || {
                echo "Real keyboard Type-to-Select did not dispatch to Luna shortcuts" >&2
                tail -n 50 "$runtime/plate-$label.log" >&2
                exit 1
            }
            /usr/bin/python3 - "$runtime/luna-shortcut-before-prefix.png" \
                "$runtime/luna-shortcut-after-prefix.png" <<PY
from PIL import Image, ImageChops
import sys
with Image.open(sys.argv[1]) as before, Image.open(sys.argv[2]) as after:
    assert before.size == after.size == (1366, 768)
    # Programs is the original, visible (136, 88) shortcut. The scan must
    # alter its actual native icon selection outline, not another widget.
    region = (136, 88, 240, 176)
    a, b = [im.convert("RGB").crop(region) for im in (before, after)]
    diff = ImageChops.difference(a, b)
    changed = sum(max(px) > 18 for px in diff.getdata())
    assert changed > 170, f"Programs was not selected by compositor keyboard: {changed}"
PY
            test ! -e "$runtime/trash-gio.log" || {
                echo "Shortcut prefix incorrectly launched the selected application" >&2
                exit 1
            }
            # Escape releases the ephemeral focus surface and clears the
            # highlight. Subsequent arbitrary keys are not intercepted.
            # Reacquire via a fresh physical pointer gesture while a REAL
            # virtual keyboard remains connected, then send Escape on that
            # very seat. Detached wtype cannot retroactively claim focus.
            shortcut_confirms_before=$(grep -Fc \
                "RicePlate: compositor confirmed Luna shortcut keyboard focus" \
                "$runtime/plate-$label.log" || :)
            shortcut_preserved_before=$(grep -Fc \
                "RicePlate: preserved compositor-confirmed Luna shortcut keyboard focus" \
                "$runtime/plate-$label.log" || :)
            # Release the first pointer after proving real composited typing.
            # The second gesture uses a new pointer and must independently
            # reacquire a new compositor-authorized keyboard lease.
            kill -TERM "$shortcut_clicker" 2>/dev/null || :
            wait "$shortcut_clicker" 2>/dev/null || :
            shortcut_clicker=
            # Re-enter the desktop via a genuine pointer gesture before
            # typing Escape. No keyboard reconnection or fixed typing delay.
            WAYLAND_DISPLAY=wayland-0 "$clicker" --hold-ms 12000 68 435 1366 768 \
                >"$runtime/luna-shortcut-escape-pointer.log" 2>&1 &
            shortcut_clicker=$!
            count=0
            while [ "$count" -lt 30 ]; do
                shortcut_confirms_after=$(grep -Fc \
                    "RicePlate: compositor confirmed Luna shortcut keyboard focus" \
                    "$runtime/plate-$label.log" || :)
                shortcut_preserved_after=$(grep -Fc \
                    "RicePlate: preserved compositor-confirmed Luna shortcut keyboard focus" \
                    "$runtime/plate-$label.log" || :)
                # A prior, same-seat compositor confirmation remains valid when
                # selecting the same target: expect either NEW real Enter or
                # explicit reuse of that ALREADY confirmed lease.
                test "$shortcut_confirms_after" -gt "$shortcut_confirms_before" && break
                test "$shortcut_preserved_after" -gt "$shortcut_preserved_before" && break
                count=$((count + 1))
                sleep 0.1
            done
            test "$shortcut_confirms_after" -gt "$shortcut_confirms_before" ||
                test "$shortcut_preserved_after" -gt "$shortcut_preserved_before" || {
                echo "Compositor did not grant or retain focus before shortcut Escape" >&2
                cat "$runtime/luna-shortcut-escape-pointer.log" >&2
                tail -n 45 "$runtime/plate-$label.log" >&2
                exit 1
            }
            WAYLAND_DISPLAY=wayland-0 wtype -k Escape \
                > "$runtime/luna-shortcut-escape-wtype.log" 2>&1 || {
                cat "$runtime/luna-shortcut-escape-wtype.log" >&2
                exit 1
            }
            grep -Fq "RicePlate: Luna shortcut keyboard focus canceled by Escape" \
                "$runtime/plate-$label.log" || {
                echo "Escape never reached a compositor-confirmed shortcut focus" >&2
                tail -n 45 "$runtime/plate-$label.log" >&2
                exit 1
            }
            sleep 0.25
            WAYLAND_DISPLAY=wayland-0 grim - > "$runtime/luna-shortcut-escaped.png"
            WAYLAND_DISPLAY=wayland-0 wtype -d 120 -k F13 p
            sleep 0.25
            WAYLAND_DISPLAY=wayland-0 grim - > "$runtime/luna-shortcut-post-escape.png"
            /usr/bin/python3 - "$runtime/luna-shortcut-escaped.png" \
                "$runtime/luna-shortcut-post-escape.png" <<PY
from PIL import Image, ImageChops
import sys
with Image.open(sys.argv[1]) as a, Image.open(sys.argv[2]) as b:
    rect = (136, 88, 240, 176)
    pixels = ImageChops.difference(a.convert("RGB").crop(rect),
                                   b.convert("RGB").crop(rect))
    assert not pixels.getbbox(), "Stale keyboard lease selected icon after Escape"
PY
            grep -Fq "RicePlate: Luna shortcut keyboard focus released" \
                "$runtime/plate-$label.log"
            kill -TERM "$shortcut_clicker" 2>/dev/null || :
            wait "$shortcut_clicker" 2>/dev/null || :
            shortcut_clicker=
            test ! -e "$runtime/trash-gio.log"
            echo "Verified real Bottom shortcut keyboard focus, Unicode prefix dispatch and Escape release"
            # Repeat the actual same-seat compositor acquisition/typing/Escape
            # lifecycle. Earlier tests covered only one or two gestures and
            # could miss the intermittent labwc focus race (#328/#417).
            # No synthetic keyboard-enter injection, fixed success sleep,
            # changes to the active XFCE desktop, or weakened assertions.
            for stress_round in 1 2 3; do
                before_confirm=$(grep -Fc \
                    "RicePlate: compositor confirmed Luna shortcut keyboard focus" \
                    "$runtime/plate-$label.log" || :)
                before_preserve=$(grep -Fc \
                    "RicePlate: preserved compositor-confirmed Luna shortcut keyboard focus" \
                    "$runtime/plate-$label.log" || :)
                WAYLAND_DISPLAY=wayland-0 "$clicker" --hold-ms 8000 68 435 1366 768 \
                    >"$runtime/luna-stress-$stress_round-pointer.log" 2>&1 &
                shortcut_clicker=$!
                stress_seen=0
                count=0
                while [ "$count" -lt 30 ]; do
                    now_confirm=$(grep -Fc \
                        "RicePlate: compositor confirmed Luna shortcut keyboard focus" \
                        "$runtime/plate-$label.log" || :)
                    now_preserve=$(grep -Fc \
                        "RicePlate: preserved compositor-confirmed Luna shortcut keyboard focus" \
                        "$runtime/plate-$label.log" || :)
                    if [ "$now_confirm" -gt "$before_confirm" ] ||
                       [ "$now_preserve" -gt "$before_preserve" ]; then
                        stress_seen=1
                        break
                    fi
                    kill -0 "$plate" || {
                        echo "Luna focus stress: native process exited in round $stress_round" >&2
                        exit 1
                    }
                    count=$((count + 1))
                    sleep 0.1
                done
                if [ "$stress_seen" -ne 1 ]; then
                    echo "Luna focus stress: no real Enter in round $stress_round" >&2
                    cat "$runtime/luna-stress-$stress_round-pointer.log" >&2
                    tail -n 50 "$runtime/plate-$label.log" >&2
                    exit 1
                fi
                before_prefix=$(grep -Fc "RicePlate: Luna shortcut prefix selected index=" \
                    "$runtime/plate-$label.log" || :)
                WAYLAND_DISPLAY=wayland-0 wtype -d 120 p \
                    >"$runtime/luna-stress-$stress_round-keys.log" 2>&1 || {
                    echo "Luna focus stress: compositor keyboard typing failed" >&2
                    exit 1
                }
                count=0
                while [ "$count" -lt 20 ]; do
                    now_prefix=$(grep -Fc "RicePlate: Luna shortcut prefix selected index=" \
                        "$runtime/plate-$label.log" || :)
                    [ "$now_prefix" -gt "$before_prefix" ] && break
                    count=$((count + 1))
                    sleep 0.1
                done
                if [ "$now_prefix" -le "$before_prefix" ]; then
                    echo "Luna focus stress: no real typing dispatch in round $stress_round" >&2
                    tail -n 50 "$runtime/plate-$label.log" >&2
                    exit 1
                fi
                before_escape=$(grep -Fc \
                    "RicePlate: Luna shortcut keyboard focus canceled by Escape" \
                    "$runtime/plate-$label.log" || :)
                WAYLAND_DISPLAY=wayland-0 wtype -k Escape \
                    >>"$runtime/luna-stress-$stress_round-keys.log" 2>&1 || exit 1
                count=0
                while [ "$count" -lt 20 ]; do
                    now_escape=$(grep -Fc \
                        "RicePlate: Luna shortcut keyboard focus canceled by Escape" \
                        "$runtime/plate-$label.log" || :)
                    [ "$now_escape" -gt "$before_escape" ] && break
                    count=$((count + 1))
                    sleep 0.1
                done
                if [ "$now_escape" -le "$before_escape" ]; then
                    echo "Luna focus stress: Escape failed to revoke focus in round $stress_round" >&2
                    tail -n 50 "$runtime/plate-$label.log" >&2
                    exit 1
                fi
                kill -TERM "$shortcut_clicker" 2>/dev/null || :
                wait "$shortcut_clicker" 2>/dev/null || :
                shortcut_clicker=
                kill -0 "$plate"
                test ! -e "$runtime/trash-gio.log"
                sleep 0.1
            done
            echo "Verified 3 repeated compositor-confirmed Luna focus/typing/Escape rounds"
            # Right-click must open a bounded popup, never launch a shortcut.
            rm -f "$runtime/trash-gio.log"
            WAYLAND_DISPLAY=wayland-0 "$clicker" --right-click 68 435 1366 768
            sleep 0.3
            if [ -e "$runtime/trash-gio.log" ]; then
                echo "Luna right-click unexpectedly executed a desktop shortcut" >&2
                exit 1
            fi
            WAYLAND_DISPLAY=wayland-0 grim - > "$runtime/xp-luna-shortcut-context.png"
            cp "$runtime/xp-luna-shortcut-context.png" \
               "$source_root/dist/riceplate-native-preview/xp-luna-shortcut-context.png"
            # Real pointer-driven properties transition on the SAME bounded
            # output-local popup. No shortcut launch, no external settings app.
            # Properties row is the fifth row (148..175), Back is at 150..177.
            WAYLAND_DISPLAY=wayland-0 "$clicker" 88 596 1366 768
            sleep 0.3
            if [ -e "$runtime/trash-gio.log" ]; then
                echo "Luna properties unexpectedly launched a shortcut" >&2
                exit 1
            fi
            WAYLAND_DISPLAY=wayland-0 grim - > "$runtime/xp-luna-shortcut-properties.png"
            cp "$runtime/xp-luna-shortcut-properties.png" \
               "$source_root/dist/riceplate-native-preview/xp-luna-shortcut-properties.png"
            /usr/bin/python3 - "$runtime/xp-luna-shortcut-context.png" \
                "$runtime/xp-luna-shortcut-properties.png" <<"PY"
from PIL import Image, ImageChops
import sys
with Image.open(sys.argv[1]) as menu, Image.open(sys.argv[2]) as details:
    menu.load()
    details.load()
    if menu.size != (1366, 768) or details.size != menu.size:
        raise SystemExit("Luna properties screenshot geometry changed")
    # Popup is output-local; check the actual compositor pixels, not just
    # that both PNGs exist or have different metadata.
    region = (68, 435, 292, 625)
    if ImageChops.difference(menu.crop(region).convert("RGB"),
                            details.crop(region).convert("RGB")).getbbox() is None:
        raise SystemExit("Luna properties did not redraw its native popup")
PY
            WAYLAND_DISPLAY=wayland-0 "$clicker" 88 596 1366 768
            sleep 0.15
            if [ -e "$runtime/trash-gio.log" ]; then
                echo "Luna properties Back unexpectedly launched a shortcut" >&2
                exit 1
            fi
            # Popup anchored at (68,435); Open occupies row 36..63.
            WAYLAND_DISPLAY=wayland-0 "$clicker" 88 485 1366 768
            count=0
            while [ ! -s "$runtime/trash-gio.log" ] && [ "$count" -lt 25 ]; do
                count=$((count + 1))
                sleep 0.1
            done
            actual=$(cat "$runtime/trash-gio.log" 2>/dev/null || :)
            if [ "$actual" != "$expected" ]; then
                echo "Luna right-click context Open failed the actual Wayland/Gio path" >&2
                exit 1
            fi
            kill -0 "$plate"
            echo "Verified Luna right-click context Open through labwc virtual pointer"
            # The XP Explorer shortcut must prefer RiceField 1.0, with
            # exactly the documented theme/separate-window argv and the
            # fixed root path. No spurious Gio call is permitted.
            rm -f "$runtime/trash-gio.log" "$runtime/ricefield-argv.log"
            WAYLAND_DISPLAY=wayland-0 "$clicker" 68 125 1366 768
            WAYLAND_DISPLAY=wayland-0 "$clicker" 68 125 1366 768
            count=0
            while [ ! -s "$runtime/ricefield-argv.log" ] && [ "$count" -lt 25 ]; do
                count=$((count + 1))
                sleep 0.1
            done
            expected=$(printf "%s\\n" --theme xp-luna --separate-window /)
            actual=$(cat "$runtime/ricefield-argv.log" 2>/dev/null || :)
            if [ "$actual" != "$expected" ] || [ -e "$runtime/trash-gio.log" ]; then
                echo "Luna My Computer did not dispatch exact RiceField XP argv" >&2
                exit 1
            fi
            kill -0 "$plate"
            echo "Verified My Computer real pointer dispatch to RiceField XP theme"
            # XP Start Run and Help are real bounded overlay surfaces.
            # Capture the actual compositor frames, not an illustrated mock.
            WAYLAND_DISPLAY=wayland-0 "$clicker" 35 748 1366 768
            sleep 0.3
            WAYLAND_DISPLAY=wayland-0 grim - > "$runtime/xp-luna-parity-start.png"
            cp "$runtime/xp-luna-parity-start.png" \
               "$source_root/dist/riceplate-native-preview/xp-luna-parity-start.png"
            # Real compositor visual contract: Luna must still have a
            # distinct blue title strip, ivory program pane, blue places
            # pane, cobalt bottom chrome and green Start. These samples
            # deliberately target flat interior pixels (not text or cursor)
            # and allow tonal variation rather than pinning exact RGB.
            # This is a regression tripwire, not a 1:1 XP image diff.
            /usr/bin/python3 - "$runtime/xp-luna-parity-start.png" <<"PY"
from PIL import Image
import sys

with Image.open(sys.argv[1]) as frame:
    screenshot = frame.convert("RGB")
if screenshot.size != (1366, 768):
    raise SystemExit(f"Luna visual frame is not 1366x768: {screenshot.size}")

samples = {
    "header": screenshot.getpixel((140, 295)),
    "programs": screenshot.getpixel((200, 550)),
    "places": screenshot.getpixel((300, 550)),
    "menu_footer": screenshot.getpixel((320, 705)),
    "start_button": screenshot.getpixel((60, 753)),
    "taskbar": screenshot.getpixel((700, 750)),
    "outside_menu": screenshot.getpixel((482, 550)),
}
r, g, b = samples["header"]
conditions = {
    "cobalt menu header": b > r + 80 and b > g + 60,
    "ivory left program pane": min(samples["programs"]) > 225
        and max(samples["programs"]) - min(samples["programs"]) < 35,
    "blue right places pane": samples["places"][2] > samples["places"][0] + 25
        and samples["places"][2] > samples["places"][1] + 15,
    "distinct two-column split": sum(abs(a - b) for a, b in
        zip(samples["programs"], samples["places"])) > 55,
    "cobalt session footer": samples["menu_footer"][2] > samples["menu_footer"][0] + 90,
    "green XP Start button": samples["start_button"][1] > samples["start_button"][0] + 40
        and samples["start_button"][1] > samples["start_button"][2] + 40,
    "live cobalt taskbar": samples["taskbar"][2] > samples["taskbar"][0] + 90,
    "menu has a visible right boundary": sum(abs(a - b) for a, b in
        zip(samples["places"], samples["outside_menu"])) > 45,
}
failed = [name for name, passes in conditions.items() if not passes]
if failed:
    raise SystemExit(f"Native Luna visual identity regression: {failed}; samples={samples}")
print("Verified real native Luna header, two panes, footer, Start and taskbar pixels")
PY
            # Read actual native menu geometry instead of clicking coordinates
            # from the obsolete 400x380 screenshot. Fail closed if the
            # 1366x768 Luna preset or compositor trace regresses.
            parity_menu_size=$(sed -n "s/.*menu trace show Some(((\([0-9][0-9]*\), \([0-9][0-9]*\)), true)).*/\1 \2/p" "$runtime/plate-$label.log" | tail -n 1)
            if [ "$parity_menu_size" != "480 456" ]; then
                echo "Native Luna 1366x768 menu size not confirmed: $parity_menu_size" >&2
                tail -n 25 "$runtime/plate-$label.log" >&2
                exit 1
            fi
            parity_menu_width=${parity_menu_size% *}
            parity_menu_height=${parity_menu_size#* }
            luna_parity_x() {
                printf "%s\n" "$(($1 * parity_menu_width / 320))"
            }
            luna_parity_y() {
                printf "%s\n" "$((768 - 30 - parity_menu_height + $1 * parity_menu_height / 304))"
            }
            # The v13 right column places Help at logical y196..214.
            WAYLAND_DISPLAY=wayland-0 "$clicker" "$(luna_parity_x 210)" "$(luna_parity_y 205)" 1366 768
            sleep 0.35
            WAYLAND_DISPLAY=wayland-0 grim - > "$runtime/xp-luna-parity-help.png"
            cp "$runtime/xp-luna-parity-help.png" \
               "$source_root/dist/riceplate-native-preview/xp-luna-parity-help.png"
            # The 448x232 overlay is centered at (459,253) above the 30 px taskbar. Close uses
            # its actual on-screen button and must return keyboard ownership.
            WAYLAND_DISPLAY=wayland-0 "$clicker" 759 455 1366 768
            sleep 0.25
            WAYLAND_DISPLAY=wayland-0 "$clicker" 35 748 1366 768
            sleep 0.25
            # Run follows Search in the Help block: logical y232..250.
            WAYLAND_DISPLAY=wayland-0 "$clicker" "$(luna_parity_x 210)" "$(luna_parity_y 241)" 1366 768
            sleep 0.35
            WAYLAND_DISPLAY=wayland-0 grim - > "$runtime/xp-luna-parity-run.png"
            cp "$runtime/xp-luna-parity-run.png" \
               "$source_root/dist/riceplate-native-preview/xp-luna-parity-run.png"
            # Real compositor-owned keyboard input, not a synthetic state or
            # a mocked screenshot. The native Run overlay owns focus here.
            # F13 is an ignored wake-up event: labwc may need a Wayland
            # round trip to assign focus to a new virtual-keyboard client.
            # All subsequent typed characters must reach the actual dialog.
            command -v wtype >/dev/null || { echo "wtype missing" >&2; exit 1; }
            # F13 is deliberately ignored by the editor. Multiple real
            # Wayland round trips give labwc time to deliver keyboard.enter
            # before the first command character. Keep the exact four-character
            # assertion and the unmodified framebuffer/caret checks below.
            WAYLAND_DISPLAY=wayland-0 wtype -d 250 -k F13 -k F13 -k F13 abcd
            sleep 0.25
            WAYLAND_DISPLAY=wayland-0 grim - > "$runtime/xp-luna-parity-run-typed.png"
            cp "$runtime/xp-luna-parity-run-typed.png" \
               "$source_root/dist/riceplate-native-preview/xp-luna-parity-run-typed.png"
            # A real virtual pointer click must move the Run caret without
            # stealing focus or resetting the typed text. In the centered
            # dialog the input text origin is at (587,375).
            WAYLAND_DISPLAY=wayland-0 "$clicker" 599 377 1366 768
            # The real screencopy framebuffer includes the compositor cursor.
            # Move it to neutral dialog space before each frame comparison:
            # otherwise its 16x20 silhouette overlays the restored text
            # (130 changed pixels) although chars=4 and caret=4 are correct.
            # Motion has no button press and cannot reposition the text caret.
            WAYLAND_DISPLAY=wayland-0 "$clicker" --move-only 530 410 1366 768
            sleep 0.2
            WAYLAND_DISPLAY=wayland-0 grim - > "$runtime/xp-luna-parity-run-pointer-caret.png"
            cp "$runtime/xp-luna-parity-run-pointer-caret.png" \
               "$source_root/dist/riceplate-native-preview/xp-luna-parity-run-pointer-caret.png"
            WAYLAND_DISPLAY=wayland-0 wtype -d 85 -k F13 Z
            sleep 0.2
            WAYLAND_DISPLAY=wayland-0 grim - > "$runtime/xp-luna-parity-run-pointer-insert.png"
            cp "$runtime/xp-luna-parity-run-pointer-insert.png" \
               "$source_root/dist/riceplate-native-preview/xp-luna-parity-run-pointer-insert.png"
            # Undo the inserted glyph and return to the original end caret
            # before the pre-existing keyboard-editing regression.
            WAYLAND_DISPLAY=wayland-0 wtype -d 85 -k F13 -k BackSpace -k End
            # Allow the last asynchronous wl_surface damage/commit to display.
            sleep 0.55
            WAYLAND_DISPLAY=wayland-0 grim - > "$runtime/xp-luna-parity-run-pointer-restored.png"
            cp "$runtime/xp-luna-parity-run-pointer-restored.png" \
               "$source_root/dist/riceplate-native-preview/xp-luna-parity-run-pointer-restored.png"
            # Exercise actual compositor-delivered Shift selections and
            # Ctrl+A replacement. These screenshots come from the same live
            # Run dialog and prove that the selection is visibly painted.
            WAYLAND_DISPLAY=wayland-0 wtype -d 85 -k F13 -M shift -k Left -k Left -m shift
            sleep 0.25
            WAYLAND_DISPLAY=wayland-0 grim - > "$runtime/xp-luna-parity-run-shift-selection.png"
            cp "$runtime/xp-luna-parity-run-shift-selection.png" \
               "$source_root/dist/riceplate-native-preview/xp-luna-parity-run-shift-selection.png"
            WAYLAND_DISPLAY=wayland-0 wtype -d 85 -k F13 X
            sleep 0.25
            WAYLAND_DISPLAY=wayland-0 grim - > "$runtime/xp-luna-parity-run-selection-replaced.png"
            cp "$runtime/xp-luna-parity-run-selection-replaced.png" \
               "$source_root/dist/riceplate-native-preview/xp-luna-parity-run-selection-replaced.png"
            WAYLAND_DISPLAY=wayland-0 wtype -d 85 -k F13 -M ctrl -k a -m ctrl
            sleep 0.25
            WAYLAND_DISPLAY=wayland-0 grim - > "$runtime/xp-luna-parity-run-select-all.png"
            cp "$runtime/xp-luna-parity-run-select-all.png" \
               "$source_root/dist/riceplate-native-preview/xp-luna-parity-run-select-all.png"
            WAYLAND_DISPLAY=wayland-0 wtype -d 85 -k F13 abcd
            sleep 0.35
            WAYLAND_DISPLAY=wayland-0 grim - > "$runtime/xp-luna-parity-run-selection-restored.png"
            cp "$runtime/xp-luna-parity-run-selection-restored.png" \
               "$source_root/dist/riceplate-native-preview/xp-luna-parity-run-selection-restored.png"
            # Left, Backspace, and an insertion must edit in-place:
            # "abcd" -> "abd" -> "abXd", never execute anything.
            WAYLAND_DISPLAY=wayland-0 wtype -d 85 -k F13 -k Left -k BackSpace X
            sleep 0.25
            WAYLAND_DISPLAY=wayland-0 grim - > "$runtime/xp-luna-parity-run-edited.png"
            cp "$runtime/xp-luna-parity-run-edited.png" \
               "$source_root/dist/riceplate-native-preview/xp-luna-parity-run-edited.png"
            # Home plus four Deletes must restore the actual empty input.
            WAYLAND_DISPLAY=wayland-0 wtype -d 85 -k F13 -k Home -k Delete -k Delete -k Delete -k Delete
            sleep 0.25
            WAYLAND_DISPLAY=wayland-0 grim - > "$runtime/xp-luna-parity-run-cleared.png"
            cp "$runtime/xp-luna-parity-run-cleared.png" \
               "$source_root/dist/riceplate-native-preview/xp-luna-parity-run-cleared.png"
            # Submitting an empty command must display an error, never
            # dispatch an empty argv or perform any host operation.
            WAYLAND_DISPLAY=wayland-0 "$clicker" 759 455 1366 768
            sleep 0.25
            WAYLAND_DISPLAY=wayland-0 grim - > "$runtime/xp-luna-parity-run-empty.png"
            cp "$runtime/xp-luna-parity-run-empty.png" \
               "$source_root/dist/riceplate-native-preview/xp-luna-parity-run-empty.png"
            WAYLAND_DISPLAY=wayland-0 "$clicker" 843 455 1366 768
            sleep 0.25
            kill -0 "$plate"
            echo "Luna native Run focus and redacted edit trace:"
            grep -E "RicePlate: Luna Run( edit|/Help keyboard)" "$runtime/plate-$label.log" | tail -n 45 || :
            # Check observed edit states, not raw keystrokes or command text:
            # the diagnostic log deliberately contains no input characters.
            grep -Fq "RicePlate: Luna Run edit chars=4 caret=4" "$runtime/plate-$label.log" || {
                echo "Native Run did not retain all four typed characters" >&2
                exit 1
            }
            grep -Fq "RicePlate: Luna Run edit chars=5 caret=" "$runtime/plate-$label.log" || {
                echo "Native Run did not insert after pointer caret placement" >&2
                exit 1
            }
            /usr/bin/python3 - "$runtime" <<PY
from pathlib import Path
from PIL import Image, ImageChops

folder = Path("$runtime")
names = ["start", "help", "run", "run-typed", "run-pointer-caret",
         "run-pointer-insert", "run-pointer-restored",
         "run-shift-selection", "run-selection-replaced", "run-select-all",
         "run-selection-restored", "run-edited", "run-cleared", "run-empty"]
images = {name: Image.open(folder / f"xp-luna-parity-{name}.png").convert("RGB")
          for name in names}
assert all(img.size == (1366, 768) for img in images.values())
region = (459, 253, 907, 485)
def changed(a, b):
    delta = ImageChops.difference(images[a].crop(region), images[b].crop(region))
    return sum(1 for r, g, b in delta.getdata() if max(r, g, b) > 18)
assert changed("start", "help") > 5000, "Help did not open a real Wayland dialog"
assert changed("start", "run") > 5000, "Run did not open a real Wayland dialog"
assert changed("help", "run") > 1500, "Run and Help must have distinct real UI"
assert changed("run", "run-empty") > 80, "Empty Run input must show a visible error"
# Verify actual Wayland virtual-keyboard input changed only the bounded Run
# text field. The typed/edited/cleared screenshots are genuine grim frames.
text_region = (577, 364, 883, 396)
def text_changed(a, b):
    delta = ImageChops.difference(
        images[a].crop(text_region), images[b].crop(text_region))
    return sum(1 for pixel in delta.getdata() if max(pixel) > 18)
print("Run pointer CI metrics:",
      "typed", text_changed("run", "run-typed"),
      "caret", text_changed("run-typed", "run-pointer-caret"),
      "insert", text_changed("run-pointer-caret", "run-pointer-insert"),
      "restored", text_changed("run-typed", "run-pointer-restored"),
      "dialog_visible", changed("run", "run-pointer-caret"), flush=True)
assert text_changed("run", "run-typed") > 20, "Wayland typing did not reach native Run"
assert text_changed("run-typed", "run-pointer-caret") > 20, (
    "Real pointer click did not move the native Run caret"
)
assert text_changed("run-pointer-caret", "run-pointer-insert") > 20, (
    "Run did not accept keyboard input after pointer caret placement"
)
# Preserve real grim crop evidence when the pixel-exact restoration gate
# fails. Crops cover only the synthetic CI command field, never real user data.
restored_delta = ImageChops.difference(images["run-typed"].crop(text_region),
                                       images["run-pointer-restored"].crop(text_region))
if text_changed("run-typed", "run-pointer-restored") >= 8:
    import base64
    from io import BytesIO
    print("RUN_RESTORE_FRAME_DIAG bbox=", restored_delta.getbbox(), flush=True)
    for capture in ("run-typed", "run-pointer-caret", "run-pointer-insert",
                    "run-pointer-restored"):
        output = BytesIO()
        images[capture].crop(text_region).save(output, "PNG")
        print("RUN_RESTORE_CROP", capture, base64.b64encode(output.getvalue()).decode(),
              flush=True)
assert text_changed("run-typed", "run-pointer-restored") < 8, (
    "Run pointer insertion could not be undone to original text and caret"
)
# Real compositor keyboard delivery must visibly highlight a selection,
# replace only its selected range, then restore the original Run glyphs.
assert text_changed("run-pointer-restored", "run-shift-selection") > 45, (
    "Shift+Left did not produce a visible native text selection"
)
assert text_changed("run-shift-selection", "run-selection-replaced") > 45, (
    "Typing did not replace the selected native Run graphemes"
)
assert text_changed("run-selection-replaced", "run-select-all") > 45, (
    "Ctrl+A did not repaint a full-buffer selection"
)
assert text_changed("run-pointer-restored", "run-selection-restored") < 8, (
    "Selected Run text was not restored to the original content/caret"
)
assert text_changed("run-typed", "run-edited") > 20, (
    "Wayland Left/Backspace/insertion did not repaint Run"
)
assert text_changed("run", "run-cleared") < 8, (
    "Wayland Home/Delete failed to clear the Run input"
)
# Native Run paints a visible 2x16px input caret at (128,120)
# relative to its (459,253) compositor surface. Probe actual grim PNG
# pixels rather than accepting a model fixture or a painted mockup.
caret = images["run"].getpixel((587, 377))
background = images["run"].getpixel((594, 377))
assert max(abs(a-b) for a, b in zip(caret, background)) > 75, (
    "Native Run input caret is not visible in real labwc framebuffer"
)
print("Validated native labwc Run/Help screenshots, real virtual keyboard edits, caret and empty-input error")
PY
            echo "Verified real Luna Start Help and Run dialogs at 1366x768"
        fi
        if [ "$label" = overflow-v5 ]; then
            # Separate recipe deliberately requests x=4090 on a 1024px output.
            # This capture verifies that compositor-facing native layout reflows it.
            WAYLAND_DISPLAY=wayland-0 wlr-randr --output "$output" --custom-mode 1024x768@60Hz --scale 1
            sleep 0.5
            WAYLAND_DISPLAY=wayland-0 grim - > "$runtime/overflow-v5.png"
            cp "$runtime/overflow-v5.png" "$source_root/dist/riceplate-native-preview/overflow-v5.png"
            echo "Captured reflowed icon on 1024x768 headless output"
            # Exercise the installed Creator command against a REAL Wayland
            # framebuffer as well as its isolated unit-test fake-grim path.
            WAYLAND_DISPLAY=wayland-0 /usr/bin/python3 "$source_root/launcher.py" \
                de capture --output "$runtime/creator-v1.png" --json > "$runtime/creator-v1.json"
            cp "$runtime/creator-v1.png" "$source_root/dist/riceplate-native-preview/creator-v1.png"
            cp "$runtime/creator-v1.json" "$source_root/dist/riceplate-native-preview/creator-v1.json"
            echo "Captured real headless Wayland frame via Creator CLI"
            # RiceShot reuses the same safe no-overwrite PNG writer; prove
            # both full-display and real named-output grim paths in labwc.
            output=$(WAYLAND_DISPLAY=wayland-0 wlr-randr | sed -n "1s/[[:space:]].*//p")
            test -n "$output"
            WAYLAND_DISPLAY=wayland-0 /usr/bin/python3 "$source_root/launcher.py" \
                de shot --output "$runtime/riceshot-full.png" --json > "$runtime/riceshot-full.json"
            WAYLAND_DISPLAY=wayland-0 /usr/bin/python3 "$source_root/launcher.py" \
                de shot --shot-mode output --monitor "$output" \
                --output "$runtime/riceshot-output.png" --json > "$runtime/riceshot-output.json"
            WAYLAND_DISPLAY=wayland-0 /usr/bin/python3 "$source_root/launcher.py" \
                de shot --clipboard --json > "$runtime/riceshot-clipboard.json"
            WAYLAND_DISPLAY=wayland-0 timeout 5s wl-paste --no-newline \
                --type image/png > "$runtime/riceshot-clipboard.png"
            /usr/bin/python3 - "$runtime" <<"PY"
import json
import hashlib
from pathlib import Path
import struct
import sys

root = Path(sys.argv[1])
for mode in ("full", "output"):
    report = json.loads((root / f"riceshot-{mode}.json").read_text())
    capture = report["capture"]
    image = (root / f"riceshot-{mode}.png").read_bytes()
    assert report["ok"] and report["riceshot_version"] == 1
    assert capture["mode"] == mode
    assert image[:8] == bytes.fromhex("89504e470d0a1a0a")
    assert struct.unpack(">II", image[16:24]) == (capture["width"], capture["height"])
    assert len(image) == capture["bytes"]
report = json.loads((root / "riceshot-clipboard.json").read_text())
capture = report["capture"]
image = (root / "riceshot-clipboard.png").read_bytes()
assert report["ok"] and capture["clipboard_updated"] is True
assert capture["destination"] == "clipboard" and "path" not in capture
assert hashlib.sha256(image).hexdigest() == capture["sha256"]
PY
            echo "RiceShot captured real full, named-output and clipboard PNGs in labwc"
        fi
        kill "$plate"
        wait "$plate" 2>/dev/null || :
        plate=
        if [ -n "$wallpaper" ]; then
            kill "$wallpaper"
            wait "$wallpaper" 2>/dev/null || :
            wallpaper=
        fi
    done
    # Exercise real XDG file surfaces in a full isolated session. All earlier
    # recipe screenshots run nested and must remain isolated from host files.
    output=$(WAYLAND_DISPLAY=wayland-0 wlr-randr | sed -n "1s/[[:space:]].*//p")
    test -n "$output"
    WAYLAND_DISPLAY=wayland-0 wlr-randr --output "$output" \
        --custom-mode 1366x768@60Hz --scale 1
    mkdir -m 0700 "$runtime/file-home" "$runtime/file-home/Desktop" "$runtime/file-config"
    printf "%s\n" "XDG_DESKTOP_DIR=\"\$HOME/Desktop\"" \
        > "$runtime/file-config/user-dirs.dirs"
    printf "%s\n" "RiceBowl native XDG file acceptance" \
        > "$runtime/file-home/Desktop/00-note.txt"
    # A .desktop file and a symlink must be visible, but never executables.
    printf "%s\n" "[Desktop Entry]" "Type=Application" "Name=Unsafe test" \
        "Exec=/usr/bin/false" > "$runtime/file-home/Desktop/01-app.desktop"
    ln -s /etc/passwd "$runtime/file-home/Desktop/02-outside-link"
    HOME="$runtime/file-home" XDG_CONFIG_HOME="$runtime/file-config" \
        RICEBOWL_DE_NESTED=0 RICEBOWL_DE_TRACE_FILES=1 RICEBOWL_DE_TRACE_FOCUS=1 \
        RICEBOWL_DE_TRACE_WINDOWS=1 \
        PATH="$runtime/mock-bin:$PATH" \
        RICEBOWL_CI_TRASH_LOG="$runtime/full-gio.log" \
        RICEBOWL_CI_RICEFIELD_LOG="$runtime/full-ricefield.log" \
        WAYLAND_DISPLAY=wayland-0 "$native" --recipe "$runtime/xp-luna-columns.json" \
        > "$runtime/file-plate.log" 2>&1 &
    plate=$!
    sleep 1.3
    kill -0 "$plate"
    grep -Fq "RicePlate: XDG mapped" "$runtime/file-plate.log" || {
        echo "Full native session never mapped a real XDG Desktop file layer" >&2
        sed -n "1,75p" "$runtime/file-plate.log" >&2
        exit 1
    }
    # Stable compositor pointer outside the screenshot crop; all icon
    # differences must come from actual file/surface changes.
    WAYLAND_DISPLAY=wayland-0 "$clicker" --move-only 1100 450 1366 768
    sleep 0.2
    WAYLAND_DISPLAY=wayland-0 grim - > "$runtime/xdg-before.png"
    cp "$runtime/xdg-before.png" "$source_root/dist/riceplate-native-preview/xdg-before.png"
    # A file created by a different process must trigger calloop/inotify
    # without a fake reload, polling request or direct State mutation.
    printf "%s\n" "Externally created from test shell" \
        > "$runtime/file-home/Desktop/03-new.txt"
    sleep 0.7
    kill -0 "$plate"
    grep -Fq "RicePlate: XDG inventory refreshed entries=4" "$runtime/file-plate.log" || {
        echo "Native XDG Desktop did not react to external create/inotify" >&2
        tail -n 35 "$runtime/file-plate.log" >&2
        exit 1
    }
    WAYLAND_DISPLAY=wayland-0 grim - > "$runtime/xdg-created.png"
    cp "$runtime/xdg-created.png" "$source_root/dist/riceplate-native-preview/xdg-created.png"
    /usr/bin/python3 - "$runtime/xdg-before.png" "$runtime/xdg-created.png" <<"PY"
from PIL import Image, ImageChops
import sys
with Image.open(sys.argv[1]) as first, Image.open(sys.argv[2]) as next_frame:
    assert first.size == next_frame.size == (1366, 768)
    roi = (0, 0, 900, 700)
    diff = ImageChops.difference(first.convert("RGB").crop(roi),
                                 next_frame.convert("RGB").crop(roi))
    changed = sum(any(c > 20 for c in px) for px in diff.getdata())
    print("Native XDG file creation framebuffer changed pixels:", changed, flush=True)
    assert changed > 60, "External XDG file creation produced no compositor-visible icon"
PY
    # The initial regular file occupies a logged position. Do not hardcode a
    # fake click or bypass compositor hit-testing for the file-open action.
    position=$(sed -n "s/.*XDG mapped x=\([0-9][0-9]*\) y=\([0-9][0-9]*\) kind=File.*/\1 \2/p" \
        "$runtime/file-plate.log" | head -n 1)
    test -n "$position" || { echo "No real regular file position" >&2; exit 1; }
    set -- $position
    cx=$(($1 + 52))
    cy=$(($2 + 45))
    test ! -e "$runtime/full-gio.log"
    WAYLAND_DISPLAY=wayland-0 "$clicker" "$cx" "$cy" 1366 768
    sleep 0.1
    test ! -e "$runtime/full-gio.log" || {
        echo "Native file single click unexpectedly launched an application" >&2
        exit 1
    }
    WAYLAND_DISPLAY=wayland-0 "$clicker" "$cx" "$cy" 1366 768
    count=0
    while [ ! -s "$runtime/full-gio.log" ] && [ "$count" -lt 25 ]; do
        count=$((count + 1))
        sleep 0.1
    done
    expected_gio=$(printf "open\n%s" "$runtime/file-home/Desktop/00-note.txt")
    test "$(cat "$runtime/full-gio.log" 2>/dev/null || :)" = "$expected_gio" || {
        echo "Real XDG double-click did not open the original regular file" >&2
        exit 1
    }
    WAYLAND_DISPLAY=wayland-0 "$clicker" --move-only 1100 450 1366 768
    sleep 0.2
    WAYLAND_DISPLAY=wayland-0 grim - > "$runtime/xdg-selected.png"
    cp "$runtime/xdg-selected.png" "$source_root/dist/riceplate-native-preview/xdg-selected.png"
    rm -f "$runtime/full-gio.log"
    # Headless labwc has no permanent physical keyboard. Keep a real
    # virtual keyboard connected *through* the pointer selection, otherwise
    # wtype creates the only keyboard seat after the focus lease request and
    # the fail-closed same-seat policy correctly rejects it. Never fabricate
    # keyboard.enter or bypass seat routing in the production runtime.
    WAYLAND_DISPLAY=wayland-0 wtype -d 650 -k F13 -k F13 0 -k Return \
        > "$runtime/xdg-wtype.log" 2>&1 &
    xdg_typer=$!
    # Give the virtual keyboard wl_seat capability time to arrive
    # before requesting a same-seat focus lease. Never inject fake Enter.
    sleep 0.55
    kill -0 "$xdg_typer" || {
        echo "Headless XDG virtual keyboard exited before pointer focus request" >&2
        cat "$runtime/xdg-wtype.log" >&2
        exit 1
    }
    WAYLAND_DISPLAY=wayland-0 "$clicker" "$cx" "$cy" 1366 768
    wait "$xdg_typer" || {
        echo "Headless XDG virtual keyboard failed during focus acceptance" >&2
        cat "$runtime/xdg-wtype.log" >&2
        exit 1
    }
    count=0
    while [ ! -s "$runtime/full-gio.log" ] && [ "$count" -lt 25 ]; do
        count=$((count + 1))
        sleep 0.1
    done
    grep -Fq "RicePlate: compositor confirmed XDG file keyboard focus" \
        "$runtime/file-plate.log" || {
        echo "Native XDG file focus not confirmed by real compositor keyboard enter" >&2
        tail -n 50 "$runtime/file-plate.log" >&2
        exit 1
    }
    grep -Fq "RicePlate: XDG file keyboard focus released" \
        "$runtime/file-plate.log" || {
        echo "Native XDG temporary keyboard focus never released" >&2
        exit 1
    }
    test "$(cat "$runtime/full-gio.log" 2>/dev/null || :)" = "$expected_gio" || {
        echo "Native XDG Type-to-Select and real Enter did not open selected file" >&2
        exit 1
    }
    rm -f "$runtime/full-gio.log"
    # A visible desktop launcher / symlink must NOT become executable through
    # the shared double-click path. Their hitboxes come from actual placement.
    for unsafe_kind in DesktopFile Symlink; do
        unsafe_position=$(sed -n "s/.*XDG mapped x=\([0-9][0-9]*\) y=\([0-9][0-9]*\) kind=$unsafe_kind.*/\1 \2/p" \
            "$runtime/file-plate.log" | head -n 1)
        test -n "$unsafe_position" || {
            echo "Missing mapped unsafe XDG file kind $unsafe_kind" >&2
            exit 1
        }
        set -- $unsafe_position
        unsafe_x=$(($1 + 52))
        unsafe_y=$(($2 + 45))
        WAYLAND_DISPLAY=wayland-0 "$clicker" "$unsafe_x" "$unsafe_y" 1366 768
        WAYLAND_DISPLAY=wayland-0 "$clicker" "$unsafe_x" "$unsafe_y" 1366 768
        sleep 0.2
        test ! -e "$runtime/full-gio.log" || {
            echo "Unsafe XDG file $unsafe_kind invoked an opener" >&2
            exit 1
        }
        test ! -e "$runtime/full-ricefield.log" || {
            echo "Unsafe XDG file $unsafe_kind invoked RiceField" >&2
            exit 1
        }
    done
    # A newly created folder receives its own live compositor surface.
    # Opening it uses exact RiceField argv rather than invoking a shell.
    mkdir "$runtime/file-home/Desktop/04-folder"
    sleep 0.65
    grep -Fq "RicePlate: XDG inventory refreshed entries=5" \
        "$runtime/file-plate.log" || {
        echo "Native XDG folder creation did not reach the Wayland inventory" >&2
        exit 1
    }
    folder_position=$(sed -n "s/.*XDG mapped x=\([0-9][0-9]*\) y=\([0-9][0-9]*\) kind=Directory.*/\1 \2/p" \
        "$runtime/file-plate.log" | tail -n 1)
    test -n "$folder_position" || {
        echo "New XDG folder has no separate Wayland surface" >&2
        exit 1
    }
    set -- $folder_position
    folder_x=$(($1 + 52))
    folder_y=$(($2 + 45))
    # The earlier Start-menu Terminal action can leave a real foot toplevel
    # covering this newly placed Bottom-layer folder. Exercise the actual
    # session-scoped Show Desktop IPC instead of pretending the pointer can
    # click through an application window. This keeps real hit testing intact
    # and does not change the native desktop implementation.
    if grep -Fq "app_id=\"foot\" active=true minimized=false" "$runtime/file-plate.log"; then
        HOME="$runtime/file-home" XDG_CONFIG_HOME="$runtime/file-config" \
            RICEBOWL_DE_NESTED=0 PATH="$runtime/mock-bin:$PATH" \
            "$native" --desktop-command show-desktop
        count=0
        while ! grep -Fq "app_id=\"foot\" active=false minimized=true" \
            "$runtime/file-plate.log" && [ "$count" -lt 30 ]; do
            count=$((count + 1))
            sleep 0.1
        done
        grep -Fq "app_id=\"foot\" active=false minimized=true" \
            "$runtime/file-plate.log" || {
            echo "Native Show Desktop failed to minimize the occluding terminal" >&2
            tail -n 35 "$runtime/file-plate.log" >&2
            exit 1
        }
    fi
    WAYLAND_DISPLAY=wayland-0 "$clicker" "$folder_x" "$folder_y" 1366 768
    # A freshly created icon is first selected. Give labwc and the native
    # Wayland dispatch queue one turn to apply that selection before the
    # second physical click; a back-to-back virtual-pointer reconnection
    # can otherwise race the new layer focus/commit.
    sleep 0.1
    test ! -e "$runtime/full-ricefield.log" || {
        echo "XDG folder single click unexpectedly opened RiceField" >&2
        tail -n 60 "$runtime/file-plate.log" >&2
        exit 1
    }
    WAYLAND_DISPLAY=wayland-0 "$clicker" "$folder_x" "$folder_y" 1366 768
    count=0
    while [ ! -s "$runtime/full-ricefield.log" ] && [ "$count" -lt 25 ]; do
        count=$((count + 1))
        sleep 0.1
    done
    expected_ricefield=$(printf "%s\n" --theme xp-luna --separate-window \
        "$runtime/file-home/Desktop/04-folder")
    test "$(cat "$runtime/full-ricefield.log" 2>/dev/null || :)" = "$expected_ricefield" || {
        echo "Native XDG folder double click did not dispatch the exact RiceField argv" >&2
        echo "Expected argv: $expected_ricefield" >&2
        echo "Actual argv:" >&2
        if [ -f "$runtime/full-ricefield.log" ]; then
            cat "$runtime/full-ricefield.log" >&2
        else
            echo "(no RiceField invocation)" >&2
        fi
        echo "Folder mapped at: $folder_position; clicked: $folder_x,$folder_y" >&2
        echo "Recent native XDG event trace:" >&2
        tail -n 90 "$runtime/file-plate.log" >&2
        exit 1
    }
    WAYLAND_DISPLAY=wayland-0 "$clicker" --move-only 1100 450 1366 768
    sleep 0.2
    WAYLAND_DISPLAY=wayland-0 grim - > "$runtime/xdg-folder.png"
    cp "$runtime/xdg-folder.png" "$source_root/dist/riceplate-native-preview/xdg-folder.png"
    rm -f "$runtime/full-ricefield.log"
    # Rename and removal are external writes; the live watcher must notice
    # both, clean up the old surface, and preserve the existing panel.
    mv "$runtime/file-home/Desktop/00-note.txt" \
       "$runtime/file-home/Desktop/00-renamed.txt"
    sleep 0.65
    grep -Fq "RicePlate: XDG inventory refreshed entries=5" "$runtime/file-plate.log"
    rm "$runtime/file-home/Desktop/03-new.txt"
    sleep 0.65
    grep -Fq "RicePlate: XDG inventory refreshed entries=4" "$runtime/file-plate.log" || {
        echo "Native XDG Desktop did not refresh after external deletion" >&2
        exit 1
    }
    WAYLAND_DISPLAY=wayland-0 grim - > "$runtime/xdg-deleted.png"
    kill -0 "$plate"
    test ! -e "$runtime/full-gio.log"
    test ! -e "$runtime/full-ricefield.log"
    # The new file menu is driven by *real* labwc right-clicks and mouse hit
    # testing. All fixture paths and overrides are confined to this CI root.
    printf "%s\n" "rename me" > "$runtime/file-home/Desktop/05-context.txt"
    sleep 0.75
    grep -Fq "XDG inventory refreshed entries=5" "$runtime/file-plate.log"
    file_position=$(sed -n "s/.*XDG mapped x=\([0-9][0-9]*\) y=\([0-9][0-9]*\) kind=File.*/\1 \2/p" \
        "$runtime/file-plate.log" | tail -n 1)
    test -n "$file_position" || { echo "No added XDG file surface" >&2; exit 1; }
    set -- $file_position
    context_x=$(($1 + 52))
    context_y=$(($2 + 43))
    WAYLAND_DISPLAY=wayland-0 "$clicker" --right-click \
        "$context_x" "$context_y" 1366 768
    sleep 0.35
    grep -Fq "RicePlate: XDG context opened kind=File" "$runtime/file-plate.log" || {
        echo "Wayland file right-click did not open native context" >&2
        tail -n 35 "$runtime/file-plate.log" >&2
        exit 1
    }
    # The popup clamps to its real logical output. Read its logged compositor
    # coordinates instead of assuming the icon is far from the panel.
    origin=$(sed -n "s/.*XDG context opened kind=File x=\([0-9][0-9]*\) y=\([0-9][0-9]*\).*/\1 \2/p" \
        "$runtime/file-plate.log" | tail -n 1)
    test -n "$origin"
    set -- $origin
    menu_x=$1
    menu_y=$2
    WAYLAND_DISPLAY=wayland-0 grim - > "$runtime/xdg-file-context.png"
    cp "$runtime/xdg-file-context.png" \
        "$source_root/dist/riceplate-native-preview/xdg-file-context.png"
    # Row 5: read-only properties of the real, descriptor-validated file.
    WAYLAND_DISPLAY=wayland-0 "$clicker" \
        "$((menu_x + 24))" "$((menu_y + 168))" 1366 768
    sleep 0.25
    WAYLAND_DISPLAY=wayland-0 grim - > "$runtime/xdg-file-properties.png"
    cp "$runtime/xdg-file-properties.png" \
        "$source_root/dist/riceplate-native-preview/xdg-file-properties.png"
    /usr/bin/python3 - "$runtime/xdg-file-context.png" "$runtime/xdg-file-properties.png" <<"PY"
from PIL import Image, ImageChops
import sys
with Image.open(sys.argv[1]) as a, Image.open(sys.argv[2]) as b:
    assert a.size == b.size == (1366, 768)
    diff = ImageChops.difference(a.convert("RGB"), b.convert("RGB"))
    changed = sum(max(pixel) > 20 for pixel in diff.getdata())
    assert changed > 500, f"Properties did not appear on the real compositor: {changed}"
PY
    WAYLAND_DISPLAY=wayland-0 "$clicker" \
        "$((menu_x + 24))" "$((menu_y + 204))" 1366 768
    sleep 0.12
    # Row 3: opens an actual modal file-name editor; no shell or static mock.
    WAYLAND_DISPLAY=wayland-0 "$clicker" \
        "$((menu_x + 24))" "$((menu_y + 111))" 1366 768
    sleep 0.35
    test -f "$runtime/file-home/Desktop/05-context.txt"
    test ! -e "$runtime/full-gio.log"
    WAYLAND_DISPLAY=wayland-0 grim - > "$runtime/xdg-file-rename.png"
    cp "$runtime/xdg-file-rename.png" \
        "$source_root/dist/riceplate-native-preview/xdg-file-rename.png"
    # Press Home and insert a prefix using a genuine Wayland virtual keyboard.
    # The real native editor is prefilled with the original selected filename.
    WAYLAND_DISPLAY=wayland-0 wtype -d 110 -k F13 -k F13 -k F13 -k Home "QA-" -k Return
    count=0
    while [ ! -f "$runtime/file-home/Desktop/QA-05-context.txt" ] && [ "$count" -lt 25 ]; do
        count=$((count + 1))
        sleep 0.1
    done
    test -f "$runtime/file-home/Desktop/QA-05-context.txt" || {
        echo "Actual Wayland rename dialog did not invoke guarded rename" >&2
        tail -n 45 "$runtime/file-plate.log" >&2
        exit 1
    }
    test ! -e "$runtime/file-home/Desktop/05-context.txt"
    sleep 0.65
    # The file was renamed and rediscovered through the same live compositor.
    new_pos=$(sed -n "s/.*XDG mapped x=\([0-9][0-9]*\) y=\([0-9][0-9]*\) kind=File.*/\1 \2/p" \
        "$runtime/file-plate.log" | tail -n 1)
    test -n "$new_pos"
    set -- $new_pos
    context_x=$(($1 + 52))
    context_y=$(($2 + 43))
    # Move to Trash must remain inert without a *second* explicit confirmation.
    WAYLAND_DISPLAY=wayland-0 "$clicker" --right-click "$context_x" "$context_y" 1366 768
    sleep 0.25
    origin=$(sed -n "s/.*XDG context opened kind=File x=\([0-9][0-9]*\) y=\([0-9][0-9]*\).*/\1 \2/p" \
        "$runtime/file-plate.log" | tail -n 1)
    test -n "$origin"
    set -- $origin
    menu_x=$1
    menu_y=$2
    WAYLAND_DISPLAY=wayland-0 "$clicker" "$((menu_x + 24))" "$((menu_y + 141))" 1366 768
    sleep 0.25
    test ! -e "$runtime/full-gio.log" || {
        echo "Trash was invoked before separate user confirmation" >&2
        exit 1
    }
    WAYLAND_DISPLAY=wayland-0 grim - > "$runtime/xdg-file-trash-confirm.png"
    cp "$runtime/xdg-file-trash-confirm.png" \
        "$source_root/dist/riceplate-native-preview/xdg-file-trash-confirm.png"
    # Cancel must never touch the selected file or invoke Gio.
    WAYLAND_DISPLAY=wayland-0 "$clicker" 845 450 1366 768
    sleep 0.2
    test ! -e "$runtime/full-gio.log"
    test -f "$runtime/file-home/Desktop/QA-05-context.txt"
    WAYLAND_DISPLAY=wayland-0 "$clicker" --right-click "$context_x" "$context_y" 1366 768
    sleep 0.25
    origin=$(sed -n "s/.*XDG context opened kind=File x=\([0-9][0-9]*\) y=\([0-9][0-9]*\).*/\1 \2/p" \
        "$runtime/file-plate.log" | tail -n 1)
    test -n "$origin"
    set -- $origin
    WAYLAND_DISPLAY=wayland-0 "$clicker" "$(($1 + 24))" "$(($2 + 141))" 1366 768
    sleep 0.2
    WAYLAND_DISPLAY=wayland-0 "$clicker" 759 450 1366 768
    count=0
    while [ ! -s "$runtime/full-gio.log" ] && [ "$count" -lt 25 ]; do
        count=$((count + 1))
        sleep 0.1
    done
    expected_trash=$(printf "trash\n%s" "$runtime/file-home/Desktop/QA-05-context.txt")
    test "$(cat "$runtime/full-gio.log" 2>/dev/null || :)" = "$expected_trash" || {
        echo "Confirmed Trash did not dispatch exact safe Gio argv" >&2
        tail -n 40 "$runtime/file-plate.log" >&2
        exit 1
    }
    # The isolated test Gio only records argv; it does not delete host files.
    test -f "$runtime/file-home/Desktop/QA-05-context.txt"
    rm "$runtime/file-home/Desktop/QA-05-context.txt" "$runtime/full-gio.log"
    sleep 0.65
    grep -Fq "XDG inventory refreshed entries=4" "$runtime/file-plate.log"
    test ! -e "$runtime/full-ricefield.log"
    # Send the actual Luna background-menu command through the private IPC
    # socket, not a direct Rust model call. The folder must be painted and
    # selected by the live native file desktop without launching RiceField.
    WAYLAND_DISPLAY=wayland-0 "$clicker" --move-only 1100 450 1366 768
    sleep 0.15
    WAYLAND_DISPLAY=wayland-0 grim - > "$runtime/xdg-before-new-folder.png"
    # This file-desktop owner is launched with RICEBOWL_DE_NESTED=0 above.
    # The sender must use the same session namespace, never the separate
    # outer headless test harness inherited NESTED=1 context.
    HOME="$runtime/file-home" XDG_CONFIG_HOME="$runtime/file-config" \
        RICEBOWL_DE_NESTED=0 PATH="$runtime/mock-bin:$PATH" \
        "$native" --desktop-command new-folder
    count=0
    while ! grep -Fq "RicePlate: XDG created folder selected on native desktop" \
        "$runtime/file-plate.log" && [ "$count" -lt 40 ]; do
        count=$((count + 1))
        sleep 0.1
    done
    test -d "$runtime/file-home/Desktop/New Folder" || {
        echo "Native Luna new-folder IPC did not create the Desktop folder" >&2
        tail -n 45 "$runtime/file-plate.log" >&2
        exit 1
    }
    grep -Fq "RicePlate: XDG created folder selected on native desktop" \
        "$runtime/file-plate.log" || {
        echo "New folder did not become a selected native Desktop icon" >&2
        tail -n 45 "$runtime/file-plate.log" >&2
        exit 1
    }
    test ! -e "$runtime/full-ricefield.log" || {
        echo "Native new-folder unexpectedly opened a second file manager" >&2
        exit 1
    }
    sleep 0.25
    WAYLAND_DISPLAY=wayland-0 grim - > "$runtime/xdg-native-new-folder.png"
    /usr/bin/python3 - "$runtime/xdg-before-new-folder.png" \
        "$runtime/xdg-native-new-folder.png" <<"PY"
from PIL import Image, ImageChops
import sys
with Image.open(sys.argv[1]) as a, Image.open(sys.argv[2]) as b:
    assert a.size == b.size == (1366, 768)
    diff = ImageChops.difference(
        a.convert("RGB").crop((0, 0, 900, 700)),
        b.convert("RGB").crop((0, 0, 900, 700)),
    )
    changed = sum(max(pixel) > 20 for pixel in diff.getdata())
    assert changed > 80, f"Native New Folder did not visibly paint: {changed}"
PY
    # A second command must use the collision-safe next name, and still
    # avoid opening RiceField or clobbering the first folder.
    # This file-desktop owner is launched with RICEBOWL_DE_NESTED=0 above.
    # The sender must use the same session namespace, never the separate
    # outer headless test harness inherited NESTED=1 context.
    HOME="$runtime/file-home" XDG_CONFIG_HOME="$runtime/file-config" \
        RICEBOWL_DE_NESTED=0 PATH="$runtime/mock-bin:$PATH" \
        "$native" --desktop-command new-folder
    count=0
    while [ ! -d "$runtime/file-home/Desktop/New Folder (2)" ] && [ "$count" -lt 40 ]; do
        count=$((count + 1))
        sleep 0.1
    done
    test -d "$runtime/file-home/Desktop/New Folder (2)"
    test -d "$runtime/file-home/Desktop/New Folder"
    test ! -e "$runtime/full-ricefield.log"
    echo "Verified real Luna new-folder IPC, visible selected XDG icon, collision-safe repeat and no RiceField launch"
    # Start on the actual logged native surface for the second created folder.
    # The compositor must dispatch Press/Motion/Release with an implicit grab,
    # not a synthetic FilePositions::set directly from the test harness.
    folder_position=$(sed -n "s/.*XDG mapped x=\([0-9][0-9]*\) y=\([0-9][0-9]*\) kind=Directory.*/\1 \2/p" \
        "$runtime/file-plate.log" | tail -n 1)
    test -n "$folder_position" || {
        echo "No XDG Directory surface for real drag acceptance" >&2
        exit 1
    }
    set -- $folder_position
    from_x=$1
    from_y=$2
    start_x=$((from_x + 52))
    start_y=$((from_y + 43))
    end_x=$((start_x + 173))
    end_y=$((start_y + 79))
    test "$end_x" -lt 1366
    test "$end_y" -lt 768
    WAYLAND_DISPLAY=wayland-0 "$clicker" --move-only 1100 450 1366 768
    sleep 0.15
    WAYLAND_DISPLAY=wayland-0 grim - > "$runtime/xdg-before-drag.png"
    WAYLAND_DISPLAY=wayland-0 "$clicker" --drag-to "$end_x" "$end_y" \
        "$start_x" "$start_y" 1366 768
    sleep 0.45
    grep -Fq "RicePlate: XDG file icon drop committed" "$runtime/file-plate.log" || {
        echo "Real compositor pointer drag did not complete" >&2
        tail -n 50 "$runtime/file-plate.log" >&2
        exit 1
    }
    test -d "$runtime/file-home/Desktop/New Folder (2)"
    test ! -e "$runtime/full-ricefield.log"
    test ! -e "$runtime/full-gio.log"
    position_file="$runtime/file-config/ricebowl/native-file-positions.json"
    /usr/bin/python3 - "$position_file" "$output" "$from_x" "$from_y" <<"PY"
import json
from pathlib import Path
import sys
path, output, old_x, old_y = sys.argv[1], sys.argv[2], int(sys.argv[3]), int(sys.argv[4])
stored = json.loads(Path(path).read_text())
assert stored["schema_version"] == 1
records = list(stored["records"].values())
assert len(records) >= 1, "No persistent XDG icon positions"
assert any(r["output"] == output and (
    abs(r["x"] - old_x) >= 20 or abs(r["y"] - old_y) >= 20
) for r in records), f"Drag not persisted on the owning output: {records}"
PY
    WAYLAND_DISPLAY=wayland-0 "$clicker" --move-only 1100 450 1366 768
    WAYLAND_DISPLAY=wayland-0 grim - > "$runtime/xdg-after-drag.png"
    /usr/bin/python3 - "$runtime/xdg-before-drag.png" "$runtime/xdg-after-drag.png" <<"PY"
from PIL import Image, ImageChops
import sys
with Image.open(sys.argv[1]) as a, Image.open(sys.argv[2]) as b:
    assert a.size == b.size == (1366, 768)
    diff = ImageChops.difference(
        a.convert("RGB").crop((0, 0, 900, 700)),
        b.convert("RGB").crop((0, 0, 900, 700)),
    )
    changed = sum(max(px) > 20 for px in diff.getdata())
    assert changed > 200, f"Compositor framebuffer did not reflect file drag: {changed}"
PY
    echo "Verified actual XDG icon pointer drag, owner-private persistence, screenshot change and no file operation"
    # A real external Wayland application must regain the keyboard after a
    # desktop icon is intentionally selected. Headless labwc has no physical
    # keyboard: connect the test keyboard BEFORE requesting focus and retain
    # the same live seat across desktop -> GTK -> typed input. A late wtype
    # invocation does not test this focus transition and previously generated
    # NoKeyboardProxy errors instead of a meaningful external-app assertion.
    file_position=$(sed -n "s/.*XDG mapped x=\([0-9][0-9]*\) y=\([0-9][0-9]*\) kind=File.*/\1 \2/p" \
        "$runtime/file-plate.log" | tail -n 1)
    test -n "$file_position"
    set -- $file_position
    # wtype - reads stdin only after creating its virtual keyboard and
    # uploading the keymap. Keep the SAME real keyboard device attached
    # from before desktop selection through external GTK focus and typing.
    # A fresh wtype launched after focus can race labwc input-device routing.
    # The producer is bounded and emits text only after both the actual
    # GTK focus event and a real compositor pointer click.
    (
        count=0
        while [ "$count" -lt 150 ]; do
            if [ -s "$runtime/focus-focused.log" ] &&
                grep -Fq "Pointer remains connected" "$runtime/focus-pointer-click.log" 2>/dev/null; then
                printf "%s" ricebowl-focus-ok
                exit 0
            fi
            count=$((count + 1))
            sleep 0.1
        done
        exit 1
    ) | WAYLAND_DISPLAY=wayland-0 wtype - -k Return \
        > "$runtime/focus-wtype.log" 2>&1 &
    focus_typer=$!
    sleep 0.3
    kill -0 "$focus_typer" || {
        echo "Persistent external-app virtual keyboard failed to attach" >&2
        cat "$runtime/focus-wtype.log" >&2
        exit 1
    }
    focus_confirmations_before=$(grep -Fc "RicePlate: compositor confirmed XDG file keyboard focus" "$runtime/file-plate.log" || :)
    focus_releases_before=$(grep -Fc "RicePlate: XDG file keyboard focus released" "$runtime/file-plate.log" || :)
    # Use the same long-lived keyboard seat as all earlier XDG acceptance.
    # A new wl_seat capability announcement is NOT needed per wtype process.
    test "$(grep -Fc "RicePlate: XDG seat keyboard announced" \
        "$runtime/file-plate.log" || :)" -gt 0 || {
        echo "Persistent keyboard not announced to XDG file desktop" >&2
        tail -n 45 "$runtime/file-plate.log" >&2
        exit 1
    }
    WAYLAND_DISPLAY=wayland-0 "$clicker" "$(($1 + 52))" "$(($2 + 43))" 1366 768
    count=0
    while [ "$count" -lt 18 ]; do
        focus_confirmations_after=$(grep -Fc "RicePlate: compositor confirmed XDG file keyboard focus" "$runtime/file-plate.log" || :)
        test "$focus_confirmations_after" -gt "$focus_confirmations_before" && break
        count=$((count + 1))
        sleep 0.1
    done
    test "$focus_confirmations_after" -gt "$focus_confirmations_before" || {
        echo "Real compositor did not deliver fresh XDG keyboard Enter on this seat" >&2
        tail -n 45 "$runtime/file-plate.log" >&2
        exit 1
    }
    # New external-app handoff must release this confirmed lease, not a
    # previous desktop selection that happened earlier in the test.
    focus_releases_after_icon=$(grep -Fc "RicePlate: XDG file keyboard focus released" "$runtime/file-plate.log" || :)
    # Framebuffer before a real external toplevel lets the failing CI show
    # whether that application became visible, independent of keyboard events.
    WAYLAND_DISPLAY=wayland-0 grim - > "$runtime/focus-before-app.png"
    # Fullscreen is confined to this disposable headless compositor. This
    # is a real, normal GTK3 Wayland client, not an input mock or synthetic
    # wl_keyboard event. Its actual Entry activates only on typed Return.
    cat > "$runtime/focus-receiver.py" <<"RECEIVER"
import os
from pathlib import Path

import gi
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import GLib, Gdk, Gtk

ready = Path(os.environ["FOCUS_RECEIVER_READY"])
focused = Path(os.environ["FOCUS_RECEIVER_FOCUSED"])
received = Path(os.environ["FOCUS_RECEIVER_LOG"])
pointer = Path(os.environ["FOCUS_RECEIVER_POINTER"])
geometry = Path(os.environ["FOCUS_RECEIVER_GEOMETRY"])
keys = Path(os.environ["FOCUS_RECEIVER_KEYS"])
typed = Path(os.environ["FOCUS_RECEIVER_TEXT"])
window = Gtk.Window(title="RiceBowl external Wayland keyboard witness")
window.set_default_size(880, 520)
window.fullscreen()
entry = Gtk.Entry()
entry.set_hexpand(True)
entry.set_vexpand(True)
window.add(entry)

def mapped(*unused):
    ready.write_text("mapped\n")
    x, y = window.get_position()
    w, h = window.get_size()
    geometry.write_text(f"mapped position={x},{y} size={w}x{h}\n")
    return False

def clicked(widget, event):
    pointer.write_text(f"hit widget={type(widget).__name__} at={event.x:.0f},{event.y:.0f}\n")
    return False

def keyboard_focused(*unused):
    # The compositor has focused the real XDG window. Also focus the child
    # entry *after* the window focus-in; focus before map is not sufficient
    # evidence that a specific GTK widget can consume keyboard input.
    entry.grab_focus()
    def confirm_entry_focus():
        if window.is_active() and entry.has_focus():
            focused.write_text("compositor-window-and-gtk-entry-focused\n")
        else:
            geometry.write_text(geometry.read_text() +
                f"gtk-focus-failed window={window.is_active()} entry={entry.has_focus()}\n")
        return False
    GLib.idle_add(confirm_entry_focus)
    return False

def record_key(widget, event):
    with keys.open("a") as log:
        log.write(f"{Gdk.keyval_name(event.keyval)}\n")
    return False

def record_text(widget):
    typed.write_text(widget.get_text())

def activated(widget):
    received.write_text(widget.get_text())
    Gtk.main_quit()

def focus_left(*unused):
    with geometry.open("a") as log:
        log.write("window-focus-out\\n")
    return False

def entry_focus_left(*unused):
    with geometry.open("a") as log:
        log.write("entry-focus-out\\n")
    return False

window.connect("focus-in-event", keyboard_focused)
window.connect("focus-out-event", focus_left)
window.connect("map-event", mapped)
window.connect("button-press-event", clicked)
window.connect("destroy", Gtk.main_quit)
entry.connect("button-press-event", clicked)
entry.connect("focus-out-event", entry_focus_left)
entry.connect("key-press-event", record_key)
entry.connect("changed", record_text)
entry.connect("activate", activated)
window.show_all()
window.set_focus(entry)
entry.grab_focus()
GLib.timeout_add_seconds(20, Gtk.main_quit)
Gtk.main()
RECEIVER
    FOCUS_RECEIVER_READY="$runtime/focus-ready.log" \
        FOCUS_RECEIVER_FOCUSED="$runtime/focus-focused.log" \
        FOCUS_RECEIVER_POINTER="$runtime/focus-pointer.log" \
        FOCUS_RECEIVER_GEOMETRY="$runtime/focus-geometry.log" \
        FOCUS_RECEIVER_KEYS="$runtime/focus-keys.log" \
        FOCUS_RECEIVER_TEXT="$runtime/focus-text.log" \
        FOCUS_RECEIVER_LOG="$runtime/focus-input.log" \
        GDK_BACKEND=wayland WAYLAND_DISPLAY=wayland-0 WAYLAND_DEBUG=1 \
        /usr/bin/python3 -B "$runtime/focus-receiver.py" \
        >"$runtime/focus-app.log" 2>&1 &
    focus_app=$!
    count=0
    while [ ! -s "$runtime/focus-ready.log" ] && [ "$count" -lt 40 ]; do
        kill -0 "$focus_app" 2>/dev/null || break
        count=$((count + 1))
        sleep 0.1
    done
    test -s "$runtime/focus-ready.log" || {
        echo "Real external GTK Wayland window did not map" >&2
        tail -n 50 "$runtime/focus-app.log" >&2
        exit 1
    }
    kill -0 "$focus_app" || {
        echo "External Wayland keyboard witness exited early" >&2
        cat "$runtime/focus-app.log" >&2
        exit 1
    }
    WAYLAND_DISPLAY=wayland-0 grim - > "$runtime/focus-after-map.png"
    /usr/bin/python3 - "$runtime/focus-before-app.png" "$runtime/focus-after-map.png" <<"PY"
from PIL import Image, ImageChops
import sys
with Image.open(sys.argv[1]) as before, Image.open(sys.argv[2]) as after:
    assert before.size == after.size == (1366, 768)
    crop = (250, 100, 1100, 650)
    delta = ImageChops.difference(before.convert("RGB").crop(crop),
                                  after.convert("RGB").crop(crop))
    changed = sum(max(px) > 20 for px in delta.getdata())
    print(f"External GTK toplevel compositor framebuffer changed pixels: {changed}", flush=True)
PY
    # The compositor must report the new toplevel and RicePlate must
    # retire its Exclusive desktop focus before the pointer activates it.
    # A map-event is not sufficient proof of compositor keyboard ownership.
    count=0
    while [ "$count" -lt 40 ]; do
        focus_releases_on_map=$(grep -Fc "RicePlate: XDG file keyboard focus released" "$runtime/file-plate.log" || :)
        test "$focus_releases_on_map" -gt "$focus_releases_after_icon" && break
        count=$((count + 1))
        sleep 0.1
    done
    test "$focus_releases_on_map" -gt "$focus_releases_after_icon" || {
        echo "New app toplevel did not revoke exclusive desktop keyboard surface" >&2
        tail -n 50 "$runtime/file-plate.log" >&2
        exit 1
    }
    # Keep the actual compositor-assigned pointer connection alive until
    # GTK has received a real keyboard event. Otherwise the CI clicker tears
    # down the virtual pointer immediately and can withdraw seat focus before
    # a separate wtype client even starts.
    WAYLAND_DISPLAY=wayland-0 "$clicker" --hold-ms 12000 683 384 1366 768 \
        > "$runtime/focus-pointer-click.log" 2>&1 &
    focus_clicker=$!
    count=0
    while [ ! -s "$runtime/focus-focused.log" ] && [ "$count" -lt 30 ]; do
        count=$((count + 1))
        sleep 0.1
    done
    test -s "$runtime/focus-focused.log" || {
        echo "External GTK Wayland client never received compositor keyboard focus" >&2
        cat "$runtime/focus-pointer-click.log" >&2
        cat "$runtime/focus-geometry.log" 2>/dev/null || :
        cat "$runtime/focus-pointer.log" 2>/dev/null || :
        tail -n 45 "$runtime/file-plate.log" >&2
        tail -n 45 "$runtime/focus-app.log" >&2
        exit 1
    }
    # Input comes from the already-connected wtype process above, which
    # receives stdin only after the compositor click and GTK focus signal.
    # Never create a replacement keyboard at the critical handoff.
    wait "$focus_typer" || {
        echo "Preconnected external-app virtual keyboard failed" >&2
        cat "$runtime/focus-wtype.log" >&2
        exit 1
    }
    focus_typer=
    count=0
    while [ ! -s "$runtime/focus-input.log" ] && [ "$count" -lt 30 ]; do
        count=$((count + 1))
        sleep 0.1
    done
    test "$(cat "$runtime/focus-input.log" 2>/dev/null || :)" = ricebowl-focus-ok || {
        echo "External Wayland app did not receive keyboard after XDG desktop focus" >&2
        cat "$runtime/focus-geometry.log" 2>/dev/null >&2 || :
        cat "$runtime/focus-pointer-click.log" >&2
        echo "GTK text observed:" >&2
        cat "$runtime/focus-text.log" 2>/dev/null >&2 || :
        echo "GTK key events observed:" >&2
        tail -n 35 "$runtime/focus-keys.log" 2>/dev/null >&2 || :
        tail -n 50 "$runtime/file-plate.log" >&2
        tail -n 35 "$runtime/focus-app.log" >&2
        cat "$runtime/focus-wtype.log" >&2
        echo "External GTK Wayland keyboard/pointer protocol events:" >&2
        grep -E "wl_(keyboard|pointer)@.*\.(enter|leave|key|modifiers|button)" \
            "$runtime/focus-app.log" | tail -n 70 >&2 || :
        echo "External GTK Wayland focused state:" >&2
        cat "$runtime/focus-focused.log" "$runtime/focus-geometry.log" \
            "$runtime/focus-pointer.log" 2>/dev/null >&2 || :
        exit 1
    }
    kill -TERM "$focus_clicker" 2>/dev/null || :
    wait "$focus_clicker" 2>/dev/null || :
    focus_clicker=
    focus_releases_after=$(grep -Fc "RicePlate: XDG file keyboard focus released" "$runtime/file-plate.log" || :)
    test "$focus_releases_after" -gt "$focus_releases_after_icon" || {
        echo "Compositor never revoked the fresh desktop keyboard lease on external app activation" >&2
        tail -n 50 "$runtime/file-plate.log" >&2
        exit 1
    }
    echo "Verified keyboard input returned to an actual Wayland client after desktop icon focus"
    echo "Verified genuine file context, read-only properties, Wayland rename, Trash Cancel and confirmed Gio argv"
    echo "Verified live XDG file layers, compositor double-click, external create/rename/delete and inert .desktop/symlink inventory"
    kill "$plate"
    wait "$plate" 2>/dev/null || :
    plate=
    # We own this exact CI compositor PID. On labwc 0.7.1 the --exit client
    # command is not a reliable external teardown mechanism in a headless job.
    kill -TERM "$compositor"
    count=0
    while [ "$count" -lt 40 ]; do
        state=$(ps -o stat= -p "$compositor" 2>/dev/null || :)
        case "$state" in
            ""|*Z*)
                wait "$compositor" 2>/dev/null || :
                echo "Native RicePlate and headless labwc shut down cleanly"
                exit 0 ;;
        esac
        count=$((count + 1))
        sleep 0.25
    done
    echo "CI labwc did not respond to SIGTERM" >&2
    sed -n "1,70p" "$runtime/labwc.log" >&2
    exit 1
RICEBOWL_CI_LABWC_BODY
