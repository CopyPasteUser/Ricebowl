#!/usr/bin/env python3
"""Measure the native XP Luna session in a HEADLESS labwc and write a JSON file.

What it does, per run: starts the real full-login path (`launcher.py de start
--panel native --recipe xp-luna-columns`, the same command the login script
runs) on a disposable HOME/XDG tree under `dbus-run-session`, with wlroots'
headless backend and the pixman renderer, then records

* ``labwc_socket_s``   session start -> labwc's Wayland socket exists
* ``panel_ipc_s``      session start -> RicePlate's private Luna IPC socket exists
* ``panel_pixels_s``   session start -> the first screenshot in which the
                       primary bar already has its settled look (needs grim)
* idle CPU            CPU time of every process in the session tree over a
                       window that starts ``--settle`` seconds after panel-ready
* settled PSS         proportional set size (smaps_rollup) of those processes,
                       sampled across the same window

"Session start" is the moment before the launcher process is spawned, so it
includes Python start-up, session preparation and labwc start-up, but not any
display-manager, greeter, logind, GPU or real-display time.

IMPORTANT: these are HEADLESS numbers (software renderer, no GPU, no real
display, no battery/Wi-Fi/Bluetooth/audio hardware, whatever CPU this host has).
They are not laptop numbers and must not be quoted as such. The output file
says so in ``label``. The process set is only what the session starts on this
host (missing optional tools mean fewer processes). Nothing here was measured
on the owner's laptop.

Never touches the real ~/.config: HOME, XDG_* and the runtime dir are private
temporary directories. Only processes it started are ever signalled.

Usage:  scripts/measure_luna_startup.py [--runs 3] [--settle 10] [--window 20]
                                        [--out FILE] [--recipe xp-luna-columns]
Exit status: 0 ok, 1 a run never became ready, 77 a required tool is missing.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import shutil
import signal
import statistics
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = "ricebowl-luna-startup-measurement/1"
LABEL = ("HEADLESS measurement (wlroots headless backend, pixman software renderer, "
         "no GPU, no real display, no laptop hardware). These are NOT numbers for the "
         "owner's laptop and must not be quoted as laptop performance.")
CLK_TCK = os.sysconf("SC_CLK_TCK")
REQUIRED = ("dbus-run-session", "labwc", "waybar", "foot", "fuzzel", "swaylock")
READY_TIMEOUT_S = 25.0
POLL_S = 0.02
PIXEL_POLL_S = 0.1
# Luna taskbar blue; the check is a loose "mostly blue" test on a strip, not an exact colour.
def _is_taskbar_blue(r: int, g: int, b: int) -> bool:
    return b >= 170 and r <= 110 and 60 <= g <= 150 and b - r >= 80


def _read(path: str) -> str | None:
    try:
        with open(path, encoding="utf-8", errors="replace") as handle:
            return handle.read()
    except OSError:
        return None


def process_table() -> dict[int, tuple[int, str, int]]:
    """pid -> (ppid, comm, session id) for every readable process."""
    table: dict[int, tuple[int, str, int]] = {}
    for entry in os.listdir("/proc"):
        if not entry.isdigit():
            continue
        text = _read(f"/proc/{entry}/stat")
        if not text:
            continue
        # comm may contain spaces/parentheses: split on the last ')'.
        head, _, rest = text.rpartition(")")
        fields = rest.split()  # state ppid pgrp session ...
        if len(fields) < 4:
            continue
        table[int(entry)] = (int(fields[1]), head.partition("(")[2], int(fields[3]))
    return table


def runtime_members(runtime: str, table: dict[int, tuple[int, str, int]]) -> set[int]:
    """Processes whose environment carries this run's private XDG_RUNTIME_DIR."""
    needle = b"XDG_RUNTIME_DIR=" + runtime.encode() + b"\0"
    found = set()
    for pid in table:
        try:
            with open(f"/proc/{pid}/environ", "rb") as handle:
                data = handle.read(1 << 20)
        except OSError:
            continue
        if needle in data or data.endswith(needle[:-1]):
            found.add(pid)
    return found


def session_tree(root: int, table: dict[int, tuple[int, str, int]],
                 members: set[int] = frozenset()) -> set[int]:
    """The session's processes: descendants of ``root``, its session, and ``members``.

    labwc starts its --startup command with fork + setsid + a second fork, so the shell,
    panel and wallpaper processes are neither descendants of the launcher nor in its
    session. They are found by the private XDG_RUNTIME_DIR this run exported (``members``).
    Anything started by one of them is then a descendant of a member and is added too.
    """
    found = {root} if root in table else set()
    found |= {pid for pid, info in table.items() if info[2] == root}
    found |= {pid for pid in members if pid in table}
    changed = True
    while changed:
        changed = False
        for pid, info in table.items():
            if info[0] in found and pid not in found:
                found.add(pid)
                changed = True
    return found


