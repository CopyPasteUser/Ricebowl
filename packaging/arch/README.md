# RiceBowl on Arch Linux (DRAFT)

**Status: untested. Nothing here has been built on Arch yet.** Only `bash -n`
was run on `PKGBUILD` and `archiso/profiledef.sh`; `makepkg`, `namcap` and
`shellcheck` were not available, so the package and the ISO are not validated.
Expect fixes on the first real build.

## Contents

- `PKGBUILD`: package `ricebowl`. Builds the native Rust RicePlate
  (`components/riceplate-wayland`, `cargo build --release --locked`) and
  installs the same layout as the Debian packages: Python payload in
  `/usr/lib/ricebowl-wayland`, `/usr/bin/ricebowl-wayland-{app,session}`,
  `/usr/bin/riceplate-native`, the `ricebowl.desktop` Wayland session,
  portal config, systemd user target, settings launcher. Plymouth theme assets
  ship in the payload (`assets/plymouth`); the helper `ricebowl-plymouth` is
  opt-in, as on Debian.
- `archiso/`: minimal live-ISO profile (`profiledef.sh`, `packages.x86_64`,
  `pacman.conf`, `airootfs/` with a greetd config that preselects the RiceBowl
  session). greetd + tuigreet was chosen over sddm: no Qt/X11 stack, tiny.
- XFCE/X11 is untouched; the session is an extra entry, not a replacement.

## Build the package

Clean chroot recommended (needs `devtools`):

    cd packaging/arch
    makepkg --printsrcinfo > .SRCINFO   # generated, do not hand-edit
    makechrootpkg -c -r "$CHROOT"       # or: makepkg -si  (on a throwaway system)

`source` points at the local checkout (`git+file://`); use a tagged
`git+https://` URL for releases. `sha256sums=('SKIP')` is correct for VCS sources.

## Build the ISO (needs `archiso`, root)

1. Put the built package into a local repo:

       mkdir -p ~/ricebowl-repo && cp ricebowl-*.pkg.tar.zst ~/ricebowl-repo/
       repo-add ~/ricebowl-repo/ricebowl-local.db.tar.gz ~/ricebowl-repo/ricebowl-*.pkg.tar.zst

2. Edit `archiso/pacman.conf`: set the `[ricebowl-local]` `Server = file://...` path.
3. Build:

       sudo mkarchiso -v -w /tmp/archiso-tmp -o out/ packaging/arch/archiso

Draft limitations: no installer, no live user/autologin defined yet, no
`airootfs` customisation beyond greetd.

## Riceware companion apps (optional, `optdepends`)

None are packaged for Arch yet; the PKGBUILD lists them as optional names that
do not resolve until PKGBUILDs exist.

| Package | Role | Repository | State |
|---|---|---|---|
| ricefield | file manager | CopyPasteUser/Ricefield | exists |
| taskotto | task manager | CopyPasteUser/Taskotto | exists |
| ricepaper | text editor | CopyPasteUser/Ricepaper | exists |
| riceview | image viewer | CopyPasteUser/Riceview | planned / in progress (local repo only) |
| ricecalc | calculator | CopyPasteUser/Ricecalc | planned / in progress (local repo only) |
| ricebale | archive manager | CopyPasteUser/Ricebale | planned / in progress (local repo only) |
| ricesack | disk usage | CopyPasteUser/Ricesack | planned / in progress (local repo only) |

RiceCooker uses `checkupdates` (`pacman-contrib`) and `flatpak` when installed;
the Arch/dnf/flatpak adapters are a separate task and may not be merged yet.
