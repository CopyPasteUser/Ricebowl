"""Luna tray notification card bridge: honest capability, DND and clear-all."""

import json
import subprocess
import unittest
from unittest import mock

from ricebowl.cli import main
from ricebowl.de import notifications
from ricebowl.de.creator_contract import describe_creator_api

ROW = {"id": 12, "summary": "Build done", "body": "ok", "app_name": "make", "urgency": "normal"}


class CardBridgeTests(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.object(notifications, "_mutation_host",
                                    return_value=("/usr/bin/makoctl", 7))
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_card_reports_active_history_and_real_dnd_state(self):
        def read(action, **_options):
            return ([dict(ROW)], False) if action == "ListNotifications" else ([], False)

        with mock.patch.object(notifications, "_read_mako", side_effect=read), \
             mock.patch.object(notifications, "_owned_mako", return_value=("makoctl", 7)), \
             mock.patch.object(notifications, "_modes",
                               return_value=[notifications._DND_MODE]):
            result = notifications.inspect_card()
        self.assertTrue(result["ok"])
        self.assertEqual(result["owner_pid"], 7)
        self.assertTrue(result["history_supported"])
        self.assertEqual(result["do_not_disturb"],
                         {"supported": True, "enabled": True, "code": None})
        self.assertTrue(result["read_only"])
        self.assertFalse(result["mutates_active_desktop"])
        with mock.patch.object(notifications, "_read_mako", side_effect=read), \
             mock.patch.object(notifications, "_owned_mako", return_value=("makoctl", 7)), \
             mock.patch.object(notifications, "_modes", return_value=["default"]):
            self.assertFalse(notifications.inspect_card()["do_not_disturb"]["enabled"])

    def test_old_mako_without_list_history_is_a_named_unsupported_state(self):
        def read(action, **_options):
            if action == "ListHistory":
                raise notifications.NotificationBridgeError("old", "mako_method_unsupported")
            return [dict(ROW)], False

        with mock.patch.object(notifications, "_read_mako", side_effect=read), \
             mock.patch.object(notifications, "_dnd_probe", return_value={
                 "supported": False, "enabled": None, "code": "dnd_host_unverified"}):
            result = notifications.inspect_card()
        self.assertFalse(result["history_supported"])
        self.assertEqual(result["history"], [])
        self.assertEqual(len(result["active"]), 1)
        self.assertIsNone(result["do_not_disturb"]["enabled"])

    def test_a_transient_history_failure_is_an_error_not_an_unsupported_claim(self):
        def read(action, **_options):
            if action == "ListHistory":
                raise notifications.NotificationBridgeError("flaky")
            return [], False

        with mock.patch.object(notifications, "_read_mako", side_effect=read), \
             mock.patch.object(notifications, "_dnd_probe", return_value={
                 "supported": True, "enabled": False, "code": None}):
            with self.assertRaises(notifications.NotificationBridgeError) as error:
                notifications.inspect_card()
        self.assertNotEqual(error.exception.code, "mako_method_unsupported")

    def test_unknown_method_from_busctl_maps_to_the_unsupported_code_only(self):
        unknown = subprocess.CompletedProcess(
            [], 1, b"", b"Call failed: Unknown method 'ListHistory' or interface 'fr.emersion.Mako'.")
        with mock.patch.object(notifications.shutil, "which", return_value="/usr/bin/busctl"), \
             mock.patch.object(notifications.subprocess, "run", return_value=unknown):
            with self.assertRaises(notifications.NotificationBridgeError) as error:
                notifications._read_mako("ListHistory")
        self.assertEqual(error.exception.code, "mako_method_unsupported")
        other = subprocess.CompletedProcess([], 1, b"", b"Failed to connect to bus")
        with mock.patch.object(notifications.shutil, "which", return_value="/usr/bin/busctl"), \
             mock.patch.object(notifications.subprocess, "run", return_value=other):
            with self.assertRaises(notifications.NotificationBridgeError) as error:
                notifications._read_mako("ListHistory")
        self.assertEqual(error.exception.code, "notifications_unavailable")

    def test_dnd_probe_never_raises_and_never_guesses(self):
        for code in ("dnd_session_unavailable", "dnd_host_unverified"):
            with self.subTest(code=code), mock.patch.object(
                    notifications, "_owned_mako",
                    side_effect=notifications.NotificationBridgeError("x", code)):
                self.assertEqual(notifications._dnd_probe(),
                                 {"supported": False, "enabled": None, "code": code})
        with mock.patch.object(notifications, "_owned_mako", return_value=("makoctl", 7)), \
             mock.patch.object(notifications, "_modes",
                               side_effect=notifications.NotificationBridgeError("x")):
            probe = notifications._dnd_probe()
        self.assertIsNone(probe["enabled"])
        self.assertFalse(probe["supported"])
        with mock.patch.object(notifications, "_owned_mako",
                               side_effect=[("makoctl", 7), ("makoctl", 8)]), \
             mock.patch.object(notifications, "_modes", return_value=[]):
            self.assertIsNone(notifications._dnd_probe()["enabled"])

    def test_mako_18_makoctl_without_jq_is_a_named_capability_not_a_guess(self):
        # Mako 1.8's makoctl is a shell script that exits 1 with this text when
        # jq is missing (seen on the clean CI root). Never report "off".
        missing = subprocess.CompletedProcess(
            [], 1, b"", b"/usr/bin/makoctl: jq is required to use this command\n")
        with mock.patch.object(notifications.subprocess, "run", return_value=missing):
            with self.assertRaises(notifications.NotificationBridgeError) as error:
                notifications._modes("makoctl")
        self.assertEqual(error.exception.code, "dnd_needs_jq")
        with mock.patch.object(notifications, "_owned_mako", return_value=("makoctl", 7)), \
             mock.patch.object(notifications.subprocess, "run", return_value=missing):
            self.assertEqual(notifications._dnd_probe(),
                             {"supported": False, "enabled": None, "code": "dnd_needs_jq"})
            with self.assertRaises(notifications.NotificationBridgeError) as error:
                notifications.set_dnd(True)
        self.assertEqual(error.exception.code, "dnd_needs_jq")
        other = subprocess.CompletedProcess([], 1, b"", b"boom")
        with mock.patch.object(notifications.subprocess, "run", return_value=other):
            with self.assertRaises(notifications.NotificationBridgeError) as error:
                notifications._modes("makoctl")
        self.assertNotEqual(error.exception.code, "dnd_needs_jq")

    def test_host_change_during_the_card_read_fails_closed(self):
        with mock.patch.object(notifications, "_mutation_host",
                               side_effect=[("makoctl", 7), ("makoctl", 9)]), \
             mock.patch.object(notifications, "_read_mako", return_value=([], False)), \
             mock.patch.object(notifications, "_dnd_probe", return_value={
                 "supported": True, "enabled": False, "code": None}):
            with self.assertRaises(notifications.NotificationBridgeError) as error:
                notifications.inspect_card()
        self.assertEqual(error.exception.code, "notification_host_changed")

    def test_clear_all_dismisses_only_active_via_one_fixed_command(self):
        calls = []
        reads = [([dict(ROW), dict(ROW, id=13)], False), ([], False)]

        def run(args, **_options):
            calls.append(args)
            return subprocess.CompletedProcess(args, 0, b"", b"")

        with mock.patch.object(notifications, "_read_mako", side_effect=reads), \
             mock.patch.object(notifications.subprocess, "run", side_effect=run):
            result = notifications.dismiss_all(expected_owner_pid=7)
        self.assertEqual(calls, [["/usr/bin/makoctl", "dismiss", "--all"]])
        self.assertEqual((result["cleared"], result["remaining"]), (2, 0))
        self.assertFalse(result["history_erased"])
        self.assertFalse(result["actions_replayed"])
        self.assertTrue(result["mutates_active_desktop"])

    def test_clear_all_with_nothing_active_runs_nothing(self):
        with mock.patch.object(notifications, "_read_mako",
                               return_value=([], False)), \
             mock.patch.object(notifications.subprocess, "run") as run:
            result = notifications.dismiss_all(expected_owner_pid=7)
        run.assert_not_called()
        self.assertEqual(result["cleared"], 0)
        self.assertFalse(result["mutates_active_desktop"])

    def test_clear_all_rejects_a_restarted_host_and_reports_unknown_outcomes(self):
        with mock.patch.object(notifications, "_read_mako") as read, \
             mock.patch.object(notifications.subprocess, "run") as run:
            with self.assertRaises(notifications.NotificationBridgeError) as error:
                notifications.dismiss_all(expected_owner_pid=99)
        self.assertEqual(error.exception.code, "notification_host_changed")
        read.assert_not_called()
        run.assert_not_called()
        for failure in (subprocess.TimeoutExpired("makoctl", 3),
                        subprocess.CompletedProcess([], 1, b"", b"")):
            with self.subTest(failure=type(failure).__name__), \
                 mock.patch.object(notifications, "_read_mako",
                                   return_value=([dict(ROW)], False)), \
                 mock.patch.object(
                     notifications.subprocess, "run",
                     side_effect=failure if isinstance(failure, Exception) else None,
                     return_value=failure if not isinstance(failure, Exception) else None):
                with self.assertRaises(notifications.NotificationBridgeError) as error:
                    notifications.dismiss_all(expected_owner_pid=7)
            self.assertEqual(error.exception.code, "notification_outcome_unknown")

    def test_cli_contract_for_card_and_clear(self):
        with mock.patch.object(notifications, "inspect_card",
                               return_value={"ok": True}), mock.patch("builtins.print") as out:
            self.assertEqual(main(["de", "notification-card", "--json"]), 0)
            self.assertTrue(json.loads(out.call_args.args[0])["ok"])
        with mock.patch.object(notifications, "dismiss_all",
                               return_value={"ok": True, "cleared": 1}) as clear, \
             mock.patch("builtins.print"):
            self.assertEqual(main(["de", "notification-clear",
                                   "--expected-owner-pid", "7", "--json"]), 0)
            clear.assert_called_once_with(expected_owner_pid=7)
        with mock.patch("builtins.print"):
            for argv in (["de", "notification-clear", "--json"],
                         ["de", "notification-clear", "--expected-owner-pid", "7",
                          "--snapshot-stdin", "--json"],
                         ["de", "notification-card"]):
                with self.subTest(argv=argv):
                    self.assertEqual(main(argv), 1)
        with mock.patch.object(
                notifications, "dismiss_all",
                side_effect=notifications.NotificationBridgeError("x", "notification_outcome_unknown")), \
             mock.patch("builtins.print") as out:
            self.assertEqual(main(["de", "notification-clear",
                                   "--expected-owner-pid", "7", "--json"]), 2)
            reply = json.loads(out.call_args.args[0])
        self.assertFalse(reply["read_only"])
        self.assertTrue(reply["outcome_unknown"])

    def test_creator_inventory_declares_clear_as_a_mutation(self):
        contract = describe_creator_api()
        commands = {item["command"]: item for item in contract["commands"]}
        self.assertEqual(commands["notification-clear"]["mutation_scope"], "active-user-session")
        self.assertTrue(commands["notification-clear"]["requires_explicit_user_invocation"])
        self.assertEqual(commands["notification-card"]["mutation_scope"], "none")


if __name__ == "__main__":
    unittest.main()
