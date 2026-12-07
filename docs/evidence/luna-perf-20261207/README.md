# Luna session performance: startup, idle PSS/CPU/wakeups, interaction latency (7 December 2026)

Roadmap audit item 19 ("performance mostly unmeasured"). These are **measurements,
not promises**: every number below is read from the JSON files in this directory,
the conditions are listed, and what was *not* measured is listed at the end.

**None of these is a bare-metal full-login session on the laptop.** Two backends were
used, and neither is that (see "What each configuration is").

## Configurations

| name | where | backend / renderer | session mode | JSON |
| --- | --- | --- | --- | --- |
| `headless-full` | clean nspawn root `rbci` (Ubuntu 24.04), unprivileged user | wlroots headless, **pixman** (no GPU) | full login path (`de start`) | `luna-perf-headless-full.json` |
| `headless-nested` | same root | wlroots headless, pixman | `de start --nested` | `luna-perf-headless-nested.json` |
| `x11-nested` | the owner's laptop, a labwc **window** on the real X display, private temporary HOME | wlroots x11 backend, **GLES2 via Mesa iris** (Intel HD Graphics 620) | `de start --nested` | `luna-perf-x11-nested.json` |
| XFCE (read only) | the owner's running XFCE session | n/a | n/a | `luna-perf-xfce-readonly.json` |

The full login path removes `DISPLAY` before it starts labwc, so it cannot run
inside an X11 window; the nested path is the only way to put Luna on the laptop's
GPU without logging out. `headless-nested` exists so that "nested vs full" and
"pixman vs GPU" can be separated: compare `headless-full` with `headless-nested`
for the session mode and `headless-nested` with `x11-nested` for the backend.

Common to all session runs: private temporary `HOME`/`XDG_*`/`XDG_RUNTIME_DIR` and a
private D-Bus session (the real `~/.config` was never touched), `PATH` prefixed with
the freshly built release `riceplate-native`, the one-time "Welcome to RiceBowl"
balloon pre-marked as shown (steady-state login), **XDG autostart disabled**
(`RICEBOWL_DE_AUTOSTART=0`, so only RiceBowl's own helpers run), recipe
`xp-luna-columns`, labwc 0.7.1. Only the harness's own PIDs were signalled; every
teardown was clean (`clean_teardown: true`, no stragglers in any run).

## Host conditions (laptop; the container shares its kernel and CPU)

* Intel Core i7-7600U (2 cores / 4 threads), 16 GB, Intel HD Graphics 620, kernel
  6.8.0-151-generic, AC online, battery 100 % / full (`host-state-around-runs.txt`
  and the `host_*` blocks of each run in the JSON).
* `powerprofilesctl get` = **balanced** before and after every series (not
  changed); CPU governor **powersave** (intel_pstate, EPP `balance_performance`,
  turbo enabled). The CPU frequency at the start of runs varied between 0.4 and
  3.9 GHz (recorded per run), as that governor does.
* **The machine was not otherwise idle:** the owner's X11 session (XFCE, a browser,
  the Claude desktop app, an editor) was running throughout. Load average at run
  starts was 0.02 to 0.97 (1 min), CPU pressure (PSI some avg10) 0.00 to 1.03. This
  is why single numbers below are marked noisy where they are.

Method (details in the JSON `method` blocks and `scripts/measure_luna_perf.py`):
5 runs per configuration, each a fresh session: 10 s settle after the taskbar is
up, a 30 s idle window (6 samples), then 10 latency trials per action. Statistics
are median (min to max) over the 5 runs unless stated; "noisy" means the range is
wider than the median.

## Results

### Startup: session spawn to first painted frame (median, min to max of 5 runs)

