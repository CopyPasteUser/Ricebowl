"""One-command multi-resolution visual QA runner for RiceBowl recipes.

Evaluates WCAG contrast of the derived palette, renders the recipe at each
requested resolution (default: 1024x768, 1366x768, 1920x1080) inside isolated
headless labwc, checks panel/icon/widget bounds, and optionally emits diff
heatmaps against a reference capture. Reports missing headless tools honestly.
"""

from __future__ import annotations

import json
import os
import re
import tempfile
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

from . import active_theme, recipes, render, visual_qa

DEFAULT_RESOLUTIONS: tuple[tuple[int, int], ...] = (
    (1024, 768),
    (1366, 768),
    (1920, 1080),
)
_RES_RE = re.compile(r"^(\d{3,4})x(\d{3,4})$")


def parse_resolutions(spec: str | None) -> tuple[tuple[int, int], ...]:
    """Parse ``"1024x768,1366x768,1920x1080"`` into validated ``(w, h)`` tuples."""
    if not spec or not spec.strip():
        return DEFAULT_RESOLUTIONS
    out: list[tuple[int, int]] = []
    for raw in spec.split(","):
        token = raw.strip().lower()
        match = _RES_RE.match(token)
        if not match:
            raise ValueError(f"Invalid resolution {raw!r}; expected WxH (e.g. 1280x720)")
        w, h = int(match.group(1)), int(match.group(2))
        if not (640 <= w <= 4096 and 480 <= h <= 2160):
            raise ValueError(f"Resolution out of range: {w}x{h}")
        out.append((w, h))
    if not out:
        raise ValueError("At least one resolution is required")
    return tuple(out)


def _luminance(hex_color: str) -> float:
    raw = hex_color.lstrip("#")
    vals = []
    for i in (0, 2, 4):
        c = int(raw[i:i + 2], 16) / 255.0
        vals.append(c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4)
    return 0.2126 * vals[0] + 0.7152 * vals[1] + 0.0722 * vals[2]


def contrast_ratio(fg: str, bg: str) -> float:
    hi, lo = sorted((_luminance(fg), _luminance(bg)), reverse=True)
    return round((hi + 0.05) / (lo + 0.05), 2)


