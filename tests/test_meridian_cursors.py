"""The shipped Meridian XCursor theme is well formed and complete."""
import struct
import unittest
from pathlib import Path

THEME = Path(__file__).resolve().parents[1] / "assets/cursors/RiceBowl-Meridian-Cursors"
REQUIRED = ("left_ptr", "text", "pointer", "grab", "grabbing", "wait", "sb_h_double_arrow",
            "sb_v_double_arrow", "size_fdiag", "size_bdiag", "move", "crosshair", "not-allowed")


class MeridianCursorTheme(unittest.TestCase):
    def test_required_cursors_exist_and_aliases_resolve(self):
        cursors = THEME / "cursors"
        for name in REQUIRED + ("default", "xterm", "hand2", "watch", "fleur"):
            self.assertTrue((cursors / name).is_file(), name)

    def test_every_file_is_a_valid_xcursor_with_all_sizes(self):
        for name in REQUIRED:
            data = (THEME / "cursors" / name).read_bytes()
            magic, header, version, count = struct.unpack_from("<4sIII", data)
            self.assertEqual((magic, header, version), (b"Xcur", 16, 0x10000), name)
            sizes = set()
            for index in range(count):
                kind, nominal, offset = struct.unpack_from("<III", data, 16 + 12 * index)
                self.assertEqual(kind, 0xFFFD0002, name)
                _, ctype, sub, ver, width, height, xhot, yhot, _delay = struct.unpack_from("<IIIIIIIII", data, offset)
                self.assertEqual((ctype, sub, ver), (0xFFFD0002, nominal, 1), name)
                self.assertTrue(0 <= xhot < width and 0 <= yhot < height, name)
                self.assertLessEqual(offset + 36 + width * height * 4, len(data), name)
                sizes.add(nominal)
            self.assertEqual(sizes, {24, 32, 48, 64}, name)

    def test_provenance_is_recorded(self):
        text = (THEME / "PROVENANCE.md").read_text(encoding="utf-8")
        self.assertIn("Original artwork", text)


if __name__ == "__main__":
    unittest.main()
