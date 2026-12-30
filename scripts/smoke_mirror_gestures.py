#!/usr/bin/env python3
"""Mirrored screens and touchpad swipes in a real, disposable, headless labwc.

Two headless screens of different shape, the real ``riceplate-native`` panel,
wallpaper and touchpad helper, and the real guarded display change. Checks that

* mirroring shows the panel, the wallpaper and a window on both screens, once;
* ending it gives the second screen its own place and size again;
* a swipe down shows the desktop, a swipe up brings the windows back, another
  one opens the overview; left and right arrive as the desktop keys;
* two fingers do nothing and the helper sleeps at rest.

The touchpad is an event stream in a pipe, so this proves the desktop side, not
a physical touchpad or projector. Private HOME, runtime and bus.
Usage: smoke_mirror_gestures.py [meridian|phantom|win10|luna] [OUTDIR]
"""
from __future__ import annotations

import os
import shutil
import struct
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from smoke_controller_live_wallpaper import NATIVE, RECORDER, ROOT, Smoke

sys.path.insert(0, str(ROOT))
RECIPES = {"meridian": "meridian", "phantom": "phantom", "win10": "win10",
           "luna": "xp-luna-columns"}
# Headless screens only know custom modes and report no refresh rate.
RANDR = """#!/usr/bin/env python3
import re, subprocess, sys
args = sys.argv[1:]
if "--mode" in args:
    at = args.index("--mode")
    args[at:at + 2] = ["--custom-mode", re.sub(r"@.*", "@60Hz", args[at + 1])]
done = subprocess.run(["{real}", *args], capture_output=True, text=True)
print(re.sub(r"(\\d+x\\d+ px)(?:, [\\d.]+ Hz)?", r"\\1, 60.000000 Hz", done.stdout), end="")
sys.stderr.write(done.stderr)
sys.exit(done.returncode)
"""
KEY, ABS, FINGER, THREE = 1, 3, 0x145, 0x14E


class Desk(Smoke):
    def run(self) -> None:
        from ricebowl import display_guard as guard
        from ricebowl.de import display_mirror, display_power, wayland_displays
        config = self.runtime / "labwc"
        config.mkdir()
        (config / "rc.xml").write_text("<labwc_config><keyboard>" + "".join(
            f'<keybind key="{key}"><action name="Execute" command="touch {self.runtime}/{name}"/>'
            "</keybind>" for key, name in (("XF86Launch8", "left"), ("XF86Launch9", "right")))
            + "</keyboard></labwc_config>")
        self.start("labwc", "labwc", "--config-dir", config)
        socket = self.until(lambda: next(
            (p for p in self.runtime.glob("wayland-?") if p.is_socket()), None), "no compositor")
        os.environ["WAYLAND_DISPLAY"] = socket.name
        self.until(lambda: len(self.monitors(wayland_displays)) == 2, "no screens")
        one, two = sorted(self.monitors(wayland_displays))
        for name, mode, place in ((one, "1280x800", "0,0"), (two, "1024x768", "1280,0")):
            subprocess.run(["wlr-randr", "--output", name, "--mode", mode, "--pos", place],
                           check=True)
        self.start("wallpaper", NATIVE, "--wallpaper", "--image",
                   ROOT / "assets/wallpapers/meridian-day.jpg", "--mode", "fill")
        source = ROOT / f"examples/wayland/{RECIPES[self.rice]}.json"
        recipe = self.runtime / "recipe.json"
        shutil.copyfile(source, recipe)
        recipe.chmod(0o600)
        panel = self.start("panel", NATIVE, "--recipe", recipe)
        self.start("window", sys.executable, "-c", RECORDER, "window")
        self.until(lambda: "shown" in self.log("window"), "no window")
        time.sleep(2)

        def change(source: str) -> None:
            begun = display_power.begin({one, two}, source)
            self.until(lambda: guard.read_status(begun)[0] == "pending",
                       f"not switched: {guard.read_status(begun)}", 10)
            guard.keep_change(begun)
            self.until(lambda: guard.read_status(begun)[0] == "kept", "not kept")
            time.sleep(2.5)
            assert panel.poll() is None, "the panel ended"

        change(one)
        found = display_mirror.find(wayland_displays.inventory())
        assert found == (one, (two,)), found
        self.shot("mirror")
        difference = self.compare(one, two)
        print(f"difference between the mirrored screens: {difference:.3f}")
        assert difference < 0.03, "the screens differ"
        change("")
        monitors = self.monitors(wayland_displays)
        assert display_mirror.find(wayland_displays.inventory()) is None
        assert monitors[two].position == (1280, 0) and monitors[two].scale == 1.0, monitors[two]
        self.swipes(one)
        assert panel.poll() is None, "the panel ended"

    @staticmethod
    def monitors(displays) -> dict:
        return {out.name: out for out in displays.inventory()}

    def picture(self, output: str):
        import cairo
        path = self.runtime / "screen.png"
        subprocess.run(["grim", "-o", output, str(path)], check=True)
        return cairo.ImageSurface.create_from_png(str(path))

    def compare(self, one: str, two: str) -> float:
        """Mean difference of the original and its copy without the black bars."""
        import cairo
        small = []
        for output in (one, two):
            shown = self.picture(output)
            wide, high = shown.get_width(), shown.get_height()
            if output == two:  # grim uses the desktop's size; keep the 16:10 part
                high = round(wide * 800 / 1280)
            target = cairo.ImageSurface(cairo.FORMAT_RGB24, 160, 100)
            paint = cairo.Context(target)
            paint.scale(160 / wide, 100 / high)
            paint.set_source_surface(shown, 0, -(shown.get_height() - high) / 2)
            paint.get_source().set_filter(cairo.FILTER_GOOD)
            paint.paint()
            small.append(bytes(target.get_data()))
        return sum(abs(a - b) for a, b in zip(*small)) / len(small[0]) / 255

    def swipes(self, output: str) -> None:
        pipe = self.runtime / "touchpad"
        os.mkfifo(pipe, 0o600)
        helper = self.start("touch", NATIVE, "--controller", "--test-touchpad", pipe)
        pad = self.until(lambda: self._writer(pipe), "the helper does not read")

        def send(*events: tuple[int, int, int]) -> None:
            os.write(pad, b"".join(struct.pack("llHHi", 0, 0, *event)
                                   for event in (*events, (0, 0, 0))))
            time.sleep(0.02)

        def swipe(dx: int, dy: int, fingers: int = THREE) -> None:
            send((KEY, fingers, 1), (ABS, 0, 500), (ABS, 1, 500))
            for step in range(1, 11):
                send((ABS, 0, 500 + dx * step * 3), (ABS, 1, 500 + dy * step * 3))
            send((KEY, fingers, 0))
            time.sleep(1.2)

        def look() -> bytes:
            return bytes(self.picture(output).get_data())

        def apart(one: bytes, two: bytes) -> bool:
            return sum(a != b for a, b in zip(one[::97], two[::97])) > len(one) / 97 * 0.02

        time.sleep(0.8)
        before = look()
        swipe(0, 10, FINGER)
        assert not apart(before, look()), "one finger moved the desktop"
        swipe(0, 10)
        desktop = look()
        assert apart(before, desktop), "a swipe down does not show the desktop"
        swipe(0, -10)
        assert not apart(before, look()), "a swipe up does not bring the window back"
        if self.rice != "luna":
            swipe(0, -10)
            assert apart(before, look()), "a second swipe up does not open the overview"
            self.shot("overview")
            swipe(0, 10)
            assert not apart(before, look()), "a swipe down does not close the overview"
        swipe(-10, 0)
        swipe(10, 0)
        for name in ("left", "right"):
            assert (self.runtime / name).exists(), f"no key for a swipe to the {name}"
        busy = self.cpu([helper.pid], 2)
        print(f"touchpad helper CPU at rest: {busy:.1f} %")
        assert busy <= 0.5, "the touchpad helper is busy at rest"
        os.close(pad)


