#!/usr/bin/env python3
"""Publish the native Wayland gallery (screenshots/wayland) from REAL local runs.

Every image is a plain `grim` frame of a headless labwc compositor running the real
native riceplate-native binary and real clients (RiceSpice, RicePop with a real Mako
1.11, Rice Creator, foot, Thunar). Nothing is drawn, composited or retouched. The only
image operations are RGB conversion, an optional plain rectangular crop (recorded) and
WebP encoding (quality 83). A provenance JSON records, per image, the source PNG and its
SHA-256, the script and exact command that produced it, rice, size, scale and capture
time (mtime of the source PNG), plus the git SHA and labwc version of the run.

Source directories come from the KEEP hooks of the smokes (see SOURCES below); the
`--source KEY=DIR` options say where each one was kept. Example:

    python3 scripts/publish_wayland_gallery.py --commit <40-hex> \
        --source native=/path/dist/riceplate-native-preview --source sg2=/path/sg2 ...

`tests/test_wayland_gallery.py` checks that screenshots/wayland/README.md, the files and
the provenance agree and that every published frame is non-blank.
"""
from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

from PIL import Image, ImageStat

DATE = "20261128"
QUALITY = 83
PROVENANCE = f"gallery-{DATE}-provenance.json"
ENVIRONMENT = {"backend": "headless", "compositor": "labwc", "renderer": "pixman",
               "native_surface": "riceplate-native",
               "hardware": "none (headless compositor with virtual input, not a physical device)"}

_ENV = "env XDG_RUNTIME_DIR= "
_MAKO = "PATH=<mako-1.11.0-build>:$PATH "
# key -> (script, exact command, which labwc)
SOURCES = {
    "native": ("scripts/smoke_riceplate_native.sh",
               _ENV + "dbus-run-session -- sh scripts/smoke_riceplate_native.sh", "system"),
    "sg1i": ("scripts/smoke_sg1_interaction_labwc.sh",
             _ENV + 'SG1I_STAGES="notices outputs" SG1I_KEEP_DIR=<dir> '
             "dbus-run-session -- sh scripts/smoke_sg1_interaction_labwc.sh", "system"),
    "sg2": ("scripts/smoke_sg2_settings_gui_labwc.sh",
            _ENV + "SG2G_KEEP_DIR=<dir> dbus-run-session -- sh scripts/smoke_sg2_settings_gui_labwc.sh",
            "system"),
    "sg3": ("scripts/smoke_sg3_ricepop_native_labwc.sh",
            _ENV + _MAKO + "SG3_KEEP_DIR=<dir> dbus-run-session -- "
            "sh scripts/smoke_sg3_ricepop_native_labwc.sh luna", "system"),
    "sg3de": ("scripts/smoke_sg3_ricepop_native_labwc.sh",
              _ENV + _MAKO + "SG3_KEEP_DIR=<dir> dbus-run-session -- "
              "sh scripts/smoke_sg3_ricepop_native_labwc.sh luna-de", "system"),
    "sg5": ("scripts/smoke_luna_atspi.sh",
            "RB_PATH_PREFIX=/opt/labwc-sg5 " + _ENV + "SG5_KEEP_DIR=<dir> "
            "dbus-run-session -- sh scripts/smoke_luna_atspi.sh", "sg5"),
    "sg4i": ("scripts/smoke_sg4_imported_rices_labwc.sh",
             _ENV + "SG4_KEEP_DIR=<dir> dbus-run-session -- sh scripts/smoke_sg4_imported_rices_labwc.sh",
             "system"),
    "sg4g": ("scripts/smoke_sg4_creator_gui_roundtrip_labwc.sh",
             _ENV + "SG4G_KEEP_DIR=<dir> dbus-run-session -- "
             "sh scripts/smoke_sg4_creator_gui_roundtrip_labwc.sh", "system"),
    "creatorgtk": ("scripts/smoke_creator_gui_labwc.sh",
                   _ENV + "dbus-run-session -- sh scripts/smoke_creator_gui_labwc.sh <dir>", "system"),
    "windows": ("scripts/capture_wayland_windows_gallery.sh",
                _ENV + "sh scripts/capture_wayland_windows_gallery.sh <luna|chrome> <dir>", "system"),
    "creatorex": ("scripts/verify_wayland_creator_examples.py",
                  _ENV + "python3 -m scripts.verify_wayland_creator_examples --output-dir <dir>",
                  "system"),
    "lunachrome": ("scripts/smoke_luna_window_chrome.sh",
                   _ENV + "sh scripts/smoke_luna_window_chrome.sh <dir>", "system"),
}

