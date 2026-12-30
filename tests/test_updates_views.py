from __future__ import annotations

import subprocess
from unittest import mock

from ricebowl.de import luna_control_panel as cpl
from ricebowl.de import package_backends as pb
from ricebowl.de import ricecooker, ui_catalog, updates_views


def tools(*names):
    return lambda n: f"/usr/bin/{n}" if n in names else None


def cp(cmd, out="", code=0, err=""):
    return subprocess.CompletedProcess(cmd, code, out, err)


def os_release(**kw):
    return lambda: "\n".join(f'{k}="{v}"' for k, v in kw.items())


def test_detect_and_distro_info_for_zypper_apk_xbps():
    assert pb.system_backend(tools("zypper", "rpm"), os_release(ID="opensuse-tumbleweed")) == "zypper"
    assert pb.system_backend(tools("apk"), os_release(ID="alpine")) == "apk"
    assert pb.system_backend(tools("xbps-install", "xbps-query", "xbps-remove"), os_release(ID="void")) == "xbps"
    info = pb.distro_info(os_release(ID="void", PRETTY_NAME="Void Linux"))
    assert info == {"id": "void", "pretty_name": "Void Linux"}


def test_zypper_apk_xbps_aur_parsers():
    z_lu = (
        "S | Repository | Name | Current Version | Available Version | Arch\n"
        "v | openSUSE-Tumbleweed-Oss | htop | 3.2.2-1.1 | 3.3.0-1.1 | x86_64\n"
    )
    assert pb.parse_zypper_lu(z_lu) == [("openSUSE-Tumbleweed-Oss", "htop", "3.3.0-1.1", "x86_64")]

    z_s = "S | Name | Summary | Type\n i | htop | Interactive process viewer | package\n"
    assert pb.parse_zypper_search(z_s) == [("htop", "Interactive process viewer")]

    assert pb.parse_apk_updates("busybox-1.36.1-r0 < 1.36.1-r5\n") == [("busybox", "1.36.1-r5")]
    assert pb.parse_apk_search("htop-3.3.0-r0 - Interactive process viewer\n") == [
        ("htop", "Interactive process viewer")
    ]

    assert pb.parse_xbps_updates("htop-3.3.0_1 update x86_64 https://repo\n") == [
        ("htop", "3.3.0_1", "x86_64")
    ]
    assert pb.parse_xbps_search("[*] htop-3.3.0_1 Interactive process viewer\n") == [
        ("htop", "Interactive process viewer")
    ]
    assert pb.parse_aur_updates("yay 12.3.5-1 -> 12.4.0-1\n") == [("yay", "12.4.0-1")]


