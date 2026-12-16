#!/usr/bin/env bash
# A complete private Win10 session, started the way a login starts it, in a
# headless labwc: shell and window frames come up, the dark mode setting
# reaches the frames, and the idle memory (PSS) of all its processes is
# printed and must stay under 300 MB.
# Usage: smoke_win10_session.sh [OUTDIR]
set -euo pipefail
ROOT=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd -P)
OUT=${1:-"$ROOT/dist/riceplate-native-preview"}
BIN_DIR="$ROOT/components/riceplate-wayland/target/release"
[ -x "$BIN_DIR/riceplate-native" ] || { echo "Missing release riceplate-native" >&2; exit 1; }
mkdir -p "$OUT"
WORK=$(mktemp -d -t ricebowl-win10-XXXXXXXX)
RT="$WORK/rt"
ours() { # processes whose environment names this private runtime directory
    grep -lz -- "^XDG_RUNTIME_DIR=$RT\$" /proc/[0-9]*/environ 2>/dev/null | cut -d/ -f3 || true
}
cleanup() {
    for signal in TERM KILL; do
        for pid in $(ours); do kill "-$signal" "$pid" 2>/dev/null || true; done
        sleep 0.5
    done
    for mount in "$RT/gvfs" "$RT/doc"; do
        fusermount3 -uz "$mount" 2>/dev/null || true
    done
    rm -rf -- "$WORK" 2>/dev/null || true
}
trap cleanup EXIT
fail() { echo "win10-session: $1" >&2; tail -n 40 "$RT/session.log" >&2 || true; exit 1; }
mkdir -p "$WORK/home/.config/ricebowl" "$WORK/home/.local/share" "$RT"
chmod 0700 "$WORK/home/.config" "$WORK/home/.config/ricebowl" "$RT"
for variable in $(env | sed -n 's/^\(RICEBOWL_[A-Z0-9_]*\)=.*/\1/p'); do unset "$variable"; done
unset LABWC_PID WAYLAND_DISPLAY DISPLAY
export HOME="$WORK/home" XDG_CONFIG_HOME="$WORK/home/.config" XDG_DATA_HOME="$WORK/home/.local/share"
export XDG_CACHE_HOME="$WORK/home/.cache" XDG_RUNTIME_DIR="$RT" PATH="$BIN_DIR:$PATH"
export WLR_BACKENDS=headless WLR_RENDERER=pixman PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$ROOT"
dbus-run-session -- python3 "$ROOT/launcher.py" de start --panel native --recipe win10 --nested \
    > "$RT/session.log" 2>&1 &
wait_for() { # description command...
    local what=$1 count=0; shift
    until "$@" >/dev/null 2>&1; do
        count=$((count + 1)); [ "$count" -lt 150 ] || fail "$what"; sleep 0.1
    done
}
socket() { compgen -G "$RT/ricebowl-live-*.sock"; }
wait_for 'the session did not start' socket
WAYLAND_DISPLAY=$(basename "$(socket | head -1)" .sock); export WAYLAND_DISPLAY=${WAYLAND_DISPLAY#ricebowl-live-}
CONFIG=$(compgen -G "$RT/ricebowl-labwc-*" | head -1)
panel() { for pid in $(ours); do grep -qaz -- '--recipe' "/proc/$pid/cmdline" && tr '\0' ' ' < "/proc/$pid/cmdline" | grep 'riceplate-native --recipe win10' && return 0; done; return 1; }
wait_for 'the taskbar did not start' panel
grep -q '<name>RiceBowl-Ten</name>' "$CONFIG/rc.xml" || fail 'the frames do not use the Win10 theme'
sleep "${SETTLE:-15}"
panel >/dev/null || fail 'the taskbar stopped'
grim "$OUT/win10-session.png"
python3 - $(ours) <<'PY'
import sys
rows = []
for pid in sys.argv[1:]:
    try:
        with open(f"/proc/{pid}/smaps_rollup") as stream:
            pss = next(int(line.split()[1]) for line in stream if line.startswith("Pss:"))
        with open(f"/proc/{pid}/cmdline", "rb") as stream:
            command = stream.read().replace(b"\0", b" ").decode(errors="replace")[:70]
    except (OSError, StopIteration):
        continue
    if "/proc/" not in command and not command.startswith("python3 - "):
        rows.append((pss / 1024, command))
for pss, command in sorted(rows, reverse=True):
    print(f"{pss:7.1f} MB  {command}")
total = sum(pss for pss, _ in rows)
print(f"{total:7.1f} MB  total PSS")
sys.exit(total >= 300)
PY
# The shell notices the saved setting and has the frames recoloured.
printf '{"dark_mode": false, "accent": "#0078d7"}\n' > "$XDG_CONFIG_HOME/ricebowl/win10_prefs.json"
wait_for 'the light setting did not reach the frames' \
    grep -q 'window.active.title.bg.color: #ffffff' "$CONFIG/themerc-override"
sleep 1
grim "$OUT/win10-session-light.png"
panel >/dev/null || fail 'the taskbar stopped'
echo 'Win10 session: PASS'
