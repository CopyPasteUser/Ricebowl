"""Updating RiceBowl and the Riceware programs from their releases. GitHub, dpkg and
pkexec are replaced; the script that runs as root is run for real on a private folder."""
import hashlib
import io
import os
import subprocess
import tarfile
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

from ricebowl.de import ricecooker, self_update as su


def done(code=0, out="", err=""):
    return subprocess.CompletedProcess([], code, out, err)


def program(version):
    return f"#!/bin/sh\necho RiceField {version}\n".encode()


class SelfUpdateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name).resolve()
        self.env = {"HOME": str(self.home)}
        self.bin = self.home / ".local/bin"
        self.bin.mkdir(parents=True)
        self.app = self.bin / "ricefield"
        self.app.write_bytes(program("1.1.0"))
        self.app.chmod(0o755)
        self.debs = {name: "1.0.0" for name in su.PACKAGES}
        self.releases, self.files, self.pkexec, self.calls = {}, {}, self.apt, []
        for name, fake in (("latest_version", self.latest), ("_fetch", self.fetch),
                           ("_download", self.download), ("fetch_release", self.release)):
            patch = mock.patch.object(su, name, fake)
            patch.start()
            self.addCleanup(patch.stop)
        machine = mock.patch.object(su.platform, "machine", return_value="x86_64")
        machine.start()
        self.addCleanup(machine.stop)
        self.publish_app("1.2.0")
        for version in ("1.0.0", "1.3.0"):
            self.publish_ricebowl(version)

    # ---- the outside world
    def publish(self, repository, version, files):
        sums = "".join(f"{hashlib.sha256(d).hexdigest()}  {n}\n" for n, d in files.items())
        files = {**files, "SHA256SUMS": sums.encode()}
        self.files.update({f"{repository}/{version}/{n}": d for n, d in files.items()})
        self.releases.setdefault(repository, {})[version] = {
            n: {"url": f"{repository}/{version}/{n}", "size": len(d),
                "digest": "sha256:" + hashlib.sha256(d).hexdigest()} for n, d in files.items()}

    def publish_app(self, version, reported=None):
        data = program(reported or version)
        out = io.BytesIO()
        with tarfile.open(fileobj=out, mode="w:gz") as tar:
            info = tarfile.TarInfo("ricefield/ricefield")
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
        self.publish("Ricefield", version, {f"ricefield-v{version}-linux-x86_64.tar.gz": out.getvalue()})

    def publish_ricebowl(self, version):
        self.publish("Ricebowl", version,
                     {f"{n}_{version}_all.deb": f"{n} {version}".encode() for n in su.PACKAGES})

    def latest(self, repository):
        self.calls.append(repository)
        versions = self.releases.get(repository)
        return max(versions, key=su.parse_version) if versions else None

    def release(self, repository, version):
        return self.releases[repository][version]

    def fetch(self, url, limit=0):
        return self.files[url]

    def download(self, url, target, size, advance):
        target.write_bytes(self.files[url])
        advance(size)
        return hashlib.sha256(self.files[url]).hexdigest()

    def which(self, name):
        if name == "ricefield":
            return str(self.app)
        return f"/usr/bin/{name}" if name in ("dpkg-query", "dpkg-deb", "apt-get", "pkexec") else None

    def apt(self, debs):
        for deb in debs:
            name, version = Path(deb).read_text().split()
            self.debs[name] = version
        return done()

    def runner(self, cmd, **kwargs):
        if cmd[0] == "dpkg-query":
            return done(0, "".join(f"{n}\t{v}\tall\tinstalled\n" for n, v in self.debs.items()))
        if cmd[0] == "dpkg-deb":
            name, version = Path(cmd[2]).read_text().split()
            return done(0, f"Package: {name}\nVersion: {version}\nArchitecture: all\n")
        if cmd[0] == "pkexec":
            self.root = cmd
            return self.pkexec([a for a in cmd if a.endswith(".deb")])
        return subprocess.run(cmd, **kwargs)

    def options(self):
        return {"env": self.env, "which": self.which, "runner": self.runner}

    # ---- check
    def test_finds_newer_programs_and_remembers_the_answer(self):
        found, problem = su.check(**self.options(), now=1000)
        self.assertEqual([(p.name, p.version, v) for p, v in found],
                         [("RiceBowl", "1.0.0", "1.3.0"), ("RiceField", "1.1.0", "1.2.0")])
        self.assertIsNone(problem)
        self.calls.clear()
        self.assertEqual(len(su.check(refresh=False, **self.options(), now=2000)[0]), 2)
        self.assertEqual(self.calls, [])
        su.check(refresh=False, **self.options(), now=1000 + su.CACHE_SECONDS)
        self.assertEqual(sorted(self.calls), ["Ricebowl", "Ricefield"])

    def test_same_or_older_release_is_no_update(self):
        self.debs = dict.fromkeys(self.debs, "1.3.0")
        self.app.write_bytes(program("1.10.0"))
        self.assertEqual(su.check(**self.options()), ([], None))

    def test_unreachable_page_is_a_problem_but_hides_nothing(self):
        def latest(repository):
            if repository == "Ricebowl":
                raise su.SelfUpdateError(su.UNREACHABLE)
            return "1.2.0"
        with mock.patch.object(su, "latest_version", latest):
            found, problem = su.check(**self.options())
        self.assertEqual([p.name for p, _v in found], ["RiceField"])
        self.assertEqual(problem, su.UNREACHABLE)

    def test_leaves_programs_of_the_package_manager_and_sources_alone(self):
        self.debs = {}
        other = self.home / "src/ricefield"
        other.parent.mkdir()
        other.write_bytes(program("0.1.0"))
        other.chmod(0o755)
        self.app.unlink()
        self.app.symlink_to(other)
        self.assertEqual(su.installed(**self.options()), {})

    # ---- install
    def test_installs_everything_at_once_and_goes_back(self):
        result = su.install({"RiceBowl": "1.3.0", "RiceField": "1.2.0"}, **self.options())
        self.assertEqual(result, {"installed": {"RiceBowl": "1.3.0", "RiceField": "1.2.0"},
                                  "rollback": True})
        self.assertEqual(set(self.debs.values()), {"1.3.0"})
        self.assertEqual(self.app.read_bytes(), program("1.2.0"))
        self.assertEqual(sorted(p.name for p in self.bin.iterdir()), ["ricefield"])
        self.assertNotIn("--allow-downgrades", self.root)
        self.assertFalse((su._cache_dir(self.env) / "new").exists())
        self.assertEqual(su.rollback(**self.options()), {"RiceBowl": "1.0.0", "RiceField": "1.1.0"})
        self.assertIn("--allow-downgrades", self.root)
        self.assertEqual(set(self.debs.values()), {"1.0.0"})
        self.assertEqual(self.app.read_bytes(), program("1.1.0"))

    def assert_refused(self, versions, message):
        with self.assertRaises(su.SelfUpdateError) as caught:
            su.install(versions, **self.options())
        self.assertIn(message, str(caught.exception))
        self.assertEqual(set(self.debs.values()), {"1.0.0"})
        self.assertEqual(self.app.read_bytes(), program("1.1.0"))

    def test_damaged_files_are_never_installed(self):
        name = "Ricefield/1.2.0/ricefield-v1.2.0-linux-x86_64.tar.gz"
        self.files[name] = self.files[name][:-1] + b"x"
        self.pkexec = lambda _debs: self.fail("must not get here")
        self.assert_refused({"RiceBowl": "1.3.0", "RiceField": "1.2.0"}, su.BAD_RELEASE)

    def test_wrong_content_is_refused(self):
        self.publish_app("1.2.0", reported="0.9.0")
        self.assert_refused({"RiceField": "1.2.0"}, su.BAD_RELEASE)
        self.files["Ricebowl/1.3.0/SHA256SUMS"] = b""
        self.assert_refused({"RiceBowl": "1.3.0"}, su.BAD_RELEASE)

    def test_downgrades_and_unknown_programs_are_refused(self):
        for versions in ({"RiceBowl": "1.0.0"}, {"RiceBowl": "0.9.0"}, {"RiceBowl": "9"},
                         {"../x": "2.0.0"}, {"RiceCalc": "2.0.0"}):
            self.assert_refused(versions, su.BAD_RELEASE)

    def test_cancelled_password_changes_nothing(self):
        self.pkexec = lambda _debs: done(126)
        self.assert_refused({"RiceBowl": "1.3.0", "RiceField": "1.2.0"}, su.CANCELLED)

    def test_failed_apt_is_reported_and_half_done_work_undone(self):
        self.pkexec = lambda _debs: done(100, err="E: broken")
        self.assert_refused({"RiceBowl": "1.3.0"}, f"{su.FAILED} E: broken")

        def half(debs):
            self.pkexec = self.apt
            self.apt(debs[:2])
            return done(100, err="E: broken")
        self.pkexec = half
        self.assert_refused({"RiceBowl": "1.3.0"}, f"{su.RESTORED} E: broken")

    def test_going_back_needs_a_stored_version(self):
        with self.assertRaisesRegex(su.SelfUpdateError, "No earlier"):
            su.rollback(**self.options())

    # ---- the script that runs as root
    def run_script(self, *arguments):
        target = self.home / "system"
        tools = self.home / "tools"
        for folder in (target, tools):
            folder.mkdir(exist_ok=True)
        apt = tools / "apt-get"
        apt.write_text(f'#!/bin/sh\nfor a; do case $a in *.deb) cat "$a" >> "{self.home}/apt";; esac; done\n')
        apt.chmod(0o755)
        script = su._ROOT_INSTALL.replace("/usr/local/bin", str(target)).replace(
            "/var/tmp/", f"{self.home}/")
        return target, subprocess.run(["/bin/sh", "-c", script, "x", "", *map(str, arguments)],
                                      env={"PATH": f"{tools}:/usr/bin:/bin"}, capture_output=True)

    def test_root_script_checks_all_before_it_installs(self):
        deb, app = self.home / "a b.deb", self.home / "app"
        deb.write_text("deb"), app.write_text("new")
        sums = [hashlib.sha256(f.read_bytes()).hexdigest() for f in (deb, app)]
        target = self.home / "system"
        good = ("deb", sums[0], deb, "", "app", sums[1], app, target / "ricefield")
        for bad in (("deb", sums[0], deb, "", "app", sums[0], app, target / "ricefield"),
                    ("deb", sums[0], deb, "", "app", sums[1], app, target / "../evil"),
                    ("deb", sums[0], deb, "", "app", sums[1], app, "/etc/passwd"),
                    ("deb", sums[0], deb, "", "sh", sums[1], app, "")):
            _target, result = self.run_script(*bad)
            self.assertNotEqual(result.returncode, 0)
            self.assertFalse((self.home / "apt").exists())
            self.assertEqual(list(target.iterdir()), [])
        _target, result = self.run_script(*good)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((self.home / "apt").read_text(), "deb")
        self.assertEqual([(p.name, p.read_text(), p.stat().st_mode & 0o777)
                          for p in target.iterdir()], [("ricefield", "new", 0o755)])
        self.assertEqual(list(self.home.glob("ricebowl-update*")), [])

    # ---- in RiceCooker
    def test_ricecooker_lists_installs_and_asks_to_sign_in_again(self):
        env = {**self.env, "XDG_CONFIG_HOME": f"{self.home}/c", "XDG_STATE_HOME": f"{self.home}/s"}
        options = {"env": env, "which": self.which, "runner": self.runner}
        with mock.patch.object(ricecooker, "backends",
                               return_value=[ricecooker.pb.Backend("flatpak", True, "")]), \
                mock.patch.object(ricecooker, "_check_flatpak", return_value=[]):
            updates = ricecooker.check(**options)
            self.assertEqual([(u.name, u.version, u.backend) for u in updates],
                             [("RiceBowl", "1.3.0", "riceware"), ("RiceField", "1.2.0", "riceware")])
            result = ricecooker.install([u.package_id for u in updates], **options)
            self.assertTrue(result["relogin"])
            self.assertEqual((result["installed"], result["remaining"]), (2, 0))
            self.assertEqual(ricecooker.load_history(env)[0]["packages"], ["RiceBowl", "RiceField"])
            with self.assertRaises(ricecooker.RiceCookerError):
                ricecooker.install(["@riceware;RiceBowl;1.3.0;release"], **options)


