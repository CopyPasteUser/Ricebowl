#!/usr/bin/env bash
# Distro-agnostic RiceBowl + Riceware suite helper.
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
REPO_ROOT="$(cd -- "$SCRIPT_DIR/.." && pwd -P)"
DRY_RUN=0

usage() {
  cat <<'HELP'
Usage: scripts/install_suite.sh [--dry-run] <command> [args]

Commands:
  --check-deps                 Detect distro (apt/pacman/dnf) and report missing runtime deps
  --sync-ricebowl              Sync RiceBowl runtime payload to /usr/lib/ricebowl-wayland/
  --install-riceware [PARENT]  Build & install all 7 Riceware apps from PARENT (default: parent of repo)
  --help, -h                   Show this help text
HELP
}

run_cmd() {
  if (( DRY_RUN )); then
    printf '[dry-run]'
    printf ' %q' "$@"
    printf '\n'
  else
    "$@"
  fi
}

detect_distro() {
  local id="" id_like=""
  if [[ -r /etc/os-release ]]; then
    # shellcheck disable=SC1091
    id="$(grep -E '^ID=' /etc/os-release | head -n1 | cut -d= -f2- | tr -d '"' | tr '[:upper:]' '[:lower:]' || true)"
    id_like="$(grep -E '^ID_LIKE=' /etc/os-release | head -n1 | cut -d= -f2- | tr -d '"' | tr '[:upper:]' '[:lower:]' || true)"
  fi
  for word in $id $id_like; do
    case "$word" in
      arch|manjaro|endeavouros) echo "pacman"; return ;;
      debian|ubuntu|linuxmint|pop) echo "apt"; return ;;
      fedora|rhel|centos) echo "dnf"; return ;;
    esac
  done
  if command -v pacman >/dev/null 2>&1; then echo "pacman"
  elif command -v apt-get >/dev/null 2>&1; then echo "apt"
  elif command -v dnf >/dev/null 2>&1; then echo "dnf"
  else echo "unknown"
  fi
}

check_deps() {
  local pm
  pm="$(detect_distro)"
  echo "Detected package manager: $pm"
  local missing=()
  for bin in labwc mako wlopm foot grim slurp wl-copy pkexec python3 cargo; do
    if ! command -v "$bin" >/dev/null 2>&1; then
      missing+=("$bin")
    fi
  done
  if (( ${#missing[@]} == 0 )); then
    echo "All core runtime tools are installed."
    return 0
  fi
  echo "Missing tools: ${missing[*]}"
  case "$pm" in
    pacman)
      echo "Suggested command:"
      echo "  sudo pacman -S --needed labwc mako wlopm foot grim slurp wl-clipboard polkit mate-polkit xorg-xhost python python-gobject gtk3 gtk-layer-shell python-pillow librsvg cargo pacman-contrib"
      ;;
    apt)
      echo "Suggested command:"
      echo "  sudo apt-get install -y labwc mako-notifier wlopm foot grim slurp wl-clipboard policykit-1 mate-polkit x11-xserver-utils python3 python3-gi gir1.2-gtk-3.0 gir1.2-gtklayershell-0.1 python3-pil librsvg2-common cargo"
      ;;
    dnf)
      echo "Suggested command:"
      echo "  sudo dnf install -y labwc mako wlopm foot grim slurp wl-clipboard polkit mate-polkit xhost python3 python3-gobject gtk3 gtk-layer-shell python3-pillow librsvg2 cargo"
      ;;
    *)
      echo "Install the equivalent packages for: ${missing[*]}"
      ;;
  esac
}

sync_ricebowl() {
  local dst="/usr/lib/ricebowl-wayland"
  echo "Syncing RiceBowl runtime -> $dst"
  if command -v rsync >/dev/null 2>&1; then
    run_cmd sudo rsync -a --delete --exclude='__pycache__' "$REPO_ROOT/ricebowl/" "$dst/ricebowl/"
  else
    run_cmd sudo mkdir -p "$dst/ricebowl"
    run_cmd sudo cp -a "$REPO_ROOT/ricebowl/." "$dst/ricebowl/"
  fi
  for desk in ricebowl-clock.desktop ricebowl-color-picker.desktop ricebowl-font-viewer.desktop ricebowl-welcome.desktop; do
    if [[ -f "$REPO_ROOT/packaging/wayland/$desk" ]]; then
      run_cmd sudo install -m 644 "$REPO_ROOT/packaging/wayland/$desk" "/usr/share/applications/$desk"
    fi
  done
  if command -v update-desktop-database >/dev/null 2>&1; then
    run_cmd sudo update-desktop-database /usr/share/applications || true
  fi
}

install_riceware() {
  local parent="${1:-$(dirname "$REPO_ROOT")}"
  local manifest="$REPO_ROOT/riceware.json"
  if [[ ! -f "$manifest" ]]; then
    echo "Missing manifest: $manifest" >&2
    exit 1
  fi
  python3 - "$manifest" <<'PY' | while IFS=$'\t' read -r app_id repo_url; do
import json, sys
data = json.load(open(sys.argv[1], encoding="utf-8"))
for app in data["apps"]:
    print(f"{app['id']}\t{app['repo']}")
PY
    local dir_name
    dir_name="$(basename "$repo_url" .git)"
    local app_dir="$parent/$dir_name"
    if [[ ! -d "$app_dir" ]]; then
      echo "SKIP $app_id (not cloned at $app_dir)"
      continue
    fi
    echo "==> Building & installing $app_id from $app_dir"
    if [[ -x "$app_dir/install.sh" ]]; then
      run_cmd bash "$app_dir/install.sh"
    else
      echo "SKIP $app_id (no install.sh)"
    fi
  done
}

if (( $# == 0 )); then
  usage
  exit 0
fi

while (( $# > 0 )); do
  case "$1" in
    --dry-run) DRY_RUN=1; shift ;;
    --check-deps) check_deps; exit 0 ;;
    --sync-ricebowl) sync_ricebowl; exit 0 ;;
    --install-riceware) shift; install_riceware "${1:-}"; exit 0 ;;
    --help|-h) usage; exit 0 ;;
    *) echo "Unknown option: $1" >&2; usage >&2; exit 2 ;;
  esac
done
