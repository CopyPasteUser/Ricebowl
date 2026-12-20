from __future__ import annotations

import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ARCH = ROOT / "packaging" / "arch"


def test_arch_scripts_parse_cleanly():
    for path in (
        ARCH / "PKGBUILD",
        ARCH / "PKGBUILD.riceware",
        ARCH / "archiso" / "profiledef.sh",
        ARCH / "build-iso.sh",
    ):
        res = subprocess.run(["bash", "-n", str(path)], capture_output=True, text=True)
        assert res.returncode == 0, f"bash -n failed for {path}: {res.stderr}"


def test_pkgbuild_uses_ricebowl_and_mit_license():
    text = (ARCH / "PKGBUILD").read_text(encoding="utf-8")
    assert "license=('MIT')" in text
    assert "macrice/" not in text
    assert "launcher.py macrice" not in text
    assert "launcher.py ricebowl" in text


def test_all_riceware_apps_in_pkgbuild_and_iso_packages():
    manifest = json.loads((ROOT / "riceware.json").read_text(encoding="utf-8"))
    app_ids = [app["id"] for app in manifest["apps"]]
    pkgrw = (ARCH / "PKGBUILD.riceware").read_text(encoding="utf-8")
    pkgs = set((ARCH / "archiso" / "packages.x86_64").read_text(encoding="utf-8").splitlines())
    for app_id in app_ids:
        assert f"package_{app_id}()" in pkgrw, f"missing package_{app_id} in PKGBUILD.riceware"
        assert app_id in pkgs, f"missing {app_id} in archiso/packages.x86_64"


def test_iso_autologin_and_systemd_wants():
    greetd = (ARCH / "archiso" / "airootfs" / "etc" / "greetd" / "config.toml").read_text(encoding="utf-8")
    assert "[initial_session]" in greetd
    assert 'user = "live"' in greetd
    assert "/usr/bin/ricebowl-wayland-session" in greetd
    wants = ARCH / "archiso" / "airootfs" / "etc" / "systemd" / "system" / "multi-user.target.wants"
    for svc in ("NetworkManager.service", "bluetooth.service", "greetd.service"):
        assert (wants / svc).is_symlink(), f"missing symlink for {svc}"
