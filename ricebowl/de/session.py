"""Opt-in labwc session runtime; never modifies the user's XFCE installation."""

from __future__ import annotations

import os
import json
import re
import select
import shlex
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Callable, Iterable, Mapping
from contextlib import ExitStack
from pathlib import Path
from typing import NoReturn

from . import riceprofile, session_text, supervisor_wait, wallpaper_tint


# The terminal and the application launcher are NOT hard dependencies any more:
# they come from the helper table (``helpers``) and are reported unavailable,
# with a reason, when no supported program is installed.
REQUIRED_TOOLS = ("labwc", "waybar", "swaylock")
DESKTOP_NAME = "RiceBowl:labwc:wlroots"
_CONFIG_PREFIX = "ricebowl-labwc-"
# Pre-rice rc.xml snapshot inside the private config (labwc never reads it).
_BASE_RC = ".ricebowl-base-rc.xml"
# A single atomic write from the native shell after its first compositor
# frame callback. Inherited, process-scoped pipe FDs are not filesystem IPC.
_NATIVE_FRAME_READY = b"RICEPLATE_READY_V1\n"
_NATIVE_FRAME_TIMEOUT = 6.0


class SessionError(RuntimeError):
    """The preview session cannot start without a safe, usable baseline."""


def _waybar_recipe_config(recipe: object, env: Mapping[str, str],
                          which: Callable[[str], str | None]) -> tuple[str, str]:
    """Compile per-output compact rules when wlroots reports reliable geometry.

    Never let a missing/broken optional output utility prevent the rescue bar.
    No polling, background process, privileged operation or display mutation.
    """
    from . import recipes
    binary = which("wlr-randr")
    if binary:
        try:
            result = subprocess.run([binary, "--json"], env=dict(env),
                                    capture_output=True, text=True, timeout=2, check=True)
            if len(result.stdout) <= 65_536:
                raw = json.loads(result.stdout)
                if isinstance(raw, list):
                    outputs = {}
                    for item in raw:
                        if not isinstance(item, dict) or item.get("enabled") is not True:
                            continue
                        modes = item.get("modes", [])
                        current = next((mode for mode in modes if isinstance(mode, dict)
                                        and mode.get("current") is True), None)
                        scale = item.get("scale", 1)
                        if (current and type(current.get("width")) is int
                                and type(scale) in (float, int) and 0.5 <= scale <= 4):
                            width = current["width"]
                            if item.get("transform") in ("90", "270", "flipped-90", "flipped-270"):
                                width = current.get("height", width)
                            outputs[item["name"]] = round(width / scale)
                    if outputs:
                        return recipes.waybar_output_configs(recipe, outputs)
        except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError,
                recipes.RecipeError):
            pass
    return recipes.waybar_config(recipe)


def project_root() -> Path:
    return Path(__file__).resolve().parents[2]


def resources() -> Path:
    return Path(__file__).resolve().parent / "resources"


# swaybg frees its decoded image after every render. glibc then raises its dynamic
# mmap threshold to the image size, so the next decode (after any output change)
# lands in the brk heap and stays resident: measured 14.4 MiB of heap at 2560x1440
# after a few scale/rotation changes, 1.4 MiB PSS with this fixed threshold. The
# owner's live swaybg showed the same 14.4 MiB heap.
WALLPAPER_MALLOC_ENV = {"MALLOC_MMAP_THRESHOLD_": "131072"}


def wallpaper_env(env: Mapping[str, str]) -> dict[str, str]:
    """Environment for swaybg: large image buffers go back to the system when freed."""
    return {**env, **WALLPAPER_MALLOC_ENV}


def _start_auto_monitor_trial(env: Mapping[str, str],
                              spawn: Callable[..., subprocess.Popen[bytes]]
                              ) -> subprocess.Popen[bytes] | None:
    """Opt-in *trial*, not silent restoration: a visible GUI must approve it.

    Invalid presets, missing toolkits or a nested preview never change output
    settings. If the approval window fails after a worker starts, its separate
    eighteen-second rollback still restores the original arrangement.
    """
    if (env.get("RICEBOWL_DE_NESTED") != "0"
            or env.get("RICEBOWL_DE_SHELL_CHILD") != "1"):
        return None
    try:
        from . import display_presets, display_restore
        if not display_presets.auto_trial_enabled():
            return None
        # Only now: the settings module graph costs the resident supervisor
        # about 17 MiB, and the trial is off unless the owner opted in.
        from .settings import _gtk_modules
        _gtk_modules()  # Without GTK the user cannot confirm; do not start a trial.
        saved = display_presets.load()
        change = display_restore.begin(saved)
    except (ImportError, OSError, RuntimeError, ValueError) as exc:
        print(f"RiceBowl: automatic monitor trial skipped: {exc}", file=sys.stderr)
        return None
    try:
        return spawn([sys.executable, str(project_root() / "launcher.py"), "de",
                      "display-confirm", "--display-token", change.token],
                     env=dict(env), stdin=subprocess.DEVNULL)
    except OSError as exc:
        print(f"RiceBowl: monitor confirmation unavailable; guard will revert: {exc}",
              file=sys.stderr)
        return None


def _apply_saved_displays(env: Mapping[str, str]) -> bool:
    """Full-login start, before the panel: re-apply the saved layout without a prompt.

    Returns True when the layout is in place (applied or already active), so the
    18-second guarded trial is not offered on top. A changed monitor set, a
    failed apply (rolled back) or a missing tool leaves the outputs untouched
    and the guarded trial (if the owner enabled it) as before.
    """
    if (env.get("RICEBOWL_DE_NESTED") != "0"
            or env.get("RICEBOWL_DE_SHELL_CHILD") != "1"):
        return False
    try:
        from . import display_restore
        result = display_restore.apply_at_login(env)
    except Exception as exc:  # never block the login on an optional display step
        print(f"RiceBowl: saved monitor layout not applied: {exc}", file=sys.stderr)
        return False
    if result.status in ("applied", "already"):
        return True
    if result.detail:
        print(f"RiceBowl: saved monitor layout {result.status}: {result.detail}",
              file=sys.stderr)
    return False


def _setup_notice_argv(notify_send: str, lines: list[str],
                       env: Mapping[str, str]) -> list[str]:
    """The "RiceBowl setup" balloon in the session language.

    Only the display text is translated: the English lines stay the state key
    of ``session_services.unseen_notices`` and the stderr log.
    """
    return [notify_send, "--app-name=RiceBowl", session_text.tr("RiceBowl setup", env),
            "\n".join(session_text.tr(line, env) for line in lines)]


def _login_scale_hint(env: Mapping[str, str], which: Callable[[str], str | None],
                      spawn: Callable[..., subprocess.Popen[bytes]]) -> None:
    """One-time suggestion (never applied) for a >= 180 ppi panel left at scale < 1.5."""
    if (env.get("RICEBOWL_DE_NESTED") != "0"
            or env.get("RICEBOWL_DE_SHELL_CHILD") != "1" or not which("notify-send")):
        return
    try:
        from . import display_presets, wayland_displays
        if display_presets.hint_state() is not None:
            return
        hint = display_presets.scale_hint(wayland_displays.inventory(env))
        if hint is None:
            return
        display_presets.set_hint_state("suggested")  # first login only
        name, scale = hint
        spawn([which("notify-send"), "--app-name=RiceBowl",
               session_text.tr("Small text on this screen?", env),
               session_text.trf(
                   "{name} is a high-density panel. Try a {scale}x scale in Control "
                   "Panel > Display; it is reverted unless you confirm.",
                   env, name=name, scale=f"{scale:g}")],
              env=dict(env), stdin=subprocess.DEVNULL)
    except Exception as exc:  # a hint must never affect the session
        print(f"RiceBowl: display scale hint skipped: {exc}", file=sys.stderr)


def _check_runtime_dir(environment: Mapping[str, str]) -> None:
    directory = environment.get("XDG_RUNTIME_DIR")
    if not directory or not os.path.isabs(directory):
        raise SessionError("XDG_RUNTIME_DIR is missing; log in through a proper user session.")
    try:
        # lstat is intentional: a symlink may redirect session state to an
        # unrelated user-owned directory and must not be accepted as a runtime.
        mode = os.lstat(directory)
    except OSError as exc:
        raise SessionError("XDG_RUNTIME_DIR is not accessible.") from exc
    if (not stat.S_ISDIR(mode.st_mode) or mode.st_uid != os.geteuid()
            or mode.st_mode & 0o077):
        raise SessionError("XDG_RUNTIME_DIR must be an owner-only directory.")


def _custom_labwc_config(recipe: object | None, runtime: str,
                         preferences: Mapping | None = None, *,
                         native_luna_hotkeys: bool = False,
                         nested: bool = False) -> Path:
    """Build private compositor settings without touching installed labwc config."""
    from .recipes import labwc_menu
    from . import preferences as spice_prefs
    from . import window_chrome
    directory = Path(tempfile.mkdtemp(prefix=_CONFIG_PREFIX, dir=runtime))
    try:
        source = resources() / "labwc"
        for name in ("rc.xml", "autostart", "shutdown", "menu.xml"):
            shutil.copyfile(source / name, directory / name)
        # The packaged terminal/launcher keys and fallback menu name no program
        # directly: they take whatever the helper table resolves on this host.
        from . import helpers
        for name in ("rc.xml", "menu.xml"):
            path = directory / name
            text = path.read_text(encoding="utf-8")
            patched = helpers.labwc_xml_commands(text)
            if patched != text:
                path.write_text(patched, encoding="utf-8")
        # Session-only XDG data dir (prepended to XDG_DATA_DIRS by start()).
        window_chrome.private_data_dir(directory).mkdir(mode=0o700)
        if recipe is not None:
            (directory / "menu.xml").write_text(labwc_menu(recipe, nested=nested), encoding="utf-8")
            chrome = window_chrome.labwc_chrome(recipe, **window_chrome.chrome_options(recipe))
            if chrome is not None:
                _atomic_labwc_text(directory / "themerc-override", chrome)
        if preferences is not None:
            spice_prefs.configure_labwc(directory / "rc.xml", preferences)
        rc = directory / "rc.xml"
        base_rc = rc.read_text(encoding="utf-8")
        # The live switch compiles every rice from this exact baseline, so
        # leaving Luna restores a non-Luna rc byte for byte.
        _atomic_labwc_text(directory / _BASE_RC, base_rc)
        if window_chrome.uses_luna_theme(recipe):
            _install_luna_theme(directory)
            _atomic_labwc_text(rc, window_chrome.labwc_rc(base_rc, recipe))
        elif window_chrome.uses_meridian_theme(recipe):
            from . import meridian_appearance
            meridian_dark = meridian_appearance.prefers_dark(recipe)
            _install_meridian_themes(directory)
            _atomic_labwc_text(rc, window_chrome.labwc_rc(base_rc, recipe, dark=meridian_dark))
        elif window_chrome.uses_win10_theme(recipe):
            from . import ten_chrome
            ten_chrome.install_or_warn(directory)
            _atomic_labwc_text(rc, window_chrome.labwc_rc(base_rc, recipe))
        elif window_chrome.uses_phantom_theme(recipe):
            _install_phantom_theme(directory)
            _atomic_labwc_text(rc, window_chrome.labwc_rc(base_rc, recipe))
        if native_luna_hotkeys and recipe is not None and recipe.has_feature("hotkeys.luna"):
            from . import luna_hotkeys
            _atomic_labwc_text(rc, luna_hotkeys.render(rc.read_text(encoding="utf-8"), True,
                                                          power_button=_power_button()))
        (directory / ".ricebowl-managed").touch(mode=0o600)
        return directory
    except BaseException:
        shutil.rmtree(directory)
        raise


