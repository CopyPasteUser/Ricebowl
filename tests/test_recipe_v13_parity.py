"""Schema v13 XP Start / Quick Launch vocabulary: shared fixtures and Creator round trip.

The same ``tests/fixtures/recipe-v13/cases.json`` drives the Rust parser test
(``recipe::tests::v13_shared_fixture_cases_match_python``); both must agree on
validity and on the exposed Start menu structure.
"""

import copy
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from ricebowl import creator_gui
from ricebowl.de import (catalog, creator_runtime_parity, creator_schema,
                        creator_workspace as workspace, drafts, pack, recipes, review)

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests/fixtures/recipe-v13"
SHIPPED = ROOT / "examples/wayland/xp-luna-columns.json"
V12_LUNA = ROOT / "tests/fixtures/recipe-v12/xp-luna-columns-v12.json"


def _container(document, pointer):
    parts = [part.replace("~1", "/").replace("~0", "~") for part in pointer.split("/")[1:]]
    current = document
    for part in parts[:-1]:
        current = current[int(part)] if isinstance(current, list) else current[part]
    return current, parts[-1]


def apply_ops(document, ops):
    """The fixture mini-language; recipe.rs implements the identical rules."""
    document = copy.deepcopy(document)
    for op in ops:
        container, key = _container(document, op[1])
        if op[0] == "set":
            if isinstance(container, list):
                index = int(key)
                if index == len(container):
                    container.append(op[2])
                else:
                    container[index] = op[2]
            else:
                container[key] = op[2]
        elif op[0] == "delete":
            del container[int(key) if isinstance(container, list) else key]
        else:
            raise AssertionError(f"unknown fixture op {op[0]}")
    return document


def start_summary(recipe):
    """Python view of the structure Rust exposes as ``NativeMenu.start``."""
    if not (recipe.schema_version >= 13 and recipe.menu_presentation == "columns"
            and recipe.menu_palette is not None):
        return None
    groups = recipe.menu[1]
    limits = {item.kind: item.limit for item in groups[0].content}
    return {"pinned": list(groups[0].actions[:-1]),
            "pinned_limit": limits.get("pinned", 0),
            "frequent_limit": limits.get("frequent", 0),
            "right": [list(group.actions) for group in groups[1:-1]],
            "footer": list(groups[-1].actions)}


def load_cases():
    return json.loads((FIXTURES / "cases.json").read_text(encoding="utf-8"))


def case_bytes(case):
    base = json.loads((ROOT / case["base"]).read_text(encoding="utf-8"))
    return (json.dumps(apply_ops(base, case["ops"]), indent=2) + "\n").encode("utf-8")


class SharedFixtureTests(unittest.TestCase):
    def test_every_case_matches_its_declared_validity_and_structure(self):
        cases = load_cases()
        self.assertEqual(cases["fixture_version"], 1)
        names = [case["name"] for case in cases["cases"]]
        self.assertEqual(len(names), len(set(names)))
        self.assertGreaterEqual(sum(not case["valid"] for case in cases["cases"]), 30)
        for case in cases["cases"]:
            with self.subTest(case=case["name"]):
                raw = case_bytes(case)
                if not case["valid"]:
                    with self.assertRaises(recipes.RecipeError):
                        recipes.parse(raw)
                    continue
                parsed = recipes.parse(raw)
                self.assertEqual(review._manifest(parsed), json.loads(raw))
                if "start" in case:
                    self.assertEqual(start_summary(parsed), case["start"])

    def test_raw_duplicate_key_is_the_only_defect(self):
        for case in load_cases()["raw_cases"]:
            raw = (FIXTURES / case["file"]).read_text(encoding="utf-8")
            with self.assertRaises(recipes.RecipeError):
                recipes.parse(raw.encode())
            control = raw.replace(case["control_remove"], "", 1)
            self.assertNotEqual(control, raw)
            self.assertEqual(recipes.parse(control.encode()).schema_version, 13)

    def test_oversize_recipe_rejected_at_the_shared_byte_limit(self):
        raw = SHIPPED.read_bytes().rstrip(b"\n")
        exact = raw + b" " * (recipes.MAX_RECIPE_BYTES - len(raw))
        self.assertEqual(recipes.parse(exact).schema_version, 13)
        with self.assertRaises(recipes.RecipeError):
            recipes.parse(exact + b" ")

    def test_one_vocabulary_with_version_gates(self):
        self.assertEqual(recipes.START_MENU_ACTIONS, {
            "internet", "email", "recent-documents", "printers", "search", "network",
            "turn-off", "log-off"})
        self.assertTrue(recipes.START_MENU_ACTIONS <= recipes.MENU_ACTIONS)
        self.assertFalse(recipes.START_MENU_ACTIONS & recipes.menu_actions_for(12))
        self.assertEqual(recipes.menu_actions_for(13), recipes.MENU_ACTIONS)
        self.assertEqual(recipes.panel_actions_for(12), recipes.PANEL_ACTIONS)
        self.assertEqual(recipes.panel_actions_for(13) - recipes.PANEL_ACTIONS,
                         {"internet", "email"})
        self.assertFalse(recipes.START_MENU_ACTIONS & recipes.ICON_ACTIONS - {"network", "internet"})
        # Rust names the same identifiers; keep its tables textually in sync.
        source = (ROOT / "components/riceplate-wayland/src/recipe.rs").read_text()
        for action in sorted(recipes.MENU_ACTIONS | recipes.QUICK_LAUNCH_ACTIONS):
            self.assertIn(f'"{action}"', source)
        for name, value in (("MAX_START_GROUPS", recipes.MAX_START_GROUPS),
                            ("MAX_START_RIGHT_ACTIONS", recipes.MAX_START_RIGHT_ACTIONS),
                            ("MAX_START_FOOTER_ACTIONS", recipes.MAX_START_FOOTER_ACTIONS),
                            ("MAX_START_PINNED", recipes.MAX_START_PINNED),
                            ("MAX_START_FREQUENT", recipes.MAX_START_FREQUENT),
                            ("MAX_START_LEFT_ITEMS", recipes.MAX_START_LEFT_ITEMS)):
            self.assertIn(f"const {name}: usize = {value};", source)


