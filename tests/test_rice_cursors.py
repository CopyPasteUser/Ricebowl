"""The shipped RiceBowl XCursor themes are well formed, complete and distinct,
and a session applies the theme of its rice without touching anything else."""
import struct
import tempfile
import unittest
from pathlib import Path

from ricebowl.de import rice_cursors, window_chrome

ROOT = Path(__file__).resolve().parents[1] / "assets/cursors"
REQUIRED = ("left_ptr", "text", "pointer", "grab", "grabbing", "wait", "progress",
            "sb_h_double_arrow", "sb_v_double_arrow", "size_fdiag", "size_bdiag", "move",
            "crosshair", "not-allowed")


def images(path: Path) -> list[tuple[int, int, int, bytes]]:
    """(nominal size, width, height, ARGB pixels) of every image in a cursor file."""
    data = path.read_bytes()
    magic, header, version, count = struct.unpack_from("<4sIII", data)
    assert (magic, header, version) == (b"Xcur", 16, 0x10000), path
    out = []
    for index in range(count):
        _kind, nominal, offset = struct.unpack_from("<III", data, 16 + 12 * index)
        _, _ctype, _sub, _ver, width, height, _x, _y, _delay = struct.unpack_from("<IIIIIIIII", data, offset)
        out.append((nominal, width, height, data[offset + 36:offset + 36 + width * height * 4]))
    return out


def pixel(argb: bytes, width: int, x: int, y: int) -> tuple[int, int, int, int]:
    b, g, r, a = argb[(y * width + x) * 4:(y * width + x) * 4 + 4]
    return a, r, g, b


class ShippedThemes(unittest.TestCase):
    def test_every_rice_has_a_complete_theme_with_resolving_aliases(self):
        for look, name in rice_cursors.THEMES.items():
            cursors = ROOT / name / "cursors"
            for cursor in REQUIRED + ("default", "xterm", "hand2", "watch", "fleur",
                                      "left_ptr_watch"):
                self.assertTrue((cursors / cursor).is_file(), (look, cursor))
            self.assertTrue(rice_cursors.available(look), look)
            self.assertIn("Original artwork", (ROOT / name / "PROVENANCE.md").read_text())
            self.assertIn(f"Name=", (ROOT / name / "index.theme").read_text())

    def test_every_file_is_a_valid_xcursor_with_all_sizes(self):
        for name in rice_cursors.THEMES.values():
            for cursor in REQUIRED:
                data = (ROOT / name / "cursors" / cursor).read_bytes()
                _, _, _, count = struct.unpack_from("<4sIII", data)
                sizes = set()
                for index in range(count):
                    kind, nominal, offset = struct.unpack_from("<III", data, 16 + 12 * index)
                    self.assertEqual(kind, 0xFFFD0002, cursor)
                    _, ctype, sub, ver, width, height, xhot, yhot, _delay = struct.unpack_from(
                        "<IIIIIIIII", data, offset)
                    self.assertEqual((ctype, sub, ver), (0xFFFD0002, nominal, 1), cursor)
                    self.assertTrue(0 <= xhot < width and 0 <= yhot < height, cursor)
                    self.assertLessEqual(offset + 36 + width * height * 4, len(data), cursor)
                    sizes.add(nominal)
                self.assertEqual(sizes, {24, 32, 48, 64}, (name, cursor))

    def test_the_looks_differ_as_designed(self):
        """Meridian is black, Windows 10 white without shadow, Luna white with one."""
        def arrow(look):
            for nominal, width, _height, argb in images(ROOT / rice_cursors.THEMES[look] / "cursors/left_ptr"):
                if nominal == 32:
                    return width, argb
            raise AssertionError(look)

        def body(look):   # a point well inside the arrow
            width, argb = arrow(look)
            return pixel(argb, width, 7, 14)

        def shadow(look):  # just below-right of the arrow tip edge
            width, argb = arrow(look)
            return max(pixel(argb, width, x, 25)[0] for x in range(5, 8))

        self.assertLess(sum(body("meridian")[1:]), 120)
        self.assertGreater(sum(body("win10")[1:]), 700)
        self.assertGreater(sum(body("luna")[1:]), 700)
        self.assertEqual(shadow("win10"), 0)
        self.assertGreater(shadow("luna"), 0)

    def test_busy_cursors_are_animated(self):
        for name in rice_cursors.THEMES.values():
            for cursor in ("wait", "progress"):
                self.assertGreater(len(images(ROOT / name / "cursors" / cursor)), 4 * 4, (name, cursor))


