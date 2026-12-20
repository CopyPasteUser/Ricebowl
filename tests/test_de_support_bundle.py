"""Audit item 22: ``de support-bundle`` is read-only, redacted and refuses secrets."""

from __future__ import annotations

import json
import os
import stat
from pathlib import Path

import pytest

from ricebowl import cli
from ricebowl.de import support_bundle as sb

HOME = "/home/alice"
JOURNAL = "\n".join([
    "2026-12-05T10:00:00+01:00 box ricebowl-session[10]: started rice xp-luna-columns",
    "2026-12-05T10:00:01+01:00 box systemd[1]: unrelated service noise",
    "2026-12-05T10:00:02+01:00 box labwc[11]: config /home/alice/.config/labwc/rc.xml loaded",
    "2026-12-05T10:00:03+01:00 box riceplate[12]: wifi psk=hunter2hunter2 for HomeNet",
    "2026-12-05T10:00:04+01:00 box ricepop[13]: mail alice@example.org mac aa:bb:cc:dd:ee:ff ip 192.168.1.20",
    "2026-12-05T10:00:05+01:00 box riceplate[14]: Authorization: Bearer abcdef",
    "2026-12-05T10:00:06+01:00 box riceplate[15]: joined ssid=\"Cafe Gast\" as alice on box",
    "2026-12-05T10:00:07+01:00 box mako[16]: notification closed",
])


def _fake_run(journal=JOURNAL, journal_rc=0):
    calls = []

    def run(argv):
        calls.append(argv)
        if argv[0] == "journalctl":
            return journal_rc, journal
        if argv[0] == "labwc":
            return 0, "labwc 0.7.1\n"
        if argv[0] == "dpkg-query":
            return 0, "ricebowl-wayland-core 1.2.3\n"
        return -1, "OSError"
    run.calls = calls
    return run


ENV = {"HOME": HOME, "USER": "alice", "XDG_SESSION_TYPE": "wayland", "PATH": "/usr/bin"}


@pytest.fixture(autouse=True)
def _private_home(monkeypatch, tmp_path):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "cfg"))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    monkeypatch.setattr(sb.platform, "node", lambda: "box")


def test_log_is_filtered_to_ricebowl_components_and_secret_like_lines_are_withheld():
    log = sb.redact_log(JOURNAL, home=HOME, user="alice", host="box")
    text = "\n".join(log["lines"])
    assert "unrelated service noise" not in text
    assert "hunter2" not in text and "HomeNet" not in text
    assert "Bearer" not in text and "abcdef" not in text
    assert log["withheld_secret_like_lines"] == 2          # psk line, Authorization line
    assert "~/.config/labwc/rc.xml" in text and HOME not in text
    assert "alice" not in text and "box" not in text
    assert "<email>" in text and "<mac>" in text and "<ip>" in text
    assert "Cafe Gast" not in text and "<ssid>" in text
    assert "notification closed" in text


def test_log_is_bounded():
    noise = "\n".join(f"t box ricebowl[1]: line {i} " + "x" * 900 for i in range(2000))
    log = sb.redact_log(noise)
    assert len(log["lines"]) == sb.LOG_KEEP_LINES
    assert all(len(line) <= sb.LOG_LINE_CHARS + 1 for line in log["lines"])
    assert "line 1999" in log["lines"][-1]


def test_collect_contains_check_versions_rice_and_the_refusals():
    run = _fake_run()
    bundle = sb.collect(environment=ENV, run=run, now=0)
    assert bundle["schema"] == 1 and bundle["generated_utc"] == "1970-01-01T00:00:00Z"
    assert bundle["rice"]["active"] == "classic"           # no selection state: default
    assert bundle["versions"]["labwc"] == "labwc 0.7.1"
    assert bundle["versions"]["packages"] == ["ricebowl-wayland-core 1.2.3"]
    assert bundle["versions"]["ricebowl"]
    assert bundle["check"]["session_type"] == "wayland"
    assert {c["key"] for c in bundle["check"]["checks"]} >= {"labwc", "session-bus"}
    assert bundle["log"]["available"] is True
    refusals = " ".join(bundle["refuses_to_include"]).lower()
    for word in ("passwords", "wi-fi", "home directory"):
        assert word in refusals
    # Only these fixed, shell-free commands are run, none of them mutating.
    assert [call[0] for call in run.calls] == ["labwc", "dpkg-query", "journalctl"]
    assert all(isinstance(call, list) for call in run.calls)
    dumped = json.dumps(bundle)
    assert "hunter2" not in dumped and HOME not in dumped


