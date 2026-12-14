# Meridian RAM-Optimierungen — Reproduzierbare Anleitung

Diese Anleitung dokumentiert alle auf dem ThinkPad X1 Yoga 2nd (Linux Mint 22 / Ubuntu Noble, `labwc 0.7.4`) sicher verifizierten RAM-Optimierungen für die Meridian-Wayland-Sitzung, inklusive Konfigurationsdateien, Messwerten (`/proc/*/smaps_rollup`) und Rollback-Befehlen.

**Zielwert:** Sitzung + Systemdienste unter **300 MiB PSS** (ohne Nutzerprogramme).  
**Verifizierter sicherer Stand:** **~183 MiB PSS** (Sitzung **107,7 MiB** + System **75,4 MiB**, nach Neustart mit `foot` + `riceplate-native --wallpaper`).

---

## 1. RiceBowl-Shell & Sitzung (im Repo verankert)

1. **Rust-Supervisor (`riceplate-native --supervise-session`):**
   - Ersetzt den residenten Python-Supervisor (`launcher.py de shell`, ~16,2 MiB PSS) durch `1,6–1,7 MiB` PSS.
   - Rollback: `RICEBOWL_DE_SUPERVISOR=python` setzen.
2. **Natives Wallpaper (`riceplate-native --wallpaper` mit `wp_viewporter`):**
   - Rendert `1280×720` `Xrgb8888` statt vollem HiDPI-Puffer (`swaybg`: 21,92 MiB SHM → `riceplate-native --wallpaper`: **3,5 MiB PSS**).
   - Implementiert in `components/riceplate-wayland/src/wallpaper_layer.rs` und `macrice/de/rust_supervisor.py`.
   - Rollback: `RICEBOWL_WALLPAPER_BACKEND=swaybg` setzen.
3. **Standard-Terminal `foot` statt `xfce4-terminal`:**
   - `foot` benötigt ~17,6 MiB PSS statt ~99,7 MiB (`xfce4-terminal`).
   - Im Dock-Fallback (`components/riceplate-wayland/src/meridian_dock.rs`), `~/.config/xdg-terminals.list` (`org.codeberg.dnkl.foot.desktop`) und `~/.config/ricebowl/meridian-dock.json`.
4. **Xwayland nur bei Bedarf & Portale lazy:**
   - `MOZ_ENABLE_WAYLAND=1`, `MOZ_DBUS_REMOTE=1`, Xwayland mit `-terminate 10`, `packaging/wayland/ricebowl-portals.conf` (`GlobalShortcuts=none`, `InputCapture=none`), `color_scheme.rs` nur bei `System`-Theme.
5. **glibc-Heap & `SlotPool`-Begrenzung (`components/riceplate-wayland/src/main.rs`):**
   - `configure_glibc_lowmem()` setzt `M_MMAP_THRESHOLD=128 KiB` und `M_ARENA_MAX=2`.
   - `trim_glibc_heap()` (`malloc_trim(0)`) beim Schließen aller Meridian-Overlays (Spotlight, Control Center, Notification Drawer, Desktop-Menü, Info-Sheet).
   - Überdimensionierte Bar-`SlotPool`s werden bei `redraw` / `redraw_extra_bar` auf `2 × Frame-Größe` zurückgeschrumpft.

---

## 2. `labwc 0.7.4` & Pixman-Renderer

- `/usr/local/bin/labwc` (0.7.4) mit `onRelease="yes"` für `Super_L` und Fensterschatten.
- `WLR_RENDERER=pixman` (vermeidet GPU/Mesa-Kontext-Overhead im Compositor; `labwc` ~29,3 MiB PSS).

---

## 3. `zram0` & `journald`

- **zram-Swap:** `/dev/zram0` (`1,5 GiB`, `zstd`, Priorität `100`).
- **journald-Begrenzung** (`/etc/systemd/journald.conf.d/50-ricebowl-lowmem.conf`):
  ```ini
  [Journal]
  SystemMaxUse=64M
  SystemMaxFileSize=8M
  RuntimeMaxUse=16M
  ```
  Rollback: Datei löschen, `sudo systemctl restart systemd-journald`.

---

## 4. WirePlumber (optional, Benutzer-Ebene)

- **Kamera-Monitore deaktivieren** (`~/.config/wireplumber/main.lua.d/51-ricebowl-lowmem.lua`):
  ```lua
  v4l2_monitor.enabled = false
  libcamera_monitor.enabled = false
  ```
  *(Direkter `/dev/video*`-Zugriff bleibt funktionsfähig.)*

---

## 5. Systemdienste: deaktivierte Dienste & Sensor-Drop-ins

- **Deaktivierte Dienste:** `snapd` (inkl. Snap-Mounts), `tailscaled`, `atop`, `fwupd-refresh.timer`, `rsyslog.service` (`syslog.socket`), `syncthing`, `kerneloops`, `rpcbind`, `irqbalance`, `seatd`.
- **Sensor-Dienste ohne `--debug`:** `python3-validity.service` (`MemoryHigh=4M`) und `open-fprintd.service` (`MemoryHigh=2M`), ohne `--debug` (Sensor-Mapping in `/etc/python-validity/dbus-service.yaml` bleibt unangetastet).

---

## 6. Nicht umsetzen / Bekannte Fallen

- **Kein `sddm` → `greetd`-Wechsel auf `vt = 1`:** `greetd` auf `vt = 1` kollidiert mit `getty@tty1` und hat den grafischen Login blockiert. Bei `sddm` bleiben.
- **Keine engen `MemoryHigh`-Limits auf Netzwerk-/Hardware-Dienste:** Niedrige Limits (`2M–6M`) auf `NetworkManager.service`, `wpa_supplicant.service`, `systemd-udevd.service` oder `systemd-resolved.service` drosseln das aktive Working-Set beim Boot und brechen WLAN.

---

## 7. Messung (ohne eigene Programme)

```bash
sudo python3 -c '
import os
from pathlib import Path
rows = []
for p in Path("/proc").iterdir():
    if not p.name.isdigit(): continue
    try:
        uid = int([l.split()[1] for l in (p / "status").read_text().splitlines() if l.startswith("Uid:")][0])
        cmd = (p / "cmdline").read_bytes().replace(b"\x00", b" ").decode("utf-8", "replace")
        if any(k in cmd for k in ("antigravity", "language_server", "foot", "waterfox", "ricefield", "smaps_rollup")):
            continue
        pss = int([l.split()[1] for l in (p / "smaps_rollup").read_text().splitlines() if l.startswith("Pss:")][0])
        rows.append((uid, pss))
    except Exception:
        pass
sess = sum(pss for uid, pss in rows if uid == 1000) / 1024
sysp = sum(pss for uid, pss in rows if uid != 1000) / 1024
print(f"Session: {sess:.1f} MiB | System: {sysp:.1f} MiB | Total: {sess+sysp:.1f} MiB")
'
```
