"""Lane C: render the Appearance and Power pages in a real GTK window.

Run by tests/test_lane_c_pages_labwc.py under a disposable headless labwc with a
temporary HOME. ``LANEC_WLOPM=1`` pretends wlopm is installed, ``0`` that it is
missing. Prints ``PASS: <check>`` lines; any mismatch exits 1.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path
from unittest import mock

ROOT = Path(os.environ.get("LANES_ROOT") or Path(__file__).resolve().parents[1])
sys.path.insert(0, str(ROOT))

from ricebowl.de import energy_policy, recipes, settings  # noqa: E402

WLOPM = os.environ.get("LANEC_WLOPM") == "1"
real_which = settings.shutil.which


def fake_which(name, *args, **kwargs):
    if name == "wlopm":
        return "/usr/bin/wlopm" if WLOPM else None
    if name == "wlr-randr" and not WLOPM:
        return None  # "missing" means no screen-power tool at all (wlr-randr is the fallback)
    return real_which(name, *args, **kwargs)


def walk(Gtk, widget, found):
    found.append(widget)
    if isinstance(widget, Gtk.Container):
        for child in widget.get_children():
            walk(Gtk, child, found)


def rice_choices(Gtk, window):
    """The picture buttons of the rice picker by accessible name."""
    found, pending = {}, [window.content]
    while pending:
        widget = pending.pop()
        if widget.get_style_context().has_class("rice-choice"):
            found[widget.get_accessible().get_name()] = widget
        elif isinstance(widget, Gtk.Container):
            pending += widget.get_children()
    return found


def inspect(Gtk, window):
    widgets: list = []
    walk(Gtk, window.content, widgets)
    texts = [w.get_text() for w in widgets if isinstance(w, Gtk.Label)]
    texts += [w.get_label() or "" for w in widgets if isinstance(w, Gtk.Button)]
    texts.append(window.status.get_text())
    combos = {w.get_accessible().get_name(): w for w in widgets
              if isinstance(w, Gtk.ComboBoxText)}
    buttons = {w.get_label(): w for w in widgets if isinstance(w, Gtk.Button)}
    return texts, combos, buttons


def main() -> int:
    os.environ.update({"RICEBOWL_DE_RECIPE": "xp-luna-columns", "RICEBOWL_DE_PANEL": "native",
                       "RICEBOWL_DE_NESTED": "0"})
    Gtk, Gdk, GLib = settings._gtk_modules()
    if not Gtk.init_check([])[0]:
        print("SKIP: no GTK display", file=sys.stderr)
        return 77
    failures: list[str] = []

    def check(label, ok, detail=""):
        if ok:
            print(f"PASS: {label}")
        else:
            failures.append(f"{label}: {detail}")

    with mock.patch.object(settings.shutil, "which", fake_which):
        window = settings.RiceSpiceWindow(Gtk, Gdk, GLib, page="home", luna=True)

        def appearance_checks():
            window.show_page("appearance")
            GLib.timeout_add(1200, appearance_first)

        def appearance_first():
            texts, _combos, _buttons = inspect(Gtk, window)
            blob = "\n".join(texts)
            check("appearance running separate", "Running now: Luna (running)" in blob, blob)
            check("appearance next login default",
                  "Next login: Luna (default, nothing saved yet)" in blob, blob)
            choices = rice_choices(Gtk, window)
            check("appearance offers xp-luna-columns",
                  "Luna (Next login)" in choices and "Cobalt" in choices, str(sorted(choices)))
            choices["Cobalt"].clicked()
            GLib.timeout_add(1500, appearance_second)
            return False

        def appearance_second():
            texts, _combos, _buttons = inspect(Gtk, window)
            blob = "\n".join(texts)
            check("appearance round trip",
                  "Next login: Cobalt" in blob and "Running now: Luna (running)" in blob,
                  blob)
            check("appearance saved on disk", recipes.current_selection()[0] == "win10")
            window.show_page("power")
            GLib.timeout_add(1200, power_checks)
            return False

        def power_checks():
            texts, combos, _buttons = inspect(Gtk, window)
            blob = "\n".join(texts)
            check("power lock after offered", "Lock the computer after" in blob, blob)
            lock = combos["Lock the computer after"]
            check("power lock default 10 minutes", lock.get_active_id() == "600")
            screen = combos.get("Plugged in: Turn off the screen after") or combos["Turn off the screen after"]
            battery = combos["On battery: Turn off the screen after"]
            if WLOPM:
                check("power screen off enabled with wlopm",
                      screen.get_sensitive() and battery.get_sensitive()
                      and "wlopm (screen power control) is not installed" not in blob, blob)
            else:
                check("power screen off disabled with reason",
                      not screen.get_sensitive() and not battery.get_sensitive()
                      and "Unavailable: wlopm" in blob, blob)
            check("power lock stays editable", lock.get_sensitive())
            check("power AC standby default never",
                  combos["Plugged in: Stand by after"].get_active_id() == "0")
            check("power battery standby default 15 minutes",
                  combos["On battery: Stand by after"].get_active_id() == "900")
            lock.set_active_id("300")
            _t, _c, buttons = inspect(Gtk, window)
            buttons["Save & apply power options"].clicked()
            GLib.timeout_add(1500, power_saved)
            return False

        def power_saved():
            policy, _problem = energy_policy.load()
            check("power lock saved", policy["lock_s"] == 300, str(policy))
            if not WLOPM:
                check("power screen off untouched when disabled",
                      policy["screen_off_s"] == 900 and policy["battery_screen_off_s"] == 300,
                      str(policy))
            Gtk.main_quit()
            return False

        GLib.idle_add(appearance_checks)
        GLib.timeout_add(60000, Gtk.main_quit)
        Gtk.main()
    for failure in failures:
        print("FAIL:", failure)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
