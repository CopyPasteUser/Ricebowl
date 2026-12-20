#!/usr/bin/env python3
"""CI only: real labwc must draw RiceBowl's private XP Luna window chrome.

Runs three headless labwc compositors in a throw-away XDG_RUNTIME_DIR /
XDG_CONFIG_HOME (never the login session, never ~/.config/labwc) and checks
grim captures of real foot windows (xdg-decoration, so labwc draws the frame):

* ``nested``  ``ricebowl de start --nested --recipe xp-luna-columns --panel native``
* ``login``   the full-login launcher (``session.start(nested=False)``) with a
              saved Luna selection, executed up to its labwc exec; that exact
              labwc argv/env then runs (the shell supervisor, idle lock and
              polkit agent of a real login are not started here)
* ``live``    ``de start --nested --panel native`` with classic, live switch to Luna through
              the supervisor socket, then live restore; the private rc.xml,
              menu.xml and themerc-override must be byte-identical afterwards

Pixel probes: the active title band is exactly LUNA_ACTIVE_TITLE and exactly
LUNA_TITLEBAR_HEIGHT px tall, an inactive window uses LUNA_INACTIVE_TITLE, and
the close button at the right end of the active title is red with a white X.
The nested phase also drives a virtual keyboard (wtype): the Alt+Tab switcher
must paint its ``osd.bg.color`` and Alt+Space must open the client menu.
Not probed: button hover images (needs pointer motion).
The labwc binary is whatever ``labwc`` is first on PATH (prefix /opt/labwc-sg5
for the 0.7.2 pin). Usage: smoke_luna_window_chrome.py RUNTIME ARTIFACT_DIR
"""
from __future__ import annotations

import json
import os
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from PIL import Image  # noqa: E402

from ricebowl.de import window_chrome  # noqa: E402

WIDTH, HEIGHT = 1024, 768
PANEL_GUARD = 90  # ignore the bottom panel area


def hex_rgb(value: str) -> tuple[int, int, int]:
    return tuple(int(value[i:i + 2], 16) for i in (1, 3, 5))


ACTIVE = hex_rgb(window_chrome.LUNA_ACTIVE_TITLE)
INACTIVE = hex_rgb(window_chrome.LUNA_INACTIVE_TITLE)
TITLE = window_chrome.LUNA_TITLEBAR_HEIGHT


def log(message: str) -> None:
    print(f"[luna-chrome] {message}", flush=True)


def vertical_runs(image: Image.Image, color: tuple[int, int, int]) -> list[tuple[int, int, int]]:
    """(length, x, y_start) of every maximal vertical run of exactly ``color``."""
    pixels = image.load()
    runs = []
    for x in range(0, image.width):
        y = 0
        limit = image.height - PANEL_GUARD
        while y < limit:
            if pixels[x, y] == color:
                start = y
                while y < limit and pixels[x, y] == color:
                    y += 1
                runs.append((y - start, x, start))
            else:
                y += 1
    return runs


def title_band(image: Image.Image, color: tuple[int, int, int]) -> dict | None:
    runs = [run for run in vertical_runs(image, color) if run[0] >= 12]
    if not runs:
        return None
    height = max(run[0] for run in runs)
    full = [run for run in runs if run[0] == height]
    top = min(run[2] for run in full)
    columns = sorted(run[1] for run in full if run[2] == top)
    return {"height": height, "top": top, "x0": columns[0], "x1": columns[-1],
            "columns": len(columns)}


def close_button(image: Image.Image, band: dict) -> dict:
    """Red/white pixels in the right-most 26 px button slot of the title.

    The last full-height title-colour column is the gap left of the close
    image (its slot's right edge belongs to the rounded corner buffer).
    """
    pixels = image.load()
    red = white = 0
    for y in range(band["top"], band["top"] + band["height"]):
        for x in range(band["x1"], min(image.width, band["x1"] + 27)):
            r, g, b = pixels[x, y][:3]
            if r > 170 and g < 150 and b < 130 and r > g + 50:
                red += 1
            elif min(r, g, b) > 225:
                white += 1
    return {"red": red, "white": white}


