"""Tests for live session-private color-scheme refresh (Meridian & Cobalt)."""
from pathlib import Path
from types import SimpleNamespace

from ricebowl.de import meridian_appearance, ten_appearance


def _seed_session(root: Path, *, gtk_dir: str, dark: bool = True) -> None:
    prefer = "1" if dark else "0"
    for sub in ("gtk-3.0", "gtk-4.0"):
        d = root / gtk_dir / sub
        d.mkdir(parents=True)
        (d / "settings.ini").write_text(
            f"[Settings]\ngtk-application-prefer-dark-theme={prefer}\n",
            encoding="utf-8",
        )
    src = root / "meridian-dconf" / "ricebowl-meridian.d"
    src.mkdir(parents=True)
    scheme = "'prefer-dark'" if dark else "'prefer-light'"
    (src / "00-ricebowl-meridian").write_text(
        f"[org/gnome/desktop/interface]\ncolor-scheme={scheme}\n",
        encoding="utf-8",
    )


def test_refresh_session_scheme_noop_without_session_dir():
    assert meridian_appearance.refresh_session_scheme(True, {}) is False


def test_refresh_session_scheme_updates_ini_and_dconf(tmp_path):
    _seed_session(tmp_path, gtk_dir="meridian-gtk", dark=True)
    calls = []

    def fake_run(argv, **_kw):
        calls.append(argv)
        Path(argv[2]).write_bytes(b"compiled")
        return SimpleNamespace(returncode=0)

    ok = meridian_appearance.refresh_session_scheme(
        False,
        {"RICEBOWL_DE_SESSION_CONFIG": str(tmp_path)},
        which=lambda name: "/usr/bin/dconf" if name == "dconf" else None,
        run=fake_run,
    )
    assert ok is True
    assert "gtk-application-prefer-dark-theme=0" in (
        tmp_path / "meridian-gtk/gtk-3.0/settings.ini"
    ).read_text(encoding="utf-8")
    assert "color-scheme='prefer-light'" in (
        tmp_path / "meridian-dconf/ricebowl-meridian.d/00-ricebowl-meridian"
    ).read_text(encoding="utf-8")
    assert calls and calls[0][0] == "/usr/bin/dconf" and calls[0][1] == "compile"
    assert (tmp_path / "meridian-dconf/ricebowl-meridian").read_bytes() == b"compiled"


def test_ten_appearance_refresh_updates_css_and_session_scheme(tmp_path):
    _seed_session(tmp_path, gtk_dir="ten-gtk", dark=True)
    theme_dir = tmp_path / "share/themes" / ten_appearance.THEME_NAME
    theme_dir.mkdir(parents=True)
    env = {
        "RICEBOWL_DE_SESSION_CONFIG": str(tmp_path),
        "GTK_THEME": ten_appearance.THEME_NAME,
    }
    assert ten_appearance.refresh({"dark_mode": False, "accent": "#0063b1"}, env) is True
    assert "gtk-application-prefer-dark-theme=0" in (
        tmp_path / "ten-gtk/gtk-3.0/settings.ini"
    ).read_text(encoding="utf-8")
    assert (theme_dir / "gtk-3.0/gtk.css").is_file()


def test_refresh_session_button_layout_updates_ini_and_dconf(tmp_path):
    for sub in ("gtk-3.0", "gtk-4.0"):
        d = tmp_path / "meridian-gtk" / sub
        d.mkdir(parents=True)
        (d / "settings.ini").write_text(
            "[Settings]\ngtk-decoration-layout=:minimize,maximize,close\n",
            encoding="utf-8",
        )
    src = tmp_path / "meridian-dconf" / "ricebowl-meridian.d"
    src.mkdir(parents=True)
    (src / "00-ricebowl-meridian").write_text(
        "[org/gnome/desktop/wm/preferences]\nbutton-layout=':minimize,maximize,close'\n",
        encoding="utf-8",
    )
    calls = []

    def fake_run(argv, **_kw):
        calls.append(argv)
        Path(argv[2]).write_bytes(b"compiled")
        return SimpleNamespace(returncode=0)

    ok = meridian_appearance.refresh_session_button_layout(
        "left",
        {"RICEBOWL_DE_SESSION_CONFIG": str(tmp_path)},
        which=lambda name: "/usr/bin/dconf" if name == "dconf" else None,
        run=fake_run,
    )
    assert ok is True
    assert "gtk-decoration-layout=close,minimize,maximize:" in (
        tmp_path / "meridian-gtk/gtk-3.0/settings.ini"
    ).read_text(encoding="utf-8")
    assert "button-layout='close,minimize,maximize:'" in (
        tmp_path / "meridian-dconf/ricebowl-meridian.d/00-ricebowl-meridian"
    ).read_text(encoding="utf-8")
    assert calls and calls[0][0] == "/usr/bin/dconf" and calls[0][1] == "compile"


