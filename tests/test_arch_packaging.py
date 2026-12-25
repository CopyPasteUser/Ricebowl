"""Static validation tests for Arch Linux packaging & ISO scripts."""

from __future__ import annotations

import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ARCH_DIR = ROOT / "packaging" / "arch"


def test_arch_shell_scripts_and_pkgbuilds_parse() -> None:
    for script in (
        ARCH_DIR / "build-iso.sh",
        ARCH_DIR / "build-iso-docker.sh",
        ARCH_DIR / "PKGBUILD",
        ARCH_DIR / "PKGBUILD.riceware",
        ARCH_DIR / "archiso" / "profiledef.sh",
    ):
        assert script.is_file(), f"Missing {script}"
        proc = subprocess.run(
            ["bash", "-n", str(script)],
            capture_output=True,
            text=True,
            check=False,
        )
        assert proc.returncode == 0, f"bash -n failed for {script}: {proc.stderr}"


def test_archiso_packages_include_runtime_and_all_riceware() -> None:
    pkg_file = ARCH_DIR / "archiso" / "packages.x86_64"
    packages = {
        line.strip()
        for line in pkg_file.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.strip().startswith("#")
    }
    required = {
        "labwc", "mako", "foot", "swaylock", "polkit", "wlopm",
        "libnotify", "udisks2", "python-gobject", "gtk3", "libarchive",
        "qt5ct", "qt6ct", "greetd", "greetd-tuigreet",
        "ricebowl", "ricefield", "taskotto", "ricepaper",
        "riceview", "ricecalc", "ricebale", "ricesack",
    }
    missing = sorted(required - packages)
    assert not missing, f"Missing Arch ISO packages: {missing}"


def test_pkgbuild_riceware_installs_ricefield_picker_and_libarchive() -> None:
    text = (ARCH_DIR / "PKGBUILD.riceware").read_text(encoding="utf-8")
    assert "ricefield-picker" in text
    assert "libarchive" in text


def test_arch_pkgbuild_includes_welcome_desktop() -> None:
    text = (ARCH_DIR / "PKGBUILD").read_text(encoding="utf-8")
    assert "ricebowl-welcome.desktop" in text


def test_greetd_config_exists_and_launches_ricebowl() -> None:
    greetd = ARCH_DIR / "archiso" / "airootfs" / "etc" / "greetd" / "config.toml"
    assert greetd.is_file()
    content = greetd.read_text(encoding="utf-8")
    assert "ricebowl" in content.lower() or "tuigreet" in content.lower()
