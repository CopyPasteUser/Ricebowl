"""Uninstall an application from the Start menus (right-click "Uninstall").

``ricebowl de app-uninstall --desktop-file PATH`` finds the package that owns the
.desktop file (``dpkg -S`` / ``pacman -Qo`` / ``rpm -qf``, or the Flatpak app id for
launchers in a Flatpak exports dir), simulates the removal (``apt-get -s remove`` /
``pacman -R -p`` / ``dnf remove --assumeno``) and
refuses when the package is Essential/required/important, belongs to RiceBowl or
the core desktop, or would take other packages with it that are protected. The
owner confirms in a GTK dialog that lists the package, the freed size and any
extra packages; only then PackageKit (apt) or pkexec pacman/dnf, or flatpak uninstall, removes it
(polkit asks for the password; Flatpak --user needs none).
A launcher without an owning package is only offered as "delete the user
.desktop file" when it lives in the user's own applications folder.
Nothing runs resident; the dialog is on demand.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from . import package_backends as pb
from .ricecooker import RiceCookerError, _error_text, _packagekit, _progress

# Shared by every backend (see package_backends.py).
PROTECTED_NAMES = pb.PROTECTED_NAMES
PROTECTED_PREFIXES = pb.PROTECTED_PREFIXES
PROTECTED_PRIORITIES = frozenset({"required", "important"})


class UninstallError(RuntimeError):
    """A refusal or failure; the message is shown to the owner."""


@dataclass
class Plan:
    kind: str                       # "package", "user-file" or "refused"
    desktop_file: Path
    app_name: str = ""
    package: str = ""
    extras: list[str] = field(default_factory=list)
    size_kb: int | None = None
    reason: str = ""
    backend: str = "apt"            # apt, pacman, dnf or flatpak
    installation: str = ""          # flatpak: "user" or "system"


def _run(cmd: list[str], run=subprocess.run) -> subprocess.CompletedProcess:
    return run(cmd, capture_output=True, text=True, timeout=60, check=False,
               env={**os.environ, "LC_ALL": "C"})


def is_protected(name: str) -> bool:
    return pb.is_protected(name)


def app_name(desktop_file: Path) -> str:
    try:
        text = desktop_file.read_text(encoding="utf-8", errors="replace")[:65536]
    except OSError:
        return desktop_file.stem
    in_entry = False
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("["):
            in_entry = stripped == "[Desktop Entry]"
        elif in_entry and stripped.startswith("Name="):
            return stripped[5:].strip() or desktop_file.stem
    return desktop_file.stem


def owning_package(path: Path, run=subprocess.run, system: str = "apt") -> str | None:
    """Package that ships ``path`` (dpkg -S / pacman -Qo / rpm -qf), or None when none does."""
    for candidate in dict.fromkeys((str(path), os.path.realpath(path))):
        owner = pb.file_owner(system, candidate, run)
        if owner:
            return owner
    return None


def package_info(names: list[str], run=subprocess.run, system: str = "apt") -> dict[str, dict]:
    """Essential flag, priority and installed size (kB) per installed package."""
    return pb.package_info(system, names, run)


def simulate_removal(package: str, run=subprocess.run, system: str = "apt") -> list[str]:
    """Names the removal would take along besides ``package`` itself."""
    result = pb.simulate_removal(system, package, run)
    if isinstance(result, str):
        raise UninstallError(result)
    return result


def user_applications_dir(env: dict | None = None) -> Path:
    env = os.environ if env is None else env
    base = env.get("XDG_DATA_HOME") or ""
    root = Path(base) if base.startswith("/") else Path(env.get("HOME", "~")).expanduser() / ".local/share"
    return root / "applications"


def _flatpak_plan(desktop_file: Path, name: str, app_id: str, installation: str,
                  run, which) -> Plan:
    refuse = lambda reason: Plan("refused", desktop_file, name, app_id, reason=reason,  # noqa: E731
                                 backend="flatpak", installation=installation)
    if not which("flatpak"):
        return refuse(pb.MISSING_REASONS["flatpak"])
    if pb.is_protected(app_id) or "ricebowl" in app_id.lower():
        return refuse(f"{app_id} is part of the system or of RiceBowl and cannot be uninstalled here.")
    try:
        result = pb.run(["flatpak", "info", f"--{installation}", "--", app_id], run, 60)
    except (OSError, subprocess.SubprocessError):
        return refuse("The removal could not be checked.")
    if result.returncode != 0:
        return refuse("The package is not installed.")
    size = None
    for line in result.stdout.splitlines():
        if line.strip().startswith("Installed:"):
            size = pb.parse_size_kb(line.split(":", 1)[1])
    return Plan("package", desktop_file, name, app_id, [], size, backend="flatpak",
                installation=installation)


def plan(desktop_file: Path, run=subprocess.run, env: dict | None = None,
         which=shutil.which, release=None) -> Plan:
    """Decide what Uninstall would do for this launcher, or why it must not."""
    name = app_name(desktop_file)
    refuse = lambda reason: Plan("refused", desktop_file, name, reason=reason)  # noqa: E731
    if not desktop_file.is_absolute() or desktop_file.suffix != ".desktop" or not desktop_file.is_file():
        return refuse("This is not an application launcher file.")
    flat = pb.flatpak_app_id(desktop_file, (env or os.environ).get("HOME"))
    if flat:
        return _flatpak_plan(desktop_file, name, flat[0], flat[1], run, which)
    system = pb.system_backend(which, release)
    if system is None:
        return refuse(pb.NO_BACKEND)
    missing = pb.backend(system, which)
    if not missing.usable:
        return refuse(missing.reason)
    try:
        package = owning_package(desktop_file, run, system)
    except (OSError, subprocess.SubprocessError):
        return refuse("The package database could not be read.")
    if package is None:
        user_dir = user_applications_dir(env)
        if desktop_file.parent == user_dir and not desktop_file.is_symlink():
            return Plan("user-file", desktop_file, name)
        return refuse("No installed package owns this launcher, so there is nothing to uninstall "
                      "(Snap and AppImage applications are not handled yet).")
    try:
        infos = package_info([package], run, system)
        extras = simulate_removal(package, run, system)
        extra_infos = package_info(extras, run, system) if extras else {}
    except (OSError, subprocess.SubprocessError):
        return refuse("The removal could not be checked.")
    except UninstallError as exc:
        return refuse(str(exc))
    info = infos.get(package)
    if info is None:
        return refuse("The package is not installed.")
    if (info["essential"] or info["priority"] in PROTECTED_PRIORITIES or is_protected(package)):
        return refuse(f"{package} is part of the system or of RiceBowl and cannot be uninstalled here.")
    blocked = [e for e in extras if is_protected(e)
               or extra_infos.get(e, {}).get("essential")
               or extra_infos.get(e, {}).get("priority") in PROTECTED_PRIORITIES]
    if blocked:
        return Plan("refused", desktop_file, name, package, extras, info["size_kb"],
                    "Removing it would also remove system packages: " + ", ".join(blocked) + ".",
                    backend=system)
    total = (info["size_kb"] or 0) + sum(extra_infos.get(e, {}).get("size_kb") or 0 for e in extras)
    return Plan("package", desktop_file, name, package, extras, total or None, backend=system)


def format_size(kb: int | None) -> str:
    if not kb:
        return ""
    return f"{kb / 1024:.1f} MB" if kb >= 1024 else f"{kb} kB"


def remove_package(package: str, extras: list[str], *, progress=None, backend: str = "apt",
                   installation: str = "user", which=shutil.which, runner=subprocess.run) -> None:
    """Remove through PackageKit (apt) or pkexec pacman/dnf; Flatpak uses flatpak itself."""
    if is_protected(package) and backend != "flatpak":
        raise UninstallError(f"{package} is part of the system or of RiceBowl and cannot be uninstalled here.")
    if backend == "flatpak":
        if not which("flatpak"):
            raise UninstallError(pb.MISSING_REASONS["flatpak"])
        if progress:
            progress(-1, "flatpak uninstall")
        cmd = ["flatpak", "uninstall", f"--{installation}", "--noninteractive", "-y", "--", package]
        _run_removal(cmd, runner)
        return
    use_packagekit = False
    if backend == "apt":
        try:
            _packagekit()
            use_packagekit = True
        except RiceCookerError:
            pass
    if not use_packagekit:
        if not which("pkexec"):
            raise UninstallError(pb.MISSING_REASONS["pkexec"])
        if progress:
            progress(-1, "pkexec")
        _run_removal(pb.removal_command(backend, package), runner)
        return
    pk = _packagekit()
    client = pk.Client()
    try:
        resolved = client.resolve(pk.filter_bitfield_from_string("installed"), [package], None,
                                  _progress(None), None)
        ids = [p.get_id() for p in resolved.get_package_array() if p.get_id().split(";")[0] == package]
        if not ids:
            raise UninstallError("The package is not installed.")
        client.remove_packages(pk.transaction_flag_bitfield_from_string("none"), ids[:1],
                               bool(extras), False, None, _progress(progress), None)
    except UninstallError:
        raise
    except Exception as exc:  # GLib.Error: PackageKit owns the failure detail
        raise UninstallError(_error_text(exc)) from exc


def _run_removal(cmd: list[str], runner) -> None:
    try:
        result = pb.run(cmd, runner, 3600)
    except (OSError, subprocess.SubprocessError) as exc:
        raise UninstallError(str(exc)) from exc
    if result.returncode in (126, 127) and cmd[0] == "pkexec":
        raise UninstallError("Authorisation was refused or cancelled")
    if result.returncode != 0:
        raise UninstallError(pb.first_line(result, "The removal failed"))


def delete_user_file(desktop_file: Path) -> None:
    try:
        desktop_file.unlink()
    except OSError as exc:
        raise UninstallError(str(exc.strerror or exc)) from exc


def launch(desktop_file: Path) -> int:
    """The confirm dialog, then the removal. Exit 0 done, 1 cancelled, 2 refused/failed."""
    import gi
    gi.require_version("Gtk", "3.0")
    from gi.repository import GLib, Gtk

    from . import ui_catalog
    _ = ui_catalog.translate

    def message(kind, title, text, buttons=None):
        dialog = Gtk.MessageDialog(message_type=kind, text=title, secondary_text=text)
        if buttons:
            dialog.add_buttons(*buttons)
        else:
            dialog.add_button(_("Close"), Gtk.ResponseType.CLOSE)
        answer = dialog.run()
        dialog.destroy()
        return answer

    the_plan = plan(desktop_file)
    title = _("Uninstall {name}?").replace("{name}", the_plan.app_name)
    if the_plan.kind == "refused":
        message(Gtk.MessageType.WARNING, _("{name} cannot be uninstalled").replace("{name}", the_plan.app_name),
                _(the_plan.reason))
        return 2
    if the_plan.kind == "user-file":
        detail = _("This launcher is not part of an installed package. Only its menu entry "
                   "({path}) will be deleted.").replace("{path}", str(desktop_file))
    else:
        lines = [_("Package: {package}").replace("{package}", the_plan.package)]
        if the_plan.size_kb:
            lines.append(_("Disk space freed: {size}").replace("{size}", format_size(the_plan.size_kb)))
        if the_plan.extras:
            lines.append(_("These packages will be removed too:") + " " + ", ".join(the_plan.extras))
        if the_plan.backend != "flatpak" or the_plan.installation == "system":
            lines.append(_("You will be asked for your password."))
        detail = "\n".join(lines)
    if message(Gtk.MessageType.QUESTION, title, detail,
               (_("Cancel"), Gtk.ResponseType.CANCEL, _("Uninstall"), Gtk.ResponseType.OK)) != Gtk.ResponseType.OK:
        return 1

    outcome: dict[str, str | None] = {"error": None}
    if the_plan.kind == "user-file":
        try:
            delete_user_file(desktop_file)
        except UninstallError as exc:
            outcome["error"] = str(exc)
    else:
        working = Gtk.Window(title=_("Uninstalling…"), modal=True)
        working.set_default_size(360, 0)
        try:
            from . import window_anim
            window_anim.attach(working, fade_out=False)
        except Exception:  # noqa: BLE001 - animation must never block uninstall
            pass
        working.set_border_width(14)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        status = Gtk.Label(label=_("Waiting for authorisation…"), xalign=0)
        bar = Gtk.ProgressBar()
        box.pack_start(status, False, False, 0)
        box.pack_start(bar, False, False, 0)
        working.add(box)
        working.show_all()
        import threading

        def work():
            try:
                remove_package(the_plan.package, the_plan.extras, backend=the_plan.backend,
                               installation=the_plan.installation or "user",
                               progress=lambda pct, text: GLib.idle_add(update, pct, text))
            except UninstallError as exc:
                outcome["error"] = str(exc)
            GLib.idle_add(Gtk.main_quit)

        def update(pct, text):
            status.set_text(text or _("Uninstalling…"))
            if pct >= 0:
                bar.set_fraction(pct / 100)
            else:
                bar.pulse()
            return False

        threading.Thread(target=work, daemon=True).start()
        Gtk.main()
        working.destroy()
    if outcome["error"]:
        message(Gtk.MessageType.ERROR, _("Uninstall failed"), _(outcome["error"]))
        return 2
    from .desktop_icons import notify_shell
    notify_shell()
    message(Gtk.MessageType.INFO, _("{name} was uninstalled").replace("{name}", the_plan.app_name), "")
    return 0
