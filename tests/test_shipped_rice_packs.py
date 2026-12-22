"""Every shipped rice can be exported as a RicePack and imported elsewhere."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from ricebowl.de import pack, recipes

EXAMPLES = Path(__file__).resolve().parents[1] / "examples/wayland"


@pytest.mark.parametrize("name", sorted(path.stem for path in EXAMPLES.glob("*.json")))
def test_export_then_import_into_a_fresh_profile(name, tmp_path, monkeypatch):
    document = json.loads((EXAMPLES / f"{name}.json").read_text(encoding="utf-8"))
    if document["schema_version"] < 5:
        pytest.skip("RicePacks need a recipe with a desktop")
    # A shipped ID is reserved, so a shared copy carries its own.
    document["id"] = "shared-copy"
    source, archive = tmp_path / "copy.json", tmp_path / "copy.ricepack"
    source.write_text(json.dumps(document), encoding="utf-8")
    source.chmod(0o600)
    for profile in ("author", "reader"):
        for kind in ("CONFIG", "STATE"):
            folder = tmp_path / profile / kind
            folder.mkdir(parents=True, mode=0o700)
            monkeypatch.setenv(f"XDG_{kind}_HOME", str(folder))
        if profile == "author":
            pack.export_pack(str(source), archive)
    manifest = pack.inspect_pack(archive)["manifest"]
    result = pack.import_pack(archive, expected_manifest=manifest)
    assert result["imported"] and not result["applied"]
    assert recipes.load("shared-copy").artwork == recipes.parse(source.read_bytes()).artwork
