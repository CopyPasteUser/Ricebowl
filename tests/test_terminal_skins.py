"""Per-rice terminal skins: generated foot ini, prompt mapping, wrappers, switch, launch plan."""
import unittest
import json
import shutil
import subprocess
from types import SimpleNamespace

import pytest

from ricebowl.de import terminal_skins as ts


def env_for(tmp_path, **extra):
    return {"HOME": str(tmp_path), "XDG_CONFIG_HOME": str(tmp_path / "cfg"), "SHELL": "/bin/bash", **extra}


@pytest.mark.parametrize("look", ts.LOOKS)
def test_ini_has_full_palette(look):
    text = ts.foot_ini(look, {"dejavu sans mono"})
    assert text.count("regular") == 8 and text.count("bright") == 8
    skin = ts.SKINS[look]
    assert f"background={skin['bg']}" in text and f"foreground={skin['fg']}" in text
    assert f"style={skin['cursor']}" in text


@pytest.mark.parametrize("look", ts.LOOKS)
def test_new_windows_have_room_for_the_greeting(look):
    assert "initial-window-size-chars=82x26" in ts.foot_ini(look, set())
    kitty = ts.kitty_conf(look, set())
    assert "initial_window_width 82c" in kitty and "initial_window_height 26c" in kitty
    assert "remember_window_size no" in kitty
    assert "dimensions = { columns = 82, lines = 26 }" in ts.alacritty_toml(look, set())


def test_look_specifics():
    assert "background=0C0C0C" in ts.foot_ini("win10", set())
    assert "regular1=C50F1F" in ts.foot_ini("win10", set())
    assert "blink=yes" in ts.foot_ini("luna", set()) and "style=underline" in ts.foot_ini("luna", set())
    assert "foreground=C0C0C0" in ts.foot_ini("luna", set())
    assert "background=1E1E1E" in ts.foot_ini("meridian", set()) and "alpha=0.94" in ts.foot_ini("meridian", set()) and "blink=no" in ts.foot_ini("meridian", set())


def test_font_fallback_with_mocked_fc_list():
    def run(argv, **_kw):
        return SimpleNamespace(stdout="Cascadia Mono,Cascadia Mono Light\nDejaVu Sans Mono\n")
    fams = ts.installed_families(run)
    assert ts.pick_font("win10", fams) == "Cascadia Mono:size=11"
    assert ts.pick_font("luna", fams) == "DejaVu Sans Mono:size=10"
    assert ts.pick_font("meridian", fams) == "DejaVu Sans Mono:size=12"
    assert ts.pick_font("meridian", {"sf mono"}) == "SF Mono:size=12"
    assert ts.pick_font("luna", {"lucida console"}) == "Lucida Console:size=10"

    def boom(*_a, **_k):
        raise OSError
    assert ts.installed_families(boom) == set()


def test_path_mapping():
    m = ts.map_path
    assert m("win10", "/home/x", "/home/x", "x") == "C:\\Users\\x"
    assert m("win10", "/home/x/a/b", "/home/x", "x") == "C:\\Users\\x\\a\\b"
    assert m("luna", "/home/x/a", "/home/x", "x") == "C:\\Documents and Settings\\x\\a"
    assert m("win10", "/usr/bin", "/home/x", "x") == "C:\\usr\\bin"
    assert m("win10", "/", "/home/x", "x") == "C:\\"
    assert m("meridian", "/home/x", "/home/x", "x") == "~"
    assert m("meridian", "/home/x/proj", "/home/x", "x") == "proj"


def _prompt(shell, snippet, look, cwd, home, user="alex"):
    script = f'. "{snippet}"; cd "{cwd}"; '
    script += ('printf "%s" "$(eval "echo \\"$PS1\\"")"' if shell == "bash"
               else 'print -nP -- "$PROMPT"')
    out = subprocess.run([shell, "-c", script], capture_output=True, text=True,
                         env={"PATH": "/usr/bin:/bin", "RICEBOWL_TERMINAL_LOOK": look,
                              "HOME": str(home), "USER": user})
    return out.stdout


