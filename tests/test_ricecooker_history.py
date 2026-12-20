from __future__ import annotations

import os
from unittest import mock

from ricebowl.de import ricecooker as rc


def test_history_roundtrip_and_cap(tmp_path):
    env = {"XDG_CONFIG_HOME": str(tmp_path)}
    assert rc.load_history(env) == []
    for i in range(rc.MAX_HISTORY + 10):
        rc.record_history([f"pkg{i};1.0;amd64;apt"], env=env, now=1000.0 + i)
    history = rc.load_history(env)
    assert len(history) == rc.MAX_HISTORY
    assert history[0]["packages"] == [f"1.0"]  # split(';')[1]
    assert history[0]["timestamp"] == 1000.0 + rc.MAX_HISTORY + 9


def test_history_handles_malformed_file(tmp_path):
    env = {"XDG_CONFIG_HOME": str(tmp_path)}
    path = rc._history_path(env)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("{not-json", encoding="utf-8")
    assert rc.load_history(env) == []


def test_install_records_history(tmp_path):
    env = {"XDG_CONFIG_HOME": str(tmp_path)}
    fake_runner = mock.Mock(return_value=mock.Mock(returncode=0, stdout="", stderr=""))
    with mock.patch("ricebowl.de.ricecooker.check", return_value=[]):
        result = rc.install(
            ["@pacman;nano;8.0-1;core"],
            env=env,
            which=lambda name: f"/usr/bin/{name}",
            runner=fake_runner,
            release=lambda: "ID=arch\n",
        )
    assert result["installed"] == 1
    history = rc.load_history(env)
    assert len(history) == 1
    assert history[0]["count"] == 1
    assert history[0]["backends"] == ["pacman"]
    assert history[0]["packages"] == ["nano"]
