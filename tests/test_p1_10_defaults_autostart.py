"""P1-10: default programs (mimeapps.list) and XDG autostart filtering."""
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from ricebowl.de import autostart, default_apps, settings
from ricebowl.de.settings_backend import SettingsError


def desktop(path: Path, **keys):
    path.parent.mkdir(parents=True, exist_ok=True)
    keys = {"Type": "Application", **keys}
    body = "[Desktop Entry]\n" + "".join(f"{k}={v}\n" for k, v in keys.items())
    path.write_text(body)


class Env(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.env = {"XDG_CONFIG_HOME": str(self.root / "cfg"),
                    "XDG_CONFIG_DIRS": str(self.root / "etc"),
                    "XDG_DATA_HOME": str(self.root / "data"),
                    "XDG_DATA_DIRS": str(self.root / "share"),
                    "XDG_CURRENT_DESKTOP": "RiceBowl:labwc:wlroots"}
        self.which = lambda name: "/usr/bin/" + name if name in ("tool", "firefox") else None


class MimeappsTests(Env):
    def apps(self):
        share = self.root / "share/applications"
        desktop(share / "firefox.desktop", Name="Firefox", Exec="firefox %u",
                MimeType="text/html;x-scheme-handler/http;x-scheme-handler/https;")
        desktop(share / "lynx.desktop", Name="Lynx", Exec="lynx %u",
                MimeType="x-scheme-handler/http;", TryExec="missing-tool")
        desktop(share / "foot.desktop", Name="foot", Exec="foot",
                Categories="System;TerminalEmulator;")
        desktop(share / "thunar.desktop", Name="Thunar", Exec="thunar",
                MimeType="inode/directory;")

    def set(self, role, ident, expected=None):
        return default_apps.set_default(role, ident, expected=expected, env=self.env,
                                        which=self.which)

    def test_round_trip_preserves_other_entries(self):
        self.apps()
        mime = self.root / "cfg/mimeapps.list"
        mime.parent.mkdir(parents=True)
        mime.write_text("# keep me\n[Added Associations]\ntext/plain=gedit.desktop;\n\n"
                        "[Default Applications]\ntext/html=old.desktop;\n"
                        "image/png=viewer.desktop;\n\n"
                        "[Removed Associations]\nfoo/bar=x.desktop;\n")
        self.assertEqual(self.set("browser", "firefox.desktop"), "Firefox")
        text = mime.read_text()
        self.assertIn("# keep me\n[Added Associations]\ntext/plain=gedit.desktop;\n", text)
        self.assertIn("image/png=viewer.desktop;", text)
        self.assertIn("[Removed Associations]\nfoo/bar=x.desktop;\n", text)
        self.assertEqual(text.count("text/html="), 1)
        for key in default_apps.ROLES["browser"][1]:
            self.assertIn(f"{key}=firefox.desktop;", text)
        self.assertEqual([p for p in mime.parent.iterdir() if p.name.startswith(".ricebowl")], [])
        browser = next(r for r in default_apps.snapshot(self.env, self.which)["roles"]
                       if r["role"] == "browser")
        self.assertEqual(browser["current"], "firefox.desktop")
        # lynx is filtered out because its TryExec is missing; recommended Firefox is first
        self.assertEqual([c["id"] for c in browser["candidates"]],
                         ["firefox.desktop", "foot.desktop", "thunar.desktop"])
        self.assertTrue(browser["candidates"][0]["recommended"])
        self.assertFalse(browser["candidates"][1]["recommended"])

    def test_creates_group_and_follows_symlink(self):
        self.apps()
        real = self.root / "dots/mimeapps.list"
        real.parent.mkdir(parents=True)
        real.write_text("[Added Associations]\na/b=c.desktop;")
        link = self.root / "cfg/mimeapps.list"
        link.parent.mkdir(parents=True)
        link.symlink_to(real)
        self.set("files", "thunar.desktop")
        self.assertTrue(link.is_symlink())
        self.assertIn("a/b=c.desktop;\n\n[Default Applications]\n"
                      "inode/directory=thunar.desktop;\n", real.read_text())

    def test_refuses_unknown_stale_and_reports_no_candidates(self):
        self.apps()
        with self.assertRaisesRegex(SettingsError, "not an installed"):
            self.set("browser", "evil.desktop")
        with self.assertRaisesRegex(SettingsError, "changed"):
            self.set("browser", "firefox.desktop", expected="x.desktop")
        mail = next(r for r in default_apps.snapshot(self.env, self.which)["roles"]
                    if r["role"] == "mail")
        self.assertIsNone(mail["current"])
        self.assertTrue(all(not c["recommended"] for c in mail["candidates"]))

    def test_terminal_writes_mimeapps_and_terminal_list(self):
        self.apps()
        self.set("terminal", "foot.desktop")
        self.assertIn("x-scheme-handler/terminal=foot.desktop;",
                      (self.root / "cfg/mimeapps.list").read_text())
        self.assertEqual((self.root / "cfg/xdg-terminals.list").read_text(), "foot.desktop\n")

    def test_desktop_specific_list_wins(self):
        self.apps()
        cfg = self.root / "cfg"
        cfg.mkdir()
        (cfg / "mimeapps.list").write_text(
            "[Default Applications]\ninode/directory=thunar.desktop;\n")
        (cfg / "ricebowl-mimeapps.list").write_text(
            "[Default Applications]\ninode/directory=foot.desktop;\n")
        installed = default_apps.installed_applications(self.env, self.which)
        self.assertEqual(default_apps.current_default("inode/directory", installed, self.env),
                         "foot.desktop")

    def test_gtk_page_lists_real_candidates_and_applies(self):
        try:
            Gtk, Gdk, GLib = settings._gtk_modules()
        except (ImportError, ValueError):
            self.skipTest("GTK introspection typelib is not installed")
        if not Gtk.init_check([])[0]:
            self.skipTest("GTK display is unavailable")
        self.apps()
        window = settings.RiceSpiceWindow(Gtk, Gdk, GLib)
        window._background = lambda work, done: done(work())
        real = default_apps.snapshot
        with mock.patch.object(default_apps, "snapshot",
                               lambda: real(self.env, self.which)), \
                mock.patch.object(settings.login_items, "list_items", return_value=[]):
            window.show_page("defaults")
            children = window.content.get_children()
            combos = [c for c in children if isinstance(c, Gtk.ComboBoxText)]
            # one combo per role (browser, mail, files, terminal, then editor, PDF, image,
            # audio, video, archive and calendar roles) because every installed app is a candidate
            self.assertEqual(len(combos), len(default_apps.ROLES))
            self.assertEqual([c.get_accessible().get_name() for c in combos[:4]],
                             ["Web browser", "E-mail", "File manager", "Terminal"])
            # Browser combo: recommended Firefox appears before non-MIME Foot
            combos[0].set_active_id("foot.desktop")
            self.assertEqual(combos[0].get_active_id(), "foot.desktop")
            combos[0].set_active_id("firefox.desktop")
            button = next(c for c in children if isinstance(c, Gtk.Button)
                          and c.get_label().startswith("Set web"))
            with mock.patch.object(default_apps, "set_default",
                                   return_value="Firefox") as setter:
                button.clicked()
            setter.assert_called_once_with("browser", "firefox.desktop", expected=None)

    def test_any_installed_app_can_be_selected_and_recommended_sort_first(self):
        self.apps()
        snap = default_apps.snapshot(self.env, self.which)
        browser = next(r for r in snap["roles"] if r["role"] == "browser")
        ids = [c["id"] for c in browser["candidates"]]
        self.assertEqual(ids[0], "firefox.desktop")
        self.assertTrue(browser["candidates"][0]["recommended"])
        self.assertIn("foot.desktop", ids)
        self.assertFalse(next(c for c in browser["candidates"] if c["id"] == "foot.desktop")["recommended"])
        self.assertEqual(
            default_apps.set_default("mail", "foot.desktop", expected=None, env=self.env, which=self.which),
            "foot",
        )

    def test_apply_riceware_defaults_only_writes_installed(self):
        self.apps()
        apps_dir = self.root / "data/applications"
        desktop(apps_dir / "ricepaper.desktop", Name="Ricepaper", Exec="ricepaper %F",
                MimeType="text/plain;")
        desktop(apps_dir / "riceview.desktop", Name="RiceView", Exec="riceview %F",
                MimeType="image/png;")
        applied = default_apps.apply_riceware_defaults(self.env, self.which)
        self.assertEqual(applied, {"editor": "ricepaper.desktop", "image": "riceview.desktop"})
        text = (self.root / "cfg/mimeapps.list").read_text()
        self.assertIn("text/plain=ricepaper.desktop;", text)
        self.assertIn("image/png=riceview.desktop;", text)
        self.assertNotIn("ricefield.desktop", text)
        self.assertNotIn("ricebale.desktop", text)


class AutostartTests(Env):
    def put(self, where, name, **keys):
        desktop(self.root / where / "autostart" / name, **keys)

    def test_filter_matrix(self):
        cases = {
            "ok": ({"Exec": "tool --x"}, None),
            "hidden": ({"Exec": "tool", "Hidden": "true"}, "Hidden"),
            "only-xfce": ({"Exec": "tool", "OnlyShowIn": "XFCE;"}, "OnlyShowIn"),
            "only-ricebowl": ({"Exec": "tool", "OnlyShowIn": "GNOME;RiceBowl;"}, None),
            "labwc": ({"Exec": "tool", "OnlyShowIn": "labwc;"}, None),
            "not-ricebowl": ({"Exec": "tool", "NotShowIn": "RiceBowl;"}, "NotShowIn"),
            "not-kde": ({"Exec": "tool", "NotShowIn": "KDE;"}, None),
            "tryexec": ({"Exec": "tool", "TryExec": "nonexistent"}, "TryExec"),
            "gnome-off": ({"Exec": "tool", "X-GNOME-Autostart-enabled": "false"}, "disabled"),
            "term": ({"Exec": "tool", "Terminal": "true"}, "Terminal"),
            "noexec": ({}, "no Exec"),
            "link": ({"Exec": "tool", "Type": "Link"}, "not an application"),
        }
        for name, (keys, _reason) in cases.items():
            self.put("cfg", name + ".desktop", **{"Name": name, **keys})
        run, skipped = autostart.plan(self.env, self.which)
        skipped = dict(skipped)
        for name, (_keys, reason) in cases.items():
            if reason:
                self.assertIn(reason, skipped[name + ".desktop"], name)
        self.assertEqual(sorted(e.name for e in run),
                         ["labwc", "not-kde", "ok", "only-ricebowl"])

    def test_user_overrides_system_by_filename_and_hidden_masks(self):
        self.put("etc", "a.desktop", Name="sys-a", Exec="tool")
        self.put("cfg", "a.desktop", Name="user-a", Exec="tool --user")
        self.put("etc", "b.desktop", Name="sys-b", Exec="tool")
        self.put("cfg", "b.desktop", Hidden="true")
        self.put("etc", "c.desktop", Name="sys-c", Exec="tool")
        run, skipped = autostart.plan(self.env, self.which)
        self.assertEqual([(e.name, e.argv) for e in run],
                         [("user-a", ("tool", "--user")), ("sys-c", ("tool",))])
        self.assertEqual(skipped, [("b.desktop", "Hidden")])

    def test_dedupe_of_session_services(self):
        for i, exe in enumerate(("nm-applet --indicator", "/usr/bin/xfce4-power-manager",
                                 "lxpolkit", "polkit-gnome-authentication-agent-1",
                                 "blueman-applet", "env FOO=1 xfsettingsd",
                                 "xfce4-notifyd", "mako", "tool")):
            self.put("etc", f"{i}.desktop", Name=exe, Exec=exe)
        run, skipped = autostart.plan(self.env, lambda n: "/bin/" + n)
        self.assertEqual([e.name for e in run], ["tool"])
        self.assertEqual(len(skipped), 8)
        self.assertTrue(all("RiceBowl session service" in r for _n, r in skipped))

    def test_x11_only_helpers_stay_out_of_the_wayland_session(self):
        for exe in ("touchegg", "/usr/bin/xiccd", "env FOO=1 light-locker", "tool"):
            self.put("etc", exe.split("/")[-1].split()[-1] + ".desktop", Name=exe, Exec=exe)
        run, skipped = autostart.plan(self.env, lambda n: "/bin/" + n)
        self.assertEqual([e.name for e in run], ["tool"])
        self.assertEqual(dict(skipped), {
            "touchegg.desktop": "touchegg only works on X11",
            "xiccd.desktop": "xiccd only works on X11",
            "light-locker.desktop": "light-locker only works on X11"})

    def test_exec_field_codes_and_quotes(self):
        self.assertEqual(autostart.exec_argv('tool "a b" %U --f=%f 100%%'),
                         ["tool", "a b", "--f=", "100%"])
        self.assertIsNone(autostart.exec_argv('tool "unterminated'))

    def test_session_starts_only_planned_entries_and_survives_spawn_errors(self):
        from ricebowl.de import session
        self.put("cfg", "ok.desktop", Name="ok", Exec="tool", Path=str(self.root))
        self.put("cfg", "x.desktop", Name="x", Exec="tool", OnlyShowIn="XFCE;")
        calls, background = [], []

        def spawn(cmd, **kwargs):
            calls.append((cmd, kwargs))
            return object()

        started = session._start_xdg_autostart(self.env, which=self.which, spawn=spawn,
                                               background=background)
        self.assertEqual((started, len(background)), (1, 1))
        self.assertEqual(calls[0][0], ["tool"])
        self.assertEqual(calls[0][1]["cwd"], str(self.root))
        failing = mock.Mock(side_effect=OSError("boom"))
        self.assertEqual(session._start_xdg_autostart(
            self.env, which=self.which, spawn=failing, background=[]), 0)


if __name__ == "__main__":
    unittest.main()
