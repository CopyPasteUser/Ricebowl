#!/usr/bin/env bash
set -euo pipefail

usage() {
  cat <<'EOF'
Usage: scripts/visual_qa_multi_res.sh <recipe-token-or-json> [output-dir]

Captures a RiceBowl Wayland recipe at 1024x768, 1366x768, and 1920x1080 in a
private headless labwc session using grim, and writes summary.txt alongside the PNGs.
EOF
}

if [[ "${1:-}" == "-h" || "${1:-}" == "--help" || $# -lt 1 ]]; then
  usage
  [[ "${1:-}" == "-h" || "${1:-}" == "--help" ]] && exit 0 || exit 2
fi

recipe="$1"
repo_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
out_dir="${2:-$HOME/.cache/ricebowl-dev/visual-qa-$(date +%Y%m%d-%H%M%S)}"
resolutions=("1024x768" "1366x768" "1920x1080")

for cmd in labwc grim python3; do
  if ! command -v "$cmd" >/dev/null 2>&1; then
    echo "Missing required tool: $cmd" >&2
    exit 1
  fi
done

shell_bin="$(command -v riceplate-native || true)"
if [[ -z "$shell_bin" ]]; then
  if [[ -x "$repo_root/components/riceplate-wayland/target/release/riceplate-native" ]]; then
    shell_bin="$repo_root/components/riceplate-wayland/target/release/riceplate-native"
  else
    echo "Missing riceplate-native binary (install it or build components/riceplate-wayland --release)." >&2
    exit 1
  fi
fi

# Validate the recipe before launching headless labwc.
python3 - "$repo_root" "$recipe" <<'PY'
import sys
sys.path.insert(0, sys.argv[1])
from ricebowl.de import recipes
loaded = recipes.load(sys.argv[2])
print(f"Validated recipe: {loaded.recipe_id} ({loaded.name})")
PY

mkdir -p "$out_dir"
summary="$out_dir/summary.txt"
: > "$summary"

for res in "${resolutions[@]}"; do
  png="$out_dir/${res}.png"
  tmp_run="$(mktemp -d)"
  chmod 700 "$tmp_run"
  mkdir -p "$tmp_run/cfg"
  echo '<labwc_config/>' > "$tmp_run/cfg/rc.xml"
  cat > "$tmp_run/in.sh" <<EOF
if command -v wlr-randr >/dev/null 2>&1; then
  wlr-randr --output HEADLESS-1 --custom-mode ${res}@60 >/dev/null 2>&1 || true
fi
env -u RICEBOWL_DE_READY_FD -u RICEBOWL_DE_SHELL_CHILD -u RICEBOWL_DE_LIVE \
  -u RICEBOWL_DE_NESTED -u RICEBOWL_DE_RECIPE -u RICEBOWL_DM_SESSION \
  -u RICEBOWL_RICEFIELD_THEME_FILE -u RICEBOWL_TASKOTTO_RICEPACK \
  "$shell_bin" --recipe "$recipe" >"$tmp_run/shell.log" 2>&1 &
app=\$!
sleep 2
grim "$png"
kill "\$app" 2>/dev/null || true
wait "\$app" 2>/dev/null || true
labwc --exit >/dev/null 2>&1 || true
EOF
  status=0
  env -u WAYLAND_DISPLAY -u DISPLAY \
    XDG_RUNTIME_DIR="$tmp_run" \
    WLR_BACKENDS=headless \
    WLR_HEADLESS_OUTPUTS=1 \
    WLR_RENDERER=pixman \
    WLR_LIBINPUT_NO_DEVICES=1 \
    LIBGL_ALWAYS_SOFTWARE=1 \
    timeout 60 labwc -C "$tmp_run/cfg" -s "sh $tmp_run/in.sh" >"$tmp_run/labwc.log" 2>&1 || status=$?
  rm -rf "$tmp_run"
  if [[ "$status" -eq 0 && -f "$png" ]]; then
    dims="$(file "$png" 2>/dev/null | sed 's/.*: //')"
    echo "$res  OK  $png  ($dims)" | tee -a "$summary"
  else
    echo "$res  FAIL  exit=$status" | tee -a "$summary"
  fi
done

echo "Summary written to $summary"