def probe(path: Path, *, luna: bool) -> dict:
    image = Image.open(path).convert("RGB")
    assert image.size == (WIDTH, HEIGHT), image.size
    active = title_band(image, ACTIVE)
    inactive = title_band(image, INACTIVE)
    result = {"active": active, "inactive": inactive}
    if not luna:
        assert active is None or active["columns"] < 50, f"Luna chrome leaked: {result}"
        return result
    assert active is not None, f"no active Luna title band in {path.name}"
    assert active["height"] == TITLE, f"active titlebar {active['height']} px != {TITLE}"
    assert active["columns"] > 150, f"active title band too narrow: {active}"
    assert inactive is not None, f"no inactive Luna title band in {path.name}"
    assert inactive["height"] == TITLE, f"inactive titlebar {inactive['height']} px != {TITLE}"
    assert inactive["columns"] > 150, f"inactive title band too narrow: {inactive}"
    close = close_button(image, active)
    result["close"] = close
    assert close["red"] >= 120, f"red close button missing: {close}"
    assert close["white"] >= 15, f"white close glyph missing: {close}"
    return result


class Compositor:
    def __init__(self, runtime: Path, name: str):
        self.runtime, self.name = runtime, name
        self.processes: list[subprocess.Popen] = []
        self.log = (runtime / f"{name}.log").open("wb")

    def spawn(self, argv: list[str], env: dict[str, str]) -> subprocess.Popen:
        process = subprocess.Popen(argv, env=env, stdin=subprocess.DEVNULL,
                                   stdout=self.log, stderr=subprocess.STDOUT)
        self.processes.append(process)
        return process

    def wait_socket(self, process: subprocess.Popen, socket: Path) -> None:
        for _ in range(120):
            if socket.is_socket():
                return
            if process.poll() is not None:
                break
            time.sleep(0.25)
        self.log.flush()
        sys.stderr.write((self.runtime / f"{self.name}.log").read_text(errors="replace")[-4000:])
        raise SystemExit(f"{self.name}: labwc did not create {socket.name}")

    def close(self) -> None:
        for process in reversed(self.processes):
            if process.poll() is None:
                process.terminate()
        for process in reversed(self.processes):
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
        sweep(self.runtime)
        self.log.close()


def sweep(runtime: Path) -> None:
    """Stop only leftovers this smoke started: same uid *and* our private runtime."""
    marker = f"XDG_RUNTIME_DIR={runtime}".encode()
    for entry in Path("/proc").iterdir():
        if not entry.name.isdigit() or int(entry.name) == os.getpid():
            continue
        try:
            if entry.stat().st_uid != os.getuid():
                continue
            if marker not in (entry / "environ").read_bytes().split(b"\0"):
                continue
            os.kill(int(entry.name), signal.SIGTERM)
        except (OSError, ValueError):
            continue


def wayland(env: dict[str, str], *argv: str, check: bool = True) -> subprocess.CompletedProcess:
    return subprocess.run(list(argv), env=env, check=check, timeout=20,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE)


def prepare_output(env: dict[str, str]) -> None:
    for _ in range(40):
        listing = wayland(env, "wlr-randr", check=False).stdout.decode()
        if listing.strip():
            break
        time.sleep(0.25)
    output = listing.split()[0]
    wayland(env, "wlr-randr", "--output", output, "--custom-mode", f"{WIDTH}x{HEIGHT}@60Hz",
            "--scale", "1")


def open_windows(compositor: Compositor, env: dict[str, str]) -> None:
    # Bigger window first; the smaller one is centred over it and focused,
    # leaving the first window's (inactive) titlebar visible above it.
    for app_id, size in (("lx1-inactive", "760x420"), ("lx1-active", "460x220")):
        compositor.spawn(["foot", "--app-id", app_id, "--title", f"RiceBowl {app_id}",
                          "--window-size-pixels", size, "-o", "csd.preferred=server",
                          "sh", "-c", "sleep 120"], env)
        time.sleep(1.2)
    time.sleep(1.0)


def capture(env: dict[str, str], path: Path) -> None:
    for _ in range(3):
        result = wayland(env, "grim", str(path), check=False)
        if result.returncode == 0:
            return
        time.sleep(0.5)
    raise SystemExit(f"grim failed for {path.name}: {result.stderr.decode(errors='replace')}")


def count_color(path: Path, color: tuple[int, int, int]) -> int:
    image = Image.open(path).convert("RGB")
    return sum(1 for pixel in image.getdata() if pixel == color)