def test_ricecooker_check_and_install_zypper_apk_xbps_and_aur(tmp_path):
    env = {"XDG_CONFIG_HOME": str(tmp_path), "XDG_STATE_HOME": str(tmp_path), "HOME": str(tmp_path)}
    calls = []

    def z_run(cmd, **_k):
        calls.append(cmd)
        if cmd[0] == "zypper" and "list-updates" in cmd:
            return cp(cmd, "v | oss | htop | 3.2 | 3.3 | x86_64\n")
        return cp(cmd, "")

    ups = ricecooker.check(env=env, which=tools("zypper", "rpm", "pkexec"), runner=z_run,
                           release=os_release(ID="opensuse-tumbleweed"))
    assert [(u.name, u.backend) for u in ups] == [("htop", "zypper")]
    ricecooker.install([ups[0].package_id], env=env, which=tools("zypper", "rpm", "pkexec"),
                       runner=z_run, release=os_release(ID="opensuse-tumbleweed"))
    assert ["pkexec", "zypper", "--non-interactive", "update"] in calls

    def a_run(cmd, **_k):
        calls.append(cmd)
        return cp(cmd, "busybox-1.36.1-r0 < 1.36.1-r5\n" if cmd[0] == "apk" and "version" in cmd else "")

    ups = ricecooker.check(env=env, which=tools("apk", "pkexec"), runner=a_run,
                           release=os_release(ID="alpine"))
    assert [(u.name, u.backend) for u in ups] == [("busybox", "apk")]

    def x_run(cmd, **_k):
        calls.append(cmd)
        return cp(cmd, "htop-3.3.0_1 update x86_64 repo\n" if cmd[0] == "xbps-install" and "-Sun" in cmd else "")

    ups = ricecooker.check(env=env, which=tools("xbps-install", "xbps-query", "xbps-remove", "pkexec"),
                           runner=x_run, release=os_release(ID="void"))
    assert [(u.name, u.backend) for u in ups] == [("htop", "xbps")]

    # Arch + optional paru AUR check (never runs pkexec for AUR).
    def arch_run(cmd, **_k):
        calls.append(cmd)
        if cmd[0] == "checkupdates":
            return cp(cmd, "", 2)
        if cmd[0] == "paru":
            return cp(cmd, "my-aur-pkg 1.0 -> 2.0\n", 0)
        return cp(cmd, "")

    ups = ricecooker.check(env=env, which=tools("pacman", "checkupdates", "paru"),
                           runner=arch_run, release=os_release(ID="arch"))
    assert [(u.name, u.backend) for u in ups] == [("my-aur-pkg", "aur")]


def test_removal_commands_and_protection_for_new_backends():
    assert pb.removal_command("zypper", "gimp") == ["pkexec", "zypper", "--non-interactive", "remove", "--", "gimp"]
    assert pb.removal_command("apk", "gimp") == ["pkexec", "apk", "del", "--", "gimp"]
    assert pb.removal_command("xbps", "gimp") == ["pkexec", "xbps-remove", "-y", "--", "gimp"]
    for name in ("zypper", "apk-tools", "alpine-base", "xbps", "base-system"):
        assert pb.is_protected(name), name


def test_updates_view_model_helpers():
    assert updates_views.status_state([])["kind"] == "up_to_date"
    assert updates_views.status_state(checking=True)["kind"] == "checking"
    assert updates_views.status_state(error="boom")["kind"] == "error"
    assert updates_views.status_state(reboot_needed=True)["kind"] == "reboot"

    normal = ricecooker.Update("a;1;amd64;main", "a", "1", "amd64", "main", "normal", "")
    sec = ricecooker.Update("b;2;amd64;sec", "b", "2", "amd64", "sec", "security", "")
    assert updates_views.status_state([normal])["kind"] == "available"
    assert updates_views.status_state([normal, sec])["kind"] == "security"
    assert updates_views.status_state([normal, sec])["security_count"] == 1

    # Luna 4-mode round trip
    for mode in ("auto", "weekly", "silent", "off"):
        assert updates_views.luna_schedule_mode(updates_views.prefs_for_luna_mode(mode)) == mode

    # Phantom banner text formatting
    banner = updates_views.phantom_banner_texts(
        updates_views.status_state([normal, sec]), "Arch Linux", "pacman, Flatpak"
    )
    assert "SECURITY ALERT" in banner["headline"]
    assert banner["accent"] is True
    assert "ARCH LINUX" in banner["stamp"]

    # Source badge mapping (never expose raw 'packagekit')
    assert updates_views.source_badge_label("packagekit", {"distro": {"id": "linuxmint"}, "summary": "APT"}) == "APT"
    assert updates_views.source_badge_label("packagekit", {"distro": {"id": "fedora"}}) == "DNF"
    assert updates_views.source_badge_label("packagekit", {"distro": {"id": "opensuse-tumbleweed"}}) == "Zypper"
    assert updates_views.source_badge_label("flatpak") == "Flatpak"
    assert updates_views.source_badge_label("pacman") == "Pacman"
    assert updates_views.source_badge_label("aur") == "AUR"

    # Multi-arch disambiguation
    u64 = ricecooker.Update("libcaca0;1;amd64;main", "libcaca0", "1", "amd64", "main", "normal", "")
    u32 = ricecooker.Update("libcaca0;1;i386;main", "libcaca0", "1", "i386", "main", "normal", "")
    uniq = ricecooker.Update("htop;3;amd64;main", "htop", "3", "amd64", "main", "normal", "")
    all_u = [u64, u32, uniq]
    assert updates_views.display_package_name(u64, all_u) == "libcaca0 (amd64)"
    assert updates_views.display_package_name(u32, all_u) == "libcaca0 (i386)"
    assert updates_views.display_package_name(uniq, all_u) == "htop"

    # Semantic XP shield colours
    assert updates_views.xp_shield_color("up_to_date") == "green"
    assert updates_views.xp_shield_color("available") == "amber"
    assert updates_views.xp_shield_color("reboot") == "amber"
    assert updates_views.xp_shield_color("security") == "red"
    assert updates_views.xp_shield_color("error") == "red"
    assert updates_views.xp_shield_color("checking") == "blue"

    # Natural singular/plural headlines
    assert updates_views._headline_for_state(updates_views.status_state([normal])) == "1 update available"
    assert updates_views._headline_for_state(updates_views.status_state([u64, u32])) == "2 updates available"
    assert updates_views._headline_for_state(updates_views.status_state([sec])) == "1 security update available"
    assert updates_views._headline_for_state(updates_views.status_state([normal, sec])) == "2 updates available (1 security)"


