#!/usr/bin/env bash
# shellcheck disable=SC2034
# DRAFT, UNTESTED: RiceBowl live ISO profile, minimal fork of archiso "baseline".
iso_name="ricebowl"
iso_label="RICEBOWL_$(date --date="@${SOURCE_DATE_EPOCH:-$(date +%s)}" +%Y%m)"
iso_publisher="RiceBowl <https://github.com/CopyPasteUser/RiceBowl>"
iso_application="RiceBowl Live/Install ISO (draft)"
iso_version="$(date --date="@${SOURCE_DATE_EPOCH:-$(date +%s)}" +%Y.%m.%d)"
install_dir="arch"
buildmodes=('iso')
bootmodes=('bios.syslinux'
           'uefi.systemd-boot')
arch="x86_64"
pacman_conf="pacman.conf"
airootfs_image_type="squashfs"
airootfs_image_tool_options=('-comp' 'xz' '-Xbcj' 'x86' '-b' '1M' '-Xdict-size' '1M')
bootstrap_tarball_compression=('zstd' '-c' '-T0' '--auto-threads=logical' '--long' '-19')
file_permissions=(
  ["/etc/shadow"]="0:0:400"
  ["/etc/gshadow"]="0:0:400"
  ["/etc/greetd/config.toml"]="0:0:644"
)
