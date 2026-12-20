import re
import subprocess
import unittest
from pathlib import Path

AUTOSTART = Path(__file__).resolve().parents[1] / "ricebowl/de/resources/labwc/autostart"


class KeyringAutostartTests(unittest.TestCase):
    def test_script_is_valid_shell(self):
        subprocess.run(["sh", "-n", str(AUTOSTART)], check=True)

    def test_keyring_is_not_started_by_autostart(self):
        text = AUTOSTART.read_text(encoding="utf-8")
        self.assertNotIn("gnome-keyring-daemon", text)

    def test_wifi_script_rejects_unknown_argument(self):
        script = Path(__file__).resolve().parents[1] / "scripts/ricebowl-wifi-powersave"
        result = subprocess.run(["sh", str(script), "bogus"], capture_output=True, text=True)
        self.assertEqual(result.returncode, 2)


if __name__ == "__main__":
    unittest.main()
