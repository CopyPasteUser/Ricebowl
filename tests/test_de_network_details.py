"""Forget, hidden networks and IP/DNS go through nmcli and are checked afterwards."""

import unittest
from unittest import mock

from ricebowl.de import network_details as net, network_enrollment
from ricebowl.de import settings_backend as backend

WIFI = "11111111-2222-3333-4444-555555555555"
VPN = "99999999-2222-3333-4444-555555555555"
AUTO = net.Settings()


class FakeManager:
    """The parts of NetworkManager these functions talk to."""

    def __init__(self):
        self.fields = {"connection.type": "802-11-wireless", "connection.autoconnect": "yes",
                       "ipv4.method": "auto", "ipv4.addresses": "", "ipv4.gateway": "",
                       "ipv4.dns": "", "ipv4.ignore-auto-dns": "no", "ipv6.method": "auto",
                       "ipv6.dns": "", "ipv6.ignore-auto-dns": "no"}
        self.profiles = [
            {"uuid": WIFI, "kind": "802-11-wireless", "name": "Home", "device": "wlan0",
             "active": True},
            {"uuid": VPN, "kind": "vpn", "name": "Work", "device": "", "active": False}]
        self.calls = []
        self.dead_gateway = None

    def run(self, *args, mutate=False):
        self.calls.append(args)
        if args[:2] == ("con", "delete"):
            self.profiles = [item for item in self.profiles if item["uuid"] != args[3]]
        elif args[:2] == ("con", "modify"):
            pairs = args[4:]
            self.fields.update(zip(pairs[::2], pairs[1::2]))
        elif args[:2] == ("con", "up"):
            if self.dead_gateway and self.fields["ipv4.gateway"] == self.dead_gateway:
                raise backend.SettingsError("activation failed")
        elif "device" in args and "show" in args:
            return ("GENERAL.HWADDR:AA:BB:CC:00:11:22\nCAPABILITIES.SPEED:unknown\n"
                    "IP4.ADDRESS[1]:192.168.1.5/24\nIP4.GATEWAY:192.168.1.1\n"
                    "IP4.DNS[1]:192.168.1.1\nIP4.DNS[2]:9.9.9.9\nIP6.ADDRESS[1]:fe80::1/64\n"
                    "IP6.GATEWAY:\n")
        elif "status" in args:
            return "wlan0:wifi:connected\neth0:ethernet:unavailable\neth1:ethernet:connected\n"
        elif "-g" in args:
            return "\n".join(self.fields[name] for name in args[3].split(",")) + "\n"
        return ""


