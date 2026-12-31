#!/usr/bin/env python3
"""Super+arrows in a real, disposable, headless labwc: halves and corners.

The rice's own ``rc.xml`` and panel, two screens and one magenta window. Every step presses
Super+arrow with ``wtype`` and measures in a screenshot where the window went:

* up, left, down, right and up go through the top half and all four corners;
* an arrow the corner already has opens it to the half; the same half again takes the window
  to the next screen;
* all of it with Super held down for the whole walk, too.

``SMOKE_LATE=0.15`` makes the window answer late: labwc waits 100 ms for a new size and then
forgets the new place. Private HOME, runtime and bus. The keys come from ``wtype``, not from a physical keyboard.
Usage: smoke_corner_tiling.py [meridian|phantom|win10|luna] [OUTDIR]
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from smoke_controller_live_wallpaper import NATIVE, ROOT, Smoke

sys.path.insert(0, str(ROOT))
RECIPES = {"meridian": "meridian", "phantom": "phantom", "win10": "win10",
           "luna": "xp-luna-columns"}
WINDOW = """
import os, time
import gi
gi.require_version("Gtk", "3.0")
from gi.repository import Gtk, Gdk
css = Gtk.CssProvider()
css.load_from_data(b"window { background: #ff00ff; }")
Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), css, 900)
window = Gtk.Window(title="Tile")
window.set_default_size(300, 200)
late = float(os.environ.get("SMOKE_LATE", "0"))
window.connect("configure-event", lambda *_: time.sleep(late))
window.show_all()
Gtk.main()
"""
SIZES = {"left": ("left", "full"), "right": ("right", "full"), "top": ("full", "top"),
         "bottom": ("full", "bottom"), "full": ("full", "full")}


class Desk(Smoke):
    def run(self) -> None:
        from ricebowl.de import luna_hotkeys, recipes, window_chrome
        source = ROOT / f"examples/wayland/{RECIPES[self.rice]}.json"
        base = (ROOT / "ricebowl/de/resources/labwc/rc.xml").read_text(encoding="utf-8")
        text = luna_hotkeys.render(window_chrome.labwc_rc(base, recipes.parse(
            source.read_bytes())), self.rice == "luna")
        config = self.runtime / "labwc"
        config.mkdir()
        (config / "rc.xml").write_text(text, encoding="utf-8")
        self.start("labwc", "labwc", "--config-dir", config)
        socket = self.until(lambda: next(
            (p for p in self.runtime.glob("wayland-?") if p.is_socket()), None), "no compositor")
        os.environ["WAYLAND_DISPLAY"] = socket.name
        names = self.until(self.outputs, "no screens")
        for index, name in enumerate(names):
            subprocess.run(["wlr-randr", "--output", name, "--custom-mode", "1280x800@60Hz",
                            "--pos", f"{index * 1280},0"], check=True)
        self.start("wallpaper", NATIVE, "--wallpaper", "--image",
                   ROOT / "assets/wallpapers/meridian-day.jpg", "--mode", "fill")
        recipe = self.runtime / "recipe.json"
        shutil.copyfile(source, recipe)
        recipe.chmod(0o600)
        panel = self.start("panel", NATIVE, "--recipe", recipe)
        self.start("window", sys.executable, "-c", WINDOW)
        self.until(lambda: self.place(names) is not None, "no window")
        time.sleep(1.5)
        cobalt = self.rice == "win10"
        first = self.place(names)[0]
        top = "full" if cobalt else "top"  # Cobalt maximizes, as Windows does
        walk = [("Up", top), ("Left", "top-left"), ("Down", "bottom-left"),
                ("Right", "bottom-right"), ("Up", "top-right"), ("Right", "right"),
                ("Down", "bottom-right"), ("Down", "bottom"), ("Left", "bottom-left"),
                ("Left", "left"), ("Up", "top-left"), ("Up", top)]
        for number, (arrow, expected) in enumerate(walk):
            subprocess.run(["wtype", "-M", "logo", "-k", arrow, "-m", "logo"], check=True)
            self.expect(names, first, arrow, expected)
            if number in (1, 2):
                self.shot(expected)
        # The whole walk with Super held down, from the left half.
        if cobalt:
            subprocess.run(["wtype", "-M", "logo", "-k", "Down", "-m", "logo"], check=True)
            time.sleep(0.8)
        last = self.place(names)
        held = subprocess.Popen(["wtype", "-M", "logo", "-k", "Left", "-s", "3000", "-k", "Up",
                                 "-s", "3000", "-k", "Down", "-s", "3000", "-m", "logo"])
        # From the top half the first arrow already leads into a corner.
        wanted = [self.wanted(first, name) for name in (
            ("left", "top-left", "bottom-left") if cobalt else ("top-left", "top", "bottom"))]
        seen = []
        while held.poll() is None:
            place = self.place(names)
            if place != last and place in wanted:
                seen.append(place)
                last = place
        assert seen == wanted, f"Super held: {seen} instead of {wanted}"
        print("Super held through three arrows: OK")
        # The same half again goes on to the next screen and stays usable there.
        other = 1 - first
        towards, back = ("Right", "left") if other else ("Left", "right")
        for expected in (towards.lower(), towards.lower()):
            subprocess.run(["wtype", "-M", "logo", "-k", towards, "-m", "logo"], check=True)
            time.sleep(0.8)
            if self.place(names) == (first, *SIZES[expected]):
                break
        subprocess.run(["wtype", "-M", "logo", "-k", towards, "-m", "logo"], check=True)
        self.expect(names, other, f"{towards} again", back)
        subprocess.run(["wtype", "-M", "logo", "-k", "Up", "-m", "logo"], check=True)
        self.expect(names, other, "Up there", f"top-{back}")
        assert panel.poll() is None, "the panel ended"
        log = self.log("labwc").lower()
        assert "invalid" not in log and "unknown action" not in log, log[-2000:]

    @staticmethod
    def outputs() -> list[str] | None:
        found = subprocess.run(["wlr-randr"], capture_output=True, text=True, check=False).stdout
        names = sorted(line.split()[0] for line in found.splitlines()
                       if line and not line[0].isspace())
        return names if len(names) == 2 else None

    @staticmethod
    def wanted(screen: int, expected: str) -> tuple[int, str, str]:
        if "-" in expected:
            row, column = expected.split("-")
            return screen, column, row
        return (screen, *SIZES[expected])

    def expect(self, names: list[str], screen: int, arrow: str, expected: str) -> None:
        wanted = self.wanted(screen, expected)
        limit, found = time.monotonic() + 5, None
        while time.monotonic() < limit:
            found = self.place(names)
            if found == wanted:
                print(f"{arrow:12} -> {expected}")
                return
            time.sleep(0.1)
        self.shot("failure")
        raise AssertionError(f"{arrow}: {found} instead of {wanted}")

    def place(self, names: list[str]) -> tuple[int, str, str] | None:
        """Screen, column and row of the magenta window."""
        import cairo
        for index, name in enumerate(names):
            path = self.runtime / "screen.png"
            subprocess.run(["grim", "-o", name, str(path)], check=True)
            shown = cairo.ImageSurface.create_from_png(str(path))
            data, stride = bytes(shown.get_data()), shown.get_stride()
            wide, high = shown.get_width(), shown.get_height()
            xs, ys = [], []
            for y in range(0, high, 8):
                for x in range(0, wide, 8):
                    at = y * stride + x * 4
                    if data[at] > 240 and data[at + 1] < 15 and data[at + 2] > 240:
                        xs.append(x)
                        ys.append(y)
            if len(xs) < 20:
                continue

            def part(low: int, top: int, size: int, names: tuple[str, str]) -> str:
                if low < size * 0.3 and top > size * 0.7:
                    return "full"
                if low < size * 0.3 and size * 0.4 < top < size * 0.6:
                    return names[0]
                if size * 0.4 < low < size * 0.65 and top > size * 0.7:
                    return names[1]
                return "free"

            return (index, part(min(xs), max(xs), wide, ("left", "right")),
                    part(min(ys), max(ys), high, ("top", "bottom")))
        return None


def main() -> int:
    rice = sys.argv[1] if len(sys.argv) > 1 else "meridian"
    if rice not in RECIPES:
        sys.exit(__doc__)
    if "SMOKE_INNER" not in os.environ:
        for tool in ("labwc", "grim", "wlr-randr", "wtype", "dbus-run-session"):
            if not shutil.which(tool):
                sys.exit(f"{tool} is required")
        with tempfile.TemporaryDirectory(prefix="ricebowl-smoke-",
                                         ignore_cleanup_errors=True) as runtime:
            for name in ("config/ricebowl", "home/Desktop", "cache"):
                Path(runtime, name).mkdir(mode=0o700, parents=True)
            env = {key: value for key, value in os.environ.items()
                   if key not in ("DISPLAY", "WAYLAND_DISPLAY", "DBUS_SESSION_BUS_ADDRESS")
                   and not key.startswith("RICEBOWL_")}
            env.update(SMOKE_INNER="1", XDG_RUNTIME_DIR=runtime, HOME=f"{runtime}/home",
                       XDG_CONFIG_HOME=f"{runtime}/config", XDG_CACHE_HOME=f"{runtime}/cache",
                       XDG_CURRENT_DESKTOP="RiceBowl:labwc:wlroots", RICEBOWL_DE_SHELL_CHILD="1",
                       WLR_BACKENDS="headless", WLR_HEADLESS_OUTPUTS="2",
                       WLR_RENDERER="pixman", GDK_BACKEND="wayland", NO_AT_BRIDGE="1",
                       GIO_USE_VFS="local", GVFS_DISABLE_FUSE="1", GSETTINGS_BACKEND="memory",
                       PATH=f"{NATIVE.parent}:{os.environ['PATH']}")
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
            print(f"--- {log.name}\n{log.read_text(errors='replace')[-3000:]}", file=sys.stderr)
        raise
    finally:
        desk.stop()
    print(f"halves and corners ({rice}): OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
