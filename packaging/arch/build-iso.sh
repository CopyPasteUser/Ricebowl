#!/usr/bin/env bash
# Build RiceBowl + Riceware Arch packages into a local repo and produce an ISO with mkarchiso.
# Run on an Arch Linux host with: base-devel, archiso, git, cargo.
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
WORKDIR="${1:-$HERE/build}"
REPO_DIR="$WORKDIR/repo"
ISO_OUT="$WORKDIR/out"

mkdir -p "$REPO_DIR" "$ISO_OUT"

echo "==> Building ricebowl package..."
(cd "$HERE" && PKGDEST="$REPO_DIR" makepkg -f --noconfirm --cleanbuild)

echo "==> Building riceware split packages..."
(cd "$HERE" && PKGDEST="$REPO_DIR" makepkg -p PKGBUILD.riceware -f --noconfirm --cleanbuild)

echo "==> Indexing local pacman repo..."
repo-add "$REPO_DIR/ricebowl-local.db.tar.gz" "$REPO_DIR"/*.pkg.tar.zst

echo "==> Building ISO with mkarchiso..."
PROFILE_COPY="$WORKDIR/profile"
rm -rf "$PROFILE_COPY"
cp -a "$HERE/archiso" "$PROFILE_COPY"
sed -i "s|Server = file:///var/cache/ricebowl-local|Server = file://$REPO_DIR|g" "$PROFILE_COPY/pacman.conf"

sudo mkarchiso -v -w "$WORKDIR/work" -o "$ISO_OUT" "$PROFILE_COPY"
echo "==> Done: $ISO_OUT"
