"""Multi-distro package backends: detection, parsers, owners, protection, reboot checks.
Every subprocess, which() and filesystem probe is mocked; nothing is installed or removed."""
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from ricebowl.de import app_uninstall as au, package_backends as pb, ricecooker, ui_catalog


def tools(*names):
    return lambda n: f"/usr/bin/{n}" if n in names else None


def cp(cmd, out="", code=0, err=""):
    return subprocess.CompletedProcess(cmd, code, out, err)


def os_release(**kw):
    return lambda: "\n".join(f'{k}="{v}"' for k, v in kw.items())


class DetectionTests(unittest.TestCase):
    def test_matrix(self):
        cases = [
            (("dpkg", "apt-get"), {"ID": "ubuntu", "ID_LIKE": "debian"}, "apt"),
            (("pacman",), {"ID": "arch"}, "pacman"),
            (("dnf", "rpm"), {"ID": "fedora"}, "dnf"),
            (("pacman",), {"ID": "endeavouros", "ID_LIKE": "arch"}, "pacman"),
            (("dnf", "dpkg", "apt-get"), {"ID": "fedora"}, "dnf"),  # os-release breaks the tie
            (("dpkg", "pacman"), {"ID": "weird"}, "apt"),            # no hint: fixed order
            ((), {"ID": "arch"}, None),
        ]
        for present, release, expected in cases:
            with self.subTest(present=present, release=release):
                self.assertEqual(pb.system_backend(tools(*present), os_release(**release)), expected)

    def test_flatpak_is_additional_and_missing_tools_have_reasons(self):
        found = pb.detect(tools("pacman", "flatpak"), os_release(ID="arch"))
        self.assertEqual([b.name for b in found], ["pacman", "flatpak"])
        self.assertEqual(pb.detect(tools(), os_release(ID="arch")), [])
        self.assertFalse(pb.backend("dnf", tools("dnf")).usable)
        self.assertEqual(pb.backend("dnf", tools("dnf")).reason, pb.MISSING_REASONS["rpm"])

    def test_unreadable_os_release(self):
        def boom():
            raise OSError
        self.assertIsNone(pb.os_family(boom))

    def test_reasons_have_german_translations(self):
        for reason in (*pb.MISSING_REASONS.values(), pb.NO_BACKEND):
            self.assertNotEqual(ui_catalog.translate(reason, "de"), reason, reason)


class ParserTests(unittest.TestCase):
    def test_checkupdates(self):
        text = "linux 6.9.1-1 -> 6.9.2-1\nfoo 1.0-1 -> 1.1-2\nnoise\n"
        self.assertEqual(pb.parse_checkupdates(text), [("linux", "6.9.2-1"), ("foo", "1.1-2")])

    def test_dnf_check_update(self):
        text = ("\nkernel-core.x86_64   6.8.1-1.fc40   updates\n"
                "very-long-package-name-that-wraps.noarch\n"
                "                     2.0-1.fc40   fedora\n"
                "\nObsoleting Packages\nold.x86_64 1 updates\n")
        self.assertEqual(pb.parse_dnf_check_update(text), [
            ("kernel-core", "x86_64", "6.8.1-1.fc40", "updates"),
            ("very-long-package-name-that-wraps", "noarch", "2.0-1.fc40", "fedora")])

    def test_flatpak_remote_ls(self):
        text = "org.gimp.GIMP\tstable\tflathub\norg.mozilla.firefox\tstable\tflathub\nheader line\n"
        self.assertEqual(pb.parse_flatpak_updates(text), [
            ("org.gimp.GIMP", "stable", "flathub"), ("org.mozilla.firefox", "stable", "flathub")])

    def test_pacman_qi_and_dnf_remove(self):
        qi = "Name            : foo\nInstalled Size  : 2.0 MiB\n\nName : bar\nInstalled Size : 512.0 KiB\n"
        info = pb.parse_pacman_qi(qi)
        self.assertEqual(info["foo"]["size_kb"], 2048)
        self.assertEqual(info["bar"]["size_kb"], 512)
        dnf = ("Dependencies resolved.\n Package  Arch Version Repo Size\nRemoving:\n"
               " gimp x86_64 2.10 fedora 90 M\nRemoving unused dependencies:\n"
               " gegl\n   x86_64 0.4 fedora 5 M\n\nTransaction Summary\nRemove 2 Packages\n")
        self.assertEqual(pb.parse_dnf_remove(dnf), ["gimp", "gegl"])


