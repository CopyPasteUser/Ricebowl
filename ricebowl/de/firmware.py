"""Firmware updates (BIOS, docks, SSDs, …) through fwupd.

They never join "Install all updates": firmware runs before any operating
system, a power cut can leave a device unusable, and there is no way back.
Every device is started by hand. fwupd downloads the file from its makers'
service (LVFS), checks the signature and asks for the password through polkit.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
from typing import NamedTuple

_ID = re.compile(r"[0-9a-f]{40}")
# fwupd's name of a problem -> what the owner can do about it
PROBLEMS = {
    "require-ac-power": "Connect the charger first.",
    "system-power-too-low": "Charge the battery first.",
    "power-too-low": "Charge the device first.",
    "lid-is-closed": "Open the lid first.",
    "display-required": "Connect a screen first.",
    "unreachable": "The device cannot be reached. Connect it or switch it on.",
    "update-pending": "Already prepared. Restart the computer to finish.",
    "update-in-progress": "An update is already running.",
}


class FirmwareError(RuntimeError):
    """Checking or installing failed; the message is shown to the owner."""


class Firmware(NamedTuple):
    device: str
    name: str
    version: str
    latest: str
    summary: str
    security: bool
    problem: str  # why it cannot be installed now, or ""
    after: str  # "restart", "shutdown" or ""


def available(which=shutil.which) -> bool:
    return which("fwupdmgr") is not None


def _run(args: list[str], runner, timeout: int) -> subprocess.CompletedProcess:
    try:
        return runner(["fwupdmgr", *args], stdin=subprocess.DEVNULL, capture_output=True,
                      text=True, timeout=timeout, check=False)
    except (OSError, subprocess.SubprocessError) as exc:
        raise FirmwareError(str(exc)) from exc


def _failure(done: subprocess.CompletedProcess, fallback: str) -> str:
    try:
        return str(json.loads(done.stdout)["Error"]["Message"])[:200]
    except (ValueError, KeyError, TypeError):
        lines = (done.stderr or done.stdout or "").strip().splitlines()
        return lines[-1][:200] if lines else fallback


def parse(text: str) -> list[Firmware]:
    try:
        devices = json.loads(text)["Devices"]
        found = []
        for item in devices:
            releases, flags = item.get("Releases") or [], item.get("Flags") or []
            if not releases or not _ID.fullmatch(item["DeviceId"]):
                continue
            newest = releases[0]  # fwupd lists the newest first
            problems = item.get("Problems") or []
            reason = next((PROBLEMS[p] for p in problems if p in PROBLEMS), "")
            found.append(Firmware(
                item["DeviceId"], str(item.get("Name") or "Firmware")[:80],
                str(item.get("Version") or "")[:40], str(newest["Version"])[:40],
                str(newest.get("Summary") or "")[:160],
                any(r.get("Urgency") in ("high", "critical") for r in releases),
                reason or ("This device cannot be updated right now." if problems else ""),
                "shutdown" if "needs-shutdown" in flags
                else "restart" if "needs-reboot" in flags else ""))
        return found
    except (ValueError, KeyError, TypeError, AttributeError) as exc:
        raise FirmwareError("fwupd gave an answer that RiceBowl does not understand") from exc


def check(*, refresh: bool = False, runner=subprocess.run) -> list[Firmware]:
    """Waiting firmware; ``refresh`` first downloads the current list."""
    if refresh:
        done = _run(["refresh", "--json"], runner, 120)
        # 2: the list is recent enough, nothing to do.
        if done.returncode not in (0, 2):
            raise FirmwareError(_failure(done, "fwupdmgr refresh failed"))
    done = _run(["get-updates", "--json"], runner, 60)
    if done.returncode == 2:
        return []
    if done.returncode:
        raise FirmwareError(_failure(done, "fwupdmgr get-updates failed"))
    return parse(done.stdout)


def install(item: Firmware, *, runner=subprocess.run) -> str:
    """Install one update; returns what finishes it ("restart", "shutdown", "")."""
    if not _ID.fullmatch(item.device):
        raise FirmwareError("Nothing valid to install")
    current = next((new for new in check(runner=runner) if new.device == item.device), None)
    if current is None or current.latest != item.latest:
        raise FirmwareError("The offered firmware has changed. Check again.")
    if current.problem:
        raise FirmwareError(current.problem)
    done = _run(["update", item.device, "-y", "--json", "--no-reboot-check"], runner, 3600)
    if done.returncode:
        raise FirmwareError(_failure(done, "fwupdmgr update failed"))
    return current.after
