"""Audit item 21: a one-time, honest first-run hint balloon after the first Luna login."""

from __future__ import annotations

import json
import os
import stat
import subprocess

import pytest

from ricebowl.de import first_run, session

LOGIN = {"RICEBOWL_DE_NESTED": "0", "RICEBOWL_DE_SHELL_CHILD": "1", "LANG": "en_US.UTF-8"}


class _Proc:
    def __init__(self, code=0, timeout=False):
        self.code, self.timeout = code, timeout

    def wait(self, timeout=None):
        if self.timeout:
            raise subprocess.TimeoutExpired("notify-send", timeout)
        return self.code


class _Spawner:
    def __init__(self, code=0, timeout=False):
        self.calls, self.code, self.timeout = [], code, timeout

    def __call__(self, argv, **kwargs):
        self.calls.append(argv)
        return _Proc(self.code, self.timeout)


def which_all(name):
    return "/usr/bin/" + name


@pytest.fixture(autouse=True)
def state(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    for name in ("LC_ALL", "LC_MESSAGES", "LANGUAGE"):
        monkeypatch.delenv(name, raising=False)
    return tmp_path / "state" / "ricebowl" / first_run.FLAG_NAME


def test_first_luna_login_shows_the_hint_once_and_stores_a_private_flag(state, capsys):
    spawn = _Spawner()
    assert first_run.show_once(LOGIN, which_all, spawn, luna=True) == "shown"
    argv, = spawn.calls
    assert argv[0] == "/usr/bin/notify-send" and "--app-name=RiceBowl" in argv
    title, body = argv[-2:]
    assert "Welcome" in title
    for fact in ("Start", "Control Panel", "Log Off", "Xfce Session"):
        assert fact in body, fact
    assert stat.S_IMODE(state.stat().st_mode) == 0o600
    assert json.loads(state.read_text()) == {"version": 1, "shown": True}
    assert stat.S_IMODE(state.parent.stat().st_mode) == 0o700
    # The second login shows nothing.
    assert first_run.show_once(LOGIN, which_all, spawn, luna=True) == "already-shown"
    assert len(spawn.calls) == 1
    assert capsys.readouterr().err == ""


def test_german_session_gets_a_german_hint():
    spawn = _Spawner()
    env = dict(LOGIN, LANG="de_DE.UTF-8")
    assert first_run.show_once(env, which_all, spawn, luna=True) == "shown"
    title, body = spawn.calls[0][-2:]
    assert title.startswith("Willkommen") and "Systemsteuerung" in body and "Abmelden" in body
    assert "Xfce Session" in body


@pytest.mark.parametrize("env, luna", [
    (dict(LOGIN, RICEBOWL_DE_NESTED="1"), True),       # nested preview
    (dict(LOGIN, RICEBOWL_DE_SHELL_CHILD="0"), True),
    (LOGIN, False),                                     # not a Luna rice
])
def test_not_applicable_never_notifies_and_never_stores(env, luna, state):
    spawn = _Spawner()
    assert first_run.show_once(env, which_all, spawn, luna=luna) == "not-applicable"
    assert spawn.calls == [] and not state.exists()


def test_missing_notify_send_is_honest_and_retries_next_login(state, capsys):
    spawn = _Spawner()
    result = first_run.show_once(LOGIN, lambda name: None, spawn, luna=True)
    assert result == "no-notify-send" and spawn.calls == []
    err = capsys.readouterr().err
    assert "not shown" in err and "notify-send" in err and "Log Off" in err
    assert not state.exists()
    # Once the tool exists, the hint is shown.
    assert first_run.show_once(LOGIN, which_all, spawn, luna=True) == "shown"


def test_refused_notification_is_reported_and_not_marked_as_shown(state, capsys):
    spawn = _Spawner(code=1)
    assert first_run.show_once(LOGIN, which_all, spawn, luna=True) == "unavailable"
    assert not state.exists()
    err = capsys.readouterr().err
    assert "no notification service" in err and "again at the next login" in err
    assert first_run.show_once(LOGIN, which_all, _Spawner(), luna=True) == "shown"


def test_slow_notify_send_counts_as_delivered_so_it_never_nags_twice(state):
    assert first_run.show_once(LOGIN, which_all, _Spawner(timeout=True), luna=True) == "shown"
    assert state.exists()


def test_unusable_state_dir_skips_instead_of_repeating_every_login(tmp_path, monkeypatch, capsys):
    shared = tmp_path / "open"
    shared.mkdir(mode=0o777)
    os.chmod(shared, 0o777)
    monkeypatch.setenv("XDG_STATE_HOME", str(shared))
    (shared / "ricebowl").mkdir(mode=0o777)
    os.chmod(shared / "ricebowl", 0o777)       # group/world writable: refused
    spawn = _Spawner()
    assert first_run.show_once(LOGIN, which_all, spawn, luna=True) == "no-state"
    assert spawn.calls == []
    assert "no private state directory" in capsys.readouterr().err


def test_a_failure_inside_the_hint_never_raises(monkeypatch, capsys):
    def boom(*_a, **_k):
        raise RuntimeError("bus exploded")
    assert first_run.show_once(LOGIN, which_all, boom, luna=True) == "unavailable"
    assert "skipped" in capsys.readouterr().err


def test_luna_detection_follows_the_recipe():
    assert first_run.is_luna("xp-luna-columns") is True
    assert first_run.is_luna("classic") is False
    assert first_run.is_luna("no-such-recipe") is False
    assert first_run.is_luna(None) is False


def test_session_start_hook_calls_the_hint_after_the_scale_hint():
    source = (session.__file__)
    text = open(source, encoding="utf-8").read()
    assert text.index("_login_scale_hint(env, which, spawn)\n                from . import first_run") > 0
    assert "first_run.show_once(env, which, spawn," in text
