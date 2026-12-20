"""P0-2 smoke driver: saved 2560x1440@1.5 is applied at full-login start.

Run by tests/test_p0_2_login_display_smoke.py inside a disposable headless
labwc (two outputs) with a temporary HOME. Prints ``PASS: ...`` lines and exits
1 on the first mismatch. Uses the real wlr-randr and the real session hook.
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(os.environ.get("P02_ROOT") or Path(__file__).resolve().parents[1])
sys.path.insert(0, str(ROOT))

os.environ.update({"RICEBOWL_DE_SHELL_CHILD": "1", "RICEBOWL_DE_NESTED": "0",
                   "XDG_CURRENT_DESKTOP": "RiceBowl:labwc:wlroots"})

from ricebowl.de import display_presets, session, wayland_displays  # noqa: E402

MODE = "2560x1440@60.000000Hz"
failures: list[str] = []


def check(label: str, ok: bool, detail: str = "") -> None:
    if ok:
        print(f"PASS: {label}")
    else:
        failures.append(f"{label}: {detail}")
        print(f"FAIL: {label}: {detail}")


def randr(*args: str) -> None:
    subprocess.run(["wlr-randr", *args], check=True, stdin=subprocess.DEVNULL, timeout=10)


def scales() -> dict[str, float]:
    return {o.name: o.scale for o in wayland_displays.inventory()}


def saved_for(names: list[str], scale: float) -> list[dict]:
    live = {o.name: o for o in wayland_displays.inventory()}
    return display_presets.from_outputs([
        wayland_displays.Output(n, MODE, live[n].modes, scale, live[n].position) for n in names])


def main() -> int:
    names = sorted(line.split()[0] for line in subprocess.run(
        ["wlr-randr"], capture_output=True, text=True, timeout=10).stdout.splitlines()
        if line.startswith("HEADLESS-"))
    for name in names:
        randr("--output", name, "--custom-mode", "2560x1440@60Hz")
    check("two outputs at 2560x1440 scale 1", len(names) == 2 and set(scales().values()) == {1.0},
          str(scales()))
    env = dict(os.environ)

    # A: exact match, both outputs saved at 1.5 -> applied before any panel, no prompt.
    display_presets.save(saved_for(names, 1.5), expected=[])
    guard_dir = Path(os.environ["XDG_RUNTIME_DIR"]) / "ricebowl-wayland-display-guard"
    check("exact match applied", session._apply_saved_displays(env) is True)
    check("2560x1440 at 1.5 on every output",
          scales() == {n: 1.5 for n in names}, str(scales()))
    check("no guarded trial or prompt was started",
          not guard_dir.exists() or not any(guard_dir.iterdir()))
    check("second run is a no-op that still reports in place",
          session._apply_saved_displays(env) is True)

    # B: changed hardware (saved layout lacks the second output) -> untouched.
    for name in names:
        randr("--output", name, "--scale", "1")
    display_presets.save(saved_for(names[:1], 1.5), expected=display_presets.load())
    check("mismatched layout not applied", session._apply_saved_displays(env) is False)
    check("mismatched outputs untouched", scales() == {n: 1.0 for n in names}, str(scales()))

    # C: nothing saved -> untouched.
    display_presets.save([], expected=display_presets.load())
    check("nothing saved is untouched", session._apply_saved_displays(env) is False
          and scales() == {n: 1.0 for n in names})
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
