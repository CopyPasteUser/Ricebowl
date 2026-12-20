#!/usr/bin/env python3
"""Capture M2-4 Meridian window chrome with real GTK3 (Thunar), GTK4 (gnome-text-editor)
and Qt5 (featherpad) clients in a disposable headless labwc session.

Uses the real session labwc config generator (`_custom_labwc_config`) and private
Meridian appearance (`meridian_appearance.prepare`). Never touches ~/.config or
the owner's running session.

Usage: python3 scripts/capture_meridian_chrome.py [OUTPUT_DIR]
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from ricebowl.de import meridian_appearance, recipes, session, window_chrome  # noqa: E402


def _wait_socket(path: Path, process: subprocess.Popen, timeout: float = 10.0) -> None:
    deadline = time.monotonic() + timeout
    while not path.is_socket():
        if process.poll() is not None or time.monotonic() >= deadline:
            raise RuntimeError(f"labwc socket did not appear at {path}")
        time.sleep(0.1)


def _output_name(env: dict[str, str], timeout: float = 6.0) -> str:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        res = subprocess.run(["wlr-randr"], env=env, capture_output=True, text=True, timeout=5)
        if res.returncode == 0 and res.stdout.strip():
            return res.stdout.splitlines()[0].split()[0]
        time.sleep(0.15)
    raise RuntimeError("wlr-randr reported no outputs")


def _stop(procs: list[subprocess.Popen]) -> None:
    for p in reversed(procs):
        if p.poll() is None:
            p.terminate()
    for p in reversed(procs):
        try:
            p.wait(timeout=3)
        except subprocess.TimeoutExpired:
            p.kill()
            p.wait(timeout=2)


def capture_clients(out_dir: Path, native_bin: Path, *, dark: bool = False) -> None:
    for tool in ("labwc", "wlr-randr", "grim", "swaybg", "dbus-run-session",
                 "thunar", "gnome-text-editor", "featherpad"):
        if not shutil.which(tool):
            raise RuntimeError(f"Missing required tool: {tool}")

    out_dir.mkdir(parents=True, exist_ok=True)
    recipe = recipes.load("meridian")
    suffix = "dark" if dark else "light"

    with tempfile.TemporaryDirectory(prefix="ricebowl-meridian-chrome-") as tmp:
        base = Path(tmp)
        home = base / "home"
        cfg_home = base / "config"
        runtime = base / "runtime"
        for d in (home, cfg_home, cfg_home / "ricebowl", runtime):
            d.mkdir(parents=True, mode=0o700)

        # Write owner-private mode override inside the disposable temp XDG_CONFIG_HOME.
        mode_file = cfg_home / "ricebowl/meridian-appearance.json"
        mode_file.write_text(f'{{"version":1,"mode":"{suffix}"}}\n', encoding="utf-8")
        os.chmod(mode_file, 0o600)

        old_xdg = os.environ.get("XDG_CONFIG_HOME")
        os.environ["XDG_CONFIG_HOME"] = str(cfg_home)
        try:
            labwc_dir = session._custom_labwc_config(recipe, str(runtime), nested=True)
        finally:
            if old_xdg is None:
                os.environ.pop("XDG_CONFIG_HOME", None)
            else:
                os.environ["XDG_CONFIG_HOME"] = old_xdg

        env = {
            "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
            "HOME": str(home),
            "XDG_CONFIG_HOME": str(cfg_home),
            "XDG_RUNTIME_DIR": str(runtime),
            "XDG_DATA_DIRS": window_chrome.session_data_dirs(
                labwc_dir, "/usr/local/share:/usr/share"
            ),
            "LANG": "C.UTF-8",
            "WLR_BACKENDS": "headless",
            "WLR_HEADLESS_OUTPUTS": "1",
            "WLR_RENDERER": "pixman",
            "LABWC_UPDATE_ACTIVATION_ENV": "0",
            "RICEBOWL_DE_NESTED": "1",
            "GIO_USE_VFS": "local",
            "QT_QPA_PLATFORM": "wayland",
        }
        overrides = meridian_appearance.prepare(labwc_dir, recipe, env, dark=dark)
        env = meridian_appearance.environment(env, overrides)

        # Start a private session D-Bus so GTK4/dconf/Thunar work cleanly.
        dbus_proc = subprocess.Popen(
            ["dbus-daemon", "--session", "--nofork", "--print-address=1",
             f"--address=unix:path={runtime}/bus"],
            env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        )
        procs: list[subprocess.Popen] = [dbus_proc]
        try:
            assert dbus_proc.stdout is not None
            bus_addr = dbus_proc.stdout.readline().decode().strip()
            env["DBUS_SESSION_BUS_ADDRESS"] = bus_addr

            labwc_proc = subprocess.Popen(
                ["labwc", "--config-dir", str(labwc_dir), "--startup", "true"],
                env=env, stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
            procs.append(labwc_proc)
            _wait_socket(runtime / "wayland-0", labwc_proc)
            env["WAYLAND_DISPLAY"] = "wayland-0"

            out_name = _output_name(env)
            subprocess.run(
                ["wlr-randr", "--output", out_name, "--custom-mode", "1280x800@60Hz", "--scale", "1"],
                env=env, check=True, timeout=8,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )

            wp = recipes.wallpaper_path(recipe, scheme=suffix)
            procs.append(subprocess.Popen(
                ["swaybg", "--image", str(wp), "--mode", "fill"],
                env=env, stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            ))
            procs.append(subprocess.Popen(
                [str(native_bin), "--recipe", "meridian"],
                env=env, stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            ))
            time.sleep(1.0)

            clients = (
                ("gtk3-thunar", ["thunar", str(home)], {}),
                ("gtk4-text-editor", ["gnome-text-editor"], {"GSK_RENDERER": "cairo"}),
                ("qt5-featherpad", ["featherpad", "--standalone"], {}),
            )
            for tag, argv, extra in clients:
                log_path = base / f"{tag}-{suffix}.log"
                with log_path.open("wb") as log_file:
                    client = subprocess.Popen(
                        argv, env={**env, **extra}, stdin=subprocess.DEVNULL,
                        stdout=log_file, stderr=subprocess.STDOUT,
                    )
                time.sleep(3.5 if tag.startswith("gtk4") else 2.2)
                if client.poll() is not None:
                    detail = log_path.read_text(errors="replace").strip()
                    raise RuntimeError(
                        f"Client {tag} exited early ({client.returncode}): {detail}"
                    )
                dest = out_dir / f"meridian-chrome-{tag}-{suffix}.png"
                subprocess.run(["grim", str(dest)], env=env, check=True, timeout=10)
                print(f"CAPTURED: {dest}", flush=True)
                client.terminate()
                try:
                    client.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    client.kill()
                    client.wait(timeout=2)
                time.sleep(0.4)
        finally:
            _stop(procs)


def main() -> int:
    out_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "docs/evidence/meridian-2026-12-08"
    native_bin = Path(os.environ.get(
        "RICEBOWL_NATIVE_BIN",
        str(ROOT / "components/riceplate-wayland/target/release/riceplate-native"),
    ))
    if not native_bin.is_file():
        print(f"Missing native binary: {native_bin}", file=sys.stderr)
        return 1
    capture_clients(out_dir, native_bin, dark=False)
    capture_clients(out_dir, native_bin, dark=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