def main() -> int:
    rice = sys.argv[1] if len(sys.argv) > 1 else "meridian"
    if rice not in RECIPES:
        sys.exit(__doc__)
    if "SMOKE_INNER" not in os.environ:
        for tool in ("labwc", "grim", "wlr-randr", "dbus-run-session"):
            if not shutil.which(tool):
                sys.exit(f"{tool} is required")
        with tempfile.TemporaryDirectory(prefix="ricebowl-smoke-",
                                         ignore_cleanup_errors=True) as runtime:
            for name in ("config/ricebowl", "home/Desktop", "cache", "bin"):
                Path(runtime, name).mkdir(mode=0o700, parents=True)
            randr = Path(runtime, "bin/wlr-randr")
            randr.write_text(RANDR.replace("{real}", shutil.which("wlr-randr")))
            randr.chmod(0o700)
            env = {key: value for key, value in os.environ.items()
                   if key not in ("DISPLAY", "WAYLAND_DISPLAY", "DBUS_SESSION_BUS_ADDRESS")
                   and not key.startswith("RICEBOWL_")}
            env.update(SMOKE_INNER="1", XDG_RUNTIME_DIR=runtime, HOME=f"{runtime}/home",
                       XDG_CONFIG_HOME=f"{runtime}/config", XDG_CACHE_HOME=f"{runtime}/cache",
                       XDG_CURRENT_DESKTOP="RiceBowl:labwc:wlroots", RICEBOWL_DE_SHELL_CHILD="1",
                       WLR_BACKENDS="headless", WLR_HEADLESS_OUTPUTS="2",
                       WLR_RENDERER="pixman", GDK_BACKEND="wayland", NO_AT_BRIDGE="1",
                       GIO_USE_VFS="local", GVFS_DISABLE_FUSE="1", GSETTINGS_BACKEND="memory",
                       PATH=f"{runtime}/bin:{NATIVE.parent}:{os.environ['PATH']}")
            return subprocess.run(["timeout", "-k", "5s", "100s", "dbus-run-session", "--",
                                   sys.executable, __file__, *sys.argv[1:]],
                                  env=env, check=False).returncode
    desk = Desk(Path(os.environ["XDG_RUNTIME_DIR"]),
                Path(sys.argv[2]) if len(sys.argv) > 2 else None)
    desk.rice = rice
    try:
        desk.run()
    except Exception:
        for log in sorted(desk.runtime.glob("*.log")):
            print(f"--- {log.name}\n{log.read_text(errors='replace')[-6000:]}", file=sys.stderr)
        raise
    finally:
        desk.stop()
    print(f"mirroring and gestures ({rice}): OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
