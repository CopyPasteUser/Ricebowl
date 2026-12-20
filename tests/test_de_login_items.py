"""Login Items: real XDG autostart entries, only the user's own directory is written."""

import tempfile
import unittest
from pathlib import Path

from ricebowl.de import autostart, login_items


class LoginItemTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.system = root / "etc" / "autostart"
        self.system.mkdir(parents=True)
        self.env = {"XDG_CONFIG_HOME": str(root / "cfg"), "XDG_CONFIG_DIRS": str(root / "etc"),
                    "XDG_CURRENT_DESKTOP": "RiceBowl:labwc"}
        (self.system / "sync.desktop").write_text(
            "[Desktop Entry]\nType=Application\nName=Sync\nExec=sh -c true\n")

    def which(self, _name):
        return "/usr/bin/x"

    def test_system_entry_is_listed_and_disabled_by_user_override_only(self):
        items = login_items.list_items(self.env, self.which)
        self.assertEqual([(i.file, i.enabled, i.removable) for i in items],
                         [("sync.desktop", True, False)])
        login_items.set_enabled(self.env, "sync.desktop", False)
        self.assertIn("Sync", (self.system / "sync.desktop").read_text())
        self.assertNotIn("X-GNOME", (self.system / "sync.desktop").read_text())
        self.assertFalse(login_items.list_items(self.env, self.which)[0].enabled)
        entries, skipped = autostart.plan(self.env, self.which)
        self.assertEqual(entries, [])
        self.assertEqual(skipped[0][0], "sync.desktop")
        login_items.set_enabled(self.env, "sync.desktop", True)
        self.assertEqual(len(autostart.plan(self.env, self.which)[0]), 1)

    def test_add_then_remove_an_item(self):
        file = login_items.add_item(self.env, "My Tool", "mytool --quiet")
        self.assertTrue(file.startswith(login_items.PREFIX))
        entries, _ = autostart.plan(self.env, self.which)
        self.assertIn(("mytool", "--quiet"), [e.argv for e in entries])
        item = next(i for i in login_items.list_items(self.env, self.which) if i.file == file)
        self.assertTrue(item.removable)
        login_items.remove_item(self.env, file)
        self.assertFalse(any(i.file == file for i in login_items.list_items(self.env, self.which)))

    def test_refuses_bad_names_commands_and_foreign_removals(self):
        for name, command in (("", "x"), ("n", ""), ("n", "a\nb"), ("n", "'unclosed")):
            with self.assertRaises(login_items.LoginItemError):
                login_items.add_item(self.env, name, command)
        for bad in ("../x.desktop", "x", ".hidden.desktop", "a/b.desktop"):
            with self.assertRaises(login_items.LoginItemError):
                login_items.set_enabled(self.env, bad, False)
        with self.assertRaises(login_items.LoginItemError):
            login_items.remove_item(self.env, "sync.desktop")

    def test_duplicate_of_a_session_service_is_flagged(self):
        (self.system / "tray.desktop").write_text(
            "[Desktop Entry]\nType=Application\nName=Tray\nExec=xfce4-power-manager\n")
        item = next(i for i in login_items.list_items(self.env, self.which) if i.file == "tray.desktop")
        self.assertTrue(item.enabled)
        self.assertIn("duplicates", item.note)

    def test_user_files_are_private(self):
        file = login_items.add_item(self.env, "Private", "foo")
        mode = (Path(self.env["XDG_CONFIG_HOME"]) / "autostart" / file).stat().st_mode & 0o777
        self.assertEqual(mode, 0o600)


if __name__ == "__main__":
    unittest.main()
