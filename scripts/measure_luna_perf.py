#!/usr/bin/env python3
"""Repeatable performance measurements for the native XP Luna session.

Builds on scripts/measure_luna_startup.py (same session start, readiness probes,
process-set discovery and teardown) and adds

* backends:   ``--backend headless`` (wlroots headless + pixman, as the 6 December
              baseline) or ``--backend x11`` (a NESTED labwc window on the real
              X display, GPU renderer; needs DISPLAY and XAUTHORITY, uses
              ``launcher.py de start --nested``)
* idle CPU:   on-CPU nanoseconds from /proc/PID/task/*/schedstat (not the 10 ms tick
              counters of the old harness), summed over the session's processes
* idle PSS:   Pss and Pss_Anon of every process of the session, sampled over a window
* latency:    input -> compositor-output latency of "open Start", "open the tray
              volume popup" and "taskbar hover card" with the repository's
              ``luna_latency_probe`` example (a wlr virtual pointer plus wlr-screencopy
              of the region where the surface appears)
* host state: power profile, CPU governor, load average, frequencies, AC/battery
* ``--xfce-readonly``: read-only PSS/CPU of the user's own running XFCE session
              helpers from /proc (never signals, restarts or writes anything)

Everything runs on a private temporary HOME/XDG tree; the real ~/.config is never
touched. Only processes this script started are ever signalled. grim only captures
the compositor this script started.

What the numbers are NOT: headless numbers are software-rendered with no display and
no laptop hardware; ``x11`` numbers are a nested window (the host X server presents
it), not DRM scanout of a real session, and use ``--nested`` (no swayidle/lock
supervision, no first-run, no sound chime), so they are not a full-login session on
bare metal. Latency is injection -> compositor output, not photon latency. See the
``label`` and ``not_covered`` fields of the output.

Python bytecode matters: run from a WRITABLE checkout after one warm-up run. A read-only
tree recompiles every module at every session start, which measured about +10 MiB in the
session supervisor and about +0.2 s to the first frame (see the evidence README);
``host.python_bytecode_cache_present`` records whether the cache existed.

Usage:
  measure_luna_perf.py --backend headless --runs 5 --out FILE
  measure_luna_perf.py --backend x11 --runs 5 --out FILE   (DISPLAY/XAUTHORITY set)
  measure_luna_perf.py --xfce-readonly --out FILE
Exit status: 0 ok, 1 a run never became ready, 2 usage/environment, 77 tool missing.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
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
SCHEMA = "ricebowl-luna-perf-measurement/1"
_spec = importlib.util.spec_from_file_location(
    "measure_luna_startup", ROOT / "scripts" / "measure_luna_startup.py")
base = importlib.util.module_from_spec(_spec)
sys.modules["measure_luna_startup"] = base
_spec.loader.exec_module(base)  # type: ignore[union-attr]

LABELS = {
    "headless": ("HEADLESS (wlroots headless backend, pixman software renderer, no GPU, no "
                 "display, no laptop hardware). Not laptop numbers."),
    "x11": ("NESTED labwc window on the host X server (wlroots x11 backend, Mesa GLES "
            "renderer, `de start --nested`): real GPU rendering, but presented through the "
            "host X server, not DRM scanout of a real session, and without the full-login "
            "extras (swayidle, lock supervision, first-run, chime). Not a bare-metal "
            "session measurement."),
}
NOT_COVERED = [
    "battery drain or power draw (no power meter; only AC/battery state is recorded)",
    "DRM/KMS scanout, vsync and real-display frame pacing (nested/headless only)",
    "photon / input-device latency (injection to compositor output only)",
    "display manager, greeter, logind and login-to-desktop time",
    "state-backed popups with real devices (private XDG_RUNTIME_DIR: no PipeWire, so the "
    "volume popup shows its honest unavailable state; Wi-Fi/Bluetooth are not exercised)",
    "page cache is warm (no cache dropping): these are not cold-disk numbers",
    "per-window preview thumbnails (not implemented; the hover card is an information card)",
]
PROBE_DEFAULTS = {"start": 10, "tray_volume": 10, "taskbar_hover": 8}
READY_TIMEOUT_S = 60.0

# XFCE-side processes that are part of the desktop shell of a session, by process name.
XFCE_SHELL = {
    "xfce4-session": "session manager", "xfwm4": "window manager", "xfsettingsd": "settings daemon",
    "xfdesktop": "desktop/wallpaper", "xfce4-panel": "panel", "xfce4-power-man": "power manager",
    "xfce4-notifyd": "notifications", "nm-applet": "network tray", "polkit-gnome-au": "polkit agent",
    "plank": "dock (user addition)", "blueman-applet": "bluetooth tray",
    "at-spi-bus-laun": "accessibility bus", "at-spi2-registr": "accessibility registry",
    "tracker-miner-f": "file indexer (user addition)", "picom": "compositor",
    "xfce4-screensav": "screensaver", "light-locker": "locker", "xscreensaver": "screensaver",
    "ibus-daemon": "input method", "fcitx5": "input method",
}


# ---------------------------------------------------------------- statistics helpers
def quantile(values: list[float], q: float) -> float:
    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]
    pos = (len(ordered) - 1) * q
    low = int(pos)
    high = min(low + 1, len(ordered) - 1)
    return ordered[low] + (ordered[high] - ordered[low]) * (pos - low)


def spread(values: list[float]) -> dict | None:
    """min / p25 / median / p75 / max, plus a noisy flag (range wider than the median)."""
    values = [v for v in values if v is not None]
    if not values:
        return None
    median = statistics.median(values)
    out = {"n": len(values), "min": min(values), "p25": round(quantile(values, 0.25), 3),
           "median": median, "p75": round(quantile(values, 0.75), 3), "max": max(values)}
    out["noisy"] = bool(len(values) > 1 and median > 0 and (max(values) - min(values)) > median)
    return out


# ---------------------------------------------------------------- /proc helpers
def cpu_ns(pid: int) -> int | None:
    """On-CPU nanoseconds summed over every thread (schedstat field 1)."""
    total = 0
    try:
        tasks = os.listdir(f"/proc/{pid}/task")
    except OSError:
        return None
    for task in tasks:
        text = base._read(f"/proc/{pid}/task/{task}/schedstat")
        if text:
            try:
                total += int(text.split()[0])
            except (IndexError, ValueError):
                pass
    return total


def smaps_rollup(pid: int) -> dict[str, int]:
    text = base._read(f"/proc/{pid}/smaps_rollup") or ""
    out: dict[str, int] = {}
    for line in text.splitlines():
        key, _, rest = line.partition(":")
        if key in ("Pss", "Pss_Anon", "Pss_File", "Pss_Shmem", "Rss"):
            try:
                out[key] = int(rest.split()[0])
            except (IndexError, ValueError):
                pass
    return out


def voluntary_switches(pid: int) -> int | None:
    """Voluntary context switches summed over every thread: how often the process blocked,
    i.e. a wakeup proxy for "is it event-driven or does it poll"."""
    try:
        tasks = os.listdir(f"/proc/{pid}/task")
    except OSError:
        return None
    total = 0
    for task in tasks:
        for line in (base._read(f"/proc/{pid}/task/{task}/status") or "").splitlines():
            if line.startswith("voluntary_ctxt_switches:"):
                try:
                    total += int(line.split()[1])
                except (IndexError, ValueError):
                    pass
    return total


def thread_count(pid: int) -> int | None:
    try:
        return len(os.listdir(f"/proc/{pid}/task"))
    except OSError:
        return None


def sample_pids(pids) -> dict[int, dict]:
    result = {}
    table = base.process_table()
    for pid in pids:
        if pid not in table:
            continue
        roll = smaps_rollup(pid)
        result[pid] = {"comm": table[pid][1], "ns": cpu_ns(pid), "ticks": base.cpu_ticks(pid),
                       "threads": thread_count(pid), "vcs": voluntary_switches(pid), **roll}
    return result


def window_stats(samples: list[dict[int, dict]], elapsed: float) -> tuple[list[dict], dict]:
    """Per-process rows and totals from samples taken across one window."""
    first, last = samples[0], samples[-1]
    rows = []
    total_ns = total_ticks = 0
    total_wake = 0.0
    for pid, info in sorted(last.items()):
        before = first.get(pid)
        if before is None or info["ns"] is None or before["ns"] is None:
            continue
        delta_ns = info["ns"] - before["ns"]
        delta_ticks = (info["ticks"] or 0) - (before["ticks"] or 0)
        total_ns += delta_ns
        total_ticks += delta_ticks
        pss = [s[pid]["Pss"] for s in samples if pid in s and "Pss" in s[pid]]
        anon = [s[pid]["Pss_Anon"] for s in samples if pid in s and "Pss_Anon" in s[pid]]
        wake = None
        if info.get("vcs") is not None and before.get("vcs") is not None:
            wake = round(max(info["vcs"] - before["vcs"], 0) / elapsed, 2)
            total_wake += wake
        rows.append({
            "pid": pid, "comm": info["comm"], "threads": info["threads"],
            "wakeups_per_s": wake,
            "cpu_percent_of_one_core": round(100 * delta_ns / 1e9 / elapsed, 3),
            "pss_kib_median": int(statistics.median(pss)) if pss else None,
            "pss_anon_kib_median": int(statistics.median(anon)) if anon else None,
        })
    totals = []
    anon_totals = []
    for sample in samples:
        values = [v["Pss"] for v in sample.values() if "Pss" in v]
        if values:
            totals.append(sum(values))
        values = [v["Pss_Anon"] for v in sample.values() if "Pss_Anon" in v]
        if values:
            anon_totals.append(sum(values))
    summary = {
        "window_s": round(elapsed, 2), "processes": len(last),
        "cpu_percent_of_one_core_schedstat": round(100 * total_ns / 1e9 / elapsed, 3),
        "cpu_percent_of_one_core_ticks": round(100 * total_ticks / base.CLK_TCK / elapsed, 3),
        "cpu_tick_resolution_percent": round(100 / base.CLK_TCK / elapsed, 3),
        "wakeups_per_s_total": round(total_wake, 2),
        "pss_total_kib_median": int(statistics.median(totals)) if totals else None,
        "pss_total_kib_min": min(totals) if totals else None,
        "pss_total_kib_max": max(totals) if totals else None,
        "pss_anon_total_kib_median": int(statistics.median(anon_totals)) if anon_totals else None,
    }
    return sorted(rows, key=lambda r: -(r["pss_kib_median"] or 0)), summary


def host_state() -> dict:
    def first(path: str) -> str | None:
        text = base._read(path)
        return text.strip() if text else None

    governors = sorted({first(f"/sys/devices/system/cpu/cpu{n}/cpufreq/scaling_governor") or "?"
                        for n in range(os.cpu_count() or 1)})
    freqs = [first(f"/sys/devices/system/cpu/cpu{n}/cpufreq/scaling_cur_freq")
             for n in range(os.cpu_count() or 1)]
    supplies = {}
    for entry in sorted(Path("/sys/class/power_supply").glob("*")) \
            if Path("/sys/class/power_supply").is_dir() else []:
        supplies[entry.name] = {"type": first(str(entry / "type")),
                                "online": first(str(entry / "online")),
                                "status": first(str(entry / "status")),
                                "capacity": first(str(entry / "capacity"))}
    return {
        "time_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "loadavg": os.getloadavg(),
        "power_profile": base.run_text(["powerprofilesctl", "get"]),
        "cpu_governors": governors,
        "cpu_cur_freq_khz": [int(f) for f in freqs if f and f.isdigit()],
        "intel_pstate_no_turbo": first("/sys/devices/system/cpu/intel_pstate/no_turbo"),
        "energy_performance_preference": first(
            "/sys/devices/system/cpu/cpu0/cpufreq/energy_performance_preference"),
        "power_supply": supplies,
        "cpu_pressure_some_avg10": next((line.split("avg10=")[1].split()[0] for line in
                                         (base._read("/proc/pressure/cpu") or "").splitlines()
                                         if line.startswith("some") and "avg10=" in line), None),
    }


# ---------------------------------------------------------------- session control
def session_env(backend: str, work: Path) -> dict[str, str]:
    home, runtime = work / "home", work / "run"
    env = {
        "PATH": f"{RELEASE_DIR}:{os.environ.get('PATH', '/usr/bin:/bin')}",
        "HOME": str(home), "USER": os.environ.get("USER", ""), "LANG": "C.UTF-8",
        "LC_ALL": "C.UTF-8", "XDG_RUNTIME_DIR": str(runtime),
        "XDG_CONFIG_HOME": str(home / ".config"), "XDG_DATA_HOME": str(home / ".local/share"),
        "XDG_STATE_HOME": str(home / ".local/state"), "XDG_SESSION_TYPE": "wayland",
        "GIO_USE_VFS": "local", "GVFS_DISABLE_FUSE": "1",
    }
    if not HOST_AUTOSTART:
        # Only RiceBowl's own helpers: the host's /etc/xdg/autostart entries (Mint Welcome,
        # KDE Connect, nm-tray, ...) are neither RiceBowl's nor reproducible across hosts.
        env["RICEBOWL_DE_AUTOSTART"] = "0"
    if backend == "headless":
        env.update({"WLR_BACKENDS": "headless", "WLR_HEADLESS_OUTPUTS": "1",
                    "WLR_RENDERER": "pixman"})
    else:
        env.update({"WLR_BACKENDS": "x11", "WLR_X11_OUTPUTS": "1",
                    "DISPLAY": os.environ["DISPLAY"]})
        if os.environ.get("XAUTHORITY"):
            env["XAUTHORITY"] = os.environ["XAUTHORITY"]
    return env


def leftovers(runtime: str) -> list[int]:
    table = base.process_table()
    return sorted(base.runtime_members(runtime, table) - {os.getpid()})


def kill_own(pids: list[int]) -> None:
    for sig in (signal.SIGTERM, signal.SIGKILL):
        alive = []
        for pid in pids:
            try:
                os.kill(pid, sig)
                alive.append(pid)
            except (ProcessLookupError, PermissionError):
                pass
        time.sleep(0.4)
        pids = [p for p in alive if os.path.exists(f"/proc/{p}")]
        if not pids:
            return


def run_probe(args: list[str], env: dict[str, str], timeout: float) -> dict:
    probe = RELEASE_DIR / "examples" / "luna_latency_probe"
    done = subprocess.run([str(probe), *args], env=env, capture_output=True, text=True,
                          timeout=timeout, check=False)
    trials, summary = [], None
    for line in done.stdout.splitlines():
        try:
            item = json.loads(line)
        except ValueError:
            continue
        if "summary" in item:
            summary = item["summary"]
        else:
            trials.append(item)
    result = {"trials": trials, "summary": summary, "exit": done.returncode}
    if done.returncode != 0:
        result["stderr"] = done.stderr.strip()[-400:]
    return result


def interaction_phase(env: dict[str, str], size: tuple[int, int], trials: dict[str, int],
                      keep: Path | None, first_run: bool) -> dict:
    width, height = size
    clicker = RELEASE_DIR / "examples" / "wayland_pointer_click"
    has_battery = any(
        base._read(f"{p}/type") == "Battery\n" and base._read(f"{p}/scope") != "Device\n"
        for p in map(str, Path("/sys/class/power_supply").glob("*")))
    icon_x = width - (282 if has_battery else 210)  # volume tray icon, from the right edge
    icon_y = height - 15
    park = (int(width * 0.6), int(height * 0.35))
    size_arg = f"{width}x{height}"
    plans = {
        "start": ["--action", "click", "--target", f"30,{height - 12}",
                  "--region", f"0,{height - 430},330,398", "--park", f"{park[0]},{park[1]}",
                  "--dismiss", "target"],
        "tray_volume": ["--action", "click", "--target", f"{icon_x},{icon_y}",
                        # Right of the icon: the icon's own hover tooltip sits above it and would
                        # contaminate the baseline.
                        "--region", f"{icon_x + 40},{height - 300},{width - icon_x - 40},266",
                        "--park", f"{park[0]},{park[1]}",
                        "--dismiss", f"{icon_x - 2},{height - 248}"],
    }
    out: dict = {"geometry": {"has_battery": has_battery, "volume_icon_x": icon_x,
                              "output": [width, height]}}

    def evidence(name: str, argv: list[str]) -> None:
        """One compositor-only grim capture with the surface open (first run only)."""
        if not (keep and first_run and shutil.which("grim") and clicker.is_file()):
            return
        keep.mkdir(parents=True, exist_ok=True)
        subprocess.run([str(clicker), "--move-only", str(park[0]), str(park[1]), str(width),
                        str(height)], env=env, capture_output=True, timeout=10, check=False)
        time.sleep(0.4)
        subprocess.run([str(clicker), *argv, str(width), str(height)], env=env,
                       capture_output=True, timeout=10, check=False)
        time.sleep(1.0)
        subprocess.run(["grim", str(keep / f"{name}.png")], env=env, capture_output=True,
                       timeout=15, check=False)
        again = argv if not argv[0].startswith("--") else [str(park[0]), str(park[1])]
        if name.endswith("tray_volume"):
            again = [str(icon_x - 2), str(height - 248)]  # transparent part of the popup surface
        subprocess.run([str(clicker), *again, str(width), str(height)],
                       env=env, capture_output=True, timeout=10, check=False)
        time.sleep(0.8)

    for name in ("start", "tray_volume"):
        evidence(f"interaction-{name}", plans[name][3].split(","))
        out[name] = run_probe(["--size", size_arg, "--trials", str(trials[name]), *plans[name]],
                              env, 30 + trials[name] * 8)
    # Hover card: needs a real window, i.e. a task button. A foot client, our own PID.
    foot = shutil.which("foot")
    if foot:
        window = subprocess.Popen([foot, "--app-id", "foot", "-T", "Latency probe window"],
                                  env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                  start_new_session=True)
        try:
            time.sleep(3.0)
            hover_x = 282
            evidence("interaction-taskbar-hover", ["--move-only", str(hover_x), str(height - 15)])
            out["taskbar_hover"] = run_probe(
                ["--size", size_arg, "--trials", str(trials["taskbar_hover"]),
                 "--action", "hover", "--target", f"{hover_x},{height - 15}",
                 "--region", f"{hover_x - 160},{height - 110},320,78",
                 "--park", f"{park[0]},{park[1]}", "--settle-ms", "900"],
                env, 30 + trials["taskbar_hover"] * 8)
            out["taskbar_hover"]["note"] = (
                "includes the card's deliberate 500 ms hover delay; subtract it to get the "
                "render cost")
        finally:
            try:
                os.killpg(window.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
            try:
                window.wait(timeout=5)
            except subprocess.TimeoutExpired:
                os.killpg(window.pid, signal.SIGKILL)
    else:
        out["taskbar_hover"] = {"error": "foot not installed: hover card not measured"}
    return out


def one_run(index: int, args: argparse.Namespace, keep: Path | None) -> dict:
    work = Path(tempfile.mkdtemp(prefix="ricebowl-perf-"))
    os.chmod(work, 0o700)
    home, runtime = work / "home", work / "run"
    for directory in (home, runtime, home / ".config", home / ".local/share", home / ".local/state"):
        directory.mkdir(parents=True, mode=0o700, exist_ok=True)
    env = session_env(args.backend, work)
    if SEED_FIRST_RUN:
        # Steady-state login: the one-time "Welcome to RiceBowl" balloon is already marked shown.
        state = home / ".local/state/ricebowl"
        state.mkdir(mode=0o700, exist_ok=True)
        (state / "first-run-hint.json").write_text('{"version": 1, "shown": true}')
        os.chmod(state / "first-run-hint.json", 0o600)
    log = open(work / "session.log", "wb")
    record: dict = {"run": index, "ready": False, "host_at_start": host_state()}
    wl_env = {**env, "WAYLAND_DISPLAY": "wayland-0"}
    if args.backend == "x11":
        wl_env.pop("WLR_BACKENDS", None)
    argv = ["dbus-run-session", "--", sys.executable, str(ROOT / "launcher.py"), "de", "start",
            "--panel", "native", "--recipe", args.recipe]
    if NESTED:
        argv.insert(argv.index("--panel"), "--nested")
        # Let the launcher create its own private bus (it re-execs under dbus-run-session and
        # marks it private); only then does a nested session start Mako, as `de start --nested`
        # does for a user without an inherited session bus.
        del argv[:2]  # drop "dbus-run-session", "--"
    started = time.monotonic()
    process = subprocess.Popen(argv, env=env, stdout=log, stderr=subprocess.STDOUT,
                               stdin=subprocess.DEVNULL, start_new_session=True, cwd=str(ROOT))
    try:
        ipc = runtime / "riceplate-luna-desktop.sock"
        size = None
        next_pixel = 0.0
        deadline = started + READY_TIMEOUT_S
        while time.monotonic() < deadline and process.poll() is None:
            now = time.monotonic() - started
            if "labwc_socket_s" not in record and (runtime / "wayland-0").exists():
                record["labwc_socket_s"] = round(now, 3)
            if "panel_ipc_s" not in record and (
                    ipc.exists() or any(runtime.glob("ricebowl-labwc-*/riceplate-luna-desktop.sock"))):
                record["panel_ipc_s"] = round(now, 3)
            if "labwc_socket_s" in record and "first_frame_s" not in record and now >= next_pixel:
                next_pixel = now + base.PIXEL_POLL_S
                size = size or base.output_size(wl_env)
                if base.taskbar_painted(wl_env, size, args.recipe):
                    record["first_frame_s"] = round(time.monotonic() - started, 3)
            if "panel_ipc_s" in record and "first_frame_s" in record:
                break
            time.sleep(base.POLL_S)
        record["ready"] = "panel_ipc_s" in record and "first_frame_s" in record
        record["output_size"] = list(size) if size else None
        if not record["ready"]:
            record["error"] = ("session exited early" if process.poll() is not None
                               else f"not ready within {READY_TIMEOUT_S:.0f} s")
            return record
        time.sleep(args.settle)
        record["host_before_idle"] = host_state()
        pids = lambda: base.session_tree(  # noqa: E731
            process.pid, base.process_table(), base.runtime_members(str(runtime), base.process_table()))
        samples = [sample_pids(pids())]
        t_first = time.monotonic()
        steps = max(4, int(args.window // 5))
        for _ in range(steps):
            time.sleep(args.window / steps)
            samples.append(sample_pids(pids()))
        elapsed = time.monotonic() - t_first
        rows, summary = window_stats(samples, elapsed)
        record["idle"] = {**summary, "settle_s": args.settle, "per_process": rows}
        record["host_after_idle"] = host_state()
        if not args.no_interaction and size:
            record["interaction"] = interaction_phase(
                wl_env, size, {k: args.trials if k != "taskbar_hover" else max(4, args.trials - 2)
                               for k in PROBE_DEFAULTS}, keep, index == 1)
        if keep is not None and size and shutil.which("grim") and index == 1:
            keep.mkdir(parents=True, exist_ok=True)
            subprocess.run(["grim", str(keep / "session-idle.png")], env=wl_env,
                           capture_output=True, timeout=15, check=False)
        return record
    finally:
        record["clean_teardown"] = base.terminate(process, wl_env)
        stragglers = leftovers(str(runtime))
        if stragglers:
            record["stragglers_killed"] = stragglers  # all carry this run's private runtime dir
            kill_own(stragglers)
        record["host_at_end"] = host_state()
        log.close()
        if keep is not None:
            keep.mkdir(parents=True, exist_ok=True)
            shutil.copy(work / "session.log", keep / f"session-run{index}.log")
        shutil.rmtree(work, ignore_errors=True)


def pool(runs: list[dict], action: str, key: str) -> list[float]:
    values = []
    for run in runs:
        for trial in run.get("interaction", {}).get(action, {}).get("trials", []):
            if trial.get("ok") and key in trial:
                values.append(trial[key])
    return values


def summarize(runs: list[dict]) -> dict:
    ready = [r for r in runs if r.get("ready")]
    out = {
        "labwc_socket_s": spread([r["labwc_socket_s"] for r in ready]),
        "panel_ipc_s": spread([r["panel_ipc_s"] for r in ready]),
        "first_frame_s": spread([r["first_frame_s"] for r in ready]),
        "idle_cpu_percent_of_one_core": spread(
            [r["idle"]["cpu_percent_of_one_core_schedstat"] for r in ready if "idle" in r]),
        "idle_pss_total_kib": spread(
            [r["idle"]["pss_total_kib_median"] for r in ready if "idle" in r]),
        "idle_pss_anon_total_kib": spread(
            [r["idle"]["pss_anon_total_kib_median"] for r in ready if "idle" in r]),
        "idle_wakeups_per_s": spread(
            [r["idle"]["wakeups_per_s_total"] for r in ready if "idle" in r
             and "wakeups_per_s_total" in r["idle"]]),
        "idle_process_count": spread([r["idle"]["processes"] for r in ready if "idle" in r]),
    }
    per_name: dict[str, dict[str, list]] = {}
    for run in ready:
        merged: dict[str, dict] = {}
        for row in run.get("idle", {}).get("per_process", []):
            entry = merged.setdefault(row["comm"], {"pss": 0, "cpu": 0.0, "count": 0, "wake": 0.0})
            entry["pss"] += row["pss_kib_median"] or 0
            entry["cpu"] += row["cpu_percent_of_one_core"]
            entry["wake"] += row.get("wakeups_per_s") or 0
            entry["count"] += 1
        for name, entry in merged.items():
            slot = per_name.setdefault(name, {"pss": [], "cpu": [], "count": [], "wake": []})
            slot["pss"].append(entry["pss"])
            slot["cpu"].append(entry["cpu"])
            slot["count"].append(entry["count"])
            slot["wake"].append(entry["wake"])
    out["per_process_by_name"] = {
        name: {"pss_kib": spread(slot["pss"]), "cpu_percent_of_one_core": spread(slot["cpu"]),
               "wakeups_per_s": spread(slot["wake"]),
               "instances": spread(slot["count"]), "runs_present": len(slot["pss"])}
        for name, slot in sorted(per_name.items(), key=lambda kv: -statistics.median(kv[1]["pss"]))}
    for action in PROBE_DEFAULTS:
        medians = []
        for run in ready:
            trial = run.get("interaction", {}).get(action, {})
            values = [t["latency_ms"] for t in trial.get("trials", []) if t.get("ok")]
            if values:
                medians.append(statistics.median(values))
        latencies = pool(ready, action, "latency_ms")
        total = sum(len(r.get("interaction", {}).get(action, {}).get("trials", [])) for r in ready)
        completes = pool(ready, action, "complete_ms")
        out[f"latency_{action}_ms"] = {
            "complete_pooled": spread(completes),
            "complete_p90": round(quantile(completes, 0.9), 3) if completes else None,
            "per_run_medians": spread(medians),
            "pooled": spread(latencies),
            "pooled_p90": round(quantile(latencies, 0.9), 3) if latencies else None,
            "trials": total, "ok": len(latencies),
            "unstable_baselines": sum(
                1 for r in ready for t in r.get("interaction", {}).get(action, {}).get("trials", [])
                if t.get("baseline_stable") is False),
            "not_closed_after": sum(
                1 for r in ready for t in r.get("interaction", {}).get(action, {}).get("trials", [])
                if t.get("closed_after") is False),
            "capture_interval_median_ms": spread([
                r["interaction"][action]["summary"]["capture_interval_median_ms"] for r in ready
                if r.get("interaction", {}).get(action, {}).get("summary")
                and r["interaction"][action]["summary"].get("capture_interval_median_ms")
                is not None]),
        }
    return out


# ---------------------------------------------------------------- XFCE (read only)
def xfce_readonly(args: argparse.Namespace) -> dict:
    uid = os.getuid()
    windows = []
    for index in range(args.runs):
        table = base.process_table()
        pids = []
        for pid, (_ppid, comm, _sid) in table.items():
            try:
                if os.stat(f"/proc/{pid}").st_uid != uid:
                    continue
            except OSError:
                continue
            if comm in XFCE_SHELL or comm == "Xorg":
                pids.append(pid)
        first = sample_pids(pids)
        start = time.monotonic()
        mid = []
        steps = max(4, int(args.window // 5))
        for _ in range(steps):
            time.sleep(args.window / steps)
            mid.append(sample_pids(pids))
        elapsed = time.monotonic() - start
        rows, summary = window_stats([first, *mid], elapsed)
        for row in rows:
            row["role"] = XFCE_SHELL.get(row["comm"], "X server" if row["comm"] == "Xorg" else "?")
        windows.append({"run": index + 1, "host": host_state(), "summary": summary,
                        "per_process": rows})
    return {"windows": windows}


def main(argv: list[str] | None = None) -> int:
    global RELEASE_DIR, HOST_AUTOSTART, SEED_FIRST_RUN, NESTED
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--backend", choices=("headless", "x11"), default="headless")
    parser.add_argument("--session", choices=("full", "nested"), default=None,
                        help="full login path or `de start --nested` (default: full for "
                             "headless, nested for x11; x11 cannot run the full path)")
    parser.add_argument("--runs", type=int, default=5)
    parser.add_argument("--settle", type=float, default=10.0)
    parser.add_argument("--window", type=float, default=30.0)
    parser.add_argument("--trials", type=int, default=10, help="latency trials per action per run")
    parser.add_argument("--recipe", default="xp-luna-columns")
    parser.add_argument("--no-interaction", action="store_true")
    parser.add_argument("--host-autostart", action="store_true",
                        help="leave the host's XDG autostart entries enabled (default: off)")
    parser.add_argument("--first-run", action="store_true",
                        help="do not pre-mark the one-time welcome balloon as shown")
    parser.add_argument("--xfce-readonly", action="store_true")
    parser.add_argument("--out", type=Path, default=None)
    parser.add_argument("--keep", type=Path, default=None,
                        help="directory for session logs and compositor-only screenshots")
    args = parser.parse_args(argv)
    if not 1 <= args.runs <= 30 or args.settle < 0 or not 4 <= args.window <= 600 \
            or not 1 <= args.trials <= 100:
        parser.error("--runs 1..30, --settle >= 0, --window 4..600, --trials 1..100")
    if os.geteuid() == 0:
        print("Do not run this as root.", file=sys.stderr)
        return 2
    HOST_AUTOSTART, SEED_FIRST_RUN = args.host_autostart, not args.first_run
    args.session = args.session or ("nested" if args.backend == "x11" else "full")
    if args.backend == "x11" and args.session == "full":
        print("The full login path removes DISPLAY and cannot use the x11 backend.", file=sys.stderr)
        return 2
    NESTED = args.session == "nested"
    started_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    if args.xfce_readonly:
        data = xfce_readonly(args)
        document = {
            "schema": SCHEMA, "kind": "xfce-readonly", "started_utc": started_at,
            "label": ("READ-ONLY sample of the owner's own running XFCE session helpers from "
                      "/proc (smaps_rollup, schedstat). Nothing was signalled or restarted. This "
                      "is a long-running, customised, in-use session (uptime days, apps open), "
                      "not a fresh idle XFCE and not an equal-function comparison with Luna."),
            "method": {"process_set": "processes of the current user whose name is in the "
                                      "XFCE_SHELL table, plus Xorg; shared system daemons "
                                      "(pipewire, gvfs, dbus) and applications are excluded",
                       "window_s": args.window, "windows": args.runs,
                       "xfce_shell_table": XFCE_SHELL},
            **data,
        }
        text = json.dumps(document, indent=2) + "\n"
        if args.out:
            args.out.parent.mkdir(parents=True, exist_ok=True)
            args.out.write_text(text, encoding="utf-8")
        else:
            sys.stdout.write(text)
        return 0
    RELEASE_DIR = ROOT / "components/riceplate-wayland/target/release"
    missing = [t for t in base.REQUIRED if not shutil.which(t)]
    for needed in (RELEASE_DIR / "riceplate-native", RELEASE_DIR / "examples/luna_latency_probe"):
        if not needed.is_file():
            missing.append(str(needed))
    if missing:
        print("Missing: " + ", ".join(missing), file=sys.stderr)
        return 77
    if args.backend == "headless" and any(os.environ.get(n) for n in ("WAYLAND_DISPLAY", "DISPLAY")):
        print("Headless mode: run from a plain shell without WAYLAND_DISPLAY/DISPLAY.",
              file=sys.stderr)
        return 2
    if args.backend == "x11":
        if not os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"):
            print("x11 mode needs DISPLAY set and WAYLAND_DISPLAY unset.", file=sys.stderr)
            return 2
    native = str(RELEASE_DIR / "riceplate-native")
    labwc = shutil.which("labwc")
    host = base.host_info(native, labwc)
    host.update({"renderer": "pixman (software)" if args.backend == "headless"
                 else "wlroots default (GLES2 via Mesa) on the host GPU, nested in X11",
                 "backend": args.backend, "real_display": args.backend == "x11",
                 "measured_on_laptop": args.backend == "x11",
                 "probe_sha256": base.file_sha256(str(RELEASE_DIR / "examples/luna_latency_probe"))})
    cache = ROOT / "macrice" / "de" / "__pycache__"
    host["python_bytecode_cache_present"] = cache.is_dir() and any(cache.glob("*.pyc"))
    host["state_at_start"] = host_state()
    runs = []
    for index in range(1, args.runs + 1):
        result = one_run(index, args, args.keep)
        runs.append(result)
        idle = result.get("idle", {})
        print(f"run {index}: ready={result['ready']} frame={result.get('first_frame_s')} "
              f"cpu={idle.get('cpu_percent_of_one_core_schedstat')} "
              f"pss={idle.get('pss_total_kib_median')}", file=sys.stderr)
    document = {
        "schema": SCHEMA, "kind": "session", "started_utc": started_at,
        "label": LABELS[args.backend] + f" Session mode: {args.session}.", "not_covered": NOT_COVERED,
        "method": {
            "session": args.session,
            "command": "launcher.py de start " + ("--nested " if NESTED else "")
                       + "--panel native --recipe " + args.recipe + (
                           " (the launcher creates its own private bus)" if NESTED
                           else " under dbus-run-session"),
            "settle_s": args.settle, "idle_window_s": args.window, "runs": args.runs,
            "latency_trials_per_action_per_run": args.trials,
            "first_frame": "monotonic clock before the launcher is spawned until a grim capture "
                           "of the bottom strip of THIS compositor is mostly taskbar blue "
                           "(polled every 0.1 s: +/- 0.1 s plus grim latency)",
            "wakeups": "voluntary context switches (all threads, /proc/PID/task/*/status) per "
                       "second over the same window: a proxy for how often each process blocks "
                       "and is woken; not a count of timers or of CPU-package wakeups",
            "idle_cpu": "sum of on-CPU ns (schedstat, all threads) of the session process set "
                        "over the window; the old tick counter value is kept as a cross-check",
            "idle_pss": "Pss (and Pss_Anon) summed over the process set, median of the "
                        "samples in the window; the process set is the launcher's descendants, "
                        "its session and every process carrying the run's private XDG_RUNTIME_DIR",
            "latency": "luna_latency_probe: wlr virtual pointer event -> wlr-screencopy `ready` "
                       "of the first capture of the region that differs from the pre-action "
                       "baseline (>= threshold pixels). prev_clean_ms is the last capture "
                       "without the change, so the true value lies in between; the capture "
                       "interval is recorded. Includes the compositor output frame cadence.",
            "isolation": "private HOME/XDG tree and private dbus-run-session bus; PATH is "
                         "prefixed with the release build directory; only own PIDs signalled",
        },
        "args": {"backend": args.backend, "session": args.session,
                 "host_autostart": args.host_autostart, "first_run_seeded": not args.first_run},
        "host": host, "runs": runs, "summary": summarize(runs),
    }
    text = json.dumps(document, indent=2) + "\n"
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text, encoding="utf-8")
        print(f"wrote {args.out}", file=sys.stderr)
    else:
        sys.stdout.write(text)
    return 0 if all(r.get("ready") for r in runs) else 1


RELEASE_DIR = ROOT / "components/riceplate-wayland/target/release"
HOST_AUTOSTART = False
SEED_FIRST_RUN = True
NESTED = False

if __name__ == "__main__":
    sys.exit(main())
