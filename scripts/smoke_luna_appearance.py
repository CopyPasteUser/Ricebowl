#!/usr/bin/env python3
"""CI only: the XP Luna app appearance is real, session-only and reversible (LX2).

Runs headless labwc compositors in a throw-away XDG_RUNTIME_DIR, HOME and
XDG_CONFIG_HOME. The fake user already has a compiled dconf user database
(icon theme Humanity, font Inter 11), a gtk-3.0/settings.ini and a
fontconfig file; all of it must be byte-identical at the end.

* ``login``   the full-login launcher (``session.start(nested=False)``) with a
              saved Luna selection, executed up to its labwc exec; that exact
              labwc argv/env then runs. labwc's own environment must carry the
              cursor theme; a real GTK3 Wayland client started with the
              session environment must report RiceBowl-Luna, RiceHub-Luna-Icons,
              "Tahoma 9" and RiceBowl-Luna-Cursors, and ``fc-match Tahoma`` must find
              Wine's tahoma.ttf inside the session but not outside it.
* ``classic`` the same launcher with a classic selection: no appearance
              variable at all, and the client sees the user's own settings.
* ``live``    ``de start --nested --panel native`` with classic, live switch to
              Luna and back: the environment of the running RicePlate process
              (which every app it launches inherits) gains and then loses the
              Luna variables, verified with the GTK client in that environment.

The labwc binary is whatever ``labwc`` is first on PATH (prefix /opt/labwc-sg5
for the 0.7.2 pin). Usage: smoke_luna_appearance.py RUNTIME ARTIFACT_DIR
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import smoke_luna_window_chrome as chrome  # noqa: E402

from ricebowl.de import luna_appearance  # noqa: E402

PROBE = ROOT / "scripts/luna_appearance_probe.py"
LUNA = {"gtk-theme-name": "RiceBowl-Luna", "gtk-icon-theme-name": "RiceHub-Luna-Icons",
        "gtk-font-name": f"Tahoma {luna_appearance.FONT_SIZE}",
        "gtk-cursor-theme-name": "RiceBowl-Luna-Cursors"}
USER = {"gtk-icon-theme-name": "Humanity", "gtk-font-name": "Inter 11"}


def log(message: str) -> None:
    print(f"[luna-appearance] {message}", flush=True)


def require_host() -> None:
    host = luna_appearance.detect()
    missing = [name for name, ok in (
        ("fonts-wine", host.tahoma), ("dconf-cli", host.dconf),
        ("RiceBowl-Luna-Cursors", host.own_cursor),
        ("RiceBowl-Luna assets", host.gtk_theme and host.icon_theme)) if not ok]
    if missing:
        raise SystemExit("Missing test dependency: " + ", ".join(missing))


def fake_user(base: Path) -> tuple[Path, Path]:
    home = base / "home"
    config = base / "user-config"
    keyfile = base / "user-dconf.d"
    for directory in (home / ".cache/fontconfig", home / ".icons/default", config / "dconf",
                      config / "gtk-3.0", config / "fontconfig", keyfile):
        directory.mkdir(parents=True, exist_ok=True)
    (keyfile / "00-user").write_text("[org/gnome/desktop/interface]\n"
                                     "icon-theme='Humanity'\nfont-name='Inter 11'\n"
                                     "cursor-theme='Adwaita'\nclock-format='12h'\n")
    subprocess.run(["dconf", "compile", str(config / "dconf/user"), str(keyfile)], check=True)
    (config / "gtk-3.0/settings.ini").write_text("[Settings]\ngtk-theme-name=Adwaita\n")
    (config / "fontconfig/fonts.conf").write_text("<?xml version=\"1.0\"?>\n<fontconfig/>\n")
    (home / ".icons/default/index.theme").write_text("[Icon Theme]\nInherits=Adwaita\n")
    return home, config


def digest(*roots: Path) -> dict[str, str]:
    """Hash every user file; RiceBowl's own recipe selection state is excluded."""
    result = {}
    for root in roots:
        for path in sorted(root.rglob("*")):
            parts = path.relative_to(root).parts
            if "ricebowl" in parts:
                continue
            # fontconfig regenerates its cache in a fresh HOME on first use; it is not user data.
            if parts[:2] == (".cache", "fontconfig"):
                continue
            if path.is_symlink():
                result[str(path)] = "link:" + os.readlink(path)
            elif path.is_file():
                result[str(path)] = hashlib.sha256(path.read_bytes()).hexdigest()
    return result


def session_env(runtime: Path, home: Path, config: Path) -> dict[str, str]:
    env = chrome.session_env(runtime)
    for key in (*luna_appearance.MANAGED, luna_appearance.BASE_KEY, "GTK_THEME"):
        env.pop(key, None)
    env.update({"HOME": str(home), "XDG_CONFIG_HOME": str(config),
                "XDG_CACHE_HOME": str(home / ".cache")})
    return env


