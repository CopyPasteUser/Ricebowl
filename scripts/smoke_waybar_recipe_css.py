#!/usr/bin/env python3
"""CI only: the Waybar rescue panel really starts for every shipped recipe.

Waybar is the recovery panel when native RicePlate fails, so a style its GTK3
CSS parser rejects ("Expected a valid selector") leaves a real laptop without
any panel. This runs the host Waybar (Ubuntu 24.04: 0.9.24) in a headless
labwc with exactly the per-output config/CSS the session compiles
(``session._waybar_recipe_config``) for each bundled and example recipe; the
XP Luna rices also get their session-only app appearance (``GTK_THEME``,
private ``XDG_DATA_DIRS``), like the live-switch rescue bar. Each Waybar must
configure its bar, log no CSS error and still be running a second later.

A negative control feeds one recipe's CSS with a stray ``}`` (the pre-fix
defect) and requires Waybar to reject it, so this smoke can detect the bug
class at all. Uses whatever ``labwc`` is first on PATH (prefix /opt/labwc-sg5
for the 0.7.2 pin). Usage: smoke_waybar_recipe_css.py RUNTIME
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import smoke_luna_window_chrome as chrome  # noqa: E402

from ricebowl.de import luna_appearance, recipes, session, window_chrome  # noqa: E402

CSS_ERRORS = ("Expected a valid selector", "style.css:", "Error parsing", "Junk at end")


def log(message: str) -> None:
    print(f"[waybar-css] {message}", flush=True)


def shipped_recipes() -> list[tuple[str, recipes.PanelRecipe]]:
    found = [(name, recipes.load(name)) for name in sorted(recipes.BUILTINS)]
    for path in sorted((ROOT / "examples/wayland").glob("*.json")):
        found.append((path.stem, recipes.parse(path.read_bytes())))
    return found


SYSTEM_BUS = Path("/run/dbus/system_bus_socket")


def without_bluetooth_if_no_system_bus(config: str) -> tuple[str, bool]:
    """Waybar 0.9.24's bluetooth module aborts the bar when there is no system
    bus (true in this container, never on a real login). Only then drop it."""
    if SYSTEM_BUS.is_socket():
        return config, False
    bars = json.loads(config)
    dropped = False
    for bar in bars if isinstance(bars, list) else [bars]:
        for side in ("modules-left", "modules-center", "modules-right"):
            if "bluetooth" in bar.get(side, []):
                bar[side] = [name for name in bar[side] if name != "bluetooth"]
                dropped = True
    return (json.dumps(bars) if dropped else config), dropped


def run_waybar(compositor: chrome.Compositor, env: dict[str, str], directory: Path,
               config: str, style: str) -> tuple[bool, str]:
    """Return (still running after configuring, log text)."""
    directory.mkdir(mode=0o700)
    (directory / "config.jsonc").write_text(config, encoding="utf-8")
    (directory / "style.css").write_text(style, encoding="utf-8")
    out = directory / "waybar.log"
    with out.open("wb") as handle:
        process = subprocess.Popen(
            ["waybar", "--config", str(directory / "config.jsonc"),
             "--style", str(directory / "style.css")],
            env=env, stdin=subprocess.DEVNULL, stdout=handle, stderr=subprocess.STDOUT)
    try:
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline and process.poll() is None:
            if "Bar configured" in out.read_text(errors="replace"):
                break
            time.sleep(0.2)
        if process.poll() is None:
            time.sleep(1.0)
        alive = process.poll() is None
    finally:
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
    return alive, out.read_text(errors="replace")


def main() -> int:
    runtime = Path(sys.argv[1])
    runtime.mkdir(mode=0o700, parents=True, exist_ok=True)
    labwc = shutil.which("labwc")
    version = subprocess.run([labwc, "--version"], capture_output=True, text=True).stdout.strip()
    waybar_version = subprocess.run(["waybar", "--version"], capture_output=True,
                                    text=True).stdout.strip()
    log(f"{labwc}: {version}; {waybar_version}")
    shell = chrome.fresh_runtime(runtime, "waybar")
    env = chrome.session_env(shell)
    luna = recipes.parse((ROOT / "examples/wayland/xp-luna-columns.json").read_bytes())
    config_dir = session._custom_labwc_config(luna, str(shell))
    env["XDG_DATA_DIRS"] = window_chrome.session_data_dirs(config_dir, None)
    compositor = chrome.Compositor(shell, "waybar-labwc")
    failures: list[str] = []
    try:
        labwc_process = compositor.spawn([labwc, "--config-dir", str(config_dir)], env)
        compositor.wait_socket(labwc_process, shell / "wayland-0")
        env["WAYLAND_DISPLAY"] = "wayland-0"
        env["GDK_BACKEND"] = "wayland"
        chrome.prepare_output(env)
        luna_values = luna_appearance.prepare(config_dir, luna, env)
        assert luna_values.get("GTK_THEME") == luna_appearance.GTK_THEME, luna_values
        checked = 0
        for name, recipe in shipped_recipes():
            values = luna_values if window_chrome.uses_luna_theme(recipe) else {}
            child = luna_appearance.environment(env, values)
            config, style = session._waybar_recipe_config(recipe, child, shutil.which)
            config, dropped = without_bluetooth_if_no_system_bus(config)
            if dropped:
                log(f"{name}: no system D-Bus here; Waybar's bluetooth module aborts "
                    "without one, so it is left out of this CSS check (CSS unchanged)")
            alive, text = run_waybar(compositor, child, shell / f"bar-{name}", config, style)
            errors = [line for line in text.splitlines()
                      if any(marker in line for marker in CSS_ERRORS)]
            if not alive or errors or "Bar configured" not in text:
                failures.append(f"{name}: alive={alive} errors={errors}\n{text[-1500:]}")
            else:
                log(f"{name}: Waybar configured and running"
                    f"{' (Luna appearance)' if values else ''}")
            checked += 1
        # Negative control: the pre-fix stray brace must be rejected.
        config, style = session._waybar_recipe_config(luna, env, shutil.which)
        broken = style + "#custom-rice-launcher { font-weight: bold; }}\n"
        alive, text = run_waybar(compositor, env, shell / "bar-negative", config, broken)
        if alive or "Expected a valid selector" not in text:
            failures.append(f"negative control: Waybar accepted a stray brace (alive={alive})")
        else:
            log("negative control: stray '}' rejected by Waybar as expected")
    finally:
        compositor.close()
    if failures:
        for failure in failures:
            print(failure, file=sys.stderr)
        return 1
    log(f"PASS: {checked} recipes start a real Waybar rescue panel under {version}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
