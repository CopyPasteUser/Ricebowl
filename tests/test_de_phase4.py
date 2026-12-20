"""Phase 4 unit tests: EU languages, session language_prefs, live rice switcher, Meridian defaults."""

from __future__ import annotations

import stat
from unittest import mock

import pytest

from ricebowl.de import language_prefs, live, meridian_settings, settings, ui_catalog


def test_language_prefs_round_trip_and_apply(tmp_path):
    env = {"XDG_CONFIG_HOME": str(tmp_path)}
    assert language_prefs.load(env) == "auto"
    assert language_prefs.apply(dict(env)) == {}

    language_prefs.save("fr", env)
    assert language_prefs.load(env) == "fr"
    mode = stat.S_IMODE((tmp_path / "ricebowl" / language_prefs.FILE_NAME).stat().st_mode)
    assert mode == 0o600

    applied_env = dict(env)
    applied = language_prefs.apply(applied_env)
    assert applied == {"LANGUAGE": "fr:en", "LC_MESSAGES": "fr_FR.UTF-8"}
    assert applied_env["LC_MESSAGES"] == "fr_FR.UTF-8"

    with pytest.raises(ValueError):
        language_prefs.save("xx", env)


@pytest.mark.parametrize("locale,code", [
    ("en_US.UTF-8", "en"),
    ("de_DE.UTF-8", "de"),
    ("fr_FR.UTF-8", "fr"),
    ("es_ES.UTF-8", "es"),
    ("it_IT.UTF-8", "it"),
    ("pt_PT.UTF-8", "pt"),
    ("nl_NL.UTF-8", "nl"),
    ("pl_PL.UTF-8", "pl"),
    ("debug", "en"),
    ("C", "en"),
])
def test_ui_catalog_supports_8_eu_languages(locale, code):
    assert ui_catalog.language({"LANG": locale}) == code
    if code != "en":
        assert ui_catalog.translate("System Settings", code) != "System Settings"
        assert ui_catalog.translate("Default Apps", code) != "Default Apps"


def test_live_rice_switcher_helpers():
    with mock.patch.object(live, "request", side_effect=live.LiveError("no socket")):
        assert settings.live_rice_status() is None

    with mock.patch("ricebowl.de.staging._hash", return_value="a" * 64), \
            mock.patch.object(live, "request", return_value={"ok": True, "active": "xp-luna-columns"}) as req:
        res = settings.switch_rice_live("xp-luna-columns", expected_active="meridian")
        assert res["active"] == "xp-luna-columns"
        req.assert_called_once_with(
            "apply", recipe="xp-luna-columns", sha256="a" * 64, expected="meridian", environment=None,
        )

    with mock.patch.object(live, "request", return_value={"ok": True, "active": "meridian"}) as req:
        res = settings.restore_rice_live(expected_active="xp-luna-columns")
        assert res["active"] == "meridian"
        req.assert_called_once_with("restore", expected="xp-luna-columns", environment=None)


def test_meridian_defaults_section_wired():
    assert meridian_settings.resolve_page("defaults") == "defaults"
    assert "defaults" in meridian_settings.meridian_search_matches("browser", lang="en")
    assert "defaults" in meridian_settings.MERIDIAN_SIDEBAR_BADGES


def test_default_apps_has_expanded_macos_categories():
    from ricebowl.de import default_apps
    for role in ("browser", "mail", "files", "terminal", "editor", "pdf", "image", "audio", "video", "archive", "calendar"):
        assert role in default_apps.ROLES
        assert role in default_apps._PROBE


def test_luna_quick_launch_round_trip_and_validation(tmp_path):
    from ricebowl.de import luna_quick_launch
    env = {"XDG_CONFIG_HOME": str(tmp_path)}
    assert luna_quick_launch.load(env) == ["files", "terminal", "show-desktop"]
    saved = luna_quick_launch.save(["terminal", "desktop:waterfox.desktop"], env)
    assert saved == ["terminal", "desktop:waterfox.desktop"]
    assert luna_quick_launch.load(env) == ["terminal", "desktop:waterfox.desktop"]
    with pytest.raises(ValueError):
        luna_quick_launch.save(["../bad.desktop"], env)
    assert luna_quick_launch.reset(env) == ["files", "terminal", "show-desktop"]


def test_luna_sections_default_programs_is_english_msgid():
    title = next(t for k, t, _ in settings.LUNA_SECTIONS if k == "defaults")
    assert title == "Default Programs"
    assert ui_catalog.translate(title, "de") == "Standardprogramme"


def test_users_uses_real_fingerprint_api():
    from pathlib import Path
    from ricebowl.de import fingerprint
    assert callable(fingerprint.status)
    assert callable(fingerprint.enroll)
    assert callable(fingerprint.remove_all)
    src = Path(settings.__file__).read_text(encoding="utf-8")
    assert "fingerprint.snapshot" not in src
    assert "fingerprint.enrol(" not in src
    assert "fingerprint.delete_all" not in src