| | headless-full | headless-nested | x11-nested (GPU) |
| --- | --- | --- | --- |
| labwc socket exists | 0.183 s (0.162 to 0.203) | 0.285 s (0.243 to 0.305) | 0.385 s (0.344 to 0.406) |
| RicePlate IPC socket | 1.025 s (0.997 to 1.045) | 0.462 s (0.397 to 0.473) | 0.710 s (0.667 to 0.736) |
| **taskbar painted** (grim capture of the compositor's bottom strip) | **1.086 s (1.071 to 1.092)** | **0.521 s (0.477 to 0.541)** | **0.760 s (0.723 to 0.793)** |

"Start" is just before the launcher process is spawned, so it includes Python start-up
and session preparation but no display manager, greeter, logind or real-display time.
The painted-frame check is polled every 0.1 s, so +/- 0.1 s. Page cache is warm (no
cache dropping): these are **not cold-disk numbers**. The full path is about 0.5 s
slower than the nested path on the same backend (from `session.py` it also does
live-switch recovery, swayidle/lock supervision and the energy policy; not separated by
an experiment); the GPU window path is 0.24 s slower
than headless pixman nested.

Reproduction of the 6 December baseline (`luna-startup-headless-20261206`, same
container, headless full): 0.182 s / 1.184 s / 1.212 s then, 0.183 s / 1.025 s / 1.086 s
now; idle PSS 69.4 MiB then (71031 KiB), 67.1 MiB now. The two series agree within the
load differences, which is the point of a repeatable harness.

### Settled idle: PSS, CPU, wakeups (30 s window after a 10 s settle; median, min to max of 5)

| | headless-full (10 procs) | headless-nested (8) | x11-nested (8) |
| --- | --- | --- | --- |
| **PSS, whole session** | **67.1 MiB (67.0 to 67.4)** | **62.3 MiB (62.3 to 62.5)** | **108.7 MiB (108.6 to 108.8)** |
| of which Pss_Anon | 27.8 MiB | 23.8 MiB | 45.9 MiB |
| **CPU, % of one core** | **0.083 (0.078 to 0.085)** | 0.082 (0.059 to 0.083) | 0.078 (0.062 to 0.085) |
| wakeups per second, whole session (`wakeups-*` series) | 6.5 (6.5 to 6.5) | 5.3 (5.3 to 5.9) | 6.0 (5.4 to 6.1) |

CPU is the sum of on-CPU nanoseconds (`schedstat`, all threads), so the resolution is
far finer than the 10 ms tick counters of the 6 December harness (their values are
kept in the JSON as a cross-check and are consistent). **Read all CPU values as
"far below 1 % of one core", not as precise:** the same configuration measured in a
second, later series (`luna-perf-wakeups-*.json`, no interaction phase) gave 0.144 %
(0.124 to 0.159) for headless-full and 0.082 % / 0.078 % for the other two, so the
per-series difference is as large as the differences between configurations.

Per process, PSS in MiB (Pss_Anon in brackets), CPU in % of one core, wakeups per
second (voluntary context switches, all threads; main series for PSS and CPU, the
`wakeups-*` series for wakeups):

| process | headless-full | headless-nested | x11-nested |
| --- | --- | --- | --- |
| labwc | 23.4 (5.1), 0.000 %, 0.1/s | 24.8 (5.0), 0.000 %, 0.0/s | **79.2 (26.4)**, 0.007 %, 0.1/s, 11 threads |
| Python session supervisor | 18.7 (14.3), **0.065 %, 5.0/s** | 16.3 (12.0), 0.077 %, 5.0/s | 13.9 (12.1), 0.056 %, 5.0/s |
| riceplate-native (panel, desktop, menus, tray, popups) | 12.4 (4.4), 0.018 %, 1.4/s | 12.3 (4.3), 0.006 %, 0.3/s | 11.1 (4.9), 0.016 %, 0.9/s |
| mako | 6.3 (2.1) | 3.2 (0.9) | 1.6 (0.9) |
| swaybg | 3.4 | 3.6 | 1.7 |
| swayidle | 0.9 | not started in nested | not started in nested |
| dbus-daemon, dbus-run-session, sh | 2.1 | 2.3 | 1.3 |

Things the numbers say, stated plainly:

* The **Python session supervisor wakes exactly 5.0 times per second** in every
  configuration (stated here as the `panel.wait(timeout=0.2)` loop of `_wait_with_idle_guard`;
  **corrected later the same day: the production login runs the live loop in
  `macrice/de/session.py`, whose tick is `serve_once`'s `select(timeout=0.2)`; the
  `panel.wait(0.2)` loop is the non-live fallback**, see "Supervisor wait: before and
  after") and is the largest idle CPU
  consumer and essentially the only wakeup source apart from RicePlate's 0.3 to 1.4/s.
  The cost is
  tiny (about 0.06 to 0.08 % of one core) but it is resident polling, which the project's
  own rule says to avoid; an event-driven wait there is a candidate change. **Not
  done at the time of this measurement and no saving was claimed**; it was done and
  measured later the same day (next section).
* labwc itself is idle (0.0 % CPU, about 0.1 wakeups/s) in every configuration.
* On the GPU window path labwc's PSS is **79 MiB instead of 25 MiB** (Pss_Anon 26 vs
  5 MiB, 11 threads vs 2). Which mappings make up the difference (Mesa/EGL driver
  libraries, GPU buffers) was **not broken down here**. This is a nested X11 client of
  the host's Mesa; a real DRM session would also map the driver, but its size was not
  measured.
* **PSS depends on how many other processes map the same shared libraries.** On the
  laptop (many processes) shared pages are divided among more mappers than inside the
  quiet container, so file-backed PSS looks smaller there for the same code
  (Python supervisor 13.9 MiB on the laptop vs 16.3 MiB in the container, same code
  and bytecode state). Pss_Anon is the host-independent part; compare that when
  comparing configurations measured in different places.
* Nested vs full (same backend): the 4.8 MiB whole-session difference is swayidle
  (0.9 MiB), a 2.4 MiB larger supervisor, a 3.1 MiB larger Mako (the full session
  configures it from the owner's notification preferences and the chime hook; not broken
  down further) and a slightly larger swaybg/labwc offset the other way. RicePlate wakes
  1.4/s in the full session against 0.3/s nested, consistent with the full session
  starting audio polling that nested previews leave off (`full_session` in
  `riceplate-wayland/src/main.rs`; not isolated by an experiment). These are different
  workloads, not a like-for-like saving.

### Interaction latency (injection to compositor output)

Measured with `components/riceplate-wayland/examples/luna_latency_probe.rs`: a real
wlr **virtual pointer** event is injected, and the region where the surface appears is
captured with **wlr-screencopy** in a tight loop until it differs from the pre-action
baseline. `latency` is injection to the `ready` event of the first capture that shows
the change; `prev_clean` (in the JSON) is the last capture that did not, so the true
value lies in between. **Resolution is one output frame** (refresh 60 Hz: headless 16.2 ms
per capture, x11 window 16.7 ms, Start trials 17.4 to 17.9 ms). This is *not* photon
latency: no display scanout, panel response or input-device time. Real windows: the
hover trials use a real `foot` window.

| action | headless-full | headless-nested | x11-nested (GPU) |
| --- | --- | --- | --- |
| **open Start** (click Start button), median of all trials (n = 50 each) | **31.1 ms** (pooled 14.2 to 49.8, p90 32.3; per-run medians 31.0 to 31.2) | 43.6 ms (13.8 to 63.5, p90 48.2; per-run 31.3 to 45.7, **noisy**) | 43.5 ms (29.0 to 75.9, p90 61.9; per-run 36.2 to 58.4, **noisy**) |
| **open tray volume popup** (click icon), n = 50 | **16.0 ms** (15.0 to 17.3, p90 16.4) | 15.5 ms (14.1 to 19.1, p90 16.8) | 15.8 ms (12.7 to 19.3, p90 17.6) |
| **taskbar hover card** (move onto a task button), n = 40 | 520.4 ms (504.8 to 522.5, p90 521.3) | 518.8 ms (517.0 to 522.4) | 515.6 ms (513.9 to 517.2) |

How to read them:

* **Tray popup:** the popup was visible in the first capture after the click in 150 of
  150 trials, i.e. within one output frame (at most about 17 ms); the exact value
  cannot be resolved below one frame.
* **Hover card:** 500 ms of this is the card's deliberate hover delay (a one-shot
  timer); the render cost after it is about 15 to 20 ms.
