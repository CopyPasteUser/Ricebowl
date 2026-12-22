"""Milestone 4 daily-driver tools: Night Light, Safely Remove Hardware, and Screenshots.

Every action is bounded, honest about missing host tools, never kills foreign
processes, and never modifies XFCE or global system configuration.
"""

from __future__ import annotations

import json
import math
import os
import re
import shutil
import signal
import subprocess
import time
from datetime import datetime
from pathlib import Path
from typing import Any

NIGHT_LIGHT_TEMPS = (3500, 4200, 5000)
_DEV_PATH = re.compile(r"^/dev/(?:sd[a-z][0-9]*|mmcblk[0-9]+(?:p[0-9]+)?|nvme[0-9]+n[0-9]+(?:p[0-9]+)?)\Z")
_PARENT_PART = re.compile(r"^(/dev/(?:sd[a-z]|mmcblk[0-9]+|nvme[0-9]+n[0-9]+))")


BUILT_IN_NIGHT_LIGHT = "riceplate-native"


def _night_light_pid_file() -> Path | None:
    runtime = os.environ.get("XDG_RUNTIME_DIR", "")
    if not runtime or not os.path.isabs(runtime):
        return None
    return Path(runtime) / "ricebowl-nightlight.json"


def _read_night_light_record() -> dict[str, Any] | None:
    path = _night_light_pid_file()
    if path is None or not path.is_file() or path.is_symlink():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        pid = int(data["pid"])
        backend = str(data["backend"])
        temp_k = int(data["temp_k"])
    except (OSError, ValueError, KeyError, TypeError):
        return None
    comm_path = Path(f"/proc/{pid}/comm")
    try:
        comm = comm_path.read_text(encoding="utf-8").strip()
    except OSError:
        return None
    if comm != backend[:15]:  # the kernel cuts the name
        return None
    if backend == BUILT_IN_NIGHT_LIGHT:
        # The desktop itself runs under the same name.
        try:
            argv = Path(f"/proc/{pid}/cmdline").read_bytes().split(b"\0")
        except OSError:
            return None
        if b"--night-light" not in argv:
            return None
    return {"pid": pid, "backend": backend, "temp_k": temp_k}


def night_light_backend() -> str | None:
    """A dedicated program if there is one, otherwise the one built into the shell."""
    for candidate in ("wlsunset", "gammastep", BUILT_IN_NIGHT_LIGHT):
        if shutil.which(candidate):
            return candidate
    return None


def night_light_status() -> dict[str, Any]:
    backend = night_light_backend()
    rec = _read_night_light_record()
    return {
        "available": backend is not None,
        "backend": backend,
        "active": rec is not None,
        "temp_k": rec["temp_k"] if rec is not None else 4200,
    }


NIGHT_SHIFT_MIN_K = 2700
NIGHT_SHIFT_MAX_K = 5500
NIGHT_SHIFT_DAY_K = 6500
_GAMMA_UNSUPPORTED = "Zero outputs support gamma adjustment"


def night_light_argv(backend: str, binary: str, temp_k: int, schedule: dict[str, Any] | None,
                     config_path: Path | None = None) -> list[str]:
    """Fixed argv for ``backend``; ``schedule`` is None (always on), custom times or sun based.

    ``schedule`` is ``{"mode": "custom", "from": "HH:MM", "to": "HH:MM"}`` (warm from ``from``
    until ``to``) or ``{"mode": "sun", "lat": float, "lon": float}``. The values must already be
    validated by the caller (``night_shift.py``); nothing here is built from free text.
    """
    if backend == BUILT_IN_NIGHT_LIGHT:
        argv = [binary, "--night-light", str(temp_k)]
        if schedule is None:
            return argv
        if schedule["mode"] == "custom":
            return [*argv, schedule["from"], schedule["to"]]
        return [*argv, *sunset_and_sunrise(schedule["lat"], schedule["lon"])]
    if schedule is None:
        if backend == "wlsunset":
            return [binary, "-T", str(temp_k + 1), "-t", str(temp_k)]
        return [binary, "-m", "wayland", "-O", str(temp_k)]
    if schedule["mode"] == "custom":
        if backend == "wlsunset":
            return [binary, "-S", schedule["to"], "-s", schedule["from"], "-d", "1800",
                    "-t", str(temp_k), "-T", str(NIGHT_SHIFT_DAY_K)]
        if config_path is None:
            raise ValueError("gammastep needs a configuration file for custom times")
        return [binary, "-m", "wayland", "-c", str(config_path)]
    if backend == "wlsunset":
        return [binary, "-l", f"{schedule['lat']:.4f}", "-L", f"{schedule['lon']:.4f}",
                "-t", str(temp_k), "-T", str(NIGHT_SHIFT_DAY_K)]
    return [binary, "-m", "wayland", "-l", f"{schedule['lat']:.4f}:{schedule['lon']:.4f}",
            "-t", f"{NIGHT_SHIFT_DAY_K}:{temp_k}"]