def cpu_ticks(pid: int) -> int | None:
    text = _read(f"/proc/{pid}/stat")
    if not text:
        return None
    fields = text.rpartition(")")[2].split()
    try:
        return int(fields[11]) + int(fields[12])  # utime + stime
    except (IndexError, ValueError):
        return None


def pss_kib(pid: int) -> int | None:
    text = _read(f"/proc/{pid}/smaps_rollup")
    if not text:
        return None
    for line in text.splitlines():
        if line.startswith("Pss:"):
            return int(line.split()[1])
    return None


def sample_tree(root: int, runtime: str = "") -> dict[int, dict]:
    table = process_table()
    result = {}
    members = runtime_members(runtime, table) if runtime else set()
    for pid in session_tree(root, table, members):
        result[pid] = {"comm": table[pid][1], "ticks": cpu_ticks(pid), "pss_kib": pss_kib(pid)}
    return result


def file_sha256(path: str | None) -> str | None:
    if not path:
        return None
    digest = hashlib.sha256()
    try:
        with open(path, "rb") as handle:
            for block in iter(lambda: handle.read(1 << 20), b""):
                digest.update(block)
    except OSError:
        return None
    return digest.hexdigest()


def run_text(argv: list[str], env: dict[str, str] | None = None, timeout: float = 5) -> str | None:
    try:
        done = subprocess.run(argv, capture_output=True, text=True, timeout=timeout,
                              env=env, check=False)
    except (OSError, subprocess.SubprocessError):
        return None
    return (done.stdout or done.stderr).strip() or None


def host_info(native: str | None, labwc: str | None) -> dict:
    cpu = None
    for line in (_read("/proc/cpuinfo") or "").splitlines():
        if line.startswith("model name"):
            cpu = line.partition(":")[2].strip()
            break
    memory = next((int(line.split()[1]) for line in (_read("/proc/meminfo") or "").splitlines()
                   if line.startswith("MemTotal:")), None)
    stat_native = os.stat(native) if native else None
    return {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "kernel": platform.release(),
        "machine": platform.machine(),
        "os_pretty_name": next((line.partition("=")[2].strip('"') for line in
                               (_read("/etc/os-release") or "").splitlines()
                               if line.startswith("PRETTY_NAME=")), None),
        "cpu_model": cpu,
        "cpu_count": os.cpu_count(),
        "mem_total_kib": memory,
        "loadavg_at_start": os.getloadavg(),
        "virtualization": run_text(["systemd-detect-virt"]),
        "python": platform.python_version(),
        "labwc_version": run_text([labwc, "--version"]) if labwc else None,
        "riceplate_native_path": native,
        "riceplate_native_sha256": file_sha256(native),
        "riceplate_native_mtime_utc": (datetime.fromtimestamp(stat_native.st_mtime, timezone.utc)
                                       .isoformat(timespec="seconds") if stat_native else None),
        "repo_commit": run_text(["git", "-C", str(ROOT), "rev-parse", "HEAD"]),
        "repo_dirty": bool(run_text(["git", "-C", str(ROOT), "status", "--porcelain"])),
        "renderer": "pixman (software)",
        "backend": "wlroots headless, 1 output",
        "real_display": False,
        "measured_on_laptop": False,
    }


def taskbar_painted(env: dict[str, str], size: tuple[int, int] | None,
                    recipe: str = "xp-luna-columns") -> bool:
    """True when the shell's primary bar has painted its first non-blank frame."""
    if size is None:
        return False
    width, height = size
    meridian = recipe == "meridian"
    region = (
        f"{width // 4},4 {width // 2}x12"
        if meridian
        else f"{width // 4},{height - 12} {width // 2}x8"
    )
    try:
        done = subprocess.run(["grim", "-g", region, "-t", "ppm", "-"],
                              capture_output=True, timeout=5, env=env, check=False)
    except (OSError, subprocess.SubprocessError):
        return False
    data = done.stdout
    if done.returncode != 0 or not data.startswith(b"P6"):
        return False
    try:  # P6\nW H\n255\n<pixels>
        parts = data.split(b"\n", 3)
        w, h = (int(x) for x in parts[1].split())
        pixels = parts[3]
    except (IndexError, ValueError):
        return False
    if len(pixels) < w * h * 3 or w * h == 0:
        return False
    if meridian:
        painted = sum(
            (pixels[i] + pixels[i + 1] + pixels[i + 2]) >= 45
            for i in range(0, w * h * 3, 3)
        )
        return painted * 10 >= w * h * 8
    blue = sum(_is_taskbar_blue(pixels[i], pixels[i + 1], pixels[i + 2])
               for i in range(0, w * h * 3, 3))
    return blue * 10 >= w * h * 8


