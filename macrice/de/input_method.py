"""Input-method environment for apps in the native session (audit item 11).

GTK, Qt and XWayland clients find an input-method daemon through
``GTK_IM_MODULE``, ``QT_IM_MODULE`` and ``XMODIFIERS``. These variables are
exported to the session only when all of this holds, and never otherwise (a
variable that points at a daemon that does not exist breaks typing in some
toolkits, so "nothing" is the honest default):

* the framework is one of the supported ones, ``fcitx5`` or ``ibus``;
* its daemon executable is installed; and
* the user chose it in Control Panel -> Language and Regional Settings
  (``~/.config/ricebowl/input-method.json``), or already starts it themselves
  through an XDG autostart entry.

When the choice comes from the setting and no autostart entry runs the
daemon, the session starts it (supervised, one bounded retry, like the other
optional companions). A user-chosen "none", or no setting and no autostart
entry, exports nothing. Variables the user already exported win. Nested
previews never set anything. Only fixed names from ``FRAMEWORKS`` ever reach a
variable or an argv; nothing comes from a recipe.

labwc 0.7.1 has no input-method-v2 (0.7.2 does), so native Wayland text-input
clients only reach the daemon through these environment variables and the
daemon's own D-Bus frontend. This is not claimed to work on the physical
laptop until a real fcitx5/ibus engine has been tried there.
"""
from __future__ import annotations

import json
import os
import shutil
import stat
import tempfile
from collections.abc import Callable, Mapping, MutableMapping
from dataclasses import dataclass, field
from pathlib import Path

# framework -> (daemon executable, supervised argv without the executable,
#               value used in GTK_IM_MODULE / QT_IM_MODULE and in XMODIFIERS=@im=)
FRAMEWORKS: dict[str, tuple[str, tuple[str, ...], str]] = {
    "fcitx5": ("fcitx5", (), "fcitx"),
    "ibus": ("ibus-daemon", ("--xim",), "ibus"),
}
CHOICES = ("auto", "none", *FRAMEWORKS)
VARIABLES = ("GTK_IM_MODULE", "QT_IM_MODULE", "XMODIFIERS")
MARKER = "RICEBOWL_DE_INPUT_METHOD"          # framework name, set only with the variables
MARKER_START = "RICEBOWL_DE_INPUT_METHOD_START"  # "1": the session starts the daemon
_MAX_BYTES = 1024


def settings_path(env: Mapping[str, str] | None = None) -> Path:
    env = os.environ if env is None else env
    raw = env.get("XDG_CONFIG_HOME")
    base = Path(raw) if raw and os.path.isabs(raw) else Path.home() / ".config"
    return base / "ricebowl" / "input-method.json"


def load_choice(env: Mapping[str, str] | None = None) -> str:
    """The saved choice; anything missing, oversized or malformed is "auto"."""
    path = settings_path(env)
    try:
        info = os.lstat(path)
        if not stat.S_ISREG(info.st_mode) or info.st_size > _MAX_BYTES:
            return "auto"
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return "auto"
    choice = data.get("choice") if isinstance(data, dict) else None
    return choice if isinstance(choice, str) and choice in CHOICES else "auto"


def save_choice(choice: str, env: Mapping[str, str] | None = None) -> Path:
    if choice not in CHOICES:
        raise ValueError(f"Unsupported input method choice: {choice!r}")
    path = settings_path(env)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=".input-method-", suffix=".tmp",
                                    dir=str(path.parent))
    try:
        os.chmod(tmp_name, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump({"choice": choice}, handle)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_name, path)
    except BaseException:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise
    return path


def installed(which: Callable[[str], str | None] | None = None) -> dict[str, bool]:
    which = which or shutil.which
    return {name: bool(which(spec[0])) for name, spec in FRAMEWORKS.items()}


