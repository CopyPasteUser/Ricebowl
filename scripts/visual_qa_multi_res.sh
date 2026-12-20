#!/usr/bin/env bash
set -euo pipefail

usage() {
  cat <<'EOF'
Usage: scripts/visual_qa_multi_res.sh <recipe-token-or-json> [output-dir]

Captures a RiceBowl Wayland recipe at 1024x768, 1366x768, and 1920x1080 in a
headless labwc session using grim, and writes summary.txt alongside the PNGs.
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
from macrice.de import recipes
loaded = recipes.load(sys.argv[2])
print(f"Validated recipe: {loaded.recipe_id} ({loaded.name})")
PY

mkdir -p "$out_dir"
summary="$out_dir/summary.txt"
: > "$summary"

for res in "${resolutions[@]}"; do
  w="${res%x*}"
  h="${res#*x}"
  png="$out_dir/${res}.png"
  tmp_cfg="$(mktemp -d)"
  status=0
  env -u WAYLAND_DISPLAY -u DISPLAY \
    WLR_BACKENDS=headless \
    WLR_HEADLESS_OUTPUTS=1 \
    WLR_RENDERER=pixman \
    XDG_RUNTIME_DIR="$tmp_cfg" \
    bash -c '
      set -e
      res="$1"; w="$2"; h="$3"; png="$4"; shell_bin="$5"; recipe="$6"
      labwc -s "$shell_bin --recipe $recipe" >/dev/null 2>&1 &
      pid=$!
      trap "kill $pid 2>/dev/null || true; wait $pid 2>/dev/null || true" EXIT
      for _ in $(seq 1 40); do
        if ls "$XDG_RUNTIME_DIR"/wayland-* >/dev/null 2>&1; then break; fi
        sleep 0.1
      done
      sock="$(basename "$(ls "$XDG_RUNTIME_DIR"/wayland-* | head -n1)")"
      export WAYLAND_DISPLAY="$sock"
      if command -v wlr-randr >/dev/null 2>&1; then
        wlr-randr --output HEADLESS-1 --custom-mode "${w}x${h}@60" >/dev/null 2>&1 || true
      fi
      sleep 2
      grim "$png"
    ' _ "$res" "$w" "$h" "$png" "$shell_bin" "$recipe" || status=$?
  rm -rf "$tmp_cfg"
  if [[ "$status" -eq 0 && -f "$png" ]]; then
    dims="$(file "$png" 2>/dev/null | sed 's/.*: //')"
    echo "$res  OK  $png  ($dims)" | tee -a "$summary"
  else
    echo "$res  FAIL  exit=$status" | tee -a "$summary"
  fi
done

echo "Summary written to $summary"
