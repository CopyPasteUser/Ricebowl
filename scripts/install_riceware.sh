#!/usr/bin/env bash
set -euo pipefail

repo_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
manifest="$repo_root/riceware.json"
clone_dir="${HOME}"
only=""
dry_run=0
list_only=0
apply_defaults=1

usage() {
  cat <<'EOF'
Usage: scripts/install_riceware.sh [options]

Options:
  --list            Print the Riceware suite manifest and exit
  --dry-run         Show clone/pull/install commands without running them
  --only <id>       Install only one app id (e.g. riceview)
  --dir <path>      Parent directory for cloned repos (default: $HOME)
  --no-defaults     Do not update ~/.config/mimeapps.list after installing
  -h, --help        Show this help
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --list) list_only=1 ;;
    --dry-run) dry_run=1 ;;
    --only) only="${2:?--only requires an app id}"; shift ;;
    --dir) clone_dir="${2:?--dir requires a path}"; shift ;;
    --no-defaults) apply_defaults=0 ;;
    -h|--help) usage; exit 0 ;;
    *) echo "Unknown option: $1" >&2; usage >&2; exit 2 ;;
  esac
  shift
done

if [[ ! -f "$manifest" ]]; then
  echo "Manifest not found: $manifest" >&2
  exit 1
fi

read_apps() {
  python3 - "$manifest" "$only" <<'PY'
import json, sys
data = json.load(open(sys.argv[1], encoding="utf-8"))
only = sys.argv[2]
apps = data.get("apps", [])
if only:
    apps = [a for a in apps if a["id"] == only]
    if not apps:
        print(f"Unknown app id: {only}", file=sys.stderr)
        sys.exit(2)
for a in apps:
    print(f"{a['id']}\t{a['name']}\t{a['repo']}\t{a['role']}\t{a['desktop_id']}")
PY
}

if [[ "$list_only" -eq 1 ]]; then
  read_apps | while IFS=$'\t' read -r id name repo role desktop; do
    printf '%-12s %-12s %-22s %s\n' "$id" "$name" "$role" "$repo"
  done
  exit 0
fi

run_cmd() {
  if [[ "$dry_run" -eq 1 ]]; then
    printf '[dry-run]'
    printf ' %q' "$@"
    printf '\n'
  else
    "$@"
  fi
}

mapfile -t rows < <(read_apps)
for row in "${rows[@]}"; do
  IFS=$'\t' read -r id name repo role desktop <<<"$row"
  dir_name="$(basename "$repo" .git)"
  target="$clone_dir/$dir_name"
  echo "==> $name ($id)"
  if [[ -d "$target/.git" ]]; then
    if [[ "$dry_run" -eq 1 ]]; then
      run_cmd git -C "$target" pull --ff-only
    elif [[ -z "$(git -C "$target" status --porcelain)" ]]; then
      run_cmd git -C "$target" pull --ff-only
    else
      echo "    Skipping git pull (working tree has local changes): $target"
    fi
  else
    run_cmd git clone "$repo" "$target"
  fi
  if [[ -x "$target/install.sh" ]]; then
    run_cmd bash "$target/install.sh"
  elif [[ "$dry_run" -eq 1 ]]; then
    echo "[dry-run] (cd $target && ./install.sh)"
  else
    echo "    No executable install.sh found in $target" >&2
    exit 1
  fi
done

if [[ "$apply_defaults" -eq 1 ]]; then
  if [[ "$dry_run" -eq 1 ]]; then
    echo "[dry-run] apply_riceware_defaults() via macrice.de.default_apps"
  else
    python3 - "$repo_root" <<'PY'
import sys
sys.path.insert(0, sys.argv[1])
from ricebowl.de import default_apps
print("Applied XDG defaults:", default_apps.apply_riceware_defaults())
PY
  fi
fi
