"""schemas/rice-recipe.schema.json must stay in step with ricebowl/de/recipes.py.

recipes.py is authoritative. With the optional ``jsonschema`` package the
shipped examples and a few negative cases are validated against the schema;
without it those tests skip, and the pure-Python drift checks below still run.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from ricebowl.de import recipes

ROOT = Path(__file__).resolve().parents[1]
SCHEMA_PATH = ROOT / "schemas" / "rice-recipe.schema.json"
EXAMPLES = sorted((ROOT / "examples" / "wayland").glob("*.json"))
SCHEMA = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
DEFS = SCHEMA["$defs"]

try:
    import jsonschema
except ImportError:  # optional dev dependency
    jsonschema = None
needs_jsonschema = pytest.mark.skipif(
    jsonschema is None, reason="optional 'jsonschema' package not installed")


def _schema_errors(document: dict) -> list:
    validator = jsonschema.Draft202012Validator(SCHEMA)
    return list(validator.iter_errors(document))


def _load(name: str) -> dict:
    return json.loads((ROOT / "examples" / "wayland" / name).read_text(encoding="utf-8"))


# ---- drift checks: no third-party package needed ---------------------------

def test_schema_is_well_formed_json():
    assert SCHEMA["$schema"] == "https://json-schema.org/draft/2020-12/schema"
    assert SCHEMA["additionalProperties"] is False
    assert SCHEMA["properties"]["schema_version"] == {"type": "integer", "minimum": 1, "maximum": 14}


def test_catalog_lists_every_shell_profile():
    catalog = json.loads((ROOT / "docs/component-catalog.json").read_text(encoding="utf-8"))
    assert set(catalog["shell_profiles"]) == recipes.SHELL_PROFILES


def test_enums_match_recipes_constants():
    assert set(DEFS["bundledWallpaper"]["enum"]) == recipes.WALLPAPERS
    widget = DEFS["desktopWidget"]["oneOf"]
    assert set(widget[0]["properties"]["kind"]["enum"]) | {"text"} == recipes.DESKTOP_WIDGET_KINDS
    assert set(DEFS["composition"]["properties"]["widget_style"]["enum"]) == set(recipes.DESKTOP_WIDGET_STYLES)
    assert set(DEFS["desktopIcon"]["properties"]["action"]["enum"]) == recipes.ICON_ACTIONS
    assert set(DEFS["sections"]["properties"]["start"]["items"]["enum"]) == recipes.WIDGETS
    assert set(DEFS["shell"]["properties"]["profile"]["enum"]) == recipes.SHELL_PROFILES
    assert set(DEFS["shell"]["properties"]["features"]["items"]["enum"]) == recipes.SHELL_FEATURES
    assert set(DEFS["theme"]["properties"]["mode"]["enum"]) == recipes.THEME_MODES
    assert set(DEFS["theme"]["properties"]["typography"]["properties"]["family"]["enum"]) \
        == recipes.THEME_FONT_FAMILIES
    assert set(DEFS["bar"]["properties"]["outputs"]["enum"]) == recipes.BAR_OUTPUT_POLICIES
    assert set(DEFS["bar"]["properties"]["edge"]["enum"]) == recipes.BAR_EDGES
    assert set(DEFS["menuStart"]["properties"]["groups"]["items"]["properties"]["actions"]["items"]["enum"]) \
        == recipes.MENU_ACTIONS
    assert set(DEFS["menuGroupGeneric"]["properties"]["actions"]["items"]["enum"]) \
        == recipes.MENU_ACTIONS - recipes.START_MENU_ACTIONS
    status_then = DEFS["component"]["allOf"][1]
    assert set(status_then["then"]["properties"]["binding"]["enum"]) == recipes.COMPONENT_STATUS_BINDINGS
    assert set(status_then["else"]["properties"]["binding"]["enum"]) \
        == recipes.PANEL_ACTIONS | recipes.PANEL_CONTROLS


def test_layout_tiers_match_panel_actions():
    top = DEFS["layoutNode3_v13"]["oneOf"]
    ids = {tuple(sorted(n["properties"]["id"]["enum"])) for n in top
           if n["properties"]["type"].get("const") == "action"}
    assert ids == {tuple(sorted(recipes.PANEL_ACTIONS | recipes.QUICK_LAUNCH_ACTIONS))}
    old = DEFS["layoutNode3_v6"]["oneOf"]
    assert {tuple(sorted(n["properties"]["id"]["enum"])) for n in old
            if n["properties"]["type"].get("const") == "action"} == {tuple(sorted(recipes.PANEL_ACTIONS))}


def test_numeric_limits_match_recipes_constants():
    assert DEFS["composition"]["properties"]["widgets"]["maxItems"] == recipes.MAX_DESKTOP_WIDGETS
    assert SCHEMA["properties"]["components"]["maxItems"] == recipes.MAX_COMPONENT_DEFINITIONS
    assert SCHEMA["properties"]["bars"]["maxItems"] == recipes.MAX_BARS
    assert SCHEMA["properties"]["desktop"]["properties"]["icons"]["maxItems"] == recipes.MAX_DESKTOP_ICONS
    assert DEFS["shell"]["properties"]["features"]["maxItems"] == recipes.MAX_SHELL_FEATURES
    assert DEFS["layout_v13"]["properties"]["start"]["maxItems"] == recipes.MAX_LAYOUT_ROOTS
    for field, (low, high) in zip(recipes.METRIC_FIELDS, recipes.METRIC_LIMITS):
        prop = DEFS["metrics"]["properties"][field]
        assert (prop["minimum"], prop["maximum"]) == (low, high)


def test_recipes_py_agrees_negative_cases_are_really_invalid():
    for _name, mutate in _NEGATIVE.items():
        document = _load("heritage-composer-v10.json")
        mutate(document)
        with pytest.raises(recipes.RecipeError):
            recipes.parse(json.dumps(document).encode())


# ---- shipped examples and negative cases (need jsonschema) ----------------

@needs_jsonschema
@pytest.mark.parametrize("path", EXAMPLES, ids=lambda p: p.name)
def test_shipped_examples_validate(path):
    document = json.loads(path.read_text(encoding="utf-8"))
    assert _schema_errors(document) == []
    recipes.parse(path.read_bytes())  # and recipes.py agrees


def _unknown_kind(d):
    d["composition"]["widgets"][0] = {"id": "bogus", "kind": "hologram", "x": 1, "y": 1}


def _too_many_widgets(d):
    d["composition"]["widgets"] = [{"id": f"clock-{i}", "kind": "clock", "x": 10 * i, "y": 5}
                                   for i in range(recipes.MAX_DESKTOP_WIDGETS + 1)]
    d["composition"]["compact_hide_widgets"] = []


def _bad_color(d):
    d["colors"]["background"] = "red"


def _weather_before_v9(d):
    d["schema_version"] = 8
    for key in ("components", "appearance", "artwork"):
        d.pop(key, None)
    d["composition"]["widgets"] = [{"id": "wx", "kind": "weather", "x": 1, "y": 1}]
    d["composition"]["compact_hide_widgets"] = []


def _unknown_top_key(d):
    d["script"] = "rm -rf /"


def _bad_panel_action(d):
    d["panel"]["layout"]["start"].append(
        {"type": "action", "id": "rm-rf", "label": "Boom"})


_NEGATIVE = {
    "unknown-widget-kind": _unknown_kind,
    "too-many-widgets": _too_many_widgets,
    "bad-color": _bad_color,
    "weather-before-v9": _weather_before_v9,
    "unknown-top-level-key": _unknown_top_key,
    "unknown-panel-action": _bad_panel_action,
}


@needs_jsonschema
@pytest.mark.parametrize("name", sorted(_NEGATIVE))
def test_schema_rejects_what_recipes_py_rejects(name):
    document = copy.deepcopy(_load("heritage-composer-v10.json"))
    _NEGATIVE[name](document)
    assert _schema_errors(document), name


# ---- component catalog stays in step with recipes.py ----------------------

CATALOG = json.loads((ROOT / "docs" / "component-catalog.json").read_text(encoding="utf-8"))


def _ids(section: str, kind: str | None = None) -> set[str]:
    return {e["id"] for e in CATALOG[section] if kind is None or e["kind"] == kind}


def test_catalog_ids_match_recipes_constants():
    assert _ids("desktop_widgets") - {"component"} == recipes.DESKTOP_WIDGET_KINDS
    assert _ids("panel_widgets") == recipes.WIDGETS
    assert _ids("panel_actions", "panel-action") == recipes.PANEL_ACTIONS | recipes.QUICK_LAUNCH_ACTIONS
    assert _ids("panel_actions", "panel-control") == recipes.PANEL_CONTROLS
    assert _ids("menu_actions") == recipes.MENU_ACTIONS
    assert _ids("desktop_icon_actions") == recipes.ICON_ACTIONS
    assert set(CATALOG["widget_styles"]) == set(recipes.DESKTOP_WIDGET_STYLES)
    assert set(CATALOG["wallpapers"]) == recipes.WALLPAPERS
    assert set(CATALOG["shell_features"]) == recipes.SHELL_FEATURES
    assert CATALOG["limits"]["max_desktop_widgets"] == recipes.MAX_DESKTOP_WIDGETS
    assert CATALOG["limits"]["max_recipe_bytes"] == recipes.MAX_RECIPE_BYTES


def test_catalog_source_files_exist():
    def sources(node):
        if isinstance(node, dict):
            for key, value in node.items():
                if key == "source":
                    yield from value
                else:
                    yield from sources(value)
        elif isinstance(node, list):
            for item in node:
                yield from sources(item)
    missing = sorted(p for p in set(sources(CATALOG)) if not (ROOT / p).exists())
    assert missing == []
