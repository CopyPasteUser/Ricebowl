"""Handover and short-lived transaction helpers for the Rust session supervisor."""
from __future__ import annotations

import json
import os
import re
import shlex
import shutil
import stat
import subprocess
import sys
import tempfile
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .recipes import PanelRecipe

SUPERVISOR_ENV = "RICEBOWL_DE_SUPERVISOR"
_MAX_TX_BYTES = 131_072
_RECIPE_RE = re.compile(r"[a-z][a-z0-9-]{1,31}")
_SHA_RE = re.compile(r"[a-f0-9]{64}")


def check_binary(which: Callable[[str], str | None] = shutil.which) -> str | None:
    binary = which("riceplate-native")
    if not binary:
        return None
    try:
        done = subprocess.run(
            [binary, "--supervise-session", "--check"],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=2,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return binary if done.returncode == 0 else None


def should_use_rust(
    env: Mapping[str, str],
    *,
    panel_mode: str,
    recipe: object,
    which: Callable[[str], str | None] = shutil.which,
    spawn: Callable[..., object] = subprocess.Popen,
) -> str | None:
    if panel_mode != "native" or spawn is not subprocess.Popen:
        return None
    choice = env.get(SUPERVISOR_ENV, "").strip().lower()
    if choice == "python":
        return None
    _ = recipe
    return check_binary(which)


def _write_private_json(directory: Path, prefix: str, payload: dict[str, Any]) -> Path:
    fd, tmp = tempfile.mkstemp(prefix=prefix, suffix=".json", dir=directory)
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, separators=(",", ":"))
            handle.flush()
        return Path(tmp)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def handover(binary: str, plan: dict[str, Any], env: Mapping[str, str]) -> None:
    runtime = Path(env["XDG_RUNTIME_DIR"])
    plan_path = _write_private_json(runtime, "ricebowl-supervisor-plan-", plan)
    try:
        os.execvpe(binary, [binary, "--supervise-session", str(plan_path)], dict(env))
    except OSError as exc:
        plan_path.unlink(missing_ok=True)
        print(
            f"RiceBowl: Rust supervisor exec failed ({exc}); falling back to Python.",
            file=sys.stderr,
        )


def _checked_tx_path(raw: str, env: Mapping[str, str]) -> Path:
    runtime = Path(env.get("XDG_RUNTIME_DIR", ""))
    path = Path(raw)
    if not runtime.is_absolute() or not path.is_absolute() or path.parent != runtime:
        raise ValueError("Invalid transaction path")
    info = path.lstat()
    if (
        path.is_symlink()
        or not stat.S_ISREG(info.st_mode)
        or info.st_uid != os.geteuid()
        or info.st_mode & 0o077
        or info.st_size > _MAX_TX_BYTES
    ):
        raise ValueError("Unsafe transaction file")
    return path


def _ok(payload: dict[str, Any]) -> int:
    print(json.dumps({"ok": True, **payload}, separators=(",", ":")))
    return 0


def _err(code: str, message: str) -> int:
    print(json.dumps({"ok": False, "code": code, "message": message}, separators=(",", ":")))
    return 1


def wallpaper_command(
    which: Callable[[str], str | None],
    image_path: Path,
    mode: str,
    env: Mapping[str, str] | None = None,
    video: Path | None = None,
) -> list[str] | None:
    from . import live_wallpaper
    backend = (env or os.environ).get("RICEBOWL_WALLPAPER_BACKEND", "").strip().lower()
    if backend != "swaybg":
        native = which("riceplate-native")
        if native:
            return live_wallpaper.command(
                [native, "--wallpaper", "--image", str(image_path), "--mode", mode], video, which, env)
    swaybg = which("swaybg")
    if swaybg:
        return [swaybg, "--image", str(image_path), "--mode", mode]
    return None


