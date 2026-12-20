#!/usr/bin/env python3
"""CI only: XP Luna notification balloons and lock screen are real (LX7).

* ``balloon`` ``de start --nested --panel native`` on a brand-new private bus
  (the session then owns its Mako) for XP Luna and for classic. A real
  ``notify-send`` must paint a pale-yellow (#ffffe1) balloon with a dark
  border and black text in the bottom-right corner, above the taskbar; the
  running Mako must use the private config ``render_session`` produced.
  Classic must show no Luna balloon and keep the shipped Mako config.
* ``welcome`` (LX7 lock scene) real swaylock at 1366x768 with a ~/.face avatar and at
  2560x1440 with the generated placeholder: the capture must show the per-output
  scene PNG named in swaylock's own argv (account display name, avatar under the
  indicator ring, state line), and a wrong password typed through a virtual
  keyboard must turn the ring red and keep the session locked.
* ``lock``    a headless labwc running the session's private Luna config;
  ``lock.lock_screen`` and ``settings_backend.power_action("lock")`` (two
  separate compositors) each run the shared argv builder's real swaylock
  through ext-session-lock; grim must see the Luna blue lock with the
  indicator ring. A classic session config must keep swaylock's default.

Uses whatever ``labwc`` is first on PATH (prefix /opt/labwc-sg5 for 0.7.2).
Usage: smoke_luna_balloons_lock.py RUNTIME ARTIFACT_DIR
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import time
from collections import Counter
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import smoke_luna_window_chrome as chrome  # noqa: E402

from ricebowl.de import notification_prefs, recipes, session  # noqa: E402

BALLOON = (0xff, 0xff, 0xe1)
LUNA_LOCK = (0x5a, 0x7e, 0xdc)
LOCK_LINE = (0x1c, 0x3f, 0x94)
WRONG_INSIDE = (0xc4, 0x40, 0x2b)
AVATAR = (0xd6, 0x42, 0x1e)
WHITE = (255, 255, 255)


def log(message: str) -> None:
    print(f"[luna-balloons-lock] {message}", flush=True)


def pixels(image: Image.Image) -> list[tuple[int, int, int]]:
    getter = getattr(image, "get_flattened_data", None) or image.getdata
    return list(getter())


def mako_owner(env: dict[str, str]) -> tuple[int, list[str]] | None:
    result = subprocess.run(["busctl", "--user", "status", "org.freedesktop.Notifications"],
                            env=env, capture_output=True, text=True, timeout=5, check=False)
    match = re.search(r"(?m)^\s*PID=(\d+)\s*$", result.stdout)
    if result.returncode or not match:
        return None
    pid = int(match.group(1))
    argv = Path(f"/proc/{pid}/cmdline").read_bytes().rstrip(b"\0").split(b"\0")
    return pid, [os.fsdecode(item) for item in argv]


def balloon(base: Path, artifacts: Path, token: str) -> dict:
    runtime = chrome.fresh_runtime(base, f"balloon-{token}")
    env = chrome.session_env(runtime)
    env["RICEBOWL_DE_PRIVATE_BUS"] = "1"
    compositor = chrome.Compositor(runtime, f"balloon-{token}")
    try:
        process = compositor.spawn([sys.executable, str(ROOT / "launcher.py"), "de", "start",
                                    "--nested", "--recipe", token, "--panel", "native"], env)
        compositor.wait_socket(process, runtime / "wayland-0")
        client = {**env, "WAYLAND_DISPLAY": "wayland-0"}
        chrome.prepare_output(client)
        owner = None
        for _ in range(60):
            owner = mako_owner(client)
            if owner is not None:
                break
            time.sleep(0.25)
        assert owner is not None, "the session's Mako never owned the private bus"
        pid, argv = owner
        assert Path(argv[0]).name == "mako" and argv[1] == "--config", argv
        config = Path(argv[2])
        if token == "xp-luna-columns":
            assert config.parent.name.startswith("ricebowl-pop-"), config
            assert config.parent.parent == runtime, config
            assert config.read_text() == notification_prefs.render_session(None, luna=True)
        else:
            assert config == session.resources() / "mako.conf", config
        time.sleep(2.0)  # let the native taskbar map before measuring the work area
        subprocess.run(["notify-send", "--app-name=RiceBowl LX7", "--expire-time=30000",
                        "Luna balloon title", "Balloon body text for the XP look"],
                       env=client, check=True, timeout=10)
        time.sleep(1.5)
        shot = artifacts / f"lx7-balloon-{token}.png"
        chrome.capture(client, shot)
        image = Image.open(shot).convert("RGB")
        width, height = image.size
        data = pixels(image)
        yellow = [(index % width, index // width) for index, pixel in enumerate(data)
                  if pixel == BALLOON]
        result = {"recipe": token, "mako_pid": pid, "mako_config": str(config),
                  "balloon_px": len(yellow), "size": [width, height]}
        if token != "xp-luna-columns":
            assert len(yellow) < 50, f"classic shows a Luna balloon ({len(yellow)} px)"
            return result
        assert len(yellow) > 8000, f"no Luna balloon painted ({len(yellow)} px)"
        left = min(x for x, _ in yellow)
        right = max(x for x, _ in yellow)
        top = min(y for _, y in yellow)
        bottom = max(y for _, y in yellow)
        result["balloon_box"] = [left, top, right, bottom]
        assert right >= width - 40 and left > width // 2, f"balloon not at the right: {result}"
        assert top > height // 2, f"balloon not at the bottom: {result}"
        # The native Luna taskbar is an exclusive layer surface along the
        # bottom edge; the balloon must sit above it, not under it.
        assert bottom < height - 24, f"balloon overlaps the taskbar: {result}"
        middle_x = (left + right) // 2
        border = [image.getpixel((middle_x, y)) for y in (top - 1, bottom + 1)]
        assert all(max(pixel) < 80 for pixel in border), f"no dark border: {border}"
        text = sum(1 for x in range(left, right + 1) for y in range(top, bottom + 1)
                   if max(image.getpixel((x, y))) < 90)
        result["text_px"] = text
        assert text > 150, f"no black balloon text: {result}"
        return result
    finally:
        compositor.close()


def lock(base: Path, artifacts: Path, name: str, recipe: object | None, caller: str) -> dict:
    runtime = chrome.fresh_runtime(base, f"lock-{name}")
    env = chrome.session_env(runtime)
    config = session._custom_labwc_config(recipe, str(runtime))
    env.update({"RICEBOWL_DE_SESSION_CONFIG": str(config), "RICEBOWL_DE_NESTED": "0",
                "RICEBOWL_DE_SHELL_CHILD": "1"})
    compositor = chrome.Compositor(runtime, f"lock-{name}")
    try:
        process = compositor.spawn([shutil.which("labwc"), "--config-dir", str(config)], env)
        compositor.wait_socket(process, runtime / "wayland-0")
        client = {**env, "WAYLAND_DISPLAY": "wayland-0"}
        chrome.prepare_output(client)
        code = ("from ricebowl.de import lock; print(lock.lock_screen())" if caller == "lock.py"
                else "from ricebowl.de import settings_backend as b; b.power_action('lock')")
        locked = subprocess.run([sys.executable, "-c", code], env=client, cwd=ROOT,
                                capture_output=True, text=True, timeout=30, check=False)
        assert locked.returncode == 0, f"{caller} did not lock: {locked.stderr[-800:]}"
        time.sleep(0.8)
        shot = artifacts / f"lx7-lock-{name}.png"
        chrome.capture(client, shot)
        image = Image.open(shot).convert("RGB")
        counts = Counter(pixels(image))
        total = image.width * image.height
        # The Luna backdrop is a glow gradient since the XP-welcome card (milestone 3): count
        # pixels inside its blue band instead of one exact colour.
        luna_px = sum(n for (r, g, b), n in counts.items()
                      if 0x50 <= r <= 0x7c and 0x74 <= g <= 0xa4 and 0xd0 <= b <= 0xf0)
        result = {"caller": caller, "luna_px": luna_px,
                  "line_px": counts[LOCK_LINE], "white_px": counts[WHITE], "total": total}
        if recipe is None:
            assert luna_px == 0, f"classic got the Luna lock: {result}"
            assert counts[WHITE] > total // 2, f"default white lock missing: {result}"
        else:
            assert luna_px > total // 2, f"Luna blue lock missing: {result}"
            assert counts[LOCK_LINE] > 150, f"indicator ring outline missing: {result}"
            assert counts[WHITE] > 400, f"white indicator ring missing: {result}"
        return result
    finally:
        compositor.close()


def swaylock_argv(runtime: Path) -> list[str]:
    """argv of the swaylock this smoke started (private runtime dir in its environ)."""
    best: list[str] = []
    for entry in Path("/proc").iterdir():
        if not entry.name.isdigit():
            continue
        try:
            if (entry / "comm").read_text().strip() != "swaylock":
                continue
            if f"XDG_RUNTIME_DIR={runtime}".encode() not in (entry / "environ").read_bytes():
                continue
            argv = [os.fsdecode(item) for item in
                    (entry / "cmdline").read_bytes().rstrip(b"\0").split(b"\0")]
        except OSError:
            continue
        if len(argv) > len(best):
            best = argv
    return best


def option(argv: list[str], name: str) -> str:
    return argv[argv.index(name) + 1]


def scene_png(argv: list[str]) -> Path:
    # swaylock splits "OUTPUT:PATH" in place, so /proc shows OUTPUT and PATH as two words.
    scene = [argv[index + 2] for index, value in enumerate(argv[:-2])
             if value == "--image" and not argv[index + 1].startswith("/")]
    assert scene, f"swaylock was not given a per-output scene image: {argv}"
    return Path(scene[0])


def welcome(base: Path, artifacts: Path, name: str, width: int, height: int,
            avatar: bool, typing: bool) -> dict:
    from ricebowl.de import lock_scene

    runtime = chrome.fresh_runtime(base, f"welcome-{name}")
    env = chrome.session_env(runtime)
    home = runtime / "home"
    home.mkdir(mode=0o700)
    if avatar:
        face = home / ".face"
        Image.new("RGB", (96, 96), AVATAR).save(face, "PNG")
        face.chmod(0o600)
    env["HOME"] = str(home)
    luna = recipes.parse((ROOT / "examples/wayland/xp-luna-columns.json").read_bytes())
    config = session._custom_labwc_config(luna, str(runtime))
    env.update({"RICEBOWL_DE_SESSION_CONFIG": str(config), "RICEBOWL_DE_NESTED": "0",
                "RICEBOWL_DE_SHELL_CHILD": "1"})
    compositor = chrome.Compositor(runtime, f"welcome-{name}")
    try:
        process = compositor.spawn([shutil.which("labwc"), "--config-dir", str(config)], env)
        compositor.wait_socket(process, runtime / "wayland-0")
        client = {**env, "WAYLAND_DISPLAY": "wayland-0"}
        chrome.prepare_output(client)
        output = chrome.wayland(client, "wlr-randr").stdout.decode().split()[0]
        chrome.wayland(client, "wlr-randr", "--output", output, "--custom-mode",
                       f"{width}x{height}@60Hz", "--scale", "1")
        time.sleep(0.5)
        started = time.monotonic()
        locked = subprocess.run(
            [sys.executable, "-c", "from ricebowl.de import lock; print(lock.lock_screen())"],
            env=client, cwd=ROOT, capture_output=True, text=True, timeout=30, check=False)
        took = time.monotonic() - started
        assert locked.returncode == 0, f"did not lock: {locked.stderr[-800:]}"
        time.sleep(1.0)
        argv = swaylock_argv(runtime)
        png = scene_png(argv)
        radius = int(option(argv, "--indicator-radius"))
        thickness = int(option(argv, "--indicator-thickness"))
        cx, cy = int(option(argv, "--indicator-x-position")), int(
            option(argv, "--indicator-y-position"))
        shot = artifacts / f"lock-welcome-{name}-idle.png"
        chrome.capture(client, shot)
        image = Image.open(shot).convert("RGB")
        assert image.size == (width, height), image.size
        expected = Image.open(png).convert("RGB")
        assert expected.size == (width, height), (expected.size, png)
        # swaylock shows exactly the scene it was given, except under its indicator.
        box = radius + thickness + 8
        total = count = 0
        for y in range(0, height, 3):
            for x in range(0, width, 3):
                if abs(x - cx) <= box and abs(y - cy) <= box:
                    continue
                total += sum(abs(a - b) for a, b in zip(image.getpixel((x, y)),
                                                        expected.getpixel((x, y))))
                count += 1
        mean_diff = total / (3 * count)
        assert mean_diff < 3.0, f"capture differs from the scene PNG (mean {mean_diff:.2f})"
        # The scene carries the real account name (same renderer, same account).
        account = lock_scene.display_name(env, "User")
        picture = lock_scene.decode_avatar((home / ".face").read_bytes()) if avatar else None
        redo = lock_scene.render(lock_scene.load_scene(), name=account, avatar=picture,
                                 logical=(width, height), factor=1, kind="split", radius=radius,
                                 thickness=thickness, center=(cx, cy))
        assert redo.tobytes() == expected.tobytes(), "scene PNG does not show the account name"
        centre = image.getpixel((cx, cy))
        if avatar:
            assert all(abs(a - b) <= 4 for a, b in zip(centre, AVATAR)), f"avatar: {centre}"
        else:
            assert not all(abs(a - b) <= 8 for a, b in zip(centre, AVATAR)), centre
        text_zone = image.crop((cx + radius + 10, cy - height // 18, cx + radius + width // 4,
                                cy + height // 10))
        bright = sum(1 for pixel in pixels(text_zone) if min(pixel) > 235)
        assert bright > 150, f"no account/state text right of the avatar ({bright})"
        result = {"name": name, "size": [width, height], "account": account,
                  "avatar": "face" if avatar else "generated", "mean_diff": round(mean_diff, 3),
                  "lock_seconds": round(took, 2), "ring": [cx, cy, radius, thickness],
                  "scene": png.name}
        if typing:
            subprocess.run(["wtype", "xx"], env=client, check=True, timeout=10)
            time.sleep(0.6)
            chrome.capture(client, artifacts / f"lock-welcome-{name}-typing.png")
            subprocess.run(["wtype", "-k", "Return"], env=client, check=True, timeout=10)
            wrong = 0
            for attempt in range(30):  # PAM's failure delay makes this take a few seconds
                time.sleep(0.5)
                probe = artifacts / f"lock-welcome-{name}-probe.png"
                chrome.capture(client, probe)
                wrong = Counter(pixels(Image.open(probe).convert("RGB")))[WRONG_INSIDE]
                if wrong > 3000:
                    probe.replace(artifacts / f"lock-welcome-{name}-wrong.png")
                    break
            (artifacts / f"lock-welcome-{name}-probe.png").unlink(missing_ok=True)
            assert wrong > 3000, "a wrong password never turned the ring red"
            assert swaylock_argv(runtime), "swaylock is gone after a WRONG password"
            result["wrong_password_ring_px"] = wrong
            time.sleep(4.0)  # the ring returns to idle; the session must stay locked
            after = artifacts / f"lock-welcome-{name}-after-wrong.png"
            chrome.capture(client, after)
            assert Counter(pixels(Image.open(after).convert("RGB")))[LOCK_LINE] > 150, \
                "the lock screen is no longer shown after a wrong password"
            assert swaylock_argv(runtime), "swaylock exited after a wrong password"
        return result
    finally:
        compositor.close()


def main() -> int:
    base, artifacts = Path(sys.argv[1]), Path(sys.argv[2])
    base.mkdir(mode=0o700, parents=True, exist_ok=True)
    artifacts.mkdir(parents=True, exist_ok=True)
    labwc = shutil.which("labwc")
    version = subprocess.run([labwc, "--version"], capture_output=True, text=True).stdout.strip()
    log(f"{labwc}: {version}")
    luna = recipes.parse((ROOT / "examples/wayland/xp-luna-columns.json").read_bytes())
    report = {"labwc": version, "balloons": [], "locks": []}
    for token in ("xp-luna-columns", "classic"):
        report["balloons"].append(balloon(base, artifacts, token))
        log(f"balloon {token}: {report['balloons'][-1]}")
    for name, recipe, caller in (("luna-lock-py", luna, "lock.py"),
                                 ("luna-settings", luna, "settings_backend"),
                                 ("classic", None, "lock.py")):
        report["locks"].append(lock(base, artifacts, name, recipe, caller))
        log(f"lock {name}: {report['locks'][-1]}")
    report["welcome"] = []
    for name, width, height, avatar, typing in (("1366x768-avatar", 1366, 768, True, True),
                                                ("2560x1440-generated", 2560, 1440, False, False)):
        report["welcome"].append(welcome(base, artifacts, name, width, height, avatar, typing))
        log(f"welcome {name}: {report['welcome'][-1]}")
    (artifacts / "lx7-balloons-lock.json").write_text(json.dumps(report, indent=2) + "\n")
    log(f"PASS on {version}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