def gtk(env: dict[str, str]) -> dict:
    result = subprocess.run(["/usr/bin/python3", str(PROBE)], env={**env, "GDK_BACKEND": "wayland"},
                            capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stdout + result.stderr
    return json.loads(result.stdout.strip().splitlines()[-1])


def fc_match(env: dict[str, str]) -> str:
    return subprocess.run(["fc-match", "-f", "%{file}", "Tahoma"], env=env, capture_output=True,
                          text=True, check=True, timeout=30).stdout


def environ(pid: int) -> dict[str, str]:
    raw = Path(f"/proc/{pid}/environ").read_bytes().split(b"\0")
    return dict(item.decode().split("=", 1) for item in raw if b"=" in item)


def assert_luna(seen: dict, where: str) -> None:
    for key, value in LUNA.items():
        assert seen[key] == value, f"{where}: {key}={seen[key]!r}, expected {value!r}"
    assert seen["label-font"] == LUNA["gtk-font-name"], f"{where}: label font {seen}"
    assert "/RiceHub-Luna-Icons/" in (seen["folder-icon"] or ""), f"{where}: icon {seen}"


def assert_user(seen: dict, where: str) -> None:
    for key, value in USER.items():
        assert seen[key] == value, f"{where}: {key}={seen[key]!r}, expected {value!r}"
    assert seen["gtk-theme-name"] != "RiceBowl-Luna", f"{where}: Luna theme leaked {seen}"


def assert_clean(env: dict[str, str], where: str) -> None:
    leaked = [key for key in (*luna_appearance.MANAGED, luna_appearance.BASE_KEY) if key in env]
    assert not leaked, f"{where}: appearance variables leaked: {leaked}"


def recorded_login(runtime: Path, env: dict[str, str], recipe: str) -> dict:
    record = runtime / "exec.json"
    driver = r"""
import json, os, sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from ricebowl.de import recipes, session, staging
if sys.argv[3] != "classic":
    recipes.change_selection(sys.argv[3], expected_active="classic",
                             expected_semantic_sha256=staging._hash(sys.argv[3]))
def record(program, argv, env):
    Path(sys.argv[2]).write_text(json.dumps({"program": program, "argv": argv, "env": env}))
    raise SystemExit(0)
session.start(nested=False, environment=dict(os.environ), execute=record)
"""
    subprocess.run([sys.executable, "-c", driver, str(ROOT), str(record), recipe], env=env,
                   check=True, timeout=30)
    return json.loads(record.read_text())


def login_phase(base: Path, home: Path, config: Path, recipe: str) -> dict:
    runtime = chrome.fresh_runtime(base, f"login-{recipe}")
    env = session_env(runtime, home, config)
    launch = recorded_login(runtime, env, recipe)
    session_dir = Path(launch["argv"][launch["argv"].index("--config-dir") + 1])
    argv = launch["argv"][:launch["argv"].index("--startup")] + ["--startup", "true"]
    compositor = chrome.Compositor(runtime, f"login-{recipe}")
    try:
        process = compositor.spawn(argv, launch["env"])
        compositor.wait_socket(process, runtime / "wayland-0")
        client = {**launch["env"], "WAYLAND_DISPLAY": "wayland-0"}
        compositor_env = environ(process.pid)
        seen = gtk(client)
        inside, outside = fc_match(launch["env"]), fc_match(env)
        result = {"gtk": seen, "fc_match_inside": inside, "fc_match_outside": outside,
                  "labwc_cursor": compositor_env.get("XCURSOR_THEME")}
        if recipe == "classic":
            assert_clean(launch["env"], "classic login exec")
            assert_clean(compositor_env, "classic labwc")
            assert_user(seen, "classic login client")
            assert "wine" not in inside, inside
        else:
            assert compositor_env.get("XCURSOR_THEME") == "RiceBowl-Luna-Cursors", compositor_env
            for key in ("FONTCONFIG_FILE", "DCONF_PROFILE"):
                assert Path(compositor_env[key]).is_relative_to(session_dir), compositor_env[key]
            assert_luna(seen, "Luna login client")
            assert inside == "/usr/share/wine/fonts/tahoma.ttf", inside
            if luna_appearance.detect().qt:
                assert compositor_env.get("QT_QPA_PLATFORMTHEME") == "gtk3", compositor_env
        assert "wine" not in outside, f"Tahoma leaked outside the session: {outside}"
        return result
    finally:
        compositor.close()
        shutil.rmtree(session_dir, ignore_errors=True)
        assert not session_dir.exists()


def panel_pid(runtime: Path, exclude: set[int]) -> int:
    marker = f"XDG_RUNTIME_DIR={runtime}".encode()
    for _ in range(60):
        for entry in Path("/proc").iterdir():
            if not entry.name.isdigit() or int(entry.name) in exclude:
                continue
            try:
                if entry.stat().st_uid != os.getuid():
                    continue
                if marker not in (entry / "environ").read_bytes().split(b"\0"):
                    continue
                command = (entry / "cmdline").read_bytes().split(b"\0")[0]
            except OSError:
                continue
            if command.endswith(b"riceplate-native"):
                return int(entry.name)
        time.sleep(0.25)
    raise AssertionError("running riceplate-native not found")


def live_phase(base: Path, home: Path, config: Path) -> dict:
    runtime = chrome.fresh_runtime(base, "live")
    env = session_env(runtime, home, config)
    compositor = chrome.Compositor(runtime, "live")
    results = {}
    try:
        process = compositor.spawn([sys.executable, str(ROOT / "launcher.py"), "de", "start",
                                    "--nested", "--panel", "native"], env)
        compositor.wait_socket(process, runtime / "wayland-0")
        client = {**env, "WAYLAND_DISPLAY": "wayland-0"}
        socket = runtime / "ricebowl-live-wayland-0.sock"
        for _ in range(80):
            if socket.is_socket():
                break
            time.sleep(0.25)
        assert socket.is_socket(), "live supervisor socket missing"
        first = panel_pid(runtime, set())
        assert_clean(environ(first), "classic RicePlate")
        digest_cmd = subprocess.run(
            [sys.executable, "-c", "import sys; sys.path.insert(0, sys.argv[1]);"
             "from ricebowl.de.staging import _hash; print(_hash('xp-luna-columns'))", str(ROOT)],
            env=env, check=True, capture_output=True, text=True, timeout=20).stdout.strip()
        applied = subprocess.run(
            [sys.executable, str(ROOT / "launcher.py"), "de", "creator-live-apply",
             "--recipe", "xp-luna-columns", "--expect-sha256", digest_cmd,
             "--expect-active", "classic", "--json"],
            env=client, capture_output=True, text=True, timeout=40)
        assert applied.returncode == 0, applied.stdout + applied.stderr
        luna_pid = panel_pid(runtime, {first})
        luna_env = environ(luna_pid)
        assert luna_env.get("XCURSOR_THEME") == "RiceBowl-Luna-Cursors", luna_env
        seen = gtk({**luna_env, "WAYLAND_DISPLAY": "wayland-0"})
        assert_luna(seen, "app launched from the Luna RicePlate")
        results["luna"] = seen
        restored = subprocess.run(
            [sys.executable, str(ROOT / "launcher.py"), "de", "creator-live-restore",
             "--expect-active", "xp-luna-columns", "--json"],
            env=client, capture_output=True, text=True, timeout=40)
        assert restored.returncode == 0, restored.stdout + restored.stderr
        classic_pid = panel_pid(runtime, {first, luna_pid})
        classic_env = environ(classic_pid)
        assert_clean(classic_env, "RicePlate after switching away from Luna")
        seen = gtk({**classic_env, "WAYLAND_DISPLAY": "wayland-0"})
        assert_user(seen, "app launched after switching away from Luna")
        results["restored"] = seen
        return results
    finally:
        compositor.close()


def main() -> int:
    base, artifacts = Path(sys.argv[1]), Path(sys.argv[2])
    artifacts.mkdir(parents=True, exist_ok=True)
    base.mkdir(mode=0o700, exist_ok=True)
    require_host()
    labwc = shutil.which("labwc")
    assert labwc, "labwc missing"
    version = subprocess.run([labwc, "--version"], capture_output=True, text=True,
                             check=True).stdout.strip()
    log(f"using {labwc} ({version})")
    home, config = fake_user(base)
    before = digest(home, config)
    summary: dict[str, object] = {"labwc": version}
    phases = (("login-luna", lambda: login_phase(base, home, config, "xp-luna-columns")),
              ("login-classic", lambda: login_phase(base, home, config, "classic")),
              ("live", lambda: live_phase(base, home, config)))
    for name, phase in phases:
        if name == "login-classic":
            # The Luna phase saved a Luna selection; go back to classic.
            subprocess.run([sys.executable, "-c",
                            "import sys; sys.path.insert(0, sys.argv[1]);"
                            "from ricebowl.de import recipes, staging;"
                            "recipes.change_selection('classic', expected_active='xp-luna-columns',"
                            "expected_semantic_sha256=staging._hash('classic'))", str(ROOT)],
                           env=session_env(base, home, config), check=True, timeout=30)
        try:
            summary[name] = phase()
        except BaseException:
            for log_file in sorted(base.glob(f"{name.split('-')[0]}*/*.log")):
                sys.stderr.write(log_file.read_text(errors="replace")[-6000:])
            raise
        log(f"{name}: {json.dumps(summary[name], sort_keys=True)}")
    after = digest(home, config)
    assert after == before, f"user files changed: {set(before.items()) ^ set(after.items())}"
    summary["user_files_unchanged"] = len(before)
    (artifacts / "xp-luna-appearance-probes.json").write_text(
        json.dumps(summary, indent=1, sort_keys=True) + "\n")
    log(f"PASS: session-only Luna GTK/icon/font/cursor, Tahoma inside only, live switch "
        f"restores; {len(before)} user files byte-identical with {version}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
