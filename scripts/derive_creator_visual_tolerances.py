#!/usr/bin/env python3
"""Derive the approved visual tolerances from N real handoff runs (WP4.4).

  python3 -m scripts.derive_creator_visual_tolerances RUN_DIR... --commit SHA

Every RUN_DIR is one `scripts.verify_wayland_creator_handoff` output. The first
run supplies the reference captures (copied into docs/evidence/sg4/reference-captures/);
every other run is compared with it per rice and size class. The largest
deviation observed per metric becomes `measured_max`; the approved tolerance is
that plus a small, stated margin. Re-running this is how an owner re-approves
after an intentional visual change. It only writes the two evidence locations.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from ricebowl.de import visual_tolerances as vt

MARGINS = {
    # Layout comes from one deterministic native function; 1 px covers the
    # rounding of fractional scale (x * 1.25) on another host.
    "geometry_px": 1,
    # Glyph raster edges can move by one pixel with sub-pixel positioning.
    "ink_bbox_px": 2,
    "panel_thickness_px": 1,
    # 0.05 % of a frame: a handful of anti-aliased edge pixels, never a moved component.
    "changed_pixel_ratio_outside_volatile": 0.0005,
    # 8/255 allows blending rounding differences between pixman builds.
    "max_channel_delta_outside_volatile": 8,
}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runs", nargs="+", type=Path)
    parser.add_argument("--commit", required=True)
    parser.add_argument("--approved-by", default="repository owner (delegated to Claude Code, 28 Nov 2026)")
    parser.add_argument("--date", default="2026-11-28")
    parser.add_argument("--tolerances", type=Path, default=vt.TOLERANCE_FILE)
    parser.add_argument("--references", type=Path, default=vt.REFERENCE_DIR)
    options = parser.parse_args(argv)
    if len(options.runs) < 5:
        parser.error("at least 5 runs are needed to measure run-to-run variation")
    manifests = [json.loads((run / "manifest.json").read_text()) for run in options.runs]
    options.references.mkdir(parents=True, exist_ok=True)

    def index(run: Path, manifest: dict) -> dict:
        return {vt.size_key(c["template"], c["width"], c["height"], c["scale"]): (run, c)
                for c in manifest["captures"]}

    runs = [index(run, manifest) for run, manifest in zip(options.runs, manifests)]
    references, observed = {}, {name: [] for name in MARGINS}
    clock_pixels: list[int] = []
    per_key_runs = {}
    for key, (ref_run, ref_record) in sorted(runs[0].items()):
        template = ref_record["template"]
        file_name = (f"{template}-{ref_record['width']}x{ref_record['height']}-"
                     f"scale-{str(ref_record['scale']).replace('.', '-')}.png")
        shutil.copyfile(ref_run / ref_record["file"], options.references / file_name)
        reference_png = options.references / file_name
        visual = ref_record["visual"]
        pixels = vt.pixel_metrics(reference_png, visual)
        entry = {
            "reference_file": file_name, "reference_sha256": vt.sha256_file(reference_png),
            "width": ref_record["width"], "height": ref_record["height"],
            "scale": ref_record["scale"], "logical_size": visual["logical_size"],
            "panel_top": visual["panel_top"], "panel_height": visual["panel_height"],
            "components": visual["components"], "ink": pixels["ink"],
            "panel_thickness": pixels["panel_thickness"],
            "invariant_violations": vt.invariant_violations(
                visual, ref_record["width"], ref_record["height"], ref_record["scale"]),
        }
        references[key] = entry
        per_key_runs[key] = []
        masks = vt.volatile_rects(visual)
        for run in runs[1:]:
            run_dir, record = run[key]
            actual = record["visual"]
            ref_by_id = {c["id"]: c for c in visual["components"]}
            geometry = 0
            for c in actual["components"]:
                geometry = max(geometry, max(abs(a - b) for a, b in
                                             zip(ref_by_id[c["id"]]["rect"], c["rect"])))
            measured = vt.pixel_metrics(run_dir / record["file"], actual)
            shift = 0
            for name, value in measured["ink"].items():
                moved = vt._bbox_shift(pixels["ink"][name]["bbox"], value["bbox"])
                shift = max(shift, moved or 0)
            diff = vt.pixel_difference(reference_png, run_dir / record["file"], masks)
            inside = vt.pixel_difference(reference_png, run_dir / record["file"], [])
            clock_pixels.append(inside["changed_outside_mask"] - diff["changed_outside_mask"])
            row = {
                "geometry_px": geometry, "ink_bbox_px": shift,
                "panel_thickness_px": abs(measured["panel_thickness"] - pixels["panel_thickness"]),
                "changed_pixel_ratio_outside_volatile": diff["changed_outside_mask"] / diff["pixels"],
                "max_channel_delta_outside_volatile": diff["max_channel_delta_outside_mask"],
            }
            per_key_runs[key].append(row)
            for name, value in row.items():
                observed[name].append(value)
    units = {"geometry_px": "px", "ink_bbox_px": "px", "panel_thickness_px": "px",
             "changed_pixel_ratio_outside_volatile": "fraction of frame pixels",
             "max_channel_delta_outside_volatile": "0-255 channel levels"}
    tolerances = {}
    for name, margin in MARGINS.items():
        measured_max = max(observed[name])
        tolerances[name] = {
            "value": round(measured_max + margin, 6), "measured_max": round(measured_max, 6),
            "margin": margin, "unit": units[name],
            "basis": (f"max over {len(options.runs) - 1} real runs x {len(references)} rice/size "
                      f"classes against the reference run (run 1); plus the stated margin"),
        }
    data = {
        "schema_version": vt.SCHEMA_VERSION,
        "scope": ("Heritage Composer and Orbit Composer Creator drafts, installed through the real "
                  "RicePack path and rendered by the real isolated headless labwc + riceplate-native "
                  "(pixman) at 640x480@1.0, 1366x768@1.0, 1920x1080@1.0 and 1366x768@1.25; "
                  "closed menu, no windows, no pointer interaction"),
        "approval": {
            "approved_by": options.approved_by, "date": options.date,
            "measured_at_commit": options.commit,
            "delegation": "Repository owner, 28 Nov 2026: 'I give you permission to tick them and "
                          "complete the SGs all by yourself' (WP4.4 in docs/sg-remaining-work-packages.md)",
            "runs": len(options.runs),
        },
        "limits": ("Static, non-interactive captures. Not a perceptual or functional fidelity "
                   "measure; pointer, keyboard, focus and accessibility are proven by the SG4 smokes. "
                   "Tolerances apply to this renderer configuration; reference captures must be "
                   "re-approved (scripts/derive_creator_visual_tolerances.py) after any intended "
                   "visual or artwork change."),
        "invariants": {
            "min_hit_target_logical_px": [vt.MIN_HIT_LOGICAL, vt.MIN_HIT_LOGICAL],
            "no_component_outside_output": True, "no_overlapping_components": True,
            "label_ink_within_plate": True,
            "volatile_region": "live clock rectangle (text changes every minute); dilated by 2 px",
            "ink_threshold_channel_delta": vt.INK_THRESHOLD,
        },
        "tolerances": tolerances,
        "measured_clock_region_changed_pixels_max": max(clock_pixels),
        "per_size_run_deviation": per_key_runs,
        "references": references,
    }
    problems = [f"{key}: {m}" for key, entry in references.items() for m in entry["invariant_violations"]]
    options.tolerances.write_text(json.dumps(data, indent=1, sort_keys=True) + "\n")
    print(json.dumps({"written": str(options.tolerances), "references": len(references),
                      "tolerances": {k: v["value"] for k, v in tolerances.items()},
                      "invariant_violations": problems}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