def test_luna_updates_sheet_mnemonics_and_german():
    sheet = cpl.PROPERTY_SHEETS["updates"]
    for lang in ("en", "de"):
        labels = [ui_catalog.translate(t, lang) for t in ("OK", "Cancel", "Apply", *(l for _k, l in sheet["tabs"]))]
        marked = cpl.with_mnemonics(labels)
        letters = [t.split("_", 1)[1][0].lower() for t in marked if "_" in t]
        assert len(letters) == len(labels)
        assert len(set(letters)) == len(letters), (lang, marked)


def test_meridian_shows_the_pending_updates_and_the_empty_state(monkeypatch):
    """The list card stayed hidden: show_all() skips a no_show_all widget."""
    import pytest
    try:
        import gi
        gi.require_version("Gtk", "3.0")
        from gi.repository import GLib, Gtk
    except (ImportError, ValueError) as exc:
        pytest.skip(f"GTK unavailable: {exc}")
    if not Gtk.init_check([])[0]:
        pytest.skip("GTK cannot open a display")
    from ricebowl.de.settings import RiceSpiceWindow

    class Window:
        _meridian_card = RiceSpiceWindow._meridian_card
        _meridian_row = RiceSpiceWindow._meridian_row

        def __init__(self):
            self.Gtk, self.GLib = Gtk, GLib
            self.content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)

        def _text(self, *_a, **_k): pass
        def _state(self, *_a, **_k): pass
        def _show_content(self): self.content.show_all()
        def _background(self, work, done): done(work())

    def visible_labels(widget):
        if not widget.get_visible():
            return []
        if isinstance(widget, Gtk.Label):
            return [widget.get_text()]
        children = widget.get_children() if isinstance(widget, Gtk.Container) else []
        return [text for child in children for text in visible_labels(child)]

    pending = [ricecooker.Update("htop;3;amd64;main", "htop", "3", "amd64", "main", "normal", "")]
    for updates, expected in ((pending, "htop"), ([], "Your software is up to date")):
        monkeypatch.setattr(updates_views, "firmware_section", lambda _win: None)
        monkeypatch.setattr(ricecooker, "check", lambda refresh=True, _u=updates, **_k: _u)
        win = Window()
        updates_views._render_meridian(win, {"distro": {"pretty_name": "Test"}, "backends": []})
        assert expected in visible_labels(win.content)