* **Start:** the first change shows up in the first frame (14 to 16 ms) in only 9 of 50
  (headless-full), 8 of 50 (headless-nested) and 0 of 50 (x11) trials; the typical
  case is the second or third frame (31 to 49 ms). **The Start numbers depend on the
  host:** all five headless-full runs gave 31 ms, but four of five headless-nested runs
  (run starts at load average 0.4 to 1.0, CPU frequency 0.9 to 1.3 GHz, CPU pressure
  0.6 to 0.85) gave 43.5 to 45.7 ms while the quiet first run gave 31.3 ms; the x11 runs
  ranged 36 to 58 ms. Treat "Start opens in about 30 to 60 ms in the first three frames
  on a busy laptop" as the honest statement; do not quote one number, and the
  nested-vs-full or pixman-vs-GPU difference is **not** established by these data.
* **The very first Start open of a session is slower and paints in two steps.** In runs
  2 to 5 trial 1 is the first Start open of that session (in run 1 the harness had
  already opened Start once to take the capture). In those four headless-full runs the
  menu frame appeared at about 29 ms and the full menu about 47 ms after the click
  (later opens: about 31 ms in one step); on the GPU window the first opens were fully
  painted at 47 to 66 ms. After that first open and close, the region did not return
  exactly to its pre-open pixels (`closed_after: false` in exactly those four trials per
  configuration; not investigated, plausibly first-use state such as a loaded
  icon or recents row).
