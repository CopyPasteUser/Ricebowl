"""Automatic best-effort Plymouth boot-splash sync for the active/last-used rice."""
from __future__ import annotations

import os
import pwd
import shutil
import subprocess
from pathlib import Path

PLYMOUTH_LINK = Path("/usr/share/plymouth/themes/default.plymouth")
HELPER_PATH = Path("/usr/bin/ricebowl-plymouth")

_RECIPE_TO_THEME = {
    "meridian": "meridian",
    "classic": "meridian",
    "xp-luna": "xp-luna",
    "xp-luna-columns": "xp-luna",
    "luna": "xp-luna",
    "win10": "win10",
    "cobalt": "win10",
    "phantom": "phantom",
}


def plymouth_theme_for_recipe(recipe_id: str | None) -> str | None:
    """Map a RiceBowl recipe ID to its Plymouth theme short name."""
    if not recipe_id:
        return None
    key = recipe_id.strip().lower()
    if key in _RECIPE_TO_THEME:
        return _RECIPE_TO_THEME[key]
    if "phantom" in key:
        return "phantom"
    if "luna" in key or "xp" in key:
        return "xp-luna"
    if "win10" in key or "cobalt" in key:
        return "win10"
    if "meridian" in key:
        return "meridian"
    return None


def current_plymouth_theme(link: Path = PLYMOUTH_LINK) -> str | None:
    """Return the active RiceBowl Plymouth theme short name if detectable."""
    try:
        target = os.path.realpath(link) if link.exists() or link.is_symlink() else ""
    except OSError:
        target = ""
    if not target:
        return None
    name = Path(target).stem
    if name.startswith("ricebowl-"):
        return name.removeprefix("ricebowl-")
    return name or None


def _login_config(environ=os.environ) -> bool:
    """Only the login configuration owns the boot splash, not a preview or test one."""
    home = Path(pwd.getpwuid(os.getuid()).pw_dir) / ".config"
    config = environ.get("XDG_CONFIG_HOME") or Path(environ.get("HOME") or home.parent) / ".config"
    return os.path.realpath(config) == os.path.realpath(home)


def sync_plymouth_for_recipe(
    recipe_id: str | None,
    *,
    background: bool = True,
    dry_run: bool = False,
) -> bool:
    """Ensure the boot splash matches ``recipe_id``.

    Returns ``True`` if the theme already matches or a sync command was started
    successfully, and ``False`` if Plymouth/helper/sudo is unavailable.
    Never raises so rice switching is never blocked on non-root/no-Plymouth systems.
    """
    theme = plymouth_theme_for_recipe(recipe_id)
    if not theme:
        return False
    if not dry_run and current_plymouth_theme() == theme:
        return True
    if not HELPER_PATH.exists() or not (dry_run or _login_config()):
        return False
    sudo = shutil.which("sudo")
    cmd = ([sudo, "-n"] if (os.geteuid() != 0 and sudo) else []) + [
        str(HELPER_PATH),
        "enable",
        theme,
    ]
    if dry_run:
        cmd.append("--dry-run")
    if os.geteuid() != 0 and not sudo:
        return False
    try:
        if background and not dry_run:
            subprocess.Popen(
                cmd,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
            return True
        res = subprocess.run(cmd, check=False, capture_output=True, text=True)
        return res.returncode == 0
    except OSError:
        return False