def sunset_and_sunrise(lat: float, lon: float, now: datetime | None = None) -> tuple[str, str]:
    """Today's local sunset and sunrise as HH:MM, right to a few minutes.

    They are read again at every login, so a day's shift does not add up. Raises
    ``RuntimeError`` where the sun does not cross the horizon today.
    """
    now = (now or datetime.now()).astimezone()
    day = now.timetuple().tm_yday
    angle = math.tau * (day - 81) / 365
    declination = math.radians(23.44) * math.sin(angle)
    equation = 9.87 * math.sin(2 * angle) - 7.53 * math.cos(angle) - 1.5 * math.sin(angle)
    phi = math.radians(lat)
    cosine = ((math.sin(math.radians(-0.833)) - math.sin(phi) * math.sin(declination))
              / max(math.cos(phi) * math.cos(declination), 1e-9))
    if not -1 < cosine < 1:
        raise RuntimeError("The sun does not rise and set at this location today, choose fixed times")
    half_day = math.degrees(math.acos(cosine)) * 4
    noon = 720 - 4 * lon - equation + now.utcoffset().total_seconds() / 60
    sunset, sunrise = (round(at) % 1440 for at in (noon + half_day, noon - half_day))
    return tuple(f"{at // 60:02d}:{at % 60:02d}" for at in (sunset, sunrise))


def _gammastep_config(temp_k: int, schedule: dict[str, Any]) -> str:
    return ("[general]\n"
            f"temp-day={NIGHT_SHIFT_DAY_K}\ntemp-night={temp_k}\nfade=1\n"
            f"dawn-time={schedule['to']}\ndusk-time={schedule['from']}\n")


def stop_night_light() -> None:
    rec = _read_night_light_record()
    pid_file = _night_light_pid_file()
    if rec is not None:
        try:
            os.kill(rec["pid"], signal.SIGTERM)
        except OSError:
            pass
    if pid_file is not None:
        pid_file.unlink(missing_ok=True)
    if rec is not None:
        time.sleep(0.1)


def set_night_light(enabled: bool, temp_k: int = 4200,
                    schedule: dict[str, Any] | None = None) -> dict[str, Any]:
    temp_k = int(temp_k)
    if not NIGHT_SHIFT_MIN_K <= temp_k <= NIGHT_SHIFT_MAX_K:
        raise ValueError("Unsupported Night Light color temperature")
    pid_file = _night_light_pid_file()
    stop_night_light()
    if not enabled:
        return night_light_status()
    backend = night_light_backend()
    if backend is None:
        raise RuntimeError("Install wlsunset or gammastep to use Night Light")
    binary = shutil.which(backend)
    if not binary:
        raise RuntimeError("Install wlsunset or gammastep to use Night Light")
    config_path = None
    if schedule is not None and schedule["mode"] == "custom" and backend == "gammastep":
        runtime = pid_file.parent if pid_file is not None else None
        if runtime is None:
            raise RuntimeError("No runtime directory for the Night Light configuration")
        config_path = runtime / "ricebowl-gammastep.conf"
        config_path.write_text(_gammastep_config(temp_k, schedule), encoding="utf-8")
        config_path.chmod(0o600)
    argv = night_light_argv(backend, binary, temp_k, schedule, config_path)
    log_path = pid_file.with_name("ricebowl-nightlight.log") if pid_file is not None else None
    try:
        log = open(log_path, "w", encoding="utf-8") if log_path is not None else subprocess.DEVNULL
        try:
            proc = subprocess.Popen(
                argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                stderr=log, start_new_session=True)
        finally:
            if log is not subprocess.DEVNULL:
                log.close()
    except OSError as exc:
        raise RuntimeError("Could not start Night Light") from exc
    if log_path is not None:
        # gammastep keeps running when no output supports gamma; look at what it said.
        time.sleep(0.8)
        try:
            said = log_path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            said = ""
        if proc.poll() is not None or _GAMMA_UNSUPPORTED in said:
            try:
                proc.terminate()
            except OSError:
                pass
            raise RuntimeError(
                "The compositor does not support gamma control, Night Light cannot change the screen colour"
                if _GAMMA_UNSUPPORTED in said else "Night Light stopped right after it started")
    if pid_file is not None:
        pid_file.write_text(
            json.dumps({"pid": proc.pid, "backend": backend, "temp_k": temp_k}),
            encoding="utf-8")
    return {"available": True, "backend": backend, "active": True, "temp_k": temp_k}


