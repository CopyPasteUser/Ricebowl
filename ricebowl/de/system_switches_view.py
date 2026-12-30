"""Settings sections for the firewall, firmware, touchpad swipes and game mode.

Plain widgets on purpose: every rice turns them into its own cards, tabs or
rows, like the other sections of its pages.
"""
from __future__ import annotations

from collections.abc import Callable

from . import controller_settings, firewall, firmware, game_mode
from .ui_catalog import translate as _


def _attempt(work: Callable[[], object]) -> Callable[[], object]:
    def run():
        try:
            return work()
        except Exception as exc:  # noqa: BLE001 - shown to the owner
            return exc
    return run


def _toggle(win, title: str, value: bool, work: Callable[[bool], object],
            done: Callable[[bool, object], str], *,
            confirm: Callable[[bool], bool] | None = None):
    """A check box that always shows the real state: a refusal puts it back."""
    box = win.Gtk.CheckButton(label=_(title))
    box.get_accessible().set_name(_(title))
    box.set_active(value)
    win.content.pack_start(box, False, False, 0)
    state = {"value": value}

    def changed(_widget):
        wanted = box.get_active()
        if wanted == state["value"]:
            return
        if win.busy or (confirm is not None and not confirm(wanted)):
            box.set_active(state["value"])
            if win.busy:
                win._state("System request in progress; retry this action when it finishes.")
            return

        def finished(result):
            box.set_sensitive(True)
            if isinstance(result, Exception):
                box.set_active(state["value"])
                win._state(str(result))
            else:
                state["value"] = wanted
                win._state(done(wanted, result))

        box.set_sensitive(False)
        win._background(_attempt(lambda: work(wanted)), finished)
        if not win.busy:  # not accepted
            box.set_sensitive(True)
            box.set_active(state["value"])

    box.connect("toggled", changed)
    return box


def _ask(win, title: str, text: str, accept: str) -> bool:
    Gtk = win.Gtk
    dialog = Gtk.MessageDialog(transient_for=win.window, modal=True,
                               message_type=Gtk.MessageType.WARNING,
                               buttons=Gtk.ButtonsType.NONE, text=title)
    dialog.format_secondary_text(text)
    if win.luna:
        dialog.get_style_context().add_class("luna-owned-dialog")
    dialog.add_button(_("Cancel"), Gtk.ResponseType.CANCEL)
    dialog.add_button(_(accept), Gtk.ResponseType.OK)
    dialog.set_default_response(Gtk.ResponseType.CANCEL)
    answer = dialog.run()
    dialog.destroy()
    return answer == Gtk.ResponseType.OK


def read_firewall():
    """For a page's background read: the state, or the error to show."""
    return _attempt(firewall.state)()


def firewall_section(win, state) -> None:
    win._text("Firewall", css="ricespice-section")
    if isinstance(state, Exception):
        win._text(str(state), css="ricespice-note")
        return
    if state.tool is None:
        win._text("No firewall is installed. Install the package ufw to use this switch.",
                  css="ricespice-note")
        return

    def confirm(wanted: bool) -> bool:
        if wanted:
            return not firewall.remote_login() or _ask(
                win, _("Turn on the firewall?"),
                _("Remote access by SSH is running on this computer. The firewall may block it "
                  "unless a rule allows it."), "Turn on")
        return _ask(win, _("Turn off the firewall?"),
                    _("Other devices in the network can then reach every open service of this "
                      "computer."), "Turn off")

    _toggle(win, "Block unasked connections from outside" if state.blocks else "Use the firewall",
            state.enabled, firewall.switch,
            lambda on, _r: "Firewall switched on" if on else "Firewall switched off",
            confirm=confirm)
    if not state.blocks:
        win._text("The firewall's own rules let connections from outside in by default.",
                  css="ricespice-note")
    win._text(_("Uses {} with its existing rules and stays after a restart. "
                "Surfing, mail and games keep working; sharing files or a printer from this "
                "computer may need a rule.").format(state.tool), css="ricespice-note")