def autostarted(env: Mapping[str, str],
                which: Callable[[str], str | None] | None = None) -> str | None:
    """The framework a user's XDG autostart entry already starts, if any."""
    which = which or shutil.which
    try:
        from . import autostart
        entries, skipped = autostart.plan(env, which)
    except Exception:  # an unreadable autostart directory must not stop the login
        return None
    wanted = {spec[0]: name for name, spec in FRAMEWORKS.items()}
    for entry in entries:
        words = [os.path.basename(word) for word in entry.argv[:1]]
        if words and words[0] == "env":
            words = [os.path.basename(w) for w in entry.argv[1:]
                     if "=" not in w and not w.startswith("-")][:1]
        if words and words[0] in wanted:
            return wanted[words[0]]
    return None


@dataclass(frozen=True)
class Plan:
    framework: str | None = None
    variables: dict[str, str] = field(default_factory=dict)
    start_daemon: bool = False
    argv: tuple[str, ...] = ()
    notice: str | None = None


def resolve(env: Mapping[str, str],
            which: Callable[[str], str | None] | None = None,
            choice: str | None = None) -> Plan:
    """What the session should export and start; the empty plan means nothing."""
    which = which or shutil.which
    choice = load_choice(env) if choice is None else choice
    if choice == "none":
        return Plan()
    if choice in FRAMEWORKS:
        framework = choice
        exe = which(FRAMEWORKS[framework][0])
        if not exe:
            return Plan(notice=(
                f"The input method {framework} was chosen but is not installed, so "
                "no input-method variables are set. Install it or choose another "
                "input method in the Control Panel."))
        runner = autostarted(env, which)
        start = runner != framework
        argv = (exe, *FRAMEWORKS[framework][1]) if start else ()
    else:  # auto: only what the user already autostarts
        framework = autostarted(env, which)
        if framework is None or not which(FRAMEWORKS[framework][0]):
            return Plan()
        start, argv = False, ()
    value = FRAMEWORKS[framework][2]
    return Plan(framework, {"GTK_IM_MODULE": value, "QT_IM_MODULE": value,
                            "XMODIFIERS": f"@im={value}"}, start, argv)


def apply(env: MutableMapping[str, str],
          which: Callable[[str], str | None] | None = None) -> Plan:
    """Export the variables for this session's children (never the parent's env).

    A variable the user already exported is kept. With none of the three set by
    the plan, any stale marker is removed so the supervisor starts nothing.
    """
    which = which or shutil.which
    for key in (MARKER, MARKER_START):
        env.pop(key, None)
    plan = resolve(env, which)
    if plan.framework is None:
        return plan
    for key, value in plan.variables.items():
        env.setdefault(key, value)
    env[MARKER] = plan.framework
    if plan.start_daemon:
        env[MARKER_START] = "1"
    return plan


def daemon_to_start(env: Mapping[str, str],
                    which: Callable[[str], str | None] | None = None
                    ) -> tuple[str, list[str]] | None:
    """(label, argv) for the supervisor, only if ``apply`` decided on one."""
    which = which or shutil.which
    framework = env.get(MARKER)
    if env.get(MARKER_START) != "1" or framework not in FRAMEWORKS:
        return None
    exe = which(FRAMEWORKS[framework][0])
    if not exe:
        return None
    return f"input method ({framework})", [exe, *FRAMEWORKS[framework][1]]


def snapshot(env: Mapping[str, str] | None = None,
             which: Callable[[str], str | None] | None = None,
             session_env: Mapping[str, str] | None = None) -> dict:
    """Facts for the settings page; nothing is claimed that was not read."""
    which = which or shutil.which
    env = os.environ if env is None else env
    session_env = env if session_env is None else session_env
    plan = resolve(env, which)
    return {
        "choice": load_choice(env),
        "installed": installed(which),
        "autostarted": autostarted(env, which),
        "active": session_env.get(MARKER),
        "variables": {key: session_env.get(key, "") for key in VARIABLES},
        "next_login": plan.framework,
        "notice": plan.notice,
    }