def test_missing_journal_is_stated_not_faked():
    bundle = sb.collect(environment=ENV, run=_fake_run("", journal_rc=1), now=0)
    assert bundle["log"]["available"] is False and bundle["log"]["lines"] == []
    assert "no user journal" in bundle["log"]["reason"]
    bundle = sb.collect(environment=ENV, run=lambda argv: (-1, "FileNotFoundError"), now=0)
    assert bundle["log"]["available"] is False
    assert bundle["versions"]["labwc"] is None and bundle["versions"]["packages"] == []


def test_selection_error_is_reported_without_its_message(monkeypatch):
    from ricebowl.de import recipes

    def boom():
        raise RuntimeError("/home/alice/secret-path")
    monkeypatch.setattr(recipes, "current_selection", boom)
    bundle = sb.collect(environment=ENV, run=_fake_run(), now=0)
    assert bundle["rice"]["active"] is None
    assert "secret-path" not in json.dumps(bundle)


def test_output_is_new_owner_only_file_and_never_overwritten(tmp_path):
    out = tmp_path / "bundle.json"
    summary = sb.create(out, environment=ENV, run=_fake_run(), now=0)
    assert summary["path"] == str(out) and summary["log_lines"] >= 1
    assert stat.S_IMODE(out.stat().st_mode) == 0o600
    assert json.loads(out.read_text())["kind"] == "ricebowl-support-bundle"
    before = out.read_bytes()
    with pytest.raises(sb.BundleError, match="already exists"):
        sb.create(out, environment=ENV, run=_fake_run(), now=0)
    assert out.read_bytes() == before
    link = tmp_path / "link.json"
    link.symlink_to(tmp_path / "elsewhere.json")
    with pytest.raises(sb.BundleError):
        sb.create(link, environment=ENV, run=_fake_run(), now=0)
    assert not (tmp_path / "elsewhere.json").exists()
    with pytest.raises(sb.BundleError, match="absolute"):
        sb.validate_output(Path("relative.json"))
    with pytest.raises(sb.BundleError, match="directory"):
        sb.validate_output(tmp_path / "missing" / "b.json")


def test_cli_writes_the_bundle_and_rejects_misuse(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(sb, "_run", _fake_run())
    out = tmp_path / "cli.json"
    assert cli.main(["de", "support-bundle", "--out", str(out)]) == 0
    assert out.is_file()
    printed = capsys.readouterr().out
    assert str(out) in printed and "never includes passwords" in printed
    # Existing file: refused with exit 1, content untouched.
    assert cli.main(["de", "support-bundle", "--out", str(out)]) == 1
    assert "already exists" in capsys.readouterr().err
    # Missing --out, and --out on another action, are usage errors (nonzero).
    assert cli.main(["de", "support-bundle"]) != 0
    assert cli.main(["de", "check", "--out", str(tmp_path / "x.json")]) != 0
    assert not (tmp_path / "x.json").exists()
    assert cli.main(["de", "support-bundle", "--json", "--out", str(tmp_path / "j.json")]) == 0
    assert json.loads(capsys.readouterr().out)["path"].endswith("j.json")


def test_module_reads_nothing_under_home_and_is_stdlib_only():
    source = (Path(__file__).resolve().parents[1] / "ricebowl/de/support_bundle.py").read_text()
    for forbidden in ("expanduser", "system-connections", "wpa_supplicant.conf", "listdir",
                      "iterdir", "glob(", "import requests", "import gi", "shell=True"):
        assert forbidden not in source, forbidden