def keyboard_probes(compositor: Compositor, env: dict[str, str], artifacts: Path) -> dict:
    """Alt+Tab OSD and Alt+Space client menu, driven by a virtual keyboard."""
    themed = dict(line.split(": ", 1) for line in window_chrome.luna_themerc().splitlines()
                  if line and not line.startswith("#"))
    osd_bg = hex_rgb(themed["osd.bg.color"])
    menu_bg = hex_rgb(themed["menu.items.bg.color"])
    # Hold Alt while the switcher is captured; wtype releases it afterwards.
    holder = compositor.spawn(["wtype", "-M", "alt", "-P", "Tab", "-p", "Tab",
                               "-s", "2500", "-m", "alt"], env)
    time.sleep(1.0)
    shot = artifacts / "xp-luna-alt-tab.png"
    capture(env, shot)
    holder.wait(timeout=10)
    osd = count_color(shot, osd_bg)
    assert osd > 4000, f"Alt+Tab OSD background {themed['osd.bg.color']} not drawn ({osd} px)"
    time.sleep(0.5)
    before = count_color(artifacts / "xp-luna-window-nested.png", menu_bg)
    wayland(env, "wtype", "-M", "alt", "-k", "space", "-m", "alt")
    time.sleep(0.8)
    shot = artifacts / "xp-luna-client-menu.png"
    capture(env, shot)
    wayland(env, "wtype", "-k", "Escape")
    menu = count_color(shot, menu_bg) - before
    # Six 9 pt items plus padding: well over 160 x 120 px of menu background.
    assert menu > 15000, f"Alt+Space client menu not drawn ({menu} new white px)"
    return {"alt_tab_osd_px": osd, "client_menu_px": menu}


def session_env(runtime: Path) -> dict[str, str]:
    env = {key: value for key, value in os.environ.items()
           if key not in ("WAYLAND_DISPLAY", "DISPLAY", "XDG_DATA_DIRS",
                          "RICEBOWL_DE_SESSION_CONFIG", "RICEBOWL_DE_RECIPE")}
    env.update({"XDG_RUNTIME_DIR": str(runtime), "XDG_CONFIG_HOME": str(runtime / "config"),
                "WLR_BACKENDS": "headless", "WLR_HEADLESS_OUTPUTS": "1",
                "WLR_RENDERER": "pixman", "XDG_SESSION_TYPE": "wayland"})
    return env


def fresh_runtime(base: Path, name: str) -> Path:
    runtime = base / name
    runtime.mkdir(mode=0o700)
    (runtime / "config").mkdir(mode=0o700)
    return runtime


def session_config(runtime: Path) -> Path:
    found = [path for path in runtime.iterdir() if path.name.startswith("ricebowl-labwc-")]
    assert len(found) == 1, found
    return found[0]


def config_files(config: Path) -> dict[str, bytes | None]:
    return {name: (config / name).read_bytes() if (config / name).exists() else None
            for name in ("rc.xml", "menu.xml", "themerc-override")}


def nested_start(base: Path, artifacts: Path, labwc: str) -> dict:
    runtime = fresh_runtime(base, "nested")
    env = session_env(runtime)
    compositor = Compositor(runtime, "nested")
    try:
        process = compositor.spawn([sys.executable, str(ROOT / "launcher.py"), "de", "start",
                                    "--nested", "--recipe", "xp-luna-columns",
                                    "--panel", "native"], env)
        compositor.wait_socket(process, runtime / "wayland-0")
        client = {**env, "WAYLAND_DISPLAY": "wayland-0"}
        prepare_output(client)
        config = session_config(runtime)
        assert (config / "share/themes/RiceBowl-Luna/openbox-3/close-active.png").is_file()
        open_windows(compositor, client)
        shot = artifacts / "xp-luna-window-nested.png"
        capture(client, shot)
        result = probe(shot, luna=True)
        result.update(keyboard_probes(compositor, client, artifacts))
        return result
    finally:
        compositor.close()


def login_start(base: Path, artifacts: Path, labwc: str) -> dict:
    runtime = fresh_runtime(base, "login")
    env = session_env(runtime)
    record = runtime / "exec.json"
    driver = r"""
import json, os, sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from ricebowl.de import recipes, session, staging
recipes.change_selection("xp-luna-columns", expected_active="classic",
                         expected_semantic_sha256=staging._hash("xp-luna-columns"))
def record(program, argv, env):
    Path(sys.argv[2]).write_text(json.dumps({"program": program, "argv": argv, "env": env}))
    raise SystemExit(0)
session.start(nested=False, environment=dict(os.environ), execute=record)
"""
    subprocess.run([sys.executable, "-c", driver, str(ROOT), str(record)], env=env, check=True,
                   timeout=30)
    launch = json.loads(record.read_text())
    assert Path(launch["program"]).resolve() == Path(labwc).resolve(), launch["program"]
    assert launch["env"]["RICEBOWL_DE_RECIPE"] == "xp-luna-columns"
    assert launch["env"]["RICEBOWL_DE_NESTED"] == "0"
    config = Path(launch["argv"][launch["argv"].index("--config-dir") + 1])
    assert launch["env"]["XDG_DATA_DIRS"].split(":")[0] == str(config / "share")
    argv = launch["argv"][:launch["argv"].index("--startup")] + ["--startup", "true"]
    compositor = Compositor(runtime, "login")
    try:
        process = compositor.spawn(argv, launch["env"])
        compositor.wait_socket(process, runtime / "wayland-0")
        client = {**launch["env"], "WAYLAND_DISPLAY": "wayland-0"}
        prepare_output(client)
        compositor.spawn(["swaybg", "--image", str(ROOT / "assets/wallpapers/luna-hills.jpg"),
                          "--mode", "fill"], client)
        open_windows(compositor, client)
        shot = artifacts / "xp-luna-window-login.png"
        capture(client, shot)
        return probe(shot, luna=True)
    finally:
        compositor.close()
        shutil.rmtree(config, ignore_errors=True)