* All latency baselines were stable (0 unstable baselines) and every popup closed
  again (`closed_after: true` apart from those four first opens per configuration).

Captures (`captures/`): only the **nested compositor's own output** was captured, with
`grim` inside the compositor started by the harness; the laptop's screen was never
captured. `x11-nested-idle.png`, `x11-nested-start-open.png`,
`x11-nested-tray-volume-open.png` (laptop window; the Start header shows the account
name of the private temporary session) and `headless-full-taskbar-hover-card.png`
(container; the volume popup says "Audio service unavailable" because the private
runtime directory has no PipeWire: the honest unavailable state, not a fault).

### XFCE comparison (read only, `luna-perf-xfce-readonly.json`)

The owner's running XFCE session was sampled **read only** from `/proc` (`smaps_rollup`,
`schedstat`; nothing was signalled, restarted or written), 5 windows of 30 s. Process
set: the current user's XFCE shell helpers by name plus Xorg (14 processes: Xorg, plank
(dock, a user addition), xfwm4, tracker-miner-fs, nm-applet, blueman-applet,
xfce4-notifyd, xfce4-session, xfce4-power-manager, xfsettingsd, xfdesktop, polkit agent,
at-spi); this session has no xfce4-panel.

* PSS, whole set: **73.7 MiB** (all five windows identical to 0.1 MiB; Pss_Anon 55.1 MiB);
  Xorg 16.3, plank 12.3, xfwm4 8.3, tracker-miner-fs 7.5, nm-applet 7.5, the other eight
  21.8 MiB.
* CPU, whole set: **0.50 % of one core** (Xorg 0.36 %, xfwm4 0.06 %, plank 0.05 %).

**This is not a Luna-versus-XFCE ranking** and no saving can be read from it: the XFCE
numbers are a long-running, in-use, customised session (days of uptime, applications
open, a dock and an indexer the owner added) including the X server, whereas the Luna
sets above are a fresh, isolated session with fewer services (no polkit agent, tray
helpers, UPower or NetworkManager access, audio) and the nested one runs on top of the
host's X server, which is not counted in it. The Luna session with the GPU renderer
(108.7 MiB) is **larger** than this XFCE helper set (73.7 MiB); the pixman headless
sessions (62 to 67 MiB) are in the same range. The honest takeaway is only that both are
a few tens of MiB and far below 1 % of a core when idle.

## Supervisor wait: before and after (7 December 2026, later)

The Python supervisor's 5.0 wakeups per second were replaced by an event-driven wait
(`macrice/de/supervisor_wait.py`, commit `8362fc14`; design and the list of reasons the old tick
woke the loop are in roadmap audit item 19). Measured with the same harness, same
conditions as `headless-full` above (clean `rbci` root, headless pixman, full login path,
`--settle 10 --window 30`, 5 runs per series), **two series per side, interleaved**
(before, after, before, after) from two writable checkouts that differ only in the
supervisor change (before = `1b8156b5`, after = `8362fc14`), the **same
`riceplate-native` binary** copied into both (SHA-256 prefix `9f8c5f5e`; not the binary of the
tables above, which was `c2b9aa11`, so compare before and after of this section with each
other, not with the earlier tables). `--no-interaction`: no latency trials (the probe was
replaced by an empty stub that is never run). Host as above: `powerprofilesctl` `balanced`,
governor powersave, not changed; the owner's session was running (load average at run starts 0.0
to 0.6). Data: `supervisor-wait/{before,after}-{1,2}.json`; `supervisor-wait/summarize.py`
prints the table below from them.