class NetworkDetailsTests(unittest.TestCase):
    def setUp(self):
        self.manager = FakeManager()
        self.enterContext(mock.patch.object(backend, "_nmcli_profile", self.manager.run))
        self.enterContext(mock.patch.object(backend, "connection_profiles",
                                            lambda: self.manager.profiles))

    def changes(self):
        return [call for call in self.manager.calls if call[:2] == ("con", "modify")]

    def test_forget_removes_exactly_the_reviewed_profile(self):
        with self.assertRaisesRegex(backend.SettingsError, "changed"):
            net.forget(WIFI, name="Neighbour")
        self.assertEqual(self.manager.calls, [])
        net.forget(WIFI, name="Home")
        self.assertEqual(self.manager.calls, [("con", "delete", "uuid", WIFI)])
        with self.assertRaisesRegex(backend.SettingsError, "changed"):
            net.forget(WIFI, name="Home")
        with self.assertRaises(backend.SettingsError):
            net.forget("Home", name="Home")

    def test_forget_reports_a_profile_that_stays(self):
        with mock.patch.object(backend, "_nmcli_profile", return_value=""):
            with self.assertRaisesRegex(backend.SettingsError, "could not be removed"):
                net.forget(WIFI, name="Home")

    def test_a_hidden_network_gets_its_password_on_stdin_only(self):
        with mock.patch.object(backend, "wifi_state", return_value=True), \
                mock.patch.object(network_enrollment, "_run") as run:
            net.connect_hidden("Attic", "correct horse")
            self.assertEqual(run.call_args.args,
                             ("--ask", "device", "wifi", "connect", "Attic", "hidden", "yes"))
            self.assertEqual(run.call_args.kwargs["secret"], "correct horse\n")
            net.connect_hidden("Open attic")
            self.assertNotIn("--ask", run.call_args.args)
            self.assertNotIn("secret", run.call_args.kwargs)
            run.reset_mock()
            for name, password in (("", ""), ("-x", ""), ("a\nb", ""), ("ä" * 17, ""),
                                   ("Attic", "short"), ("Attic", "with\nnewline")):
                with self.assertRaises(backend.SettingsError):
                    net.connect_hidden(name, password)
            run.assert_not_called()
            run.side_effect = backend.SettingsError("raw")
            with self.assertRaisesRegex(backend.SettingsError, "name and password"):
                net.connect_hidden("Attic", "correct horse")
        with mock.patch.object(backend, "wifi_state", return_value=False):
            with self.assertRaisesRegex(backend.SettingsError, "Turn Wi-Fi on"):
                net.connect_hidden("Attic")

    def test_details_show_what_is_really_in_use(self):
        found = net.details(WIFI)
        self.assertEqual(found.settings, AUTO)
        self.assertTrue(found.editable)
        self.assertEqual(dict(found.current), {
            "IPv4 address": "192.168.1.5/24", "Gateway": "192.168.1.1",
            "DNS servers": "192.168.1.1, 9.9.9.9", "IPv6 address": "fe80::1/64",
            "Hardware address": "AA:BB:CC:00:11:22"})
        self.assertFalse(net.details(VPN).editable)
        self.assertEqual(net.details(VPN).current, ())
        self.manager.fields["ipv4.addresses"] = "10.0.0.2/8, 10.0.0.3/8"
        self.assertFalse(net.details(WIFI).editable)

    def test_wrong_entries_are_named(self):
        for values, message in (
                ({"address": "192.168.1.20"}, "prefix"),
                ({"address": "192.168.1.0/24"}, "cannot be used"),
                ({"address": "127.0.0.1/8"}, "cannot be used"),
                ({"address": "192.168.1.20/24", "gateway": "router"}, "gateway"),
                ({"address": "192.168.1.20/24", "gateway": "10.0.0.1"}, "same network"),
                ({"address": "192.168.1.20/24", "gateway": "192.168.1.20"}, "another address"),
                ({"address": "192.168.1.20/24", "dns": "dns.example"}, "DNS servers"),
                ({"address": "192.168.1.20/24", "dns": "9.9.9.9 9.9.9.9"}, "different")):
            with self.subTest(values), self.assertRaisesRegex(backend.SettingsError, message):
                net.parse_settings(**{"manual": True, "address": "", "gateway": "", "dns": "",
                                      **values})
        self.assertEqual(net.parse_settings(manual=False, address="nonsense", gateway="x",
                                            dns=" 9.9.9.9; 2620:fe::fe "),
                         net.Settings(dns=("9.9.9.9", "2620:fe::fe")))

    def test_a_fixed_address_is_stored_and_used_at_once(self):
        wanted = net.parse_settings(manual=True, address="192.168.1.20/24",
                                    gateway="192.168.1.1", dns="9.9.9.9, 2620:fe::fe")
        self.assertEqual(net.apply(WIFI, wanted, expected=AUTO).settings, wanted)
        self.assertEqual(self.manager.fields["ipv4.ignore-auto-dns"], "yes")
        self.assertEqual(self.manager.fields["ipv6.dns"], "2620:fe::fe")
        self.assertIn(("con", "up", "uuid", WIFI), self.manager.calls)
        # And back to automatic: nothing of the fixed address stays behind.
        net.apply(WIFI, AUTO, expected=wanted)
        self.assertEqual({self.manager.fields[name] for name in (
            "ipv4.addresses", "ipv4.gateway", "ipv4.dns", "ipv6.dns")}, {""})
        self.assertEqual(self.manager.fields["ipv4.ignore-auto-dns"], "no")

    def test_settings_that_do_not_connect_are_taken_back(self):
        before = dict(self.manager.fields)
        self.manager.dead_gateway = "192.168.1.99"
        wanted = net.parse_settings(manual=True, address="192.168.1.20/24",
                                    gateway="192.168.1.99", dns="")
        with self.assertRaisesRegex(backend.SettingsError, "old ones are back"):
            net.apply(WIFI, wanted, expected=AUTO)
        self.assertEqual(self.manager.fields, before)

    def test_a_stale_dialog_changes_nothing(self):
        with self.assertRaisesRegex(backend.SettingsError, "changed"):
            net.apply(WIFI, AUTO, expected=net.Settings(dns=("1.1.1.1",)))
        self.assertEqual(self.changes(), [])

    def test_the_cable_state_is_reported(self):
        self.assertEqual(net.wired_devices(),
                         (("eth0", "No cable connected"), ("eth1", "Connected")))


if __name__ == "__main__":
    unittest.main()
