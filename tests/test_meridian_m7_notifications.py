"""M7-3: Meridian Mako banner configuration generator tests."""

from __future__ import annotations

import unittest

from ricebowl.de import notification_prefs


class MeridianNotificationConfigTests(unittest.TestCase):
    def test_meridian_light_and_dark_banners_are_bounded_and_top_right(self):
        for dark, expected_bg in ((False, "#f4f5f8"), (True, "#232730")):
            with self.subTest(dark=dark):
                rendered = notification_prefs.render_session(
                    None, luna=False, meridian=True, meridian_dark=dark
                )
                self.assertIsNotNone(rendered)
                assert rendered is not None
                self.assertLessEqual(len(rendered.encode("utf-8")), 2048)
                self.assertIn("anchor=top-right", rendered)
                self.assertIn("border-radius=12", rendered)
                self.assertIn("margin=32,12,0,0", rendered)
                self.assertIn(f"background-color={expected_bg}", rendered)
                self.assertIn("font=Inter 10", rendered)
                self.assertIn("[mode=ricebowl-do-not-disturb]", rendered)

    def test_luna_and_default_outputs_remain_unchanged(self):
        self.assertIsNone(notification_prefs.render_session(None, luna=False))
        luna_cfg = notification_prefs.render_session(None, luna=True)
        self.assertIsNotNone(luna_cfg)
        assert luna_cfg is not None
        self.assertIn("anchor=bottom-right", luna_cfg)
        self.assertIn("background-color=#ffffe1", luna_cfg)


if __name__ == "__main__":
    unittest.main()