class NetworkTests(unittest.TestCase):
    def test_only_githubs_own_hosts_over_https(self):
        for url in ("https://api.github.com/x", "https://github.com/x",
                    "https://release-assets.githubusercontent.com/x"):
            self.assertTrue(su._host_allowed(url))
        for url in ("http://github.com/x", "https://github.com.evil.org/x", "file:///etc/passwd",
                    "https://evilgithubusercontent.com/x", "https://github.com@evil.org/"):
            self.assertFalse(su._host_allowed(url))
            with self.assertRaises(su.SelfUpdateError):
                su._fetch(url)

    def test_latest_version_reads_the_forwarding_address(self):
        def answer(code, location):
            error = urllib.error.HTTPError("u", code, "", {"Location": location}, io.BytesIO())
            return mock.patch.object(su.urllib.request.OpenerDirector, "open", side_effect=error)
        page = "https://github.com/CopyPasteUser/X/releases"
        with answer(302, page + "/tag/v1.2.3"):
            self.assertEqual(su.latest_version("X"), "1.2.3")
        for other in (page, page + "/tag/v2.0.0-rc1"):
            with answer(302, other):
                self.assertIsNone(su.latest_version("X"))
        with answer(404, ""), self.assertRaises(su.SelfUpdateError):
            su.latest_version("X")


if __name__ == "__main__":
    unittest.main()
