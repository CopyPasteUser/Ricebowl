"""Schema v14 shell profile and capabilities: Rust/Python parity and preservation."""

from __future__ import annotations

import copy
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from ricebowl.de import (catalog, creator_contract, creator_runtime_parity,
                        creator_schema, creator_workspace, drafts, pack,
                        recipes, review)

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests/fixtures/recipe-v14"
SHIPPED = ROOT / "examples/wayland/xp-luna-columns.json"


def _container(document, pointer):
    parts = [part.replace("~1", "/").replace("~0", "~") for part in pointer.split("/")[1:]]
    current = document
    for part in parts[:-1]:
        current = current[int(part)] if isinstance(current, list) else current[part]
    return current, parts[-1]


def apply_ops(document, ops):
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


def load_cases():
    return json.loads((FIXTURES / "cases.json").read_text(encoding="utf-8"))


def case_bytes(case):
    base = json.loads((ROOT / case["base"]).read_text(encoding="utf-8"))
    return (json.dumps(apply_ops(base, case["ops"]), indent=2) + "\n").encode("utf-8")


class SchemaV14ParityTests(unittest.TestCase):
    def test_shared_v14_fixture_cases_match_contract(self):
        cases = load_cases()
        self.assertEqual(cases["fixture_version"], 1)
        names = [case["name"] for case in cases["cases"]]
        self.assertEqual(len(names), len(set(names)))
        self.assertGreaterEqual(len(names), 18)
        for case in cases["cases"]:
            with self.subTest(case=case["name"]):
                raw = case_bytes(case)
                if not case["valid"]:
                    with self.assertRaises(recipes.RecipeError):
                        recipes.parse(raw)
                    continue
                parsed = recipes.parse(raw)
                self.assertEqual(review._manifest(parsed), json.loads(raw))
                if "effective_shell" in case:
                    eff = parsed.effective_shell
                    self.assertEqual(
                        {"profile": eff.profile, "features": list(eff.features)},
                        case["effective_shell"],
                    )

    def test_rust_and_python_shell_vocabularies_stay_in_sync(self):
        source = (ROOT / "components/riceplate-wayland/src/recipe.rs").read_text(encoding="utf-8")
        for profile in sorted(recipes.SHELL_PROFILES):
            self.assertIn(f'"{profile}"', source)
        for feature in sorted(recipes.SHELL_FEATURES):
            self.assertIn(f'"{feature}"', source)
        self.assertIn(f"const MAX_SHELL_FEATURES: usize = {recipes.MAX_SHELL_FEATURES};", source)

    def test_has_feature_rejects_unknown_name(self):
        parsed = recipes.parse(SHIPPED.read_bytes())
        self.assertTrue(parsed.has_feature("taskbar.xp_chrome"))
        self.assertEqual(parsed.shell_profile, "xp-luna")
        with self.assertRaises(ValueError):
            parsed.has_feature("not.a.feature")

    def test_downstream_modules_preserve_shell_block_and_handle_v14(self):
        data = json.loads(SHIPPED.read_text(encoding="utf-8"))
        data["schema_version"] = 14
        data["id"] = "meridian-v14-test"
        data["shell"] = {
            "profile": "meridian",
            "features": ["typography.proportional_ui"],
        }
        raw = (json.dumps(data, indent=2) + "\n").encode("utf-8")
        parsed = recipes.parse(raw)
        self.assertEqual(parsed.shell_profile, "meridian")
        self.assertTrue(parsed.has_feature("typography.proportional_ui"))
        self.assertFalse(parsed.has_feature("taskbar.xp_chrome"))

        # catalog / creator_contract / creator_schema advertise v14
        self.assertIn(14, catalog.describe()["recipe"]["schema_versions"])
        self.assertIn(14, creator_contract.describe_ricepack()["recipe_schema_versions"])
        self.assertIn(14, creator_contract.describe_creator_api()["feature_negotiation"]["recipe_schema_versions"])
        schema = creator_schema.describe(14)
        self.assertEqual(schema["x-ricebowl-recipe-version"], 14)

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            env = {**os.environ, "XDG_CONFIG_HOME": str(root / "cfg"),
                   "XDG_DATA_HOME": str(root / "data"),
                   "XDG_STATE_HOME": str(root / "state"),
                   "HOME": str(root / "home")}
            (root / "state").mkdir(mode=0o700)
            recipe_path = root / "meridian-v14-test.json"
            recipe_path.write_bytes(raw)
            os.chmod(recipe_path, 0o600)

            with mock.patch.dict(os.environ, env, clear=False):
                # review preserves shell block and reports semantic diff on shell
                rev = review.review(str(recipe_path))
                self.assertTrue(rev["ok"])
                self.assertEqual(rev["recipe"]["shell"], data["shell"])
                other = copy.deepcopy(data)
                other["shell"]["features"] = ["typography.proportional_ui", "clock.luna_format"]
                changes = review.semantic_changes(rev["recipe"], review._manifest(
                    recipes.parse(json.dumps(other).encode("utf-8"))))
                self.assertEqual([c["path"] for c in changes], ["/shell/features"])

                # drafts.create_edit on a non-shell property preserves "shell" verbatim
                edit_file = root / "edit.json"
                edit_file.write_text(json.dumps({
                    "edit_version": 1,
                    "operations": [{"op": "set", "path": "/name", "value": "Meridian Renamed"}],
                }), encoding="utf-8")
                draft_out = root / "draft-out.json"
                created = drafts.create_edit(
                    recipe_token=str(recipe_path),
                    edit_source=edit_file,
                    destination=draft_out,
                )
                self.assertTrue(created["ok"])
                edited = json.loads(draft_out.read_text(encoding="utf-8"))
                self.assertEqual(edited["shell"], data["shell"])
                self.assertEqual(edited["schema_version"], 14)

                # drafts refuses direct edits to /shell clearly
                bad_edit = root / "bad-edit.json"
                bad_edit.write_text(json.dumps({
                    "edit_version": 1,
                    "operations": [{"op": "set", "path": "/shell", "value": {"profile": "generic", "features": []}}],
                }), encoding="utf-8")
                with self.assertRaises(drafts.DraftError) as ctx:
                    drafts.check_edit(recipe_token=str(recipe_path), edit_source=bad_edit)
                self.assertEqual(ctx.exception.code, "unsupported_operation")

                # pack export + inspect handles v14 and preserves "shell" verbatim in archive
                pack_path = root / "meridian-v14.ricepack"
                exported = pack.export_pack(str(recipe_path), pack_path)
                self.assertTrue(exported["ok"])
                self.assertEqual(exported["manifest"]["recipe"]["schema_version"], 14)
                inspected = pack.inspect_pack(pack_path)
                self.assertTrue(inspected["ok"])
                self.assertEqual(inspected["compatibility"]["recipe_schema_version"], 14)
                import zipfile
                with zipfile.ZipFile(pack_path) as archive:
                    packed_recipe = json.loads(archive.read("recipe.json").decode("utf-8"))
                self.assertEqual(packed_recipe["shell"], data["shell"])

                # creator_runtime_parity handles v14 cleanly
                parity = creator_runtime_parity.describe(str(recipe_path))
                self.assertEqual(parity["recipe"]["schema_version"], 14)

                # creator_workspace fork from installed v14 preserves "shell" verbatim
                installed_dir = root / "cfg" / "ricebowl" / "recipes"
                installed_dir.mkdir(parents=True, exist_ok=True)
                os.chmod(root / "cfg", 0o700)
                os.chmod(root / "cfg" / "ricebowl", 0o700)
                os.chmod(installed_dir, 0o700)
                installed = installed_dir / "meridian-v14-test.json"
                installed.write_bytes(raw)
                os.chmod(installed, 0o600)
                forked = creator_workspace.create_draft_from_installed(
                    "meridian-v14-test",
                    expected_sha256=rev["summary"]["semantic_sha256"],
                )
                forked_data = json.loads(forked.path.read_text(encoding="utf-8"))
                self.assertEqual(forked_data["schema_version"], 14)
                self.assertEqual(forked_data["shell"], data["shell"])


if __name__ == "__main__":
    unittest.main()
