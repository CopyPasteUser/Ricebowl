"""Tests for riceware.json manifest and scripts/install_riceware.sh."""
import json
import subprocess
from pathlib import Path

from ricebowl.de import default_apps

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "riceware.json"
INSTALLER = ROOT / "scripts" / "install_riceware.sh"

EXPECTED_IDS = {
    "ricefield",
    "taskotto",
    "ricepaper",
    "riceview",
    "ricecalc",
    "ricebale",
    "ricesack",
}


def test_riceware_manifest_is_valid_and_complete():
    data = json.loads(MANIFEST.read_text(encoding="utf-8"))
    assert data["format_version"] == 1
    apps = data["apps"]
    ids = {app["id"] for app in apps}
    assert ids == EXPECTED_IDS
    for app in apps:
        assert app["repo"].startswith("https://github.com/CopyPasteUser/")
        assert app["repo"].endswith(".git")
        assert app["binary"]
        assert app["desktop_id"].endswith(".desktop")
        role = app.get("default_role")
        if role is not None:
            assert role in default_apps.ROLES


def test_install_riceware_list_outputs_all_apps():
    done = subprocess.run(
        ["bash", str(INSTALLER), "--list"],
        capture_output=True,
        text=True,
        check=True,
        timeout=15,
    )
    for app_id in EXPECTED_IDS:
        assert app_id in done.stdout
