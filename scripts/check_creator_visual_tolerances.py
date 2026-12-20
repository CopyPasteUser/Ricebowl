#!/usr/bin/env python3
"""Enforce the approved SG4 visual tolerances on a Creator handoff capture directory.

  python3 -m scripts.check_creator_visual_tolerances --captures DIR

DIR is the output of `scripts.verify_wayland_creator_handoff` (real labwc
captures plus manifest.json with the native layout report). The captures are
compared with the committed reference captures in
docs/evidence/sg4/reference-captures/ using the measured, approved values in
docs/evidence/sg4/visual-tolerances.json. Exit 0 = within tolerance, 1 =
violation (each printed precisely), 2 = unusable input. Nothing is modified.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from ricebowl.de import visual_tolerances


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--captures", type=Path, required=True)
    parser.add_argument("--tolerances", type=Path, default=visual_tolerances.TOLERANCE_FILE)
    parser.add_argument("--references", type=Path, default=visual_tolerances.REFERENCE_DIR)
    options = parser.parse_args(argv)
    try:
        report = visual_tolerances.check_directory(
            options.captures, options.tolerances, options.references)
    except ValueError as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, sort_keys=True))
        return 2
    for problem in report["problems"]:
        print(f"VISUAL TOLERANCE VIOLATION: {problem}", file=sys.stderr)
    print(json.dumps({"ok": report["ok"], "checked": len(report["checked"]),
                      "violations": len(report["problems"]),
                      "approved_by": report["approved_by"]}, sort_keys=True))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