def _install_luna_theme(directory: Path) -> None:
    """Copy the Luna button theme privately; degrade honestly if it is broken.

    Without it labwc still applies the Luna colours from themerc-override and
    draws its built-in button glyphs; the session itself must still start.
    """
    from . import window_chrome
    try:
        window_chrome.install_private_theme(directory)
    except OSError as error:
        print(f"RiceBowl: Luna window buttons unavailable, using labwc glyphs: {error}",
              file=sys.stderr)


def _install_meridian_themes(directory: Path) -> None:
    """Copy the Meridian light/dark labwc themes privately; degrade honestly if broken."""
    from . import window_chrome
    for dark in (False, True):
        try:
            window_chrome.install_private_meridian_theme(directory, dark=dark)
        except OSError as error:
            print(f"RiceBowl: Meridian window buttons unavailable, using labwc glyphs: {error}",
                  file=sys.stderr)


def _install_phantom_theme(directory: Path) -> None:
    """Write the Noir-Comic Phantom labwc theme and XBM buttons privately."""
    from . import window_chrome
    try:
        window_chrome.install_private_phantom_theme(directory)
    except OSError as error:
        print(f"RiceBowl: Phantom window buttons unavailable, using labwc glyphs: {error}",
              file=sys.stderr)


def _cleanup_labwc_config(env: Mapping[str, str]) -> None:
    """Remove only a marked private session directory under XDG_RUNTIME_DIR."""
    candidate = env.get("RICEBOWL_DE_SESSION_CONFIG")
    runtime = env.get("XDG_RUNTIME_DIR")
    if not candidate or not runtime:
        return
    directory = Path(candidate)
    if (directory.parent != Path(runtime) or not directory.name.startswith(_CONFIG_PREFIX)
            or directory.is_symlink()):
        return
    try:
        info = directory.stat()
        marker = directory / ".ricebowl-managed"
        if (info.st_uid != os.geteuid() or info.st_mode & 0o077
                or not marker.is_file() or marker.is_symlink()):
            return
    except OSError:
        return
    shutil.rmtree(directory)


def x11_displays_in_use(unix_table: str = "/proc/net/unix",
                        tmp: str = "/tmp") -> set[int]:
    """Display numbers whose X socket/lock exists (abstract sockets included)."""
    import re
    used: set[int] = set()
    try:
        text = Path(unix_table).read_text(errors="replace")
        used.update(int(n) for n in re.findall(r"@/tmp/\.X11-unix/X(\d+)\b", text))
    except OSError:
        pass
    try:
        for entry in os.listdir(tmp):
            m = re.fullmatch(r"\.X(\d+)-lock", entry)
            if m:
                used.add(int(m.group(1)))
        for entry in os.listdir(Path(tmp) / ".X11-unix"):
            m = re.fullmatch(r"X(\d+)", entry)
            if m:
                used.add(int(m.group(1)))
    except OSError:
        pass
    return used


def check_nested_xwayland_display(used: set[int] | None = None) -> None:
    """Nested labwc's Xwayland takes the lowest free display; never fail silently."""
    used = x11_displays_in_use() if used is None else used
    if all(n in used for n in range(33)):
        raise SessionError("No free X display number (0-32) for the nested Xwayland; "
                           "close an X server or remove stale /tmp/.X*-lock files.")
    if 0 in used:
        free = next(n for n in range(33) if n not in used)
        print(f"RiceBowl: X display :0 is in use by the parent session; nested "
              f"Xwayland needs :{free}. If labwc reports 'Failed to bind socket "
              f"@/tmp/.X11-unix/X0', remove a stale /tmp/.X0-lock or start nested "
              f"from a session without DISPLAY.", file=sys.stderr)


def start(
    *,
    nested: bool = False,
    recipe: str | None = None,
    panel: str = "waybar",
    environment: Mapping[str, str] | None = None,
    which: Callable[[str], str | None] = shutil.which,
    execute: Callable[[str, list[str], dict[str, str]], NoReturn] = os.execvpe,
) -> NoReturn:
    """Launch opt-in labwc; full login first reconciles any crashed live switch."""
    if os.geteuid() == 0:
        raise SessionError("RiceBowl Wayland sessions must run as an unprivileged user.")
    if panel not in ("waybar", "native"):
        raise SessionError("Unsupported RiceBowl panel mode.")
    env = dict(os.environ if environment is None else environment)
    # Readiness is only issued through a new supervisor-owned pass_fds pipe
    # during a reviewed native live apply, never inherited from the launcher.
    env.pop("RICEBOWL_DE_READY_FD", None)
    if not nested and not env.get("RICEBOWL_DM_SESSION") and (
        env.get("WAYLAND_DISPLAY") or env.get("DISPLAY")
    ):
        raise SessionError("A desktop is already active. Use --nested to test without replacing it.")
    _check_runtime_dir(env)
    if nested and env.get("DISPLAY"):
        check_nested_xwayland_display()
    if not nested:
        # A display manager may inherit its greeter's display variables.
        # Do not accidentally make the primary login session a nested client.
        env.pop("WAYLAND_DISPLAY", None)
        env.pop("DISPLAY", None)

    binaries = {name: which(name) for name in REQUIRED_TOOLS}
    missing = [name for name, path in binaries.items() if not path]
    # A full login must never become suspend-capable without its idle /
    # before-sleep lock listener. Nested previews do not own system sleep.
    if not nested and not which("swayidle"):
        missing.append("swayidle")
    if missing:
        raise SessionError("Missing Wayland preview dependencies: " + ", ".join(missing))
    if panel == "native" and not which("riceplate-native"):
        raise SessionError("Native RicePlate is not installed in PATH; Waybar remains available.")

    source = project_root()
    launcher = source / "launcher.py"
    config = resources() / "labwc"
    if not launcher.is_file() or not (config / "rc.xml").is_file():
        raise SessionError("Incomplete RiceBowl installation; reinstall the current checkout.")
    from .recipes import (
        RecipeError, SelectionDamaged, load, native_token, selected_recipe, set_damaged_selection_aside,
    )
    explicit_recipe = recipe is not None
    loaded_recipe = None
    use_saved_selection = True
    if not nested:
        from . import live_recovery
        recovered = live_recovery.reconcile()
        if recovered["status"] != "clean":
            print(f"RiceBowl: Wayland switch recovery: {recovered['status']}", file=sys.stderr)
        if recovered["status"] == "unsafe":
            print("RiceBowl: classic is used until the damaged or inaccessible "
                  f"{live_recovery.FILE_NAME} journal in the private recipe directory "
                  "(~/.config/ricebowl/recipes) is inspected and removed.", file=sys.stderr)
        # The previous session's supervisor can still be finishing at a quick
        # re-login. Wait (bounded) for it instead of starting classic.
        for _ in range(_RECOVERY_WAIT_TICKS):
            if recovered["status"] != "in_progress":
                break
            time.sleep(_RECOVERY_WAIT_STEP)
            recovered = live_recovery.reconcile()
        use_saved_selection = recovered["use_saved_selection"]
    if recipe is None and not use_saved_selection:
        # Do not honor a possibly half-committed selection on a fresh login.
        # This does not modify the file; the journal stays for inspection.
        recipe = "classic"
    if recipe is None:
        try:
            recipe = selected_recipe()
        except RecipeError as error:
            print(f"RiceBowl: ignoring invalid saved recipe selection: {error}", file=sys.stderr)
            if isinstance(error, SelectionDamaged):
                try:
                    set_damaged_selection_aside()
                except (OSError, RecipeError) as exc:
                    print(f"RiceBowl: damaged recipe selection stays in place: {exc}",
                          file=sys.stderr)
        if recipe is None and default_luna_applies(panel, nested):
            # First login, or a selection nobody can read: one of the finished
            # rices. A saved choice (even "classic") and Waybar keep their rules.
            recipe = FIRST_LOGIN_RECIPE
    if recipe is not None:
        try:
            loaded_recipe = load(recipe)  # Fail closed for explicitly chosen recipes.
        except RecipeError as error:
            if explicit_recipe:
                raise
            recipe = FIRST_LOGIN_RECIPE if default_luna_applies(panel, nested) else None
            print(f"RiceBowl: saved recipe unavailable, using {recipe or 'classic'}: {error}",
                  file=sys.stderr)
            loaded_recipe = load(recipe) if recipe else None
        else:
            recipe = native_token(recipe)  # Rust consumes the same validated private file.

    env.update({
        "XDG_CURRENT_DESKTOP": DESKTOP_NAME,
        "XDG_SESSION_DESKTOP": "ricebowl",
        "XDG_SESSION_TYPE": "wayland",
        "RICEBOWL_DE_SHELL_CHILD": "1",
        "RICEBOWL_DE_NESTED": "1" if nested else "0",
        "RICEBOWL_DE_PANEL": panel,
    })
    if recipe is not None:
        env["RICEBOWL_DE_RECIPE"] = recipe
    else:
        env.pop("RICEBOWL_DE_RECIPE", None)
    if nested:
        # A nested compositor must never replace the active session's D-Bus/
        # systemd Wayland activation environment.
        env["LABWC_UPDATE_ACTIVATION_ENV"] = "0"
    else:
        env.pop("LABWC_UPDATE_ACTIVATION_ENV", None)

    if not env.get("DBUS_SESSION_BUS_ADDRESS"):
        # A nested preview without an inherited user bus creates its own
        # dbus-run-session below; that private bus may safely own Mako.
        if nested:
            env["RICEBOWL_DE_PRIVATE_BUS"] = "1"
        bus = which("dbus-run-session")
        if not bus:
            raise SessionError("No D-Bus user session and dbus-run-session is unavailable.")
        if env.get("RICEBOWL_DE_BUS_REEXEC") == "1":
            raise SessionError("D-Bus session setup failed; refusing an unbounded restart.")
        env["RICEBOWL_DE_BUS_REEXEC"] = "1"
        args = [bus, "--", sys.executable, str(launcher), "de", "start"]
        if nested:
            args.append("--nested")
        if recipe is not None:
            args.extend(("--recipe", recipe))
        if panel == "native":
            args.extend(("--panel", "native"))
        execute(bus, args, env)
        raise AssertionError("execvpe unexpectedly returned")

    labwc = binaries["labwc"]
    assert labwc is not None
    shell_command = shlex.join([sys.executable, str(launcher), "de", "shell"])
    # Mint 22's labwc 0.7.1 only supports --startup, not --session. Keep a
    # tiny POSIX shell as the parent of our panel supervisor: it requests a
    # compositor exit even if Python crashes or is killed, not only on an
    # ordinary return from the supervisor.
    from . import compositor_library
    session_command = shlex.join(["sh", "-c", compositor_library.apply(
        env, f'{shell_command}; status=$?; {shlex.quote(labwc)} --exit '
             '>/dev/null 2>&1; exit "$status"')])
    from . import preferences as spice_prefs
    spice_values = None
    try:
        spice_values = spice_prefs.load_optional()
    except spice_prefs.PreferenceError as error:
        print(f"RiceBowl: ignoring unsafe RiceSpice preferences: {error}", file=sys.stderr)
    if spice_values is not None:
        spice_prefs.apply_session_environment(env, spice_values)
    if (spice_values is not None and spice_values["accessibility_enabled"]
            and spice_values["screen_reader_enabled"] and not nested):
        env["RICEBOWL_DE_SCREEN_READER"] = "1"
    else:
        env.pop("RICEBOWL_DE_SCREEN_READER", None)
    # Follow the system keyboard layout (session environment only).
    from . import keyboard_layout, language_prefs
    keyboard_layout.apply(env)
    language_prefs.apply(env)
    # Input-method variables for apps: only with an installed, chosen or
    # autostarted fcitx5/ibus; a nested preview never sets them.
    from . import input_method
    if nested:
        for key in (input_method.MARKER, input_method.MARKER_START):
            env.pop(key, None)
    else:
        im_plan = input_method.apply(env, which)
        if im_plan.notice:
            print(f"RiceBowl: {im_plan.notice}", file=sys.stderr)
    # Always use the marked, disposable config in this opt-in session. Live
    # profile switches must never edit the system or the user's labwc files.
    config = _custom_labwc_config(
        loaded_recipe if loaded_recipe is not None and loaded_recipe.menu is not None else None,
        env["XDG_RUNTIME_DIR"], spice_values,
        native_luna_hotkeys=(panel == "native" and not nested),
        nested=nested)
    env["RICEBOWL_DE_SESSION_CONFIG"] = str(config)
    env["RICEBOWL_DE_LIVE"] = "1"
    if not nested:
        try:
            portal_root = config / "portal-config"
            portal_dir = portal_root / "xdg-desktop-portal"
            portal_dir.mkdir(parents=True, exist_ok=True)
            (portal_dir / "RiceBowl-portals.conf").write_text(
                "[preferred]\ndefault=gtk\n"
                # RiceField's chooser follows the rice; GTK when it is absent.
                "org.freedesktop.impl.portal.FileChooser=ricefield;gtk\n"
                "org.freedesktop.impl.portal.ScreenCast=wlr\n"
                "org.freedesktop.impl.portal.Screenshot=wlr\n",
                encoding="utf-8",
            )
            existing_dirs = env.get("XDG_CONFIG_DIRS") or "/etc/xdg"
            env["XDG_CONFIG_DIRS"] = f"{portal_root}:{existing_dirs}"
        except OSError as error:
            print(f"RiceBowl: portal config unavailable: {error}", file=sys.stderr)
    # P1-5: the layout this session starts with, for the taskbar indicator.
    try:
        keyboard_layout.init_state(config, env)
    except OSError as error:
        print(f"RiceBowl: keyboard layout indicator unavailable: {error}", file=sys.stderr)
    # labwc looks up named themes in $XDG_DATA_DIRS/themes. Prepend only the
    # private, disposable session dir; never write ~/.themes or /usr/share.
    from .window_chrome import session_data_dirs
    env["XDG_DATA_DIRS"] = session_data_dirs(config, env.get("XDG_DATA_DIRS"))
    # Session-only Luna app appearance (GTK/icons/cursor/font/Qt) for labwc
    # and every child; any other rice restores the pre-Luna variables, e.g.
    # for a nested preview started from inside a Luna session.
    from . import luna_appearance, meridian_appearance, phantom_appearance
    env = luna_appearance.environment(env, luna_appearance.prepare(
        config, loaded_recipe, env, which=which))
    env = meridian_appearance.environment(env, meridian_appearance.prepare(
        config, loaded_recipe, env, which=which))
    env = phantom_appearance.environment(env, phantom_appearance.prepare(
        config, loaded_recipe, env, which=which))
    try:
        active_recipe_obj = loaded_recipe or load("classic")
        riceprofile.ProfileSession.prepare(config, env, active_recipe_obj, which=which)
        from . import active_theme
        active_theme.sync_best_effort(active_recipe_obj, env)
    except (OSError, riceprofile.ProfileError, ValueError):
        _cleanup_labwc_config(env)
        raise
    from . import renderer_prefs
    env = renderer_prefs.resolve_env(env)
    try:
        execute(labwc, [labwc, "--config-dir", str(config), "--startup", session_command], env)
    except OSError:
        _cleanup_labwc_config(env)
        raise
    raise AssertionError("execvpe unexpectedly returned")