def live_switch(base: Path, artifacts: Path, labwc: str) -> dict:
    runtime = fresh_runtime(base, "live")
    env = session_env(runtime)
    compositor = Compositor(runtime, "live")
    results = {}
    try:
        process = compositor.spawn([sys.executable, str(ROOT / "launcher.py"), "de", "start",
                                    "--nested", "--panel", "native"], env)
        compositor.wait_socket(process, runtime / "wayland-0")
        client = {**env, "WAYLAND_DISPLAY": "wayland-0"}
        prepare_output(client)
        socket = runtime / "ricebowl-live-wayland-0.sock"
        for _ in range(80):
            if socket.is_socket():
                break
            time.sleep(0.25)
        assert socket.is_socket(), "live supervisor socket missing"
        config = session_config(runtime)
        before_files = config_files(config)
        assert before_files["themerc-override"] is None
        open_windows(compositor, client)
        shot = artifacts / "xp-luna-window-default.png"
        capture(client, shot)
        results["classic"] = probe(shot, luna=False)
        # Hash with the session's private XDG_CONFIG_HOME, as Creator would.
        digest = subprocess.run(
            [sys.executable, "-c", "import sys; sys.path.insert(0, sys.argv[1]);"
             "from ricebowl.de.staging import _hash; print(_hash('xp-luna-columns'))", str(ROOT)],
            env=env, check=True, capture_output=True, text=True, timeout=20).stdout.strip()
        applied = subprocess.run(
            [sys.executable, str(ROOT / "launcher.py"), "de", "creator-live-apply",
             "--recipe", "xp-luna-columns", "--expect-sha256", digest,
             "--expect-active", "classic", "--json"],
            env=client, capture_output=True, text=True, timeout=40)
        assert applied.returncode == 0, applied.stdout + applied.stderr
        assert json.loads(applied.stdout)["active"] == "xp-luna-columns", applied.stdout
        time.sleep(1.5)
        shot = artifacts / "xp-luna-window-chrome.png"
        capture(client, shot)
        results["luna"] = probe(shot, luna=True)
        restored = subprocess.run(
            [sys.executable, str(ROOT / "launcher.py"), "de", "creator-live-restore",
             "--expect-active", "xp-luna-columns", "--json"],
            env=client, capture_output=True, text=True, timeout=40)
        assert restored.returncode == 0, restored.stdout + restored.stderr
        time.sleep(1.5)
        assert config_files(config) == before_files, "rollback did not restore config bytes"
        shot = artifacts / "xp-luna-window-restored.png"
        capture(client, shot)
        results["restored"] = probe(shot, luna=False)
        return results
    finally:
        compositor.close()


def main() -> int:
    base, artifacts = Path(sys.argv[1]), Path(sys.argv[2])
    artifacts.mkdir(parents=True, exist_ok=True)
    base.mkdir(mode=0o700, exist_ok=True)
    labwc = shutil.which("labwc")
    assert labwc, "labwc missing"
    version = subprocess.run([labwc, "--version"], capture_output=True, text=True,
                             check=True).stdout.strip()
    log(f"using {labwc} ({version})")
    summary = {"labwc": version}
    for name, phase in (("nested", nested_start), ("login", login_start),
                        ("live", live_switch)):
        try:
            summary[name] = phase(base, artifacts, labwc)
        except BaseException:
            log_file = base / name / f"{name}.log"
            if log_file.is_file():
                sys.stderr.write(log_file.read_text(errors="replace")[-6000:])
            raise
        log(f"{name}: {json.dumps(summary[name])}")
    (artifacts / "xp-luna-window-probes.json").write_text(json.dumps(summary, indent=1) + "\n")
    log(f"PASS: Luna chrome {TITLE} px, active/inactive/close probed for nested, "
        f"full-login and live-switch paths with {version}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
