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
