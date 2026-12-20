from __future__ import annotations

import os
import stat
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SESSION = ROOT / "packaging" / "wayland" / "ricebowl-wayland-session"
DESKTOP = ROOT / "packaging" / "wayland" / "ricebowl-recovery.desktop"


def test_session_script_syntax_and_desktop_entry():
    res = subprocess.run(["sh", "-n", str(SESSION)], capture_output=True, text=True)
    assert res.returncode == 0, res.stderr
    text = DESKTOP.read_text(encoding="utf-8")
    assert "Exec=/usr/bin/ricebowl-wayland-session --rescue" in text
    assert "Name=RiceBowl (Safe Mode / Recovery)" in text


def _make_fake_labwc(bin_dir: Path, out_dir: Path) -> Path:
    script = bin_dir / "labwc"
    script.write_text(
        f"""#!/bin/sh
if [ "$1" = "-C" ] && [ -n "$2" ]; then
    cp -a "$2/." "{out_dir}/"
    exit 0
fi
exit 1
""",
        encoding="utf-8",
    )
    script.chmod(0o755)
    return script


def test_rescue_mode_generates_valid_xml_and_autostart(tmp_path):
    bin_dir = tmp_path / "bin"
    out_dir = tmp_path / "captured"
    bin_dir.mkdir()
    out_dir.mkdir()
    _make_fake_labwc(bin_dir, out_dir)
    term = bin_dir / "foot"
    term.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    term.chmod(0o755)
    launcher = bin_dir / "fuzzel"
    launcher.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    launcher.chmod(0o755)

    env = {**os.environ, "PATH": f"{bin_dir}:/usr/bin:/bin", "XDG_RUNTIME_DIR": str(tmp_path)}
    res = subprocess.run([str(SESSION), "--rescue"], env=env, capture_output=True, text=True)
    assert res.returncode == 0, res.stderr

    rc_xml = ET.fromstring((out_dir / "rc.xml").read_text(encoding="utf-8"))
    keys = {kb.get("key") for kb in rc_xml.findall("keyboard/keybind")}
    assert {"W-Return", "W-space", "A-F4", "C-A-BackSpace"} <= keys

    menu_xml = ET.fromstring((out_dir / "menu.xml").read_text(encoding="utf-8"))
    menu = menu_xml.find("menu[@id='root-menu']")
    assert menu is not None

    autostart = out_dir / "autostart"
    assert autostart.is_file()
    assert stat.S_IMODE(autostart.stat().st_mode) & 0o111
    assert "ELECTRON_OZONE_PLATFORM_HINT" in autostart.read_text(encoding="utf-8")


def test_auto_fallback_on_session_crash(tmp_path):
    bin_dir = tmp_path / "bin"
    out_dir = tmp_path / "captured"
    home_dir = tmp_path / "home"
    fallback_dir = home_dir / ".local" / "bin"
    bin_dir.mkdir()
    out_dir.mkdir()
    fallback_dir.mkdir(parents=True)
    _make_fake_labwc(bin_dir, out_dir)
    failing_app = fallback_dir / "ricebowl"
    failing_app.write_text("#!/bin/sh\necho 'simulated crash' >&2\nexit 1\n", encoding="utf-8")
    failing_app.chmod(0o755)

    test_session = tmp_path / "ricebowl-wayland-session"
    session_text = SESSION.read_text(encoding="utf-8")
    assert "app=/usr/bin/ricebowl-wayland-app" in session_text
    test_session.write_text(
        session_text.replace(
            "app=/usr/bin/ricebowl-wayland-app",
            "app=/nonexistent/ricebowl-wayland-app",
            1,
        ),
        encoding="utf-8",
    )
    test_session.chmod(0o755)

    env = {
        **os.environ,
        "HOME": str(home_dir),
        "PATH": f"{bin_dir}:/usr/bin:/bin",
        "XDG_RUNTIME_DIR": str(tmp_path),
    }
    res = subprocess.run([str(test_session)], env=env, capture_output=True, text=True)
    assert res.returncode == 0, res.stderr
    assert (out_dir / "rc.xml").is_file(), "rescue labwc should have been launched"
    errlog = tmp_path / "ricebowl-session-error.log"
    assert "simulated crash" in errlog.read_text(encoding="utf-8")
