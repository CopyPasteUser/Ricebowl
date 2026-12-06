# Luna session startup, idle CPU and PSS: headless measurement (6 December 2026)

**These are headless numbers, not laptop numbers.** The session ran under
wlroots' headless backend with the pixman software renderer: no GPU, no real
display, no battery, no real Wi-Fi/Bluetooth/audio state. Other work was
running on the same machine (load average 1.7 / 3.3 / 3.6 over 1 / 5 / 15
minutes when the batch started, see the JSON). Nothing here was measured on the laptop as a user
session. The one number file is `luna-startup-headless.json`; nothing in the
README or roadmap may claim more than it contains.

## How it was produced

```sh
# in the clean Ubuntu 24.04 container (systemd-nspawn root rbci), as the
# unprivileged user, from a clone of commit 30d604a8 with riceplate-native
# release-built from the same sources (cargo build --locked --release):
python3 scripts/measure_luna_startup.py --runs 5 --settle 10 --window 20 \
    --out luna-startup-headless.json
```

Per run the script starts the real full-login command (`launcher.py de start
--panel native --recipe xp-luna-columns` under `dbus-run-session`, labwc
0.7.1) on a disposable HOME/XDG tree and records:

* time from just before the launcher is spawned to labwc's Wayland socket,
  to RicePlate's private Luna IPC socket, and to the first `grim` capture whose
  bottom strip is mostly taskbar blue (polled every 0.1 s);
* after a 10 s settle, over a 20 s window: CPU time of every process of the
  session (descendants of the launcher, its session, and every process carrying
  the run's private `XDG_RUNTIME_DIR`, because labwc starts its startup
  command with fork+setsid+fork), and their PSS from `smaps_rollup`, five
  samples per run.

The script stops only what it started (`labwc --exit`, then its own process
group) and deletes its temporary directory; every run's teardown was clean.

## Result (5 runs, all ready; exact values and per-process rows are in the JSON)

| metric | min | median | max |
| --- | --- | --- | --- |
| labwc socket | 0.162 s | 0.182 s | 0.208 s |
| RicePlate IPC socket | 1.163 s | 1.184 s | 1.230 s |
| painted taskbar seen | 1.204 s | 1.212 s | 1.285 s |
| idle CPU, whole session | 0.0 % | 0.1 % | 0.1 % of one core |
| settled PSS, whole session (12 processes) | 70800 KiB | 71031 KiB | 71183 KiB |

Idle CPU is below the resolution of the tick counters (about 0.05 %), so read
it as "under about 0.1 % of one core", not as an exact value. The largest PSS
rows in a run were labwc (about 24 MB), the Python session supervisor (about
19 MB), riceplate-native (about 12 MB) and mako (about 6 MB).

## Not covered

Real display or GPU rendering and frame timing; interaction latency; the
laptop; a display manager or greeter; state-dependent popups (the container
has no NetworkManager, WirePlumber or battery, so nm-applet-style helpers and
the tray list are not representative); a different compositor version (labwc
0.7.1 stock, not the 0.7.2 pin). The binary was built in the container from
the same Rust sources as the commit; its SHA-256 is in the JSON. Treat the
numbers as a harness check and a regression baseline for this container only.