def removable_drives() -> list[dict[str, Any]]:
    """List removable/USB block partitions reported by lsblk (never system disks)."""
    lsblk = shutil.which("lsblk")
    if not lsblk:
        return []
    try:
        proc = subprocess.run(
            [lsblk, "-J", "-o", "NAME,LABEL,SIZE,MOUNTPOINT,RM,TRAN,PATH"],
            stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=5, check=False)
    except (OSError, subprocess.SubprocessError):
        return []
    if proc.returncode != 0:
        return []
    try:
        data = json.loads(proc.stdout)
    except ValueError:
        return []
    found: list[dict[str, Any]] = []

    def _walk(nodes: list[dict[str, Any]], parent_removable: bool) -> None:
        for node in nodes:
            rm = bool(node.get("rm")) or str(node.get("tran") or "").lower() == "usb" or parent_removable
            children = node.get("children") or []
            path = str(node.get("path") or "")
            mount = node.get("mountpoint")
            if rm and path and _DEV_PATH.fullmatch(path) and (mount or not children):
                if mount not in ("/", "/boot", "/boot/efi", "/home"):
                    found.append({
                        "path": path,
                        "label": str(node.get("label") or node.get("name") or path),
                        "size": str(node.get("size") or ""),
                        "mountpoint": str(mount or ""),
                    })
            if children:
                _walk(children, rm)

    _walk(data.get("blockdevices") or [], False)
    return found


def eject_drive(device_path: str) -> str:
    """Safely unmount and power off a removable USB drive via udisksctl."""
    if type(device_path) is not str or not _DEV_PATH.fullmatch(device_path):
        raise ValueError("Invalid removable device path")
    udisksctl = shutil.which("udisksctl")
    if not udisksctl:
        raise RuntimeError("udisksctl (udisks2) is not installed")
    unmount = subprocess.run(
        [udisksctl, "unmount", "-b", device_path],
        stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=15, check=False)
    stderr_low = (unmount.stderr or "").casefold()
    if unmount.returncode != 0 and "not mounted" not in stderr_low:
        raise RuntimeError((unmount.stderr or unmount.stdout or "Could not unmount drive").strip())
    parent_match = _PARENT_PART.match(device_path)
    if parent_match:
        subprocess.run(
            [udisksctl, "power-off", "-b", parent_match.group(1)],
            stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=15, check=False)
    return f"Safe to remove {device_path}"


def screenshot_capabilities() -> dict[str, bool]:
    return {
        "full": shutil.which("grim") is not None,
        "region": shutil.which("grim") is not None and shutil.which("slurp") is not None,
        "clipboard": shutil.which("wl-copy") is not None,
    }


def take_screenshot(mode: str = "full", *, clipboard: bool = False) -> Path | str:
    """Capture a Wayland screenshot with grim (+ slurp for region) to ~/Pictures or clipboard."""
    grim = shutil.which("grim")
    if not grim:
        raise RuntimeError("Install grim to take screenshots")
    geometry: str | None = None
    if mode == "region":
        slurp = shutil.which("slurp")
        if not slurp:
            raise RuntimeError("Install slurp for region screenshots")
        sel = subprocess.run(
            [slurp], stdin=subprocess.DEVNULL, capture_output=True, text=True,
            timeout=60, check=False)
        if sel.returncode != 0 or not sel.stdout.strip():
            raise RuntimeError("Screenshot selection cancelled")
        geometry = sel.stdout.strip()
    elif mode != "full":
        raise ValueError("Unsupported screenshot mode")

    if clipboard:
        wl_copy = shutil.which("wl-copy")
        if not wl_copy:
            raise RuntimeError("Install wl-clipboard (wl-copy) for clipboard screenshots")
        argv = [grim, *(["-g", geometry] if geometry else []), "-"]
        shot = subprocess.run(argv, stdin=subprocess.DEVNULL, capture_output=True, timeout=15, check=False)
        if shot.returncode != 0 or not shot.stdout:
            raise RuntimeError("Screenshot capture failed")
        subprocess.run(
            [wl_copy, "--type", "image/png"], input=shot.stdout,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10, check=False)
        return "clipboard"

    pictures = Path.home() / "Pictures"
    pictures.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    dest = pictures / f"Screenshot-{stamp}.png"
    argv = [grim, *(["-g", geometry] if geometry else []), str(dest)]
    shot = subprocess.run(argv, stdin=subprocess.DEVNULL, capture_output=True, timeout=15, check=False)
    if shot.returncode != 0 or not dest.is_file():
        raise RuntimeError("Screenshot capture failed")
    return dest