DIALOG = (459, 248, 907, 480)   # exact Run dialog bounds in the 1366x768 SG5 frames
# (preview name, source key, source PNG, crop or None, rice, scale, what the frame shows)
GALLERY = [
    # --- XP Luna desktop, Start menu and popups ------------------------------------
    ("luna-desktop", "native", "xp-luna-columns-1366x768.png", None, "xp-luna-columns", 1.0,
     "XP Luna desktop: icons, wallpaper, Start button, quick-launch, task area and tray"),
    ("luna-start-menu", "native", "xp-luna-columns-menu-1366x768.png", None, "xp-luna-columns", 1.0,
     "XP Luna two-column Start menu"),
    ("luna-all-programs", "native", "xp-luna-pointer-programs-1024x768.png", None,
     "xp-luna-columns", 1.0, "All Programs page opened with virtual pointer input (1024x768 output)"),
    ("luna-start-find", "native", "xp-luna-pointer-find-1024x768.png", None, "xp-luna-columns", 1.0,
     "Start menu Find page opened with virtual pointer input (1024x768 output)"),
    ("luna-start-saved", "native", "xp-luna-pointer-saved-pinned-1024x768.png", None,
     "xp-luna-columns", 1.0, "Saved page after pinning an action with a right click (1024x768 output)"),
    ("luna-calendar", "native", "xp-luna-columns-calendar.png", None, "xp-luna-columns", 1.0,
     "Taskbar calendar popup, November 2026"),
    ("luna-tray-popup", "native", "xp-luna-tray-real-open.png", None, "xp-luna-columns", 1.0,
     "Tray clock popup (Adjust Date/Time, Taskbar Properties)"),
    ("luna-shortcut-context", "native", "xp-luna-shortcut-context.png", None, "xp-luna-columns", 1.0,
     "Context menu of the Recycle Bin desktop shortcut"),
    ("luna-shortcut-properties", "native", "xp-luna-shortcut-properties.png", None,
     "xp-luna-columns", 1.0, "Read-only shortcut Properties dialog"),
    ("luna-help-support", "native", "xp-luna-parity-help.png", None, "xp-luna-columns", 1.0,
     "Help and Support dialog"),
    ("luna-run-dialog", "native", "xp-luna-parity-run-typed.png", None, "xp-luna-columns", 1.0,
     "Native Run dialog with text typed through a virtual keyboard"),
    ("luna-start-menu-scale-125", "native", "xp-luna-columns-menu-scale-125.png", None,
     "xp-luna-columns", 1.25, "Start menu on a 1.25 fractional output scale"),
    ("luna-window-frame-default", "lunachrome", "xp-luna-window-default.png", None,
     "xp-luna-columns", 1.0, "Two foot windows under the classic rice: default labwc server-side frame"),
    ("luna-window-frame-luna", "lunachrome", "xp-luna-window-chrome.png", None,
     "xp-luna-columns", 1.0, "Same windows after a live switch to XP Luna: private RiceBowl-Luna "
     "labwc theme (flat 28 px title, original buttons; labwc 0.7.x has no title gradient)"),
    # --- XDG file desktop -------------------------------------------------------------
    ("luna-file-desktop-before", "native", "xdg-before.png", None, "xp-luna-columns", 1.0,
     "Desktop icons before an external file is created (CI fixture: no wallpaper)"),
    ("luna-file-desktop-live", "native", "xdg-created.png", None, "xp-luna-columns", 1.0,
     "A file created outside RiceBowl appears live (inotify)"),
    ("luna-file-desktop-selected", "native", "xdg-selected.png", None, "xp-luna-columns", 1.0,
     "File icon selected with the pointer"),
    ("luna-file-desktop-folder", "native", "xdg-folder.png", None, "xp-luna-columns", 1.0,
     "A new real folder shown on the desktop"),
    # --- Chrome ---------------------------------------------------------------------
    ("chrome-launcher", "native", "creator-output-matrix/chrome-first-open.png", None, "chrome", 1.0,
     "Chrome rice: Apps launcher (real fuzzel) opened from the bottom bar; the recipe sets no wallpaper"),
    ("chrome-taskbar-windows", "windows", "chrome-windows-apps.png", None, "chrome", 1.0,
     "Chrome rice: real foot and Thunar windows listed in the bottom bar"),
    ("luna-taskbar-windows", "windows", "luna-windows-apps.png", None, "xp-luna-columns", 1.0,
     "XP Luna: real foot and Thunar windows listed as task buttons"),
    # --- SG1 visible failure notices, multi-output --------------------------------------
    ("chrome-failure-notice", "sg1i", "notice-now.png", None, "chrome", 1.0,
     "Chrome rice: visible failure notice ('Tray / App did not respond') after a refused tray item"),
    ("luna-run-failure", "sg1i", "notice-run-refused.png", None, "xp-luna-columns", 1.0,
     "XP Luna Run dialog keeping its error line when a program is missing or denied"),
    ("luna-multi-output-first", "sg1i", "o1-menu.png", None, "xp-luna-columns", 1.0,
     "Two outputs, first output: Start menu open"),
    ("luna-multi-output-second", "sg1i", "o2-menu.png", None, "xp-luna-columns", 1.0,
     "Two outputs, second output: Start menu open"),
    # --- RiceSpice settings --------------------------------------------------------------
    ("settings-network-denied", "sg2", "network-denied.png", (0, 0, 810, 584), "n/a", 1.0,
     "RiceSpice Network page: provider denied the change, status line says nothing was changed"),
    ("settings-sound-unavailable", "sg2", "audio-unavailable.png", (0, 0, 810, 584), "n/a", 1.0,
     "RiceSpice Sound page: PulseAudio unavailable, no fake devices listed"),
    ("settings-bluetooth-unavailable", "sg2", "bluetooth-unavailable.png", (0, 0, 810, 584), "n/a", 1.0,
     "RiceSpice Bluetooth page: BlueZ not running"),
    ("settings-luna-control-panel-busy", "sg2", "taskbar-busy.png", (0, 0, 960, 660), "xp-luna-columns",
     1.0, "Luna-styled Control Panel, Taskbar page while a provider call is pending"),
    # --- RicePop ---------------------------------------------------------------------------
    ("ricepop-luna-inbox", "sg3", "full-osd-luna-over-inbox.png", None, "xp-luna-columns", 1.0,
     "Native RicePop inbox with three live notifications (real Mako 1.11) and a volume OSD"),
    ("ricepop-luna-volume-osd", "sg3", "full-osd-luna-v80.png", None, "xp-luna-columns", 1.0,
     "Volume OSD at 80%"),
    ("ricepop-luna-brightness-osd", "sg3", "full-osd-luna-b30.png", None, "xp-luna-columns", 1.0,
     "Brightness OSD at 30%"),
    ("ricepop-luna-de-inbox", "sg3de", "full-popup-de-list.png", None, "xp-luna-columns", 1.0,
     "German inbox (luna-de): Benachrichtigungen, Aktiv, Frueher"),
    ("ricepop-luna-de-detail", "sg3de", "full-popup-de-detail.png", None, "xp-luna-columns", 1.0,
     "German notification detail with Aktionen"),
    ("ricepop-luna-de-osd", "sg3de", "full-osd-luna-de80.png", None, "xp-luna-columns", 1.0,
     "German volume OSD (Lautstaerke)"),
    ("ricepop-luna-rtl-arabic", "sg3", "full-popup-bidi-rtl.png", None, "xp-luna-columns", 1.0,
     "Arabic-first notification summary right-aligned in the inbox row"),
    ("ricepop-luna-rtl-hebrew", "sg3", "full-popup-bidi-hebrew.png", None, "xp-luna-columns", 1.0,
     "Hebrew notification summary right-aligned in the inbox row"),
    # --- Native Run field (SG5) -------------------------------------------------------------
    ("run-field-hindi", "sg5", "full-positive-hindi-script.png", DIALOG, "xp-luna-columns", 1.0,
     "Run field showing Hindi text (system-font fallback)"),
    ("run-field-cjk", "sg5", "full-positive-cjk-script.png", DIALOG, "xp-luna-columns", 1.0,
     "Run field showing CJK text"),
    ("run-field-arabic-rtl", "sg5", "full-bidi-arabic-home.png", DIALOG, "xp-luna-columns", 1.0,
     "Run field with Arabic text: right-aligned, caret at the logical start"),
    ("run-field-hebrew-rtl", "sg5", "full-bidi-hebrew-home.png", DIALOG, "xp-luna-columns", 1.0,
     "Run field with Hebrew text: right-aligned, caret at the logical start"),
    # --- Rice Creator, imported rices, compact ---------------------------------------------------
    ("creator-gtk-heritage-composer", "creatorgtk", "heritage-composer-gtk-labwc.png", None, "n/a", 1.0,
     "Rice Creator (GTK) under labwc with Heritage Composer focused by keyboard (1600x900 output)"),
    ("creator-gtk-live-apply-unavailable", "sg4g", "apply-unavailable-after.png", None, "n/a", 1.0,
     "Rice Creator: live apply reports 'No responsive RiceBowl live Wayland supervisor'"),
    ("heritage-composer-applied", "sg4i", "apply-heritage-composer-applied.png", None,
     "heritage-composer-v10", 1.0, "Imported Heritage Composer rice applied"),
    ("heritage-composer-menu", "sg4i", "apply-heritage-composer-menu.png", None,
     "heritage-composer-v10", 1.0, "Heritage Composer launcher menu open"),
    ("orbit-composer-applied", "sg4i", "apply-orbit-composer-applied.png", None,
     "orbit-composer-v10", 1.0, "Imported Orbit Composer rice applied"),
    ("orbit-composer-menu", "sg4i", "apply-orbit-composer-menu.png", None,
     "orbit-composer-v10", 1.0, "Orbit Composer launcher menu open"),
    ("orbit-composer-failure", "sg4i", "orbit-composer-failure.png", None, "orbit-composer-v10", 1.0,
     "Orbit Composer: visible 'Command / Could not run' failure notice"),
    ("orbit-composer-compact-640x480", "sg4i", "orbit-composer-compact-menu.png", None,
     "orbit-composer-v10", 1.0, "Compact 640x480 output: recipe compact layout with the menu open"),
    ("heritage-composer-compact-640x480", "sg4i", "heritage-composer-compact-menu.png", None,
     "heritage-composer-v10", 1.0, "Compact 640x480 output: Heritage Composer with the menu open"),
    ("orbit-studio", "creatorex", "orbit-studio-v10-1366x768-scale-1-0.png", None, "orbit-studio-v10", 1.0,
     "Orbit Studio example rice"),
    ("heritage-modern", "creatorex", "heritage-modern-v10-1366x768-scale-1-0.png", None,
     "heritage-modern-v10", 1.0, "Heritage Modern example rice"),
]
NAMES = [f"{item[0]}-{DATE}.webp" for item in GALLERY]


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def labwc_version(binary: str) -> str:
    try:
        return subprocess.run([binary, "--version"], capture_output=True, text=True,
                              timeout=10, check=True).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return "unknown"


