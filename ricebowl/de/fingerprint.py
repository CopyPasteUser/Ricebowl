"""Fingerprint settings (S9.7) through fprintd.

Only fprintd's own command line clients are used (they talk to the fprintd D-Bus
service), so enrolment data never passes through RiceBowl code and nothing is stored
here. Whether a reader exists, works and is accepted by PAM depends on the hardware and
distribution: every call returns the real state or an honest error. PAM is never
touched from here; ``scripts/ricebowl-fingerprint-pam`` is the separate opt-in step.
"""
from __future__ import annotations

import getpass
import re
import shutil
import subprocess
from typing import Callable

FINGERS = tuple(f"{side}-{name}" for side in ("left", "right")
                for name in ("thumb", "index-finger", "middle-finger", "ring-finger", "little-finger"))
_FINGER_LINE = re.compile(r"^\s*-\s*#\d+:\s*([a-z-]+)\s*$", re.MULTILINE)
_DEVICE = re.compile(r"\bon (.+?) \((press|swipe)\)", re.IGNORECASE)
_ENROLL_STAGE = re.compile(r"Enroll result:\s*([a-z-]+)")
# fprintd result code -> (final?, ok?, message msgid)
RESULTS = {
    "enroll-completed": (True, True, "Fingerprint added."),
    "enroll-failed": (True, False, "The fingerprint could not be added."),
    "enroll-data-full": (True, False, "The reader cannot store more fingerprints."),
    "enroll-unknown-error": (True, False, "The fingerprint reader reported an error."),
    "enroll-disconnected": (True, False, "The fingerprint reader was disconnected."),
    "enroll-stage-passed": (False, True, "Good. Lift your finger and touch the reader again."),
    "enroll-retry-scan": (False, False, "Scan failed. Try again."),
    "enroll-swipe-too-short": (False, False, "The swipe was too short. Try again."),
    "enroll-finger-not-centered": (False, False, "Centre your finger on the reader and try again."),
    "enroll-remove-and-retry": (False, False, "Lift your finger and try again."),
}


class FingerprintError(RuntimeError):
    """An honest, user-presentable reason (an English msgid)."""


def status(*, user: str | None = None, which=shutil.which, run=subprocess.run) -> dict:
    """``{"state", "device", "fingers", "message"}``.

    ``state``: ``ready`` (reader present, fingers maybe empty), ``no_device``,
    ``not_installed`` or ``unavailable`` (fprintd did not answer).
    """
    tool = which("fprintd-list")
    if tool is None:
        return {"state": "not_installed", "device": "", "fingers": [],
                "message": "fprintd is not installed."}
    name = user or getpass.getuser()
    try:
        done = run([tool, name], capture_output=True, text=True, timeout=15)
    except (OSError, subprocess.SubprocessError):
        return {"state": "unavailable", "device": "", "fingers": [],
                "message": "fprintd did not answer."}
    text = (done.stdout or "") + (done.stderr or "")
    if "No devices available" in text:
        return {"state": "no_device", "device": "", "fingers": [],
                "message": "No fingerprint reader was found."}
    if done.returncode != 0 and "Fingerprints for user" not in text and "no fingerprints" not in text:
        return {"state": "unavailable", "device": "", "fingers": [],
                "message": "fprintd did not answer."}
    device = _DEVICE.search(text)
    fingers = [finger for finger in _FINGER_LINE.findall(text) if finger in FINGERS]
    return {"state": "ready", "device": device.group(1) if device else "", "fingers": fingers,
            "message": ""}


def enroll(finger: str, on_progress: Callable[[bool, bool, str], None] | None = None, *,
           which=shutil.which, popen=subprocess.Popen, timeout: float = 180.0) -> bool:
    """Run ``fprintd-enroll`` for ``finger``; ``on_progress(final, ok, msgid)`` per stage.

    Returns True when enrolment completed. Raises ``FingerprintError`` otherwise.
    """
    if finger not in FINGERS:
        raise ValueError("Not a known finger")
    tool = which("fprintd-enroll")
    if tool is None:
        raise FingerprintError("fprintd is not installed.")
    try:
        process = popen([tool, "-f", finger], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                        stdin=subprocess.DEVNULL, text=True)
    except OSError as exc:
        raise FingerprintError("fprintd did not answer.") from exc
    result: tuple[bool, str] | None = None
    try:
        for line in process.stdout:
            match = _ENROLL_STAGE.search(line)
            if not match:
                continue
            final, ok, message = RESULTS.get(
                match.group(1), (False, False, "The fingerprint reader reported an unknown state."))
            if on_progress:
                on_progress(final, ok, message)
            if final:
                result = (ok, message)
                break
        process.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        process.kill()
        raise FingerprintError("Enrolment took too long and was stopped.")
    finally:
        if process.poll() is None:
            process.kill()
    if result is None:
        raise FingerprintError("fprintd did not answer.")
    if not result[0]:
        raise FingerprintError(result[1])
    return True


def remove_all(*, user: str | None = None, which=shutil.which, run=subprocess.run) -> None:
    """Delete every enrolled fingerprint of the user (``fprintd-delete``)."""
    tool = which("fprintd-delete")
    if tool is None:
        raise FingerprintError("fprintd is not installed.")
    try:
        done = run([tool, user or getpass.getuser()], capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError) as exc:
        raise FingerprintError("fprintd did not answer.") from exc
    if done.returncode != 0:
        raise FingerprintError("The fingerprints could not be removed.")