class SessionCursors(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.config = Path(temp.name) / "ricebowl-labwc-test"
        self.config.mkdir(mode=0o700)

    def test_values_link_the_theme_privately(self):
        values = rice_cursors.values(self.config, "win10", {"XCURSOR_PATH": "/opt/icons"})
        icons = window_chrome.private_data_dir(self.config) / "icons"
        self.assertEqual(values, {"XCURSOR_THEME": "RiceBowl-Win10-Cursors",
                                  "XCURSOR_PATH": f"{icons}:/opt/icons"})
        self.assertTrue((icons / "RiceBowl-Win10-Cursors").is_symlink())
        self.assertEqual(rice_cursors.values(self.config, "classic", {}), {})
        self.assertEqual(rice_cursors.look_of(values), "win10")

    def test_an_older_private_copy_is_replaced_by_the_link(self):
        icons = window_chrome.private_data_dir(self.config) / "icons" / "RiceBowl-Meridian-Cursors"
        (icons / "cursors").mkdir(parents=True)
        rice_cursors.values(self.config, "meridian", {})
        self.assertTrue(icons.is_symlink())

    def test_environment_file_keeps_the_keyboard_lines(self):
        old = "XKB_DEFAULT_LAYOUT=de\nXKB_DEFAULT_VARIANT=,\nXCURSOR_THEME=Old\nXCURSOR_PATH=/x\n"
        text = rice_cursors.environment_text(old, {"XCURSOR_THEME": "RiceBowl-Luna-Cursors",
                                                   "XCURSOR_PATH": "/p:/q"})
        self.assertEqual(text, "XKB_DEFAULT_LAYOUT=de\nXKB_DEFAULT_VARIANT=,\n"
                               "XCURSOR_THEME=RiceBowl-Luna-Cursors\nXCURSOR_PATH=/p:/q\n")
        # A rice without its own theme gets the system default back.
        self.assertEqual(rice_cursors.environment_text(text, {}),
                         "XKB_DEFAULT_LAYOUT=de\nXKB_DEFAULT_VARIANT=,\nXCURSOR_THEME=default\n")
        self.assertEqual(rice_cursors.cursor_lines(text),
                         ["XCURSOR_THEME=RiceBowl-Luna-Cursors", "XCURSOR_PATH=/p:/q"])

    def test_write_environment_is_private_and_atomic(self):
        (self.config / "environment").write_text("XKB_DEFAULT_LAYOUT=us\n")
        rice_cursors.write_environment(self.config, {"XCURSOR_THEME": "RiceBowl-Win10-Cursors"})
        path = self.config / "environment"
        self.assertEqual(path.read_text(), "XKB_DEFAULT_LAYOUT=us\nXCURSOR_THEME=RiceBowl-Win10-Cursors\n")
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)


    def test_live_switch_hands_labwc_the_new_pointer(self):
        from ricebowl.de import rust_supervisor
        (self.config / "environment").write_text("XKB_DEFAULT_LAYOUT=de\nXCURSOR_THEME=RiceBowl-Win10-Cursors\n")
        rust_supervisor._switch_cursor(self.config, {"XCURSOR_THEME": "RiceBowl-Luna-Cursors",
                                                     "XCURSOR_PATH": "/p"})
        self.assertEqual((self.config / "environment").read_text(),
                         "XKB_DEFAULT_LAYOUT=de\nXCURSOR_THEME=RiceBowl-Luna-Cursors\nXCURSOR_PATH=/p\n")
        rust_supervisor._switch_cursor(self.config / "missing", {})   # reported, never raised

if __name__ == "__main__":
    unittest.main()
