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

## Riceware companion apps (`PKGBUILD.riceware`)

All 7 Riceware apps are built by `PKGBUILD.riceware` and listed in `archiso/packages.x86_64`:

| Package | Role | Repository | State |
|---|---|---|---|
| ricefield | file manager | CopyPasteUser/Ricefield | exists (GitHub + PKGBUILD.riceware) |
| taskotto | task manager | CopyPasteUser/Taskotto | exists (GitHub + PKGBUILD.riceware) |
| ricepaper | text editor | CopyPasteUser/Ricepaper | exists (GitHub + PKGBUILD.riceware) |
| riceview | image viewer | CopyPasteUser/Riceview | exists (GitHub + PKGBUILD.riceware) |
| ricecalc | calculator | CopyPasteUser/Ricecalc | exists (GitHub + PKGBUILD.riceware) |
| ricebale | archive manager | CopyPasteUser/Ricebale | exists (GitHub + PKGBUILD.riceware) |
| ricesack | disk usage | CopyPasteUser/Ricesack | exists (GitHub + PKGBUILD.riceware) |

RiceCooker supports `apt`, `pacman` (`checkupdates` from `pacman-contrib`), `dnf`,
and `flatpak` for updates, software search, and installation.