def _idle_guard_spec(which: Callable[[str], str | None], env: Mapping[str, str]) -> tuple[dict[str, Any] | None, list[str]]:
    """Build the swayidle CommandSpec and energy notices for the current policy."""
    from . import energy_policy, session

    idle = which("swayidle")
    locker = which("swaylock")
    if not idle or not locker:
        return None, []
    lock_cmd = f"{sys.executable} {session.project_root() / 'launcher.py'} de lock"
    policy, policy_problem = energy_policy.load()
    energy_notices = [policy_problem] if policy_problem else []
    energy_args, more = energy_policy.idle_arguments(
        policy,
        wlopm=which("wlopm"),
        wlr_randr=which("wlr-randr"),
        suspend_command=f"{sys.executable} {session.project_root() / 'launcher.py'} de power --action suspend",
        lock_command=lock_cmd,
        battery=energy_policy.on_battery(),
        restore_command=shlex.join([
            sys.executable,
            str(session.project_root() / "ricebowl" / "de" / "display_restore.py"),
            "--apply", "--delay", "1",
        ]),
    )
    energy_notices += more
    spec = {
        "argv": [idle, "-w", *energy_args, "before-sleep", lock_cmd, "lock", lock_cmd],
        "env": {},
    }
    return spec, energy_notices


def _reload_energy(env: Mapping[str, str]) -> int:
    spec, notices = _idle_guard_spec(shutil.which, env)
    if spec is None:
        return _err("component_unavailable", "swayidle or swaylock is not installed")
    return _ok({"idle_guard": spec, "notices": notices})


def _reload_wallpaper(active: str, env: Mapping[str, str]) -> int:
    from . import recipes, session, wallpaper_prefs, wallpaper_tint
    recipe = recipes.load(active or "classic")
    chosen_wp, wp_mode = wallpaper_prefs.for_recipe(recipe, env)
    if not chosen_wp.is_file():
        return _err("component_unavailable", "Selected wallpaper image is missing")
    argv = wallpaper_command(shutil.which, chosen_wp, wp_mode, env,
                             wallpaper_prefs.video_for(recipe.recipe_id))
    if not argv:
        return _err("component_unavailable", "Wallpaper component (swaybg) is unavailable")
    wallpaper_tint.publish(chosen_wp, env)
    return _ok({
        "command": {
            "argv": argv,
            "env": session.wallpaper_env(env),
        }
    })


