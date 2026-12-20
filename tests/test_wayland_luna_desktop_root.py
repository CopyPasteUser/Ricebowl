"""XP Luna desktop root menu must execute only fixed native IPC requests."""
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

from ricebowl.de import recipes

ROOT = Path(__file__).resolve().parents[1]


class LunaDesktopRootMenuTest(unittest.TestCase):
    def test_only_luna_exposes_fixed_real_desktop_actions(self):
        luna = recipes.parse((ROOT / "examples/wayland/xp-luna-columns.json").read_bytes())
        xml = ET.fromstring(recipes.labwc_menu(luna))
        group = xml.find(".//menu[@id='root-menu']")
        self.assertIsNotNone(group)
        assert group is not None
        def shape(node):
            if node.tag == "separator":
                return "-"
            if node.tag == "menu":
                return (node.get("label"), [shape(child) for child in node])
            action = node.find("action")
            self.assertEqual(action.get("name"), "Execute")
            return (node.get("label"), action.get("command"))

        cmd = "riceplate-native --desktop-command "
        self.assertEqual([shape(node) for node in list(group)[:6]], [
            ("Arrange Icons By", [("Name", cmd + "arrange")]),
            ("Refresh", cmd + "refresh"),
            "-",
            ("New", [("Folder", cmd + "new-folder"),
                     ("Text Document", cmd + "new-text-document")]),
            "-",
            ("Properties", cmd + "properties"),
        ])
        self.assertEqual(group[6].tag, "separator")
        # Nested design previews never advertise writes to the real Desktop.
        nested = ET.fromstring(recipes.labwc_menu(luna, nested=True))
        self.assertFalse(nested.findall(".//menu[@id='luna-new']"))
        self.assertFalse(any("new-" in (node.get("command") or "")
                             for node in nested.iter("action")))
        # No unsupported XP entries (no selection-dependent or fake actions).
        labels = {node.get("label") for node in group.iter("item")}
        self.assertFalse(labels & {"Type", "Size", "Modified", "Shortcut", "Paste"})
        generic = recipes.parse((ROOT / "ricebowl/de/resources/recipes/classic.json").read_bytes())
        if generic.menu is not None:
            plain = ET.fromstring(recipes.labwc_menu(generic))
            self.assertFalse(plain.findall(".//menu[@label='Arrange Icons By']"))

    def test_native_quick_launch_actions_preserve_parser_and_rice_boundaries(self):
        parsed = recipes.parse((ROOT / "examples/wayland/xp-luna-columns.json").read_bytes())
        nodes = parsed.layout
        text = str(nodes)
        for name in ("show-desktop", "applications", "terminal"):
            self.assertIn(name, text)
        self.assertNotIn("rm -rf", recipes.labwc_menu(parsed))


if __name__ == "__main__":
    unittest.main()
