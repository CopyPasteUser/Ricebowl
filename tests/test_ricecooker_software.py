from __future__ import annotations

from types import SimpleNamespace
from unittest import mock

import pytest

from ricebowl.de import package_backends as pb
from ricebowl.de import ricecooker


def test_package_name_validation():
    assert pb.valid_package_name("htop")
    assert pb.valid_package_name("org.mozilla.firefox")
    assert pb.valid_package_name("libgtk-3-0t64")
    assert not pb.valid_package_name("")
    assert not pb.valid_package_name("-rf")
    assert not pb.valid_package_name("foo;rm -rf /")
    assert not pb.valid_package_name("../evil")


def test_search_parsers():
    apt_out = "htop - interactive processes viewer\nbad line\n"
    assert pb.parse_apt_search(apt_out) == [("htop", "interactive processes viewer")]

    pacman_out = (
        "extra/htop 3.3.0-1 [installed]\n"
        "    Interactive process viewer\n"
        "core/nano 8.0-1\n"
        "    Pico editor clone\n"
    )
    assert pb.parse_pacman_search(pacman_out) == [
        ("extra", "htop", "3.3.0-1", "Interactive process viewer"),
        ("core", "nano", "8.0-1", "Pico editor clone"),
    ]

    dnf_out = (
        "==== Name Exactly Matched: htop ====\n"
        "htop.x86_64 : Interactive process viewer\n"
    )
    assert pb.parse_dnf_search(dnf_out) == [("htop", "x86_64", "Interactive process viewer")]

    fp_out = "Firefox\tFast browser\torg.mozilla.firefox\t130.0\tflathub\n"
    assert pb.parse_flatpak_search(fp_out) == [
        ("Firefox", "Fast browser", "org.mozilla.firefox", "130.0", "flathub")
    ]


def test_search_validates_query_and_dispatches_pacman_and_flatpak():
    with pytest.raises(ricecooker.RiceCookerError):
        ricecooker.search("a")

    calls = []

    def fake_run(cmd, **_kwargs):
        calls.append(cmd)
        if cmd[0] == "pacman":
            return SimpleNamespace(returncode=0, stdout="extra/htop 3.3.0-1\n    Process viewer\n", stderr="")
        if cmd[0] == "flatpak":
            return SimpleNamespace(
                returncode=0,
                stdout="Htop\tViewer\tio.htop.Htop\t1.0\tflathub\n",
                stderr="",
            )
        return SimpleNamespace(returncode=1, stdout="", stderr="")

    which = lambda name: f"/usr/bin/{name}" if name in ("pacman", "flatpak") else None
    results = ricecooker.search("htop", which=which, runner=fake_run, release=lambda: 'ID=arch\n')
    assert len(results) == 2
    assert results[0].backend == "pacman" and results[0].install_id == "htop"
    assert results[1].backend == "flatpak" and results[1].install_id == "io.htop.Htop"
    assert ["--", "htop"] == calls[0][-2:]


def test_install_package_all_backends(tmp_path):
    env = {"XDG_CONFIG_HOME": str(tmp_path), "HOME": str(tmp_path)}
    calls = []

    def fake_run(cmd, **_kwargs):
        calls.append(cmd)
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    which = lambda name: f"/usr/bin/{name}"
    for backend, pkg in (
        ("apt", "htop"),
        ("pacman", "htop"),
        ("dnf", "htop"),
        ("flatpak", "org.mozilla.firefox"),
    ):
        res = ricecooker.install_package(backend, pkg, env=env, which=which, runner=fake_run)
        assert res == {"installed": pkg, "backend": backend}

    assert calls[0][:5] == ["pkexec", "apt-get", "install", "-y", "--"]
    assert calls[1][:6] == ["pkexec", "pacman", "-S", "--noconfirm", "--needed", "--"]
    assert calls[2][:5] == ["pkexec", "dnf", "install", "-y", "--"]
    assert calls[3][:6] == ["flatpak", "install", "--user", "--noninteractive", "-y", "--"]
    assert len(ricecooker.load_history(env)) == 4


def test_install_package_rejects_bad_input():
    with pytest.raises(ricecooker.RiceCookerError):
        ricecooker.install_package("brew", "htop")
    with pytest.raises(ricecooker.RiceCookerError):
        ricecooker.install_package("apt", "-y;evil")