@pytest.mark.skipif(shutil.which("bash") is None, reason="bash")
def test_bash_prompts_and_guard(tmp_path):
    env = env_for(tmp_path)
    d = ts.ensure_files("win10", env, set())
    ts.ensure_files("luna", env, set())
    ts.ensure_files("meridian", env, set())
    home = tmp_path / "h"
    (home / "docs").mkdir(parents=True)
    assert _prompt("bash", d / "prompt-win10.sh", "win10", home, home) == "C:\\Users\\alex>"
    assert _prompt("bash", d / "prompt-win10.sh", "win10", home / "docs", home) == "C:\\Users\\alex\\docs>"
    assert _prompt("bash", d / "prompt-luna.sh", "luna", home / "docs", home) == \
        "C:\\Documents and Settings\\alex\\docs>"
    assert _prompt("bash", d / "prompt-win10.sh", "win10", "/usr", home) == "C:\\usr>"
    assert _prompt("bash", d / "prompt-meridian.sh", "meridian", home / "docs", home).endswith("docs % ")
    assert _prompt("bash", d / "prompt-meridian.sh", "meridian", home, home).endswith(" ~ % ")
    # guard: another or no look leaves PS1 untouched
    out = subprocess.run(["bash", "-c", f'PS1=orig; . "{d}/prompt-win10.sh"; echo "$PS1"'],
                         capture_output=True, text=True, env={"PATH": "/usr/bin:/bin"})
    assert out.stdout.strip() == "orig"


@pytest.mark.skipif(shutil.which("zsh") is None, reason="zsh")
def test_zsh_prompts(tmp_path):
    env = env_for(tmp_path)
    d = ts.ensure_files("win10", env, set())
    home = tmp_path / "h"
    (home / "docs").mkdir(parents=True)
    assert _prompt("zsh", d / "prompt-win10.sh", "win10", home / "docs", home) == "C:\\Users\\alex\\docs>"


def test_wrappers_source_user_rc_first(tmp_path):
    d = ts.ensure_files("win10", env_for(tmp_path), set())
    bash = (d / "bashrc-win10").read_text()
    assert bash.index(".bashrc") < bash.index("prompt-win10.sh")
    zshrc = (d / "zsh-win10" / ".zshrc").read_text()
    assert zshrc.index('.zshrc"') < zshrc.index("prompt-win10.sh")
    assert (d / "zsh-win10" / ".zshenv").exists()
    # the user's own files are never created or touched
    assert not (tmp_path / ".bashrc").exists() and not (tmp_path / ".zshrc").exists()


def test_ensure_files_is_idempotent_and_updates(tmp_path):
    env = env_for(tmp_path)
    d = ts.ensure_files("luna", env, set())
    ini = d / "luna.ini"
    stamp = ini.stat().st_mtime_ns
    ts.ensure_files("luna", env, set())
    assert ini.stat().st_mtime_ns == stamp
    ini.write_text("stale")
    ts.ensure_files("luna", env, set())
    assert "[colors]" in ini.read_text()


def test_switch_default_and_persistence(tmp_path):
    env = env_for(tmp_path)
    assert ts.enabled(env) is True
    ts.set_enabled(False, env)
    assert json.loads((tmp_path / "cfg/ricebowl/terminal.json").read_text())["rice_style"] is False
    assert ts.enabled(env) is False
    (tmp_path / "cfg/ricebowl/terminal.json").write_text("garbage")
    assert ts.enabled(env) is True


def test_plan_skinned_and_off(tmp_path):
    env = env_for(tmp_path)
    which = lambda name: "/usr/bin/foot" if name == "foot" else None
    argv, extra = ts.plan("/tmp", "win10", env, which, set())
    d = tmp_path / "cfg/ricebowl/terminal"
    assert argv[:3] == ["foot", "--config", str(d / "win10.ini")]
    assert ["--working-directory", "/tmp"] == argv[5:7]
    assert argv[3:5] == ["--title", ts.window_title("win10")]
    assert argv[-3:] == ["--rcfile", str(d / "bashrc-win10"), "-i"]
    assert extra == {"RICEBOWL_TERMINAL_LOOK": "win10", "RICEBOWL_TERMINAL_NAME": "foot"}
    ts.set_enabled(False, env)
    assert ts.plan("/tmp", "win10", env, which, set()) == (["foot", "--working-directory", "/tmp"], {})
    assert ts.plan(None, "win10", env, which, set()) == (["foot"], {})