class OwnerAndProtectionTests(unittest.TestCase):
    def test_file_owner_per_backend(self):
        path = "/usr/share/applications/gimp.desktop"
        self.assertEqual(pb.file_owner("apt", path, lambda c, **k: cp(c, f"gimp: {path}\n")), "gimp")
        self.assertEqual(pb.file_owner("pacman", path, lambda c, **k: cp(c, "gimp\n")), "gimp")
        self.assertEqual(pb.file_owner("dnf", path, lambda c, **k: cp(c, "gimp\ngimp\n")), "gimp")
        self.assertIsNone(pb.file_owner("pacman", path, lambda c, **k: cp(c, "", 1)))
        self.assertIsNone(pb.file_owner("dnf", path, lambda c, **k: cp(c, "a\nb\n")))  # shared

    def test_protected_across_backends(self):
        for name in ("base", "linux", "linux-lts", "systemd", "glibc", "pacman", "dnf", "rpm",
                     "flatpak", "ricebowl-core", "labwc", "kernel-core", "polkit"):
            self.assertTrue(pb.is_protected(name), name)
        self.assertFalse(pb.is_protected("gimp"))

    def test_flatpak_app_id_from_exports_dir(self):
        f = Path("/var/lib/flatpak/exports/share/applications/org.gimp.GIMP.desktop")
        self.assertEqual(pb.flatpak_app_id(f), ("org.gimp.GIMP", "system"))
        self.assertIsNone(pb.flatpak_app_id(Path("/usr/share/applications/gimp.desktop")))


class RebootTests(unittest.TestCase):
    def uname(self, release="6.9.1-arch1"):
        return lambda: mock.Mock(release=release)

    def test_pacman_kernel_modules_dir(self):
        seen = []
        self.assertTrue(pb.reboot_required("pacman", uname=self.uname(),
                                           isdir=lambda p: seen.append(p) or False))
        self.assertEqual(seen, ["/usr/lib/modules/6.9.1-arch1"])
        self.assertFalse(pb.reboot_required("pacman", uname=self.uname(), isdir=lambda p: True))

    def test_dnf_needs_restarting_and_apt_flag(self):
        run = lambda c, **k: cp(c, "", 1)  # noqa: E731
        self.assertTrue(pb.reboot_required("dnf", which=tools("dnf"), runner=run))
        self.assertFalse(pb.reboot_required("dnf", which=tools("dnf"), runner=lambda c, **k: cp(c, "", 0)))
        self.assertFalse(pb.reboot_required("dnf", which=tools()))
        self.assertTrue(pb.reboot_required("apt", exists=lambda p: True))
        self.assertFalse(pb.reboot_required(None))


class RiceCookerBackendTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = {"XDG_CONFIG_HOME": self.tmp.name + "/c", "XDG_STATE_HOME": self.tmp.name + "/s",
                    "HOME": self.tmp.name}
        patcher = mock.patch.object(ricecooker, "_packagekit",
                                    side_effect=ricecooker.RiceCookerError("PackageKit is not installed"))
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(self.tmp.cleanup)

    def check(self, which, runner, release):
        return ricecooker.check(env=self.env, which=which, runner=runner, release=release)

    def test_pacman_updates_via_checkupdates_only(self):
        calls = []

        def runner(cmd, **_k):
            calls.append(cmd)
            return cp(cmd, "linux 1 -> 2\n")
        ups = self.check(tools("pacman", "checkupdates"), runner, os_release(ID="arch"))
        self.assertEqual([(u.name, u.version, u.backend) for u in ups], [("linux", "2", "pacman")])
        self.assertEqual(calls, [["checkupdates"]])  # never pacman -Sy

    def test_pacman_no_updates_exit_2_is_not_an_error(self):
        self.assertEqual(self.check(tools("pacman", "checkupdates"),
                                    lambda c, **k: cp(c, "", 2), os_release(ID="arch")), [])

    def test_missing_checkupdates_reports_reason_instead_of_no_updates(self):
        with self.assertRaises(ricecooker.RiceCookerError) as ctx:
            self.check(tools("pacman"), mock.Mock(), os_release(ID="arch"))
        self.assertIn("pacman-contrib", str(ctx.exception))
        status = ricecooker.status(which=tools("pacman"), release=os_release(ID="arch"))
        self.assertIsNone(status["reason"])  # pacman usable; failure surfaces on check

    def test_nothing_installed_reason(self):
        with self.assertRaises(ricecooker.RiceCookerError) as ctx:
            self.check(tools(), mock.Mock(), os_release(ID="arch"))
        self.assertEqual(str(ctx.exception), pb.NO_BACKEND)
        self.assertEqual(ricecooker.status(which=tools(), release=os_release(ID="arch"))["reason"],
                         pb.NO_BACKEND)

    def test_apt_without_packagekit_is_unavailable_with_reason(self):
        status = ricecooker.status(which=tools("dpkg", "apt-get"), release=os_release(ID="ubuntu"))
        self.assertIn("PackageKit", status["reason"])

    def test_dnf_exit_codes(self):
        which, rel = tools("dnf", "rpm"), os_release(ID="fedora")
        ups = self.check(which, lambda c, **k: cp(c, "foo.x86_64 2.0 updates\n", 100), rel)
        self.assertEqual([(u.name, u.arch, u.repo) for u in ups], [("foo", "x86_64", "updates")])
        self.assertEqual(self.check(which, lambda c, **k: cp(c, "", 0), rel), [])
        with self.assertRaises(ricecooker.RiceCookerError):
            self.check(which, lambda c, **k: cp(c, "", 1, "Failed to download metadata"), rel)

    def test_flatpak_user_and_system(self):
        def runner(cmd, **_k):
            if "--user" in cmd:
                return cp(cmd, "org.gimp.GIMP\tstable\tflathub\n")
            return cp(cmd, "")
        ups = self.check(tools("flatpak"), runner, os_release(ID="x"))
        self.assertEqual([(u.name, u.arch, u.backend) for u in ups], [("org.gimp.GIMP", "user", "flatpak")])

    def test_install_commands(self):
        calls = []

        def runner(cmd, **_k):
            calls.append(cmd)
            return cp(cmd, "")
        which = tools("pacman", "checkupdates", "pkexec")
        result = ricecooker.install(["@pacman;linux;2;"], env=self.env, which=which, runner=runner,
                                    release=os_release(ID="arch"))
        self.assertEqual(calls[0], ["pkexec", "pacman", "-Syu", "--noconfirm"])
        self.assertIn("reboot", result)
        calls.clear()
        ricecooker.install(["@dnf;foo;2;x86_64"], env=self.env, which=tools("dnf", "rpm", "pkexec"),
                           runner=runner, release=os_release(ID="fedora"))
        self.assertEqual(calls[0], ["pkexec", "dnf", "upgrade", "-y", "--", "foo"])
        with self.assertRaises(ricecooker.RiceCookerError):
            ricecooker.install(["@dnf;--evil;2;x"], env=self.env, which=tools("dnf", "rpm", "pkexec"),
                               runner=runner)
        with self.assertRaises(ricecooker.RiceCookerError):
            ricecooker.install(["@pacman;linux;2;"], env=self.env, which=tools("pacman"), runner=runner)

    STEAMOS = staticmethod(os_release(ID="steamos", ID_LIKE="arch", VERSION_ID="3.9.10"))

    def test_steamos_uses_atomupd_never_pacman(self):
        calls = []

        def runner(cmd, **_k):
            calls.append(cmd)
            return cp(cmd, "Update available\nID: 20270105.1 - Variant: steamdeck - Version: 3.9.11\n")
        found = pb.detect(tools("pacman", "atomupd-manager", "flatpak"), self.STEAMOS)
        self.assertEqual([b.name for b in found], ["steamos", "flatpak"])
        ups = self.check(tools("pacman", "atomupd-manager"), runner, self.STEAMOS)
        self.assertEqual(calls, [["atomupd-manager", "check"]])
        self.assertEqual([(u.name, u.version, u.arch, u.backend) for u in ups],
                         [("SteamOS", "3.9.11", "20270105.1", "steamos")])
        status = ricecooker.status(which=tools("pacman", "atomupd-manager"), release=self.STEAMOS)
        self.assertIsNone(status["reason"])
        self.assertIsNone(status["aur_helper"])

    def test_steamos_up_to_date_and_failures(self):
        which = tools("pacman", "atomupd-manager")
        self.assertEqual(self.check(which, lambda c, **k: cp(c, "No update available\n"), self.STEAMOS), [])
        with self.assertRaises(ricecooker.RiceCookerError):
            self.check(which, lambda c, **k: cp(c, "", 1, "Failed to connect"), self.STEAMOS)
        with self.assertRaises(ricecooker.RiceCookerError) as ctx:
            self.check(tools("pacman"), mock.Mock(), self.STEAMOS)
        self.assertIn("atomupd-manager", str(ctx.exception))
        self.assertNotIn("pacman-contrib", str(ctx.exception))

    def test_steamos_install_and_reboot(self):
        calls = []

        def runner(cmd, **_k):
            calls.append(cmd)
            if cmd[1] == "get-update-status":
                return cp(cmd, "successful\n")
            return cp(cmd, "No update available\n" if cmd[1] == "check" else "")
        result = ricecooker.install(["@steamos;20270105.1;3.9.11;steamos"], env=self.env,
                                    which=tools("atomupd-manager"), runner=runner, release=self.STEAMOS)
        self.assertEqual(calls[0], ["atomupd-manager", "update", "20270105.1"])
        self.assertTrue(all(c[0] != "pkexec" for c in calls))
        self.assertTrue(result["reboot"])
        for bad in ("@steamos;--evil;1;steamos", "@steamos;;1;steamos"):
            with self.assertRaises(ricecooker.RiceCookerError):
                ricecooker.install([bad], env=self.env, which=tools("atomupd-manager"),
                                   runner=runner, release=self.STEAMOS)

    def test_parse_atomupd_check(self):
        self.assertIsNone(pb.parse_atomupd_check("No update available"))
        self.assertEqual(pb.parse_atomupd_check("ID: 20270105.1"), ("20270105.1", "20270105.1"))
        with self.assertRaises(ValueError):
            pb.parse_atomupd_check("something else")


class UninstallBackendTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.env = {"HOME": str(root), "XDG_DATA_HOME": str(root / "data")}
        self.desktop = root / "gimp.desktop"
        self.desktop.write_text("[Desktop Entry]\nName=Gimp\n")

    def plan(self, runner, which, release):
        return au.plan(self.desktop, runner, self.env, which=which, release=release)

    def test_pacman_plan_and_refusals(self):
        def runner(cmd, **_k):
            if cmd[:2] == ["pacman", "-Qoq"]:
                return cp(cmd, "gimp\n")
            if cmd[:2] == ["pacman", "-Qi"]:
                return cp(cmd, "Name : gimp\nInstalled Size : 10.0 MiB\n")
            if cmd[:2] == ["pacman", "-R"]:
                return cp(cmd, "gimp\n")
            raise AssertionError(cmd)
        result = self.plan(runner, tools("pacman"), os_release(ID="arch"))
        self.assertEqual((result.kind, result.package, result.backend, result.size_kb),
                         ("package", "gimp", "pacman", 10240))
        # removal would take a protected package along
        def runner2(cmd, **k):
            return cp(cmd, "gimp\nlinux\n") if cmd[:2] == ["pacman", "-R"] else runner(cmd, **k)
        refused = self.plan(runner2, tools("pacman"), os_release(ID="arch"))
        self.assertEqual(refused.kind, "refused")
        self.assertIn("linux", refused.reason)

    def test_protected_owner_refused_on_dnf(self):
        def runner(cmd, **_k):
            if cmd[0] == "rpm" and "-qf" in cmd:
                return cp(cmd, "systemd\n")
            if cmd[0] == "rpm":
                return cp(cmd, "systemd|1024\n")
            return cp(cmd, "Transaction Summary\n", 1)
        result = self.plan(runner, tools("dnf", "rpm"), os_release(ID="fedora"))
        self.assertEqual(result.kind, "refused")

    def test_dnf_simulation_extras(self):
        out = "Removing:\n gimp x86_64 2 fedora 9 M\nRemoving unused dependencies:\n gegl x86_64 1 fedora 1 M\n\nTransaction Summary\n"
        self.assertEqual(pb.simulate_removal("dnf", "gimp", lambda c, **k: cp(c, out, 1)), ["gegl"])
        self.assertIsInstance(pb.simulate_removal("dnf", "x", lambda c, **k: cp(c, "", 1, "No match for argument: x")), str)

    def test_missing_tools_are_reported(self):
        self.assertEqual(self.plan(mock.Mock(), tools(), os_release(ID="arch")).reason, pb.NO_BACKEND)
        result = self.plan(mock.Mock(), tools("dnf"), os_release(ID="fedora"))
        self.assertEqual(result.reason, pb.MISSING_REASONS["rpm"])

    def test_flatpak_plan_and_removal(self):
        flat = Path(self.tmp.name) / "flatpak/exports/share/applications"
        flat.mkdir(parents=True)
        desktop = flat / "org.gimp.GIMP.desktop"
        desktop.write_text("[Desktop Entry]\nName=GIMP\n")
        runner = lambda c, **k: cp(c, "ID: org.gimp.GIMP\nInstalled: 300.0 MB\n")  # noqa: E731
        result = au.plan(desktop, runner, self.env, which=tools("flatpak"))
        self.assertEqual((result.kind, result.backend, result.package), ("package", "flatpak", "org.gimp.GIMP"))
        self.assertEqual(result.installation, "user")
        self.assertEqual(result.size_kb, 307200)
        calls = []
        au.remove_package("org.gimp.GIMP", [], backend="flatpak", installation="user",
                          which=tools("flatpak"), runner=lambda c, **k: calls.append(c) or cp(c))
        self.assertEqual(calls[0][:3], ["flatpak", "uninstall", "--user"])
        missing = au.plan(desktop, runner, self.env, which=tools())
        self.assertEqual(missing.reason, pb.MISSING_REASONS["flatpak"])

    def test_remove_uses_pkexec_per_backend_and_refuses_protected(self):
        calls = []
        runner = lambda c, **k: calls.append(c) or cp(c)  # noqa: E731
        with mock.patch.object(au, "_packagekit", side_effect=ricecooker.RiceCookerError("x")):
            au.remove_package("gimp", [], backend="pacman", which=tools("pkexec"), runner=runner)
            au.remove_package("gimp", [], backend="dnf", which=tools("pkexec"), runner=runner)
            with self.assertRaises(au.UninstallError):
                au.remove_package("gimp", [], backend="dnf", which=tools(), runner=runner)
        self.assertEqual(calls[0], ["pkexec", "pacman", "-R", "--noconfirm", "--", "gimp"])
        self.assertEqual(calls[1], ["pkexec", "dnf", "remove", "-y", "--", "gimp"])
        with self.assertRaises(au.UninstallError):
            au.remove_package("glibc", [], backend="dnf", which=tools("pkexec"), runner=runner)


if __name__ == "__main__":
    unittest.main()