| median (min to max) of 5 runs | before, series 1 | before, series 2 | after, series 1 | after, series 2 |
| --- | --- | --- | --- | --- |
| **supervisor wakeups/s** | **4.99 (4.99 to 4.99)** | 4.99 (4.99 to 4.99) | **0.00 (0.00 to 0.00)** | 0.00 (0.00 to 0.00) |
| supervisor CPU, % of one core (schedstat) | 0.065 (0.063 to 0.066) | 0.064 (0.062 to 0.066) | 0.000 (0.000 to 0.000) | 0.000 (0.000 to 0.000) |
| whole session wakeups/s (10 procs) | 5.86 (5.85 to 6.02) | 5.86 (5.85 to 5.92) | 1.50 (1.50 to 1.53) | 1.50 (1.50 to 1.50) |
| whole session CPU, % of one core | 0.084 (0.081 to 0.098) | 0.082 (0.081 to 0.085) | 0.033 (0.029 to 0.038) | 0.034 (0.028 to 0.039) |
| supervisor PSS / Pss_Anon, MiB | 18.7 / 14.4 | 18.7 / 14.4 | 19.0 / 14.6 | 19.0 / 14.6 |
| whole session PSS, MiB | 67.0 (66.8 to 67.1) | 67.0 (66.9 to 67.2) | 67.3 (67.0 to 67.6) | 67.3 (67.1 to 67.5) |
| taskbar painted, s | 1.087 (1.051 to 1.101) | 1.086 (1.049 to 1.091) | 1.091 (1.080 to 1.111) | 1.100 (1.075 to 1.119) |

* What was measured: in a 30 s idle window after the session settled, the supervisor
  made no voluntary context switch at all (0.00 per second, in 10 of 10 runs) where it
  made 4.99 per second before; its schedstat CPU is below the table's resolution (0.000 %)
  where it was 0.064 to 0.065 %. Whole-session idle CPU fell from about 0.083 % to about
  0.034 % of one core (about 0.05 points of one core); what remains is mostly RicePlate
  (1.2 to 1.4 wakeups per second, unchanged) and labwc. Series agree within about 0.003.
* **A 150 s window** (`supervisor-wait/after-long.json`, one run): the supervisor made
  0.01 wakeups per second, i.e. about two in 150 s, which is the 60 s safety backstop (it
  is not a poll); the 30 s windows above are too short to show it.
* **Cost: about +0.3 MiB PSS** (+0.2 MiB Pss_Anon) in the supervisor (the epoll set,
  the wakeup pipe and, for the full session, `ctypes` for the clock timer), whole session
  67.0 to 67.3 MiB. Start-up time is unchanged within the noise (taskbar painted 1.09 to
  1.10 s against 1.09 s).
* These are headless pixman, container, CPU-schedstat and context-switch numbers. They
  say nothing about battery or package power (a context switch is not a measured joule);
  **no energy saving is claimed**. They do not include the laptop GPU window path or a
  bare-metal login, which were not re-measured.
* Not measured: whether the kernel really wakes the clock timer on a suspend/resume of
  the laptop (the unit tests use a stand-in for the kernel; see item 19); the Waybar-only
  output watcher against real monitor hotplug (covered by a unit test with a real pipe,
  not by a smoke).

## What was NOT measured

* Battery drain or power draw (no power meter; only AC/battery state is recorded), and
  the effect of Luna vs XFCE on battery life.
* A **bare-metal full-login Luna session** (DRM/KMS scanout, vsync, real-display frame
  pacing, a second output, HiDPI/fractional scale), and the display manager, greeter,
  logind or login-to-desktop time.
* Photon / input-device latency (these are injection-to-compositor-output values at
  one-frame resolution), latency under CPU load, or latency of any other action.