def gestures_section(win) -> None:
    win._text("Touchpad gestures", css="ricespice-section")
    box = _toggle(win, "Control the desktop with three fingers",
                  controller_settings.load_gestures(),
                  lambda on: controller_settings.apply(gestures=on),
                  lambda on, _r: ("Touchpad gestures switched on" if on
                                  else "Touchpad gestures switched off"))
    if controller_settings.command() is None:
        box.set_sensitive(False)
        win._text("This needs riceplate-native, which is not installed.", css="ricespice-note")
    pads = controller_settings.touchpads()
    for pad in pads:
        if not pad.readable:
            win._text(_("No permission to read {}").format(pad.name) + ". "
                      + _("Restart the computer once after installing RiceBowl."),
                      css="ricespice-note")
    if not pads:
        win._text("No touchpad that recognises three fingers was found.", css="ricespice-note")
    if win.luna:
        win._text("Swipe down: show the desktop. Swipe up: bring the windows back.",
                  css="ricespice-note")
    else:
        win._text("Swipe up: all windows. Swipe down: show the desktop. "
                  "Swipe left or right: next or previous desktop.", css="ricespice-note")


def game_mode_section(win) -> None:
    win._text("Game mode", css="ricespice-section")

    def done(on: bool, problems) -> str:
        text = _("Game mode switched on" if on else "Game mode switched off")
        return " ".join([text + (":" if problems else ""), *(_(p) for p in problems)])

    _toggle(win, "Full power and no notifications while playing", game_mode.active(),
            game_mode.switch, done)
    win._text("Uses the performance profile and Do Not Disturb. Switching it off brings back "
              "what was set before.", css="ricespice-note")


def firmware_section(win) -> None:
    """Shown only with fwupd. Nothing is asked before the button is pressed."""
    if not firmware.available():
        return
    Gtk = win.Gtk
    win._text("Firmware", css="ricespice-section")
    win._text("Updates from the makers for the BIOS and connected devices. Each one is "
              "installed on its own, never with the other updates.", css="ricespice-note")
    listing = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    check = win._button("Check for firmware updates", lambda: win._background(
        _attempt(lambda: firmware.check(refresh=True)), show))
    win.content.pack_start(listing, False, False, 0)

    def note(text: str) -> None:
        listing.pack_start(win._label(text, css="ricespice-note"), False, False, 0)

    def install(item) -> None:
        if not _ask(win, _("Install firmware for {}?").format(item.name),
                    _("Keep the charger connected and do not switch the computer or the device "
                      "off until it is finished. A firmware update cannot be undone here."),
                    "Install"):
            return

        def finished(result):
            if isinstance(result, Exception):
                win._state(str(result))
                return
            for child in listing.get_children():
                listing.remove(child)
            note({"restart": "Restart the computer to finish.",
                  "shutdown": "Shut the computer down to finish."}.get(result, "Firmware installed"))
            listing.show_all()
            win._state("Firmware prepared" if result else "Firmware installed")

        win._background(_attempt(lambda: firmware.install(item)), finished)

    def show(result) -> None:
        for child in listing.get_children():
            listing.remove(child)
        if isinstance(result, Exception):
            note(_("Check failed: {}").format(_(str(result))))
        elif not result:
            note("No firmware updates found.")
        else:
            for item in result:
                row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
                texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2,
                                valign=Gtk.Align.CENTER)
                security = f"{_('Security')} · " if item.security else ""
                texts.pack_start(win._label(
                    f"{item.name} · {security}{item.version} → {item.latest}"), False, False, 0)
                detail = _(item.problem) if item.problem else item.summary
                if detail:
                    texts.pack_start(win._label(detail, css="ricespice-note"), False, False, 0)
                button = Gtk.Button(label=_("Install"))
                button.get_accessible().set_name(f"{_('Install')}: {item.name}")
                button.set_valign(Gtk.Align.CENTER)
                button.set_sensitive(not item.problem)
                button.connect("clicked", lambda _b, chosen=item: install(chosen))
                row.pack_start(texts, True, True, 0)
                row.pack_end(button, False, False, 0)
                listing.pack_start(row, False, False, 0)
        listing.show_all()
        check.set_label(_("Check again"))