def bar_strip(env: dict[str, str], size: tuple[int, int] | None, recipe: str) -> bytes | None:
    """The pixels behind the rice's primary bar right now (top for Meridian and Phantom)."""
    if size is None:
        return None
    width, height = size
    top = 4 if recipe in ("meridian", "phantom") else height - 12
    left = 0 if recipe == "phantom" else width // 4  # its bar is see-through in the middle
    try:
        done = subprocess.run(["grim", "-g", f"{left},{top} {width // 2}x8", "-t", "ppm", "-"],
                              capture_output=True, timeout=5, env=env, check=False)
    except (OSError, subprocess.SubprocessError):
        return None
    if done.returncode != 0 or not done.stdout.startswith(b"P6"):
        return None
    return done.stdout.split(b"\n", 3)[-1]


def same_strip(first: bytes, second: bytes) -> bool:
    """Equal apart from a clock or an indicator: 80 % of the sampled bytes agree."""
    if len(first) != len(second) or not first:
        return False
    pairs = list(zip(first[::7], second[::7]))
    return sum(abs(a - b) <= 12 for a, b in pairs) * 10 >= len(pairs) * 8


def painted_since(strips: list[tuple[float, bytes]]) -> float | None:
    """When the bar first looked as it still does, once it has been steady for 5 captures."""
    if len(strips) < 6 or same_strip(strips[0][1], strips[-1][1]):
        return None
    if not all(same_strip(strip, strips[-1][1]) for _, strip in strips[-5:]):
        return None
    return next(when for when, strip in strips if same_strip(strip, strips[-1][1]))


def output_size(env: dict[str, str]) -> tuple[int, int] | None:
    text = run_text(["wlr-randr"], env=env)
    for line in (text or "").splitlines():
        if "current" in line:
            token = line.split()[0]
            if "x" in token:
                try:
                    w, h = token.split("x")
                    return int(w), int(h)
                except ValueError:
                    return None
    return None


