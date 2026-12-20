"""P1-4 / P1-11 smoke driver: real Control Panel under a real labwc 0.7.x.

Run by tests/test_p1_live_input_labwc.py inside a disposable headless labwc
that uses a private session config dir and a temporary HOME. It proves, with
the real compositor and a real GTK client:

* a second ``settings.launch(page=...)`` request re-points the open window and
  exits without opening another one (P1-11);
* changing "Keyboard repeats per second" in the Mouse and Keyboard page and
  pressing Apply changes the repeat rate/delay the compositor reports to every
  Wayland client (``wayland-info``, the wl_keyboard.repeat_info all clients
  act on) without leaving or restarting the compositor (P1-4).

Prints ``PASS: <check>``; any mismatch exits 1, no display exits 77.
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(os.environ.get("LANES_ROOT") or Path(__file__).resolve().parents[1])
sys.path.insert(0, str(ROOT))

from ricebowl.de import preferences, settings  # noqa: E402


def main() -> int:
    Gtk, Gdk, GLib = settings._gtk_modules()
    if not Gtk.init_check([])[0]:
        print("SKIP: no GTK display", file=sys.stderr)
        return 77
    failures: list[str] = []
    ctx = GLib.MainContext.default()

    def check(label, ok, detail=""):
        if ok:
            print(f"PASS: {label}")
        else:
            failures.append(f"{label}: {detail}")

    def spin(condition, timeout=10.0):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            while ctx.pending():
                ctx.iteration(False)
            if condition():
                return True
            time.sleep(0.02)
        return False

    def widgets_of(window):
        found: list = []

        def walk(widget):
            found.append(widget)
            if isinstance(widget, Gtk.Container):
                for child in widget.get_children():
                    walk(child)
        walk(window.content)
        return found

    captured: list = []

    class Captured(settings.RiceSpiceWindow):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            captured.append(self)

    def repeat_info() -> tuple[int, int] | None:
        """(rate, delay) the compositor advertises on its wl_seat, or None."""
        result = subprocess.run(["wayland-info"], capture_output=True, text=True, timeout=10)
        rate = re.search(r"keyboard repeat rate: (\d+)", result.stdout)
        delay = re.search(r"keyboard repeat delay: (\d+)", result.stdout)
        return (int(rate[1]), int(delay[1])) if rate and delay else None

    def steps() -> None:
        panel = captured[0]
        # --- P1-11: a second request re-points the open window -------------
        check("first window opened on the requested page", panel.page == "network", panel.page)
        env = {key: value for key, value in os.environ.items()
               if key not in ("DISPLAY", "WAYLAND_DISPLAY")}
        env["PYTHONPATH"] = str(ROOT)
        second = subprocess.Popen(
            [sys.executable, "-I", "-c",
             "import sys; sys.path.insert(0, %r); from ricebowl.de import settings; "
             "settings.launch(page='audio', luna=True)" % str(ROOT)],
            env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        finished = spin(lambda: second.poll() is not None, 10)
        out, err = second.communicate() if finished else (b"", b"")
        check("second launch exits by itself", finished and second.returncode == 0,
              f"{second.returncode} {err[-300:]!r}")
        check("open window re-pointed to the second page", spin(lambda: panel.page == "audio", 3),
              panel.page)
        check("still exactly one Control Panel",
              # Window titles follow the open applet since AP-6, so count visible windows.
              sum(1 for w in Gtk.Window.list_toplevels() if w.get_visible()) == 1)

        # --- P1-4: repeat rate changes without leaving the session ---------
        before = repeat_info()
        check("compositor starts with the session's saved repeat", before == (15, 300), str(before))
        panel.show_page("input")
        spin(lambda: any(isinstance(w, Gtk.ComboBoxText) for w in widgets_of(panel)), 5)
        combos = {w.get_accessible().get_name(): w for w in widgets_of(panel)
                  if isinstance(w, Gtk.ComboBoxText)}
        buttons = {w.get_label(): w for w in widgets_of(panel) if isinstance(w, Gtk.Button)}
        check("input page offers live Apply", "Apply" in buttons, str(sorted(buttons)))
        check("input page has separate TrackPoint and touchpad speed",
              "TrackPoint pointer speed" in combos and "Touchpad pointer speed" in combos,
              str(sorted(combos)))
        check("input page has disable-while-typing",
              any(isinstance(w, Gtk.CheckButton)
                  and w.get_label() == "Disable touchpad while typing"
                  for w in widgets_of(panel)))
        combos["Keyboard repeats per second"].set_active_id("50")
        combos["Keyboard repeat delay (ms)"].set_active_id("300")
        buttons["Apply"].clicked()
        check("page reports the change applied to the session",
              spin(lambda: "Applied to this session" in panel.status.get_text(), 8),
              panel.status.get_text())
        config = Path(os.environ["RICEBOWL_DE_SESSION_CONFIG"]) / "rc.xml"
        text = config.read_text(encoding="utf-8")
        check("private rc.xml carries the new rate", "<repeatRate>50</repeatRate>" in text)
        base = Path(os.environ["RICEBOWL_DE_SESSION_CONFIG"]) / ".ricebowl-base-rc.xml"
        check("pre-rice baseline carries it too (live rice switch keeps it)",
              "<repeatRate>50</repeatRate>" in base.read_text(encoding="utf-8"))
        after = spin(lambda: repeat_info() == (50, 300), 8) and repeat_info()
        print(f"INFO: repeat reported to clients: {before} before Apply, {repeat_info()} after")
        check("compositor now reports the new repeat; same session, no re-login",
              after == (50, 300), str(repeat_info()))

        # --- back to inherited, applied live as well ------------------------
        panel.show_page("input")
        spin(lambda: any(isinstance(w, Gtk.Button) and w.get_label() == "Restore inherited settings"
                         for w in widgets_of(panel)), 5)
        restore = next(w for w in widgets_of(panel) if isinstance(w, Gtk.Button)
                       and w.get_label() == "Restore inherited settings")
        restore.clicked()
        spin(lambda: "repeatRate" not in config.read_text(encoding="utf-8"), 8)
        check("restore removes our input section again",
              "repeatRate" not in config.read_text(encoding="utf-8")
              and "libinput" not in config.read_text(encoding="utf-8"))
        check("restore reaches the compositor too",
              spin(lambda: repeat_info() == (25, 600), 8) or repeat_info() == (25, 600),
              str(repeat_info()))
        Gtk.main_quit = lambda: None  # no main loop runs in this driver
        panel.window.destroy()

    Gtk.main = steps  # run the checks in place of the main loop
    settings.RiceSpiceWindow = Captured
    settings.launch(page="network", luna=True)
    for failure in failures:
        print("FAIL:", failure, file=sys.stderr)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