def test_save_window_buttons_preserves_appearance_fields(tmp_path):
    import json
    from ricebowl.de import meridian_settings

    env = {"HOME": str(tmp_path), "XDG_CONFIG_HOME": str(tmp_path / ".config")}
    meridian_settings.save_appearance_mode("dark", env=env)
    meridian_settings.save_appearance_accent("#8f5bd6", env=env)
    meridian_settings.save_appearance_flag("reduce_transparency", True, env=env)
    meridian_settings.save_window_buttons("left", env=env)
    saved = json.loads((tmp_path / ".config/ricebowl/meridian-appearance.json").read_text(encoding="utf-8"))
    assert saved["mode"] == "dark"
    assert saved["accent"] == "#8f5bd6"
    assert saved["reduce_transparency"] is True
    assert saved["window_buttons"] == "left"
    assert meridian_settings.load_window_buttons(env=env) == "left"

    meridian_settings.save_appearance_flag("reduce_motion", True, env=env)
    meridian_settings.save_appearance_mode("light", env=env)
    assert meridian_settings.load_window_buttons(env=env) == "left"


def test_refresh_session_animations_updates_ini_and_dconf(tmp_path):
    for gtk_dir in ("meridian-gtk", "ten-gtk", "phantom-gtk"):
        for sub in ("gtk-3.0", "gtk-4.0"):
            d = tmp_path / gtk_dir / sub
            d.mkdir(parents=True)
            (d / "settings.ini").write_text(
                "[Settings]\ngtk-enable-animations=1\n",
                encoding="utf-8",
            )
    src = tmp_path / "meridian-dconf" / "ricebowl-meridian.d"
    locks = src / "locks"
    locks.mkdir(parents=True)
    (src / "00-ricebowl-meridian").write_text(
        "[org/gnome/desktop/interface]\ncolor-scheme='prefer-dark'\n",
        encoding="utf-8",
    )
    (locks / "00-ricebowl-meridian").write_text(
        "/org/gnome/desktop/interface/color-scheme\n",
        encoding="utf-8",
    )
    calls = []

    def fake_run(argv, **_kw):
        calls.append(argv)
        Path(argv[2]).write_bytes(b"compiled")
        return SimpleNamespace(returncode=0)

    ok = meridian_appearance.refresh_session_animations(
        True,
        {"RICEBOWL_DE_SESSION_CONFIG": str(tmp_path)},
        which=lambda name: "/usr/bin/dconf" if name == "dconf" else None,
        run=fake_run,
    )
    assert ok is True
    for gtk_dir in ("meridian-gtk", "ten-gtk", "phantom-gtk"):
        ini = (tmp_path / gtk_dir / "gtk-3.0/settings.ini").read_text(encoding="utf-8")
        assert "gtk-enable-animations=0" in ini
    assert "enable-animations=false" in (
        tmp_path / "meridian-dconf/ricebowl-meridian.d/00-ricebowl-meridian"
    ).read_text(encoding="utf-8")
    assert "/org/gnome/desktop/interface/enable-animations" in (
        locks / "00-ricebowl-meridian"
    ).read_text(encoding="utf-8")
    assert calls and calls[0][0] == "/usr/bin/dconf" and calls[0][1] == "compile"


def test_gtk_settings_ini_includes_animations():
    on = meridian_appearance.gtk_settings_ini(animations=True)
    off = meridian_appearance.gtk_settings_ini(animations=False)
    assert "gtk-enable-animations=1" in on
    assert "gtk-enable-animations=0" in off
