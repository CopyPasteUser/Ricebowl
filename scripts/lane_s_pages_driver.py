"""Lane S: render the Luna Control Panel daily pages in a real GTK window.

Run by tests/test_lane_s_pages_labwc.py under a disposable headless labwc with a
temporary HOME. Only the system-service boundary is faked (the same fakes the
SG2 smoke uses), so every page shows either real widget state or the honest
unavailable text. ``LANES_STATE=unavailable`` makes each provider fail.
Prints ``PASS: <page> <state>`` lines; any mismatch exits 1.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path
from unittest import mock

ROOT = Path(os.environ.get("LANES_ROOT") or Path(__file__).resolve().parents[1])
sys.path.insert(0, str(ROOT))

from ricebowl.de import daily_settings as ds, settings  # noqa: E402
from ricebowl.de import ricecooker  # noqa: E402
from ricebowl.de import settings_backend as backend  # noqa: E402
from tests.test_de_settings_gui_controls import FakeAdapters  # noqa: E402

UNAVAILABLE = os.environ.get("LANES_STATE") == "unavailable"
BAD = backend.SettingsError("provider is not running")

EXPECT = {
    "network": (["Wi-Fi radio: enabled", "Disable Wi-Fi"],
                ["Wi-Fi radio/scan unavailable: provider is not running"]),
    "audio": (["Master volume", "Output volume: 40%", "Apply output volume",
               "Mute output", "Set default output"],
              ["Volume unavailable: audio server is not running",
               "Audio devices unavailable: audio server is not running"]),
    "region": (["System locale: de_DE.UTF-8", "Current layout: de", "Apply as system-wide layout", "Keyboard layout for this session"],
               ["Unavailable or denied: provider is not running"]),
    "users": (["Tester (tester)", "Change my password…"],
              ["Unavailable or denied: provider is not running"]),
    # RiceCooker (PackageKit) replaced the old mintupdate hand-off.
    "updates": (["2 update(s) ready to install", "libfoo 1.1", "Install all updates"],
                ["RiceCooker is unavailable: provider is not running"]),
    "printers": (["Office · idle · default", "Set as default printer",
                  "Add or change printers…"],
                 ["Unavailable or denied: provider is not running"]),
}


def provider(value):
    def read(*_a, **_k):
        if UNAVAILABLE:
            raise BAD
        return value
    return read


def install_fakes():
    fake = FakeAdapters()
    if UNAVAILABLE:
        fake.wifi_error = BAD
    patches = [mock.patch.object(backend, n, getattr(fake, n)) for n in (
        "wifi_snapshot", "connection_profiles", "set_wifi")]

    def inspect():
        if UNAVAILABLE:
            raise RuntimeError("audio server is not running")
        return {"outputs": [{"name": "a", "description": "Speakers", "default": True}],
                "inputs": [{"name": "m", "description": "Mic", "default": True}]}

    def levels():
        if UNAVAILABLE:
            raise RuntimeError("audio server is not running")
        return {"output": {"name": "a", "volume": 40, "mute": False},
                "input": {"name": "m", "volume": 80, "mute": True}}
    patches += [
        mock.patch.object(settings.audio_devices, "inspect", inspect),
        mock.patch.object(settings.audio_devices, "default_levels", levels),
        mock.patch.object(settings.audio_devices, "playback_streams",
                          lambda: {"streams": []}),
        mock.patch.object(settings.media, "read_media_players", lambda: []),
        mock.patch.object(ds, "region_snapshot", provider({
            "system_locale": "de_DE.UTF-8", "console_keymap": "de", "layout": "de",
            "variant": "", "options": "", "session_locale": "de_DE.UTF-8"})),
        mock.patch.object(ds, "keyboard_layouts", provider(("de", "fr", "us"))),
        mock.patch.object(ds, "users_snapshot", provider({
            "user": "tester", "uid": 1000, "name": "Tester", "home": "/home/tester",
            "shell": "/bin/bash", "groups": ["users"], "password_tool": "foot"})),
        mock.patch.object(ricecooker, "status", lambda: {
            "backends": [], "summary": "apt (PackageKit)",
            "reason": "provider is not running" if UNAVAILABLE else None}),
        mock.patch.object(ricecooker, "check", lambda **_k: [
            ricecooker.Update("libfoo;1.1;amd64;main", "libfoo", "1.1", "amd64", "main",
                              "normal", ""),
            ricecooker.Update("bar;2.0;amd64;main", "bar", "2.0", "amd64", "main",
                              "normal", "")]),
        mock.patch.object(ds, "printers_snapshot", provider({
            "printers": [{"name": "Office", "status": "idle"}], "default": "Office",
            "tool": "system-config-printer"})),
    ]
    for item in patches:
        item.start()


def texts(Gtk, widget, out):
    if isinstance(widget, Gtk.Label):
        out.append(widget.get_text())
    elif isinstance(widget, Gtk.Button):
        out.append(widget.get_label() or "")
    if isinstance(widget, Gtk.Container):
        for child in widget.get_children():
            texts(Gtk, child, out)


def main() -> int:
    install_fakes()
    Gtk, Gdk, GLib = settings._gtk_modules()
    if not Gtk.init_check([])[0]:
        print("SKIP: no GTK display", file=sys.stderr)
        return 77
    window = settings.RiceSpiceWindow(Gtk, Gdk, GLib, page="home", luna=True)
    state = "unavailable" if UNAVAILABLE else "available"
    failures: list[str] = []
    pages = list(EXPECT)

    def step(index=0):
        if index == len(pages):
            Gtk.main_quit()
            return False
        page = pages[index]
        window.show_page(page)

        def check():
            out: list[str] = []
            texts(Gtk, window.content, out)
            out.append(window.status.get_text())
            blob = "\n".join(out)
            wanted = EXPECT[page][1 if UNAVAILABLE else 0]
            missing = [w for w in wanted if w not in blob]
            if UNAVAILABLE and page != "audio":
                # The write control must be withheld when the provider is gone.
                missing += [w for w in EXPECT[page][0][1:] if w in blob
                            and page in ("region", "users", "updates", "printers")]
            if missing:
                failures.append(f"{page} {state}: {missing}\n{blob}")
            else:
                print(f"PASS: {page} {state}")
            step(index + 1)
            return False
        GLib.timeout_add(1200, check)
        return False

    GLib.idle_add(step)
    GLib.timeout_add(90000, Gtk.main_quit)
    Gtk.main()
    for failure in failures:
        print("FAIL:", failure)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