def _live_prepare(req: dict[str, Any], env: Mapping[str, str]) -> int:
    from . import (
        live_recovery, luna_appearance, luna_hotkeys, meridian_appearance, phantom_appearance,
        rice_cursors, recipes, riceprofile, session, staging, wallpaper_prefs, window_chrome,
    )
    action = req.get("action")
    token = req.get("recipe")
    digest = req.get("sha256")
    expected = req.get("expected")
    active = req.get("active")
    active_digest = req.get("active_digest")
    previous = req.get("previous")
    expected_selection = req.get("expected_selection")
    implicit_selection = req.get("implicit_selection", "classic")
    fallback = bool(req.get("fallback", False))
    nested = bool(req.get("nested", False))

    if expected is not None and expected != active:
        return _err("selection_conflict", "Active rice changed; review again")
    if action == "restore":
        if token is not None or digest is not None or not previous:
            return _err("rollback_unavailable", "There is no previous live rice")
        token, digest = previous[0], previous[1]
    elif (
        action != "apply"
        or not isinstance(token, str)
        or not _RECIPE_RE.fullmatch(token)
        or not isinstance(digest, str)
        or not _SHA_RE.fullmatch(digest)
    ):
        return _err("invalid_live_request", "Apply requires a reviewed ID and SHA-256")

    try:
        recipe = recipes.load(token)
        if staging._hash(token) != digest:
            return _err("recipe_changed", "Recipe changed since review")
        if token == active:
            return _ok({"changed": False})
        wallpaper_prefs.adopt(active or "classic")
        wp_path, wp_mode = wallpaper_prefs.for_recipe(recipe, env)
        wp_argv = (wallpaper_command(shutil.which, wp_path, wp_mode, env,
                                     wallpaper_prefs.video_for(recipe.recipe_id))
                   if wp_path.is_file() else None)
        if not wp_argv:
            return _err("component_unavailable", "Wallpaper component is unavailable")

        cfg_dir = Path(env["RICEBOWL_DE_SESSION_CONFIG"])
        menu_path = cfg_dir / "menu.xml"
        chrome_path = cfg_dir / "themerc-override"
        rc_path = cfg_dir / "rc.xml"
        base_rc_path = cfg_dir / ".ricebowl-base-rc.xml"
        base_rc = (
            base_rc_path.read_text(encoding="utf-8")
            if base_rc_path.is_file() and not base_rc_path.is_symlink()
            else (
                window_chrome.without_luna_rc(
                    luna_hotkeys.without_shortcuts(rc_path.read_text(encoding="utf-8"))
                )
                if rc_path.is_file()
                else None
            )
        )
        new_menu = (
            recipes.labwc_menu(recipe, nested=nested)
            if recipe.menu is not None
            else (session.resources() / "labwc/menu.xml").read_text(encoding="utf-8")
        )
        old_menu = menu_path.read_text(encoding="utf-8")
        meridian_dark = meridian_appearance.prefers_dark(recipe, env)
        new_chrome = window_chrome.labwc_chrome(recipe, **window_chrome.chrome_options(recipe, env))
        old_chrome = chrome_path.read_text(encoding="utf-8") if chrome_path.exists() else None
        old_rc = rc_path.read_text(encoding="utf-8") if base_rc is not None else None
        new_rc = (
            luna_hotkeys.render(
                window_chrome.labwc_rc(base_rc, recipe, dark=meridian_dark),
                not fallback and not nested and recipe.has_feature("hotkeys.luna"),
                power_button=session._power_button(),
            )
            if base_rc is not None
            else None
        )
        if window_chrome.uses_luna_theme(recipe) and not window_chrome.private_theme_installed(cfg_dir):
            session._install_luna_theme(cfg_dir)
        if window_chrome.uses_meridian_theme(recipe) and not window_chrome.private_meridian_theme_installed(
            cfg_dir, dark=meridian_dark
        ):
            session._install_meridian_themes(cfg_dir)
        if window_chrome.uses_win10_theme(recipe):
            from . import ten_chrome
            ten_chrome.install_or_warn(cfg_dir)
        if window_chrome.uses_phantom_theme(recipe) and not window_chrome.private_phantom_theme_installed(cfg_dir):
            session._install_phantom_theme(cfg_dir)

        profile = (
            riceprofile.ProfileSession.from_environment(env)
            if any(k.env_key in env for k in riceprofile.CLIENTS)
            else None
        )
        if profile:
            profile.preflight(recipe)
        selection_before = recipes._selection_snapshot() if not nested else None
        if not nested and recipes.current_selection()[0] != expected_selection:
            return _err("selection_conflict", "Next-login selection changed")

        native = not fallback
        if native:
            binary = shutil.which("riceplate-native")
            if not binary:
                return _err("component_unavailable", "Native RicePlate is unavailable")
            panel_argv = [binary, "--recipe", recipes.native_token(token)]
            panel_dir = None
        else:
            binary = shutil.which("waybar")
            if not binary:
                return _err("component_unavailable", "Waybar fallback is unavailable")
            panel_dir = tempfile.mkdtemp(prefix="ricebowl-live-plate-", dir=env["XDG_RUNTIME_DIR"])
            cfg_txt, css_txt = session._waybar_recipe_config(recipe, env, shutil.which)
            (Path(panel_dir) / "config.jsonc").write_text(cfg_txt, encoding="utf-8")
            (Path(panel_dir) / "style.css").write_text(css_txt, encoding="utf-8")
            panel_argv = [binary, "--config", f"{panel_dir}/config.jsonc", "--style", f"{panel_dir}/style.css"]

        spawn_env = luna_appearance.environment(
            {**env, "RICEBOWL_DE_RECIPE": recipes.native_token(token)},
            luna_appearance.prepare(cfg_dir, recipe, env, which=shutil.which),
        )
        spawn_env = meridian_appearance.environment(
            spawn_env,
            meridian_appearance.prepare(cfg_dir, recipe, spawn_env, which=shutil.which),
        )
        spawn_env = phantom_appearance.environment(
            spawn_env,
            phantom_appearance.prepare(cfg_dir, recipe, spawn_env, which=shutil.which),
        )
        if not native:
            spawn_env["GDK_BACKEND"] = "wayland"
        spawn_env.pop("RICEBOWL_DE_READY_FD", None)

        pending_recovery = (
            live_recovery.begin(token, digest, selection_before) if not nested else None
        )
        tx_path = _write_private_json(
            Path(env["XDG_RUNTIME_DIR"]),
            "ricebowl-live-tx-",
            {
                "token": token,
                "digest": digest,
                "nested": nested,
                "expected_selection": expected_selection,
                "implicit_selection": implicit_selection,
                "selection_before": selection_before,
                "wallpaper_path": str(wp_path),
                "new_menu": new_menu,
                "old_menu": old_menu,
                "new_chrome": new_chrome,
                "old_chrome": old_chrome,
                "new_rc": new_rc,
                "old_rc": old_rc,
                "cursor": {key: spawn_env[key] for key in ("XCURSOR_THEME", "XCURSOR_PATH")
                           if key in spawn_env and rice_cursors.look_of(spawn_env)},
                "pending_recovery": pending_recovery,
            },
        )
        return _ok({
            "changed": True,
            "native": native,
            "tx_path": str(tx_path),
            "wallpaper": {
                "argv": wp_argv,
                "env": session.wallpaper_env(env),
            },
            "panel": {"argv": panel_argv, "env": spawn_env},
        })
    except riceprofile.ProfileError as exc:
        return _err("profile_unavailable", str(exc))
    except (recipes.RecipeError, OSError, ValueError) as exc:
        return _err("invalid_recipe", f"Recipe is invalid or an asset is unavailable: {exc}")


