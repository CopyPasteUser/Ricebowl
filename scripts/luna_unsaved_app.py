#!/usr/bin/python3
"""Test client for smoke_luna_close_windows.sh: a GTK3 editor-like window.

While it has "unsaved" work, closing its window (the compositor's close
request, the same as clicking X) does NOT close it: it shows its own
"Save changes?" prompt, like a real editor. It installs no SIGTERM handler, so
SIGTERM ends it at once without any prompt (what gedit/Mousepad do). SIGUSR1
plays "the user saved and closed it". Every step is appended to $UNSAVED_LOG.

Usage: luna_unsaved_app.py unsaved|clean
"""
import ctypes
import os
import signal
import sys

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk  # noqa: E402

LOG = os.environ["UNSAVED_LOG"]
state = {"unsaved": sys.argv[1:] == ["unsaved"], "prompt": None}


def log(line):
    with open(LOG, "a") as handle:
        handle.write(line + "\n")


# The session's app list works from the process name; python3 is not listed.
ctypes.CDLL(None).prctl(15, b"rb-unsaved-app", 0, 0, 0)
window = Gtk.Window(title="Unsaved test document")
window.set_default_size(360, 200)
window.add(Gtk.Label(label="Unsaved changes" if state["unsaved"] else "Nothing to save"))


def on_delete(_window, _event):
    log("close-requested")
    if not state["unsaved"]:
        return False
    if state["prompt"] is None:
        prompt = Gtk.MessageDialog(transient_for=window, modal=True,
                                   message_type=Gtk.MessageType.QUESTION,
                                   text="Save changes before closing?")
        prompt.add_button("Discard", 1)
        prompt.add_button("Cancel", 2)

        def answered(dialog, response):
            dialog.destroy()
            state["prompt"] = None
            if response == 1:
                state["unsaved"] = False
                window.destroy()

        prompt.connect("response", answered)
        state["prompt"] = prompt
        prompt.show_all()
        log("prompt-shown")
    return True


def saved_and_closed():
    log("saved-and-closed")
    state["unsaved"] = False
    if state["prompt"] is not None:
        state["prompt"].destroy()
    window.destroy()
    return GLib.SOURCE_REMOVE


GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGUSR1, saved_and_closed)
window.connect("delete-event", on_delete)
window.connect("destroy", Gtk.main_quit)
window.connect("map-event", lambda *_: log("mapped"))
window.show_all()
GLib.idle_add(lambda: log("started") or GLib.SOURCE_REMOVE)
Gtk.main()
log("exited-clean")
