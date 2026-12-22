#!/usr/bin/env bash
# Install, upgrade, rollback, remove and purge the four RiceBowl packages in a
# private dpkg root. Needs only dpkg and bubblewrap: no root, no Docker, no
# download, and the host package database is never opened.
#
#   scripts/smoke_package_lifecycle.sh OLD_DIR NEW_DIR
#
# Dependencies from the distribution are not resolved here (--force-depends);
# scripts/smoke_wayland_upgrade_rollback.sh covers that with Docker.
set -euo pipefail
if [[ "${1:-}" != --inner ]]; then
    [[ $# -eq 2 && -d "$1" && -d "$2" ]] || { sed -n '6p' "$0" >&2; exit 2; }
    command -v bwrap >/dev/null || { echo "Missing bubblewrap" >&2; exit 77; }
    self=$(realpath -- "$0")
    exec bwrap --ro-bind / / --tmpfs /mnt --tmpfs /tmp --proc /proc --dev /dev \
        --ro-bind "$(realpath -- "$1")" /tmp/old --ro-bind "$(realpath -- "$2")" /tmp/new \
        --ro-bind "$self" /tmp/lifecycle.sh \
        --unshare-user --unshare-pid --uid 0 --gid 0 --die-with-parent \
        bash /tmp/lifecycle.sh --inner
fi

root=/mnt/root
packages=(ricebowl-wayland-core ricebowl-wayland-session ricebowl-riceplate-native ricebowl-wayland-desktop)
mkdir -p "$root"/var/lib/dpkg/{info,updates,triggers} "$root"/{etc,home/owner/.config/ricebowl/recipes}
: >"$root/var/lib/dpkg/status"
echo '{"keep": "my own recipe"}' >"$root/home/owner/.config/ricebowl/recipes/mine.json"
echo 'Session=xfce' >"$root/home/owner/.dmrc"
user_state() { find "$root/home" -type f -exec sha256sum {} + | sort; }
before=$(user_state)
fail() { echo "FAIL: $*" >&2; exit 1; }
run() { dpkg --root="$root" --force-not-root --force-depends --force-bad-path "$@"; }
version() { dpkg-query --admindir="$root/var/lib/dpkg" -W -f='${db:Status-Abbrev}${Version}' "$1" 2>/dev/null || :; }
expect() {
    local package
    for package in "${packages[@]}"; do
        [[ "$(version "$package")" == ii*"$1" ]] \
            || fail "$package is '$(version "$package")', expected $1"
    done
}
unchanged() { [[ "$(user_state)" == "$before" ]] || fail "$1 touched the user's own files"; }
installed() { dpkg-deb --field "$1" Version; }

run --install /tmp/old/*.deb >/dev/null 2>&1 || fail "installing the previous release"
for deb in /tmp/old/*.deb; do
    [[ "$(version "$(dpkg-deb --field "$deb" Package)")" == ii*"$(installed "$deb")" ]] || fail "previous release incomplete"
done
unchanged "installing"
echo "PASS install of the previous release"

head -c 4000 "$(ls /tmp/new/ricebowl-wayland-core_*.deb)" >/tmp/broken.deb
if run --install /tmp/broken.deb >/dev/null 2>&1; then fail "a truncated package was accepted"; fi
[[ "$(version ricebowl-wayland-core)" == ii* ]] || fail "the truncated package damaged the installation"
echo "PASS a damaged package is rejected, the installation stays"

run --install /tmp/new/*.deb >/dev/null 2>&1 || fail "upgrade"
expect 1.0.0
test -x "$root/usr/bin/riceplate-native"
test -f "$root/usr/share/wayland-sessions/ricebowl.desktop"
grep -Fxq 'version=1.0.0' "$root/usr/lib/ricebowl-wayland/BUILDINFO" || fail "BUILDINFO"
cd /
PYTHONDONTWRITEBYTECODE=1 HOME=/tmp PYTHONPATH="$root/usr/lib/ricebowl-wayland" \
    python3 -c 'import ricebowl; assert ricebowl.__version__ == "1.0.0"; assert "/mnt/root/" in ricebowl.__file__'
[[ -z "$(dpkg --root="$root" --force-not-root --audit)" ]] || fail "dpkg audit after the upgrade"
unchanged "the upgrade"
echo "PASS upgrade to 1.0.0"

run --install --force-downgrade /tmp/old/*.deb >/dev/null 2>&1 || fail "rollback"
[[ "$(version ricebowl-wayland-core)" != *1.0.0 ]] || fail "rollback kept 1.0.0"
unchanged "the rollback"
run --install /tmp/new/*.deb >/dev/null 2>&1 || fail "second upgrade"
expect 1.0.0
echo "PASS rollback to the previous release and upgrade again"

run --purge "${packages[@]}" >/dev/null 2>&1 || fail "purge"
left=$(find "$root" -path "$root/var/lib/dpkg" -prune -o -path "$root/home" -prune -o -type f -print)
[[ -z "$left" ]] || fail "files left after purge: $left"
unchanged "purging"
echo "PASS purge removes every package file and keeps the user's own files"

run --install /tmp/new/*.deb >/dev/null 2>&1 || fail "clean installation"
expect 1.0.0
echo "PASS clean installation of 1.0.0"