* **Cold** startup: the page cache was warm in every run (no cache dropping).
* Real service state: the isolated sessions have no PipeWire, no NetworkManager/UPower
  access, no Bluetooth, no polkit agent and no autostart entries, so the helper set of a
  real laptop login (and its PSS/CPU) is larger than any set above. Mint's own
  autostart list on this host adds about 20 entries (see below); they were disabled.
* Resident cost while applications are open, long-running growth (30 s windows only; the
  soak harness is still headless and not in any workflow), idle suspend/lock paths.
* Per-mapping breakdown of the GPU window's labwc memory; XFCE startup or latency
  (the XFCE side was only sampled at rest).
* Wakeups are voluntary context switches, a proxy: they do not count timers that wake
  the CPU package, and threads that exit mid-window are not counted.

## Pitfalls found (kept so the next run does not repeat them)

* **Python bytecode cache.** A first container series ran from a read-only checkout
  with `python3 -B`, so every module was recompiled at every session start. That series
  (discarded, not committed) showed a supervisor of 31.3 MiB (Pss_Anon 27 MiB) and a
  1.31 s first frame; the same session with a warm cache is 18.7 MiB and 1.09 s. Run
  from a **writable** checkout after one warm-up run; the JSON records
  `host.python_bytecode_cache_present` (true for every kept container run; the laptop
  runs used the worktree's existing cache).
* **Tooltips contaminate baselines.** The tray icon's hover tooltip sits above the icon
  and appears while the pointer rests there (a first version of the tray trial measured
  the tooltip vanishing, not the popup opening); the tray region therefore starts to the
  right of the icon. The tray popup is dismissed by a click in the transparent part of its
  own surface (as the existing smokes do), not by a click far away or on the icon.
* **Nested sessions need the launcher's own private bus** to start Mako. The first
  nested series wrapped the launcher in `dbus-run-session` (Mako absent, 3 to 6 MiB
  less); it was discarded and re-run without the wrapper.
* A harness-development session run on the host with autostart still enabled (a few
  single runs, under a minute each, in a private temporary HOME, headless) started
  about 20 Mint autostart entries (Mint Welcome, KDE Connect daemon, nm-tray,
  touchegg, ...) and an Xwayland (about 58 MiB PSS alone). Autostart was then
  disabled for all kept runs, and those debug sessions are not part of the data. The
  laptop's real autostart set would add to the idle numbers on a real login.

## Reproduce

```sh
# build (host, fresh release binaries)
cd components/riceplate-wayland
cargo build --release --locked --bins --example luna_latency_probe --example wayland_pointer_click

# headless, in the clean nspawn root, writable checkout after one warm-up run:
sudo systemd-nspawn -a -q -D /var/lib/machines/rbci --resolv-conf=bind-host \
    --bind=<checkout>:/work/repo --bind=<outdir>:/out --bind=/dev/dri \
    bash -c "umask 022; runuser -u rbdev -- sh -c 'cd /work/repo && \
      python3 scripts/measure_luna_perf.py --backend headless --session full \
      --runs 5 --settle 10 --window 30 --trials 10 --out /out/headless-full.json --keep /out/logs'"
#   (--session nested for headless-nested; add --no-interaction for the wakeups series)

# nested on the laptop display (DISPLAY and XAUTHORITY set, WAYLAND_DISPLAY unset):
python3 scripts/measure_luna_perf.py --backend x11 --session nested --runs 5 \
    --settle 10 --window 30 --trials 10 --out x11-nested.json --keep logs

# read-only sample of the running XFCE session helpers:
python3 scripts/measure_luna_perf.py --xfce-readonly --runs 5 --window 30 --out xfce.json
```

Provenance: the main series ran from commits `9b12c337` (container) and `531a2431`
(laptop; later commits only added the bytecode-cache field and the wakeup counters),
the wakeups series from `d9877dd1`, all with the same release binaries
(`riceplate-native` SHA-256 `c2b9aa11...0fb5`, probe `6331e909...47b1`, both in the JSON
`host` block). Binaries were built on the laptop from the same sources
(`cargo build --release --locked`), not in the container. `scripts/measure_luna_perf.py`,
`components/riceplate-wayland/examples/luna_latency_probe.rs` and
`tests/test_measure_luna_perf.py` are the harness; `scripts/measure_luna_startup.py`
(6 December) is unchanged and is imported for session control.
