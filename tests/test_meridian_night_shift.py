import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from ricebowl.de import daily_tools, night_shift, preferences


class ArgvTests(unittest.TestCase):
    def test_manual_always_on(self):
        self.assertEqual(daily_tools.night_light_argv("wlsunset", "/b/wlsunset", 3500, None),
                         ["/b/wlsunset", "-T", "3501", "-t", "3500"])
        self.assertEqual(daily_tools.night_light_argv("gammastep", "/b/gammastep", 3500, None),
                         ["/b/gammastep", "-m", "wayland", "-O", "3500"])

    def test_custom_times(self):
        sched = {"mode": "custom", "from": "21:30", "to": "06:45"}
        argv = daily_tools.night_light_argv("wlsunset", "/b/w", 3800, sched)
        self.assertEqual(argv[1:5], ["-S", "06:45", "-s", "21:30"])
        argv = daily_tools.night_light_argv("gammastep", "/b/g", 3800, sched, Path("/run/x.conf"))
        self.assertEqual(argv, ["/b/g", "-m", "wayland", "-c", "/run/x.conf"])
        with self.assertRaises(ValueError):
            daily_tools.night_light_argv("gammastep", "/b/g", 3800, sched)

    def test_sun_times(self):
        sched = {"mode": "sun", "lat": 48.1, "lon": 11.5}
        self.assertEqual(daily_tools.night_light_argv("gammastep", "/b/g", 3800, sched),
                         ["/b/g", "-m", "wayland", "-l", "48.1000:11.5000", "-t", "6500:3800"])
        argv = daily_tools.night_light_argv("wlsunset", "/b/w", 3800, sched)
        self.assertIn("-L", argv)

    def test_gammastep_config_uses_dawn_and_dusk(self):
        text = daily_tools._gammastep_config(3800, {"mode": "custom", "from": "21:00", "to": "07:00"})
        self.assertIn("dawn-time=07:00", text)
        self.assertIn("dusk-time=21:00", text)
        self.assertIn("temp-night=3800", text)

    def test_range_checked_with_schedule(self):
        with self.assertRaises(ValueError):
            daily_tools.set_night_light(True, 1000, {"mode": "custom", "from": "21:00", "to": "07:00"})


class PrefsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        os.chmod(self.tmp.name, 0o700)
        patcher = mock.patch.object(preferences, "_directory", return_value=Path(self.tmp.name))
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(self.tmp.cleanup)

    def test_default_off_and_roundtrip(self):
        self.assertEqual(night_shift.load()["mode"], "off")
        saved = night_shift.save({"mode": "custom", "from": "22:00", "to": "06:30", "temp_k": 3200})
        self.assertEqual(night_shift.load(), saved)

    def test_sun_needs_location(self):
        with self.assertRaises(ValueError):
            night_shift.save({"mode": "sun"})
        self.assertEqual(night_shift.save({"mode": "sun", "lat": 52.5, "lon": 13.4})["lat"], 52.5)

    def test_rejects_bad_values(self):
        for bad in ({"mode": "auto"}, {"temp_k": 6000}, {"temp_k": "3500"}, {"from": "25:00"},
                    {"mode": "custom", "from": "07:00", "to": "07:00"}, {"lat": 91},
                    {"lat": True}, {"extra": 1}):
            with self.assertRaises(ValueError, msg=bad):
                night_shift.save(bad)

    def test_apply_and_restore(self):
        night_shift.save({"mode": "custom", "from": "21:00", "to": "07:00"})
        with mock.patch.object(daily_tools, "set_night_light") as setter, \
             mock.patch.object(daily_tools, "night_light_status", return_value={"active": False}):
            self.assertTrue(night_shift.restore_at_login())
            setter.assert_called_once_with(True, 3800, {"mode": "custom", "from": "21:00", "to": "07:00"})

    def test_restore_is_silent_on_failure_and_when_off(self):
        self.assertFalse(night_shift.restore_at_login())
        night_shift.save({"mode": "on"})
        with mock.patch.object(daily_tools, "set_night_light", side_effect=RuntimeError("no")), \
             mock.patch.object(daily_tools, "night_light_status", return_value={"active": False}):
            self.assertFalse(night_shift.restore_at_login())


if __name__ == "__main__":
    unittest.main()


class ToggleTests(unittest.TestCase):
    def test_toggle_stops_when_active(self):
        with mock.patch.object(daily_tools, "night_light_status", return_value={"active": True}), \
             mock.patch.object(daily_tools, "set_night_light", return_value={"active": False}) as setter:
            night_shift.toggle()
            setter.assert_called_once_with(False)

    def test_toggle_starts_manual_when_nothing_saved(self):
        with tempfile.TemporaryDirectory() as tmp:
            os.chmod(tmp, 0o700)
            with mock.patch.object(preferences, "_directory", return_value=Path(tmp)), \
                 mock.patch.object(daily_tools, "night_light_status", return_value={"active": False}), \
                 mock.patch.object(daily_tools, "set_night_light", return_value={"active": True}) as setter:
                night_shift.toggle()
                setter.assert_called_once_with(True, 3800, None)

    def test_toggle_default_3800k_reaches_gammastep_wayland(self):
        with tempfile.TemporaryDirectory() as tmp:
            os.chmod(tmp, 0o700)
            run = Path(tmp)
            seen = []

            class Proc:
                pid = 42

                def poll(self):
                    return None

                def terminate(self):
                    pass

            def fake_popen(argv, **kw):
                seen.append(argv)
                return Proc()

            with mock.patch.dict(os.environ, {"XDG_RUNTIME_DIR": str(run)}), \
                 mock.patch.object(preferences, "_directory", return_value=run), \
                 mock.patch.object(daily_tools, "night_light_backend", return_value="gammastep"), \
                 mock.patch("shutil.which", return_value="/usr/bin/gammastep"), \
                 mock.patch("subprocess.Popen", side_effect=fake_popen), \
                 mock.patch("time.sleep"):
                res = night_shift.toggle()
            self.assertTrue(res["active"])
            self.assertEqual(seen, [["/usr/bin/gammastep", "-m", "wayland", "-O", "3800"]])

    def test_gamma_unsupported_is_reported(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = Path(tmp)
            log = run / "ricebowl-nightlight.log"

            class Proc:
                pid = 1

                def poll(self):
                    return None

                def terminate(self):
                    pass

            def fake_popen(argv, **kw):
                kw["stderr"].write("Warning: Zero outputs support gamma adjustment.\n")
                kw["stderr"].flush()
                return Proc()

            with mock.patch.dict(os.environ, {"XDG_RUNTIME_DIR": tmp}), \
                 mock.patch.object(daily_tools, "night_light_backend", return_value="gammastep"), \
                 mock.patch.object(daily_tools.shutil, "which", return_value="/usr/bin/gammastep"), \
                 mock.patch.object(daily_tools.subprocess, "Popen", side_effect=fake_popen), \
                 mock.patch.object(daily_tools.time, "sleep"):
                with self.assertRaisesRegex(RuntimeError, "does not support gamma"):
                    daily_tools.set_night_light(True, 3500, None)
            self.assertFalse((run / "ricebowl-nightlight.json").exists())
