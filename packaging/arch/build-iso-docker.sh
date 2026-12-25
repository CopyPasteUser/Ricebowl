#!/usr/bin/env bash
# Build RiceBowl + Riceware Arch packages and bootable archiso inside Docker (archlinux:latest).
# Works on Debian/Ubuntu hosts without native pacstrap/mkarchiso.
#
# Usage:
#   ./build-iso-docker.sh [OUTPUT_DIR] [--boot-qemu]
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
OUT_DIR="$HERE/build"
BOOT_QEMU=0

for arg in "$@"; do
  case "$arg" in
    --boot-qemu) BOOT_QEMU=1 ;;
    *) OUT_DIR="$arg" ;;
  esac
done

mkdir -p "$OUT_DIR"

if ! command -v docker >/dev/null 2>&1 || ! docker info >/dev/null 2>&1; then
  echo "Docker daemon is not available on this host." >&2
  echo "Install/start Docker (or run ./build-iso.sh directly on an Arch Linux host)." >&2
  exit 2
fi

echo "==> Building RiceBowl Arch ISO inside archlinux:latest container..."
docker run --rm --privileged \
  -v "$HERE:/work/arch:rw" \
  -v "$OUT_DIR:/work/out:rw" \
  archlinux:latest \
  bash -euo pipefail -c '
    pacman -Syu --noconfirm --needed base-devel archiso git rust sudo
    id -u builder >/dev/null 2>&1 || useradd -m builder
    echo "builder ALL=(ALL) NOPASSWD: ALL" > /etc/sudoers.d/builder
    chown -R builder:builder /work/out
    su - builder -c "bash /work/arch/build-iso.sh /work/out"
  '

ISO=$(ls -1t "$OUT_DIR"/out/*.iso 2>/dev/null | head -n1 || true)
echo "==> ISO build finished: ${ISO:-none found}"

if [[ "$BOOT_QEMU" -eq 1 && -n "$ISO" ]]; then
  echo "==> Booting ISO in QEMU..."
  exec qemu-system-x86_64 \
    -m 2048 \
    -smp 2 \
    -enable-kvm \
    -cdrom "$ISO" \
    -boot d \
    -display gtk
fi
