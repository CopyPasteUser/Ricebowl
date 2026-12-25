"""Tests for per-rice Firefox / Waterfox browser skins (userChrome/userContent/user.js)."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from ricebowl.de import browser_skins


def _balanced_braces(css: str) -> bool:
    depth = 0
    for ch in css:
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth < 0:
                return False
    return depth == 0


def test_discover_profiles_prefers_install_default(tmp_path: Path) -> None:
    wf_root = tmp_path / ".waterfox"
    p0 = wf_root / "zfc4bp81.default-release"
    p1 = wf_root / "b3f4vf9x.68-edition-default"
    active = wf_root / "Firefox-Import"
    for d in (p0, p1, active):
        d.mkdir(parents=True)

    (wf_root / "installs.ini").write_text(
        "[88C3C15439AF9DF7]\nDefault=Firefox-Import\nLocked=1\n",
        encoding="utf-8",
    )
    (wf_root / "profiles.ini").write_text(
        "[Profile0]\nName=default-release\nIsRelative=1\nPath=zfc4bp81.default-release\n\n"
        "[Profile1]\nName=68-edition-default\nIsRelative=1\nPath=b3f4vf9x.68-edition-default\nDefault=1\n\n"
        "[Install88C3C15439AF9DF7]\nDefault=Firefox-Import\nLocked=1\n",
        encoding="utf-8",
    )

    found = browser_skins.discover_profiles({"HOME": str(tmp_path)})
    assert len(found) == 3
    assert found[0].browser == "waterfox"
    assert found[0].path == active.resolve()
    assert found[0].is_default is True
    assert found[1].path == p1.resolve()
    assert found[1].is_default is False


@pytest.mark.parametrize(
    ("look", "dark", "accent", "needle"),
    [
        ("win10", True, "#e81123", "#e81123"),
        ("win10", False, "#0078d7", "border-radius: 0px"),
        ("luna", False, None, "#f49b24"),
        ("luna", True, None, "#17191f"),
        ("meridian", True, "#8f5bd6", "#8f5bd6"),
        ("meridian", False, "#2b6ef2", "#ff5f57"),
        ("phantom", True, None, "skewX(-11deg)"),
        ("phantom", False, None, "#f4f4f6"),
    ],
)
def test_render_all_looks_balanced_and_distinct(
    look: str, dark: bool, accent: str | None, needle: str
) -> None:
    chrome = browser_skins.render_user_chrome(look, dark=dark, accent=accent)
    content = browser_skins.render_user_content(look, dark=dark, accent=accent)
    assert chrome.startswith(browser_skins.MANAGED_HEADER_PREFIX)
    assert content.startswith(browser_skins.MANAGED_HEADER_PREFIX)
    assert _balanced_braces(chrome), f"Unbalanced braces in {look} userChrome.css"
    assert _balanced_braces(content), f"Unbalanced braces in {look} userContent.css"
    assert needle in chrome
    assert "@media (prefers-color-scheme: light)" in chrome
    assert "@media (prefers-color-scheme: dark)" in chrome
    assert "@media (prefers-color-scheme: light)" in content
    assert "@media (prefers-color-scheme: dark)" in content

    forced = browser_skins.render_user_chrome(look, dark=dark, accent=accent, follow_system=False)
    assert "@media (prefers-color-scheme:" not in forced
    assert _balanced_braces(forced)


def test_resolve_look_and_mode_uses_live_recipe_settings(tmp_path: Path) -> None:
    cfg = tmp_path / "ricebowl"
    cfg.mkdir(mode=0o700)
    appearance = cfg / "meridian-appearance.json"
    appearance.write_text(
        json.dumps({"version": 1, "mode": "dark", "accent": "#8f5bd6"}),
        encoding="utf-8",
    )
    appearance.chmod(0o600)
    env = {"HOME": str(tmp_path), "XDG_CONFIG_HOME": str(tmp_path)}
    look, dark, accent, _custom = browser_skins.resolve_look_and_mode(recipe="meridian", env=env)
    assert look == "meridian"
    assert dark is True
    assert accent == "#8f5bd6"


def test_meridian_traffic_lights_respect_button_side() -> None:
    right_css = browser_skins.render_user_chrome("meridian", dark=True)
    assert "order: 100 !important;" in right_css
    assert ".titlebar-min {\n  order: 1 !important;" in right_css
    assert ".titlebar-max,\n.titlebar-restore {\n  order: 2 !important;" in right_css
    assert ".titlebar-close {\n  order: 3 !important;" in right_css
    assert _balanced_braces(right_css)

    left_css = browser_skins.render_user_chrome("meridian", dark=True, button_side="left")
    assert "order: -1 !important;" in left_css
    assert ".titlebar-close {\n  order: 1 !important;" in left_css
    assert ".titlebar-min {\n  order: 2 !important;" in left_css
    assert ".titlebar-max,\n.titlebar-restore {\n  order: 3 !important;" in left_css
    assert _balanced_braces(left_css)


def test_apply_meridian_follows_saved_window_buttons(tmp_path: Path) -> None:
    cfg = tmp_path / ".config" / "ricebowl"
    cfg.mkdir(parents=True, mode=0o700)
    appearance = cfg / "meridian-appearance.json"
    appearance.write_text(
        json.dumps({"version": 1, "mode": "dark", "window_buttons": "left"}),
        encoding="utf-8",
    )
    appearance.chmod(0o600)
    prof = tmp_path / ".waterfox" / "Firefox-Import"
    (prof / "chrome").mkdir(parents=True)
    (tmp_path / ".waterfox" / "installs.ini").write_text(
        "[ABC]\nDefault=Firefox-Import\n", encoding="utf-8"
    )
    env = {"HOME": str(tmp_path), "XDG_CONFIG_HOME": str(tmp_path / ".config")}
    res = browser_skins.apply("meridian", env=env)
    assert res["window_buttons"] == "left"
    assert "order: -1 !important;" in (prof / "chrome" / "userChrome.css").read_text(encoding="utf-8")

    appearance.write_text(
        json.dumps({"version": 1, "mode": "dark", "window_buttons": "right"}),
        encoding="utf-8",
    )
    appearance.chmod(0o600)
    res2 = browser_skins.apply("meridian", env=env)
    assert res2["window_buttons"] == "right"
    assert "order: 100 !important;" in (prof / "chrome" / "userChrome.css").read_text(encoding="utf-8")


@pytest.mark.parametrize("look", ("win10", "luna", "meridian", "phantom"))
@pytest.mark.parametrize("dark", (False, True))
def test_chromium_theme_manifest_export(tmp_path: Path, look: str, dark: bool) -> None:
    env = {"HOME": str(tmp_path), "XDG_CONFIG_HOME": str(tmp_path)}
    out_dir = browser_skins.export_chromium_theme(look, dark=dark, env=env)
    manifest_file = out_dir / "manifest.json"
    assert manifest_file.is_file()
    manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
    assert manifest["manifest_version"] == 3
    colors = manifest["theme"]["colors"]
    for key in ("frame", "toolbar", "tab_text", "ntp_background", "omnibox_background"):
        rgb = colors[key]
        assert isinstance(rgb, list) and len(rgb) == 3
        assert all(isinstance(v, int) and 0 <= v <= 255 for v in rgb)


def test_custom_palette_override_included() -> None:
    palette = {
        "canvas": "#101218",
        "surface": "#181c26",
        "text": "#f0f4ff",
        "accent": "#22c55e",
        "corner_radius": 6,
        "border_width": 2,
    }
    chrome = browser_skins.render_user_chrome("meridian", dark=True, custom_palette=palette)
    assert "--rb-accent: #22c55e;" in chrome
    assert "--rb-radius: 6px;" in chrome
    assert _balanced_braces(chrome)


def test_apply_backup_sync_and_restore_preserves_user_files(tmp_path: Path) -> None:
    env = {"HOME": str(tmp_path), "XDG_CONFIG_HOME": str(tmp_path / ".config")}
    prof = tmp_path / ".waterfox" / "Firefox-Import"
    chrome = prof / "chrome"
    chrome.mkdir(parents=True)
    (tmp_path / ".waterfox" / "installs.ini").write_text(
        "[ABC]\nDefault=Firefox-Import\n", encoding="utf-8"
    )

    orig_chrome = "/* user custom css */\n#nav-bar { opacity: 0.99; }\n"
    orig_user_js = 'user_pref("browser.startup.page", 3);\n'
    (chrome / "userChrome.css").write_text(orig_chrome, encoding="utf-8")
    (prof / "user.js").write_text(orig_user_js, encoding="utf-8")

    # Default is opt-in False: sync_if_enabled is a no-op.
    assert browser_skins.enabled(env) is False
    assert browser_skins.sync_if_enabled("phantom", env=env) is False

    # Apply Phantom rice: backs up unmanaged files & merges user.js.
    res = browser_skins.apply("phantom", env=env)
    assert res["ok"] is True
    assert res["enabled"] is True
    assert str(prof.resolve()) in res["updated_profiles"]
    assert (chrome / "userChrome.css.ricebowl-backup").read_text(encoding="utf-8") == orig_chrome
    assert (prof / "user.js.ricebowl-backup").read_text(encoding="utf-8") == orig_user_js

    merged_js = (prof / "user.js").read_text(encoding="utf-8")
    assert 'user_pref("browser.startup.page", 3);' in merged_js
    assert browser_skins.USER_JS_START in merged_js
    assert "toolkit.legacyUserProfileCustomizations.stylesheets" in merged_js

    # Switch via sync_if_enabled now that it is enabled.
    from ricebowl.de import recipes as recipes_mod
    xp_luna = recipes_mod.parse(
        (Path(__file__).resolve().parents[1] / "examples" / "wayland" / "xp-luna.json").read_bytes()
    )
    assert browser_skins.sync_if_enabled(xp_luna, env=env) is True
    assert "luna" in (chrome / "userChrome.css").read_text(encoding="utf-8")
    assert (chrome / "userChrome.css.ricebowl-backup").read_text(encoding="utf-8") == orig_chrome

    # Restore brings back exact original files and removes backup/managed-only content.
    restored = browser_skins.restore(env=env)
    assert restored["enabled"] is False
    assert (chrome / "userChrome.css").read_text(encoding="utf-8") == orig_chrome
    assert not (chrome / "userContent.css").exists()
    assert (prof / "user.js").read_text(encoding="utf-8") == orig_user_js
    assert not (chrome / "userChrome.css.ricebowl-backup").exists()


def test_cli_browser_theme_roundtrip(tmp_path: Path) -> None:
    cfg_dir = tmp_path / ".config"
    cfg_dir.mkdir(mode=0o700)
    cfg_dir.chmod(0o700)
    env = {
        "HOME": str(tmp_path),
        "XDG_CONFIG_HOME": str(cfg_dir),
        "PATH": "/usr/bin:/bin",
    }
    prof = tmp_path / ".mozilla" / "firefox" / "demo.default"
    prof.mkdir(parents=True)
    (tmp_path / ".mozilla" / "firefox" / "installs.ini").write_text(
        "[XYZ]\nDefault=demo.default\n", encoding="utf-8"
    )

    for op in ("status", "apply", "restore"):
        proc = subprocess.run(
            [sys.executable, "-m", "ricebowl", "de", "browser-theme", "--browser-op", op, "--json"],
            env=env,
            cwd=str(Path(__file__).resolve().parents[1]),
            capture_output=True,
            text=True,
            check=False,
        )
        assert proc.returncode == 0, proc.stderr
        payload = json.loads(proc.stdout)
        if op == "status":
            assert payload["enabled"] is False
            assert len(payload["profiles"]) == 1
        elif op == "apply":
            assert payload["ok"] is True
            assert len(payload["updated_profiles"]) == 1
        else:
            assert payload["ok"] is True
            assert payload["enabled"] is False
