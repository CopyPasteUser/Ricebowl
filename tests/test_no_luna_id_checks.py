"""M1-2 guard: forbid runtime `"xp-luna-columns"` recipe-ID checks outside profile mapping.

Runtime shell behaviour must check capability flags (`recipe.has(Feature::...)` in
Rust, `recipe.has_feature(...)` in Python), never compare `recipe.id == "xp-luna-columns"`.
Only the explicit profile-mapping, bundled-preset registry, first-login defaults,
unit-test fixtures, and docs may mention the literal.
"""

from __future__ import annotations

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LITERAL = '"xp-luna-columns"'

# Strictly bounded runtime allowlist: (relative path, allowed line substrings).
RUST_RUNTIME_ALLOWLIST: dict[str, tuple[str, ...]] = {
    "components/riceplate-wayland/src/recipe.rs": (
        'pub const LEGACY_LUNA_RECIPE_ID: &str = "xp-luna-columns";',
        '"xp-luna-columns" => (',
        'Some("xp-luna-columns"),',
    ),
}

PYTHON_RUNTIME_ALLOWLIST: dict[str, tuple[str, ...]] = {
    "ricebowl/de/recipes.py": (
        '"xp-luna-columns": Path(',
        'if self.schema_version <= 13 and self.recipe_id == "xp-luna-columns":',
    ),
    "ricebowl/de/plymouth_sync.py": (
        '"xp-luna-columns": "xp-luna",',
    ),
    "ricebowl/de/session.py": (
        'FIRST_LOGIN_RECIPE = "xp-luna-columns"',
    ),
    "ricebowl/de/settings.py": (
        'RICE_NAMES = {"classic": "Classic", "chrome": "Chrome", "xp-luna-columns": "Luna", "win10": "Cobalt"}',
        'recipes.change_selection("xp-luna-columns", expected_active="classic")',
        'recipes.change_selection("classic", expected_active="xp-luna-columns")',
        'return "xp-luna-columns"',
    ),
    "ricebowl/de/active_theme.py": (
        '"xp-luna-columns",',
        'if recipe.recipe_id in ("xp-luna", "xp-luna-columns")',
    ),
    "ricebowl/de/welcome.py": (
        '("xp-luna-columns", "Luna (Windows XP)"),',
        'if rice in ("phantom", "xp-luna-columns"):',
        '"xp-luna-columns": ((0.22, 0.52, 0.28),',
    ),
}


def _rust_test_module_start(lines: list[str]) -> int | None:
    """Line index (1-based) of the file's trailing `#[cfg(test)] mod tests` block."""
    for idx in range(len(lines) - 1, -1, -1):
        if re.match(r"^\s*mod\s+tests\s*\{", lines[idx]):
            if idx > 0 and lines[idx - 1].strip() == "#[cfg(test)]":
                return idx
            return idx + 1
    return None


class NoLunaIdChecksTests(unittest.TestCase):
    def test_rust_runtime_has_no_xp_luna_columns_literal_outside_profile_mapping(self):
        rust_root = ROOT / "components/riceplate-wayland/src"
        offenders: list[str] = []
        for path in sorted(rust_root.rglob("*.rs")):
            rel = path.relative_to(ROOT).as_posix()
            lines = path.read_text(encoding="utf-8").splitlines()
            test_start = _rust_test_module_start(lines)
            allowed = RUST_RUNTIME_ALLOWLIST.get(rel, ())
            for lineno, line in enumerate(lines, 1):
                if test_start is not None and lineno >= test_start:
                    break
                if LITERAL in line and not any(token in line for token in allowed):
                    offenders.append(f"{rel}:{lineno}: {line.strip()}")
        self.assertEqual(offenders, [], "Forbidden runtime XP Luna ID check(s) in Rust:\n"
                         + "\n".join(offenders))

    def test_python_runtime_has_no_xp_luna_columns_literal_outside_profile_mapping(self):
        py_root = ROOT / "ricebowl"
        offenders: list[str] = []
        for path in sorted(py_root.rglob("*.py")):
            rel = path.relative_to(ROOT).as_posix()
            allowed = PYTHON_RUNTIME_ALLOWLIST.get(rel, ())
            for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                if (LITERAL in line or "'xp-luna-columns'" in line) and not any(
                        token in line for token in allowed):
                    offenders.append(f"{rel}:{lineno}: {line.strip()}")
        self.assertEqual(offenders, [], "Forbidden runtime XP Luna ID check(s) in Python:\n"
                         + "\n".join(offenders))


if __name__ == "__main__":
    unittest.main()
