"""Command-line entrypoint shared by the launcher, installer and GTK manager."""

from __future__ import annotations

import argparse
import json
import os
import shlex
import subprocess
import sys
from pathlib import Path

from . import __version__
from .environment import bin_home, detect, installed_components
from .installer import InstallOptions, InstallationError, install
from .themes import PRESETS, apply_preset


COMMANDS = {
    "menu": ("macmenu", "--toggle"),
    "center": ("macos-control-center-toggle",),
    "bar": ("macbar",),
    "dock": ("plank",),
}


def open_component(name: str) -> None:
    if name == "dock":
        from .plank import open_dock
        open_dock()
        return
    args = COMMANDS[name]
    executable = bin_home() / args[0]
    if not executable.is_file() or not os.access(executable, os.X_OK):
        raise InstallationError(f"{name} is not installed; run 'macrice install' first.")
    subprocess.Popen(
        [str(executable), *args[1:]],
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        close_fds=True, start_new_session=True,
    )


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="macrice", description="Manage the macOS-inspired XFCE Rice Suite"
    )
    p.add_argument("--version", action="version", version=f"MacRice {__version__}")
    commands = p.add_subparsers(dest="command")
    commands.add_parser("gui", help="Open the native GTK settings manager")
    commands.add_parser("hub", help="Open RiceBowl: discover, apply and restore desktop rices")
    commands.add_parser("creator", help="Open the offline Wayland Rice Creator (experimental)")
    commands.add_parser("preview", help="Preview the complete desktop and apply or restore its Rice")
    aero = commands.add_parser("aero-shell", help="Run or toggle the Windows 7-inspired taskbar and Start menu")
    ten_shell = commands.add_parser("windows10-shell", help="Run or quit the Windows 10-inspired taskbar and Start menu")
    ten_shell.add_argument("--quit", action="store_true")
    ten_shell.add_argument("--toggle-menu", action="store_true")
    ten_shell.add_argument("--actions", action="store_true")
    aero.add_argument("--quit", action="store_true", help="Stop the resident Aero taskbar")
    aero.add_argument("--toggle-menu", action="store_true")
    aero.add_argument("--control", action="store_true", help="Toggle the Aero Control Panel")
    for key in ("winxp", "winclassic", "chromeos", "frutiger"):
        shell = commands.add_parser(f"{key}-shell", help=f"Run or toggle the {key} taskbar and launcher")
        shell.add_argument("--quit", action="store_true")
        shell.add_argument("--toggle-menu", action="store_true")
        shell.add_argument("--control", action="store_true")
        if key == "frutiger":
            trace = shell.add_mutually_exclusive_group()
            trace.add_argument("--trace-actions", action="store_true",
                               help="Record only fixed Frutiger UI click/outcome labels to a private bounded file")
            trace.add_argument("--trace-stop", action="store_true", help="Stop Frutiger UI evidence recording")
            trace.add_argument("--trace-path", action="store_true", help="Print evidence file location without running the shell")
    commands.add_parser("session-sync", help="Reconcile active rice after XFCE autostart")
    de = commands.add_parser("de", help="Inspect experimental RiceBowl Wayland desktop prerequisites")
    de.add_argument("action", choices=(
        "check", "acceptance", "reliability", "integration-health", "start", "shell", "catalog", "fonts", "creator-api", "creator-history", "creator-schema", "creator-snapshot", "creator-recovery", "creator-recover", "review", "creator-parity", "draft-check", "draft-edit", "visual-compare",
        "visual-baseline",
        "capture", "shot", "clip", "emoji", "share-nearby", "lock", "render", "render-matrix", "render-matrix-inspect",
        "creator-status", "creator-stage", "creator-rollback",
        "creator-live-status", "creator-live-apply", "creator-live-restore", "creator-live-recovery",
        "display-refresh", "display-confirm",
        "pack-export", "pack-inspect", "pack-preflight", "pack-import", "pack-recover", "asset-import", "notifications", "notifications-owned", "notification-dismiss",
        "notification-invoke", "notification-dnd", "notification-card", "notification-clear",
        "settings",
        "audio-devices", "audio-default",
        "recipes", "recipe-init", "recipe-import", "recipe-export", "recipe-current",
        "recipe-select", "recipe-restore", "taskotto-export",
        "luna-sounds", "luna-sounds-on", "luna-sounds-off", "sound", "night-shift", "night-shift-toggle", "win10-chrome", "power",
        "support-bundle", "energy", "battery-watch", "screenshot", "screenshot-preview", "drive-watch", "drive-eject", "desktop-icon", "app-uninstall", "weather-refresh", "terminal", "fetch", "ricecooker-check", "ricecooker-install", "ricecooker-login", "computer", "keyboard", "helper", "supervisor-helper"))
    de.add_argument("--event", metavar="NAME",
                    help="de sound: play this system sound (login, logout, error, notification, "
                         "empty-trash, device-in, device-out) if the running rice has sounds on")
    de.add_argument("--look", choices=("meridian", "luna", "win10"),
                    help="de sound: the rice whose sound set to use (default: the running rice)")
    de.add_argument("--cwd", metavar="DIR",
                    help="de terminal: start in this directory")
    de.add_argument("--item", metavar="PATH",
                    help="de desktop-icon: absolute path of the Desktop item whose icon to change")
    de.add_argument("--desktop-file", metavar="PATH",
                    help="de app-uninstall: absolute path of the application's .desktop file")
    de.add_argument("--drive-path", metavar="OBJECT_PATH",
                    help="de drive-eject: udisks2 block device object path to unmount and eject")
    de.add_argument("--helper-id", metavar="ID",
                    help="de helper: start this helper (terminal, launcher); without it, "
                         "print the state of every helper program (--json)")
    de.add_argument("--sup-op", choices=("reload-wallpaper", "live-prepare", "live-commit",
                                         "live-rollback", "live-abort", "rescue-prepare"),
                    help=argparse.SUPPRESS)
    de.add_argument("--sup-active", help=argparse.SUPPRESS)
    de.add_argument("--sup-tx", help=argparse.SUPPRESS)
    de.add_argument("--sup-reset-hotkeys", action="store_true", help=argparse.SUPPRESS)
    de.add_argument("--layout", metavar="CODE",
                    help="de keyboard: switch this session to a layout such as de or us")
    de.add_argument("--cycle", action="store_true",
                    help="de keyboard: switch to the next layout of this session")
    de.add_argument("--query", action="store_true",
                    help="de power: read-only logind Turn Off options as JSON")
    de.add_argument("--action", dest="power_action",
                    choices=("suspend", "poweroff", "reboot", "hibernate", "log-off"),
                    help="de power: one explicitly confirmed session/power action (JSON result)")
    de.add_argument("--force", action="store_true",
                    help="de power: end the session even if applications are still open")
    de.add_argument("--set", dest="energy_set", action="append", default=[], metavar="KEY=VALUE",
                    help="de energy: screen_off_s, suspend_idle_s (seconds, 0 = never), "
                         "lid (suspend|nothing), power_button (ask|suspend|nothing)")
    de.add_argument("--json", action="store_true", help="Read-only machine-readable preflight")
    de.add_argument("--out", type=Path, metavar="FILE",
                    help="de support-bundle: NEW absolute file for the redacted support bundle")
    de.add_argument("--nested", action="store_true",
                    help="Explicitly test a separate labwc session inside an active desktop")
    de.add_argument("--recipe", help="RicePlate recipe: built-in/imported ID or an owner-private absolute JSON path")
    de.add_argument("--page", choices=("network", "audio", "notifications", "bluetooth",
                    "displays", "input", "accessibility", "timezone", "power",
                    "appearance", "taskbar", "region", "users", "updates", "printers",
                    "help", "wifi", "sound", "focus", "wallpaper", "battery",
                    "lockscreen", "fingerprint", "keyboard", "trackpad", "dock", "about", "colors",
                    "desktopicons", "widgets",
                    "defaults", "home"),
                    help="Open one real RiceSpice settings page")
    de.add_argument("--luna", action="store_true",
                    help="Use XP Luna Control Panel chrome (de settings only)")
    de.add_argument("--meridian", action="store_true",
                    help="Use Meridian System Settings sidebar view (de settings only)")
    de.add_argument("--win10", action="store_true",
                    help="Use the Windows 10 settings layout (de settings only)")
    de.add_argument("--compare", help="Base recipe ID or owner-private absolute path for read-only de review")
    de.add_argument("--reference", type=Path, help="Reference PNG for de visual-compare")
    de.add_argument("--actual", type=Path, help="Real Wayland PNG capture for de visual-compare")
    de.add_argument("--overlay", type=Path, help="New private overlay PNG for de visual-compare")
    de.add_argument("--heatmap", type=Path, help="New private difference PNG for de visual-compare")
    de.add_argument("--threshold", type=int, help="Per-channel RGB threshold 0-255 for de visual-compare")
    de.add_argument("--tolerance-radius", type=int, choices=(0, 1, 2),
                    help="Two-way local rasterization tolerance in pixels for visual QA")
    de.add_argument("--tolerant-heatmap", type=Path,
                    help="New private PNG of differences remaining after tolerance")
    de.add_argument("--baseline", type=Path,
                    help="Approved private JSON baseline for de visual-compare")
    de.add_argument("--max-changed-ratio", type=float,
                    help="Maximum tolerated changed-pixel fraction for de visual-baseline")
    de.add_argument("--approve-reference", action="store_true",
                    help="Explicitly approve a reviewed reference image for de visual-baseline")
    de.add_argument("--edit", type=Path, help="Owner-controlled absolute JSON edit operations for de draft-check/edit")
    de.add_argument("--metadata", type=Path, help="Optional provenance JSON for de pack-export")
    de.add_argument("--package", type=Path, help="Absolute .ricepack file for de pack-inspect/import")
    de.add_argument("--asset", type=Path, help="Absolute owner-controlled .png file for de asset-import")
    de.add_argument("--notification-id", type=int,
                    help="One active notification ID for explicit dismissal/invocation")
    de.add_argument("--expected-owner-pid", type=int,
                    help="Exact trusted Mako PID from the native private RicePop inbox")
    de.add_argument("--snapshot-stdin", action="store_true",
                    help="Read a bounded private native RicePop selection from stdin")
    de.add_argument("--display-token", help="Opaque current-session monitor confirmation token")
    de.add_argument("--action-key", help="Exact current Mako action key for notification-invoke")
    de.add_argument("--dnd", choices=("on", "off"),
                    help="Explicit RicePop Do Not Disturb state (omit to inspect)")
    de.add_argument("--expect-dnd", choices=("on", "off"),
                    help="Required previously observed DND state when changing it")
    de.add_argument("--device-kind", choices=("sink", "source"),
                    help="Playback sink or recording source for de audio-default")
    de.add_argument("--device-name", help="Exact reviewed audio device name for de audio-default")
    de.add_argument("--expect-current", help="Optional previous default for concurrency-safe audio selection")
    de.add_argument("--expect-sha256", help="Reviewed source SHA-256 for Creator draft or stage/live apply")
    de.add_argument("--expect-draft-sha256", help="Reviewed proposed draft SHA-256 for de draft-edit")
    de.add_argument("--expect-active", help="Optional selection guard for Creator stage/rollback/live")
    de.add_argument("--panel", choices=("waybar", "native"), default="waybar",
                    help="Session panel (native RicePlate is experimental and falls back to Waybar)")
    de.add_argument("--base", choices=("classic", "chrome"),
                    help="Bundled base recipe for de recipe-init")
    de.add_argument("--schema-version", type=int, choices=(1, 2, 3, 4, 5, 6, 7, 8, 9, 10), default=1,
                    help="Recipe schema for de recipe-init (1 flat, 2 widths, 3 nested, 4 shell, 5 icons, 6 menu, 7 controls, 8 layout, 9 components)")
    de.add_argument("--id", help="Lowercase recipe identifier for de recipe-init")
    de.add_argument("--name", help="Human-readable recipe name for de recipe-init")
    de.add_argument("--output", type=Path, help="New absolute .json, .toml, .png or .ricepack output")
    de.add_argument("--shot-mode", choices=("full", "output", "region"),
                    help="RiceShot capture: full desktop, named output or interactive region")
    de.add_argument("--monitor", help="Wayland output name for de shot --shot-mode output")
    de.add_argument("--share-path", action="append", default=[], metavar="FILE",
                    help="de share-nearby: absolute path of a file to hand to LocalSend (repeatable)")
    de.add_argument("--shot-ui", action="store_true",
                    help="de screenshot: open the Shift+Super+5 panel instead of capturing at once")
    de.add_argument("--shot-timer", type=int, default=0, choices=range(0, 31), metavar="SECONDS",
                    help="de screenshot: wait this many seconds (0-30) before capturing")
    de.add_argument("--window", action="store_true",
                    help="de screenshot: Alt+Print window shot (drag a slurp rectangle over the window)")
    de.add_argument("--clipboard", action="store_true",
                    help="RiceShot: copy the PNG selection to Wayland clipboard instead of saving")
    de.add_argument("--clip-op", choices=("watch", "status", "list", "copy", "clear",
                                           "pause", "resume", "ingest", "gui"),
                    help="RiceClip: explicitly watch or manage session-only clipboard history")
    de.add_argument("--clip-index", type=int,
                    help="RiceClip: history index to restore with --clip-op copy")
    de.add_argument("--width", type=int, help="Headless de render capture width (640–4096)")
    de.add_argument("--height", type=int, help="Headless de render capture height (480–2160)")
    de.add_argument("--scale", type=float, choices=(1, 1.25, 1.5, 2),
                    help="Headless de render scale factor")
    de.add_argument("--matrix", type=Path,
                    help="Existing absolute capture matrix .zip for de render-matrix-inspect")
    commands.add_parser("session-menu", help="Toggle the active rice's application menu")
    commands.add_parser("session-control", help="Toggle the active rice's control panel")
    commands.add_parser("session-keys-restore", help="Restore the previous Super/Right Control shortcuts")
    xp_desktop = commands.add_parser("winxp-desktop", help="Manage optional XP XFDesktop shortcuts safely")
    xp_desktop.add_argument("action", choices=("status", "install", "remove"))
    commands.add_parser("status", help="Show installed components and the detected appearance")
    commands.add_parser("inspect", help="Print a safe, read-only JSON appearance report")
    doctor = commands.add_parser("doctor", help="Run read-only RiceBowl/XFCE health checks")
    doctor.add_argument("--json", action="store_true", help="Print machine-readable health results")
    from .riceware.profiles import PROFILE_FAMILIES
    doctor.add_argument("--style", choices=tuple(PROFILE_FAMILIES),
                        help="Also preflight the chosen rice's real assets and desktop settings")
    app_compat = commands.add_parser("app-compat", help="Inspect a window's theme compatibility without modifying apps")
    target = app_compat.add_mutually_exclusive_group(required=True)
    target.add_argument("--select", action="store_true", help="Select an X11 window with the pointer")
    target.add_argument("--window-id", metavar="HEX", help="Inspect an existing hexadecimal X11 window ID")
    app_compat.add_argument("--json", action="store_true", help="Print sanitized machine-readable results")
    updater = commands.add_parser("update", help="Inspect or explicitly install a verified fast-forward revision")
    updater.add_argument("action", choices=("check", "apply"))
    updater.add_argument("--source", type=Path, help="Trusted RiceBowl Git checkout (defaults to ~/RiceBowl)")
    updater.add_argument("--refresh", action="store_true", help="Fetch origin/main before checking")
    updater.add_argument("--yes", action="store_true", help="Confirm a staged update with recovery")
    updater.add_argument("--revision", help="Optional exact 40-digit revision from update check")
    updater.add_argument("--preserve-checkout", action="store_true",
                         help="Opt in to installing from official Git while leaving a dirty source tree unchanged")
    installer = commands.add_parser("install", help="Install or repair the three bundled apps; preserve Plank")
    installer.add_argument("--dry-run", action="store_true", help="Do not write or start anything")
    installer.add_argument("--no-start", action="store_true", help="Install without launching GTK")
    installer.add_argument("--bar-autostart", action="store_true", help="Add MacBar to login without stopping XFCE Panel")
    theme = commands.add_parser("theme", help="Apply a consistent theme to the three apps only")
    theme.add_argument("preset", choices=PRESETS)
    opener = commands.add_parser("open", help="Launch/toggle one component")
    opener.add_argument("component", choices=tuple(COMMANDS))
    dock = commands.add_parser("dock", help="Inspect the existing dock or open its native preferences")
    dock.add_argument("action", choices=("status", "preferences"))
    rice = commands.add_parser("rice", help="Plan, apply or restore the complete XFCE desktop Rice")
    rice.add_argument("action", choices=("plan", "apply", "restore", "repair-assets"))
    from .rice import STYLES
    rice.add_argument("style", nargs="?", choices=tuple(STYLES))
    profile = commands.add_parser("performance", help="Apply a Control Center resource profile")
    profile.add_argument("profile", choices=("light", "balanced", "visual", "report", "desktop"))
    profile.add_argument("--json", action="store_true", help="Machine-readable on-demand report")
    profile.add_argument("--samples", type=int, default=3, metavar="N",
                         help="Read 1–9 short CPU/PSS samples for report/desktop (default: 3)")
    profile.add_argument("--wayland-session", action="store_true",
                         help="Limit desktop inventory to this full RiceBowl Wayland login")
    from .riceware_cli import add_commands
    add_commands(commands)
    return p


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    try:
        if args.command == "riceware":
            from .riceware_cli import run as run_riceware
            return run_riceware(args)
        if args.command == "de":
            if args.action != "settings" and (args.page is not None or args.luna or args.meridian or args.win10):
                raise ValueError("--page, --luna, --meridian and --win10 only apply to de settings")
            if args.action != "drive-eject" and args.drive_path is not None:
                raise ValueError("--drive-path only applies to de drive-eject")
            if args.action != "support-bundle" and args.out is not None:
                raise ValueError("--out only applies to de support-bundle")
            if args.action != "review" and args.compare is not None:
                raise ValueError("--compare only applies to de review")
            if args.action not in ("draft-check", "draft-edit") and args.edit is not None:
                raise ValueError("--edit only applies to de draft-check/edit")
            if args.action != "pack-export" and args.metadata is not None:
                raise ValueError("--metadata only applies to de pack-export")
            if args.action not in ("pack-inspect", "pack-preflight", "pack-import") and args.package is not None:
                raise ValueError("--package only applies to de pack-inspect/preflight/import")
            if args.action != "asset-import" and args.asset is not None:
                raise ValueError("--asset only applies to de asset-import")
            if args.action != "render-matrix-inspect" and args.matrix is not None:
                raise ValueError("--matrix only applies to de render-matrix-inspect")
            if args.action not in ("notification-dismiss", "notification-invoke") and args.notification_id is not None:
                raise ValueError("--notification-id only applies to notification mutations")
            if args.action != "notification-invoke" and args.action_key is not None:
                raise ValueError("--action-key only applies to de notification-invoke")
            if args.action != "display-confirm" and args.display_token is not None:
                raise ValueError("--display-token only applies to de display-confirm")
            if args.action != "notification-dnd" and (args.dnd is not None or
                                                         args.expect_dnd is not None):
                raise ValueError("--dnd/--expect-dnd only apply to de notification-dnd")
            if args.action != "audio-default" and any(value is not None for value in
                    (args.device_kind, args.device_name, args.expect_current)):
                raise ValueError("Audio device mutation options only apply to de audio-default")
            if args.action not in ("draft-check", "draft-edit", "creator-recover", "creator-stage",
                                   "creator-live-apply") and args.expect_sha256 is not None:
                raise ValueError("--expect-sha256 only applies to Creator draft/recovery/stage/live apply")
            if args.action != "draft-edit" and args.expect_draft_sha256 is not None:
                raise ValueError("--expect-draft-sha256 only applies to de draft-edit")
            if args.action not in ("creator-stage", "creator-rollback", "creator-live-apply",
                                   "creator-live-restore") and args.expect_active is not None:
                raise ValueError("--expect-active only applies to Creator selection changes")
            if args.action not in ("visual-compare", "visual-baseline") and any(
                    value is not None for value in (args.reference, args.threshold,
                                                    args.tolerance_radius)):
                raise ValueError("Visual QA options only apply to visual-compare/baseline")
            if args.action != "visual-compare" and any(value is not None for value in
                    (args.actual, args.overlay, args.heatmap, args.tolerant_heatmap,
                     args.baseline)):
                raise ValueError("Comparison options only apply to de visual-compare")
            if args.action != "visual-baseline" and (
                    args.max_changed_ratio is not None or args.approve_reference):
                raise ValueError("Approval options only apply to de visual-baseline")
            if args.action != "render" and any(value is not None for value in
                    (args.width, args.height, args.scale)):
                raise ValueError("--width, --height and --scale only apply to de render")
            if args.action != "recipe-init" and any((args.base, args.id, args.name)):
                raise ValueError("--base, --id and --name only apply to de recipe-init")
            if args.action != "recipe-init" and args.schema_version != 1:
                raise ValueError("--schema-version only applies to de recipe-init")
            if args.action != "shot" and (args.shot_mode is not None or args.monitor is not None
                                          or args.clipboard):
                raise ValueError("--shot-mode, --monitor and --clipboard only apply to de shot")
            if args.action != "helper" and args.helper_id is not None:
                raise ValueError("--helper-id only applies to de helper")
            if args.action not in ("share-nearby", "screenshot-preview") and args.share_path:
                raise ValueError("--share-path only applies to de share-nearby and de screenshot-preview")
            if args.action != "screenshot" and (args.shot_ui or args.shot_timer):
                raise ValueError("--shot-ui and --shot-timer only apply to de screenshot")
            if args.action != "screenshot" and args.window:
                raise ValueError("--window only applies to de screenshot")
            if args.action != "clip" and (args.clip_op is not None or args.clip_index is not None):
                raise ValueError("--clip-op/--clip-index only apply to de clip")
            if (args.action not in ("recipe-init", "recipe-export", "taskotto-export",
                                    "draft-edit", "capture", "shot", "render", "render-matrix", "pack-export",
                                    "visual-baseline") and args.output):
                raise ValueError("--output is not supported by this de command")
            if args.action == "reliability":
                if args.nested or args.recipe or args.panel != "waybar":
                    raise ValueError("de reliability accepts only --json")
                from .de.reliability import inspect as inspect_reliability
                report = inspect_reliability()
                if args.json:
                    print(json.dumps(report, indent=2))
                else:
                    session = report["session"]
                    print("RiceBowl Wayland reliability snapshot (read-only)")
                    print(f"Session: {session['type']} | panel: {session['panel']} | "
                          f"socket: {session['socket']}")
                    print("Required binaries missing: " +
                          (", ".join(report["required_missing"]) or "none detected"))
                    print("Wayland protocol discovery: " + report["protocols"]["probe"])
                    print("Recovery journal: " + report["recovery"]["state"])
                    if report["processes"] is not None:
                        for name, info in report["processes"].items():
                            print(f"  {name}: {info['count']} same-UID process(es) "
                                  f"PSS={info['pss_kib']} KiB")
                    print("Hardware accepted: NO; process names are not session attribution.")
                return 0

            if args.action == "integration-health":
                if args.nested or args.recipe or args.panel != "waybar":
                    raise ValueError("de integration-health accepts only --json")
                from .de.integration_health import inspect as inspect_health
                report = inspect_health()
                if args.json:
                    print(json.dumps(report, indent=2))
                else:
                    print("RiceBowl standalone Wayland service owners (read-only)")
                    print("Session: " + ("verified marker and socket" if
                          report["session"]["full_ricebowl"] else "not a full RiceBowl login"))
                    for service, state in report["services"].items():
                        print(f"  {service}: {state}")
                    print("Not-owned does not mean uninstalled; no service was activated.")
                    print("Hardware accepted: NO; bus ownership does not prove functionality.")
                return 0

            if args.action == "acceptance":
                if args.nested or args.recipe or args.panel != "waybar":
                    raise ValueError("de acceptance accepts only --json")
                from .de.acceptance import inspect as inspect_acceptance
                report = inspect_acceptance()
                if args.json:
                    print(json.dumps(report.as_dict(), indent=2))
                else:
                    print("RiceBowl native Wayland physical acceptance (read-only)")
                    print(f"Current session: {report.session_type}; native RiceBowl: "
                          f"{'yes' if report.ricebowl_session and report.selected_panel == 'native' else 'no'}")
                    print(f"Owned Wayland socket: {report.wayland_socket}; "
                          f"active displays: {report.active_outputs if report.active_outputs is not None else 'unverified'} "
                          f"({report.output_probe})")
                    if report.fractional_scale_present is not None:
                        print("Fractional display scaling: " +
                              ("detected" if report.fractional_scale_present else "not detected"))
                    print("Ready for manual tests: " +
                          ("yes" if report.ready_for_manual_checks else "no"))
                    print("Next step: " + report.next_step)
                    for check in report.manual_checks:
                        print(f"[PENDING] {check.title}: {check.procedure}")
                    print("Hardware accepted: NO. These actions must be verified on the real device.")
                    print("See WAYLAND_SESSION.md → Physical acceptance checklist for safe XFCE rollback.")
                return 0 if report.ready_for_manual_checks else 1
            if args.action == "creator-api":
                if args.nested or args.recipe or args.panel != "waybar":
                    raise ValueError("de creator-api accepts only --json")
                from .de.creator_contract import describe_creator_api
                contract = describe_creator_api()
                if args.json:
                    print(json.dumps(contract, indent=2))
                else:
                    print(f"RiceBowl Creator API v{contract['api_version']} (offline, on demand)")
                    for item in contract["commands"]:
                        print(f"  {item['command']:18} {item['effect']}")
                return 0
            if args.action == "creator-history":
                if (args.nested or args.panel != "waybar" or not args.recipe
                        or not Path(args.recipe).is_absolute()):
                    raise ValueError("de creator-history requires --recipe /absolute/private-draft.json")
                from .de import creator_workspace as workspace, recipes
                try:
                    chain = workspace.version_history(workspace.open_draft(Path(args.recipe)))
                except (workspace.WorkspaceError, recipes.RecipeError, OSError) as exc:
                    if not args.json:
                        raise
                    print(json.dumps({"ok": False, "error": {"code": "unverified_history",
                                                         "message": str(exc)}}))
                    return 2
                rows = [{"path": str(info.path), "recipe_id": info.recipe_id,
                         "name": info.name, "semantic_sha256": info.semantic_sha256,
                         "modified_ns": info.modified_ns} for info in chain]
                if args.json:
                    print(json.dumps({"ok": True, "history_version": 1, "applied": False,
                                      "versions": rows, "max_versions": 64}, indent=2))
                else:
                    print(f"Verified Creator history: {len(rows)} version(s), newest first")
                    for row in rows:
                        print(f"{row['recipe_id']} · {row['semantic_sha256'][:12]} · {row['path']}")
                return 0
            if args.action in ("creator-recovery", "creator-recover"):
                if (args.nested or args.panel != "waybar"
                        or (args.action == "creator-recover" and not args.recipe)
                        or (args.recipe is not None and not Path(args.recipe).is_absolute())
                        or (args.action == "creator-recover") != bool(args.expect_sha256)):
                    raise ValueError("Use creator-recovery [--recipe /absolute/draft.json]; "
                                     "creator-recover requires --recipe and --expect-sha256 HASH")
                from .de.creator_recovery import RecoveryError, inspect, recover, scan
                try:
                    result = (scan() if args.recipe is None else
                              inspect(Path(args.recipe)) if args.action == "creator-recovery" else
                              recover(Path(args.recipe),
                                      expected_parent_sha256=args.expect_sha256))
                except RecoveryError as exc:
                    if not args.json:
                        raise
                    print(json.dumps({"ok": False, "applied": False,
                                      "error": {"code": "recovery_unavailable", "message": str(exc)}}))
                    return 2
                if args.json:
                    print(json.dumps(result, indent=2, ensure_ascii=False))
                elif args.recipe is None:
                    print(f"Unresolved Creator versions: {len(result['unresolved'])}")
                    for row in result["unresolved"]:
                        print(f"  {row['source_status']} · {row['source']}")
                    if result["truncated"]:
                        print("Scan capped at 128 version receipts")
                elif args.action == "creator-recovery":
                    print(f"Verified recovery parent: {result['parent']}")
                    print(f"Parent SHA-256: {result['parent_semantic_sha256']}")
                    print(f"Source status: {result['source_status']}; desktop unchanged")
                else:
                    print(f"New recovered Creator version: {result['path']}")
                    print(f"Recovered semantic SHA-256: {result['semantic_sha256']}")
                    print("Existing versions and active desktop remain unchanged")
                return 0
            if args.action == "creator-schema":
                if args.nested or args.panel != "waybar" or not args.recipe:
                    raise ValueError("de creator-schema requires --recipe ID")
                from .de import creator_schema, recipes, review
                parsed = recipes.load(args.recipe)
                fingerprint = review._semantic_hash(review._manifest(parsed))
                schema = creator_schema.describe(parsed.schema_version)
                result = {"ok": True, "applied": False,
                          "source_semantic_sha256": fingerprint,
                          "schema_sha256": creator_schema.fingerprint(schema),
                          "edit_json_schema": schema}
                if args.json:
                    print(json.dumps(result, indent=2, ensure_ascii=False))
                else:
                    print(f"Creator edit schema for {parsed.recipe_id} v{parsed.schema_version}")
                    print(f"Reviewed source fingerprint: {fingerprint}")
                    print("Use --json for the complete JSON Schema; full-parser preflight remains required")
                return 0
            if args.action == "creator-snapshot":
                if args.nested or args.panel != "waybar" or not args.recipe:
                    raise ValueError("de creator-snapshot requires --recipe ID")
                from .de.creator_snapshot import SnapshotError, create
                try:
                    result = create(args.recipe)
                except SnapshotError as exc:
                    if not args.json:
                        raise
                    print(json.dumps({"ok": False, "applied": False,
                                      "error": {"code": "snapshot_unavailable",
                                                "message": str(exc)}}))
                    return 2
                if args.json:
                    print(json.dumps(result, indent=2, ensure_ascii=False))
                else:
                    print(f"Creator source snapshot: {result['path']}")
                    print(f"Semantic SHA-256: {result['source_semantic_sha256']}")
                    print("Existing verified copy reused" if not result["created"]
                          else "New 0400 private snapshot published; no desktop change")
                return 0
            if args.action == "settings":
                if args.json or args.nested or args.recipe or args.panel != "waybar":
                    raise ValueError("de settings accepts only --page, --luna, --meridian and --win10")
                if sum((args.luna, args.meridian, args.win10)) > 1:
                    raise ValueError("--luna, --meridian and --win10 cannot be combined")
                from .de.settings import launch
                if args.page is None and not (args.luna or args.meridian or args.win10):
                    active_rice = ""
                    try:
                        from .de import live
                        status = live.request("status")
                        if isinstance(status, dict) and status.get("ok"):
                            active_rice = str(status.get("active") or "")
                    except Exception:
                        active_rice = ""
                    if not active_rice:
                        active_rice = os.environ.get("RICEBOWL_DE_RECIPE", "")
                    if "meridian" in active_rice:
                        launch(page="home", meridian=True)
                    elif "xp-luna" in active_rice:
                        launch(page="home", luna=True)
                    elif "win10" in active_rice:
                        launch(page="home", win10=True)
                    else:
                        launch()  # Keep the stable generic RiceSpice entrypoint contract.
                elif args.meridian:
                    launch(page=args.page or "home", meridian=True)
                elif args.win10:
                    launch(page=args.page or "home", win10=True)
                else:
                    launch(page=args.page or ("home" if args.luna else "network"), luna=args.luna)
                return 0
            if args.action == "display-confirm":
                if (args.json or args.nested or args.recipe or args.panel != "waybar"
                        or args.display_token is None):
                    raise ValueError("de display-confirm requires only --display-token TOKEN")
                from .de.settings import launch_display_confirmation
                launch_display_confirmation(args.display_token)
                return 0
            if args.action in ("notifications", "notifications-owned", "notification-dismiss",
                               "notification-invoke", "notification-dnd",
                               "notification-card", "notification-clear"):
                if args.nested or args.recipe or args.panel != "waybar" or not args.json:
                    raise ValueError("RicePop notification commands require --json and no session options")
                if args.action in ("notification-dismiss", "notification-invoke") and args.notification_id is None:
                    raise ValueError("Notification mutations require --notification-id")
                if args.action == "notification-invoke" and args.action_key is None:
                    raise ValueError("de notification-invoke requires --action-key")
                if args.action == "notification-clear":
                    # Clear-all targets the whole active list, so there is no
                    # per-row snapshot; the owner guard alone pins the host.
                    if args.snapshot_stdin or args.expected_owner_pid is None:
                        raise ValueError("de notification-clear requires --expected-owner-pid only")
                elif args.snapshot_stdin != (args.expected_owner_pid is not None):
                    raise ValueError("Native RicePop snapshot and owner guard must be provided together")
                if args.snapshot_stdin and args.action not in (
                        "notification-dismiss", "notification-invoke"):
                    raise ValueError("Native RicePop snapshot guard applies only to an explicit action")
                if args.action == "notification-dnd" and args.dnd and not args.expect_dnd:
                    raise ValueError("Changing DND requires --expect-dnd on|off")
                if args.action == "notification-dnd" and args.expect_dnd and not args.dnd:
                    raise ValueError("--expect-dnd only applies to a DND mutation")
                from .de.notifications import (NotificationBridgeError, decode_gui_snapshot,
                                               dismiss, dismiss_all, dnd_status, inspect,
                                               inspect_card, inspect_owned, invalid, invoke,
                                               set_dnd)
                try:
                    expected = (decode_gui_snapshot(sys.stdin.buffer.read(8193))
                                if args.snapshot_stdin else None)
                    if args.action == "notifications":
                        result = inspect()
                    elif args.action == "notifications-owned":
                        result = inspect_owned()
                    elif args.action == "notification-card":
                        result = inspect_card()
                    elif args.action == "notification-clear":
                        result = dismiss_all(expected_owner_pid=args.expected_owner_pid)
                    elif args.action == "notification-dismiss":
                        result = dismiss(args.notification_id, expected=expected,
                                         expected_owner_pid=args.expected_owner_pid)
                    elif args.action == "notification-dnd":
                        result = (set_dnd(args.dnd == "on", expected=args.expect_dnd == "on")
                                  if args.dnd else dnd_status())
                    else:
                        result = invoke(args.notification_id, args.action_key, expected=expected,
                                        expected_owner_pid=args.expected_owner_pid)
                except NotificationBridgeError as error:
                    print(json.dumps(invalid(error,
                                             attempted_dismiss=args.action == "notification-dismiss",
                                             attempted_invoke=args.action == "notification-invoke",
                                             attempted_clear=args.action == "notification-clear",
                                             attempted_dnd=args.action == "notification-dnd" and
                                             bool(args.dnd)), indent=2))
                    return 2
                print(json.dumps(result, indent=2, ensure_ascii=False))
                return 0
            if args.action in ("audio-devices", "audio-default"):
                if args.nested or args.recipe or args.panel != "waybar" or not args.json:
                    raise ValueError("RiceSpice audio commands require --json and no session options")
                if args.action == "audio-default" and not (args.device_kind and args.device_name):
                    raise ValueError("de audio-default requires --device-kind and --device-name")
                from .de.audio_devices import AudioDeviceError, inspect, invalid, set_default
                try:
                    result = (inspect() if args.action == "audio-devices" else
                              set_default(args.device_kind, args.device_name,
                                          expected_current=args.expect_current))
                except AudioDeviceError as error:
                    print(json.dumps(invalid(error), indent=2))
                    return 2
                print(json.dumps(result, indent=2, ensure_ascii=False))
                return 0
            if args.action in ("creator-status", "creator-stage", "creator-rollback"):
                if args.nested or args.panel != "waybar":
                    raise ValueError("Creator selection does not start a desktop session")
                if (args.action == "creator-stage" and
                        (not args.recipe or not args.expect_sha256)):
                    raise ValueError("de creator-stage needs --recipe and --expect-sha256")
                if args.action != "creator-stage" and args.recipe:
                    raise ValueError("Only de creator-stage accepts --recipe")
                from .de.staging import StageError, invalid_stage, rollback, stage, status
                try:
                    if args.action == "creator-status":
                        result = status()
                    elif args.action == "creator-stage":
                        result = stage(args.recipe, args.expect_sha256,
                                       expected_active=args.expect_active)
                    else:
                        result = rollback(expected_active=args.expect_active)
                except StageError as exc:
                    if not args.json:
                        raise
                    print(json.dumps(invalid_stage(exc), indent=2))
                    return 2
                if args.json:
                    print(json.dumps(result, indent=2))
                elif args.action == "creator-status":
                    print(f"Next Wayland login: {result['next_session']}")
                    print(f"Reviewed semantic SHA256: {result['semantic_sha256']}")
                else:
                    print(f"Next Wayland login: {result['next_session']} (was: {result['previous']})")
                    print("Current desktop unchanged; one-step rollback remains available")
                return 0
            if args.action == "creator-live-recovery":
                if args.nested or args.panel != "waybar" or args.recipe:
                    raise ValueError("de creator-live-recovery only accepts --json")
                from .de.live_recovery import status
                result = status()
                if args.json:
                    print(json.dumps(result, indent=2))
                elif result["ok"]:
                    print("Wayland recovery journal pending" if result["pending"] else
                          "No pending Wayland live switch")
                else:
                    print("Wayland recovery journal is unsafe; next login uses classic",
                          file=sys.stderr)
                return 0 if result["ok"] else 2
            if args.action in ("creator-live-status", "creator-live-apply", "creator-live-restore",
                               "display-refresh"):
                if args.nested or args.panel != "waybar":
                    raise ValueError("Live Creator commands connect to the current Wayland session")
                if (args.action == "creator-live-apply" and
                        (not args.recipe or not args.expect_sha256)):
                    raise ValueError("creator-live-apply requires --recipe ID and --expect-sha256")
                if args.action != "creator-live-apply" and args.recipe:
                    raise ValueError("Only creator-live-apply accepts --recipe")
                from .de.live import LiveError, request
                action = ("refresh-outputs" if args.action == "display-refresh" else
                          args.action.removeprefix("creator-live-"))
                try:
                    result = request(action, recipe=args.recipe, sha256=args.expect_sha256,
                                     expected=args.expect_active)
                except LiveError as exc:
                    result = {"version": 1, "ok": False, "error": {
                        "code": exc.code, "message": str(exc)}}
                if args.json:
                    print(json.dumps(result, indent=2))
                elif result["ok"]:
                    if args.action == "display-refresh":
                        print("Wayland output layout refreshed" if result["changed"] else
                              "Native RicePlate already tracks output changes")
                    else:
                        print(f"Active Wayland rice: {result['active']} (previous: "
                              f"{result['previous'] or 'none'})")
                else:
                    print(f"Live rice: {result['error']['message']}", file=sys.stderr)
                return 0 if result["ok"] else 2
            if args.action == "asset-import":
                if (args.nested or args.panel != "waybar" or not args.asset or args.recipe
                        or args.output or args.package):
                    raise ValueError("de asset-import requires --asset absolute.png only")
                from .de.assets import import_png, AssetError
                try:
                    asset_id, location = import_png(args.asset)
                except AssetError as exc:
                    if not args.json:
                        raise
                    print(json.dumps({"ok": False, "imported": False, "applied": False,
                                      "error": {"code": "invalid_asset", "message": str(exc)}}))
                    return 2
                result = {"ok": True, "imported": True, "applied": False,
                          "asset_id": asset_id, "private_path": str(location)}
                if args.json:
                    print(json.dumps(result, indent=2))
                else:
                    print(f"Stored private wallpaper {asset_id}. Add this ID to a schema-v6 recipe.")
                return 0
            if args.action in ("pack-export", "pack-inspect", "pack-preflight", "pack-import", "pack-recover"):
                if args.nested or args.panel != "waybar":
                    raise ValueError("RicePack tools do not start a desktop session")
                if args.action == "pack-export":
                    if not args.recipe or not args.output or args.package:
                        raise ValueError("de pack-export requires --recipe and --output")
                elif args.action == "pack-recover":
                    if args.recipe or args.output or args.package or args.metadata:
                        raise ValueError("de pack-recover takes no archive or recipe options")
                elif not args.package or args.recipe or args.output:
                    raise ValueError("de pack-inspect/preflight/import require --package")
                from .de.pack import (PackError, export_pack, import_pack, inspect_pack,
                                      preflight_import, recover_pack_import, invalid_pack)
                try:
                    if args.action == "pack-export":
                        result = export_pack(args.recipe, args.output, metadata=args.metadata)
                    elif args.action == "pack-inspect":
                        result = inspect_pack(args.package)
                    elif args.action == "pack-preflight":
                        result = preflight_import(args.package)
                    elif args.action == "pack-recover":
                        result = recover_pack_import()
                    else:
                        result = import_pack(args.package)
                except PackError as exc:
                    if not args.json:
                        raise
                    print(json.dumps(invalid_pack(exc), indent=2))
                    return 2
                if args.json:
                    print(json.dumps(result, indent=2, ensure_ascii=False))
                elif args.action == "pack-export":
                    print(f"Exported portable recipe {result['recipe_id']} to {args.output}")
                elif args.action == "pack-inspect":
                    print(f"Valid RicePack: {result['manifest']['recipe']['id']}")
                elif args.action == "pack-preflight":
                    print(f"Import currently possible: {result['recipe_id']} (recheck on import)")
                elif args.action == "pack-recover":
                    print(f"RicePack recovery: {'completed' if result['recovered'] else 'nothing pending'}")
                else:
                    print(f"Imported private recipe {result['recipe_id']}; next session unchanged")
                return 0
            if args.action == "recipe-init":
                if (args.json or args.nested or args.recipe or args.panel != "waybar"
                        or not args.id or not args.name or not args.output):
                    raise ValueError("de recipe-init needs --id, --name and --output; optionally --base")
                from .de.recipes import create_from_template
                result = create_from_template(source=args.base or "classic",
                                              destination=args.output,
                                              recipe_id=args.id, name=args.name,
                                              schema_version=args.schema_version)
                print(f"Created private RicePlate recipe {result.recipe_id}: {args.output}")
                print(f"Preview: ricebowl de start --nested --recipe {shlex.quote(str(args.output))}")
                return 0
            if args.action == "recipe-import":
                if (args.json or args.nested or args.panel != "waybar" or not args.recipe):
                    raise ValueError("de recipe-import requires --recipe /absolute/file.json")
                from .de.recipes import import_recipe
                result, path = import_recipe(Path(args.recipe))
                print(f"Imported {result.recipe_id} into {path} (not applied)")
                print(f"Preview: ricebowl de start --nested --recipe {result.recipe_id}")
                return 0
            if args.action == "recipe-export":
                if (args.json or args.nested or args.panel != "waybar"
                        or not args.recipe or not args.output):
                    raise ValueError("de recipe-export requires --recipe ID and --output /absolute/file.json")
                from .de.recipes import export_recipe
                result = export_recipe(args.recipe, args.output)
                print(f"Exported {result.recipe_id} to {args.output} (not applied)")
                return 0
            if args.action == "taskotto-export":
                if (args.json or args.nested or args.panel != "waybar"
                        or not args.recipe or not args.output):
                    raise ValueError("de taskotto-export requires --recipe ID and --output /absolute/file.toml")
                from .de.taskotto import export
                result = export(args.recipe, args.output)
                print(f"Exported Taskotto RicePack v1 from {result.recipe_id}: {args.output}")
                print(f"Launch: RICEBOWL_TASKOTTO_RICEPACK={shlex.quote(str(args.output))} taskotto")
                return 0
            if args.action in ("recipe-current", "recipe-select", "recipe-restore"):
                if (args.nested or args.panel != "waybar"
                        or (args.action != "recipe-current" and args.json)):
                    raise ValueError("Recipe selection accepts only --recipe (select) or --json (current)")
                from .de.recipes import change_selection, current_selection
                if args.action == "recipe-current":
                    if args.recipe:
                        raise ValueError("de recipe-current is read-only and takes no --recipe")
                    active, previous = current_selection()
                    if args.json:
                        print(json.dumps({"active": active, "previous": previous}, indent=2))
                    else:
                        print(f"Next Wayland rice: {active} (previous: {previous or 'none'})")
                elif args.action == "recipe-select":
                    if not args.recipe:
                        raise ValueError("de recipe-select requires --recipe ID")
                    active, previous = change_selection(args.recipe)
                    print(f"Next Wayland rice: {active} (was: {previous}); current session unchanged")
                else:
                    if args.recipe:
                        raise ValueError("de recipe-restore accepts no --recipe")
                    active, previous = change_selection(restore=True)
                    print(f"Restored next Wayland rice: {active} (was: {previous})")
                return 0
            if args.action == "start":
                if args.json:
                    raise ValueError("--json only applies to de check")
                from .de.session import start
                return start(nested=args.nested, recipe=args.recipe, panel=args.panel)
            if args.action == "shell":
                if args.json or args.nested or args.recipe or args.panel != "waybar":
                    raise ValueError("de shell does not accept --json, --nested, --recipe or --panel")
                from .de.session import shell
                if os.environ.get("RICEBOWL_DE_NESTED") != "1":
                    # S9.2: restore a saved Night Shift schedule off the critical path.
                    import threading
                    from .de import night_shift
                    threading.Thread(target=night_shift.restore_at_login, daemon=True).start()
                    from .de import clip as _clip
                    if _clip.autostart_enabled():
                        threading.Thread(target=_clip.start_detached, daemon=True).start()
                return shell()
            if args.action == "catalog":
                if args.nested or args.recipe or args.panel != "waybar":
                    raise ValueError("de catalog is read-only and accepts only --json")
                from .de.catalog import describe, validate_catalog_contract
                validate_catalog_contract()
                catalog = describe()
                if args.json:
                    print(json.dumps(catalog, indent=2))
                else:
                    print(f"RiceBowl shell component catalog v{catalog['catalog_version']}")
                    print("Supported by the experimental native panel / Waybar fallback:")
                    for component in catalog["components"]:
                        print(f"  {component['id']:8} {component['native']:12} / {component['waybar']}")
                    print("Full desktop composition and screenshot-to-rice conversion: not available")
                return 0
            if args.action == "fonts":
                if args.nested or args.recipe or args.panel != "waybar":
                    raise ValueError("de fonts is read-only and accepts no session options")
                from .de.fonts import installed_fonts
                found = installed_fonts()
                if args.json:
                    print(json.dumps({"format_version": 1, "fonts": [
                        {"family": item.family, "style": item.style, "path": str(item.path)}
                        for item in found]}, ensure_ascii=False, indent=2))
                else:
                    print(f"{len(found)} installed, importable TrueType faces (up to 1 MiB)")
                    for item in found:
                        print(f"  {item.family} · {item.style}")
                return 0
            if args.action == "review":
                if args.nested or args.panel != "waybar" or not args.recipe:
                    raise ValueError("de review requires --recipe and accepts only --compare and --json")
                from .de.review import invalid_review, review
                from .de.recipes import RecipeError
                try:
                    report = review(args.recipe, args.compare)
                except RecipeError:
                    if not args.json:
                        raise
                    print(json.dumps(invalid_review(), indent=2))
                    return 2
                if args.json:
                    print(json.dumps(report, indent=2, ensure_ascii=False))
                else:
                    summary = report["summary"]
                    print(f"Valid panel recipe: {summary['id']} (schema v{summary['schema_version']})")
                    print(f"Semantic SHA256: {summary['semantic_sha256']}")
                    missing = summary["native_unavailable_widgets"]
                    if missing:
                        print("Still requires Waybar for: " + ", ".join(missing))
                    if report["comparison"] is not None:
                        changes = report["comparison"]["changes"]
                        print(f"Changes from {report['comparison']['base_id']}: {len(changes)}")
                        for change in changes:
                            print(f"  {change['path']}: {change['before']!r} -> {change['after']!r}")
                    print("Read-only review; no desktop changes. Use a nested preview to inspect it.")
                return 0
            if args.action == "creator-parity":
                if (args.nested or args.panel != "waybar" or not args.recipe
                        or args.compare is not None):
                    raise ValueError("de creator-parity requires --recipe and accepts only --json")
                from .de.creator_runtime_parity import describe
                from .de.recipes import RecipeError
                try:
                    report = describe(args.recipe)
                except (RecipeError, OSError, ValueError):
                    if not args.json:
                        raise
                    print(json.dumps({"ok": False, "error": {
                        "code": "invalid_recipe",
                        "message": "Invalid or unsupported private rice recipe",
                    }}))
                    return 2
                if args.json:
                    print(json.dumps({"ok": True, "parity": report},
                                     indent=2, ensure_ascii=False))
                else:
                    print(f"Creator ↔ native contract: {report['recipe']['id']}")
                    print(f"Validated components: {len(report['components'])}")
                    print(f"Known keyboard gaps: {len(report['known_keyboard_access_gaps'])}")
                    print("Rust rendering and physical accessibility require separate tests.")
                return 0
            if args.action == "visual-baseline":
                if (args.nested or args.panel != "waybar" or not args.approve_reference
                        or args.reference is None or not args.recipe or args.output is None):
                    raise ValueError("de visual-baseline needs --approve-reference, --reference, "
                                     "--recipe and --output")
                from .de.visual_qa import create_baseline
                try:
                    baseline = create_baseline(
                        args.reference, args.recipe, args.output,
                        threshold=24 if args.threshold is None else args.threshold,
                        tolerance_radius=1 if args.tolerance_radius is None else args.tolerance_radius,
                        max_changed_ratio=(0.01 if args.max_changed_ratio is None
                                           else args.max_changed_ratio))
                except ValueError:
                    if not args.json:
                        raise
                    print(json.dumps({"creator_contract_version": 2, "ok": False,
                                      "applied": False, "error": {
                                          "code": "invalid_baseline_input",
                                          "message": "Invalid or unsafe visual baseline input"}},
                                     indent=2))
                    return 2
                if args.json:
                    print(json.dumps({"creator_contract_version": 2, "ok": True,
                                      "applied": False, "baseline": baseline}, indent=2))
                else:
                    print(f"Approved private visual baseline: {args.output}")
                    print("No active session or rice selection changed")
                return 0
            if args.action == "visual-compare":
                if (args.nested or args.panel != "waybar" or args.reference is None
                        or args.actual is None):
                    raise ValueError("de visual-compare requires --reference and --actual")
                if args.baseline is not None and (args.threshold is not None
                                                  or args.tolerance_radius is not None):
                    raise ValueError("Approved baselines pin threshold and tolerance; omit overrides")
                from .de.visual_qa import compare
                try:
                    report = compare(args.reference, args.actual,
                                     threshold=24 if args.threshold is None else args.threshold,
                                     recipe_token=args.recipe, overlay=args.overlay,
                                     heatmap=args.heatmap,
                                     tolerance_radius=(0 if args.tolerance_radius is None
                                                       else args.tolerance_radius),
                                     tolerant_heatmap=args.tolerant_heatmap, baseline=args.baseline)
                except ValueError:
                    if not args.json:
                        raise
                    print(json.dumps({"creator_contract_version": 2, "ok": False,
                                      "applied": False, "error": {
                                          "code": "invalid_visual_input",
                                          "message": "Invalid or unsafe visual comparison input"}},
                                     indent=2))
                    return 2
                passed = report.get("baseline", {}).get("passed", True)
                if args.json:
                    print(json.dumps({"creator_contract_version": 2, "ok": passed,
                                      "applied": False, "visual_qa": report}, indent=2))
                else:
                    print(f"RGB difference: {report['mean_absolute_rgb_error']:.4f} mean error, "
                          f"{report['changed_pixel_ratio']:.2%} changed pixels")
                    if "layout_issues" in report:
                        print(f"Declared panel/icon layout issues: {len(report['layout_issues'])}")
                    if "tolerance" in report:
                        print("Tolerance-adjusted changes: "
                              f"{report['tolerance']['changed_pixel_ratio']:.2%}")
                    if "baseline" in report:
                        print(f"Approved baseline: {'PASS' if passed else 'REGRESSION'}")
                    for artifact in ("overlay", "heatmap", "tolerant_heatmap"):
                        if artifact in report:
                            print(f"Created private {artifact}: {report[artifact]}")
                    print("Read-only comparison; no desktop change or fidelity certification")
                return 0 if passed else 3
            if args.action in ("capture", "shot"):
                if args.nested or args.panel != "waybar" or args.recipe:
                    raise ValueError("de capture/shot accepts only screenshot options and --json")
                if args.action == "shot" and ((args.shot_mode == "output") != bool(args.monitor)):
                    raise ValueError("de shot --shot-mode output requires --monitor; other modes forbid it")
                if args.clipboard and args.output:
                    raise ValueError("de shot --clipboard cannot also save --output")
                from .de.capture import CaptureError, capture, copy_to_clipboard
                shot = args.action == "shot"
                version_key = "riceshot_version" if shot else "creator_contract_version"
                try:
                    if args.clipboard:
                        report = copy_to_clipboard(mode=args.shot_mode or "full",
                                                   monitor=args.monitor)
                    elif shot:
                        report = capture(args.output, mode=args.shot_mode or "full",
                                         monitor=args.monitor)
                    else:
                        report = capture(args.output)
                except CaptureError as exc:
                    if not args.json:
                        raise
                    print(json.dumps({version_key: 1, "ok": False,
                                      "error": {"code": exc.code, "message": str(exc)}},
                                     indent=2))
                    return 2
                if args.json:
                    print(json.dumps({version_key: 1, "ok": True,
                                      "capture": report}, indent=2))
                else:
                    if args.clipboard:
                        print(f"Copied Wayland {report['mode']} PNG to clipboard "
                              f"({report['width']}x{report['height']})")
                    else:
                        print(f"Captured Wayland {report['mode']}: {report['path']} "
                              f"({report['width']}x{report['height']})")
                    print("The screenshot may contain private screen data")
                return 0
            if args.action in ("night-shift", "night-shift-toggle"):
                if args.nested or args.recipe or args.panel != "waybar" or args.json:
                    raise ValueError("de night-shift takes no other options")
                from .de import night_shift
                try:
                    if args.action == "night-shift-toggle":
                        night_shift.toggle()
                except (RuntimeError, ValueError) as exc:
                    print(f"RiceBowl: Night Shift: {exc}", file=sys.stderr)
                    return 2
                saved = night_shift.load()
                from .de import daily_tools
                print(f"Night Shift: {'on' if night_shift.active() else 'off'}; "
                      f"saved schedule: {saved['mode']}; backend: {daily_tools.night_light_backend() or 'none'}")
                return 0
            if args.action == "win10-chrome":
                from .de import ten_chrome
                print("Window frames: " + ("updated" if ten_chrome.refresh() else "unchanged"))
                return 0
            if args.action in ("luna-sounds", "luna-sounds-on", "luna-sounds-off"):
                if args.nested or args.recipe or args.panel != "waybar" or args.json:
                    raise ValueError("de luna-sounds takes no other options")
                from .de import luna_sounds
                if args.action != "luna-sounds":
                    luna_sounds.save(args.action == "luna-sounds-on")
                state = "on" if luna_sounds.enabled() else "off"
                player = luna_sounds.player() or "none (install pipewire-bin or pulseaudio-utils)"
                print(f"Luna sounds: {state} (next Luna login); player: {player}")
                return 0
            if args.action == "sound":
                if args.nested or args.recipe or args.panel != "waybar" or args.json or not args.event:
                    raise ValueError("de sound takes only --event NAME and optionally --look")
                from .de import rice_sounds
                # Fire and forget: no sound player, a disabled rice or a missing file is silent.
                rice_sounds.play(args.event, args.look)
                return 0
            if args.power_action is not None or args.query:
                if args.action != "power":
                    raise ValueError("--query/--action only apply to de power")
            if args.action == "power":
                # Fixed argv, JSON only: used by the native Luna Turn Off /
                # Log Off dialogs after an explicit button confirmation.
                if args.query == (args.power_action is not None) or args.recipe \
                        or args.panel != "waybar" or args.output:
                    raise ValueError("de power takes exactly one of --query or --action")
                from .de import settings_backend as power
                try:
                    if args.query:
                        report = {"power_version": 1, "ok": True,
                                  "query": power.power_query(nested=args.nested)}
                    else:
                        if args.power_action == "log-off":
                            power.log_off(nested=args.nested, force=args.force)
                        else:
                            power.power_action(args.power_action, nested=args.nested,
                                               force=args.force)
                        report = {"power_version": 1, "ok": True, "action": args.power_action}
                except power.SettingsError as exc:
                    code = ("cancelled" if isinstance(exc, power.AppsCancelled)
                            else "apps-open" if isinstance(exc, power.AppsOpen)
                            else "denied" if isinstance(exc, power.SettingsDenied)
                            else "timeout" if isinstance(exc, power.PowerTimeout)
                            else "nested" if "nested" in str(exc) else "failed")
                    print(json.dumps({"power_version": 1, "ok": False,
                                      "error": {"code": code, "message": str(exc)}}))
                    # Cancel in the waiting dialog is the owner's decision, not a failure.
                    return 0 if code == "cancelled" else 2
                print(json.dumps(report))
                return 0
            if args.action == "helper":
                if args.nested or args.recipe or args.panel != "waybar" or args.output:
                    raise ValueError("de helper accepts only --helper-id and --json")
                from .de import helpers
                if args.helper_id is not None:
                    if args.json:
                        raise ValueError("de helper --helper-id starts a program; no --json")
                    try:
                        return helpers.run(args.helper_id)
                    except helpers.HelperError as exc:
                        raise ValueError(str(exc)) from exc
                report = helpers.snapshot()
                if args.json:
                    print(json.dumps(report, indent=2, sort_keys=True))
                else:
                    print("RiceBowl helper programs (read-only)")
                    for name, row in report["helpers"].items():
                        detail = (f"{row['argv'][0]} ({row['source']})" if row["state"] == "ok"
                                  else row["reason"])
                        print(f"  {name}: {row['state']}: {detail}")
                        for note in row["notes"]:
                            print(f"    note: {note}")
                    if report["config_error"]:
                        print(f"  helpers.json ignored: {report['config_error']}")
                return 0
            if args.action == "keyboard":
                # P1-5: session-only layout (private labwc environment +
                # reconfigure). JSON result; never writes system configuration.
                if args.nested or args.recipe or args.panel != "waybar" or args.output \
                        or (args.layout is not None and args.cycle):
                    raise ValueError("de keyboard takes at most one of --layout or --cycle")
                from .de import keyboard_layout
                try:
                    if args.cycle:
                        report = keyboard_layout.cycle()
                    elif args.layout is not None:
                        report = keyboard_layout.switch(args.layout)
                    else:
                        report = keyboard_layout.status()
                except (keyboard_layout.LayoutError, OSError) as exc:
                    print(json.dumps({"keyboard_version": 1, "ok": False, "error": str(exc)}))
                    return 2
                print(json.dumps({"keyboard_version": 1, "ok": True, **report}))
                return 0
            if args.action == "drive-eject":
                if not args.drive_path:
                    raise ValueError("de drive-eject requires --drive-path")
                from .de import udisks_watch
                ok, message = udisks_watch.eject_by_path(args.drive_path)
                print(message, file=sys.stdout if ok else sys.stderr)
                return 0 if ok else 2
            if args.action in ("ricecooker-check", "ricecooker-install", "ricecooker-login"):
                from .de import ricecooker
                if args.action == "ricecooker-login":
                    return ricecooker.login_check()
                if args.action == "ricecooker-check" and not args.json:
                    from .de import ui_catalog
                    rc = ricecooker.status()
                    print("RiceCooker: " + (ui_catalog.translate("Update sources: {}").format(rc["summary"])
                                            if rc["summary"] else ui_catalog.translate(rc["reason"])))
                try:
                    updates = ricecooker.check()
                    if args.action == "ricecooker-install" and updates:
                        result = ricecooker.install([u.package_id for u in updates])
                        print(json.dumps(result) if args.json else
                              f"Installed {result['installed']} updates"
                              + ("; restart required" if result["reboot"] else ""))
                        return 0
                except ricecooker.RiceCookerError as exc:
                    from .de import ui_catalog
                    print(f"RiceCooker: {ui_catalog.translate(str(exc))}", file=sys.stderr)
                    return 2
                if args.json:
                    print(json.dumps({"ricecooker_version": 1, "backends": ricecooker.status()["backends"],
                                      "updates": ricecooker.as_json(updates)}))
                else:
                    for update in updates:
                        print(f"{update.kind:<11} {update.name} {update.version} ({update.repo})")
                    print(f"{len(updates)} update(s) pending")
                return 0
            if args.action == "desktop-icon":
                if not args.item or not Path(args.item).is_absolute():
                    raise ValueError("de desktop-icon requires one absolute --item PATH")
                from .de import desktop_icons
                return desktop_icons.launch(Path(args.item))
            if args.action == "app-uninstall":
                if not args.desktop_file or not Path(args.desktop_file).is_absolute():
                    raise ValueError("de app-uninstall requires one absolute --desktop-file PATH")
                from .de import app_uninstall
                return app_uninstall.launch(Path(args.desktop_file))
            if args.desktop_file is not None:
                raise ValueError("--desktop-file only applies to de app-uninstall")
            if args.action == "terminal":
                from .de import helpers as de_helpers, terminal_skins
                try:
                    return terminal_skins.launch(args.cwd, args.look)
                except de_helpers.HelperError as exc:
                    print(f"RiceBowl: {exc}", file=sys.stderr)
                    return 1
            if args.action == "fetch":
                from .de import ricefetch
                sys.stdout.write(ricefetch.render(args.look, color=sys.stdout.isatty()))
                return 0
            if args.action == "weather-refresh":
                from .de import weather
                return weather.refresh()
            if args.action != "desktop-icon" and args.item is not None:
                raise ValueError("--item only applies to de desktop-icon")
            if args.action == "screenshot-preview":
                if len(args.share_path) != 1 or not Path(args.share_path[0]).is_absolute():
                    raise ValueError("de screenshot-preview requires one absolute --share-path FILE")
                from .de import shot_preview
                return shot_preview.show(Path(args.share_path[0]))
            if args.action in ("screenshot", "drive-watch", "computer"):
                if args.nested or args.recipe or args.panel != "waybar" or args.json or args.output:
                    raise ValueError(f"de {args.action} takes no other options")
                if args.action == "screenshot":
                    if args.shot_ui:
                        if args.window or args.shot_timer:
                            raise ValueError("de screenshot --shot-ui takes no other options")
                        from .de import screenshot_panel
                        return screenshot_panel.launch()
                    from .de.capture import take_screenshot
                    return take_screenshot(window=args.window, delay=args.shot_timer)
                if args.action == "drive-watch":
                    from .de import udisks_watch
                    return udisks_watch.run()
                from .de import drive_view
                from .de.capture import balloon
                return drive_view.open_computer(notify=lambda title, body: balloon(
                    title, body, icon="computer"))
            if args.action == "battery-watch":
                from .de import battery_watch
                return battery_watch.run()
            if args.action == "supervisor-helper":
                from .de import rust_supervisor
                return rust_supervisor.helper_main(
                    op=args.sup_op,
                    active=args.sup_active,
                    tx=args.sup_tx,
                    reset_hotkeys=args.sup_reset_hotkeys,
                )
            if args.action == "energy":
                from .de import energy_policy
                try:
                    changes = {}
                    for item in args.energy_set:
                        key, _, value = item.partition("=")
                        changes[key] = int(value) if key.endswith("_s") and value.isdigit() else value
                    policy = energy_policy.save(changes) if changes else energy_policy.load()[0]
                except energy_policy.EnergyError as exc:
                    print(f"RiceBowl: {exc}", file=sys.stderr)
                    return 1
                print(json.dumps(policy, sort_keys=True))
                return 0
            if args.action == "lock":
                if args.nested or args.recipe or args.panel != "waybar" or args.json:
                    raise ValueError("de lock is a full-session action; no preview or JSON output")
                from .de.lock import ScreenLockError, announce_failure, lock_screen
                try:
                    result = lock_screen()
                except ScreenLockError as exc:
                    announce_failure(str(exc))  # visible notice; exit status unchanged
                    raise
                if not result["riceclip_cleared"] and not result["riceclip_inactive"]:
                    print("RiceBowl: screen locked, but RiceClip cleanup was not confirmed",
                          file=sys.stderr)
                return 0
            if args.action == "share-nearby":
                if args.nested or args.recipe or args.output or args.panel != "waybar":
                    raise ValueError("de share-nearby takes only --share-path and --json")
                from .de import share_nearby
                state = share_nearby.status()
                if args.json and not args.share_path:
                    print(json.dumps({"share_nearby_version": 1, "available": state["available"],
                                      "reason": state["reason"], "hint": state["hint"]}, indent=2))
                    return 0 if state["available"] else 2
                try:
                    outcome = share_nearby.open_app(args.share_path, state=state)
                except RuntimeError as exc:
                    print(f"RiceBowl: {exc} {state['hint']}".strip(), file=sys.stderr)
                    return 2
                print("RiceBowl: LocalSend opened" + (" with your files" if outcome.endswith("files")
                      else ". Add files in the app."))
                return 0
            if args.action == "emoji":
                if args.json or args.nested or args.recipe or args.output:
                    raise ValueError("de emoji takes no options")
                from .de import emoji_picker
                emoji_picker.launch()
                return 0
            if args.action == "clip":
                if args.nested or args.recipe or args.panel != "waybar" or args.output:
                    raise ValueError("de clip accepts only RiceClip options and --json")
                if args.clip_index is not None and args.clip_op != "copy":
                    raise ValueError("--clip-index only applies to de clip --clip-op copy")
                if args.clip_op == "copy" and args.clip_index is None:
                    raise ValueError("de clip --clip-op copy requires --clip-index")
                from .de import clip
                try:
                    if args.clip_op == "gui":
                        if args.json:
                            raise ValueError("de clip --clip-op gui does not support --json")
                        from .de.clip_ui import launch
                        launch()
                        return 0
                    if args.clip_op == "watch":
                        def ready():
                            if args.json:
                                print(json.dumps({"riceclip_version": 1, "ok": True,
                                                  "watching": True, "persistent": False}),
                                      flush=True)
                            else:
                                print("RiceClip watching Wayland selection "
                                      "(Ctrl+C to clear history and stop)", flush=True)

                        clip.watch(on_ready=ready)
                        return 0
                    if args.clip_op == "ingest":
                        clip.ingest()
                        return 0
                    report = clip.request(args.clip_op or "status", index=args.clip_index)
                except clip.ClipError as exc:
                    if not args.json:
                        raise
                    print(json.dumps({"riceclip_version": 1, "ok": False,
                                      "error": {"code": exc.code, "message": str(exc)}},
                                     indent=2))
                    return 2
                if args.json:
                    print(json.dumps({"riceclip_version": 1, **report}, ensure_ascii=False,
                                     indent=2))
                elif args.clip_op == "list":
                    for item in report["items"]:
                        print(f"{item['index']:2}: {item['preview']!r}")
                else:
                    print(f"RiceClip {args.clip_op or 'status'}: {report}")
                return 0
            if args.action == "render":
                if args.nested or args.panel != "waybar":
                    raise ValueError("de render accepts --recipe, --output, --width, --height, --scale and --json")
                from .de.render import DEFAULT_HEIGHT, DEFAULT_WIDTH, RenderError, render
                try:
                    report = render(args.recipe, args.output,
                                    width=DEFAULT_WIDTH if args.width is None else args.width,
                                    height=DEFAULT_HEIGHT if args.height is None else args.height,
                                    scale=1.0 if args.scale is None else args.scale)
                except RenderError as exc:
                    if not args.json:
                        raise
                    print(json.dumps({"creator_contract_version": 1, "ok": False,
                                      "error": {"code": exc.code, "message": str(exc)}},
                                     indent=2))
                    return 2
                if args.json:
                    print(json.dumps({"creator_contract_version": 1, "ok": True,
                                      "render": report}, indent=2))
                else:
                    print(f"Rendered {report['recipe']['id']} in isolated labwc: {report['output']['path']}")
                    print("No active desktop changes; visual and interaction fidelity are not certified")
                return 0
            if args.action in ("render-matrix", "render-matrix-inspect"):
                if args.nested or args.panel != "waybar" or (args.action == "render-matrix" and
                        (not args.recipe or args.output is None or args.matrix is not None)) or (
                        args.action == "render-matrix-inspect" and
                        (args.recipe or args.output or args.matrix is None)):
                    raise ValueError("Use render-matrix --recipe ID --output NEW.zip, or "
                                     "render-matrix-inspect --matrix FILE.zip")
                from .de.render_matrix import MatrixError, inspect_matrix, render_matrix
                from .de.render import RenderError
                try:
                    report = (render_matrix(args.recipe, args.output)
                              if args.action == "render-matrix" else inspect_matrix(args.matrix))
                except (MatrixError, RenderError) as exc:
                    if not args.json:
                        raise
                    print(json.dumps({"creator_contract_version": 1, "ok": False,
                                      "error": {"code": exc.code, "message": str(exc)}},
                                     indent=2))
                    return 2
                if args.json:
                    print(json.dumps({"creator_contract_version": 1, "ok": True,
                                      "matrix": report}, indent=2))
                else:
                    print(f"Verified {len(report['cases'])} real isolated Wayland captures: "
                          f"{report['archive']}")
                    print("No desktop change; visual and functional fidelity remain unverified")
                return 0
            if args.action in ("draft-check", "draft-edit"):
                if (args.nested or args.panel != "waybar" or not args.recipe or not args.edit
                        or (args.action == "draft-edit" and not args.output)
                        or (args.action == "draft-check" and args.output)):
                    raise ValueError("de draft-check needs --recipe and --edit; "
                                     "de draft-edit additionally requires --output")
                from .de.drafts import DraftError, check_edit, create_edit, invalid_edit
                try:
                    if args.action == "draft-check":
                        result = check_edit(recipe_token=args.recipe, edit_source=args.edit,
                                            expected_sha256=args.expect_sha256)
                    else:
                        result = create_edit(recipe_token=args.recipe, edit_source=args.edit,
                                             destination=args.output,
                                             expected_sha256=args.expect_sha256,
                                             expected_draft_sha256=args.expect_draft_sha256)
                except DraftError as exc:
                    if not args.json:
                        raise
                    print(json.dumps(invalid_edit(exc), indent=2))
                    return 2
                if args.json:
                    print(json.dumps(result, indent=2, ensure_ascii=False))
                elif args.action == "draft-check":
                    print(f"Valid edit for {result['recipe_id']}: {len(result['changes'])} changes")
                    print(f"Reviewed source fingerprint: {result['source_semantic_sha256']}")
                    print("Read-only preflight; no file created and no desktop change")
                else:
                    print(f"Created private draft for {result['recipe_id']} ({len(result['changes'])} changes)")
                    print(f"Review/preview: ricebowl de review --recipe {shlex.quote(str(args.output))}")
                    print("Not applied or selected; the original recipe remains unchanged")
                return 0
            if args.action == "support-bundle":
                if args.nested or args.recipe or args.panel != "waybar":
                    raise ValueError("de support-bundle accepts only --out and --json")
                if args.out is None:
                    raise ValueError("de support-bundle requires --out FILE")
                from .de import support_bundle
                try:
                    summary = support_bundle.create(args.out)
                except support_bundle.BundleError as exc:
                    print(f"RiceBowl: {exc}", file=sys.stderr)
                    return 1
                if args.json:
                    print(json.dumps(summary, indent=2))
                else:
                    support_bundle.main_summary(summary)
                return 0
            if args.action == "recipes":
                if args.nested or args.panel != "waybar":
                    raise ValueError("de recipes accepts only --recipe and --json")
                from .de.recipes import BUILTINS, imported_recipes, load
                recipes = ([load(args.recipe)] if args.recipe else
                           [load(name) for name in BUILTINS]
                           + [item for item, _ in imported_recipes()])
                if args.json:
                    print(json.dumps([{"id": item.recipe_id, "name": item.name,
                                      "position": item.position, "height": item.height}
                                     for item in recipes], indent=2))
                else:
                    for item in recipes:
                        print(f"{item.recipe_id}: {item.name} ({item.position}, {item.height}px)")
                return 0
            if args.recipe or args.panel != "waybar":
                raise ValueError("--recipe and --panel only apply to de start")
            if args.nested:
                raise ValueError("--nested only applies to de start")
            from .de.diagnostics import inspect
            report = inspect()
            if args.json:
                print(json.dumps(report.as_dict(), indent=2))
            else:
                print(f"RiceBowl DE / labwc preflight (current session: {report.session_type})")
                for check in report.checks:
                    print(f"[{check.status.upper():8}] {check.label}: {check.detail}")
                print("Nested preview prerequisites: " +
                      ("available" if report.nested_prerequisites_ready else "incomplete"))
                print("Wayland login prerequisites: " +
                      ("available" if report.login_prerequisites_ready else "incomplete"))
                print("Native login prerequisites: " +
                      ("available" if report.native_login_prerequisites_ready else "incomplete"))
                print("Actual login, portal consent and hardware acceptance: not verified")
            return 0 if report.login_prerequisites_ready else 1
        if args.command in (None, "gui"):
            from .gui import run
            return run()
        if args.command == "hub":
            from .hub import run
            return run()
        if args.command == "creator":
            from .creator_gui import run
            return run()
        if args.command == "preview":
            from .preview import run
            return run()
        if args.command == "aero-shell":
            from .aero_shell import run
            suffix = ["--quit"] if args.quit else ["--control"] if args.control else ["--toggle-menu"] if args.toggle_menu else []
            return run(["ricehub-aero-shell", *suffix])
        if args.command == "windows10-shell":
            from .ten_shell import run
            suffix = ["--quit"] if args.quit else ["--actions"] if args.actions else ["--toggle-menu"] if args.toggle_menu else []
            return run(["ricehub-ten-shell", *suffix])
        if args.command in ("winxp-shell", "winclassic-shell", "chromeos-shell", "frutiger-shell"):
            from .aero_shell import run
            profile = args.command.removesuffix("-shell")
            if profile == "frutiger" and args.trace_path:
                from .interaction_trace import trace_path
                print(trace_path())
                return 0
            suffix = (["--trace-actions"] if profile == "frutiger" and args.trace_actions else
                      ["--trace-stop"] if profile == "frutiger" and args.trace_stop else
                      ["--quit"] if args.quit else ["--control"] if args.control else
                      ["--toggle-menu"] if args.toggle_menu else [])
            return run([f"ricehub-{profile}-shell", *suffix], profile=profile)
        if args.command in ("session-menu", "session-control"):
            from .session_shortcuts import dispatch
            dispatch("menu" if args.command == "session-menu" else "control")
            return 0
        if args.command == "session-keys-restore":
            from .session_shortcuts import restore_bindings
            for warning in restore_bindings():
                print("Shortcut warning:", warning, file=sys.stderr)
            return 0
        if args.command == "winxp-desktop":
            from .luna_desktop import desktop_path, manage

            changed, preserved = manage(args.action)
            print("XP desktop:", desktop_path())
            for name in changed:
                print(" ", "Installed" if args.action == "install" else "Removed", name)
            for name in preserved:
                print("  Preserved", name)
            if args.action == "status" and not preserved:
                print("  No XP shortcuts currently installed")
            return 0
        if args.command == "session-sync":
            from .shell_session import login_reconcile
            warnings = login_reconcile()
            for warning in warnings:
                print("Session warning:", warning, file=sys.stderr)
            return 1 if warnings else 0
        if args.command == "rice":
            from .rice import RiceError, apply as apply_rice, plan as plan_rice, restore as restore_rice
            if args.action == "restore":
                if args.style is not None:
                    raise RiceError("Restore takes no style argument")
                backup = restore_rice()
                print("Desktop restored from:", backup)
                from .rice import XfceBackend
                try:
                    theme = XfceBackend().get("xfconf", "xsettings", "/Net/ThemeName")
                    from .shell_session import sync_theme
                    for warning in sync_theme(theme):
                        print("Taskbar warning:", warning, file=sys.stderr)
                except (OSError, RuntimeError) as exc:
                    print("Taskbar warning:", exc, file=sys.stderr)
                skipped_file = backup / "skipped.json"
                if skipped_file.is_file():
                    skipped = json.loads(skipped_file.read_text(encoding="utf-8"))
                    print("Preserved newer edits (not overwritten):", ", ".join(skipped))
            elif args.style is None:
                raise RiceError("Choose night or day (example: macrice rice plan night)")
            elif args.action == "repair-assets":
                from .rice import repair_assets
                backups = repair_assets(args.style)
                print("RiceBowl asset repair complete. Original assets archived at:")
                for backup in backups:
                    print(" ", backup)
                print("Review these backups before deletion; now choose Apply rice.")
            elif args.action == "plan":
                changes, _, _, _ = plan_rice(args.style)
                number = sum(item["before"] != item["after"] for item in changes)
                print(f"{args.style.title()} Rice is available. {number} desktop settings would change.")
                print("Themes, icons, fonts and wallpaper were validated; this was read-only.")
            else:
                print("Rice applied; backup:", apply_rice(args.style))
                from .shell_session import install_login_reconciler
                try:
                    install_login_reconciler()
                except OSError as exc:
                    print("Session autostart warning:", exc, file=sys.stderr)
                from .shell_session import sync_theme
                from .rice import STYLES
                for warning in sync_theme(STYLES[args.style].gtk):
                    print("Taskbar warning:", warning, file=sys.stderr)
            return 0
        if args.command == "performance":
            from .performance import (apply_profile, current_wayland_session_config,
                                      desktop_session_report, measure_processes, summarize_samples)
            if args.wayland_session and args.profile != "desktop":
                raise ValueError("--wayland-session applies only to performance desktop")
            if args.profile in ("report", "desktop"):
                if not 1 <= args.samples <= 9:
                    raise ValueError("--samples must be between 1 and 9")
                desktop = args.profile == "desktop"
                session_config = (current_wayland_session_config(os.environ)
                                  if args.wayland_session else None)
                options = {"include_desktop": True} if desktop else {}
                if session_config is not None:
                    options["session_config"] = session_config
                samples = [measure_processes(**options) for _ in range(args.samples)]
                result = (desktop_session_report(samples, session_config=session_config)
                          if desktop else summarize_samples(samples))
                if args.json:
                    print(json.dumps(result, indent=2))
                    return 0
                if not result["components"]:
                    print("No recognized XFCE/Wayland/RiceBowl processes found for this user." if desktop else
                          "No RiceBowl components or Plank processes found for this user.")
                for item in result["components"]:
                    pss = f"{item['pss_kib'] / 1024:.1f} MiB" if item["pss_kib"] is not None else "unavailable"
                    cpu = f"{item['cpu_percent']:.1f}%" if item["cpu_percent"] is not None else "unavailable"
                    threads = str(item["threads"]) if item["threads"] is not None else "unavailable"
                    role = f" [{item['role']}]" if desktop else ""
                    print(f"{item['name']}{role} (PID {item['pid']}): PSS {pss} · CPU {cpu} · Threads {threads}")
                if result["total_pss_kib"] is not None:
                    print(f"Sampled total PSS: {result['total_pss_kib'] / 1024:.1f} MiB"
                          + (" (partial)" if result["partial"] else ""))
                if desktop:
                    total = result["xfce_pss_kib"]
                    print("XFCE sampled PSS: " + (f"{total / 1024:.1f} MiB" if total is not None
                                                   else "unavailable"))
                    wayland = result["wayland_pss_kib"]
                    print("Wayland sampled PSS: " + (
                        f"{wayland / 1024:.1f} MiB" if wayland is not None else "unavailable"))
                    for warning in result["warnings"]:
                        print("Overlap warning:", warning)
                    print("Read-only inventory: core/shared services were not stopped.")
                    print(result["scope_note"])
            else:
                if args.json or args.samples != 3:
                    raise ValueError("--json and --samples apply only to performance report/desktop")
                print(f"Performance profile {args.profile} applied; backup:", apply_profile(args.profile))
            return 0
        if args.command == "inspect":
            print(json.dumps(detect().as_dict(), indent=2, ensure_ascii=False))
            return 0
        if args.command == "doctor":
            from .doctor import diagnose, summary
            checks = diagnose(style=args.style)
            if args.json:
                print(json.dumps({"checks": [item.as_dict() for item in checks],
                                  "summary": dict(zip(("ok", "warning", "info"), summary(checks)))},
                                 indent=2, ensure_ascii=False))
            else:
                for item in checks:
                    print(f"[{item.status.upper():7}] {item.message}")
                    if item.advice:
                        print("          " + item.advice)
                ok, warnings, optional = summary(checks)
                print(f"{ok} ready · {warnings} attention · {optional} optional")
            return 1 if any(item.status == "warning" for item in checks) else 0
        if args.command == "app-compat":
            from .app_compat import format_report, inspect_window
            report = inspect_window(window_id=args.window_id)
            print(json.dumps(report, indent=2, ensure_ascii=False) if args.json else format_report(report))
            return 0
        if args.command == "update":
            from .updater import UpdateError, apply as apply_update, inspect as inspect_update
            if args.action == "apply":
                if not args.yes:
                    raise UpdateError("Use update check --refresh first, then update apply --yes")
                if args.revision and (len(args.revision) != 40 or any(
                        character not in "0123456789abcdefABCDEF" for character in args.revision)):
                    raise UpdateError("--revision must be a full Git commit SHA (40 hex digits)")
                plan = apply_update(source=args.source, expected_revision=args.revision,
                                    preserve_checkout=args.preserve_checkout)
                print("RiceBowl updated to " + plan.available[:12] if plan.needed else
                      "RiceBowl already up to date")
                if plan.changed:
                    print(f"Source checkout not advanced: {len(plan.changed)} local change(s) preserved in place.")
                print("Restart the manager to load the new code; your desktop rice was not switched.")
            else:
                plan = inspect_update(source=args.source, refresh=args.refresh,
                                      allow_dirty=args.preserve_checkout)
                print("Local revision: " + plan.current[:12])
                print("Installed:      " + (plan.installed[:12] if plan.installed else "unknown (legacy installation)"))
                print("Available:      " + plan.available)
                if plan.changed:
                    print(f"Local files:    {len(plan.changed)} changed; a preserve-mode install will not advance the checkout")
                print(f"New source commits: {plan.commits}" +
                      (" — run update apply --yes (optionally --revision SHA) after review" if plan.needed else
                       " — installed version current (cached; use --refresh to check GitHub)"))
            return 0
        if args.command == "status":
            print("MacRice " + __version__)
            for name, value in installed_components().items():
                print(f"  {name}: {'installed' if value else 'not installed'}")
            appearance = detect()
            print("  XFCE GTK theme:", appearance.gtk_theme or "not detected")
            print("  Icon theme:", appearance.icon_theme or "not detected")
            if appearance.plank_theme:
                print("  Plank theme:", appearance.plank_theme)
            return 0
        if args.command == "dock":
            from .plank import installed, open_dock, preferences
            if args.action == "preferences":
                print(open_dock(show_preferences=True))
            else:
                print("Plank:", "installed" if installed() else "not installed")
                print(json.dumps(preferences().__dict__, indent=2, ensure_ascii=False))
            return 0
        if args.command == "install":
            install(InstallOptions(args.dry_run, args.no_start, args.bar_autostart))
            return 0
        if args.command == "theme":
            backup = apply_preset(args.preset)
            print(f"Applied {args.preset} to MacMenu, Control Center and MacBar.")
            print("Backups:", backup)
            print("Running MacRice apps reload their theme automatically.")
            return 0
        if args.command == "open":
            open_component(args.component)
            return 0
    except (InstallationError, ValueError, OSError, RuntimeError) as exc:
        print("MacRice:", exc, file=sys.stderr)
        return 1
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
