"""Structure and fixture tests for the SG1 WP1.2-1.7 interaction compositor smoke.

The compositor receipts themselves run in `scripts/smoke_sg1_interaction_labwc.sh`
(real labwc, needs the release binaries); these tests keep its contract from
silently eroding on machines without a compositor: syntax, stage coverage,
workflow wiring and the plain-item/`item-error` modes of the SNI fixture on a
private D-Bus session.
"""
from pathlib import Path
import re
import shutil
import subprocess
import unittest

ROOT = Path(__file__).resolve().parents[1]
SMOKE = ROOT / "scripts/smoke_sg1_interaction_labwc.sh"
PROVIDER = ROOT / "scripts/fixtures/sg1_sni_provider.py"
WORKFLOW = ROOT / ".github/workflows/riceplate-native.yml"

PLAIN_ITEM_CHECK = r"""
import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from gi.repository import Gio, GLib

provider = sys.argv[1]
service = "org.ricebowl.SNIFixture"
conn = Gio.bus_get_sync(Gio.BusType.SESSION, None)

with tempfile.TemporaryDirectory(prefix="sg1-plain-item-") as dirname:
    directory = Path(dirname)
    receipts = directory / "receipts.jsonl"
    process = subprocess.Popen(
        ["/usr/bin/python3", provider, "--no-register", "--plain",
         "--ready", str(directory / "ready"), "--receipts", str(receipts),
         "--generation", "plain"],
        stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)

    def call(path, interface, method, args, signature):
        return conn.call_sync(
            service, path, interface, method, args,
            GLib.VariantType.new(signature), Gio.DBusCallFlags.NONE, 3000, None)

    try:
        deadline = time.monotonic() + 4
        while True:
            assert process.poll() is None, process.stderr.read().decode()
            try:
                conn.call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus",
                               "org.freedesktop.DBus", "GetNameOwner",
                               GLib.Variant("(s)", (service,)),
                               GLib.VariantType.new("(s)"),
                               Gio.DBusCallFlags.NONE, 250, None)
                break
            except GLib.Error:
                assert time.monotonic() < deadline, "fixture never owned its name"
                time.sleep(.05)
        item = "org.kde.StatusNotifierItem"
        def get(name):
            return call("/StatusNotifierItem", "org.freedesktop.DBus.Properties",
                        "Get", GLib.Variant("(ss)", (item, name)), "(v)").unpack()[0]
        assert get("ItemIsMenu") is False
        try:
            get("Menu")
        except GLib.Error:
            pass
        else:
            raise AssertionError("a plain item must not advertise a DBusMenu")
        call("/StatusNotifierItem", item, "ContextMenu",
             GLib.Variant("(ii)", (1200, 750)), "()")
        call("/Control", "org.ricebowl.SNIFixtureControl", "SetMode",
             GLib.Variant("(s)", ("item-error",)), "()")
        try:
            call("/StatusNotifierItem", item, "ContextMenu",
                 GLib.Variant("(ii)", (1201, 751)), "()")
        except GLib.Error as error:
            assert "AccessDenied" in str(error), error
        else:
            raise AssertionError("item-error mode must fail the item method")
        rows = [json.loads(line) for line in receipts.read_text().splitlines()]
        calls = [r for r in rows if r["event"] == "item"]
        assert [(c["method"], c["coords"], c["mode"]) for c in calls] == [
            ("ContextMenu", [1200, 750], "normal"),
            ("ContextMenu", [1201, 751], "item-error")], calls
    finally:
        process.terminate()
        process.communicate(timeout=4)
"""


