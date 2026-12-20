#!/usr/bin/env bash
# Phase 2T smoke: a headless labwc takes each rice's own pointer live.
#
# Writes XCURSOR_THEME/XCURSOR_PATH into the labwc ``environment`` file the
# way the live rice switch does (macrice.de.rice_cursors), sends the
# reconfigure signal, moves the pointer and checks the drawn arrow: white for
# Windows 10 and XP Luna, black for Meridian. Never touches the running
# session: no WAYLAND_DISPLAY/DISPLAY/LABWC_PID, private config dir.
#
#     scripts/smoke_rice_cursors.sh OUTDIR
set -euo pipefail
root="$(cd "$(dirname "$0")/.." && pwd)"
out="${1:?usage: $0 OUTDIR}"
mkdir -p "$out"
out="$(cd "$out" && pwd)"
probe="$root/components/riceplate-wayland/target/release/examples/wayland_pointer_click"
for tool in labwc grim python3; do command -v "$tool" >/dev/null || { echo "missing $tool" >&2; exit 2; }; done
[[ -x "$probe" ]] || { echo "build the riceplate-wayland examples first" >&2; exit 2; }
cfg="$(mktemp -d)"; trap 'rm -rf "$cfg"' EXIT
chmod 700 "$cfg"
printf '<?xml version="1.0"?>\n<labwc_config/>\n' > "$cfg/rc.xml"
printf 'XCURSOR_THEME=default\n' > "$cfg/environment"
cat > "$cfg/in.sh" <<IN
sleep 0.5
i=0
for look in win10 luna meridian; do
  python3 - "\$look" <<'PY'
import sys
from pathlib import Path
sys.path.insert(0, "$root")
from ricebowl.de import rice_cursors
look = sys.argv[1]
rice_cursors.write_environment(Path("$cfg"), {
    "XCURSOR_THEME": rice_cursors.THEMES[look],
    "XCURSOR_PATH": str(rice_cursors.ASSETS)})
PY
  kill -HUP "\$LABWC_PID"; sleep 0.8
  "$probe" --move-only \$((300 + i * 10)) 300 1280 800 >/dev/null; sleep 0.4
  grim "$out/\$look.png"; i=\$((i + 1))
done
labwc --exit
IN
env -u WAYLAND_DISPLAY -u DISPLAY -u LABWC_PID WLR_BACKENDS=headless WLR_LIBINPUT_NO_DEVICES=1 \
    WLR_RENDERER=pixman timeout 30 labwc --config-dir "$cfg" --startup "sh $cfg/in.sh" \
    > "$out/labwc.log" 2>&1 || true
python3 - "$out" <<'PY'
import sys
from pathlib import Path
from PIL import Image
out = Path(sys.argv[1])
want = {"win10": "white", "luna": "white", "meridian": "black"}
failed = []
for look, colour in want.items():
    image = Image.open(out / f"{look}.png").convert("RGB")
    box = image.point(lambda v: 255 if v else 0).convert("L").getbbox()
    if box is None:
        failed.append(f"{look}: no pointer drawn"); continue
    x0, y0, x1, y1 = box
    # The arrow body: inside, a little right of the left edge, upper half.
    body = [image.getpixel((x, y)) for x in range(x0 + 2, x0 + 5) for y in range(y0 + 7, y0 + 11)]
    light = sum(1 for p in body if sum(p) > 600)
    dark = sum(1 for p in body if 0 < sum(p) < 120)
    seen = "white" if light > dark else "black" if dark > light else "unclear"
    print(f"{look}: pointer at {box}, body {seen}")
    if seen != colour:
        failed.append(f"{look}: body {seen}, expected {colour}")
if failed:
    print("FAIL: " + "; ".join(failed)); sys.exit(1)
print("PASS: labwc switched to each rice's own pointer live")
PY
