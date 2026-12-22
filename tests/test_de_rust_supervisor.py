"""Tests for the Rust session supervisor handover and transaction helpers."""
from __future__ import annotations

import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from ricebowl.de import recipes, rust_supervisor


class RustSupervisorTests(unittest.TestCase):
    def test_should_use_rust_eligibility_and_fallbacks(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = Path(tmp) / "cfg"
            cfg.mkdir(mode=0o700)
            with mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": str(cfg)}):
                meridian = recipes.load("meridian")
                luna = recipes.load("xp-luna-columns")
                win10 = recipes.load("win10")
        with mock.patch("ricebowl.de.rust_supervisor.check_binary", return_value="/usr/bin/riceplate-native"):
            for rice in (meridian, luna, win10):
                self.assertEqual(
                    rust_supervisor.should_use_rust({}, panel_mode="native", recipe=rice),
                    "/usr/bin/riceplate-native",
                )
            self.assertIsNone(
                rust_supervisor.should_use_rust(
                    {"RICEBOWL_DE_SUPERVISOR": "python"}, panel_mode="native", recipe=meridian
                )
            )
            self.assertIsNone(
                rust_supervisor.should_use_rust(
                    {"RICEBOWL_DE_SUPERVISOR": "python"}, panel_mode="native", recipe=luna
                )
            )
            self.assertEqual(
                rust_supervisor.should_use_rust(
                    {"RICEBOWL_DE_SUPERVISOR": "rust"}, panel_mode="native", recipe=luna
                ),
                "/usr/bin/riceplate-native",
            )
            self.assertIsNone(
                rust_supervisor.should_use_rust({}, panel_mode="waybar", recipe=meridian)
            )
            self.assertIsNone(
                rust_supervisor.should_use_rust(
                    {}, panel_mode="native", recipe=meridian, spawn=lambda *a, **kw: None
                )
            )

    def test_checked_tx_path_refuses_symlinks_and_outside_runtime(self):
        with tempfile.TemporaryDirectory() as tmp:
            rt = Path(tmp) / "rt"
            rt.mkdir(mode=0o700)
            outside = Path(tmp) / "outside.json"
            outside.write_text("{}", encoding="utf-8")
            link = rt / "link.json"
            link.symlink_to(outside)
            env = {"XDG_RUNTIME_DIR": str(rt)}
            with self.assertRaises(ValueError):
                rust_supervisor._checked_tx_path(str(outside), env)
            with self.assertRaises(ValueError):
                rust_supervisor._checked_tx_path(str(link), env)
            real = rt / "tx.json"
            real.write_text("{}", encoding="utf-8")
            real.chmod(0o600)
            self.assertEqual(rust_supervisor._checked_tx_path(str(real), env), real)

    def _login_plan(self, **extra):
        """The plan of a full (not nested) login, with every helper installed."""
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            for name in ("run", "cfg/autostart", "state", "xdg"):
                (base / name).mkdir(mode=0o700, parents=True)
            (base / "cfg").chmod(0o700)
            (base / "cfg/autostart/tool.desktop").write_text(
                "[Desktop Entry]\nType=Application\nName=Tool\nExec=/bin/true\n",
                encoding="utf-8")
            env = {"XDG_RUNTIME_DIR": str(base / "run"), "XDG_CONFIG_HOME": str(base / "cfg"),
                   "XDG_STATE_HOME": str(base / "state"), "XDG_CONFIG_DIRS": str(base / "xdg"),
                   "HOME": tmp, "WAYLAND_DISPLAY": "wayland-9", "RICEBOWL_DE_NESTED": "0",
                   **extra}
            with mock.patch.dict(os.environ, env, clear=True), \
                    mock.patch("ricebowl.de.rust_supervisor.handover") as handover, \
                    mock.patch("ricebowl.de.session._apply_saved_displays"), \
                    mock.patch("ricebowl.de.rice_sounds.play"), \
                    mock.patch("ricebowl.de.wallpaper_tint.publish"), \
                    mock.patch("ricebowl.de.session_services.polkit_agents",
                               return_value=["/usr/libexec/some-agent", "/usr/libexec/other"]):
                recipe = recipes.load("win10")
                rust_supervisor.plan_and_handover(
                    "/usr/bin/riceplate-native", env=dict(env), selected="win10",
                    recipe=recipe, nested=False, private_bus=False,
                    which=lambda name: f"/usr/bin/{name}", base=base, plate_config_dir=None)
            return handover.call_args.args[1]

    def test_a_full_login_starts_every_companion(self):
        plan = self._login_plan()
        names = [service["name"] for service in plan["optional_services"]]
        self.assertIn("polkit authentication agent", names)
        self.assertIsNotNone(plan["battery_watch"])
        self.assertIsNotNone(plan["udisks_watch"])
        commands = [child["argv"] for child in plan["one_shot_children"]]
        self.assertTrue(any("handle-power-key" in " ".join(argv) for argv in commands))
        self.assertIn(["/bin/true"], commands)

    def test_switching_off_the_password_prompt_keeps_the_other_companions(self):
        full, reduced = self._login_plan(), self._login_plan(RICEBOWL_DISABLE_POLKIT_AGENT="1")
        self.assertNotIn("polkit authentication agent",
                         [service["name"] for service in reduced["optional_services"]])
        for key in ("one_shot_children", "udisks_watch", "battery_watch"):
            self.assertEqual(len(full[key]), len(reduced[key]), key)

    def test_handover_cleans_plan_on_exec_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            rt = Path(tmp) / "rt"
            rt.mkdir(mode=0o700)
            with mock.patch("ricebowl.de.rust_supervisor.os.execvpe", side_effect=OSError("boom")):
                rust_supervisor.handover("/nonexistent", {"version": 1}, {"XDG_RUNTIME_DIR": str(rt)})
            self.assertEqual(list(rt.iterdir()), [])

    def test_wallpaper_command_prefers_native_and_supports_swaybg_fallback(self):
        img = Path("/tmp/bg.jpg")
        both = {"riceplate-native": "/usr/bin/riceplate-native", "swaybg": "/usr/bin/swaybg"}
        self.assertEqual(
            rust_supervisor.wallpaper_command(both.get, img, "fill", {}),
            ["/usr/bin/riceplate-native", "--wallpaper", "--image", str(img), "--mode", "fill"],
        )
        self.assertEqual(
            rust_supervisor.wallpaper_command(both.get, img, "fit", {"RICEBOWL_WALLPAPER_BACKEND": "swaybg"}),
            ["/usr/bin/swaybg", "--image", str(img), "--mode", "fit"],
        )
        only_swaybg = {"swaybg": "/usr/bin/swaybg"}
        self.assertEqual(
            rust_supervisor.wallpaper_command(only_swaybg.get, img, "fill", {}),
            ["/usr/bin/swaybg", "--image", str(img), "--mode", "fill"],
        )
        self.assertIsNone(rust_supervisor.wallpaper_command({}.get, img, "fill", {}))