class InteractionSmokeContractTests(unittest.TestCase):
    def setUp(self):
        self.source = SMOKE.read_text(encoding="utf-8")

    def test_script_parses_and_covers_every_stage(self):
        syntax = subprocess.run(["sh", "-n", str(SMOKE)], capture_output=True,
                                text=True, check=False)
        self.assertEqual(syntax.returncode, 0, syntax.stderr)
        for stage in ("windows", "launcher", "clock", "sni", "notices", "files", "panelnav",
                      "quick", "kbfocus", "busy", "outputs"):
            self.assertIn(f"stage_{stage}() {{", self.source)
        self.assertIn("for s in windows launcher clock sni notices files panelnav quick kbfocus busy outputs; do run_stage",
                      self.source)
        self.assertNotIn("sudo ", self.source)

    def test_panelnav_stage_uses_a_real_window_and_real_keys(self):
        stage = self.source.split("stage_panelnav() {", 1)[1].split("\nrun_stage() {", 1)[0]
        for needle in (
                "foot --app-id=ricebowl-sg1-int",                 # a real toplevel is mapped
                "wtype -s 4500 -k Tab -s 300 -k Return",          # real keys after a 3 s hold
                '"$clicker" 900 748 1366 768',                    # neutral panel space
                "compositor confirmed panel keyboard focus",
                "panel keyboard focus released",
                "the panel keyboard lease was dropped by the compositor",
                "the window did not get the keyboard after the lease ended"):
            self.assertIn(needle, stage)

    def test_gap_closing_stages_use_real_input_and_real_failures(self):
        for stage, needles in {
                "quick": ('"$clicker" 151 748 1366 768',           # terminal quick-launch
                          "echo fail >\"$SG1I_QL_MODE\"",          # a helper that exits 1
                          "quick-launch files click was duplicated",
                          "$runtime/emptybin",                       # helpers really absent
                          "show-desktop did not minimize the window"),
                "kbfocus": ('"$probe" overlay exclusive',          # real focus thief
                            "a burst of neutral panel clicks",
                            "keys typed into the thief activated the panel",
                            "the panel did not recover after the focus theft"),
                "busy": ("settings_shim slow",
                         "wtype -M ctrl -k a -m ctrl -s 120 -d 30 \"$runtime/run-slow\"",
                         "notification provider helpers ran in parallel",
                         "the Notifications worker did not recover")}.items():
            body = self.source.split(f"stage_{stage}() {{", 1)[1].split("\n}\n", 1)[0]
            for needle in needles:
                self.assertIn(needle, body, f"{stage}: {needle}")

    def test_negative_paths_stay_genuine(self):
        # Real denials and real focus theft, never a unit-level stand-in.
        for needle in (
                'chmod 0000 "$fh/Desktop/03-secret.txt"',
                'chmod 0500 "$fh/Desktop"',
                'chmod 0500 "$fc/ricebowl"',
                "cannot open Luna settings page timezone: No such file",
                "cannot open Luna settings page timezone: Permission denied",
                "finished settings helper left a zombie child",
                '"$probe" overlay exclusive',
                "wtype -M logo -k a -m logo",       # labwc maximize
                "wtype -M alt -k F4 -m alt",        # labwc close request
                "kill -9 \"$plate\"",               # RicePlate transient loss
                "secondary click fell back to a provider item method",
                "--right-click 1200",
                "WLR_HEADLESS_OUTPUTS=2 labwc",
                'wlr-randr --output "$o1" --off',
                'wlr-randr --output "$o1" --scale 1.5',
                'wlr-randr --output "$o2" --off',     # a DIFFERENT output
                "hot-added output",
                'echo slow >"$SG1I_GIO_MODE"',       # trash helper still running
                "--desktop-command new-folder &",     # back-to-back requests
                'hold_modifier ctrl',                  # pointer + Ctrl via the lease
                "--right-click 75 120 2732 768",      # desktop context menu
                "--plain"):
            self.assertIn(needle, self.source, needle)

    def test_failure_notices_are_routed_exposed_and_asserted(self):
        # Every generic failure category of the shared notice surface must be
        # raised by native code outside its own definition and, except the
        # terminal/lock helpers, asserted by real pixels + AT-SPI in this smoke.
        src = ROOT / "components/riceplate-wayland/src"
        osd = (src / "osd.rs").read_text(encoding="utf-8")
        main = (src / "main.rs").read_text(encoding="utf-8")
        dnd = (src / "dnd_wayland.rs").read_text(encoding="utf-8")
        variants = re.findall(r"^\s+(\w+),$", osd[osd.index("pub enum Failure {"):
                                                  osd.index("impl Failure {")], re.M)
        # The enum, the test-only ALL table and this contract move together: a
        # new category fails here until the smoke genuinely exercises it.
        declared = int(re.search(r"ALL: \[Self; (\d+)\]", osd).group(1))
        self.assertEqual(len(variants), declared, variants)
        self.assertEqual(len(variants), 13, variants)
        for variant in variants:
            self.assertIn(f"osd::Failure::{variant}", main + dnd, variant)
        english = {
            m[0]: f"{m[1]}: {m[2]}" for m in re.findall(
                r'Self::(\w+) => \(\s*lang\.label\("([^"]+)", "[^"]+"\),\s*'
                r'lang\.label\("([^"]+)", "[^"]+"\),', osd)}
        self.assertEqual(set(english), set(variants))
        # The three notices of the drop TARGETS (a desktop icon, a task button,
        # Start) are raised only by dnd_wayland.rs; the generic loop below covers
        # them like every other category (pixels + AT-SPI alert), driven by the
        # real drag source in stage `notices`, in English and in German.
        drop_targets = {"DropNotHere", "DropOpen", "PinItem"}
        for variant in drop_targets:
            self.assertIn(f"osd::Failure::{variant}", dnd, variant)
        for variant, text in english.items():
            if variant != "Command":
                self.assertIn(f"'{text}'", self.source, f"{variant}: {text}")
        # German titles and values (second argument of each label pair).
        german = {
            m[0]: f"{m[1]}: {m[2]}" for m in re.findall(
                r'Self::(\w+) => \(\s*lang\.label\("[^"]+", "([^"]+)"\),\s*'
                r'lang\.label\("[^"]+", "([^"]+)"\),', osd)}
        for variant in drop_targets:
            self.assertIn(f"'{german[variant]}'", self.source, f"{variant} (de)")
        for needle in ("drop_target_notices en", "drop_target_notices de",
                       "LC_ALL=de_DE.UTF-8", "--app-id sg1-no-such-app",
                       "drop refused: nothing can be dropped here",
                       "dropped files refused: NotDesktopFile"):
            self.assertIn(needle, self.source, needle)
        # DropFiles is raised by the desktop drag-and-drop path (a refused
        # payload, a payload that cannot be read, a failing copy helper), and the
        # smoke drives all of it with a real separate drag-source client: a
        # refused symlink drop and a failing copy each paint the notice and
        # expose the alert, and a working copy raises none.
        self.assertGreaterEqual(dnd.count("osd::Failure::DropFiles"), 3)
        for needle in ('wayland_dnd_source', 'notice_drag cancelled "file://',
                       'notice_drag finished "file://', "dropped files refused: Symlink",
                       "gio copy -- ", "'Desktop: Could not copy items'",
                       "expect_no_notice"):
            self.assertIn(needle, self.source, needle)
        # The accent check must accept the plain stripe AND the Luna balloon's
        # error-red border plus red icon, and never a black-bordered status balloon.
        self.assertIn("STRIPE, BALLOON = (178, 48, 46), (204, 0, 0)", self.source)
        self.assertIn("0xffcc_0000", main)
        # The surface is the AT-SPI alert the probe looks for, never a log line.
        self.assertIn("AccessibleRole::Alert", main)
        self.assertIn("pyatspi.ROLE_NOTIFICATION",
                      (ROOT / "scripts/sg1_notice_probe.py").read_text(encoding="utf-8"))
        # Failures stay generic: no private detail is ever interpolated.
        self.assertNotIn("format!", osd[osd.index("fn notice(self"):osd.index("pub struct Notice")])

    def test_trash_in_flight_refuses_a_second_confirmed_operation(self):
        main = (ROOT / "components/riceplate-wayland/src/main.rs").read_text(encoding="utf-8")
        self.assertIn("fn trash_in_flight(&self) -> bool", main)
        body = main[main.index("fn execute_luna_dialog("):]
        self.assertLess(body.index("self.trash_in_flight()"), body.index("trash_confirmed"))
        self.assertIn("Another file operation is running", body)

    def test_workflow_filters_syntax_check_and_runs_it(self):
        workflow = WORKFLOW.read_text(encoding="utf-8")
        name = "scripts/smoke_sg1_interaction_labwc.sh"
        # push + pull_request path filters, `sh -n`, and one run step.
        self.assertEqual(workflow.count(f"- '{name}'"), 2)
        self.assertIn(f"sh -n {name}", workflow)
        self.assertEqual(workflow.count(f"sh {name}"), 1)

    def test_output_removal_closes_transient_surfaces(self):
        # Structural guard for the product fix behind WP1.8: removing an
        # output must close the Start menu (an invisible menu kept keyboard
        # focus and launched its highlighted entry on Return), the tray
        # popup and the calendar. Compositor proof: stage `outputs`.
        native = (ROOT / "components/riceplate-wayland/src/main.rs").read_text(
            encoding="utf-8")
        begin = native.index("    fn output_destroyed(")
        body = native[begin:native.index("impl SeatHandler for RicePlate", begin)]
        for needle in ("self.set_menu_visible(false, qh);",
                       "self.set_tray_popup_visible(false, qh);",
                       "self.set_calendar_visible(false, qh);",
                       # a surface on a DIFFERENT, surviving output stays open;
                       # an unresolvable host fails closed
                       ".is_none_or(|host| host == &output)"):
            self.assertIn(needle, body)
        self.assertLess(body.index("self.set_menu_visible(false, qh);"),
                        body.index("self.primary_output = None;"))

    @unittest.skipUnless(shutil.which("dbus-run-session") and
                         Path("/usr/bin/python3").exists(), "D-Bus runtime unavailable")
    def test_plain_item_fixture_has_context_menu_only_and_item_errors(self):
        check = subprocess.run(
            ["dbus-run-session", "--", "/usr/bin/python3", "-c",
             PLAIN_ITEM_CHECK, str(PROVIDER)],
            capture_output=True, text=True, timeout=35, check=False)
        self.assertEqual(check.returncode, 0,
                         f"plain-item fixture failed:\n{check.stdout}\n{check.stderr}")


if __name__ == "__main__":
    unittest.main()