def contrast_audit(theme_dict: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Audit key foreground/background palette pairs against WCAG AA (4.5:1)."""
    pal = theme_dict["palette"]
    pairs = (
        ("text_on_surface", pal["text"], pal["surface"]),
        ("text_on_canvas", pal["text"], pal["canvas"]),
        ("accent_text_on_accent", pal["accent_text"], pal["accent"]),
    )
    results = []
    for name, fg, bg in pairs:
        ratio = contrast_ratio(fg, bg)
        results.append({
            "pair": name,
            "fg": fg,
            "bg": bg,
            "ratio": ratio,
            "aa_pass": ratio >= 4.5,
        })
    return results


def _atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}-", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            stream.write(text)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(tmp_name, path)
    finally:
        if os.path.lexists(tmp_name):
            os.unlink(tmp_name)


def _format_markdown(report: Mapping[str, Any]) -> str:
    lines = [
        f"# RiceBowl Visual QA Report — `{report['recipe_id']}`",
        "",
        f"- **Base theme:** `{report['base_theme']}` ({report['color_mode']})",
        f"- **Overall:** **{'PASS' if report['ok'] else 'NEEDS_ATTENTION'}**",
        "",
        "## Palette Contrast (WCAG AA ≥ 4.5)",
        "",
        "| Pair | FG | BG | Ratio | Status |",
        "| :--- | :--- | :--- | :---: | :---: |",
    ]
    for item in report["contrast"]:
        mark = "PASS" if item["aa_pass"] else "WARN"
        lines.append(
            f"| `{item['pair']}` | `{item['fg']}` | `{item['bg']}` | {item['ratio']} | {mark} |"
        )
    lines += [
        "",
        "## Resolutions",
        "",
        "| Resolution | Status | Layout Issues | Artifact |",
        "| :--- | :---: | :---: | :--- |",
    ]
    for entry in report["resolutions"]:
        issues = len(entry.get("layout_issues", ()))
        art = entry.get("capture") or entry.get("error") or "—"
        lines.append(f"| `{entry['resolution']}` | `{entry['status']}` | {issues} | `{art}` |")
    lines.append("")
    return "\n".join(lines)


def run_qa(
    recipe_token: str,
    output_dir: Path,
    *,
    resolutions: Sequence[tuple[int, int]] = DEFAULT_RESOLUTIONS,
    reference: Path | None = None,
    render_fn: Callable[[str, Path, int, int], Any] | None = None,
) -> dict[str, Any]:
    """Run contrast + multi-resolution layout QA and emit JSON & Markdown reports."""
    out = Path(output_dir).expanduser().resolve()
    out.mkdir(parents=True, exist_ok=True)

    loaded = recipes.load(recipe_token)
    theme = active_theme.build_dict(loaded)
    contrast = contrast_audit(theme)

    if render_fn is None:
        def _default_render(tok: str, dst: Path, w: int, h: int) -> Any:
            return render.render(tok, dst, width=w, height=h)
        renderer = _default_render
    else:
        renderer = render_fn

    res_reports: list[dict[str, Any]] = []
    all_ok = all(item["aa_pass"] for item in contrast)

    for w, h in resolutions:
        tag = f"{w}x{h}"
        capture_path = out / f"{loaded.recipe_id}-{tag}.png"
        entry: dict[str, Any] = {"resolution": tag, "capture": str(capture_path)}
        try:
            renderer(recipe_token, capture_path, w, h)
        except Exception as exc:  # noqa: BLE001 - report missing/failing headless tools honestly
            entry["status"] = "unavailable"
            entry["error"] = str(exc)
            entry["layout_issues"] = []
            res_reports.append(entry)
            all_ok = False
            continue

        try:
            from PIL import Image, ImageChops
            with Image.open(capture_path) as img:
                rgb = img.convert("RGB")
                if reference is not None and Path(reference).is_file():
                    with Image.open(reference) as ref_img:
                        ref_rgb = ref_img.convert("RGB")
                        if ref_rgb.size == rgb.size:
                            diff = ImageChops.difference(ref_rgb, rgb)
                            heatmap = out / f"{loaded.recipe_id}-{tag}-heatmap.png"
                            diff.save(heatmap, format="PNG")
                            entry["heatmap"] = str(heatmap)
                            entry["diff_metrics"] = visual_qa._metrics(diff, threshold=8)
                        else:
                            diff = Image.new("RGB", rgb.size, (0, 0, 0))
                else:
                    diff = Image.new("RGB", rgb.size, (0, 0, 0))
                regions = visual_qa._recipe_regions(diff, recipe_token, threshold=8)
                entry["layout_issues"] = regions.get("layout_issues", [])
                entry["status"] = "pass" if not entry["layout_issues"] else "layout_issues"
                if entry["layout_issues"]:
                    all_ok = False
        except Exception as exc:  # noqa: BLE001 - Pillow or region check failure
            entry["status"] = "check_error"
            entry["error"] = str(exc)
            entry["layout_issues"] = []
            all_ok = False
        res_reports.append(entry)

    report = {
        "qa_version": 1,
        "recipe_id": loaded.recipe_id,
        "base_theme": theme["base_theme"],
        "color_mode": theme["color_mode"],
        "ok": all_ok,
        "contrast": contrast,
        "resolutions": res_reports,
    }
    json_path = out / "qa-report.json"
    md_path = out / "qa-report.md"
    _atomic_write(json_path, json.dumps(report, indent=2) + "\n")
    _atomic_write(md_path, _format_markdown(report))
    report["report_json"] = str(json_path)
    report["report_md"] = str(md_path)
    return report
