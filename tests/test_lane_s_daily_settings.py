"""Lane S daily settings backends, driven by fakes (no real network, power or CUPS)."""
import unittest
from types import SimpleNamespace
from unittest import mock

from ricebowl.de import audio_devices, daily_settings as ds, settings
from ricebowl.de.settings_backend import SettingsDenied, SettingsError


def completed(out="", err="", code=0):
    return SimpleNamespace(returncode=code, stdout=out.encode(), stderr=err.encode())


class Fake:
    """Routes ``subprocess.run`` argv (after the tool name) to canned replies."""

    def __init__(self, replies):
        self.replies, self.calls = replies, []

    def __call__(self, argv, **_kw):
        key = " ".join(argv[1:])
        self.calls.append(key)
        reply = self.replies[key]
        return reply(key) if callable(reply) else reply


def patched(fake, tools=("apt-get", "lpstat", "lpoptions", "localectl")):
    return (mock.patch.object(ds.shutil, "which",
                              lambda name: "/usr/bin/" + name if name in tools else None),
            mock.patch.object(ds.subprocess, "run", fake))


class UpdatesTests(unittest.TestCase):
    APT = ("Reading package lists...\nInst libfoo [1.0] (1.1 Debian:stable [amd64])\n"
           "Inst bar (2.0 Debian:stable [all])\nConf libfoo (1.1 x)\n")

    def test_pending_packages_parsed_and_tool_reported(self):
        fake = Fake({"-s -o Debug::NoLocking=true upgrade": completed(self.APT)})
        a, b = patched(fake, ("apt-get", "mintupdate"))
        with a, b:
            info = ds.updates_snapshot()
        self.assertEqual(info["count"], 2)
        self.assertEqual(info["packages"][0], {"name": "libfoo", "old": "1.0", "new": "1.1"})
        self.assertEqual(info["tool"], "mintupdate")

    def test_missing_apt_is_unavailable(self):
        a, b = patched(Fake({}), ())
        with a, b, self.assertRaisesRegex(SettingsError, "not installed"):
            ds.updates_snapshot()

    def test_open_without_tool_refuses_and_with_tool_uses_fixed_argv(self):
        with self.assertRaises(SettingsError):
            ds.open_update_tool(which=lambda n: None)
        popen = mock.Mock()
        self.assertEqual(ds.open_update_tool(
            which=lambda n: n if n == "gnome-software" else None, popen=popen), "gnome-software")
        self.assertEqual(popen.call_args[0][0], ["gnome-software", "--mode=updates"])


class PrintersTests(unittest.TestCase):
    def replies(self, scheduler="scheduler is running", default="Office"):
        state = {"default": default}

        def lpstat_d(_):
            return completed("system default destination: %s\n" % state["default"]
                             if state["default"] else "no system default destination\n")
        return state, {
            "-r": completed(scheduler + "\n"),
            "-p": completed("printer Office is idle.  enabled since Mon\n"
                            "printer Lab disabled since Mon -\n"),
            "-d": lpstat_d,
            "-d Lab": lambda _: state.update(default="Lab") or completed()}

    def test_queues_default_and_unavailable_state(self):
        _state, replies = self.replies()
        a, b = patched(Fake(replies))
        with a, b:
            info = ds.printers_snapshot()
        self.assertEqual([(p["name"], p["status"]) for p in info["printers"]],
                         [("Office", "idle"), ("Lab", "disabled")])
        self.assertEqual(info["default"], "Office")
        _state, replies = self.replies("scheduler is not running")
        a, b = patched(Fake(replies))
        with a, b, self.assertRaisesRegex(SettingsError, "CUPS"):
            ds.printers_snapshot()
        a, b = patched(Fake({}), ())
        with a, b, self.assertRaisesRegex(SettingsError, "not installed"):
            ds.printers_snapshot()

    def test_default_change_is_verified_and_rejects_stale_or_unknown(self):
        _state, replies = self.replies()
        fake = Fake(replies)
        a, b = patched(fake)
        with a, b:
            self.assertEqual(ds.set_default_printer("Lab", expected="Office"), "Lab")
            self.assertIn("-d Lab", fake.calls)
            with self.assertRaisesRegex(SettingsError, "changed"):
                ds.set_default_printer("Office", expected="Office")
            with self.assertRaisesRegex(SettingsError, "no longer"):
                ds.set_default_printer("Nope", expected="Lab")
            with self.assertRaises(SettingsError):
                ds.set_default_printer("Lab; rm -rf", expected="Lab")

    def test_unverified_write_is_reported(self):
        _state, replies = self.replies()
        replies["-d Lab"] = completed()  # the write "succeeds" but readback differs
        a, b = patched(Fake(replies))
        with a, b, self.assertRaisesRegex(SettingsError, "verification"):
            ds.set_default_printer("Lab", expected="Office")


