"""A stand-in for BlueZ on a private bus: one adapter and one device that pairs.

Usage: ``fake_bluez.py MODE``. The device wants a PIN (``1234``), a passkey
(``4711``), a confirmation of ``042042``, shows a code to type, or pairs at once.
Prints ``ready`` when it owns the name. Test data only; never the system bus.
"""

import sys

from gi.repository import Gio, GLib

ADAPTER, DEVICE = "/org/bluez/hci0", "/org/bluez/hci0/dev_AA_BB_CC_00_11_22"
MODE = sys.argv[1]
XML = """<node><interface name="org.freedesktop.DBus.ObjectManager">
<method name="GetManagedObjects"><arg type="a{oa{sa{sv}}}" direction="out"/></method></interface>
<interface name="org.bluez.AgentManager1">
<method name="RegisterAgent"><arg type="o" direction="in"/><arg type="s" direction="in"/></method>
<method name="UnregisterAgent"><arg type="o" direction="in"/></method></interface>
<interface name="org.freedesktop.DBus.Properties"><method name="Set"><arg type="s" direction="in"/>
<arg type="s" direction="in"/><arg type="v" direction="in"/></method></interface>
<interface name="org.bluez.Device1"><method name="Pair"/><method name="CancelPairing"/>
<method name="Connect"/><method name="Disconnect"/></interface></node>"""
NODE = Gio.DBusNodeInfo.new_for_xml(XML)
state = {"Paired": False, "Connected": False, "Trusted": False}
agent, pending = {}, []


def objects():
    text = lambda value: GLib.Variant("s", value)
    return GLib.Variant("(a{oa{sa{sv}}})", ({
        ADAPTER: {"org.bluez.Adapter1": {"Powered": GLib.Variant("b", True)}},
        DEVICE: {"org.bluez.Device1": {
            "Address": text("AA:BB:CC:00:11:22"), "Alias": text("Example Keyboard"),
            **{name: GLib.Variant("b", value) for name, value in state.items()}}}},))


def finish(error=None):
    if pending:
        invocation = pending.pop()
        if error:
            invocation.return_dbus_error(f"org.bluez.Error.{error}", error)
        else:
            state["Paired"] = True
            invocation.return_value(None)
    return False


def ask(bus, method, arguments, accept):
    def answered(source, result):
        try:
            value = source.call_finish(result).unpack()
        except GLib.Error as exc:
            name = Gio.DBusError.get_remote_error(exc) or ""
            return finish("AuthenticationCanceled" if name.endswith("Canceled")
                          else "AuthenticationRejected")
        return finish(None if accept(value) else "AuthenticationFailed")

    bus.call(agent["owner"], agent["path"], "org.bluez.Agent1", method, arguments, None,
             Gio.DBusCallFlags.NONE, 20000, None, answered)


def pair(bus, sender):
    if agent.get("owner") != sender:
        return finish("AuthenticationFailed")
    if MODE == "pin":
        ask(bus, "RequestPinCode", GLib.Variant("(o)", (DEVICE,)), lambda v: v == ("1234",))
    elif MODE == "passkey":
        ask(bus, "RequestPasskey", GLib.Variant("(o)", (DEVICE,)), lambda v: v == (4711,))
    elif MODE == "confirm":
        ask(bus, "RequestConfirmation", GLib.Variant("(ou)", (DEVICE, 42042)), lambda v: True)
    elif MODE == "stranger":
        ask(bus, "RequestConfirmation", GLib.Variant("(ou)", (ADAPTER + "/dev_FF", 1)),
            lambda v: True)
    elif MODE in ("show", "show-wait"):
        for typed in range(3):
            bus.call(agent["owner"], agent["path"], "org.bluez.Agent1", "DisplayPasskey",
                     GLib.Variant("(ouq)", (DEVICE, 987, typed)), None,
                     Gio.DBusCallFlags.NONE, 5000, None, None)
        if MODE == "show":
            GLib.timeout_add(300, finish)
    elif MODE == "away":
        finish("ConnectionAttemptFailed")
    else:
        finish()


def called(bus, sender, _path, _interface, method, arguments, invocation):
    if method == "GetManagedObjects":
        return invocation.return_value(objects())
    if method == "RegisterAgent":
        agent.update(owner=sender, path=arguments.unpack()[0])
    elif method == "UnregisterAgent":
        agent.clear()
    elif method == "Set":
        state["Trusted"] = arguments.unpack()[2]
    elif method == "Connect":
        state["Connected"] = True
    elif method == "Disconnect":
        state["Connected"] = False
    elif method == "CancelPairing":
        finish("AuthenticationCanceled")
    elif method == "Pair":
        pending.append(invocation)
        return pair(bus, sender)
    return invocation.return_value(None)


def acquired(bus, _name):
    for path, names in (("/", ("org.freedesktop.DBus.ObjectManager",)),
                        ("/org/bluez", ("org.bluez.AgentManager1",)),
                        (DEVICE, ("org.bluez.Device1", "org.freedesktop.DBus.Properties"))):
        for name in names:
            bus.register_object(path, NODE.lookup_interface(name), called, None, None)


Gio.bus_own_name(Gio.BusType.SYSTEM, "org.bluez", Gio.BusNameOwnerFlags.NONE, acquired,
                 lambda *_unused: print("ready", flush=True), None)
GLib.MainLoop().run()
