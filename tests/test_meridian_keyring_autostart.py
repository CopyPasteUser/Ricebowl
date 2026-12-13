import re
import subprocess
import unittest
from pathlib import Path

AUTOSTART = Path(__file__).resolve().parents[1] / "macrice/de/resources/labwc/autostart"


class KeyringAutostartTests(unittest.TestCase):
    def test_script_is_valid_shell(self):
        subprocess.run(["sh", "-n", str(AUTOSTART)], check=True)

    def test_keyring_start_is_session_only_and_secrets_only(self):
        text = AUTOSTART.read_text(encoding="utf-8")
        guard = text.index('if [ "${RICEBOWL_DE_NESTED:-0}" != 1 ]')
        start = text.index("gnome-keyring-daemon --start")
        self.assertGreater(start, guard)
        self.assertIn("--components=secrets", text)
        # Only the Secret Service: no ssh/pkcs11 components, never a second login keyring.
        self.assertIsNone(re.search(r"--components=[^ \n]*(ssh|pkcs11|gpg)", text))
        self.assertNotIn("--login", text)
        self.assertNotIn("--replace", text)

    def test_wifi_script_rejects_unknown_argument(self):
        script = Path(__file__).resolve().parents[1] / "scripts/ricebowl-wifi-powersave"
        result = subprocess.run(["sh", str(script), "bogus"], capture_output=True, text=True)
        self.assertEqual(result.returncode, 2)


if __name__ == "__main__":
    unittest.main()