class RegionTests(unittest.TestCase):
    STATUS = ("   System Locale: LANG=de_DE.UTF-8\n       VC Keymap: de\n"
              "      X11 Layout: de\n     X11 Variant: nodeadkeys\n")

    def replies(self):
        state = {"layout": "de"}

        def status(_):
            return completed(self.STATUS.replace("X11 Layout: de",
                                                 "X11 Layout: " + state["layout"]))
        return state, {
            "status --no-pager": status,
            "list-x11-keymap-layouts --no-pager": completed("de\nus\nfr\nbad!\n"),
            "set-x11-keymap us": lambda _: state.update(layout="us") or completed(),
            "set-x11-keymap fr": completed(err="Interactive authentication required\n",
                                           code=1)}

    def test_snapshot_reads_locale_and_layout(self):
        _s, replies = self.replies()
        a, b = patched(Fake(replies))
        with a, b:
            info = ds.region_snapshot()
            layouts = ds.keyboard_layouts()
        self.assertEqual(info["system_locale"], "de_DE.UTF-8")
        self.assertEqual((info["layout"], info["variant"]), ("de", "nodeadkeys"))
        self.assertEqual(layouts, ("de", "fr", "us"))

    def test_layout_write_readback_stale_unknown_and_denied(self):
        state, replies = self.replies()
        a, b = patched(Fake(replies))
        with a, b:
            with self.assertRaises(SettingsError):
                ds.set_keyboard_layout("zz", expected="de")
            with self.assertRaisesRegex(SettingsError, "changed"):
                ds.set_keyboard_layout("us", expected="fr")
            with self.assertRaises(SettingsDenied):
                ds.set_keyboard_layout("fr", expected="de")
            self.assertEqual(state["layout"], "de")
            self.assertEqual(ds.set_keyboard_layout("us", expected="de"), "us")
            self.assertEqual(state["layout"], "us")

    def test_localectl_missing_is_unavailable(self):
        a, b = patched(Fake({}), ())
        with a, b, self.assertRaisesRegex(SettingsError, "not installed"):
            ds.region_snapshot()


class UsersTests(unittest.TestCase):
    def test_snapshot_and_password_terminal(self):
        info = ds.users_snapshot()
        self.assertTrue(info["user"] and isinstance(info["groups"], list))
        popen = mock.Mock()
        self.assertEqual(ds.change_password(
            which=lambda n: n if n in ("passwd", "foot") else None, popen=popen), "foot")
        self.assertEqual(popen.call_args[0][0], ["foot", "passwd"])
        with self.assertRaises(SettingsError):
            ds.change_password(which=lambda n: "passwd" if n == "passwd" else None,
                               popen=popen)
        self.assertIsNone(ds.password_command(lambda n: None))


class MasterVolumeTests(unittest.TestCase):
    def server(self, level=40, mute="no"):
        state = {"v": level, "m": mute}

        def run(*args):
            if args[0] in ("get-default-sink", "get-default-source"):
                return "alsa_output.x\n" if "sink" in args[0] else "alsa_input.x\n"
            if args[0].startswith("get") and args[0].endswith("-volume"):
                return f"Volume: front-left: 1 /  {state['v']}% / -9 dB\n"
            if args[0].startswith("get") and args[0].endswith("-mute"):
                return f"Mute: {state['m']}\n"
            if args[0].endswith("-volume"):
                state["v"] = int(args[2].rstrip("%"))
                return ""
            if args[0].endswith("-mute"):
                state["m"] = "yes" if args[2] == "1" else "no"
                return ""
            raise AssertionError(args)
        return state, run

    def test_levels_set_and_readback(self):
        _state, run = self.server()
        with mock.patch.object(audio_devices, "_run", run):
            self.assertEqual(audio_devices.default_levels()["output"],
                             {"name": "alsa_output.x", "volume": 40, "mute": False})
            self.assertEqual(
                audio_devices.set_default_level("sink", 70, expected=40)["volume"], 70)
            with self.assertRaises(audio_devices.AudioDeviceError):
                audio_devices.set_default_level("sink", 10, expected=40)
            with self.assertRaises(audio_devices.AudioDeviceError):
                audio_devices.set_default_level("sink", 200, expected=70)
            self.assertTrue(
                audio_devices.set_default_mute("source", True, expected=False)["mute"])

    def test_unverifiable_write_is_flagged(self):
        _state, run = self.server()

        def stuck(*args):
            if args[0] == "set-sink-volume":
                return ""
            return run(*args)
        with mock.patch.object(audio_devices, "_run", stuck):
            with self.assertRaises(audio_devices.AudioDeviceError) as ctx:
                audio_devices.set_default_level("sink", 80, expected=40)
        self.assertTrue(ctx.exception.may_have_changed)

    def test_no_audio_server_is_unavailable(self):
        with mock.patch.object(audio_devices.shutil, "which", return_value=None):
            with self.assertRaisesRegex(audio_devices.AudioDeviceError, "not installed"):
                audio_devices.default_levels()


class PageModelTests(unittest.TestCase):
    def test_new_pages_are_reachable_and_in_both_catalogs(self):
        luna = {k for k, _t, _d in settings.LUNA_SECTIONS}
        classic = {k for k, _t, _d in settings.SECTIONS}
        for page in ("region", "users", "updates", "printers"):
            self.assertIn(page, luna)
            self.assertIn(page, classic)
        self.assertIn("printers", settings.luna_search_matches("printer"))
        self.assertIn("users", settings.luna_search_matches("password"))


if __name__ == "__main__":
    unittest.main()
