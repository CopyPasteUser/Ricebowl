"""Pair a Bluetooth device, including devices that want a PIN or a code.

BlueZ asks the program that called ``Pair`` for PINs and confirmations through
an agent object on the same bus connection. The agent here lives only as long
as one pairing: it is registered, used for the chosen device and removed again,
and it never becomes the system's default agent. Everything runs on the calling
worker thread; the page answers through ``Question.answer`` from its own thread.
"""

from __future__ import annotations

from typing import Callable, Protocol

from ricebowl import authorization, bluetooth_dbus

from .settings_backend import SettingsDenied, SettingsError

AGENT_PATH = "/org/ricebowl/pairing"
#: Finding the code on the device and typing it takes a while.
LIMIT_S = 90
_CONNECT_MS = 15000
_AGENT = """<node><interface name="org.bluez.Agent1">
<method name="Release"/><method name="Cancel"/>
<method name="RequestPinCode"><arg type="o" direction="in"/><arg type="s" direction="out"/></method>
<method name="DisplayPinCode"><arg type="o" direction="in"/><arg type="s" direction="in"/></method>
<method name="RequestPasskey"><arg type="o" direction="in"/><arg type="u" direction="out"/></method>
<method name="DisplayPasskey"><arg type="o" direction="in"/><arg type="u" direction="in"/>
<arg type="q" direction="in"/></method>
<method name="RequestConfirmation"><arg type="o" direction="in"/><arg type="u" direction="in"/></method>
<method name="RequestAuthorization"><arg type="o" direction="in"/></method>
<method name="AuthorizeService"><arg type="o" direction="in"/><arg type="s" direction="in"/></method>
</interface></node>"""
_FAILURES = {
    "AuthenticationFailed": "The device did not accept the code; try again",
    "AuthenticationRejected": "The device refused to pair",
    "AuthenticationCanceled": "Pairing was cancelled",
    "AuthenticationTimeout": "Nobody confirmed the pairing in time; try again",
    "ConnectionAttemptFailed": "The device does not answer; put it in pairing mode and try again",
    "InProgress": "Another pairing is still running; try again in a moment",
}


class Question:
    """One request of the device. ``kind`` is ``pin``, ``passkey``, ``confirm``,
    ``allow`` (all need an answer) or ``show`` (type ``code`` on the device)."""

    def __init__(self, kind: str, code: str, reply: Callable[[object], None]):
        self.kind, self.code, self._reply = kind, code, reply

    def answer(self, value: object) -> None:
        """From any thread: the PIN text, True to confirm, or None to refuse."""
        self._reply(value)


class Prompt(Protocol):
    """How the page shows questions; both methods are called on the worker thread."""

    def ask(self, question: Question) -> None: ...

    def close(self) -> None: ...


def valid_answer(kind: str, value: object) -> bool:
    if kind == "pin":
        return (type(value) is str and 1 <= len(value.encode("utf-8", "replace")) <= 16
                and value.isprintable())
    if kind == "passkey":
        return type(value) is str and value.isascii() and value.isdigit() and len(value) <= 6
    return value is True


def _failure(error) -> SettingsError:
    from gi.repository import Gio

    name = Gio.DBusError.get_remote_error(error) or ""
    if authorization.is_authorization_denial(str(error)):
        return SettingsDenied()
    return SettingsError(_FAILURES.get(
        name.rpartition(".")[2],
        "Bluetooth pairing failed; make sure the device is in pairing mode"))


def _device(address: str, adapter: str | None) -> tuple[str, bool]:
    found = [(path, bluetooth_dbus._value(item["org.bluez.Device1"].get("Paired")) is True)
             for path, item in bluetooth_dbus._objects().items()
             if "org.bluez.Device1" in item
             and (adapter is None or path.startswith(adapter + "/"))
             and str(bluetooth_dbus._value(item["org.bluez.Device1"].get("Address"))).upper()
             == address.upper()]
    if len(found) != 1:
        raise SettingsError("Bluetooth device changed; refresh before applying")
    return found[0]


def pair(address: str, prompt: Prompt, *, adapter: str | None = None,
         limit: float = LIMIT_S) -> None:
    """Pair, trust and connect one device; raises unless it ends up paired."""
    from gi.repository import Gio, GLib

    context = GLib.MainContext.new()
    context.push_thread_default()
    try:
        bus = Gio.bus_get_sync(Gio.BusType.SYSTEM, None)
        path, paired = _device(address, adapter)
        if not paired:
            _pair(Gio, GLib, context, bus, path, prompt, limit)
            path, paired = _device(address, adapter)
            if not paired:
                raise SettingsError("Bluetooth pairing could not be confirmed; refresh")
        _trust_and_connect(Gio, GLib, bus, path)
    except GLib.Error as exc:
        raise SettingsError("BlueZ Bluetooth service is unavailable") from exc
    finally:
        context.pop_thread_default()