def terminate(process: subprocess.Popen, env: dict[str, str]) -> bool:
    """Stop only what this script started: labwc --exit, then its own process group."""
    labwc = shutil.which("labwc")
    if labwc and process.poll() is None:
        subprocess.run([labwc, "--exit"], env=env, check=False, timeout=5,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            process.wait(timeout=8)
        except subprocess.TimeoutExpired:
            pass
    for sig, wait in ((signal.SIGTERM, 3.0), (signal.SIGKILL, 2.0)):
        try:
            os.killpg(process.pid, sig)
        except ProcessLookupError:
            break
        deadline = time.monotonic() + wait
        while time.monotonic() < deadline:
            try:
                os.killpg(process.pid, 0)
            except ProcessLookupError:
                break
            time.sleep(0.05)
    try:
        process.wait(timeout=1)
    except subprocess.TimeoutExpired:
        pass
    try:
        os.killpg(process.pid, 0)
    except ProcessLookupError:
        return True
    return False


def one_run(index: int, args: argparse.Namespace, release_dir: Path, keep: Path | None) -> dict:
    work = Path(tempfile.mkdtemp(prefix="ricebowl-startup-"))
    os.chmod(work, 0o700)
    home, runtime = work / "home", work / "run"
    for directory in (home, runtime, home / ".config", home / ".local/share", home / ".local/state"):
        directory.mkdir(parents=True, mode=0o700, exist_ok=True)
    env = {
        "PATH": f"{release_dir}:{os.environ.get('PATH', '/usr/bin:/bin')}",
        "HOME": str(home), "USER": os.environ.get("USER", ""), "LANG": "C.UTF-8",
        "LC_ALL": "C.UTF-8", "XDG_RUNTIME_DIR": str(runtime),
        "XDG_CONFIG_HOME": str(home / ".config"), "XDG_DATA_HOME": str(home / ".local/share"),
        "XDG_STATE_HOME": str(home / ".local/state"), "XDG_SESSION_TYPE": "wayland",
        "WLR_BACKENDS": "headless", "WLR_HEADLESS_OUTPUTS": "1", "WLR_RENDERER": "pixman",
        "GIO_USE_VFS": "local", "GVFS_DISABLE_FUSE": "1",
    }
    log = open(work / "session.log", "wb")
    record: dict = {"run": index, "ready": False}
    wl_env = {**env, "WAYLAND_DISPLAY": "wayland-0"}
    started = time.monotonic()
    process = subprocess.Popen(
        ["dbus-run-session", "--", sys.executable, str(ROOT / "launcher.py"), "de", "start",
         "--panel", "native", "--recipe", args.recipe],
        env=env, stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
        start_new_session=True, cwd=str(ROOT))
    try:
        socket_name = "wayland-0"
        ipc = runtime / "riceplate-luna-desktop.sock"
        have_grim = bool(shutil.which("grim"))
        size: tuple[int, int] | None = None
        next_pixel = 0.0
        strips: list[tuple[float, bytes]] = []
        deadline = started + READY_TIMEOUT_S
        while time.monotonic() < deadline and process.poll() is None:
            now = time.monotonic() - started
            if "labwc_socket_s" not in record and (runtime / socket_name).exists():
                record["labwc_socket_s"] = round(now, 3)
            if "panel_ipc_s" not in record and ipc.exists():
                record["panel_ipc_s"] = round(now, 3)
            if ("labwc_socket_s" in record and have_grim and "panel_pixels_s" not in record
                    and now >= next_pixel):
                next_pixel = now + PIXEL_POLL_S
                size = size or output_size(wl_env)
                strip = bar_strip(wl_env, size, args.recipe)
                if strip is not None:
                    strips.append((time.monotonic() - started, strip))
                    if (painted := painted_since(strips)) is not None:
                        record["panel_pixels_s"] = round(painted, 3)
            if "panel_ipc_s" in record and ("panel_pixels_s" in record or not have_grim):
                break
            time.sleep(POLL_S)
        record["ready"] = "panel_ipc_s" in record and (
            "panel_pixels_s" in record or not have_grim)
        record["output_size"] = list(size) if size else None
        if not have_grim:
            record["panel_pixels_s"] = None
            record["note"] = "grim missing: painted-taskbar time not measured"
        if not record["ready"]:
            record["error"] = ("session exited early" if process.poll() is not None
                               else f"not ready within {READY_TIMEOUT_S:.0f} s")
            return record
        time.sleep(args.settle)
        first = sample_tree(process.pid, str(runtime))
        t_first = time.monotonic()
        samples = [first]
        step = args.window / 4
        for _ in range(4):
            time.sleep(step)
            samples.append(sample_tree(process.pid, str(runtime)))
        t_last = time.monotonic()
        last = samples[-1]
        elapsed = t_last - t_first
        per_process = []
        total_ticks = 0
        for pid, info in sorted(last.items()):
            before = first.get(pid)
            if info["ticks"] is None or before is None or before["ticks"] is None:
                continue  # started or exited during the window
            delta = info["ticks"] - before["ticks"]
            total_ticks += delta
            pss_values = [s[pid]["pss_kib"] for s in samples
                          if pid in s and s[pid]["pss_kib"] is not None]
            per_process.append({
                "pid": pid, "comm": info["comm"],
                "cpu_percent_of_one_core": round(100 * delta / CLK_TCK / elapsed, 2),
                "pss_kib_median": int(statistics.median(pss_values)) if pss_values else None,
            })
        pss_totals = []
        for sample in samples:
            values = [v["pss_kib"] for v in sample.values() if v["pss_kib"] is not None]
            if values:
                pss_totals.append(sum(values))
        record.update({
            "settle_s": args.settle,
            "window_s": round(elapsed, 2),
            "processes": len(last),
            "idle_cpu_percent_of_one_core": round(100 * total_ticks / CLK_TCK / elapsed, 2),
            "cpu_resolution_percent": round(100 / CLK_TCK / elapsed, 3),
            "pss_total_kib_median": int(statistics.median(pss_totals)) if pss_totals else None,
            "pss_total_kib_min": min(pss_totals) if pss_totals else None,
            "pss_total_kib_max": max(pss_totals) if pss_totals else None,
            "per_process": sorted(per_process, key=lambda p: -(p["pss_kib_median"] or 0)),
        })
        return record
    finally:
        record["clean_teardown"] = terminate(process, wl_env)
        log.close()
        if keep is not None:
            keep.mkdir(parents=True, exist_ok=True)
            shutil.copy(work / "session.log", keep / f"session-run{index}.log")
        shutil.rmtree(work, ignore_errors=True)


def summarize(runs: list[dict], key: str) -> dict | None:
    values = [r[key] for r in runs if r.get("ready") and r.get(key) is not None]
    if not values:
        return None
    return {"n": len(values), "min": min(values), "median": statistics.median(values),
            "max": max(values)}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--settle", type=float, default=10.0,
                        help="seconds to wait after panel-ready before sampling")
    parser.add_argument("--window", type=float, default=20.0,
                        help="seconds over which idle CPU and PSS are sampled")
    parser.add_argument("--recipe", default="xp-luna-columns")
    parser.add_argument("--out", type=Path, default=None)
    parser.add_argument("--keep-logs", type=Path, default=None,
                        help="directory to copy each run's session log into")
    args = parser.parse_args(argv)
    if not 1 <= args.runs <= 20 or args.settle < 0 or not 4 <= args.window <= 600:
        parser.error("--runs 1..20, --settle >= 0, --window 4..600")
    if os.geteuid() == 0:
        print("Do not run this as root.", file=sys.stderr)
        return 2
    missing = [tool for tool in REQUIRED if not shutil.which(tool)]
    release_dir = ROOT / "components/riceplate-wayland/target/release"
    native = str(release_dir / "riceplate-native") if (release_dir / "riceplate-native").is_file() \
        else shutil.which("riceplate-native")
    if native is None:
        missing.append("riceplate-native (build it first)")
    if missing:
        print("Missing: " + ", ".join(missing), file=sys.stderr)
        return 77
    if any(os.environ.get(name) for name in ("WAYLAND_DISPLAY", "DISPLAY")):
        print("Run from a plain shell without WAYLAND_DISPLAY/DISPLAY: the measured session "
              "must be the top-level headless one.", file=sys.stderr)
        return 2
    release_dir = Path(native).parent
    host = host_info(native, shutil.which("labwc"))
    runs = []
    for index in range(1, args.runs + 1):
        result = one_run(index, args, release_dir, args.keep_logs)
        runs.append(result)
        print(f"run {index}: ready={result['ready']} "
              f"ipc={result.get('panel_ipc_s')} pixels={result.get('panel_pixels_s')} "
              f"cpu={result.get('idle_cpu_percent_of_one_core')} "
              f"pss_kib={result.get('pss_total_kib_median')}", file=sys.stderr)
    document = {
        "schema": SCHEMA,
        "label": LABEL,
        "method": {
            "command": "launcher.py de start --panel native --recipe " + args.recipe
                       + " under dbus-run-session",
            "environment": "disposable HOME/XDG tree, WLR_BACKENDS=headless, "
                           "WLR_HEADLESS_OUTPUTS=1, WLR_RENDERER=pixman",
            "session_start": "monotonic clock just before the launcher process is spawned",
            "labwc_socket_s": "wayland-0 socket exists in XDG_RUNTIME_DIR",
            "panel_ipc_s": "RicePlate Luna private IPC socket exists",
            "panel_pixels_s": "first grim capture in which the primary bar already has its settled look "
                              "(polled every 0.1 s, so +/- 0.1 s plus grim's own latency)",
            "process_set": "every process that is a descendant of the launcher process, shares its "
                           "session id, or has this run's private XDG_RUNTIME_DIR in its "
                           "environment, plus their children (labwc starts its startup command "
                           "with fork+setsid+fork, so the panel and wallpaper processes are "
                           "neither descendants nor in the launcher's session)",
            "idle_cpu": "sum over the session's process set of utime+stime deltas across the "
                        "window, as a percentage of one core, from /proc tick counters "
                        "(resolution is 1/CLK_TCK s, see cpu_resolution_percent; a 0.0 means "
                        "below that, not exactly zero); processes that started or exited "
                        "in the window are excluded",
            "pss": "Pss from /proc/PID/smaps_rollup, summed over the process set at 5 points across "
                   "the window",
            "settle_s": args.settle, "window_s": args.window, "runs": args.runs,
            "polling": "20 ms socket polls; sampling runs in this script, which is not part of "
                       "the measured tree",
            "not_covered": ["real display, GPU or compositor frame timing", "interaction latency",
                            "battery/Wi-Fi/Bluetooth/audio-backed state", "display manager or "
                            "greeter time", "the owner's laptop"],
        },
        "host": host,
        "runs": runs,
        "summary": {key: summarize(runs, key) for key in (
            "labwc_socket_s", "panel_ipc_s", "panel_pixels_s", "idle_cpu_percent_of_one_core",
            "pss_total_kib_median")},
    }
    text = json.dumps(document, indent=2, sort_keys=False) + "\n"
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text, encoding="utf-8")
        print(f"wrote {args.out}", file=sys.stderr)
    else:
        sys.stdout.write(text)
    return 0 if all(r.get("ready") for r in runs) else 1


if __name__ == "__main__":
    sys.exit(main())
