#!/usr/bin/python3
"""TEST FIXTURE ONLY: a fake ``org.freedesktop.login1`` on a *private* bus.

Used by ``scripts/smoke_luna_power_dialog.sh`` (LX3). It never powers
anything off: every Manager method only appends its exact name and
arguments to ``--log``. It refuses to start on the real system bus.

    fake_login1_fixture.py --address unix:path=/tmp/x/bus --log calls.log \
        --ready ready --can suspend=yes,poweroff=yes,reboot=challenge,hibernate=na \
        [--deny Reboot]
"""
from __future__ import annotations

import argparse
import sys

import gi

gi.require_version("Gio", "2.0")
from gi.repository import Gio, GLib  # noqa: E402

XML = """
<node>
  <interface name="org.freedesktop.login1.Manager">
    <method name="CanSuspend"><arg type="s" direction="out"/></method>
    <method name="CanPowerOff"><arg type="s" direction="out"/></method>
    <method name="CanReboot"><arg type="s" direction="out"/></method>
    <method name="CanHibernate"><arg type="s" direction="out"/></method>
    <method name="Suspend"><arg type="b" direction="in"/></method>
    <method name="PowerOff"><arg type="b" direction="in"/></method>
    <method name="Reboot"><arg type="b" direction="in"/></method>
    <method name="Hibernate"><arg type="b" direction="in"/></method>
  </interface>
</node>
"""
CAN = {"CanSuspend": "suspend", "CanPowerOff": "poweroff",
       "CanReboot": "reboot", "CanHibernate": "hibernate"}
REAL_SYSTEM_BUS = ("/run/dbus/system_bus_socket", "/var/run/dbus/system_bus_socket")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--address", required=True)
    parser.add_argument("--log", required=True)
    parser.add_argument("--ready", required=True)
    parser.add_argument("--can", default="")
    parser.add_argument("--deny", action="append", default=[])
    args = parser.parse_args()
    if not args.address.startswith("unix:path=") or any(
            path in args.address for path in REAL_SYSTEM_BUS):
        print("fake login1: refusing anything but a private unix:path bus", file=sys.stderr)
        return 2
    answers = {"suspend": "na", "poweroff": "na", "reboot": "na", "hibernate": "na"}
    for item in filter(None, args.can.split(",")):
        key, value = item.split("=", 1)
        answers[key] = value
    connection = Gio.DBusConnection.new_for_address_sync(
        args.address,
        Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT
        | Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION, None, None)

    def record(text: str) -> None:
        with open(args.log, "a", encoding="utf-8") as log:
            log.write(text + "\n")

    def call(_conn, _sender, _path, _iface, method, params, invocation):
        if method in CAN:
            record(method)
            invocation.return_value(GLib.Variant("(s)", (answers[CAN[method]],)))
            return
        record(f"{method} {str(params.unpack()[0]).lower()}")
        if method in args.deny:
            invocation.return_dbus_error("org.freedesktop.DBus.Error.AccessDenied",
                                         "Access denied by the LX3 test fixture")
            return
        invocation.return_value(None)

    info = Gio.DBusNodeInfo.new_for_xml(XML)
    connection.register_object("/org/freedesktop/login1", info.interfaces[0], call, None, None)
    loop = GLib.MainLoop()

    def acquired(*_):
        with open(args.ready, "w", encoding="utf-8") as ready:
            ready.write("ready\n")

    Gio.bus_own_name_on_connection(connection, "org.freedesktop.login1",
                                   Gio.BusNameOwnerFlags.NONE, acquired, lambda *_: loop.quit())
    loop.run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
