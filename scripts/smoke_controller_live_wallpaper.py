#!/usr/bin/env python3
"""Live wallpapers and controller input in a real, disposable, headless labwc.

Two headless screens, the real ``riceplate-native`` wallpaper and controller
helpers and a real GTK window that records its input. Checks that

* a video and a GIF play and loop on both screens, a screen with its own
  picture keeps it, and decoding stops while a window covers the wallpaper;
* the video changes from ffmpeg to its light copy, gives its decoder back after
  ten covered seconds and plays again afterwards;
* a broken video leaves the still image, and no ffmpeg outlives the wallpaper;
* sticks and buttons arrive in a normal window as pointer, clicks, scrolling
  and keys, a program that opens the controller ("game") gets it alone, and the
  helper ends when the setting is switched off.

The controller is an event stream in a pipe, so this proves the desktop side,
not a physical controller. Private HOME, runtime and bus; only processes
started here are stopped. Usage: smoke_controller_live_wallpaper.py [OUTDIR]
"""
from __future__ import annotations

import json
import os
import shutil
import signal
import struct
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NATIVE = Path(os.environ.get("RICEPLATE_NATIVE")
              or ROOT / "components/riceplate-wayland/target/release/riceplate-native")
RECORDER = r"""
import sys, gi
gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, Gtk
def say(*words): print(*words, flush=True)
window = Gtk.Window(title=sys.argv[1])
window.add_events(Gdk.EventMask.ALL_EVENTS_MASK)
window.connect("motion-notify-event", lambda _w, e: say("motion", int(e.x), int(e.y)))
window.connect("button-press-event", lambda _w, e: say("press", e.button))
window.connect("button-release-event", lambda _w, e: say("release", e.button))
window.connect("scroll-event", lambda _w, e: say("scroll", *e.get_scroll_deltas()[1:]))
window.connect("key-press-event", lambda _w, e: say("key", Gdk.keyval_name(e.keyval)))
window.connect("map-event", lambda *_a: say("shown"))
window.connect("focus-in-event", lambda *_a: say("focus"))
window.connect("destroy", Gtk.main_quit)
if len(sys.argv) > 2: window.maximize()
else: window.set_default_size(500, 400)
window.show_all()
Gtk.main()
"""
A, B, X, Y = 0x130, 0x131, 0x133, 0x134
LB, RB, SELECT = 0x136, 0x137, 0x13A


def main() -> int:
    if "SMOKE_INNER" not in os.environ:
        for tool in ("labwc", "grim", "ffmpeg", "ffprobe", "wlr-randr", "dbus-run-session"):
            if not shutil.which(tool):
                sys.exit(f"{tool} is required")
        with tempfile.TemporaryDirectory(prefix="ricebowl-smoke-",
                                         ignore_cleanup_errors=True) as runtime:
            for name in ("config/ricebowl", "home", "cache"):
                Path(runtime, name).mkdir(mode=0o700, parents=True)
            env = {key: value for key, value in os.environ.items()
                   if key not in ("DISPLAY", "WAYLAND_DISPLAY", "DBUS_SESSION_BUS_ADDRESS")}
            env.update(SMOKE_INNER="1", XDG_RUNTIME_DIR=runtime, HOME=f"{runtime}/home",
                       XDG_CONFIG_HOME=f"{runtime}/config", XDG_CACHE_HOME=f"{runtime}/cache",
                       WLR_BACKENDS="headless", WLR_HEADLESS_OUTPUTS="2",
                       WLR_RENDERER="pixman", GDK_BACKEND="wayland", NO_AT_BRIDGE="1",
                       GIO_USE_VFS="local", GVFS_DISABLE_FUSE="1", GSETTINGS_BACKEND="memory")
            return subprocess.run(["timeout", "-k", "5s", "100s", "dbus-run-session", "--",
                                   sys.executable, __file__, *sys.argv[1:]],
                                  env=env, check=False).returncode
    smoke = Smoke(Path(os.environ["XDG_RUNTIME_DIR"]),
                  Path(sys.argv[1]) if len(sys.argv) > 1 else None)
    try:
        smoke.run()
    except Exception:
        for log in sorted(smoke.runtime.glob("*.log")):
            print(f"--- {log.name}\n{log.read_text(errors='replace')[-1500:]}", file=sys.stderr)
        raise
    finally:
        smoke.stop()
    print("live wallpaper and controller smoke: OK")
    return 0