class V12CompatibilityTests(unittest.TestCase):
    def test_every_v12_recipe_in_the_repository_still_loads_unchanged(self):
        found = []
        for path in sorted(ROOT.rglob("*.json")):
            if {".git", "target", "node_modules", "dist"} & set(path.relative_to(ROOT).parts):
                continue
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except (UnicodeError, ValueError):
                continue
            if type(data) is not dict or data.get("schema_version") != 12 or "panel" not in data:
                continue
            found.append(path.relative_to(ROOT).as_posix())
            parsed = recipes.parse(path.read_bytes())
            self.assertEqual(parsed.schema_version, 12)
            self.assertEqual(review._manifest(parsed), data, path)
        self.assertIn("examples/wayland/xp-luna.json", found)
        self.assertIn("tests/fixtures/recipe-v12/xp-luna-columns-v12.json", found)

    def test_frozen_v12_luna_columns_keeps_the_v12_contract(self):
        parsed = recipes.parse(V12_LUNA.read_bytes())
        self.assertEqual(parsed.height, 40)
        self.assertEqual([group.title for group in parsed.menu[1]],
                         ["Programs", "Places", "Session"])
        self.assertIsNone(start_summary(parsed))


class ShippedLunaTests(unittest.TestCase):
    def test_shipped_luna_is_the_xp_start_structure_with_a_30px_taskbar(self):
        data = json.loads(SHIPPED.read_text(encoding="utf-8"))
        parsed = recipes.parse(SHIPPED.read_bytes())
        self.assertEqual(parsed.schema_version, 13)
        self.assertEqual(parsed.height, 30)  # Decision D3.
        self.assertEqual(review._manifest(parsed), data)
        self.assertEqual(start_summary(parsed)["right"][0][1], "recent-documents")
        # Panel layout, artwork and desktop icons are unchanged from v12.
        # P1-9 added exactly one status component (the Bluetooth tray icon,
        # hidden at runtime without an adapter); everything else is v12.
        frozen = json.loads(V12_LUNA.read_text(encoding="utf-8"))

        def without_bluetooth(node):
            if isinstance(node, list):
                return [without_bluetooth(item) for item in node
                        if not (isinstance(item, dict) and item.get("ref") == "bluetooth-indicator"
                                or isinstance(item, dict) and item.get("id") == "bluetooth-indicator")]
            if isinstance(node, dict):
                return {key: without_bluetooth(value) for key, value in node.items()}
            return node

        data_v12 = without_bluetooth(data)
        # P1-3 (decision O-7): the classic desktop set; Programs, Terminal
        # and Lock were dropped, the rest of `desktop` is v12.
        base_icons = [icon for icon in frozen["desktop"]["icons"]
                      if icon["action"] not in ("applications", "terminal", "lock", "trash")]
        frozen_desktop = {
            **frozen["desktop"],
            "icons": base_icons + [
                {"label": "Internet", "action": "internet", "x": 24, "y": 400},
                {"label": "Recycle Bin", "action": "trash", "x": 24, "y": 504},
            ],
        }
        self.assertEqual(data_v12["desktop"], frozen_desktop)
        for key in ("components", "colors", "tokens", "appearance",
                    "responsive", "artwork"):
            self.assertEqual(data_v12[key], frozen[key], key)
        # Luna later gained its own desktop gadgets (clock, calendar, vitals in
        # the Luna widget style); the reserved region narrowed to leave room.
        composition = data_v12["composition"]
        self.assertEqual(composition["widget_style"], "luna")
        self.assertEqual([w["kind"] for w in composition["widgets"]],
                         ["analog-clock", "calendar", "vitals", "weather", "media",
                          "storage", "net-speed", "notes", "timer", "updates"])
        self.assertEqual(composition["compact_hide_widgets"],
                         ["gadget-vitals", "gadget-weather", "gadget-music",
                          "gadget-storage", "gadget-net", "gadget-notes",
                          "gadget-timer", "gadget-updates"])
        self.assertEqual(frozen["composition"]["widgets"], [])
        self.assertEqual({**data_v12["panel"], "height": 40}, frozen["panel"])
        self.assertEqual(data["menu"]["colors"], frozen["menu"]["colors"])

    def test_waybar_and_labwc_fallbacks_never_fake_start_actions(self):
        parsed = recipes.parse(SHIPPED.read_bytes())
        root_menu = recipes.labwc_menu(parsed)
        for unavailable in ("internet", "email", "Printers", "Turn Off", "Recent"):
            self.assertNotIn(unavailable, root_menu)
        # Exactly one safe exit, never a duplicate emergency entry.
        self.assertEqual(root_menu.count('<action name="Exit" />'), 1)
        # A non-Luna v13 Start menu compiles log-off to labwc's own Exit.
        other = recipes.parse(json.dumps({**json.loads(SHIPPED.read_text()),
                                          "id": "start-demo"}).encode())
        other_menu = recipes.labwc_menu(other)
        self.assertIn('<item label="Log Off"><action name="Exit" /></item>', other_menu)
        self.assertEqual(other_menu.count('<action name="Exit" />'), 1)
        for unavailable in ("Printers", "Turn Off", "Recent", "Internet", "E-mail"):
            self.assertNotIn(unavailable, other_menu)
        quick = apply_ops(json.loads(SHIPPED.read_text()), [
            ["set", "/panel/layout/start/3", {"type": "action", "id": "internet",
                                              "label": "Internet"}],
            ["set", "/responsive/compact_layout/start/2",
             {"type": "action", "id": "internet", "label": "Internet"}]])
        config, _css = recipes.waybar_config(recipes.parse(json.dumps(quick).encode()),
                                             screen_width=1366)
        modules = json.loads(config)
        internet = next(value for key, value in modules.items()
                        if key.startswith("custom/rice-action-")
                        and value.get("format") == "Internet (N/A)")
        self.assertNotIn("on-click", internet)

    def test_catalog_and_contracts_describe_v13(self):
        info = catalog.describe()
        self.assertEqual(info["recipe"]["schema_versions"][-1], 14)
        catalog.validate_catalog_contract()
        menu = next(item for item in info["shell_components"] if item["id"] == "native-menu")
        self.assertEqual(menu["start_menu"]["since_schema"], 13)
        self.assertEqual(menu["start_menu"]["programs_column"]["content_sources"],
                         ["pinned", "frequent"])
        self.assertEqual(menu["start_menu"]["max_right_actions"], 12)
        parity = creator_runtime_parity.describe("xp-luna-columns")
        self.assertEqual(parity["recipe"]["schema_version"], 13)
        bindings = {row["binding"] for row in parity["components"] if row["kind"] == "menu-action"}
        self.assertTrue({"turn-off", "log-off", "recent-documents", "printers",
                         "internet", "email", "search"} <= bindings)


