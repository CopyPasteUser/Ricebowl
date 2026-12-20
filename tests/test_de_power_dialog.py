"""LX3: logind Turn Off / Log Off backend for the native Luna dialogs."""
from __future__ import annotations

import io
import json
import subprocess
import unittest
from contextlib import redirect_stdout
from unittest import mock

from ricebowl import authorization, cli
from ricebowl.de import settings_backend as backend

SECRET = "SECRET-LOGIND-DETAIL"


class FakeLogind:
    """Records every argv; answers ``Can*`` from a table, mutations by mode."""

    def __init__(self, can=None, fail=None, stderr=b"", timeout=None):
        self.can = {"CanSuspend": "yes", "CanPowerOff": "yes", "CanReboot": "yes",
                    "CanHibernate": "yes", **(can or {})}
        self.fail, self.stderr, self.timeout = fail, stderr, timeout
        self.calls: list[str] = []

    def __call__(self, argv, **kwargs):
        name = argv[0].rsplit("/", 1)[-1]
        if name == "busctl":
            method = argv[7]
            self.calls.append(" ".join([method, *argv[8:]]))
            assert argv[1:7] == ["--system", argv[2], "call", "org.freedesktop.login1",
                                 "/org/freedesktop/login1", "org.freedesktop.login1.Manager"]
            if method == self.timeout:
                raise subprocess.TimeoutExpired(argv, kwargs["timeout"])
            if method in self.can:
                return mock.Mock(returncode=0, stdout=f's "{self.can[method]}"\n'.encode(),
                                 stderr=b"")
            if method == self.fail:
                return mock.Mock(returncode=1, stdout=b"", stderr=self.stderr)
            return mock.Mock(returncode=0, stdout=b"", stderr=b"")
        self.calls.append(" ".join([name, *argv[1:]]))
        return mock.Mock(returncode=0, stdout=b"", stderr=b"")


