#!/usr/bin/env python3
"""CI only (P0-8): a killed swaylock is relaunched while the session is locked.

A headless labwc runs the session's private Luna config. ``lock.lock_screen``
locks through the real swaylock. The smoke then kills (SIGKILL) only the
swaylock *it started* (matched by this smoke's private XDG_RUNTIME_DIR) and
requires a new swaylock to map the Luna blue lock within 2 s, with the screen
never showing the desktop. Finally SIGUSR1 (swaylock's own unlock) must end
both swaylock and the guard without any relaunch: unlocking is never bypassed
or fought.

Usage: smoke_luna_locker.py RUNTIME ARTIFACT_DIR   (labwc and swaylock in PATH)
"""
from __future__ import annotations

import os
import shutil
import signal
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

from ricebowl.de import recipes, session  # noqa: E402


def log(message: str) -> None:
    print(f"[luna-locker] {message}", flush=True)


def pixels(image: Image.Image) -> list[tuple[int, int, int]]:
    getter = getattr(image, "get_flattened_data", None) or image.getdata
    return list(getter())


def mine(runtime: Path, name: str, marker: bytes = b"") -> list[int]:
    """Live (non-zombie) processes of this smoke only: private runtime dir in environ."""
    found = []
    for entry in Path("/proc").iterdir():
        if not entry.name.isdigit():
            continue
        try:
            if (entry / "comm").read_text().strip() != name:
                continue
            stat = (entry / "stat").read_text().rsplit(")", 1)[1].split()
            if stat[0] == "Z":
                continue
            if f"XDG_RUNTIME_DIR={runtime}".encode() not in (entry / "environ").read_bytes():
                continue
            if marker and marker not in (entry / "cmdline").read_bytes():
                continue
        except OSError:
            continue
        found.append(int(entry.name))
    return found


def ppid(pid: int) -> int:
    return int(Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[1])


def lockers(runtime: Path, guard: int) -> list[int]:
    """The swaylock daemon(s) adopted by the guard (swaylock also forks a PAM helper)."""
    return [pid for pid in mine(runtime, "swaylock") if ppid(pid) == guard]


def daemon_of(pids: list[int]) -> int:
    """The swaylock holding the Wayland connection (the PAM helper has fewer fds)."""
    return max(pids, key=lambda pid: len(os.listdir(f"/proc/{pid}/fd")))


def locked(client: dict[str, str], path: Path) -> int:
    chrome.capture(client, path)
    image = Image.open(path).convert("RGB")
    # The Luna lock is a shaded blue field (welcome scene) between two navy bands:
    # count the field's blues rather than one exact colour.
    blue = sum(n for (r, g, b), n in Counter(pixels(image)).items()
               if 0x40 <= r <= 0x90 and 0x60 <= g <= 0xb0 and b >= 0xc0)
    return blue * 100 // (image.width * image.height)


def main() -> int:
    base, artifacts = Path(sys.argv[1]), Path(sys.argv[2])
    base.mkdir(mode=0o700, parents=True, exist_ok=True)
    artifacts.mkdir(parents=True, exist_ok=True)
    log(subprocess.run([shutil.which("labwc"), "--version"], capture_output=True,
                       text=True).stdout.strip())
    luna = recipes.parse((ROOT / "examples/wayland/xp-luna-columns.json").read_bytes())
    runtime = chrome.fresh_runtime(base, "locker")
    env = chrome.session_env(runtime)
    config = session._custom_labwc_config(luna, str(runtime))
    env.update({"RICEBOWL_DE_SESSION_CONFIG": str(config), "RICEBOWL_DE_NESTED": "0",
                "RICEBOWL_DE_SHELL_CHILD": "1"})
    compositor = chrome.Compositor(runtime, "locker")
    try:
        process = compositor.spawn([shutil.which("labwc"), "--config-dir", str(config)], env)
        compositor.wait_socket(process, runtime / "wayland-0")
        client = {**env, "WAYLAND_DISPLAY": "wayland-0"}
        chrome.prepare_output(client)
        done = subprocess.run(
            [sys.executable, "-c", "from ricebowl.de import lock; print(lock.lock_screen())"],
            env=client, cwd=ROOT, capture_output=True, text=True, timeout=30, check=False)
        assert done.returncode == 0, f"lock failed: {done.stderr[-600:]}"
        time.sleep(0.8)
        guards = mine(runtime, "python3", b"guard_main")
        assert len(guards) == 1, f"expected one lock guard, found {guards}"
        first = lockers(runtime, guards[0])
        assert len(first) == 2, f"expected swaylock daemon + PAM helper, found {first}"
        victim = daemon_of(first)
        percent = locked(client, artifacts / "p08-locked.png")
        assert percent > 50, f"not locked before the kill ({percent}%)"

        os.kill(victim, signal.SIGKILL)  # the swaylock daemon this smoke started
        started = time.monotonic()
        second: list[int] = []
        while time.monotonic() - started < 2.0 and len(second) < 2:
            second = [pid for pid in lockers(runtime, guards[0]) if pid not in first]
            time.sleep(0.05)
        elapsed = time.monotonic() - started
        assert second, "no new swaylock within 2 s of the kill"
        time.sleep(0.6)
        percent = locked(client, artifacts / "p08-relaunched.png")
        assert percent > 50, f"relaunched swaylock did not show the Luna lock ({percent}%)"
        log(f"relaunched swaylock {victim} -> {daemon_of(second)} in {elapsed:.2f}s, "
            f"lock {percent}%")

        os.kill(daemon_of(second), signal.SIGUSR1)  # swaylock's own unlock: exit 0
        deadline = time.monotonic() + 3.0
        while time.monotonic() < deadline and (mine(runtime, "swaylock")
                                               or mine(runtime, "python3", b"guard_main")):
            time.sleep(0.1)
        time.sleep(1.0)
        assert not mine(runtime, "swaylock"), "swaylock was relaunched after an unlock"
        assert not mine(runtime, "python3", b"guard_main"), "the guard outlived the unlock"
        percent = locked(client, artifacts / "p08-unlocked.png")
        assert percent < 5, f"screen still locked after unlock ({percent}%)"
        log("PASS")
        return 0
    finally:
        for name, marker in (("swaylock", b""), ("python3", b"guard_main")):
            for pid in mine(runtime, name, marker):
                try:
                    os.kill(pid, signal.SIGTERM)
                except OSError:
                    pass
        compositor.close()


if __name__ == "__main__":
    raise SystemExit(main())
