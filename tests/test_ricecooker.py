"""RiceCooker: prefs, state, scheduling and parsing (PackageKit itself is not mocked away
in production; here the transport is replaced so no packages are touched)."""
import tempfile
import unittest
from unittest import mock

from ricebowl.de import ricecooker


class RiceCookerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = {"XDG_CONFIG_HOME": self.tmp.name + "/c", "XDG_STATE_HOME": self.tmp.name + "/s",
                    "HOME": self.tmp.name}

    def tearDown(self):
        self.tmp.cleanup()

    def test_prefs_round_trip_and_validation(self):
        self.assertEqual(ricecooker.load_prefs(self.env), {"check": "daily", "notify": True})
        ricecooker.save_prefs({"check": "weekly", "notify": False}, self.env)
        self.assertEqual(ricecooker.load_prefs(self.env), {"check": "weekly", "notify": False})
        with self.assertRaises(ValueError):
            ricecooker.save_prefs({"check": "hourly"}, self.env)
        with self.assertRaises(ValueError):
            ricecooker.save_prefs({"notify": "yes"}, self.env)

    def test_check_due_follows_interval(self):
        prefs = {"check": "daily"}
        self.assertTrue(ricecooker.check_due(prefs, {"checked": None}, now=1000))
        self.assertFalse(ricecooker.check_due(prefs, {"checked": 1000}, now=1000 + 3600))
        self.assertTrue(ricecooker.check_due(prefs, {"checked": 1000}, now=1000 + 86400))
        self.assertFalse(ricecooker.check_due({"check": "never"}, {"checked": None}, now=5))

    def test_parse_and_sort_put_security_first(self):
        a = ricecooker.parse_package("zlib;1.2;amd64;main", "normal", "z")
        b = ricecooker.parse_package("openssl;3;amd64;security", "security", "o")
        c = ricecooker.parse_package("odd;1;all;main", "weird-kind", "")
        self.assertIsNone(ricecooker.parse_package("broken", "normal", ""))
        self.assertEqual(c.kind, "normal")
        self.assertEqual([u.name for u in ricecooker.sort_updates([a, c, b])], ["openssl", "odd", "zlib"])

    def test_state_and_malformed_files(self):
        ricecooker._save_state([ricecooker.parse_package("a;1;all;r", "security", "")], self.env, now=42)
        self.assertEqual(ricecooker.load_state(self.env), {"checked": 42, "count": 1, "security": 1})
        ricecooker._state_path(self.env).write_text("{not json")
        self.assertEqual(ricecooker.load_state(self.env)["checked"], None)

    def test_install_rejects_invalid_ids_before_packagekit(self):
        with self.assertRaises(ricecooker.RiceCookerError):
            ricecooker.install([], env=self.env)
        with self.assertRaises(ricecooker.RiceCookerError):
            ricecooker.install(["rm -rf /"], env=self.env)

    def test_notify_only_when_updates_wait(self):
        run = mock.Mock()
        self.assertFalse(ricecooker.notify([], which=lambda _n: "/usr/bin/notify-send", run=run))
        update = ricecooker.parse_package("a;1;all;r", "security", "")
        self.assertTrue(ricecooker.notify([update], which=lambda _n: "/usr/bin/notify-send", run=run))
        self.assertIn("--app-name=RiceCooker", run.call_args[0][0])

    def test_login_check_skips_when_not_due_and_checks_when_due(self):
        sleep = mock.Mock()
        with mock.patch.object(ricecooker, "check", return_value=[]) as check:
            ricecooker._save_state([], self.env)
            self.assertEqual(ricecooker.login_check(sleep=sleep, env=self.env), 0)
            check.assert_not_called()
            ricecooker._save_state([], self.env, now=1)
            self.assertEqual(ricecooker.login_check(sleep=sleep, env=self.env), 0)
            check.assert_called_once()
            sleep.assert_called_once()


if __name__ == "__main__":
    unittest.main()