class PowerBackendTests(unittest.TestCase):
    def run_with(self, fake, func, *args, nested="0", **kwargs):
        with mock.patch.object(backend.shutil, "which",
                               side_effect=lambda name: "/usr/bin/" + name), \
             mock.patch.object(backend.subprocess, "run", side_effect=fake), \
             mock.patch.dict(backend.os.environ, {"RICEBOWL_DE_NESTED": nested}):
            return func(*args, **kwargs)

    def test_can_answers_map_to_enabled_needs_auth_and_disabled(self):
        fake = FakeLogind(can={"CanSuspend": "yes", "CanPowerOff": "challenge",
                               "CanReboot": "no", "CanHibernate": "na"})
        report = self.run_with(fake, backend.power_query)
        self.assertFalse(report["nested"])
        actions = report["actions"]
        self.assertEqual(actions["suspend"], {"state": "enabled", "logind": "yes", "reason": None})
        self.assertEqual(actions["poweroff"]["state"], "needs-auth")
        self.assertEqual(actions["reboot"], {"state": "disabled", "logind": "no",
                                             "reason": "not-permitted"})
        self.assertEqual(actions["hibernate"]["reason"], "not-supported")

    def test_query_calls_only_can_methods_never_a_power_method(self):
        fake = FakeLogind()
        self.run_with(fake, backend.power_query)
        self.assertEqual(fake.calls, ["CanSuspend", "CanPowerOff", "CanReboot", "CanHibernate"])

    def test_query_reports_unreadable_timeout_and_missing_busctl_honestly(self):
        fake = FakeLogind(can={"CanSuspend": "maybe"}, timeout="CanReboot")
        actions = self.run_with(fake, backend.power_query)["actions"]
        self.assertEqual(actions["suspend"]["state"], "disabled")
        self.assertEqual(actions["suspend"]["reason"], "unavailable")
        self.assertEqual(actions["reboot"]["reason"], "timeout")
        with mock.patch.object(backend.shutil, "which", return_value=None), \
             mock.patch.object(backend.subprocess, "run") as run, \
             mock.patch.dict(backend.os.environ, {"RICEBOWL_DE_NESTED": "0"}):
            actions = backend.power_query()["actions"]
        run.assert_not_called()
        self.assertTrue(all(a == {"state": "disabled", "logind": None, "reason": "unavailable"}
                            for a in actions.values()))

    def test_nested_disables_every_action_without_dbus(self):
        with mock.patch.object(backend.subprocess, "run") as run:
            with mock.patch.dict(backend.os.environ, {"RICEBOWL_DE_NESTED": "1"}):
                report = backend.power_query()
                for action in ("suspend", "poweroff", "reboot", "hibernate"):
                    with self.assertRaisesRegex(backend.SettingsError, "nested"):
                        backend.power_action(action)
                with self.assertRaisesRegex(backend.SettingsError, "nested"):
                    backend.log_off(play=mock.Mock())
            with mock.patch.dict(backend.os.environ, {"RICEBOWL_DE_NESTED": "0"}):
                self.assertTrue(backend.power_query(nested=True)["nested"])
        run.assert_not_called()
        self.assertTrue(report["nested"])
        self.assertEqual({a["reason"] for a in report["actions"].values()}, {"nested"})

    def test_each_action_rechecks_can_then_calls_exactly_its_interactive_method(self):
        for action, method in (("poweroff", "PowerOff"), ("reboot", "Reboot")):
            fake = FakeLogind()
            self.run_with(fake, backend.power_action, action)
            self.assertEqual(fake.calls, [f"Can{method}", f"{method} b true"])
        fake = FakeLogind()
        self.run_with(fake, backend.power_action, "suspend")
        self.assertEqual(fake.calls, ["CanSuspend", "swaylock -f", "Suspend b true"])
        fake = FakeLogind()
        self.run_with(fake, backend.power_action, "hibernate")
        self.assertEqual(fake.calls, ["CanHibernate", "swaylock -f", "Hibernate b true"])

    def test_challenge_is_allowed_but_no_and_na_never_reach_the_method(self):
        fake = FakeLogind(can={"CanPowerOff": "challenge"})
        self.run_with(fake, backend.power_action, "poweroff")
        self.assertEqual(fake.calls[-1], "PowerOff b true")
        for answer in ("no", "na"):
            fake = FakeLogind(can={"CanReboot": answer, "CanSuspend": answer})
            for action in ("reboot", "suspend"):
                with self.assertRaisesRegex(backend.SettingsError, "nothing was changed"):
                    self.run_with(fake, backend.power_action, action)
            self.assertEqual(fake.calls, ["CanReboot", "CanSuspend"])
        # Hibernate is offered only for a plain "yes".
        fake = FakeLogind(can={"CanHibernate": "challenge"})
        with self.assertRaises(backend.SettingsError):
            self.run_with(fake, backend.power_action, "hibernate")
        self.assertEqual(fake.calls, ["CanHibernate"])

    def test_denial_is_typed_and_leaks_no_service_text(self):
        fake = FakeLogind(fail="PowerOff",
                          stderr=b"Call failed: Interactive authentication required. "
                          + SECRET.encode())
        with self.assertRaises(backend.SettingsDenied) as caught:
            self.run_with(fake, backend.power_action, "poweroff")
        self.assertEqual(str(caught.exception), authorization.DENIED_MESSAGE)
        self.assertNotIn(SECRET, str(caught.exception))
        self.assertEqual(fake.calls, ["CanPowerOff", "PowerOff b true"])

    def test_timeout_and_generic_failure_are_honest_and_not_retried(self):
        fake = FakeLogind(timeout="Reboot")
        with self.assertRaises(backend.PowerTimeout):
            self.run_with(fake, backend.power_action, "reboot")
        self.assertEqual(fake.calls, ["CanReboot", "Reboot b true"])
        fake = FakeLogind(fail="Reboot", stderr=b"Connection timed out")
        with self.assertRaises(backend.PowerTimeout):
            self.run_with(fake, backend.power_action, "reboot")
        fake = FakeLogind(fail="Suspend", stderr=b"Failed to connect " + SECRET.encode())
        with self.assertRaises(backend.SettingsError) as caught:
            self.run_with(fake, backend.power_action, "suspend")
        self.assertNotIsInstance(caught.exception, backend.SettingsDenied)
        self.assertNotIn(SECRET, str(caught.exception))
        self.assertEqual(fake.calls, ["CanSuspend", "swaylock -f", "Suspend b true"])

    def test_failed_lock_never_reaches_suspend(self):
        fake = FakeLogind()

        def locked_fails(argv, **kwargs):
            if argv[0].endswith("swaylock"):
                fake.calls.append("swaylock -f")
                return mock.Mock(returncode=1)
            return fake(argv, **kwargs)

        with self.assertRaisesRegex(backend.SettingsError, "lock failed"):
            self.run_with(locked_fails, backend.power_action, "suspend")
        self.assertEqual(fake.calls, ["CanSuspend", "swaylock -f"])

    def test_unknown_action_is_rejected_without_any_call(self):
        with mock.patch.object(backend.subprocess, "run") as run:
            for action in ("shutdown", "PowerOff", "", "suspend;reboot"):
                with self.assertRaisesRegex(backend.SettingsError, "Unsupported"):
                    backend.power_action(action)
        run.assert_not_called()

    def test_log_off_plays_optional_chime_then_exits_labwc(self):
        order = []
        play = mock.Mock(side_effect=lambda event, which: order.append("chime " + event))

        def run(argv, **_kw):
            order.append(" ".join(argv))
            return mock.Mock(returncode=0)

        with mock.patch.object(backend.subprocess, "run", side_effect=run), \
             mock.patch.dict(backend.os.environ, {"RICEBOWL_DE_NESTED": "0", "LABWC_PID": "4242"}):
            backend.log_off(which=lambda name: "/usr/bin/" + name, play=play)
        self.assertEqual(order, ["chime logout", "/usr/bin/labwc --exit"])
        for pid in ("", "1", "abc"):
            with mock.patch.object(backend.subprocess, "run") as never, \
                 mock.patch.dict(backend.os.environ, {"RICEBOWL_DE_NESTED": "0",
                                                      "LABWC_PID": pid}):
                with self.assertRaisesRegex(backend.SettingsError, "labwc-managed"):
                    backend.log_off(play=play)
            never.assert_not_called()

    def test_log_off_chime_respects_the_sounds_preference(self):
        from ricebowl.de import luna_sounds
        spawn = mock.Mock()
        self.assertFalse(luna_sounds.play("logoff", which=lambda n: "/usr/bin/" + n,
                                          spawn=spawn, is_enabled=lambda: False))
        spawn.assert_not_called()