def _pair(Gio, GLib, context, bus, device: str, prompt: Prompt, limit: float) -> None:
    loop = GLib.MainLoop.new(context, False)
    outcome: dict[str, object] = {}
    waiting: list[tuple[object, Question]] = []

    def call(path, interface, method, arguments=None, done=None, timeout=5000):
        bus.call("org.bluez", path, interface, method, arguments, None,
                 Gio.DBusCallFlags.NONE, timeout, None, done)

    def cancel_pairing():
        call(device, "org.bluez.Device1", "CancelPairing",
             done=lambda source, result: _ignore(GLib, source, result))

    def refuse(invocation, how="Rejected"):
        invocation.return_dbus_error(f"org.bluez.Error.{how}", "Pairing was not confirmed")

    def settle(invocation, question, value):
        """On the worker thread: hand the user's answer to BlueZ, once."""
        if invocation is None:                       # a shown code can only be cancelled
            if value is None and "ended" not in outcome:
                outcome["cancelled"] = True
                cancel_pairing()
        elif (invocation, question) in waiting:
            waiting.remove((invocation, question))
            if not valid_answer(question.kind, value):
                outcome["cancelled"] = True
                refuse(invocation)
            elif question.kind == "pin":
                invocation.return_value(GLib.Variant("(s)", (value,)))
            elif question.kind == "passkey":
                invocation.return_value(GLib.Variant("(u)", (int(value),)))
            else:
                invocation.return_value(None)
        return False

    def ask(kind, code, invocation):
        def reply(value):
            source = GLib.idle_source_new()
            source.set_callback(lambda *_unused: settle(invocation, question, value))
            source.attach(context)

        question = Question(kind, code, reply)
        if invocation is not None:
            waiting.append((invocation, question))
        prompt.ask(question)

    def withdraw():
        for invocation, _question in waiting:
            refuse(invocation, "Canceled")
        waiting.clear()
        prompt.close()

    def requested(_bus, _sender, _path, _interface, method, arguments, invocation):
        values = arguments.unpack()
        if values and values[0] != device:
            refuse(invocation)                       # only the device the user chose
        elif method == "RequestPinCode":
            ask("pin", "", invocation)
        elif method == "RequestPasskey":
            ask("passkey", "", invocation)
        elif method == "RequestConfirmation":
            ask("confirm", f"{values[1]:06d}", invocation)
        elif method == "RequestAuthorization":
            ask("allow", "", invocation)
        else:
            if method == "DisplayPinCode":
                ask("show", values[1], None)
            elif method == "DisplayPasskey" and outcome.get("shown") != values[1]:
                outcome["shown"] = values[1]         # sent again for every typed digit
                ask("show", f"{values[1]:06d}", None)
            elif method in ("Cancel", "Release"):
                withdraw()
            invocation.return_value(None)

    def finished(source, result):
        try:
            source.call_finish(result)
        except GLib.Error as exc:
            outcome["error"] = exc
        outcome["ended"] = True
        loop.quit()

    def too_late(*_unused):
        outcome["late"] = True
        withdraw()
        cancel_pairing()
        return False

    manager = ("org.bluez", "/org/bluez", "org.bluez.AgentManager1")
    interface = Gio.DBusNodeInfo.new_for_xml(_AGENT).interfaces[0]
    registration = bus.register_object(AGENT_PATH, interface, requested, None, None)
    timer = GLib.timeout_source_new(int(limit * 1000))
    try:
        bus.call_sync(*manager, "RegisterAgent",
                      GLib.Variant("(os)", (AGENT_PATH, "KeyboardDisplay")), None,
                      Gio.DBusCallFlags.NONE, 5000, None)
        try:
            timer.set_callback(too_late)
            timer.attach(context)
            # The bus timeout is only the backstop for a BlueZ that never answers.
            call(device, "org.bluez.Device1", "Pair", done=finished,
                 timeout=int(limit * 1000) + 8000)
            loop.run()
        finally:
            timer.destroy()
            withdraw()
            try:
                bus.call_sync(*manager, "UnregisterAgent", GLib.Variant("(o)", (AGENT_PATH,)),
                              None, Gio.DBusCallFlags.NONE, 5000, None)
            except GLib.Error:
                pass                                 # BlueZ drops it with this connection
    finally:
        bus.unregister_object(registration)
    error = outcome.get("error")
    if error is not None:
        if outcome.get("late"):
            raise SettingsError(_FAILURES["AuthenticationTimeout"]) from error
        if outcome.get("cancelled"):
            raise SettingsError(_FAILURES["AuthenticationCanceled"]) from error
        raise _failure(error) from error


def _ignore(GLib, source, result) -> None:
    try:
        source.call_finish(result)
    except GLib.Error:
        pass                                         # Pair itself reports how it ended


def _trust_and_connect(Gio, GLib, bus, device: str) -> None:
    """Best effort: the page reads back whether the device is really connected."""
    for interface, method, arguments, timeout in (
            ("org.freedesktop.DBus.Properties", "Set",
             GLib.Variant("(ssv)", ("org.bluez.Device1", "Trusted", GLib.Variant("b", True))),
             5000),
            ("org.bluez.Device1", "Connect", None, _CONNECT_MS)):
        try:
            bus.call_sync("org.bluez", device, interface, method, arguments, None,
                          Gio.DBusCallFlags.NONE, timeout, None)
        except GLib.Error:
            continue
