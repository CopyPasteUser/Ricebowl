"""Versioned RiceBowl→RiceField/Taskotto session contract and recovery."""

import dataclasses
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from ricebowl.de import recipes, riceprofile


class RiceProfileTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.root = Path(self.folder.name)
        self.marker = self.root / ".ricebowl-managed"
        self.marker.touch(mode=0o600)
        self.root.chmod(0o700)
        self.env = {"RICEBOWL_DE_SESSION_CONFIG": str(self.root)}
        self.checked = []

    def check(self, args, **kwargs):
        self.checked.append(tuple(args))
        content = Path(args[2]).read_text()
        if args[0] == "taskotto":
            valid = "base_theme = " in content and "navigation = \"auto\"" in content
        else:
            valid = "base_theme = \"win7\"" in content or "base_theme = \"chromeos\"" in content
        return SimpleNamespace(returncode=0 if valid else 2)

    def prepare(self):
        return riceprofile.ProfileSession.prepare(self.root, self.env, recipes.load("classic"),
                                                  which=lambda binary: binary, run=self.check)

    def test_data_only_profile_schema_and_known_rice_mappings(self):
        classic = recipes.load("classic")
        text = riceprofile.render_ricefield(classic).decode()
        self.assertEqual(text, (Path(__file__).parent / "fixtures/ricefield-classic-v1.toml").read_text())
        self.assertIn("format_version = 1\n", text)
        self.assertIn('base_theme = "win7"', text)
        self.assertIn('accent = "#4179aa"', text)
        self.assertNotIn("command", text)
        for wallpaper, base in riceprofile.FIELD_THEMES.items():
            candidate = next((name for name, alias in riceprofile.taskotto.WALLPAPER_THEME.items()
                              if alias == wallpaper), None)
            if candidate is not None:
                profile = riceprofile.render_ricefield(dataclasses.replace(classic, wallpaper=candidate))
                self.assertIn(f'base_theme = "{base}"'.encode(), profile)

    def test_phantom_gets_its_own_look_and_follows_the_live_scheme(self):
        phantom = recipes.load("phantom")
        text = riceprofile.render_ricefield(phantom).decode()
        self.assertIn('base_theme = "phantom"', text)
        self.assertIn('accent = "#d90416"', text)
        self.assertNotIn("surface =", text)
        self.assertNotIn("text =", text)
        legacy = riceprofile.render_ricefield(phantom, legacy=True).decode()
        self.assertIn('base_theme = "win7"', legacy)

    def test_older_ricefield_without_phantom_receives_the_legacy_profile(self):
        def check(args, **kwargs):
            content = Path(args[2]).read_text()
            if args[0] == "taskotto":
                return SimpleNamespace(returncode=0)
            return SimpleNamespace(returncode=2 if 'base_theme = "phantom"' in content else 0)

        session = riceprofile.ProfileSession.prepare(self.root, self.env, recipes.load("phantom"),
                                                     which=lambda name: name, run=check)
        self.assertEqual(session.status()["ricefield"], "managed")
        stored = (self.root / "ricefield.riceprofile.toml").read_text()
        self.assertIn('base_theme = "win7"', stored)
        prepared = session.preflight(recipes.load("phantom"))
        field = next(client for client in prepared if client.binary == "ricefield")
        self.assertIn(b'base_theme = "win7"', prepared[field])

    def test_ricefield_with_phantom_receives_the_phantom_profile(self):
        def check(args, **kwargs):
            return SimpleNamespace(returncode=0)

        session = riceprofile.ProfileSession.prepare(self.root, self.env, recipes.load("classic"),
                                                     which=lambda name: name, run=check)
        prepared = session.preflight(recipes.load("phantom"))
        field = next(client for client in prepared if client.binary == "ricefield")
        self.assertIn(b'base_theme = "phantom"', prepared[field])

    def test_discovery_only_advertises_supported_clients_and_never_changes_user_config(self):
        calls = []

        def check(args, **kwargs):
            calls.append(args)
            return SimpleNamespace(returncode=0 if args[0] == "taskotto" else 2)

        session = riceprofile.ProfileSession.prepare(self.root, self.env, recipes.load("classic"),
                                                     which=lambda name: name, run=check)
        self.assertEqual(session.status(), {"taskotto": "managed", "ricefield": "not_managed"})
        self.assertEqual(set(self.env) - {"RICEBOWL_DE_SESSION_CONFIG"},
                         {"RICEBOWL_TASKOTTO_RICEPACK"})
        self.assertFalse((self.root / "ricefield.riceprofile.toml").exists())
        self.assertEqual(len(calls), 2)
        self.assertEqual((self.root / "taskotto.ricepack.toml").stat().st_mode & 0o777, 0o600)

    def test_preflight_then_commit_then_restore_preserves_both_files(self):
        session = self.prepare()
        self.assertEqual(len(session.clients), 2)
        self.assertEqual(riceprofile.ProfileSession.from_environment(self.env).status(),
                         {"taskotto": "managed", "ricefield": "managed"})
        old = {client: (self.root / client.filename).read_bytes() for client in session.clients}
        proposed = session.preflight(recipes.load("chrome"))
        self.assertEqual(old, {client: (self.root / client.filename).read_bytes() for client in session.clients})
        previous = session.commit(proposed)
        self.assertEqual(previous, old)
        for client, content in proposed.items():
            self.assertEqual((self.root / client.filename).read_bytes(), content)
            self.assertEqual((self.root / client.filename).stat().st_mode & 0o777, 0o600)
        session.restore(previous)
        for client, content in old.items():
            self.assertEqual((self.root / client.filename).read_bytes(), content)

    def test_appearance_switch_rerenders_the_running_ricefield_profile(self):
        import json
        config = self.root / "xdg"
        (config / "ricebowl").mkdir(parents=True, mode=0o700)
        appearance = config / "ricebowl" / "meridian-appearance.json"
        appearance.write_text(json.dumps({"version": 1, "mode": "light"}))
        appearance.chmod(0o600)
        meridian = recipes.load("meridian")
        ok = lambda args, **kwargs: SimpleNamespace(returncode=0)  # noqa: E731
        with mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": str(config)}):
            session = riceprofile.ProfileSession.prepare(
                self.root, self.env, meridian, which=lambda binary: binary, run=ok)
            target = Path(self.env["RICEBOWL_RICEFIELD_THEME_FILE"])
            light = target.read_text()
            self.assertIn('base_theme = "macos"', light)
            appearance.write_text(json.dumps({"version": 1, "mode": "dark"}))
            self.assertTrue(riceprofile.refresh_current(meridian, self.env, run=ok))
            dark = target.read_text()
        # No baked colours: the app follows the live scheme, the file is stable.
        self.assertEqual(light, dark)
        self.assertEqual(session.status()["ricefield"], "managed")
        self.assertFalse(riceprofile.refresh_current(meridian, {}, run=ok))

    def test_external_modification_refuses_overwrite(self):
        session = self.prepare()
        field = self.root / "ricefield.riceprofile.toml"
        field.write_text("external owner edit")
        with self.assertRaisesRegex(riceprofile.ProfileError, "outside RiceBowl"):
            session.preflight(recipes.load("chrome"))
        self.assertEqual(field.read_text(), "external owner edit")

    def test_refresh_accepts_a_rewrite_by_the_live_supervisor(self):
        session = self.prepare()
        field = self.root / "ricefield.riceprofile.toml"
        field.write_bytes(riceprofile.render_ricefield(recipes.load("chrome")))
        session.refresh()
        session.commit(session.preflight(recipes.load("classic")))

    def test_symlink_swap_is_rejected_without_following_its_target(self):
        session = self.prepare()
        field = self.root / "ricefield.riceprofile.toml"
        outside = self.root / "untouched.txt"
        outside.write_text("never replace this")
        field.unlink()
        field.symlink_to(outside)
        with self.assertRaisesRegex(riceprofile.ProfileError, "safely"):
            session.preflight(recipes.load("chrome"))
        self.assertEqual(outside.read_text(), "never replace this")

    def test_invalid_candidate_is_rejected_before_commit(self):
        session = self.prepare()
        self.checked.clear()

        def fail_field(args, **kwargs):
            return SimpleNamespace(returncode=2 if args[0] == "ricefield" else 0)

        session.run = fail_field
        with self.assertRaisesRegex(riceprofile.ProfileError, "ricefield rejected"):
            session.preflight(recipes.load("chrome"))
        self.assertIn(b'base_theme = "win7"',
                      (self.root / "ricefield.riceprofile.toml").read_bytes())

    def test_partial_commit_rolls_back_all_previously_written_profiles(self):
        session = self.prepare()
        proposed = session.preflight(recipes.load("chrome"))
        original = {client: (self.root / client.filename).read_bytes() for client in session.clients}
        real = riceprofile._atomic_replace
        count = 0

        def fail_second(path, content):
            nonlocal count
            count += 1
            if count == 2:
                raise OSError("simulated disk error")
            real(path, content)

        with mock.patch.object(riceprofile, "_atomic_replace", side_effect=fail_second):
            with self.assertRaisesRegex(riceprofile.ProfileError, "previous files restored"):
                session.commit(proposed)
        for client, content in original.items():
            self.assertEqual((self.root / client.filename).read_bytes(), content)

    def test_partial_restore_compensates_and_preserves_active_receipts(self):
        session = self.prepare()
        previous = session.commit(session.preflight(recipes.load("chrome")))
        active = {client: content for client, (_, content) in session.clients.items()}
        real = riceprofile._atomic_replace
        writes = 0

        def fail_second(path, content):
            nonlocal writes
            writes += 1
            if writes == 2:
                raise OSError("simulated second restore failure")
            real(path, content)

        with mock.patch.object(riceprofile, "_atomic_replace", side_effect=fail_second):
            with self.assertRaisesRegex(riceprofile.ProfileError, "current files retained"):
                session.restore(previous)
        self.assertEqual({client: (self.root / client.filename).read_bytes()
                          for client in session.clients}, active)
        self.assertEqual({client: content for client, (_, content) in session.clients.items()},
                         active)
        session.restore(previous)
        for client, content in previous.items():
            self.assertEqual((self.root / client.filename).read_bytes(), content)

    def test_restore_preflights_every_client_before_first_write(self):
        session = self.prepare()
        previous = session.commit(session.preflight(recipes.load("chrome")))
        modified = self.root / "ricefield.riceprofile.toml"
        modified.write_text("changed without supervisor", encoding="utf-8")
        with mock.patch.object(riceprofile, "_atomic_replace") as swapped:
            with self.assertRaisesRegex(riceprofile.ProfileError, "changed externally"):
                session.restore(previous)
            swapped.assert_not_called()

    def test_paths_cannot_escape_owner_private_managed_directory(self):
        self.prepare()
        with self.assertRaisesRegex(riceprofile.ProfileError, "escapes"):
            riceprofile.ProfileSession.from_environment({**self.env,
                "RICEBOWL_RICEFIELD_THEME_FILE": "/tmp/untrusted.toml"})
        self.root.chmod(0o755)
        with self.assertRaisesRegex(riceprofile.ProfileError, "owner-private"):
            riceprofile.ProfileSession.from_environment(self.env)


if __name__ == "__main__":
    unittest.main()
