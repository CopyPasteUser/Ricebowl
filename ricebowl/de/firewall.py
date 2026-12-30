"""The firewall switch: the state of ufw or firewalld, and turning it on or off.

RiceBowl brings no rules of its own. The installed firewall keeps its rules;
only on or off is changed, and polkit asks for the administrator password.
"""
from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path
from typing import NamedTuple

UFW_STATE = Path("/etc/ufw/ufw.conf")
UFW_DEFAULTS = Path("/etc/default/ufw")


class FirewallError(RuntimeError):
    """Reading or switching failed; the message is shown to the owner."""


class State(NamedTuple):
    tool: str | None  # "ufw", "firewalld" or None when neither is installed
    enabled: bool = False
    blocks: bool = True  # unasked connections from outside are refused


def _setting(path: Path, key: str) -> str:
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        raise FirewallError(f"The firewall state cannot be read: {exc.strerror}") from exc
    found = re.findall(rf"^\s*{key}\s*=\s*[\"']?(\w+)", text, re.MULTILINE)
    return found[-1].lower() if found else ""


def _systemctl(*args: str, runner=subprocess.run) -> bool:
    try:
        return runner(["systemctl", *args], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                      stderr=subprocess.DEVNULL, timeout=10, check=False).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def _has(tool: str, which) -> bool:
    # /usr/sbin is not on every user's search path.
    return bool(which(tool) or which(tool, path="/usr/sbin:/sbin"))


def state(*, which=shutil.which, runner=subprocess.run) -> State:
    """What protects this computer now. An active firewalld wins over an idle ufw."""
    ufw = _has("ufw", which)
    if _has("firewall-cmd", which):
        active = _systemctl("is-active", "--quiet", "firewalld", runner=runner)
        if active or not ufw:
            return State("firewalld", active)
    if not ufw:
        return State(None)
    try:
        blocks = _setting(UFW_DEFAULTS, "DEFAULT_INPUT_POLICY") != "accept"
    except FirewallError:
        blocks = True
    return State("ufw", _setting(UFW_STATE, "ENABLED") == "yes", blocks)


def remote_login(*, runner=subprocess.run) -> bool:
    """Is an SSH server running that the firewall could lock out?"""
    return any(_systemctl("is-active", "--quiet", unit, runner=runner)
               for unit in ("ssh.service", "sshd.service", "ssh.socket", "sshd.socket"))


def _privileged(command: list[str], runner) -> None:
    try:
        done = runner(["pkexec", *command], stdin=subprocess.DEVNULL, capture_output=True,
                      text=True, timeout=300, check=False)
    except (OSError, subprocess.SubprocessError) as exc:
        raise FirewallError(str(exc)) from exc
    if done.returncode in (126, 127):
        raise FirewallError("Authorisation was refused or cancelled")
    if done.returncode:
        lines = (done.stderr or done.stdout or "").strip().splitlines()
        raise FirewallError(lines[0][:200] if lines else f"{command[0]} failed")


def switch(enabled: bool, *, which=shutil.which, runner=subprocess.run) -> State:
    """Turn the installed firewall on or off, now and for every start; verified."""
    before = state(which=which, runner=runner)
    if before.tool is None:
        raise FirewallError("No firewall is installed")
    if before.enabled == enabled:
        return before
    if not which("pkexec"):
        raise FirewallError("pkexec (polkit) is missing, so administrator rights cannot be requested.")
    if before.tool == "firewalld":
        _privileged(["systemctl", "enable" if enabled else "disable", "--now", "firewalld"], runner)
    else:
        # Some systems install ufw without its start-up service.
        if enabled and not _systemctl("is-enabled", "--quiet", "ufw", runner=runner):
            _privileged(["systemctl", "enable", "ufw"], runner)
        _privileged(["ufw", "--force", "enable"] if enabled else ["ufw", "disable"], runner)
    after = state(which=which, runner=runner)
    if after.enabled != enabled:
        raise FirewallError("The firewall did not change its state")
    return after