class CreatorV13Tests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        for name in ("state", "config", "data"):
            (self.root / name).mkdir(mode=0o700)
        environment = mock.patch.dict(os.environ, {
            "XDG_STATE_HOME": str(self.root / "state"),
            "XDG_CONFIG_HOME": str(self.root / "config"),
            "XDG_DATA_HOME": str(self.root / "data")})
        environment.start()
        self.addCleanup(environment.stop)

    def test_edit_schema_v13_extends_v12_without_changing_older_versions(self):
        def groups_spec(schema):
            for item in schema["properties"]["operations"]["items"]["oneOf"]:
                if item["properties"]["path"].get("const") == "/menu/groups":
                    return item["properties"]["value"]
            raise AssertionError("no /menu/groups edit")
        v13, v12 = creator_schema.describe(13), creator_schema.describe(12)
        self.assertEqual(v13["x-ricebowl-recipe-version"], 13)
        self.assertEqual(groups_spec(v13)["maxItems"], 6)
        group = groups_spec(v13)["items"]["properties"]
        self.assertEqual(group["actions"]["maxItems"], 12)
        self.assertTrue({"pinned", "frequent"} <= set(group["content"]["items"]["properties"]
                                                       ["type"]["enum"]))
        self.assertTrue(recipes.START_MENU_ACTIONS <= set(group["actions"]["items"]["enum"]))
        old = groups_spec(v12)["items"]["properties"]
        self.assertFalse(recipes.START_MENU_ACTIONS & set(old["actions"]["items"]["enum"]))
        self.assertNotIn("frequent", old["content"]["items"]["properties"]["type"]["enum"])
        with self.assertRaises(ValueError):
            creator_schema.describe(15)

    def test_drafts_accept_start_groups_only_from_v13(self):
        groups = json.loads(SHIPPED.read_text())["menu"]["groups"]
        self.assertTrue(drafts._allowed_value("/menu/groups", groups, 13))
        self.assertFalse(drafts._allowed_value("/menu/groups", groups, 12))
        broken = copy.deepcopy(groups)
        broken[1]["actions"].append("turn-off")
        self.assertFalse(drafts._allowed_value("/menu/groups", broken, 13))

    def test_creator_round_trip_edits_exports_and_reimports_v13(self):
        imported, source = recipes.import_recipe(SHIPPED)
        original = source.read_bytes()
        option = next(item for item in workspace.installed_editable()
                      if item["id"] == imported.recipe_id)
        self.assertEqual(option["schema_version"], 13)
        copied = workspace.create_draft_from_installed(
            imported.recipe_id, expected_sha256=option["semantic_sha256"])
        self.assertEqual(recipes.load(str(copied.path)).schema_version, 13)
        groups = json.loads(SHIPPED.read_text())["menu"]["groups"]
        groups[1]["actions"].append("network")
        groups[0]["content"][1]["limit"] = 4
        preview = workspace.preview_revision(copied.path, {"/menu/groups": groups},
                                             expected_sha256=copied.semantic_sha256)
        self.assertTrue(preview["ok"])
        updated, changes = workspace.save_revision(
            copied.path, {"/menu/groups": groups, "/panel/height": 32},
            expected_sha256=copied.semantic_sha256)
        self.assertEqual({change["path"] for change in changes},
                         {"/menu/groups", "/panel/height"})
        saved = recipes.load(str(updated.path))
        self.assertEqual(saved.schema_version, 13)
        self.assertEqual(start_summary(saved)["right"][0][-1], "network")
        self.assertEqual(start_summary(saved)["frequent_limit"], 4)
        archive = self.root / "luna-v13.ricepack"
        workspace.export_draft(updated, archive)
        self.assertTrue(pack.inspect_pack(archive)["valid"])
        reinstalled = pack.import_pack(archive)
        again = recipes.load(reinstalled["recipe_id"])
        self.assertEqual(review._manifest(again)["menu"], review._manifest(saved)["menu"])
        self.assertEqual(again.height, 32)
        self.assertEqual(source.read_bytes(), original)
        # An invalid Start edit is refused before any version is published.
        broken = copy.deepcopy(groups)
        broken[-1]["actions"] = ["log-off", "documents"]
        count = len(workspace.list_drafts())
        with self.assertRaises((workspace.WorkspaceError, recipes.RecipeError)):
            workspace.save_revision(updated.path, {"/menu/groups": broken},
                                    expected_sha256=updated.semantic_sha256)
        self.assertEqual(len(workspace.list_drafts()), count)
        self.assertIn("columns", creator_gui._choice_options(
            "/menu/presentation", ("tabs", "sidebar"), 13))


if __name__ == "__main__":
    unittest.main()