class PowerCliTests(unittest.TestCase):
    def cli(self, *argv):
        out = io.StringIO()
        with redirect_stdout(out):
            code = cli.main(["de", "power", *argv])
        return code, json.loads(out.getvalue())

    def test_query_and_action_emit_fixed_json(self):
        with mock.patch.object(backend, "power_query",
                               return_value={"nested": True, "actions": {}}) as query:
            code, report = self.cli("--query")
        self.assertEqual((code, report["ok"], report["power_version"]), (0, True, 1))
        query.assert_called_once_with(nested=False)
        with mock.patch.object(backend, "power_action") as action:
            code, report = self.cli("--action", "reboot")
        action.assert_called_once_with("reboot", nested=False, force=False)
        self.assertEqual(report, {"power_version": 1, "ok": True, "action": "reboot"})
        with mock.patch.object(backend, "log_off") as log_off:
            self.cli("--action", "log-off", "--nested")
        log_off.assert_called_once_with(nested=True, force=False)

    def test_errors_have_codes(self):
        for error, code in ((backend.SettingsDenied(), "denied"),
                            (backend.PowerTimeout("slow"), "timeout"),
                            (backend.SettingsError("disabled in nested previews"), "nested"),
                            (backend.SettingsError("logind refused"), "failed")):
            with mock.patch.object(backend, "power_action", side_effect=error):
                status, report = self.cli("--action", "poweroff")
            self.assertEqual((status, report["ok"], report["error"]["code"]), (2, False, code))

    def test_query_and_action_are_exclusive_and_power_only(self):
        with mock.patch.object(backend, "power_action") as action, \
             mock.patch.object(backend, "power_query") as query:
            for argv in (["de", "power"], ["de", "power", "--query", "--action", "reboot"],
                         ["de", "check", "--action", "reboot"]):
                with redirect_stdout(io.StringIO()):
                    try:
                        code = cli.main(argv)
                    except (ValueError, SystemExit):
                        code = 2
                self.assertNotEqual(code, 0, argv)
        action.assert_not_called()
        query.assert_not_called()


if __name__ == "__main__":
    unittest.main()