def _stop_process(process: subprocess.Popen[bytes]) -> None:
    """Best-effort, bounded teardown of a child owned by this supervisor.

    PIDs can disappear between poll, TERM, wait and KILL. One misbehaving
    child must not abort the remaining cleanup callbacks or leak another
    owned service, and this path must never wait forever after SIGKILL.
    """
    if process.poll() is not None:
        return
    try:
        process.terminate()
    except ProcessLookupError:
        return
    try:
        process.wait(timeout=3)
        return
    except subprocess.TimeoutExpired:
        pass
    try:
        process.kill()
    except ProcessLookupError:
        return
    try:
        process.wait(timeout=2)
    except subprocess.TimeoutExpired:
        print("RiceBowl: owned child did not exit after bounded termination",
              file=sys.stderr)


FIRST_LOGIN_RECIPE = "xp-luna-columns"
# Logout grace for the supervisor's SIGTERM, and bounded wait at login for a
# previous session's supervisor that still owns a live-switch journal.
_SHUTDOWN_GRACE_TICKS, _SHUTDOWN_GRACE_STEP = 20, 0.1


def _compositor_reachable(env: Mapping[str, str]) -> bool | None:
    """Whether this session's Wayland socket accepts a connection (None: unknown)."""
    import socket
    runtime, display = env.get("XDG_RUNTIME_DIR"), env.get("WAYLAND_DISPLAY")
    if not runtime or not display:
        return None
    path = display if os.path.isabs(display) else os.path.join(runtime, display)
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as probe:
            probe.settimeout(0.5)
            probe.connect(path)
    except (FileNotFoundError, ConnectionRefusedError):
        return False
    except OSError:
        return None
    return True
    return False
_RECOVERY_WAIT_TICKS, _RECOVERY_WAIT_STEP = 50, 0.2


def default_luna_applies(panel: str, nested: bool) -> bool:
    """The full native login starts XP Luna until the owner selects another rice."""
    return panel == "native" and not nested


def _power_button() -> str:
    from . import energy_policy
    return energy_policy.load()[0]["power_button"]


def _spawn_optional_process(
    name: str, command: list[str], *, env: Mapping[str, str],
    spawn: Callable[..., subprocess.Popen[bytes]],
    background: list[subprocess.Popen[bytes]],
) -> subprocess.Popen[bytes] | None:
    """An optional integration must not prevent the compositor from starting."""
    try:
        process = spawn(command, env=dict(env), stdin=subprocess.DEVNULL)
    except OSError as exc:
        print(f"RiceBowl: optional {name} unavailable: {exc}", file=sys.stderr)
        return None
    background.append(process)
    return process


def _await_accessibility_registry(env: Mapping[str, str], which, *,
                                  run: Callable[..., subprocess.CompletedProcess] = subprocess.run,
                                  ticks: int = 25, step: float = 0.02) -> bool:
    """Bounded wait (<= ~0.5 s) until the AT-SPI registry name has an owner.

    Clients started before that would activate a second, X11-mode registry.
    Best effort: a missing busctl or bus never delays the login further.
    """
    busctl = which("busctl")
    if not busctl:
        return False
    try:
        reply = run([busctl, "--user", "call", "org.a11y.Bus", "/org/a11y/bus",
                     "org.a11y.Bus", "GetAddress"], env=dict(env), stdin=subprocess.DEVNULL,
                    capture_output=True, text=True, timeout=3, check=False)
    except (OSError, subprocess.SubprocessError):
        return False
    match = re.fullmatch(r's "([^"\s]+)"\s*', reply.stdout or "")
    if reply.returncode != 0 or match is None:
        return False
    for _ in range(ticks):
        try:
            probe = run([busctl, f"--address={match.group(1)}", "call",
                         "org.freedesktop.DBus", "/org/freedesktop/DBus",
                         "org.freedesktop.DBus", "NameHasOwner", "s",
                         "org.a11y.atspi.Registry"], env=dict(env),
                        stdin=subprocess.DEVNULL, capture_output=True, text=True,
                        timeout=2, check=False)
        except (OSError, subprocess.SubprocessError):
            return False
        if probe.returncode == 0 and probe.stdout.strip() == "b true":
            return True
        time.sleep(step)
    return False


def _start_xdg_autostart(env: Mapping[str, str], *, which, spawn,
                         background: list[subprocess.Popen[bytes]]) -> int:
    """Start the user's XDG autostart entries (P1-10); unsupervised, never fatal."""
    from . import autostart
    try:
        entries, skipped = autostart.plan(env, which)
    except Exception as exc:  # a malformed user file must not stop the login
        print(f"RiceBowl: XDG autostart unavailable: {exc}", file=sys.stderr)
        return 0
    started = 0
    for entry in entries:
        try:
            kwargs = {"cwd": entry.cwd} if entry.cwd else {}
            process = spawn(list(entry.argv), env=dict(env), stdin=subprocess.DEVNULL,
                            **kwargs)
        except OSError as exc:
            print(f"RiceBowl: autostart {entry.name} failed to start: {exc}",
                  file=sys.stderr)
            continue
        background.append(process)
        started += 1
    for name, reason in skipped:
        print(f"RiceBowl: autostart skipped {name}: {reason}", file=sys.stderr)
    print(f"RiceBowl: autostart started {started} entr{'y' if started == 1 else 'ies'}",
          file=sys.stderr)
    return started


class _OptionalService:
    """One bounded crash recovery, with optional alternate installed provider.

    A non-polkit service retries its own command once. An exclusive polkit
    provider transfers ownership to at most one live alternative and never
    overlaps a still-running process or creates a restart loop.
    """

    def __init__(self, name: str, command: list[str], *, env: Mapping[str, str],
                 spawn: Callable[..., subprocess.Popen[bytes]],
                 background: list[subprocess.Popen[bytes]],
                 fallbacks: tuple[list[str], ...] = ()) -> None:
        self.name, self.command = name, command
        self.env, self.spawn, self.background = env, spawn, background
        # Polkit has mutually exclusive providers. On failure, transfer
        # ownership only to an already allowlisted alternative, never start
        # another agent while the previous one is alive.
        self.fallbacks = fallbacks
        self.process = _spawn_optional_process(
            name, command, env=env, spawn=spawn, background=background)
        self.retried = False

    def check(self) -> None:
        if self.retried:
            return
        if self.process is None:
            # A transient exec failure at startup previously left an optional
            # Mako/Orca integration absent for the entire login: no child was
            # registered for supervision. Retry only once, with the same
            # reviewed command and session environment.
            self.retried = True
            print(f"RiceBowl: optional {self.name} failed to start; "
                  "attempting one recovery", file=sys.stderr)
            self.process = _spawn_optional_process(
                self.name, self.command, env=self.env, spawn=self.spawn,
                background=self.background)
            return
        status = self.process.poll()
        if status is None:
            return
        self.retried = True
        if status != 0:
            if self.fallbacks:
                print(f"RiceBowl: optional {self.name} exited with {status}; "
                      "trying a different installed provider", file=sys.stderr)
                self.process = None
                for alternative in self.fallbacks:
                    replacement = _spawn_optional_process(
                        self.name, alternative, env=self.env,
                        spawn=self.spawn, background=self.background)
                    if replacement is not None:
                        self.command, self.process = alternative, replacement
                        break
            else:
                print(f"RiceBowl: optional {self.name} exited with {status}; "
                      "attempting one restart", file=sys.stderr)
                self.process = _spawn_optional_process(
                    self.name, self.command, env=self.env,
                    spawn=self.spawn, background=self.background)