def test_plan_zsh_uses_zdotdir(tmp_path):
    env = env_for(tmp_path, SHELL="/usr/bin/zsh", ZDOTDIR="/home/u/zd")
    argv, extra = ts.skinned_argv("meridian", None, env)
    assert argv[-1] == "/usr/bin/zsh"
    assert extra["RICEBOWL_USER_ZDOTDIR"] == "/home/u/zd"
    assert extra["ZDOTDIR"].endswith("zsh-meridian")


def test_plan_other_shell_gets_colors_only(tmp_path):
    env = env_for(tmp_path, SHELL="/usr/bin/fish")
    argv, extra = ts.skinned_argv("luna", None, env)
    assert argv == ["foot", "--config", str(tmp_path / "cfg/ricebowl/terminal/luna.ini"),
                    "--title", ts.window_title("luna")]


def test_no_look_means_plain_foot(tmp_path):
    which = lambda name: "/usr/bin/foot"
    assert ts.plan(None, None, env_for(tmp_path), which, set()) == (["foot"], {})


def test_missing_foot_falls_back_to_helper_table(tmp_path):
    which = lambda name: "/usr/bin/xterm" if name == "xterm" else None
    argv, extra = ts.plan(None, "win10", env_for(tmp_path), which, set())
    assert argv == ["xterm"] and extra == {}


class BannerTests(unittest.TestCase):
    def test_greeters_muted_only_while_rc_loads_then_banner(self):
        from pathlib import Path
        from ricebowl.de import terminal_skins as t
        text = t._bash_wrapper("win10", Path("/x"))
        mute, rc, unmute = (text.index("neofetch() { :; }"), text.index('. "$HOME/.bashrc"'),
                            text.index("unset -f neofetch"))
        self.assertLess(mute, rc)
        self.assertLess(rc, unmute)
        self.assertLess(unmute, text.index("RiceBowl Cobalt"))
        self.assertIn("Luna", t._bash_wrapper("luna", Path("/x")))
        self.assertIn("Last login", t.banner_snippet("meridian", "en"))
        self.assertIn("Letzte Anmeldung", t.banner_snippet("meridian", "de"))
        self.assertIn("All rights reserved", t.banner_snippet("win10", "en"))
        self.assertIn("Alle Rechte vorbehalten", t.banner_snippet("win10", "de"))
        self.assertIn("Tous droits réservés", t.banner_snippet("win10", "fr"))


@pytest.mark.parametrize("look", ts.LOOKS)
def test_kitty_and_alacritty_configs_have_full_palette(look):
    kitty = ts.kitty_conf(look, {"dejavu sans mono"})
    assert f"background #{ts.SKINS[look]['bg']}" in kitty
    assert f"foreground #{ts.SKINS[look]['fg']}" in kitty
    for i in range(16):
        assert f"color{i} #" in kitty
    alac = ts.alacritty_toml(look, {"dejavu sans mono"})
    assert f'background = "#{ts.SKINS[look]["bg"]}"' in alac
    assert "[colors.normal]" in alac and "[colors.bright]" in alac
    if "alpha" in ts.SKINS[look]:
        assert f"background_opacity {ts.SKINS[look]['alpha']}" in kitty
        assert f"opacity = {ts.SKINS[look]['alpha']}" in alac


def test_choose_terminal_and_plan_for_kitty_and_alacritty(tmp_path):
    only_kitty = lambda name: "/usr/bin/kitty" if name == "kitty" else None
    env = env_for(tmp_path)
    argv, extra = ts.plan("/tmp", "meridian", env, only_kitty, set())
    assert argv[0] == "kitty" and "--config" in argv and "--directory" in argv
    assert extra["RICEBOWL_TERMINAL_NAME"] == "kitty"
    assert (tmp_path / "cfg/ricebowl/terminal/meridian.kitty.conf").exists()

    only_alac = lambda name: "/usr/bin/alacritty" if name == "alacritty" else None
    argv2, extra2 = ts.plan("/tmp", "win10", env, only_alac, set())
    assert argv2[0] == "alacritty" and "--config-file" in argv2 and "-e" in argv2
    assert extra2["RICEBOWL_TERMINAL_NAME"] == "alacritty"
    assert (tmp_path / "cfg/ricebowl/terminal/win10.alacritty.toml").exists()

    both = lambda name: f"/usr/bin/{name}" if name in ("foot", "kitty") else None
    assert ts.choose_terminal(env_for(tmp_path, RICEBOWL_TERMINAL="kitty"), both) == "kitty"
