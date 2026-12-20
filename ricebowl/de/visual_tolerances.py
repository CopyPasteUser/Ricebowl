"""Approved visual tolerances for real native Creator captures (SG4 WP4.4).

Three kinds of evidence, all from the same real isolated labwc/RicePlate
capture and never from a mock:

* **Layout** - the native shell's own `riceplate-native --print-layout` report
  (the exact panel layout, hit regions and desktop placement the live shell uses),
  converted to physical pixels at the capture's scale.
* **Pixels** - the ink bounding box and clip contacts of every declared
  component, the measured panel thickness, and the pixel difference against the
  committed reference capture outside the (clock) region that legitimately
  changes.
* **Invariants** - interactive hit targets are at least 24 x 24 logical px, no
  component leaves the output, no two items overlap, and component ink does not
  touch (is not clipped by) its own boundary unless the approved baseline
  already records that contact.

The tolerance values live in `docs/evidence/sg4/visual-tolerances.json`, each
with the measurement that justifies it. This module never claims perceptual,
functional or interaction fidelity: a static PNG cannot show those.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
TOLERANCE_FILE = ROOT / "docs/evidence/sg4/visual-tolerances.json"
REFERENCE_DIR = ROOT / "docs/evidence/sg4/reference-captures"
SCHEMA_VERSION = 1
MIN_HIT_LOGICAL = 24
INK_THRESHOLD = 24
TEXTURED_COLORS = 12
PANEL_EDGE_ROWS = 2
SIDES = ("left", "top", "right", "bottom")


def size_key(template: str, width: int, height: int, scale: float) -> str:
    return f"{template}/{width}x{height}@{scale:.2f}"


def logical_size(width: int, height: int, scale: float) -> tuple[int, int]:
    return round(width / scale), round(height / scale)


# --- layout -------------------------------------------------------------

def native_layout(recipe_token: str, width: int, height: int, scale: float) -> dict[str, Any]:
    """Ask the real native binary for its panel layout and desktop placement."""
    binary = shutil.which("riceplate-native")
    if binary is None:
        raise ValueError("riceplate-native is required to measure layout")
    from . import recipes

    logical_w, logical_h = logical_size(width, height, scale)
    try:
        completed = subprocess.run(
            [binary, "--print-layout", recipes.native_token(recipe_token),
             str(logical_w), str(logical_h), "0"],
            capture_output=True, text=True, timeout=10, check=True)
        layout = json.loads(completed.stdout)
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        raise ValueError("Native layout probe failed") from exc
    if not isinstance(layout, dict) or layout.get("layout_version") != 2:
        raise ValueError("Unsupported native layout report")
    return layout


def components(layout: dict[str, Any], width: int, height: int, scale: float) -> list[dict]:
    """Physical-pixel rectangles of every component the native shell lays out."""
    panel_h = int(layout["panel_height"])
    panel_y = 0 if layout["top"] else height - round(panel_h * scale)
    panel_px = round(panel_h * scale)
    result: list[dict] = []
    counts: dict[str, int] = {}
    for item in layout["items"]:
        name = item["widget"].split("(")[0].lower()
        index = counts.get(name, 0)
        counts[name] = index + 1
        result.append({
            "id": f"panel/{name}#{index}", "kind": "panel_item",
            "interactive": bool(item["interactive"]), "hit": item["hit"],
            "rect": [round(item["x"] * scale), panel_y,
                     round(item["width"] * scale), panel_px],
        })
    for icon in layout["icons"]:
        if icon["x"] is None:
            continue
        result.append({
            "id": f"icon/{icon['label']}", "kind": "icon", "interactive": True,
            "hit": icon["action"],
            "text": {"shown": icon["label_shown"], "truncated": icon["label_truncated"],
                     "ink_width": icon["label_ink_width"],
                     "plate_width": icon["label_plate_width"]},
            "rect": [round(icon["x"] * scale), round(icon["y"] * scale),
                     round(icon["width"] * scale), round(icon["height"] * scale)],
        })
    for widget in layout["widgets"]:
        if widget["x"] is None:
            continue
        result.append({
            "id": f"widget/{widget['id']}", "kind": "widget", "interactive": False,
            "hit": None,
            "rect": [round(widget["x"] * scale), round(widget["y"] * scale),
                     round(widget["width"] * scale), round(widget["height"] * scale)],
        })
    return result


def measure_layout(recipe_token: str, width: int, height: int, scale: float) -> dict:
    layout = native_layout(recipe_token, width, height, scale)
    return {"logical_size": list(logical_size(width, height, scale)),
            "panel_height": layout["panel_height"], "panel_top": layout["top"],
            "components": components(layout, width, height, scale)}


# --- invariants (hard rules, independent of any measured tolerance) -----

def invariant_violations(visual: dict, width: int, height: int, scale: float) -> list[str]:
    problems = []
    for item in visual["components"]:
        x, y, w, h = item["rect"]
        if x < 0 or y < 0 or x + w > width or y + h > height:
            problems.append(f"{item['id']}: rectangle {item['rect']} leaves the {width}x{height} output")
        if item["interactive"]:
            logical_w = w / scale
            logical_h = h / scale
            if logical_w < MIN_HIT_LOGICAL - 0.5 or logical_h < MIN_HIT_LOGICAL - 0.5:
                problems.append(
                    f"{item['id']}: hit target {logical_w:.0f}x{logical_h:.0f} logical px "
                    f"is below {MIN_HIT_LOGICAL}x{MIN_HIT_LOGICAL}")
    for item in visual["components"]:
        text = item.get("text")
        if text and text["ink_width"] > text["plate_width"]:
            problems.append(f"{item['id']}: label {text['shown']!r} is {text['ink_width']}px wide, "
                            f"wider than its {text['plate_width']}px plate (text overflow)")
    boxes = visual["components"]
    for index, first in enumerate(boxes):
        for second in boxes[index + 1:]:
            ax, ay, aw, ah = first["rect"]
            bx, by, bw, bh = second["rect"]
            if ax < bx + bw and bx < ax + aw and ay < by + bh and by < ay + ah:
                problems.append(f"{first['id']} overlaps {second['id']}")
    return problems


# --- pixel metrics ------------------------------------------------------

def _mode(image) -> tuple[int, int, int]:
    colors = image.getcolors(maxcolors=image.width * image.height)
    return max(colors, key=lambda pair: pair[0])[1]


def _ring_mode(image, rect: list[int]):
    """Most common colour in a 3 px frame just outside the rectangle."""
    x, y, w, h = rect
    counts: dict[tuple[int, int, int], int] = {}
    for box in ((x - 3, y - 3, x + w + 3, y), (x - 3, y + h, x + w + 3, y + h + 3),
                (x - 3, y, x, y + h), (x + w, y, x + w + 3, y + h)):
        clipped = (max(0, box[0]), max(0, box[1]),
                   min(image.width, box[2]), min(image.height, box[3]))
        if clipped[2] > clipped[0] and clipped[3] > clipped[1]:
            strip = image.crop(clipped)
            for count, color in strip.getcolors(maxcolors=strip.width * strip.height):
                counts[color] = counts.get(color, 0) + count
    return (max(counts, key=counts.get) if counts else None), len(counts)


def ink(image, rect: list[int], kind: str) -> dict:
    """Ink bounding box (absolute px) and which rectangle sides it touches."""
    from PIL import Image, ImageChops
    x, y, w, h = rect
    if kind == "panel_item":
        # Fractional scaling blends the panel's outermost rows with the wallpaper;
        # that edge is the panel's, not the item's, so it is not "ink".
        y, h = y + PANEL_EDGE_ROWS, h - 2 * PANEL_EDGE_ROWS
    box = (max(0, x), max(0, y), min(image.width, x + w), min(image.height, y + h))
    if box[2] <= box[0] or box[3] <= box[1]:
        return {"bbox": None, "contacts": []}
    crop = image.crop(box)
    if kind == "panel_item":
        background = _mode(crop)
    else:
        background, distinct = _ring_mode(image, rect)
        if background is None:
            background = _mode(crop)
        elif distinct > TEXTURED_COLORS:
            # A photographic wallpaper behind the shortcut: "ink" cannot be separated
            # from it by colour, so no bbox is claimed (text fit is measured natively).
            return {"bbox": None, "contacts": [], "textured": True}
    difference = ImageChops.difference(crop, Image.new("RGB", crop.size, background))
    mask = ImageChops.lighter(ImageChops.lighter(*difference.split()[:2]), difference.split()[2])
    mask = mask.point(lambda value: 255 if value > INK_THRESHOLD else 0)
    found = mask.getbbox()
    if found is None:
        return {"bbox": None, "contacts": []}
    absolute = [box[0] + found[0], box[1] + found[1], box[0] + found[2], box[1] + found[3]]
    contacts = [side for side, touching in zip(SIDES, (
        found[0] == 0, found[1] == 0, found[2] == crop.width, found[3] == crop.height))
        if touching]
    return {"bbox": absolute, "contacts": contacts}


def panel_thickness(image, top: bool) -> int:
    """Rows from the output edge that still look like the flat panel fill."""
    from PIL import ImageChops, Image
    # The outermost row can be blended by fractional scaling; take the fill from
    # three rows inside it and count every row that still agrees within the ink threshold.
    fill_y = 3 if top else image.height - 4
    row = image.crop((0, fill_y, image.width, fill_y + 1))
    fill = _mode(row)
    count = 0
    rows = range(image.height) if top else range(image.height - 1, -1, -1)
    for y in rows:
        strip = image.crop((0, y, image.width, y + 1))
        same = ImageChops.difference(strip, Image.new("RGB", strip.size, fill))
        flat = same.point(lambda value: 255 if value <= INK_THRESHOLD else 0).split()
        agree = ImageChops.darker(ImageChops.darker(flat[0], flat[1]), flat[2])
        if sum(agree.histogram()[255:]) < 0.3 * image.width:
            break
        count += 1
    return count


def pixel_metrics(png: Path, visual: dict) -> dict:
    from PIL import Image
    with Image.open(png) as source:
        image = source.convert("RGB")
    result = {"panel_thickness": panel_thickness(image, visual["panel_top"]),
              "ink": {}}
    for item in visual["components"]:
        if item["kind"] != "widget":  # a desktop widget fills its whole rectangle by design
            result["ink"][item["id"]] = ink(image, item["rect"], item["kind"])
    return result


def volatile_rects(visual: dict) -> list[list[int]]:
    """Regions that legitimately change between runs: the live clock text."""
    return [item["rect"] for item in visual["components"] if item["hit"] == "Clock"]


def pixel_difference(reference: Path, actual: Path, masks: list[list[int]]) -> dict:
    from PIL import Image, ImageChops, ImageDraw
    with Image.open(reference) as a, Image.open(actual) as b:
        first, second = a.convert("RGB"), b.convert("RGB")
    if first.size != second.size:
        return {"size_mismatch": [list(first.size), list(second.size)]}
    diff = ImageChops.difference(first, second)
    red, green, blue = diff.split()
    strongest = ImageChops.lighter(ImageChops.lighter(red, green), blue)
    total = first.width * first.height
    guard = Image.new("L", first.size, 255)
    draw = ImageDraw.Draw(guard)
    for x, y, w, h in masks:
        draw.rectangle((x - 2, y - 2, x + w + 1, y + h + 1), fill=0)
    outside = ImageChops.darker(strongest, guard)
    histogram = outside.histogram()
    changed = sum(histogram[1:])
    return {"pixels": total, "changed_outside_mask": changed,
            "changed_outside_mask_over_threshold": sum(histogram[INK_THRESHOLD + 1:]),
            "max_channel_delta_outside_mask": max((v for v in range(256) if histogram[v]),
                                                  default=0)}


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


# --- approved tolerances ------------------------------------------------

def load_tolerances(path: Path = TOLERANCE_FILE) -> dict | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if (not isinstance(data, dict) or data.get("schema_version") != SCHEMA_VERSION
            or not isinstance(data.get("approval"), dict)
            or not data["approval"].get("approved_by")):
        return None
    return data


def _bbox_shift(reference: list[int] | None, actual: list[int] | None) -> int | None:
    if reference is None or actual is None:
        return None if reference == actual else 10 ** 6
    return max(abs(a - b) for a, b in zip(reference, actual))


def compare_to_reference(key: str, visual: dict, pixels: dict, difference: dict,
                         approved: dict, tolerances: dict) -> list[str]:
    """Return human-readable violations of one capture against its approved baseline."""
    problems = []
    geometry = tolerances["geometry_px"]["value"]
    ink_tolerance = tolerances["ink_bbox_px"]["value"]
    thickness = tolerances["panel_thickness_px"]["value"]
    max_ratio = tolerances["changed_pixel_ratio_outside_volatile"]["value"]
    max_delta = tolerances["max_channel_delta_outside_volatile"]["value"]
    expected = {item["id"]: item for item in approved["components"]}
    actual = {item["id"]: item for item in visual["components"]}
    for missing in sorted(set(expected) - set(actual)):
        problems.append(f"{key}: component {missing} is missing from the layout")
    for extra in sorted(set(actual) - set(expected)):
        problems.append(f"{key}: unapproved component {extra} appeared in the layout")
    for name in sorted(set(expected) & set(actual)):
        moved = max(abs(a - b) for a, b in zip(expected[name]["rect"], actual[name]["rect"]))
        if moved > geometry:
            problems.append(
                f"{key}: {name} rectangle moved {moved}px (> {geometry}px): "
                f"{expected[name]['rect']} -> {actual[name]['rect']}")
        text, approved_text = actual[name].get("text"), expected[name].get("text")
        if text and approved_text:
            if text["shown"] != approved_text["shown"]:
                problems.append(f"{key}: {name} label reads {text['shown']!r}, approved "
                                f"{approved_text['shown']!r}")
            if text["truncated"] and not approved_text["truncated"]:
                problems.append(f"{key}: {name} label {text['shown']!r} is newly truncated")
        measured = pixels["ink"].get(name)
        reference = approved["ink"].get(name)
        if measured is None or reference is None:
            continue
        if reference.get("textured") or measured.get("textured"):
            if bool(reference.get("textured")) != bool(measured.get("textured")):
                problems.append(f"{key}: {name} background texture classification changed")
            continue
        shift = _bbox_shift(reference["bbox"], measured["bbox"])
        if shift is not None and shift > ink_tolerance:
            problems.append(
                f"{key}: {name} ink box moved {shift}px (> {ink_tolerance}px): "
                f"{reference['bbox']} -> {measured['bbox']}")
        new_contacts = sorted(set(measured["contacts"]) - set(reference["contacts"]))
        if new_contacts:
            problems.append(
                f"{key}: {name} ink now touches/clips at its {', '.join(new_contacts)} "
                f"edge (approved contacts: {reference['contacts'] or 'none'})")
    drift = abs(pixels["panel_thickness"] - approved["panel_thickness"])
    if drift > thickness:
        problems.append(
            f"{key}: panel thickness {pixels['panel_thickness']}px differs from approved "
            f"{approved['panel_thickness']}px by {drift}px (> {thickness}px)")
    if "size_mismatch" in difference:
        problems.append(f"{key}: capture size differs from the reference {difference['size_mismatch']}")
    else:
        ratio = difference["changed_outside_mask"] / difference["pixels"]
        if ratio > max_ratio:
            problems.append(
                f"{key}: {difference['changed_outside_mask']} pixels ({ratio:.4%}) differ from the "
                f"reference outside the clock (> {max_ratio:.4%})")
        if difference["max_channel_delta_outside_mask"] > max_delta:
            problems.append(
                f"{key}: largest channel difference outside the clock is "
                f"{difference['max_channel_delta_outside_mask']} (> {max_delta})")
    return problems


def check_directory(captures: Path, tolerance_file: Path = TOLERANCE_FILE,
                    reference_dir: Path = REFERENCE_DIR) -> dict:
    """Check a handoff output directory; never modifies anything."""
    tolerances = load_tolerances(tolerance_file)
    if tolerances is None:
        raise ValueError("No approved visual tolerance file")
    try:
        manifest = json.loads((captures / "manifest.json").read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ValueError("Capture manifest is unreadable") from exc
    problems: list[str] = []
    seen = set()
    for record in manifest.get("captures", []):
        template, visual = record.get("template"), record.get("visual")
        if not template or not isinstance(visual, dict):
            problems.append(f"{record.get('file')}: manifest carries no template/layout measurement")
            continue
        key = size_key(template, record["width"], record["height"], record["scale"])
        seen.add(key)
        approved = tolerances["references"].get(key)
        if approved is None:
            problems.append(f"{key}: no approved reference for this rice and size")
            continue
        png = captures / record["file"]
        problems += [f"{key}: {message}" for message in invariant_violations(
            visual, record["width"], record["height"], record["scale"])]
        pixels = pixel_metrics(png, visual)
        reference = reference_dir / approved["reference_file"]
        if sha256_file(reference) != approved["reference_sha256"]:
            problems.append(f"{key}: reference capture {approved['reference_file']} no longer "
                            "matches its approved hash")
            continue
        difference = pixel_difference(reference, png, volatile_rects(approved))
        problems += compare_to_reference(key, visual, pixels, difference, approved, tolerances["tolerances"])
    for missing in sorted(set(tolerances["references"]) - seen):
        problems.append(f"{missing}: approved reference was not captured")
    return {"ok": not problems, "checked": sorted(seen), "problems": problems,
            "tolerance_file": str(tolerance_file),
            "approved_by": tolerances["approval"]["approved_by"]}
