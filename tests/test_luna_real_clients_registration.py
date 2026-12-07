"""Static checks for the real-client Luna smoke and the jq-aware notification-card smoke.

The compositor smokes themselves run only in the local CI root; these tests keep
the registration, the provisioning and the honest-limit wording from drifting.
"""
from __future__ import annotations

import ast
import os
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _read(relative: str) -> str:
    return (ROOT / relative).read_text(encoding="utf-8")


class RealClientsRegistrationTests(unittest.TestCase):
    def test_step_is_registered_with_every_tool_the_smoke_uses(self):
        catalog = _read("scripts/local_ci.py")
        entry = re.search(r'_s\("luna-real-clients".*?\n    _s\(', catalog, re.S)
        self.assertIsNotNone(entry, "luna-real-clients is not in the local CI catalog")
        for token in ("cmd:thunar", "cmd:gnome-text-editor", "cmd:featherpad", "py:pyatspi",
                      "cmd:wtype", "libqgtk3.so", 'needs="rust-build"'):
            self.assertIn(token, entry.group(0))
        self.assertTrue((ROOT / "scripts/local_ci/steps/luna-real-clients.sh").is_file())

    def test_provisioning_installs_what_the_new_smokes_need(self):
        provision = _read("scripts/local_ci/provision.sh")
        for package in ("jq", "gnome-text-editor", "featherpad", "qtwayland5", "thunar",
                        "qt5-gtk-platformtheme"):
            self.assertRegex(provision, rf"(?<![\w-]){re.escape(package)}(?![\w-])", package)

    def test_scripts_are_executable_and_python_parses(self):
        for relative in ("scripts/smoke_luna_real_clients.sh", "scripts/local_ci/steps/luna-real-clients.sh",
                         "scripts/probe_luna_virtual_input.sh"):
            self.assertTrue(os.access(ROOT / relative, os.X_OK), f"{relative} is not executable")
        for relative in ("scripts/smoke_luna_real_clients.py",
                         "scripts/smoke_luna_notification_card_driver.py"):
            ast.parse(_read(relative), filename=relative)

    def test_real_clients_smoke_runs_on_both_labwc_versions(self):
        step = _read("scripts/local_ci/steps/luna-real-clients.sh")
        self.assertIn("labwc-0.7.1", step)
        self.assertIn("/opt/labwc-sg5", step)

    def test_notification_card_keeps_the_named_needs_jq_state_covered(self):
        step = _read("scripts/local_ci/steps/luna-notification-card.sh")
        self.assertIn("nojq", step)
        smoke = _read("scripts/smoke_luna_notification_card.sh")
        self.assertIn("nojq)", smoke)
        driver = _read("scripts/smoke_luna_notification_card_driver.py")
        self.assertIn('"nojq": scenario_en', driver)
        self.assertIn("jq was supposed to be hidden", driver)

    def test_real_clients_smoke_states_its_limits(self):
        text = _read("scripts/smoke_luna_real_clients.py")
        for phrase in ("Not covered, by design", "touch/pen", "not the ThinkPad"):
            self.assertIn(phrase, text)


if __name__ == "__main__":
    unittest.main()