def _switch_cursor(cfg_dir: Path, cursor: Mapping[str, str]) -> None:
    """Give labwc the pointer of the new rice on the coming reconfigure."""
    from . import rice_cursors
    try:
        rice_cursors.write_environment(cfg_dir, cursor)
    except OSError as exc:
        print(f"RiceBowl: pointer not switched: {exc}", file=sys.stderr)


def _reconfigure(env: Mapping[str, str]) -> None:
    binary = shutil.which("labwc")
    if not binary:
        raise RuntimeError("labwc reconfiguration is unavailable")
    subprocess.run(
        [binary, "--reconfigure"],
        env=dict(env),
        check=True,
        timeout=4,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def _restyle_notifications(recipe: PanelRecipe, env: Mapping[str, str]) -> None:
    """Show the banners of ``recipe`` from now on; a failure never blocks the switch."""
    from . import notification_prefs, session
    target = env.get("RICEBOWL_DE_MAKO_CONFIG")
    makoctl = shutil.which("makoctl")
    if not target or not makoctl:
        return
    try:
        path = Path(target)
        info = path.lstat()
        if path.name != "mako.conf" or not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid():
            return
        session._atomic_labwc_text(path, notification_prefs.for_recipe(recipe, env, shutil.which))
        subprocess.run([makoctl, "reload"], env=dict(env), check=False, timeout=3,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as exc:
        print(f"RiceBowl: notification style not switched: {exc}", file=sys.stderr)


def _live_commit(tx_file: str, env: Mapping[str, str]) -> int:
    from . import live_recovery, recipes, riceprofile, session, wallpaper_tint
    tx_path = _checked_tx_path(tx_file, env)
    tx = json.loads(tx_path.read_text(encoding="utf-8"))
    cfg_dir = Path(env["RICEBOWL_DE_SESSION_CONFIG"])
    try:
        wallpaper_tint.publish(Path(tx["wallpaper_path"]), env)
        session._atomic_labwc_text(cfg_dir / "menu.xml", tx["new_menu"])
        chrome_path = cfg_dir / "themerc-override"
        if tx["new_chrome"] is not None:
            session._atomic_labwc_text(chrome_path, tx["new_chrome"])
        else:
            chrome_path.unlink(missing_ok=True)
        if tx["new_rc"] is not None and tx["new_rc"] != tx["old_rc"]:
            session._atomic_labwc_text(cfg_dir / "rc.xml", tx["new_rc"])
        if not tx["nested"]:
            _switch_cursor(cfg_dir, tx.get("cursor") or {})
        _reconfigure(env)
        _restyle_notifications(recipes.load(tx["token"]), env)
        dbus_upd = shutil.which("dbus-update-activation-environment")
        if dbus_upd and not tx["nested"]:
            subprocess.run(
                [dbus_upd, f"RICEBOWL_DE_RECIPE={recipes.native_token(tx['token'])}"],
                env=dict(env),
                check=False,
                timeout=2,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        apps = {"taskotto": "not_managed", "ricefield": "not_managed"}
        if any(k.env_key in env for k in riceprofile.CLIENTS):
            profile = riceprofile.ProfileSession.from_environment(env)
            recipe = recipes.load(tx["token"])
            profile.commit(profile.preflight(recipe))
            apps = profile.status()
        if not tx["nested"]:
            from . import active_theme
            active_theme.sync_best_effort(recipes.load(tx["token"]), env)
            sel_before = tx["selection_before"]
            recipes.change_selection(
                tx["token"],
                expected_active=(
                    tx["implicit_selection"] if sel_before is None else tx["expected_selection"]
                ),
                expected_semantic_sha256=tx["digest"],
                expected_selection_state=sel_before,
                implicit_active=tx["implicit_selection"],
            )
        if tx.get("pending_recovery") is not None:
            live_recovery.finish(tx["pending_recovery"])
        return _ok({
            "active": tx["token"],
            "active_digest": tx["digest"],
            "applications": apps,
        })
    except Exception as exc:  # noqa: BLE001
        try:
            session._atomic_labwc_text(cfg_dir / "menu.xml", tx["old_menu"])
            chrome_path = cfg_dir / "themerc-override"
            if tx["old_chrome"] is not None:
                session._atomic_labwc_text(chrome_path, tx["old_chrome"])
            else:
                chrome_path.unlink(missing_ok=True)
            if tx["old_rc"] is not None:
                session._atomic_labwc_text(cfg_dir / "rc.xml", tx["old_rc"])
            _reconfigure(env)
            if not tx["nested"]:
                recipes._restore_failed_live_selection(
                    tx["token"], tx["digest"], tx["selection_before"], tx["implicit_selection"]
                )
            if tx.get("pending_recovery") is not None:
                live_recovery.finish(tx["pending_recovery"])
        except Exception:  # noqa: BLE001
            pass
        tx_path.unlink(missing_ok=True)
        return _err("component_failed", str(exc))


def _live_rollback(tx_file: str, env: Mapping[str, str]) -> int:
    from . import live_recovery, recipes, session
    tx_path = _checked_tx_path(tx_file, env)
    tx = json.loads(tx_path.read_text(encoding="utf-8"))
    cfg_dir = Path(env["RICEBOWL_DE_SESSION_CONFIG"])
    try:
        session._atomic_labwc_text(cfg_dir / "menu.xml", tx["old_menu"])
        chrome_path = cfg_dir / "themerc-override"
        if tx["old_chrome"] is not None:
            session._atomic_labwc_text(chrome_path, tx["old_chrome"])
        else:
            chrome_path.unlink(missing_ok=True)
        if tx["old_rc"] is not None:
            session._atomic_labwc_text(cfg_dir / "rc.xml", tx["old_rc"])
        _reconfigure(env)
        if not tx["nested"]:
            recipes._restore_failed_live_selection(
                tx["token"], tx["digest"], tx["selection_before"], tx["implicit_selection"]
            )
        if tx.get("pending_recovery") is not None:
            live_recovery.finish(tx["pending_recovery"])
        return _ok({})
    except Exception as exc:  # noqa: BLE001
        return _err("rollback_failed", str(exc))
    finally:
        tx_path.unlink(missing_ok=True)


def _live_abort(tx_file: str, env: Mapping[str, str]) -> int:
    from . import live_recovery
    try:
        tx_path = _checked_tx_path(tx_file, env)
        tx = json.loads(tx_path.read_text(encoding="utf-8"))
        if tx.get("pending_recovery") is not None:
            live_recovery.finish(tx["pending_recovery"])
        tx_path.unlink(missing_ok=True)
    except Exception:  # noqa: BLE001
        pass
    return _ok({})


def _rescue_prepare(active: str, reset_hotkeys: bool, env: Mapping[str, str]) -> int:
    from . import (
        luna_appearance, luna_hotkeys, meridian_appearance, phantom_appearance,
        recipes, session, window_chrome,
    )
    waybar = shutil.which("waybar")
    if not waybar:
        return _err("component_unavailable", "Waybar fallback is unavailable")
    recipe = recipes.load(active)
    directory = tempfile.mkdtemp(prefix="ricebowl-rescue-plate-", dir=env["XDG_RUNTIME_DIR"])
    cfg_txt, css_txt = session._waybar_recipe_config(recipe, env, shutil.which)
    (Path(directory) / "config.jsonc").write_text(cfg_txt, encoding="utf-8")
    (Path(directory) / "style.css").write_text(css_txt, encoding="utf-8")
    cfg_dir = Path(env["RICEBOWL_DE_SESSION_CONFIG"])
    if reset_hotkeys:
        base_rc_path = cfg_dir / ".ricebowl-base-rc.xml"
        rc_path = cfg_dir / "rc.xml"
        if base_rc_path.is_file() and not base_rc_path.is_symlink():
            base_rc = base_rc_path.read_text(encoding="utf-8")
            rescue_rc = luna_hotkeys.render(window_chrome.labwc_rc(base_rc, recipe), False)
            if rc_path.is_file() and rc_path.read_text(encoding="utf-8") != rescue_rc:
                session._atomic_labwc_text(rc_path, rescue_rc)
                try:
                    _reconfigure(env)
                except Exception:  # noqa: BLE001
                    pass
    spawn_env = luna_appearance.environment(
        {**env, "RICEBOWL_DE_RECIPE": recipes.native_token(active)},
        luna_appearance.prepare(cfg_dir, recipe, env, which=shutil.which),
    )
    spawn_env = meridian_appearance.environment(
        spawn_env,
        meridian_appearance.prepare(cfg_dir, recipe, spawn_env, which=shutil.which),
    )
    spawn_env = phantom_appearance.environment(
        spawn_env,
        phantom_appearance.prepare(cfg_dir, recipe, spawn_env, which=shutil.which),
    )
    spawn_env["GDK_BACKEND"] = "wayland"
    return _ok({
        "cleanup_dir": directory,
        "command": {
            "argv": [waybar, "--config", f"{directory}/config.jsonc", "--style", f"{directory}/style.css"],
            "env": spawn_env,
        },
    })


def plan_and_handover(
    binary: str,
    *,
    env: dict[str, str],
    selected: str | None,
    recipe: object,
    nested: bool,
    private_bus: bool,
    which: Callable[[str], str | None],
    base: Path,
    plate_config_dir: Path | None,
) -> None:
    """Assemble the complete SupervisorPlan before spawning any child and exec Rust."""
    from . import (
        autostart, energy_policy, helpers, input_method, live,
        notification_prefs, recipes, riceprofile,
        session, session_services, session_text, staging,
        wallpaper_prefs, wallpaper_tint, window_chrome,
    )

    cleanup_paths: list[dict[str, Any]] = []
    if env.get("RICEBOWL_DE_SESSION_CONFIG"):
        cleanup_paths.append({
            "path": env["RICEBOWL_DE_SESSION_CONFIG"],
            "require_managed_marker": True,
        })
    if plate_config_dir is not None:
        cleanup_paths.append({"path": str(plate_config_dir), "require_managed_marker": False})

    idle_spec = None
    energy_notices: list[str] = []
    if not nested:
        idle_spec, energy_notices = _idle_guard_spec(which, env)
        if idle_spec is None:
            return

    acc_spec = None
    if not nested and window_chrome.uses_meridian_theme(recipe):
        reg = session_services.wayland_accessibility_registry(env)
        if reg is not None:
            acc_spec = {"argv": reg, "busctl": which("busctl")}

    if not nested:
        wallpaper_prefs.adopt(recipe.recipe_id)
    wp, wp_mode = wallpaper_prefs.for_recipe(recipe, env)
    from . import rice_sounds
    if recipe.recipe_id and rice_sounds.look_from_token(recipe.recipe_id) is not None:
        rice_sounds.play("login", recipe.recipe_id, wait_audio=True)
    wp_spec = None
    wp_argv = (wallpaper_command(which, wp, wp_mode, env, wallpaper_prefs.video_for(recipe.recipe_id))
               if wp.is_file() else None)
    if wp_argv:
        wallpaper_tint.publish(wp, env)
        wp_spec = {"argv": wp_argv, "env": session.wallpaper_env(env)}

    env.pop("RICEBOWL_DE_MAKO_CONFIG", None)
    mako = which("mako") if not nested or private_bus else None
    opt_specs: list[dict[str, Any]] = []
    if mako:
        mako_config = base / "mako.conf"
        if env.get("RICEBOWL_DE_NESTED") == "0" or any(uses(recipe) for uses in (
                window_chrome.uses_luna_theme, window_chrome.uses_meridian_theme,
                window_chrome.uses_win10_theme)):
            try:
                # Always a private file: a live switch restyles it in place.
                rendered = notification_prefs.for_recipe(recipe, env, which)
                if rendered:
                    session._check_runtime_dir(env)
                    pop_dir = Path(tempfile.mkdtemp(prefix="ricebowl-pop-", dir=env["XDG_RUNTIME_DIR"]))
                    cleanup_paths.append({"path": str(pop_dir), "require_managed_marker": False})
                    mako_config = pop_dir / "mako.conf"
                    fd = os.open(mako_config, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o600)
                    with os.fdopen(fd, "w", encoding="utf-8") as f:
                        f.write(rendered)
                    env["RICEBOWL_DE_MAKO_CONFIG"] = str(mako_config)
            except (OSError, RuntimeError, ValueError):
                mako_config = base / "mako.conf"
                env.pop("RICEBOWL_DE_MAKO_CONFIG", None)
        opt_specs.append({
            "name": "RicePop notifications",
            "argv": [mako, "--config", str(mako_config)],
            "fallbacks": [],
            "role": "notifications",
            "await_bus_name": "org.freedesktop.Notifications",
            "busctl": which("busctl"),
        })

    if env.get("RICEBOWL_DE_SCREEN_READER") == "1" and not nested and which("orca"):
        opt_specs.append({"name": "Orca screen reader", "argv": [which("orca")], "fallbacks": [], "role": "screen_reader"})

    one_shots: list[dict[str, Any]] = []
    b_watch = None
    u_watch = None
    if not nested:
        # The switch is about the password prompt only: everything below it
        # (warnings, power key, drives, autostart) belongs to every login.
        agents = ([] if env.get("RICEBOWL_DISABLE_POLKIT_AGENT") == "1"
                  else session_services.polkit_agents(which))
        if agents:
            opt_specs.append({
                "name": "polkit authentication agent",
                "argv": [agents[0]],
                "fallbacks": [[a] for a in agents[1:]],
                "role": "authorization",
            })
        im_d = input_method.daemon_to_start(env, which)
        if im_d is not None:
            opt_specs.append({"name": im_d[0], "argv": im_d[1], "fallbacks": []})
        svcs, notices = session_services.plan(which, native_luna=(env.get("RICEBOWL_DE_LEGACY_APPLETS") != "1"))
        for lbl, argv in svcs:
            opt_specs.append({"name": lbl, "argv": argv, "fallbacks": []})
        policy, _problem = energy_policy.load()  # reported by the idle guard above
        inhibit_argv, prob = energy_policy.inhibitor_argv(policy, systemd_inhibit=which("systemd-inhibit"))
        if inhibit_argv:
            one_shots.append({"argv": inhibit_argv, "env": {}})
        if prob:
            notices.append(prob)
        if which("gdbus") and which("notify-send"):
            b_watch = {"gdbus": which("gdbus"), "notify_send": which("notify-send")}
        else:
            notices.append("Low-battery warnings are unavailable: install libglib2.0-bin (gdbus) and libnotify-bin (notify-send).")
        start_drives, drive_notice = session_services.drive_watch(which)
        if start_drives:
            try:
                opener = helpers.open_target("", which=which)[:-1]
            except Exception:
                opener = ["gio", "open"]
            u_watch = {
                "gdbus": which("gdbus"),
                "busctl": which("busctl"),
                "notify_send": which("notify-send"),
                "opener_argv": opener,
                "runtime_dir": env["XDG_RUNTIME_DIR"],
            }
        elif drive_notice:
            notices.append(drive_notice)
        if env.get("RICEBOWL_DE_AUTOSTART") != "0":
            try:
                entries, _ = autostart.plan(env, which)
                for entry in entries:
                    one_shots.append({"argv": list(entry.argv), "env": {}, "cwd": entry.cwd})
            except Exception:
                pass
        all_notices = energy_notices + notices
        for line in all_notices:
            print(f"RiceBowl: {line}", file=sys.stderr)
        balloon_notices = session_services.unseen_notices(all_notices)
        if balloon_notices and which("notify-send"):
            one_shots.append({"argv": session._setup_notice_argv(which("notify-send"), balloon_notices, env), "env": {}})

    session._apply_saved_displays(env)
    live_plan = None
    if env.get("RICEBOWL_DE_LIVE") == "1":
        active = recipe.recipe_id
        digest = staging._hash(active)
        prev = None
        try:
            exp_sel, prev_id = recipes.current_selection()
        except recipes.RecipeError:
            exp_sel, prev_id = active, None
        implicit_sel = "classic"
        if not nested and active != "classic":
            try:
                if recipes.selected_recipe() is None:
                    implicit_sel = active
            except recipes.RecipeError:
                pass
        if exp_sel == active and prev_id:
            try:
                st = recipes._read_selection(recipes._private_recipe_dir(create=False))
                pinned = st.get("previous_sha256") if st and st["schema_version"] == 2 else None
                actual = staging._hash(prev_id)
                if pinned == actual or (pinned is None and prev_id in recipes.BUILTINS):
                    prev = [prev_id, actual]
            except recipes.RecipeError:
                pass
        apps = (
            riceprofile.ProfileSession.from_environment(env).status()
            if any(k.env_key in env for k in riceprofile.CLIENTS)
            else {"taskotto": "not_managed", "ricefield": "not_managed"}
        )
        live_plan = {
            "socket_path": str(live.socket_path(env)),
            "active": active,
            "active_digest": digest,
            "previous": prev,
            "expected_selection": exp_sel,
            "implicit_selection": implicit_sel,
            "nested": nested,
            "private_bus": private_bus,
            "python_cli": [sys.executable, str(session.project_root() / "launcher.py")],
            "wayland_socket": str(Path(env["XDG_RUNTIME_DIR"]) / env["WAYLAND_DISPLAY"]),
            "panel_mode": "native",
            "applications": apps,
        }

    plan = {
        "version": 1,
        "runtime_dir": env["XDG_RUNTIME_DIR"],
        "idle_guard": idle_spec,
        "accessibility_registry": acc_spec,
        "wallpaper": wp_spec,
        "optional_services": opt_specs,
        "one_shot_children": one_shots,
        "battery_watch": b_watch,
        "udisks_watch": u_watch,
        "panel": {"argv": [binary, "--recipe", selected or "classic"], "env": {}},
        "cleanup_paths": cleanup_paths,
        "live": live_plan,
    }
    handover(binary, plan, env)


def helper_main(
    *,
    op: str | None,
    active: str | None = None,
    tx: str | None = None,
    reset_hotkeys: bool = False,
    env: Mapping[str, str] | None = None,
) -> int:
    env = os.environ if env is None else env
    if not op:
        return _err("invalid_live_request", "Missing supervisor-helper subcommand")
    if op == "reload-wallpaper":
        return _reload_wallpaper(active or "classic", env)
    if op == "reload-energy":
        return _reload_energy(env)
    if op == "live-prepare":
        req = json.loads(sys.stdin.read() or "{}")
        return _live_prepare(req, env)
    if op == "live-commit" and tx:
        return _live_commit(tx, env)
    if op == "live-rollback" and tx:
        return _live_rollback(tx, env)
    if op == "live-abort" and tx:
        return _live_abort(tx, env)
    if op == "rescue-prepare":
        return _rescue_prepare(active or "classic", reset_hotkeys, env)
    return _err("invalid_live_request", f"Unsupported supervisor-helper subcommand: {op}")