def _atomic_labwc_text(path: Path, content: str) -> None:
    """Replace one supervisor-owned menu/theme text file without partial writes."""
    descriptor, temporary = tempfile.mkstemp(prefix=".ricebowl-labwc-", dir=path.parent)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as output:
            os.fchmod(output.fileno(), 0o600)
            output.write(content)
            output.flush()
            os.fsync(output.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


class _OutputEvents:
    """Debounce a Wayland event pipe; never sample displays on a timer.

    Only a change notification schedules a one-shot inventory comparison.
    External/unavailable watchers leave explicit display-refresh operational.
    """

    def __init__(self, stream: object):
        self.stream = stream
        os.set_blocking(stream.fileno(), False)
        self.deadline: float | None = None
        self.partial = b""

    def ready(self, now: float) -> bool:
        if self.stream is not None:
            try:
                if select.select([self.stream], [], [], 0)[0]:
                    data = os.read(self.stream.fileno(), 4096)
                    if data:
                        buffered = (self.partial + data)[-8192:]
                        *messages, self.partial = buffered.split(b"\n")
                        if b"changed" in messages:
                            self.deadline = now + 0.65
                    else:
                        self.stream.close()
                        self.stream = None
            except (OSError, ValueError):
                self.stream = None
        if self.deadline is not None and now >= self.deadline:
            self.deadline = None
            return True
        return False


class _ResumeGap:
    """Detect suspend without trusting wall-clock jumps or a new daemon.

    CLOCK_BOOTTIME advances during Linux suspend; CLOCK_MONOTONIC does not.
    A changed difference reports a wake once. If the kernel lacks BOOTTIME,
    resume detection is unavailable; existing wl_output events still work.
    """

    def __init__(self, reader: Callable[[], tuple[float, float]] | None = None):
        if reader is None and hasattr(time, "CLOCK_BOOTTIME"):
            reader = lambda: (time.monotonic(), time.clock_gettime(time.CLOCK_BOOTTIME))
        self._read = reader
        self._previous: float | None = None

    def resumed(self) -> bool:
        if self._read is None:
            return False
        try:
            monotonic, boottime = self._read()
        except (OSError, ValueError):
            return False
        offset = boottime - monotonic
        prior, self._previous = self._previous, offset
        return prior is not None and offset - prior >= 1.5


def _wait_with_idle_guard(panel: subprocess.Popen[bytes],
                          idle: subprocess.Popen[bytes] | None,
                          health_check: Callable[[], None] | None = None,
                          watch: Callable[[], Iterable[object]] | None = None
                          ) -> tuple[int, bool]:
    """Supervise even when live RPC is unavailable or deliberately disabled.

    Return (panel exit status, idle watcher failed). A missing security guard
    is fatal in full sessions; never mistake its death for a panel crash that
    should trigger a Waybar rescue.

    ``watch`` names the children ``health_check`` looks at (their exit is what
    it reacts to). With it the wait is event-driven (pidfd + signal wake, see
    ``supervisor_wait``); without it, or where that is unavailable, the
    previous 0.2 s polling loop runs unchanged.
    """
    if idle is None and health_check is None:
        return panel.wait(), False
    with supervisor_wait.SupervisorWait(
            force_poll=True if watch is None else None) as wake:
        while True:
            if idle is not None and idle.poll() is not None:
                print("RiceBowl: idle/lock watcher exited; stopping unprotected "
                      "Wayland session", file=sys.stderr)
                _stop_process(panel)
                return 1, True
            if health_check is not None:
                health_check()
            if not wake.enabled:
                try:
                    return panel.wait(timeout=0.2), False
                except subprocess.TimeoutExpired:
                    continue
            try:
                return panel.wait(timeout=0), False
            except subprocess.TimeoutExpired:
                pass
            wake.sync_processes([panel, idle, *(watch() if watch else ())])
            wake.wait(None)


class _LiveSwitch:
    """One transaction owner for panel, wallpaper, compositor menu and login state."""

    def __init__(self, *, env: dict[str, str], mode: str,
                 which: Callable[[str], str | None],
                 spawn: Callable[..., subprocess.Popen[bytes]],
                 cleanup: ExitStack, initial_panel: subprocess.Popen[bytes],
                 initial_wallpaper: subprocess.Popen[bytes] | None,
                 background: list[subprocess.Popen[bytes]],
                 stopping: Callable[[], bool] | None = None,
                 frame_readiness: bool = True,
                 optional_services: list[_OptionalService] | None = None,
                 idle_guard: subprocess.Popen[bytes] | None = None):
        from . import recipes, staging
        self.env, self.mode, self.which, self.spawn = env, mode, which, spawn
        self.cleanup, self.panel, self.wallpaper = cleanup, initial_panel, initial_wallpaper
        self.background = background
        self.stopping = stopping or (lambda: False)
        # Only processes spawned by *this* supervisor count as managed.
        # Same-UID /proc scans can include unrelated XFCE sessions.
        self.optional_services = optional_services if optional_services is not None else []
        self.idle_guard = idle_guard
        # Production always requires native compositor presentation. Only
        # explicitly constructed process fakes in unit tests disable the gate.
        self._frame_readiness = frame_readiness
        self._pending_ready: dict[int, int] = {}
        self.nested = env.get("RICEBOWL_DE_NESTED") == "1"
        self.active = recipes.load(env.get("RICEBOWL_DE_RECIPE", "classic")).recipe_id
        self.active_digest = staging._hash(self.active)
        self.previous: tuple[str, str] | None = None
        try:
            self.expected_selection, previous = recipes.current_selection()
        except recipes.RecipeError:
            # The full-session launcher already chose a safe classic fallback.
            # A damaged saved selection must not kill the live supervisor too;
            # future applies still fail closed at the normal selection preflight.
            self.expected_selection, previous = self.active, None
        # A state-less profile reads as classic, but a first full login really
        # runs XP Luna: that, not classic, is the rice a later live apply and
        # its next-login Restore must return to.
        self.implicit_selection = "classic"
        if not self.nested and self.active != "classic":
            try:
                if recipes.selected_recipe() is None:
                    self.implicit_selection = self.active
            except recipes.RecipeError:
                pass
        if self.expected_selection == self.active and previous:
            try:
                # On a fresh login, accept only a previously pinned private
                # recipe or an immutable built-in as a live rollback target.
                state = recipes._read_selection(recipes._private_recipe_dir(create=False))
                pinned = state.get("previous_sha256") if state and state["schema_version"] == 2 else None
                actual = staging._hash(previous)
                if pinned == actual or (pinned is None and previous in recipes.BUILTINS):
                    self.previous = (previous, actual)
            except recipes.RecipeError:
                pass
        self.menu = Path(env["RICEBOWL_DE_SESSION_CONFIG"]) / "menu.xml"
        self.chrome = self.menu.with_name("themerc-override")
        self.rc = self.menu.with_name("rc.xml")
        from . import luna_hotkeys, window_chrome
        # Retain all reviewed RiceSpice input preferences. Every rice's rc is
        # compiled from the pre-rice baseline the session wrote; without it,
        # remove only our own exact shortcuts and Luna theme sections.
        base = self.menu.with_name(_BASE_RC)
        if self.rc.is_file() and base.is_file() and not base.is_symlink():
            self._base_rc = base.read_text(encoding="utf-8")
        elif self.rc.is_file():
            self._base_rc = window_chrome.without_luna_rc(luna_hotkeys.without_shortcuts(
                self.rc.read_text(encoding="utf-8")))
        else:
            self._base_rc = None
        self.profile = (riceprofile.ProfileSession.from_environment(env)
                        if any(key.env_key in env for key in riceprofile.CLIENTS) else None)
        self.fallback = False

    def _services_status(self) -> dict[str, str]:
        """Expose only owned service health, never bus names, PIDs or commands."""
        if self.nested and self.env.get("RICEBOWL_DE_PRIVATE_BUS") != "1":
            return {"notifications": "external-session",
                    "authorization": "external-session",
                    "screen_reader": "not_managed", "lock_guard": "not_managed"}
        health = {"notifications": "unavailable",
                  "authorization": ("not_managed" if self.nested else "unavailable"),
                  "screen_reader": "not_managed",
                  "lock_guard": ("not_managed" if self.nested else
                                 "running" if self.idle_guard is not None
                                 and self.idle_guard.poll() is None else "stopped")}
        roles = {"RicePop notifications": "notifications",
                 "polkit authentication agent": "authorization",
                 "Orca screen reader": "screen_reader"}
        for service in self.optional_services:
            role = roles.get(service.name)
            if role is not None:
                health[role] = ("running" if service.process is not None
                                and service.process.poll() is None else "stopped")
        return health

    def status(self) -> dict:
        return {"version": 1, "ok": True, "active": self.active,
                "semantic_sha256": self.active_digest,
                "previous": self.previous[0] if self.previous else None,
                "can_restore": self.previous is not None,
                "next_login_persisted": not self.nested,
                "panel": "waybar-fallback" if self.fallback else self.mode,
                "applied": True,
                "services": self._services_status(),
                "applications": self.profile.status() if self.profile else {
                    "taskotto": "not_managed", "ricefield": "not_managed"}}

    def _refresh_base_rc(self) -> None:
        """Re-read the baseline: Control Panel input changes rewrite it live (P1-4),
        so a later rice switch must compile from the file, not a start-up copy."""
        base = self.menu.with_name(_BASE_RC)
        if self._base_rc is not None and base.is_file() and not base.is_symlink():
            try:
                self._base_rc = base.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError):
                pass

    def _reconfigure(self) -> None:
        binary = self.which("labwc")
        if not binary:
            from .live import LiveError
            raise LiveError("labwc reconfiguration is unavailable", code="component_unavailable")
        subprocess.run([binary, "--reconfigure"], env=self.env, check=True,
                       timeout=4, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def _await_panel_frame(self, process: subprocess.Popen[bytes]) -> None:
        """Confirm the *new process* rendered a real Wayland compositor frame.

        Liveness and successful recipe parsing alone do not authorize
        replacing an already usable shell. Timeouts, EOF, malformed messages
        and crashes all fail closed; no polling daemon or host file is used.
        """
        from .live import LiveError
        reader = self._pending_ready.pop(id(process), None)
        if reader is None:
            if self.mode == "native" and not self.fallback and self._frame_readiness:
                raise LiveError("Native replacement lacks compositor readiness channel",
                                code="component_failed")
            # Waybar has no RicePlate compositor-frame protocol. Preserve its
            # existing bounded liveness check instead of claiming a frame.
            time.sleep(0.5)
            if process.poll() is not None:
                raise LiveError("New shell component exited during activation",
                                code="component_failed")
            return
        try:
            deadline = time.monotonic() + _NATIVE_FRAME_TIMEOUT
            while not self.stopping():
                if process.poll() is not None:
                    break
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    break
                ready, _, _ = select.select([reader], [], [], min(remaining, 0.2))
                if ready:
                    message = os.read(reader, 64)
                    if message == _NATIVE_FRAME_READY and process.poll() is None:
                        return
                    break
        finally:
            os.close(reader)
        if self.stopping():
            raise LiveError("Session is shutting down", code="session_stopping")
        raise LiveError("New native RicePlate did not present a compositor frame",
                        code="component_failed")

    def _start_panel(self, token: str, recipe: object) -> subprocess.Popen[bytes]:
        from . import recipes
        native = self.mode == "native" and not self.fallback
        if native:
            binary = self.which("riceplate-native")
            if not binary:
                from .live import LiveError
                raise LiveError("Native RicePlate is unavailable", code="component_unavailable")
            command = [binary, "--recipe", recipes.native_token(token)]
        else:
            binary = self.which("waybar")
            if not binary:
                from .live import LiveError
                raise LiveError("Waybar fallback is unavailable", code="component_unavailable")
            directory = Path(self.cleanup.enter_context(tempfile.TemporaryDirectory(
                prefix="ricebowl-live-plate-", dir=self.env["XDG_RUNTIME_DIR"])))
            config, style = _waybar_recipe_config(recipe, self.env, self.which)
            for name, content in (("config.jsonc", config), ("style.css", style)):
                (directory / name).write_text(content, encoding="utf-8")
            command = [binary, "--config", str(directory / "config.jsonc"),
                       "--style", str(directory / "style.css")]
        from . import luna_appearance, meridian_appearance, phantom_appearance
        # The panel (and every app it launches) follows the rice it shows:
        # Luna/Meridian/Phantom get their private appearance, any other rice
        # restores the originals. labwc's own environment cannot be changed live.
        spawn_env = luna_appearance.environment(
            {**self.env, "RICEBOWL_DE_RECIPE": recipes.native_token(token)},
            luna_appearance.prepare(Path(self.env["RICEBOWL_DE_SESSION_CONFIG"]), recipe,
                                    self.env, which=self.which))
        spawn_env = meridian_appearance.environment(
            spawn_env,
            meridian_appearance.prepare(Path(self.env["RICEBOWL_DE_SESSION_CONFIG"]), recipe,
                                        spawn_env, which=self.which))
        spawn_env = phantom_appearance.environment(
            spawn_env,
            phantom_appearance.prepare(Path(self.env["RICEBOWL_DE_SESSION_CONFIG"]), recipe,
                                       spawn_env, which=self.which))
        if not native:
            # XFCE/X11 may export GDK_BACKEND=x11. Waybar is a Wayland-only
            # layer-shell client; scope the override to this child process.
            # Never change the parent's XFCE environment or native clients.
            spawn_env["GDK_BACKEND"] = "wayland"
        # Never leak a readiness descriptor inherited from an outer process
        # into the wallpaper, rescue bar or a later replacement.
        spawn_env.pop("RICEBOWL_DE_READY_FD", None)
        if native and self._frame_readiness:
            read_fd, write_fd = os.pipe2(os.O_CLOEXEC)
            try:
                spawn_env["RICEBOWL_DE_READY_FD"] = str(write_fd)
                process = self.spawn(command, env=spawn_env, stdin=subprocess.DEVNULL,
                                     pass_fds=(write_fd,))
            except BaseException:
                os.close(read_fd)
                raise
            finally:
                os.close(write_fd)
            self._pending_ready[id(process)] = read_fd
            return process
        return self.spawn(command, env=spawn_env, stdin=subprocess.DEVNULL)

    def rescue_panel(self) -> None:
        """Try one bounded Waybar rescue without changing saved user state.

        Reuse only the reviewed active recipe, never a changed imported file.
        A failed rescue is surfaced to the supervisor rather than looped.
        """
        from . import luna_hotkeys, recipes, staging, window_chrome
        from .live import LiveError
        if self.stopping():
            raise LiveError("Session is shutting down", code="session_stopping")
        recipe = recipes.load(self.active)
        if staging._hash(self.active) != self.active_digest:
            raise LiveError("Active recipe changed; rescue refused", code="recipe_changed")
        self.fallback = True
        candidate = self._start_panel(self.active, recipe)
        time.sleep(0.5)
        if self.stopping():
            _stop_process(candidate)
            raise LiveError("Session is shutting down", code="session_stopping")
        if candidate.poll() is not None:
            _stop_process(candidate)
            raise LiveError("Waybar rescue exited during activation", code="component_failed")
        # The Luna IPC listener belongs to native RicePlate. If that process
        # crashed, a rescue bar must not inherit dead Ctrl+Alt Luna bindings
        # (labwc 0.7.x has no show-desktop action; C-A-d is then unbound).
        # The Luna window chrome itself stays: it does not depend on RicePlate.
        self._refresh_base_rc()
        old_rc = self.rc.read_text(encoding="utf-8") if self._base_rc is not None else None
        rescue_rc = (luna_hotkeys.render(window_chrome.labwc_rc(self._base_rc, recipe), False)
                     if self._base_rc is not None else None)
        if old_rc is not None and rescue_rc is not None and old_rc != rescue_rc:
            try:
                _atomic_labwc_text(self.rc, rescue_rc)
                self._reconfigure()
            except (OSError, subprocess.SubprocessError, LiveError) as error:
                # Preserve a usable Waybar rescue even if the compositor's
                # reconfigure command fails. Log the incomplete hotkey reset.
                print(f"RiceBowl: Waybar rescue shortcuts not reset: {error}",
                      file=sys.stderr)
        self.panel = candidate

    def handle(self, request: dict) -> dict:
        from . import live_recovery, recipes, staging
        from . import luna_hotkeys, window_chrome
        from .live import LiveError
        import re

        action, token, digest, expected = (request[key] for key in
                                           ("action", "recipe", "sha256", "expected"))
        if action == "status":
            if any(value is not None for value in (token, digest, expected)):
                raise LiveError("Status takes no change options", code="invalid_live_request")
            return self.status()
        if self.stopping():
            raise LiveError("Session is shutting down", code="session_stopping")
        if action == "refresh-outputs":
            if any(value is not None for value in (token, digest, expected)):
                raise LiveError("Output refresh takes no change options", code="invalid_live_request")
            # Native RicePlate follows wl_output changes directly. Only its
            # Waybar rescue/fallback needs an output-specific config refresh.
            if self.mode == "native" and not self.fallback:
                return {**self.status(), "changed": False}
            try:
                recipe = recipes.load(self.active)
                if staging._hash(self.active) != self.active_digest:
                    raise LiveError("Active recipe changed; output refresh refused",
                                    code="recipe_changed")
                new_panel = self._start_panel(self.active, recipe)
            except LiveError as exc:
                if exc.code == "recipe_changed":
                    raise
                raise LiveError("Waybar output refresh could not start",
                                code="component_failed") from exc
            except (recipes.RecipeError, OSError) as exc:
                raise LiveError("Waybar output refresh could not start",
                                code="component_failed") from exc
            try:
                self._await_panel_frame(new_panel)
            except LiveError:
                _stop_process(new_panel)
                raise
            if self.stopping():
                _stop_process(new_panel)
                raise LiveError("Session is shutting down", code="session_stopping")
            old_panel, self.panel = self.panel, new_panel
            _stop_process(old_panel)
            return {**self.status(), "changed": True}
        if action == "reload-wallpaper":
            if any(value is not None for value in (token, digest, expected)):
                raise LiveError("Wallpaper reload takes no change options", code="invalid_live_request")
            wallpaper_binary = self.which("swaybg")
            if not wallpaper_binary:
                raise LiveError("Wallpaper component (swaybg) is unavailable",
                                code="component_unavailable")
            from . import live_wallpaper, wallpaper_prefs
            shown = recipes.load(self.active)
            chosen_wp, wp_mode = wallpaper_prefs.for_recipe(shown, self.env)
            if not chosen_wp.is_file():
                raise LiveError("Selected wallpaper image is missing", code="component_unavailable")
            try:
                new_wp = self.spawn(
                    live_wallpaper.command(
                        [wallpaper_binary, "--image", str(chosen_wp), "--mode", wp_mode],
                        wallpaper_prefs.video_for(shown.recipe_id), self.which, self.env),
                    env=wallpaper_env(self.env))
            except OSError as exc:
                raise LiveError("Could not start wallpaper renderer",
                                code="component_failed") from exc
            time.sleep(0.15)
            if new_wp.poll() is not None:
                raise LiveError("Wallpaper renderer exited immediately", code="component_failed")
            old_wp, self.wallpaper = self.wallpaper, new_wp
            if old_wp is not None:
                _stop_process(old_wp)
            wallpaper_tint.publish(chosen_wp, self.env)
            return {**self.status(), "changed": True}
        if expected is not None and expected != self.active:
            raise LiveError("Active rice changed; review again", code="selection_conflict")
        if action == "restore":
            if token is not None or digest is not None or self.previous is None:
                raise LiveError("There is no previous live rice", code="rollback_unavailable")
            token, digest = self.previous
        elif (action != "apply" or not isinstance(token, str) or
              not re.fullmatch(r"[a-z][a-z0-9-]{1,31}", token) or
              not isinstance(digest, str) or not re.fullmatch(r"[a-f0-9]{64}", digest)):
            raise LiveError("Apply requires a reviewed ID and SHA-256", code="invalid_live_request")
        assert token is not None and digest is not None
        try:
            recipe = recipes.load(token)
            if staging._hash(token) != digest:
                raise LiveError("Recipe changed since review", code="recipe_changed")
            if token == self.active:
                return {**self.status(), "changed": False}
            # Preflight *every* component before mutating the active compositor.
            from . import live_wallpaper, wallpaper_prefs
            if not self.nested:
                wallpaper_prefs.adopt(self.active)
            wallpaper_path, wallpaper_mode = wallpaper_prefs.for_recipe(recipe, self.env)
            wallpaper_binary = self.which("swaybg")
            if not wallpaper_binary or not wallpaper_path.is_file():
                raise LiveError("Wallpaper component is unavailable", code="component_unavailable")
            new_menu = (recipes.labwc_menu(recipe, nested=self.nested) if recipe.menu is not None else
                        (resources() / "labwc/menu.xml").read_text(encoding="utf-8"))
            old_menu = self.menu.read_text(encoding="utf-8")
            from . import meridian_appearance
            meridian_dark = meridian_appearance.prefers_dark(recipe, self.env)
            new_chrome = window_chrome.labwc_chrome(
                recipe, **window_chrome.chrome_options(recipe, self.env))
            old_chrome = self.chrome.read_text(encoding="utf-8") if self.chrome.exists() else None
            self._refresh_base_rc()
            old_rc = (self.rc.read_text(encoding="utf-8")
                      if self._base_rc is not None else None)
            new_rc = (luna_hotkeys.render(
                window_chrome.labwc_rc(self._base_rc, recipe, dark=meridian_dark),
                self.mode == "native" and not self.fallback and not self.nested
                and recipe.has_feature("hotkeys.luna"), power_button=_power_button())
                if self._base_rc is not None else None)
            if (window_chrome.uses_luna_theme(recipe)
                    and not window_chrome.private_theme_installed(self.menu.parent)):
                # Additive and private: an unused theme dir is harmless if
                # this switch later fails, so it needs no rollback.
                _install_luna_theme(self.menu.parent)
            if (window_chrome.uses_meridian_theme(recipe)
                    and not window_chrome.private_meridian_theme_installed(
                        self.menu.parent, dark=meridian_dark)):
                _install_meridian_themes(self.menu.parent)
            if window_chrome.uses_win10_theme(recipe):
                from . import ten_chrome
                ten_chrome.install_or_warn(self.menu.parent)
            if (window_chrome.uses_phantom_theme(recipe)
                    and not window_chrome.private_phantom_theme_installed(self.menu.parent)):
                _install_phantom_theme(self.menu.parent)
            old_digest = self.active_digest
            if self.profile:
                # The live supervisor also rewrites these files on a rice switch;
                # compare against the files as they are now, not at login.
                self.profile.refresh()
            prepared_profiles = self.profile.preflight(recipe) if self.profile else {}
            selection_before = recipes._selection_snapshot() if not self.nested else None
            if not self.nested and recipes.current_selection()[0] != self.expected_selection:
                raise LiveError("Next-login selection changed", code="selection_conflict")
        except riceprofile.ProfileError as exc:
            raise LiveError(str(exc), code="profile_unavailable") from exc
        except (recipes.RecipeError, OSError) as exc:
            raise LiveError("Recipe is invalid or an asset is unavailable",
                            code="invalid_recipe") from exc

        new_panel = None
        new_wallpaper = None
        menu_attempted = False
        chrome_attempted = False
        rc_attempted = False
        profile_original = None
        selection_attempted = False
        pending_recovery = None
        try:
            if not self.nested:
                pending_recovery = live_recovery.begin(token, digest, selection_before)
            new_wallpaper = self.spawn(live_wallpaper.command(
                [wallpaper_binary, "--image", str(wallpaper_path), "--mode", wallpaper_mode],
                wallpaper_prefs.video_for(recipe.recipe_id), self.which, self.env),
                env=wallpaper_env(self.env), stdin=subprocess.DEVNULL)
            new_panel = self._start_panel(token, recipe)
            self._await_panel_frame(new_panel)
            if new_wallpaper.poll() is not None:
                raise LiveError("New wallpaper exited during activation", code="component_failed")
            wallpaper_tint.publish(wallpaper_path, self.env)
            if self.stopping():
                raise LiveError("Session is shutting down", code="session_stopping")
            menu_attempted = True
            _atomic_labwc_text(self.menu, new_menu)
            chrome_attempted = True
            if new_chrome is not None:
                _atomic_labwc_text(self.chrome, new_chrome)
            else:
                self.chrome.unlink(missing_ok=True)
            if new_rc is not None and new_rc != old_rc:
                rc_attempted = True
                _atomic_labwc_text(self.rc, new_rc)
            self._reconfigure()
            if self.profile:
                profile_original = self.profile.commit(prepared_profiles)
            if not self.nested:
                selection_attempted = True
                recipes.change_selection(
                    token,
                    expected_active=(self.implicit_selection if selection_before is None
                                     else self.expected_selection),
                    expected_semantic_sha256=digest,
                    expected_selection_state=selection_before,
                    implicit_active=self.implicit_selection)
            # A freshly painted candidate may crash during labwc reconfigure,
            # profile commit or durable preference writes. Recheck both owned
            # processes before publishing the new active recipe, otherwise a
            # crashed compositor surface could become the rollback baseline.
            if new_panel.poll() is not None or new_wallpaper.poll() is not None:
                raise LiveError("New shell component exited during activation",
                                code="component_failed")
            if self.stopping():
                raise LiveError("Session is shutting down", code="session_stopping")
            if pending_recovery is not None:
                live_recovery.finish(pending_recovery)
        except (LiveError, OSError, ValueError, subprocess.SubprocessError,
                riceprofile.ProfileError) as exc:
            if new_panel is not None:
                _stop_process(new_panel)
            if new_wallpaper is not None:
                _stop_process(new_wallpaper)
            recovery_errors = []
            if profile_original is not None and self.profile:
                try:
                    self.profile.restore(profile_original)
                except riceprofile.ProfileError as restore_error:
                    recovery_errors.append(f"profile: {restore_error}")
            if menu_attempted:
                try:
                    _atomic_labwc_text(self.menu, old_menu)
                except OSError as restore_error:
                    recovery_errors.append(f"menu: {restore_error}")
            if chrome_attempted:
                try:
                    if old_chrome is not None:
                        _atomic_labwc_text(self.chrome, old_chrome)
                    else:
                        self.chrome.unlink(missing_ok=True)
                except OSError as restore_error:
                    recovery_errors.append(f"chrome: {restore_error}")
            if rc_attempted and old_rc is not None:
                try:
                    _atomic_labwc_text(self.rc, old_rc)
                except OSError as restore_error:
                    recovery_errors.append(f"shortcuts: {restore_error}")
            if menu_attempted or chrome_attempted or rc_attempted:
                try:
                    self._reconfigure()
                except (OSError, subprocess.SubprocessError, LiveError) as restore_error:
                    recovery_errors.append(f"labwc: {restore_error}")
            if selection_attempted and not isinstance(exc, recipes.SelectionStateConflict):
                try:
                    recipes._restore_failed_live_selection(
                        token, digest, selection_before, self.implicit_selection)
                except (recipes.RecipeError, OSError) as restore_error:
                    recovery_errors.append(f"selection: {restore_error}")
            if not recovery_errors and pending_recovery is not None:
                try:
                    live_recovery.finish(pending_recovery)
                except live_recovery.LiveRecoveryError as restore_error:
                    recovery_errors.append(f"journal: {restore_error}")
            if recovery_errors:
                print("RiceBowl: incomplete live recovery: " + "; ".join(recovery_errors),
                      file=sys.stderr)
                raise LiveError("Live recovery incomplete; restart the opt-in session",
                                code="rollback_failed") from exc
            if isinstance(exc, LiveError):
                raise
            if isinstance(exc, live_recovery.LiveRecoveryError):
                raise LiveError(str(exc), code="recovery_required") from exc
            if isinstance(exc, riceprofile.ProfileError):
                raise LiveError(str(exc), code="profile_unavailable") from exc
            if isinstance(exc, recipes.SelectionConflict):
                raise LiveError("Next-login selection changed during activation",
                                code="selection_conflict") from exc
            if isinstance(exc, recipes.RecipeFingerprintMismatch):
                raise LiveError("Recipe changed during activation",
                                code="recipe_changed") from exc
            raise LiveError("Live activation failed; previous rice retained",
                            code="component_failed") from exc

        old_panel, old_wallpaper, old_active = self.panel, self.wallpaper, self.active
        self.panel, self.wallpaper, self.active = new_panel, new_wallpaper, token
        self.active_digest = digest
        self.expected_selection = token
        self.previous = (old_active, old_digest)
        self.env["RICEBOWL_DE_RECIPE"] = recipes.native_token(token)
        _stop_process(old_panel)
        if old_wallpaper is not None:
            _stop_process(old_wallpaper)
            self.background.remove(old_wallpaper)
        self.background.append(new_wallpaper)
        return {**self.status(), "changed": True}


def _refresh_changed_outputs(controller: _LiveSwitch, previous: tuple[str, str] | None,
                             env: Mapping[str, str], which: Callable[[str], str | None]
                             ) -> tuple[str, str]:
    """Only replace the owned Waybar when a wl_output event changed its layout."""
    from . import recipes, staging
    from .live import LiveError

    current = controller.active
    try:
        recipe = recipes.load(current)
        if staging._hash(current) != controller.active_digest:
            raise LiveError("Active recipe changed; output refresh refused",
                            code="recipe_changed")
    except recipes.RecipeError as exc:
        raise LiveError("Active recipe is no longer valid", code="recipe_changed") from exc
    config = _waybar_recipe_config(recipe, env, which)[0]
    signature = (current, config)
    if signature != previous:
        controller.handle({"action": "refresh-outputs", "recipe": None,
                           "sha256": None, "expected": None})
    return signature


def shell(
    *,
    environment: Mapping[str, str] | None = None,
    which: Callable[[str], str | None] = shutil.which,
    spawn: Callable[..., subprocess.Popen[bytes]] = subprocess.Popen,
) -> int:
    """Supervise the temporary native Wayland shell until its panel exits."""
    env = dict(os.environ if environment is None else environment)
    # Readiness is only issued through a new supervisor-owned pass_fds pipe
    # during a reviewed native live apply, never inherited from the launcher.
    env.pop("RICEBOWL_DE_READY_FD", None)
    if env.get("RICEBOWL_DE_SHELL_CHILD") != "1" or not env.get("WAYLAND_DISPLAY"):
        raise SessionError("RiceBowl's Wayland shell may only run inside its labwc session.")
    waybar = which("waybar")
    if not waybar:
        raise SessionError("Waybar is required until RicePlate's native panel is ready.")
    panel_mode = env.get("RICEBOWL_DE_PANEL", "waybar")
    if panel_mode not in ("waybar", "native"):
        raise SessionError("Unsupported RiceBowl panel mode.")
    nested = env.get("RICEBOWL_DE_NESTED") == "1"
    private_bus = nested and env.get("RICEBOWL_DE_PRIVATE_BUS") == "1"

    base = resources()
    background: list[subprocess.Popen[bytes]] = []
    optional_services: list[_OptionalService] = []
    panel: subprocess.Popen[bytes] | None = None
    live_controller: _LiveSwitch | None = None
    if not nested:
        from . import game_mode
        game_mode.end_leftover()
    with ExitStack() as cleanup:
        cleanup.callback(_cleanup_labwc_config, env)
        config = base / "waybar/config.jsonc"
        style = base / "waybar/style.css"
        selected = env.get("RICEBOWL_DE_RECIPE")
        wallpaper_process: subprocess.Popen[bytes] | None = None
        try:
            if panel_mode == "native":
                from . import rust_supervisor
                from .recipes import load as _load_sup_recipe
                _sup_recipe = _load_sup_recipe(selected or "classic")
                rust_bin = rust_supervisor.should_use_rust(
                    env, panel_mode=panel_mode, recipe=_sup_recipe, which=which, spawn=spawn)
                if selected and not nested:
                    # Heals a boot splash that something else changed; no-op when it matches.
                    from . import plymouth_sync
                    plymouth_sync.sync_plymouth_for_recipe(selected)
                if rust_bin is not None:
                    rust_supervisor.plan_and_handover(
                        rust_bin, env=env, selected=selected, recipe=_sup_recipe,
                        nested=nested, private_bus=private_bus, which=which,
                        base=base, plate_config_dir=None,
                    )
            if selected:
                from .recipes import load, waybar_config
                _check_runtime_dir(env)
                recipe = load(selected)
                directory = Path(cleanup.enter_context(tempfile.TemporaryDirectory(
                    prefix="ricebowl-plate-", dir=env["XDG_RUNTIME_DIR"])))
                config = directory / "config.jsonc"
                style = directory / "style.css"
                generated_config, generated_style = _waybar_recipe_config(recipe, env, which)
                for path, content in ((config, generated_config), (style, generated_style)):
                    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                    with os.fdopen(fd, "w", encoding="utf-8") as output:
                        output.write(content)
            # Establish full-session lock supervision before optional clients.
            idle_process: subprocess.Popen[bytes] | None = None
            if env.get("RICEBOWL_DE_NESTED") != "1":
                idle = which("swayidle")
                locker = which("swaylock")
                if not idle or not locker:
                    raise SessionError(
                        "Full Wayland session requires swayidle and swaylock "
                        "for automatic and pre-suspend screen locking.")
                # One fixed lock path for idle, suspend and logind locks.
                # swaylock -f confirms the compositor lock before the short
                # best-effort IPC clear runs, avoiding plaintext before sleep.
                lock_command = shlex.join(
                    [sys.executable, str(project_root() / "launcher.py"), "de", "lock"])
                # Energy policy: screen off / idle suspend (swayidle timers
                # only, no polling); suspend always locks first.
                from . import energy_policy
                policy, policy_problem = energy_policy.load()
                energy_notices = [policy_problem] if policy_problem else []
                energy_args, more = energy_policy.idle_arguments(
                    policy, wlopm=which("wlopm"), wlr_randr=which("wlr-randr"),
                    suspend_command=shlex.join(
                        [sys.executable, str(project_root() / "launcher.py"),
                         "de", "power", "--action", "suspend"]),
                    lock_command=lock_command, battery=energy_policy.on_battery(),
                    restore_command=shlex.join([
                        sys.executable,
                        str(project_root() / "ricebowl" / "de" / "display_restore.py"),
                        "--apply", "--delay", "1",
                    ]))
                energy_notices += more
                idle_process = spawn(
                    [idle, "-w",
                     *energy_args,
                     "before-sleep", lock_command, "lock", lock_command],
                    env=env, stdin=subprocess.DEVNULL,
                )
                background.append(idle_process)
                # A detached or immediately failing swayidle process is not
                # a suspend/lock guard. Abort *before* spawning any desktop
                # clients; later failures are monitored by the supervisor.
                if idle_process.poll() is not None:
                    raise SessionError(
                        "Full Wayland session idle/lock watcher exited at startup; "
                        "refusing an unprotected desktop.")

            # Meridian full login: own the AT-SPI registry in Wayland mode
            # before any GTK client can activate an X11-mode one from the
            # shared accessibility bus (it would keep Xwayland alive).
            if not nested:
                from . import session_services, window_chrome as _registry_chrome
                from .recipes import load as _load_registry_recipe
                if _registry_chrome.uses_meridian_theme(
                        _load_registry_recipe(selected or "classic")):
                    registry = session_services.wayland_accessibility_registry(env)
                    if registry is not None:
                        optional_services.append(_OptionalService(
                            session_services.ACCESSIBILITY_REGISTRY, registry, env=env,
                            spawn=spawn, background=background))
                        if spawn is subprocess.Popen:
                            _await_accessibility_registry(env, which)

            swaybg = which("swaybg")
            from . import live_wallpaper, wallpaper_prefs
            from .recipes import load
            shown = load(selected or "classic")
            wallpaper, wallpaper_mode = wallpaper_prefs.for_recipe(shown, env)
            if swaybg and wallpaper.is_file():
                wallpaper_tint.publish(wallpaper, env)
                wallpaper_process = _spawn_optional_process(
                    "wallpaper", live_wallpaper.command(
                        [swaybg, "--image", str(wallpaper), "--mode", wallpaper_mode],
                        wallpaper_prefs.video_for(shown.recipe_id), which, env),
                    env=wallpaper_env(env), spawn=spawn, background=background)
            elif not swaybg:
                # The wallpaper is drawn by swaybg, not by RicePlate. Never leave
                # a bare desktop unexplained.
                print("RiceBowl: no wallpaper: swaybg is not installed "
                      "(install the 'swaybg' package); the desktop stays plain.",
                      file=sys.stderr)
            else:
                print(f"RiceBowl: no wallpaper: image {wallpaper.name} is missing.",
                      file=sys.stderr)

            # Nested previews normally inherit the parent's D-Bus. Never
            # compete for its notification name. A *separate*, explicitly
            # created dbus-run-session (including the headless CI smoke) may
            # run its own Mako host without touching XFCE. Full logins own
            # Mako as before. Appearance preferences are full-login only.
            env.pop("RICEBOWL_DE_MAKO_CONFIG", None)
            mako = which("mako") if not nested or private_bus else None
            if mako:
                mako_config = base / "mako.conf"
                from . import meridian_appearance, ten_settings, window_chrome
                # The login rice's notification style (XP Luna balloons or
                # Meridian banners) is not a user preference, so isolated
                # nested sessions show it too.
                active_recipe = load(selected or "classic")
                luna_balloons = window_chrome.uses_luna_theme(active_recipe)
                meridian_banners = window_chrome.uses_meridian_theme(active_recipe)
                meridian_dark = (
                    meridian_appearance.prefers_dark(active_recipe, env)
                    if meridian_banners
                    else False
                )
                win10_toasts = window_chrome.uses_win10_theme(active_recipe)
                if (env.get("RICEBOWL_DE_NESTED") == "0" or luna_balloons or meridian_banners
                        or win10_toasts):
                    from . import notification_prefs
                    appearance = None
                    if env.get("RICEBOWL_DE_NESTED") == "0":
                        try:
                            appearance = notification_prefs.load_optional()
                        except (OSError, RuntimeError, ValueError) as exc:
                            # A damaged preference file never costs the rice's style.
                            print(f"RiceBowl: ignoring RicePop preferences: {exc}",
                                  file=sys.stderr)
                    try:
                        from . import rice_sounds
                        chime_look = ("luna" if luna_balloons else "meridian" if meridian_banners
                                      else "win10" if win10_toasts else None)
                        chime = (rice_sounds.mako_on_notify(chime_look, which)
                                 if chime_look and env.get("RICEBOWL_DE_NESTED") == "0"
                                 else None)
                        rendered = notification_prefs.render_session(
                            appearance,
                            luna=luna_balloons,
                            meridian=meridian_banners,
                            meridian_dark=meridian_dark,
                            win10_dark=(bool(ten_settings.load_win10_prefs(env).get("dark_mode", True))
                                        if win10_toasts else None),
                            on_notify=chime,
                        )
                        if rendered is not None:
                            _check_runtime_dir(env)
                            private = Path(cleanup.enter_context(tempfile.TemporaryDirectory(
                                prefix="ricebowl-pop-", dir=env["XDG_RUNTIME_DIR"])))
                            mako_config = private / "mako.conf"
                            descriptor = os.open(mako_config, os.O_CREAT | os.O_EXCL |
                                                 os.O_WRONLY | os.O_NOFOLLOW, 0o600)
                            with os.fdopen(descriptor, "w", encoding="utf-8") as config_file:
                                config_file.write(rendered)
                                config_file.flush()
                                os.fsync(config_file.fileno())
                            env["RICEBOWL_DE_MAKO_CONFIG"] = str(mako_config)
                    except (OSError, RuntimeError, ValueError) as exc:
                        print(f"RiceBowl: ignoring RicePop preferences: {exc}",
                              file=sys.stderr)
                        mako_config = base / "mako.conf"
                        env.pop("RICEBOWL_DE_MAKO_CONFIG", None)
                service = _OptionalService(
                    "RicePop notifications", [mako, "--config", str(mako_config)],
                    env=env, spawn=spawn, background=background)
                # Track even a failed first spawn: the supervisor owns one
                # bounded retry while the session is alive. This never
                # touches an inherited XFCE notification bus.
                optional_services.append(service)

            # LX9: the optional, off-by-default Luna startup chime. One
            # unsupervised short-lived player, never waited for.
            if env.get("RICEBOWL_DE_NESTED") == "0":
                from . import rice_sounds, window_chrome as _chrome
                if _chrome.uses_luna_theme(load(selected or "classic")):
                    rice_sounds.play("login", "luna", which=which, wait_audio=True)

            # Orca is optional, opt-in and only supervised inside a full RiceBowl
            # session. Do not start another reader in a nested XFCE preview.
            if env.get("RICEBOWL_DE_SCREEN_READER") == "1" and env.get("RICEBOWL_DE_NESTED") != "1":
                orca = which("orca")
                if orca:
                    service = _OptionalService(
                        "Orca screen reader", [orca], env=env, spawn=spawn,
                        background=background)
                    # Requested accessibility is supervised even if the
                    # initial exec failed; recovery remains strictly opt-in.
                    optional_services.append(service)
                else:
                    print("RiceBowl: Orca screen reader requested but not installed",
                          file=sys.stderr)

            # Nested previews share the parent login's authorization agent;
            # never register a competing polkit listener on the same user bus.
            # Full RiceBowl logins own one unprivileged authentication agent.
            if not nested and env.get("RICEBOWL_DISABLE_POLKIT_AGENT") != "1":
                from . import session_services
                agents = session_services.polkit_agents(which)
                for index, agent in enumerate(agents):
                    service = _OptionalService(
                        "polkit authentication agent", [agent], env=env,
                        spawn=spawn, background=background,
                        fallbacks=tuple([candidate] for candidate in agents[index + 1:]))
                    if service.process is not None:
                        optional_services.append(service)
                        break

            if not nested:
                from . import input_method
                im_daemon = input_method.daemon_to_start(env, which)
                if im_daemon is not None:
                    im_service = _OptionalService(
                        im_daemon[0], im_daemon[1], env=env, spawn=spawn,
                        background=background)
                    if im_service.process is not None:
                        optional_services.append(im_service)

            if not nested:
                # Network / Bluetooth / update companions only when installed,
                # then power-key + lid inhibitor and the UPower battery watcher.
                native_luna = (
                    panel_mode == "native"
                    and env.get("RICEBOWL_DE_LEGACY_APPLETS") != "1"
                )
                services, notices = session_services.plan(
                    which, native_luna=native_luna)
                for label, argv in services:
                    optional_services.append(_OptionalService(
                        label, argv, env=env, spawn=spawn, background=background))
                inhibit, problem = energy_policy.inhibitor_argv(
                    policy, systemd_inhibit=which("systemd-inhibit"))
                if inhibit:
                    _spawn_optional_process("power-key inhibitor", inhibit, env=env,
                                            spawn=spawn, background=background)
                if problem:
                    notices.append(problem)
                same_bus = (
                    spawn is subprocess.Popen
                    and env.get("DBUS_SESSION_BUS_ADDRESS")
                    == os.environ.get("DBUS_SESSION_BUS_ADDRESS")
                )
                if which("gdbus") and which("notify-send"):
                    if same_bus:
                        from . import battery_watch
                        threading.Thread(
                            target=battery_watch.run,
                            kwargs={"which": which},
                            daemon=True,
                        ).start()
                    else:
                        _spawn_optional_process(
                            "low-battery warning",
                            [sys.executable, str(project_root() / "launcher.py"),
                             "de", "battery-watch"],
                            env=env, spawn=spawn, background=background)
                else:
                    notices.append("Low-battery warnings are unavailable: install "
                                   "libglib2.0-bin (gdbus) and libnotify-bin (notify-send).")
                start_drives, drive_notice = session_services.drive_watch(which)
                if start_drives:
                    if same_bus:
                        from . import udisks_watch
                        threading.Thread(
                            target=udisks_watch.run,
                            daemon=True,
                        ).start()
                    else:
                        _spawn_optional_process(
                            "removable-drive watcher",
                            [sys.executable, str(project_root() / "launcher.py"),
                             "de", "drive-watch"],
                            env=env, spawn=spawn, background=background)
                elif drive_notice:
                    notices.append(drive_notice)
                # RiceCooker: one delayed update check when the owner's interval
                # has passed; the child exits after it (no resident updater).
                from . import ricecooker
                if ricecooker.check_due(ricecooker.load_prefs(env), ricecooker.load_state(env)):
                    _spawn_optional_process(
                        "update check",
                        [sys.executable, str(project_root() / "launcher.py"),
                         "de", "ricecooker-login"],
                        env=env, spawn=spawn, background=background)
                if mako and spawn is subprocess.Popen and (busctl := which("busctl")):
                    for _ in range(25):
                        probe = subprocess.run(
                            [busctl, "--user", "get-name-owner",
                             "org.freedesktop.Notifications"],
                            env=env, stdin=subprocess.DEVNULL,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                            check=False,
                        )
                        if probe.returncode == 0:
                            break
                        time.sleep(0.02)
                if env.get("RICEBOWL_DE_AUTOSTART") != "0":
                    _start_xdg_autostart(env, which=which, spawn=spawn,
                                         background=background)
                notices = energy_notices + notices
                for line in notices:
                    print(f"RiceBowl: {line}", file=sys.stderr)
                # stderr always lists the full set; the balloon only for a
                # changed missing-tool set (not at every login).
                balloon_notices = session_services.unseen_notices(notices)
                if balloon_notices and which("notify-send"):
                    _spawn_optional_process(
                        "setup notice",
                        _setup_notice_argv(which("notify-send"), balloon_notices, env),
                        env=env, spawn=spawn,
                        background=background)

            shutting_down = False
            shutdown_signal = signal.SIGTERM

            def terminate(_signal: int, _frame: object) -> None:
                nonlocal shutting_down, shutdown_signal
                shutting_down = True
                shutdown_signal = _signal
                current = live_controller.panel if live_controller is not None else panel
                if current is not None:
                    _stop_process(current)

            native_live_rescue_attempted = False
            idle_guard_failed = False
            compositor_ended = False

            def check_optional_services() -> None:
                if not shutting_down:
                    for service in optional_services:
                        service.check()
                # Reap short-lived autostart children (e.g. xdg-user-dirs-update)
                # so they do not linger as <defunct> zombies for the whole login.
                if background:
                    background[:] = [
                        proc for proc in background if proc.poll() is None
                    ]

            def supervised_wait(process: subprocess.Popen[bytes], mode: str) -> int:
                nonlocal live_controller, native_live_rescue_attempted, idle_guard_failed, compositor_ended
                if env.get("RICEBOWL_DE_LIVE") != "1":
                    result, idle_guard_failed = _wait_with_idle_guard(
                        process, idle_process, check_optional_services,
                        lambda: background)
                    return result
                from .live import LiveError, listen, serve_once
                from .recipes import RecipeError
                try:
                    live_controller = _LiveSwitch(
                        env=env, mode=mode, which=which, spawn=spawn,
                        cleanup=cleanup, initial_panel=process,
                        initial_wallpaper=wallpaper_process, background=background,
                        stopping=lambda: shutting_down,
                        optional_services=optional_services, idle_guard=idle_process)
                    # The Rust helper observes wl_output events, unlike a
                    # wlr-randr timer. It is optional and only needed for
                    # Waybar, because native RicePlate already reflows itself.
                    output_events = None
                    last_output_config = None
                    resume_gap = (_ResumeGap() if env.get("RICEBOWL_DE_NESTED") != "1"
                                  else None)
                    resume_refresh_at: float | None = None
                    watcher_bin = (which("riceplate-native") if mode == "waybar"
                                   and which("wlr-randr") else None)
                    if watcher_bin:
                        watcher = None
                        try:
                            from . import recipes
                            watcher = spawn([watcher_bin, "--watch-outputs"],
                                            env=env, stdin=subprocess.DEVNULL,
                                            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
                            output_events = _OutputEvents(watcher.stdout)
                            background.append(watcher)
                            active = live_controller.active
                            last_output_config = (active, _waybar_recipe_config(
                                recipes.load(active), env, which)[0])
                        except (OSError, AttributeError, TypeError, RecipeError) as error:
                            if watcher is not None:
                                _stop_process(watcher)
                            output_events = None
                            print(f"RiceBowl: automatic output watch unavailable: {error}",
                                  file=sys.stderr)
                    # The optional Rust output watcher may be absent in a
                    # Waybar-only installation. Still record the initial
                    # output-layout signature, otherwise the first resume
                    # would restart an unchanged bar unnecessarily.
                    if mode == "waybar" and last_output_config is None:
                        try:
                            from . import recipes
                            active = live_controller.active
                            last_output_config = (active, _waybar_recipe_config(
                                recipes.load(active), env, which)[0])
                        except (RecipeError, OSError, ValueError, TypeError) as error:
                            print(f"RiceBowl: initial output layout unavailable: {error}",
                                  file=sys.stderr)
                    # A panel that dies because labwc itself ended (nested preview
                    # closing, `labwc --exit`) is a finished session, not a crash:
                    # no SIGTERM is sent then, and a restore/rescue has no
                    # compositor to run on. Only judged if it was reachable now.
                    compositor_seen = _compositor_reachable(env) is True

                    def compositor_gone() -> bool:
                        return compositor_seen and _compositor_reachable(env) is False

                    with listen(env) as listener, \
                            supervisor_wait.SupervisorWait() as wake:
                        if resume_gap is not None:
                            wake.watch_clock()
                        auto_restore_attempted = False
                        rescue_attempted = False
                        while not shutting_down:
                            # If swayidle dies, the next suspend could resume
                            # onto an unlocked screen. End this opt-in session
                            # rather than silently running without protection.
                            if idle_process is not None and idle_process.poll() is not None:
                                idle_guard_failed = True
                                print("RiceBowl: idle/lock watcher exited; stopping "
                                      "unprotected Wayland session", file=sys.stderr)
                                _stop_process(live_controller.panel)
                                return 1
                            # On wake, allow DRM/output discovery to settle before
                            # one bounded Waybar layout recheck. Native RicePlate
                            # handles wl_output itself. No timer or daemon is
                            # started, and normal CPU wakeups do not trigger it.
                            now = time.monotonic()
                            if resume_gap is not None and resume_gap.resumed():
                                resume_refresh_at = now + 1.5
                            if resume_refresh_at is not None and now >= resume_refresh_at:
                                resume_refresh_at = None
                                try:
                                    from . import display_restore
                                    display_restore.apply_at_login(env)
                                except Exception:  # noqa: BLE001 - best-effort wake restore
                                    pass
                                if mode == "waybar" or live_controller.fallback:
                                    try:
                                        last_output_config = _refresh_changed_outputs(
                                            live_controller, last_output_config, env, which)
                                    except (LiveError, RecipeError, OSError) as error:
                                        print("RiceBowl: resume output refresh retained "
                                              f"previous panel: {error}", file=sys.stderr)
                            exit_code = live_controller.panel.poll()
                            if exit_code is None:
                                check_optional_services()
                            if exit_code is not None:
                                if exit_code == 0:
                                    break  # Explicit clean panel exit remains a session exit.
                                # Logout (labwc --exit) drops the panel's Wayland
                                # connection before this supervisor's SIGTERM
                                # arrives. Give that signal a short moment so a
                                # dying compositor is never treated as a crashed
                                # panel: a restore/rescue now would rewrite the
                                # next-login selection and leave a live-switch
                                # journal behind, so the next login would start
                                # the safe classic rice instead of the saved one.
                                for _ in range(_SHUTDOWN_GRACE_TICKS):
                                    if shutting_down or compositor_gone():
                                        break
                                    time.sleep(_SHUTDOWN_GRACE_STEP)
                                if shutting_down or compositor_gone():
                                    compositor_ended = not shutting_down
                                    # No SIGTERM is sent when only the compositor
                                    # ends (nested preview, `labwc --exit`): the
                                    # session is over, not the panel crashed.
                                    break
                                if not auto_restore_attempted and live_controller.previous is not None:
                                    auto_restore_attempted = True
                                    try:
                                        live_controller.handle({
                                            "action": "restore", "recipe": None, "sha256": None,
                                            "expected": live_controller.active,
                                        })
                                        print("RiceBowl: failed live panel automatically restored",
                                              file=sys.stderr)
                                        continue
                                    except LiveError as error:
                                        print(f"RiceBowl: live auto-restore failed: {error}",
                                              file=sys.stderr)
                                if not rescue_attempted:
                                    rescue_attempted = True
                                    if mode == "native":
                                        native_live_rescue_attempted = True
                                    try:
                                        live_controller.rescue_panel()
                                        print("RiceBowl: failed live panel recovered with Waybar",
                                              file=sys.stderr)
                                        continue
                                    except (LiveError, RecipeError, OSError) as error:
                                        print(f"RiceBowl: Waybar live rescue failed: {error}",
                                              file=sys.stderr)
                                break
                            if output_events is not None and output_events.ready(time.monotonic()):
                                try:
                                    last_output_config = _refresh_changed_outputs(
                                        live_controller, last_output_config, env, which)
                                except (LiveError, RecipeError, OSError) as error:
                                    print(f"RiceBowl: automatic output refresh retained old bar: {error}",
                                          file=sys.stderr)
                            if wake.enabled and wake.sync_fd("listener", listener):
                                # Event-driven: sleep until a child exits, a
                                # signal or control request arrives, the output
                                # watcher speaks, the clock is set (resume) or
                                # the next debounce/settle deadline is due. Every
                                # wake re-runs the full pass above, so no check
                                # depends on which source fired.
                                wake.sync_fd("output", output_events.stream
                                             if output_events is not None else None)
                                wake.sync_processes(
                                    [live_controller.panel, idle_process, *background])
                                deadlines = [value for value in (
                                    output_events.deadline if output_events is not None
                                    else None, resume_refresh_at) if value is not None]
                                events = wake.wait(
                                    min(deadlines) - time.monotonic() + 0.001
                                    if deadlines else None,
                                    tick=resume_gap is not None and not wake.clock_watched)
                                if "listener" in events:
                                    serve_once(listener, live_controller.handle, timeout=0)
                            else:
                                serve_once(listener, live_controller.handle)
                        return live_controller.panel.wait()
                except (LiveError, RecipeError, OSError) as error:
                    print(f"RiceBowl live switching unavailable: {error}", file=sys.stderr)
                    result, guard_failed = _wait_with_idle_guard(
                        process, idle_process, check_optional_services,
                        lambda: background)
                    idle_guard_failed = idle_guard_failed or guard_failed
                    return result
                finally:
                    if live_controller is not None:
                        _stop_process(live_controller.panel)
                    live_controller = None

            signal.signal(signal.SIGTERM, terminate)
            signal.signal(signal.SIGINT, terminate)
            # Before any panel exists: output scale must be final when it maps.
            automatic_trial_attempted = _apply_saved_displays(env)

            def start_auto_trial_once():
                nonlocal automatic_trial_attempted
                _login_scale_hint(env, which, spawn)
                from . import first_run
                first_run.show_once(env, which, spawn,
                                    luna=first_run.is_luna(env.get("RICEBOWL_DE_RECIPE")))
                if automatic_trial_attempted:
                    return
                automatic_trial_attempted = True
                dialog = _start_auto_monitor_trial(env, spawn)
                if dialog is not None:
                    background.append(dialog)

            if shutting_down:
                return 128 + shutdown_signal
            if panel_mode == "native":
                native = which("riceplate-native")
                if native:
                    try:
                        panel = spawn(
                            [native, "--recipe", selected or "classic"],
                            env=env, stdin=subprocess.DEVNULL,
                        )
                        if shutting_down:
                            _stop_process(panel)
                            return 128 + shutdown_signal
                        start_auto_trial_once()
                        status = supervised_wait(panel, "native")
                        if (status == 0 or shutting_down or native_live_rescue_attempted
                                or idle_guard_failed or compositor_ended):
                            return status
                        print(f"RicePlate native exited with status {status}; restoring Waybar.",
                              file=sys.stderr)
                    except OSError as exc:
                        if shutting_down:
                            return 1
                        print(f"RicePlate native could not start ({exc}); restoring Waybar.",
                              file=sys.stderr)
                else:
                    print("RicePlate native disappeared from PATH; restoring Waybar.",
                          file=sys.stderr)

            if shutting_down:
                return 128 + shutdown_signal
            # A native panel can fail after a successful live switch. Keep the
            # Waybar rescue on the *current* recipe, not the login-time one.
            current_selected = env.get("RICEBOWL_DE_RECIPE")
            if current_selected != selected:
                from .recipes import load, waybar_config
                current_recipe = load(current_selected or "classic")
                directory = Path(cleanup.enter_context(tempfile.TemporaryDirectory(
                    prefix="ricebowl-plate-rescue-", dir=env["XDG_RUNTIME_DIR"])))
                config, style = directory / "config.jsonc", directory / "style.css"
                generated_config, generated_style = _waybar_recipe_config(current_recipe, env, which)
                config.write_text(generated_config, encoding="utf-8")
                style.write_text(generated_style, encoding="utf-8")
            panel = spawn(
                [waybar, "--config", str(config), "--style", str(style)],
                # Do not inherit the XFCE/X11 GTK display backend on a
                # nested compositor's initial or post-native-failure bar.
                env={**env, "GDK_BACKEND": "wayland"}, stdin=subprocess.DEVNULL,
            )
            if shutting_down:
                _stop_process(panel)
                return 128 + shutdown_signal
            start_auto_trial_once()
            return supervised_wait(panel, "waybar")
        finally:
            if panel is not None:
                _stop_process(panel)
            for process in reversed(background):
                _stop_process(process)
