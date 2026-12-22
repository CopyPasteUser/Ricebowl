"""Tests for Phantom Noir-Comic keybinds, window chrome, and ricefetch."""
import xml.etree.ElementTree as ET
from pathlib import Path

from ricebowl.de import recipes, ricefetch, terminal_skins, window_chrome


def _cmd(kb: ET.Element) -> str:
    actions = kb.findall("action")
    assert actions
    action = actions[-1]
    return (action.get("command") or action.findtext("command") or "").strip()


def test_patch_labwc_rc_installs_phantom_keybinds_and_replaces_base():
    base_rc = (Path(__file__).resolve().parents[1] / "ricebowl/de/resources/labwc/rc.xml").read_text(
        encoding="utf-8"
    )
    recipe = recipes.parse((Path(__file__).resolve().parents[1] / "examples/wayland/phantom.json").read_bytes())
    patched = window_chrome.labwc_rc(base_rc, recipe)
    root = ET.fromstring(patched)
    by_key = {kb.get("key"): kb for kb in root.findall("./keyboard/keybind")}

    assert "Super_L" in by_key
    assert "ISO_Level3_Shift" not in by_key
    # A bare modifier fires on press and would hijack every right-Ctrl combination.
    assert "Control_R" not in by_key
    assert _cmd(by_key["W-space"]) == "riceplate-native --desktop-command start-menu"
    assert _cmd(by_key["W-a"]) == "riceplate-native --desktop-command control-center"
    assert _cmd(by_key["W-e"]).endswith("ricefield")
    assert _cmd(by_key["W-Return"]).endswith("de terminal --look phantom")
    assert _cmd(by_key["Print"]).endswith("de screenshot --shot-ui")
    assert _cmd(by_key["Super_L"]) == window_chrome.SUPER_TAP_COMMAND
    assert _cmd(by_key["Super_R"]) == window_chrome.SUPER_TAP_COMMAND
    assert by_key["Super_L"].get("onRelease") is None


def test_phantom_ricefetch_and_prompt():
    out = ricefetch.render("phantom", color=False)
    assert "Phantom" in out
    assert "PHANTOM" in terminal_skins.prompt_snippet("phantom")


def test_install_private_phantom_theme(tmp_path):
    target = window_chrome.install_private_phantom_theme(tmp_path)
    assert window_chrome.private_phantom_theme_installed(tmp_path)
    for name in ("themerc", "close.xbm", "max.xbm", "max_toggled.xbm", "iconify.xbm"):
        assert (target / name).is_file()
