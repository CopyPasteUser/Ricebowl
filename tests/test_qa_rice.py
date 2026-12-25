"""Tests for the one-command multi-resolution visual QA runner."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from PIL import Image

from ricebowl.de import qa_rice


def test_parse_resolutions_default_and_custom() -> None:
    assert qa_rice.parse_resolutions(None) == qa_rice.DEFAULT_RESOLUTIONS
    assert qa_rice.parse_resolutions("1024x768, 1280x720") == ((1024, 768), (1280, 720))
    with pytest.raises(ValueError):
        qa_rice.parse_resolutions("bad-value")
    with pytest.raises(ValueError):
        qa_rice.parse_resolutions("100x100")


def test_contrast_audit_detects_good_and_bad_contrast() -> None:
    good = qa_rice.contrast_audit({
        "palette": {
            "text": "#ffffff",
            "surface": "#0a0a0c",
            "canvas": "#0a0a0c",
            "accent_text": "#ffffff",
            "accent": "#d90416",
        }
    })
    assert all(item["aa_pass"] for item in good)

    bad = qa_rice.contrast_audit({
        "palette": {
            "text": "#888888",
            "surface": "#777777",
            "canvas": "#777777",
            "accent_text": "#ffffff",
            "accent": "#eeeeee",
        }
    })
    assert not any(item["aa_pass"] for item in bad)


def test_run_qa_generates_reports_and_diff_heatmap(tmp_path: Path) -> None:
    ref = tmp_path / "ref.png"
    Image.new("RGB", (1024, 768), (20, 20, 24)).save(ref)

    def fake_render(_tok: str, dst: Path, w: int, h: int) -> None:
        Image.new("RGB", (w, h), (30, 30, 36)).save(dst)

    out_dir = tmp_path / "qa-out"
    report = qa_rice.run_qa(
        "meridian",
        out_dir,
        resolutions=((1024, 768),),
        reference=ref,
        render_fn=fake_render,
    )
    assert Path(report["report_json"]).is_file()
    assert Path(report["report_md"]).is_file()
    assert (out_dir / "meridian-1024x768-heatmap.png").is_file()
    saved = json.loads(Path(report["report_json"]).read_text(encoding="utf-8"))
    assert saved["recipe_id"] == "meridian"
    assert saved["resolutions"][0]["diff_metrics"]["changed_pixel_ratio"] == 1.0
