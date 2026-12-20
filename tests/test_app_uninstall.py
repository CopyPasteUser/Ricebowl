"""Uninstall from the start menus: planning, refusals and simulate parsing.
dpkg, apt-get and PackageKit are replaced; nothing is ever removed."""
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from ricebowl.de import app_uninstall as au, ui_catalog


def fake_run(owner=None, info=None, removes=(), apt_fail=False):
    """dpkg -S / dpkg-query / apt-get -s answers; any other command fails the test."""
    info = info or {}

    def run(cmd, **_kw):
        out = lambda text="", code=0, err="": subprocess.CompletedProcess(cmd, code, text, err)  # noqa: E731
        if cmd[0] == "dpkg":
            path = cmd[-1]
            return out(f"{owner}: {path}\n") if owner else out("", 1, "no path found")
        if cmd[0] == "dpkg-query":
            lines = [f"{n}|{v.get('e', '')}|{v.get('p', 'optional')}|{v.get('s', 100)}"
                     for n, v in info.items() if n in cmd[3:]]
            return out("\n".join(lines) + "\n")
        if cmd[:3] == ["apt-get", "-s", "remove"]:
            if apt_fail:
                return out("", 100, "E: Unable to locate package\n")
            pkg = cmd[-1]
            return out("".join(f"Remv {n} [1.0]\n" for n in (pkg, *removes)))
        raise AssertionError(f"unexpected command {cmd}")
    return run


class PlanTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.env = {"HOME": str(root), "XDG_DATA_HOME": str(root / "data")}
        (root / "data/applications").mkdir(parents=True)
        self.system = root / "gimp.desktop"
        self.system.write_text("[Desktop Entry]\nName=Gimp Pic\nExec=gimp\n")

    def tearDown(self):
        self.tmp.cleanup()

    def plan(self, **kw):
        return au.plan(self.system, fake_run(**kw), self.env)

    def test_owned_package_is_planned_with_size(self):
        p = self.plan(owner="gimp", info={"gimp": {"s": 2048}})
        self.assertEqual((p.kind, p.package, p.app_name, p.extras, p.size_kb),
                         ("package", "gimp", "Gimp Pic", [], 2048))

    def test_extra_packages_are_listed_and_sized(self):
        p = self.plan(owner="gimp", info={"gimp": {"s": 10}, "gimp-data": {"s": 5}},
                      removes=["gimp-data"])
        self.assertEqual((p.kind, p.extras, p.size_kb), ("package", ["gimp-data"], 15))

    def test_protected_extras_refuse(self):
        p = self.plan(owner="gimp", info={"gimp": {}, "ricebowl-core": {}}, removes=["ricebowl-core"])
        self.assertEqual(p.kind, "refused")
        self.assertIn("ricebowl-core", p.reason)

    def test_essential_or_required_extra_refuses(self):
        p = self.plan(owner="gimp", info={"gimp": {}, "libfoo": {"p": "required"}}, removes=["libfoo"])
        self.assertEqual(p.kind, "refused")

    def test_protected_packages_refuse(self):
        for pkg, extra in (("labwc", {}), ("ricebowl-wayland", {}), ("mako-notifier", {}),
                           ("bash", {"e": "yes"}), ("coreutils", {"p": "required"}),
                           ("nano", {"p": "important"})):
            p = self.plan(owner=pkg, info={pkg: extra})
            self.assertEqual(p.kind, "refused", pkg)

    def test_unowned_system_file_refuses(self):
        self.assertEqual(self.plan(owner=None).kind, "refused")

    def test_unowned_user_file_offers_deletion(self):
        user = Path(self.tmp.name) / "data/applications/mine.desktop"
        user.write_text("[Desktop Entry]\nName=Mine\n")
        p = au.plan(user, fake_run(owner=None), self.env)
        self.assertEqual((p.kind, p.app_name), ("user-file", "Mine"))
        au.delete_user_file(user)
        self.assertFalse(user.exists())

    def test_missing_or_wrong_file_refuses(self):
        self.assertEqual(au.plan(Path("/nonexistent/x.desktop"), fake_run(), self.env).kind, "refused")
        self.assertEqual(au.plan(Path("relative.desktop"), fake_run(), self.env).kind, "refused")

    def test_simulation_failure_refuses(self):
        self.assertEqual(self.plan(owner="gimp", apt_fail=True).kind, "refused")

    def test_shared_owner_is_treated_as_unowned(self):
        run = lambda cmd, **_k: subprocess.CompletedProcess(  # noqa: E731
            cmd, 0, f"a, b: {cmd[-1]}\n", "")
        self.assertIsNone(au.owning_package(self.system, run))

    def test_arch_qualified_owner_and_simulate_parsing(self):
        run = lambda cmd, **_k: subprocess.CompletedProcess(  # noqa: E731
            cmd, 0, f"gimp:amd64: {cmd[-1]}\n", "")
        self.assertEqual(au.owning_package(self.system, run), "gimp")
        out = "Remv gimp [2.10]\nRemv gimp-data:amd64 [2.10]\nInst other [1]\nConf x\n"
        sim = lambda cmd, **_k: subprocess.CompletedProcess(cmd, 0, out, "")  # noqa: E731
        self.assertEqual(au.simulate_removal("gimp", sim), ["gimp-data"])

    def test_remove_never_runs_for_refused_plans_and_german_catalog_covers_dialog(self):
        for key in ("Uninstall", "Uninstall {name}?", "{name} cannot be uninstalled",
                    "Uninstall failed", "Package: {package}"):
            self.assertIn(key, ui_catalog.GERMAN)
        with mock.patch.object(au, "_packagekit", side_effect=AssertionError("no PackageKit")):
            self.assertEqual(self.plan(owner=None).kind, "refused")


if __name__ == "__main__":
    unittest.main()