class Smoke:
    def __init__(self, runtime: Path, out: Path | None):
        self.runtime, self.out = runtime, out
        self.processes: list[subprocess.Popen] = []

    # -- helpers
    def start(self, name: str, *argv: object) -> subprocess.Popen:
        with open(self.runtime / f"{name}.log", "ab") as log:
            process = subprocess.Popen([str(a) for a in argv], stdout=log, stderr=log,
                                       stdin=subprocess.DEVNULL)
        self.processes.append(process)
        return process

    def end(self, process: subprocess.Popen) -> None:
        process.send_signal(signal.SIGTERM)
        process.wait(5)
        self.processes.remove(process)

    def stop(self) -> None:
        for process in reversed(self.processes):
            process.kill()
            process.wait()

    def log(self, name: str) -> str:
        path = self.runtime / f"{name}.log"
        return path.read_text(errors="replace") if path.exists() else ""

    @staticmethod
    def until(check, message: str, seconds: float = 6.0):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            if value := check():
                return value
            time.sleep(0.05)
        raise AssertionError(message)

    def pixels(self, output: str) -> tuple[int, int, int]:
        """The colour at a point in the lower right that no test window covers."""
        raw = subprocess.run(["grim", "-t", "ppm", "-o", output, "-"], check=True,
                             capture_output=True).stdout
        _magic, size, _max, data = raw.split(b"\n", 3)
        width, height = map(int, size.split())
        at = ((height - 60) * width + width - 60) * 3
        return tuple(data[at:at + 3])

    def colours(self, output: str, seconds: float) -> set[str]:
        seen, end = set(), time.monotonic() + seconds
        while time.monotonic() < end:
            red, green, blue = self.pixels(output)
            seen.add("red" if red > 180 > blue else "blue" if blue > 180 > red
                     else "green" if green > 100 else "other")
        return seen

    def shot(self, name: str) -> None:
        if self.out:
            self.out.mkdir(parents=True, exist_ok=True)
            subprocess.run(["grim", str(self.out / f"{name}.png")], check=True)

    def decoders(self) -> list[int]:
        found = []
        for path in Path("/proc").glob("[0-9]*/environ"):
            try:
                if (f"XDG_RUNTIME_DIR={self.runtime}\0".encode() in path.read_bytes()
                        and (path.parent / "comm").read_text().strip() == "ffmpeg"):
                    found.append(int(path.parent.name))
            except OSError:
                pass
        return found

    @staticmethod
    def plays(process: subprocess.Popen) -> bool:
        """The wallpaper has its reading thread."""
        return any(name.read_text().strip() == "live-wallpaper"
                   for name in Path(f"/proc/{process.pid}/task").glob("*/comm"))

    @staticmethod
    def cpu(pids: list[int], seconds: float) -> float:
        def ticks():
            total = 0
            for pid in pids:
                fields = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()
                total += int(fields[11]) + int(fields[12])
            return total
        before = ticks()
        time.sleep(seconds)
        return (ticks() - before) / os.sysconf("SC_CLK_TCK") / seconds * 100

    # -- the test
    def run(self) -> None:
        config = self.runtime / "labwc"
        config.mkdir()
        (config / "rc.xml").write_text(
            '<labwc_config><keyboard><default/>'
            '<keybind key="Super_L" onRelease="yes"><action name="Execute" '
            f'command="touch {self.runtime}/menu"/></keybind>'
            '</keyboard></labwc_config>')
        self.start("labwc", "labwc", "--config-dir", config)
        socket = self.until(lambda: next(
            (p for p in self.runtime.glob("wayland-?") if p.is_socket()), None), "no compositor")
        os.environ["WAYLAND_DISPLAY"] = socket.name
        outputs = self.until(lambda: [
            line.split()[0] for line in subprocess.run(
                ["wlr-randr"], capture_output=True, text=True, check=False).stdout.splitlines()
            if line and not line.startswith(" ")], "no outputs")
        assert len(outputs) == 2, outputs
        self.wallpapers(outputs)
        self.controller()

    def wallpapers(self, outputs: list[str]) -> None:
        still = self.runtime / "still.png"
        ffmpeg = ["ffmpeg", "-nostdin", "-loglevel", "error", "-f", "lavfi", "-i"]
        subprocess.run([*ffmpeg, "color=0x00c000:s=1280x720", "-frames:v", "1", str(still)],
                       check=True)
        for name in ("clip.mp4", "clip.gif"):
            subprocess.run([*ffmpeg, "color=red:s=640x360:r=25:d=0.6", "-f", "lavfi", "-i",
                            "color=blue:s=640x360:r=25:d=0.6", "-filter_complex",
                            "[0][1]concat", str(self.runtime / name)], check=True)

        def wallpaper(video: Path) -> subprocess.Popen:
            return self.start("wallpaper", NATIVE, "--wallpaper", "--image", still,
                              "--mode", "fill", "--video", video)

        for name in ("clip.mp4", "clip.gif"):
            process = wallpaper(self.runtime / name)
            for output in outputs:
                self.until(lambda o=output: self.colours(o, 0.1) & {"red", "blue"},
                           f"{name} does not play on {output}")
                # 1.2 s long: seeing both colours again later proves the loop.
                time.sleep(1.3)
                assert self.colours(output, 1.6) == {"red", "blue"}, (name, output)
            self.until(lambda: not self.decoders(), f"{name}: no change to the light copy", 20)
            assert self.colours(outputs[0], 1.6) == {"red", "blue"}, f"{name}: light copy"
            self.end(process)
            self.until(lambda: not self.decoders(), "ffmpeg outlived the wallpaper")
        process = wallpaper(self.runtime / "clip.mp4")
        self.until(lambda: self.plays(process), "no decoder")
        time.sleep(0.5)
        assert not self.decoders(), "the light copy is not used again"
        playing = self.cpu([process.pid], 2)
        self.shot("live-wallpaper")
        window = self.start("cover", sys.executable, "-c", RECORDER, "cover", "max")
        self.until(lambda: "shown" in self.log("cover"), "no covering window")
        time.sleep(1)
        half = self.cpu([process.pid, *self.decoders()], 2)
        subprocess.run(["wlr-randr", "--output", outputs[0], "--off"], check=True)
        time.sleep(1.5)  # the window moves to the one screen left and covers it
        covered = self.cpu([process.pid, *self.decoders()], 2)
        self.until(lambda: not self.plays(process), "a covered video keeps its decoder", 12)
        subprocess.run(["wlr-randr", "--output", outputs[0], "--on"], check=True)
        self.end(window)
        print(f"wallpaper CPU: playing {playing:.1f} %, one screen covered {half:.1f} %, "
              f"all covered {covered:.1f} %")
        assert covered < 1.5, "a covered wallpaper still decodes"
        for output in outputs:
            self.until(lambda o=output: self.colours(o, 1.5) == {"red", "blue"},
                       f"no video on {output} after hotplug")
        self.end(process)
        for copy in Path(os.environ["XDG_CACHE_HOME"]).rglob("*.h264"):
            copy.unlink()
        process = wallpaper(self.runtime / "clip.mp4")
        self.until(self.decoders, "no ffmpeg without a light copy", 6)
        process.kill()
        process.wait()
        self.processes.remove(process)
        self.until(lambda: not self.decoders(), "ffmpeg outlived a killed wallpaper")

        broken = self.runtime / "broken.mp4"
        broken.write_bytes(b"not a video")
        process = wallpaper(broken)
        time.sleep(1.5)
        assert self.colours(outputs[0], 0.3) == {"green"}, "the still image is missing"
        assert process.poll() is None
        self.end(process)

    def controller(self) -> None:
        pipe = self.runtime / "pad"
        os.mkfifo(pipe, 0o600)
        game = self.runtime / "pad.game"
        game.touch()
        helper = self.start("controller", NATIVE, "--controller", "--test-input", pipe)
        pad = self.until(lambda: self._writer(pipe), "the helper does not read")

        def send(*events: tuple[int, int, int]) -> None:
            data = b"".join(struct.pack("llHHi", 0, 0, *event) for event in (*events, (0, 0, 0)))
            os.write(pad, data)
            time.sleep(0.08)

        def tap(button: int) -> None:
            send((1, button, 1))
            send((1, button, 0))

        self.start("first", sys.executable, "-c", RECORDER, "first", "max")
        self.until(lambda: "focus" in self.log("first"), "no window")

        def heard(text: str, name: str = "first") -> None:
            self.until(lambda: text in self.log(name), f"{name} did not get {text!r}", 3)

        # Push into the corner, then a little back into the window.
        send((3, 0, -32768), (3, 1, -32768))
        time.sleep(1.8)
        send((3, 0, 32767), (3, 1, 32767))
        time.sleep(0.35)
        send((3, 0, 0), (3, 1, 0))
        heard("motion")
        time.sleep(0.2)
        rest = self.log("first").count("motion")
        time.sleep(0.4)
        assert self.log("first").count("motion") == rest, "the pointer drifts"
        tap(A)
        heard("press 1\nrelease 1")
        tap(X)
        heard("press 3\nrelease 3")
        send((3, 4, 32767))
        time.sleep(0.3)
        send((3, 4, 0))
        send((3, 3, 32767), (3, 4, -32768))  # both directions at once
        time.sleep(0.3)
        send((3, 3, 0), (3, 4, 0))
        heard("scroll")
        for button, key in ((B, "Escape"), (Y, "Return"), (RB, "Tab"), (LB, "ISO_Left_Tab")):
            tap(button)
            heard(f"key {key}\n")
        for axis, value, key in ((17, -1, "Up"), (17, 1, "Down"), (16, -1, "Left"),
                                 (16, 1, "Right")):
            send((3, axis, value))
            send((3, axis, 0))
            heard(f"key {key}\n")
        tap(0x13B)
        self.until((self.runtime / "menu").exists, "Start does not open the menu")
        self.start("second", sys.executable, "-c", RECORDER, "second")
        heard("focus", "second")
        before = self.log("first").count("focus")
        tap(SELECT)
        self.until(lambda: self.log("first").count("focus") > before, "Alt+Tab does not switch")

        with open(game, "rb"):
            time.sleep(0.6)
            before = self.log("first") + self.log("second")
            tap(A)
            tap(B)
            time.sleep(0.4)
            assert self.log("first") + self.log("second") == before, "a game shares the controller"
        time.sleep(0.6)
        escapes = self.log("first").count("key Escape")
        tap(B)
        self.until(lambda: self.log("first").count("key Escape") > escapes,
                   "the controller does not come back after the game")

        idle = self.cpu([helper.pid], 2)
        print(f"controller CPU at rest: {idle:.1f} %")
        assert idle <= 0.5, "the controller helper is busy at rest"
        target = self.runtime / "config/ricebowl/controller.json"
        target.with_suffix(".new").write_text(json.dumps({
            "version": 1, "enabled": False, "gestures": False}))
        target.with_suffix(".new").rename(target)
        assert helper.wait(3) == 0
        self.processes.remove(helper)
        os.close(pad)

    @staticmethod
    def _writer(pipe: Path) -> int | None:
        try:
            return os.open(pipe, os.O_WRONLY | os.O_NONBLOCK)
        except OSError:
            return None


if __name__ == "__main__":
    sys.exit(main())