def publish(sources: dict[str, Path], destination: Path, *, commit: str, tree_note: str) -> dict:
    if not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise ValueError("A full 40-character commit SHA is required")
    versions = {"system": labwc_version("labwc"),
                "sg5": labwc_version("/opt/labwc-sg5/labwc")}
    records = []
    with tempfile.TemporaryDirectory(prefix=".gallery-", dir=destination) as temporary:
        stage = Path(temporary)
        for name, key, filename, crop, rice, scale, shows in GALLERY:
            if key not in sources:
                raise ValueError(f"Missing --source {key}=DIR")
            path = sources[key] / filename
            if path.is_symlink() or not path.is_file():
                raise ValueError(f"Missing or unsafe source PNG: {key}/{filename}")
            raw = path.read_bytes()
            if not (4_000 < len(raw) < 12_000_000 and raw.startswith(b"\x89PNG\r\n\x1a\n")):
                raise ValueError(f"Invalid PNG: {key}/{filename}")
            with Image.open(path) as source:
                rgb = source.convert("RGB")
            full_size = list(rgb.size)
            if crop:
                rgb = rgb.crop(crop)
            if max(ImageStat.Stat(rgb.resize((32, 18))).stddev) < 8:
                raise ValueError(f"Screenshot appears blank: {key}/{filename}")
            target = f"{name}-{DATE}.webp"
            rgb.save(stage / target, format="WEBP", quality=QUALITY, method=6)
            script, command, which = SOURCES[key]
            records.append({
                "preview": target, "source_key": key, "source": filename,
                "source_sha256": sha256(raw), "preview_sha256": sha256((stage / target).read_bytes()),
                "source_size": full_size, "size": list(rgb.size),
                "crop": list(crop) if crop else None, "downscaled": False,
                "rice": rice, "scale": scale, "script": script, "command": command,
                "labwc": versions[which],
                "captured_utc": datetime.datetime.fromtimestamp(
                    path.stat().st_mtime, datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "shows": shows,
            })
        provenance = {
            "source_commit": commit, "working_tree": tree_note,
            "environment": dict(ENVIRONMENT, labwc=versions["system"],
                                labwc_sg5_ime_build=versions["sg5"]),
            "note": ("Real grim frames of headless labwc runs; no drawing, retouching or "
                     "compositing. Only RGB conversion, the listed plain crop and WebP "
                     "encoding were applied. Not physical-hardware evidence."),
            "images": records,
        }
        (stage / PROVENANCE).write_text(json.dumps(provenance, indent=2, sort_keys=True) + "\n",
                                        encoding="utf-8")
        for item in records:
            os.replace(stage / item["preview"], destination / item["preview"])
        os.replace(stage / PROVENANCE, destination / PROVENANCE)
    return provenance


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--source", action="append", default=[], metavar="KEY=DIR",
                        help="where a smoke kept its frames; keys: " + ", ".join(SOURCES))
    parser.add_argument("--destination", default=Path("screenshots/wayland"), type=Path)
    parser.add_argument("--commit", required=True, help="full git SHA the run was built from")
    parser.add_argument("--tree-note", default="clean")
    args = parser.parse_args()
    sources = {}
    for item in args.source:
        key, _, directory = item.partition("=")
        if key not in SOURCES or not directory:
            parser.error(f"Bad --source {item}")
        sources[key] = Path(directory).resolve()
    result = publish(sources, args.destination, commit=args.commit, tree_note=args.tree_note)
    print(f"Published {len(result['images'])} native screenshots from {result['source_commit']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
