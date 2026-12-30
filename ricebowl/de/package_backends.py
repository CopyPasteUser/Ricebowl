"""Package manager backends shared by RiceCooker (updates) and Uninstall.

Detection looks at the tools that really exist (``shutil.which``) and at
``/etc/os-release``. Nothing here fakes state: a missing tool yields a reason
string (English msgid, translated at the UI boundary through ``ui_catalog``)
and callers must show it instead of reporting "no updates".

System backends: ``apt`` (preferably driven through PackageKit by the callers),
``pacman`` and ``dnf``. ``flatpak`` is an additional, independent backend.
On SteamOS the read-only system image is updated as a whole by Valve's
``atomupd-manager`` (backend ``steamos``); pacman is never used there.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

OS_RELEASE = Path("/etc/os-release")
SYSTEM_ORDER = ("apt", "pacman", "dnf", "zypper", "apk", "xbps")
FAMILY_IDS = {
    "debian": "apt", "ubuntu": "apt", "linuxmint": "apt", "pop": "apt",
    "elementary": "apt", "kali": "apt", "devuan": "apt", "mx": "apt",
    "arch": "pacman", "manjaro": "pacman", "endeavouros": "pacman",
    "cachyos": "pacman", "garuda": "pacman", "artix": "pacman",
    "fedora": "dnf", "rhel": "dnf", "centos": "dnf", "rocky": "dnf",
    "almalinux": "dnf", "nobara": "dnf",
    "opensuse": "zypper", "opensuse-tumbleweed": "zypper", "opensuse-leap": "zypper",
    "suse": "zypper", "sles": "zypper",
    "alpine": "apk", "postmarketos": "apk",
    "void": "xbps",
}
DISPLAY = {
    "apt": "apt (PackageKit)",
    "pacman": "pacman",
    "dnf": "dnf",
    "zypper": "zypper",
    "apk": "apk",
    "xbps": "xbps",
    "aur": "AUR",
    "flatpak": "Flatpak",
    "steamos": "SteamOS",
}
REQUIRED_TOOLS = {
    "apt": ("dpkg", "apt-get"),
    "pacman": ("pacman",),
    "dnf": ("dnf", "rpm"),
    "zypper": ("zypper", "rpm"),
    "apk": ("apk",),
    "xbps": ("xbps-install", "xbps-query", "xbps-remove"),
    "flatpak": ("flatpak",),
    "steamos": ("atomupd-manager",),
}

NO_BACKEND = ("No supported package manager (apt, pacman, dnf, zypper, apk, xbps) was found on this system.")
MISSING_REASONS = {
    "checkupdates": "checkupdates is missing (install the pacman-contrib package). RiceCooker never "
                    "runs 'pacman -Sy' to check, because a partial upgrade can break Arch Linux.",
    "pacman": "pacman is missing.",
    "dnf": "dnf is missing.",
    "rpm": "rpm is missing.",
    "zypper": "zypper is missing.",
    "apk": "apk is missing.",
    "xbps-install": "xbps-install is missing.",
    "xbps-query": "xbps-query is missing.",
    "xbps-remove": "xbps-remove is missing.",
    "dpkg": "dpkg is missing.",
    "apt-get": "apt-get is missing.",
    "flatpak": "Flatpak is not installed.",
    "atomupd-manager": "atomupd-manager (the SteamOS updater) is missing.",
    "pkexec": "pkexec (polkit) is missing, so administrator rights cannot be requested.",
}

# Names (exact) and prefixes that must never be removed, whatever the backend.
PROTECTED_NAMES = frozenset({
    "labwc", "mako-notifier", "mako", "packagekit", "policykit-1", "polkitd", "polkit", "pkexec",
    "systemd", "dbus", "dbus-user-session", "dbus-broker", "network-manager", "networkmanager",
    "pipewire", "pulseaudio", "wireplumber", "sddm", "gdm3", "gdm", "lightdm", "xorg", "xwayland",
    "xorg-server", "xorg-xwayland", "apt", "dpkg", "sudo", "gnome-shell", "gnome-session",
    "plasma-desktop", "xfce4", "xfce4-session", "xfwm4", "ubuntu-desktop", "ubuntu-desktop-minimal",
    "ubuntu-minimal", "ubuntu-standard", "ubuntu-session", "python3", "python3-gi", "python",
    "python-gobject", "libgtk-3-0", "libgtk-3-0t64", "gtk3", "base", "linux", "linux-firmware",
    "glibc", "pacman", "dnf", "dnf5", "rpm", "zypper", "apk-tools", "alpine-base",
    "xbps", "base-system", "runit", "flatpak", "filesystem", "bash", "coreutils", "grub",
    "shim", "bluez", "foot", "fedora-release", "archlinux-keyring", "kernel",
})
PROTECTED_PREFIXES = ("ricebowl", "riceplate", "ricecooker", "linux-image", "linux-generic",
                      "linux-lts", "linux-zen", "linux-hardened", "libc6", "systemd-", "ubuntu-desktop",
                      "xfce4-session", "gnome-shell", "kernel-", "glibc-", "labwc", "pacman-",
                      "dnf-", "rpm-", "zypper-", "xbps-", "flatpak-")


def is_protected(name: str) -> bool:
    base = name.split(":")[0].lower()
    return base in PROTECTED_NAMES or base.startswith(PROTECTED_PREFIXES)


@dataclass(frozen=True)
class Backend:
    name: str
    usable: bool
    reason: str = ""

    @property
    def display(self) -> str:
        return DISPLAY.get(self.name, self.name)


def distro_info(reader=None) -> dict[str, str]:
    """Return ``{"id": ..., "pretty_name": ...}`` read from ``/etc/os-release``."""
    try:
        text = (reader or (lambda: OS_RELEASE.read_text(encoding="utf-8", errors="replace")))()
    except OSError:
        return {"id": "linux", "pretty_name": "Linux"}
    values: dict[str, str] = {}
    for line in text.splitlines():
        key, sep, value = line.partition("=")
        if sep:
            values[key.strip()] = value.strip().strip('"').strip("'")
    distro_id = (values.get("ID") or "linux").lower()
    pretty = values.get("PRETTY_NAME") or values.get("NAME") or distro_id.title() or "Linux"
    return {"id": distro_id, "pretty_name": pretty}


def aur_helper(which=shutil.which) -> str | None:
    """Return ``paru`` or ``yay`` when installed for optional AUR update checks."""
    for helper in ("paru", "yay"):
        if which(helper):
            return helper
    return None


def os_family(reader=None) -> str | None:
    """apt/pacman/dnf as hinted by /etc/os-release (ID, then ID_LIKE), else None."""
    try:
        text = (reader or (lambda: OS_RELEASE.read_text(encoding="utf-8", errors="replace")))()
    except OSError:
        return None
    values = {}
    for line in text.splitlines():
        key, sep, value = line.partition("=")
        if sep:
            values[key.strip()] = value.strip().strip('"').strip("'").lower()
    for word in [values.get("ID", ""), *values.get("ID_LIKE", "").split()]:
        if word in FAMILY_IDS:
            return FAMILY_IDS[word]
    return None


def system_backend(which=shutil.which, release=None) -> str | None:
    """The system package manager: the OS family hint wins when its tool exists."""
    present = [n for n in SYSTEM_ORDER if any(which(t) for t in REQUIRED_TOOLS[n][:1])]
    family = os_family(release)
    if family in present:
        return family
    return present[0] if present else None


def backend(name: str, which=shutil.which) -> Backend:
    missing = [t for t in REQUIRED_TOOLS[name] if not which(t)]
    return Backend(name, not missing, MISSING_REASONS.get(missing[0], f"{missing[0]} is missing.")
                   if missing else "")


def is_steamos(reader=None) -> bool:
    """SteamOS: an immutable A/B image; pacman changes would be lost on update."""
    return distro_info(reader)["id"] == "steamos"


def detect(which=shutil.which, release=None) -> list[Backend]:
    """Every backend this system could use: the system manager (if any) plus Flatpak."""
    found = []
    system = "steamos" if is_steamos(release) else system_backend(which, release)
    if system:
        found.append(backend(system, which))
    flat = backend("flatpak", which)
    if flat.usable:
        found.append(flat)
    return found


def run(cmd: list[str], runner=subprocess.run, timeout: int = 120) -> subprocess.CompletedProcess:
    return runner(cmd, capture_output=True, text=True, timeout=timeout, check=False,
                  env={**os.environ, "LC_ALL": "C"})


def first_line(result: subprocess.CompletedProcess, fallback: str) -> str:
    lines = (result.stderr or result.stdout or "").strip().splitlines()
    return lines[0][:200] if lines else fallback


# ---------------------------------------------------------------- update checks

def parse_checkupdates(text: str) -> list[tuple[str, str]]:
    """``name old -> new`` lines of pacman-contrib's checkupdates."""
    out = []
    for line in text.splitlines():
        parts = line.split()
        if len(parts) >= 4 and parts[2] == "->":
            out.append((parts[0], parts[3]))
    return out


def parse_dnf_check_update(text: str) -> list[tuple[str, str, str, str]]:
    """``name.arch version repo`` rows (name, arch, version, repo); stops at obsoletes."""
    out = []
    pending = ""
    for line in text.splitlines():
        if not line.strip():
            continue
        if line.startswith(("Obsoleting", "Security:", "Last metadata")):
            if line.startswith("Obsoleting"):
                break
            continue
        parts = ((pending + " " + line) if pending else line).split()
        if len(parts) == 1 and "." in parts[0]:
            pending = parts[0]  # long names wrap onto the next line
            continue
        pending = ""
        if len(parts) == 3 and "." in parts[0]:
            name, _dot, arch = parts[0].rpartition(".")
            out.append((name, arch, parts[1], parts[2]))
    return out


def parse_flatpak_updates(text: str) -> list[tuple[str, str, str]]:
    """Tab separated ``application, branch, origin`` rows of ``flatpak remote-ls --updates``."""
    out = []
    for line in text.splitlines():
        cols = [c.strip() for c in line.split("\t")]
        if len(cols) >= 3 and cols[0] and "." in cols[0]:
            out.append((cols[0], cols[1], cols[2]))
    return out


def parse_zypper_lu(text: str) -> list[tuple[str, str, str, str]]:
    """Pipe-delimited rows of ``zypper --non-interactive list-updates``: (repo, name, ver, arch)."""
    out = []
    for line in text.splitlines():
        cols = [c.strip() for c in line.split("|")]
        if len(cols) >= 6 and cols[0] == "v" and valid_package_name(cols[2]):
            out.append((cols[1], cols[2], cols[4], cols[5]))
    return out


def parse_apk_updates(text: str) -> list[tuple[str, str]]:
    """``name-old < new`` rows from ``apk version -l '<'``."""
    out = []
    for line in text.splitlines():
        if " < " not in line:
            continue
        left, _sep, right = line.partition(" < ")
        pkg_full = left.strip().split()[0]
        new_ver = right.strip().split()[0]
        # Strip -<version> suffix when present (e.g. busybox-1.36.1-r0 -> busybox).
        match = re.match(r"^(.+?)-\d", pkg_full)
        name = match.group(1) if match else pkg_full
        if valid_package_name(name) and new_ver:
            out.append((name, new_ver))
    return out


def parse_xbps_updates(text: str) -> list[tuple[str, str, str]]:
    """``pkg-ver_rev update arch ...`` rows from ``xbps-install -Sun``."""
    out = []
    for line in text.splitlines():
        parts = line.split()
        if len(parts) >= 3 and parts[1] == "update":
            token = parts[0]
            arch = parts[2]
            match = re.match(r"^(.+)-([0-9][^\s]*)$", token)
            if match and valid_package_name(match.group(1)):
                out.append((match.group(1), match.group(2), arch))
    return out


def parse_aur_updates(text: str) -> list[tuple[str, str]]:
    """``name old -> new`` rows from ``paru -Qua`` / ``yay -Qua``."""
    return parse_checkupdates(text)


# ---------------------------------------------------------------- reboot checks

STEAMOS_NO_UPDATE = "No update available"
_STEAMOS_ID = re.compile(r"\bID:\s*([0-9][0-9.]*)")
_STEAMOS_VERSION = re.compile(r"\bVersion:\s*([0-9][0-9A-Za-z.+_-]*)")


def parse_atomupd_check(text: str) -> tuple[str, str] | None:
    """``(buildid, version)`` from ``atomupd-manager check``; None when up to date."""
    if STEAMOS_NO_UPDATE.lower() in text.lower():
        return None
    match = _STEAMOS_ID.search(text)
    if not match:
        raise ValueError("unrecognised atomupd-manager output")
    build = match.group(1).rstrip(".")
    version = _STEAMOS_VERSION.search(text)
    return build, (version.group(1) if version else build)


def kernel_modules_missing(uname=os.uname, exists=os.path.isdir) -> bool:
    """Arch: the running kernel's modules vanish when linux is upgraded; then reboot."""
    return not exists(f"/usr/lib/modules/{uname().release}")


def reboot_required(system: str | None, *, which=shutil.which, runner=subprocess.run,
                    exists=os.path.exists, uname=os.uname, isdir=os.path.isdir) -> bool:
    if system == "apt":
        return bool(exists("/var/run/reboot-required"))
    if system == "steamos" and which("atomupd-manager"):
        try:
            result = run(["atomupd-manager", "get-update-status"], runner, 60)
        except (OSError, subprocess.SubprocessError):
            return False
        return result.returncode == 0 and result.stdout.strip() == "successful"
    if system in ("pacman", "apk", "xbps"):
        return kernel_modules_missing(uname, isdir)
    if system == "dnf" and which("dnf"):
        try:
            return run(["dnf", "needs-restarting", "-r"], runner, 60).returncode == 1
        except (OSError, subprocess.SubprocessError):
            return False
    if system == "zypper" and which("zypper"):
        try:
            return run(["zypper", "needs-rebooting"], runner, 60).returncode == 102
        except (OSError, subprocess.SubprocessError):
            return False
    return False


# ---------------------------------------------------------------- file owner, info, removal

def file_owner(system: str, path: str, runner=subprocess.run) -> str | None:
    """Package that owns ``path`` or None; ambiguous (shared) files count as unowned."""
    if system == "apt":
        result = run(["dpkg", "-S", "--", path], runner, 60)
        if result.returncode != 0:
            return None
        for line in result.stdout.splitlines():
            owners, sep, owned = line.partition(": ")
            if sep and owned.strip() == path:
                names = [n.strip().split(":")[0] for n in owners.split(",") if n.strip()]
                return names[0] if len(names) == 1 else None
        return None
    if system == "pacman":
        result = run(["pacman", "-Qoq", "--", path], runner, 60)
        names = result.stdout.split()
        return names[0] if result.returncode == 0 and len(names) == 1 else None
    if system in ("dnf", "zypper"):
        result = run(["rpm", "-qf", "--qf", "%{NAME}\\n", "--", path], runner, 60)
        names = sorted(set(result.stdout.split()))
        return names[0] if result.returncode == 0 and len(names) == 1 else None
    if system == "apk":
        result = run(["apk", "info", "--who-owns", "--", path], runner, 60)
        if result.returncode != 0:
            return None
        for line in result.stdout.splitlines():
            if " is owned by " in line:
                pkg = line.split(" is owned by ", 1)[1].strip()
                match = re.match(r"^(.+?)-\d", pkg)
                return match.group(1) if match else pkg
        return None
    if system == "xbps":
        result = run(["xbps-query", "-o", "--", path], runner, 60)
        if result.returncode != 0:
            return None
        for line in result.stdout.splitlines():
            owner, sep, _rest = line.partition(": ")
            if sep:
                match = re.match(r"^(.+)-([0-9][^\s]*)$", owner.strip())
                return match.group(1) if match else owner.strip()
        return None
    return None


_UNITS = {"b": 1 / 1024, "kib": 1, "kb": 1, "mib": 1024, "mb": 1024, "gib": 1048576, "gb": 1048576}


def parse_size_kb(text: str) -> int | None:
    match = re.match(r"\s*([\d.,]+)\s*([A-Za-z]+)", text or "")
    if not match or match.group(2).lower() not in _UNITS:
        return None
    try:
        return int(float(match.group(1).replace(",", ".")) * _UNITS[match.group(2).lower()])
    except ValueError:
        return None


def parse_pacman_qi(text: str) -> dict[str, dict]:
    info = {}
    for block in re.split(r"\n\s*\n", text):
        fields = {}
        for line in block.splitlines():
            key, sep, value = line.partition(" : ")
            if sep:
                fields[key.strip()] = value.strip()
            elif ":" in line and not line.startswith(" "):
                key, _sep, value = line.partition(":")
                fields[key.strip()] = value.strip()
        if fields.get("Name"):
            info[fields["Name"]] = {"essential": False, "priority": "",
                                    "size_kb": parse_size_kb(fields.get("Installed Size", ""))}
    return info


def package_info(system: str, names: list[str], runner=subprocess.run) -> dict[str, dict]:
    """Essential flag, priority and installed size (kB) per installed package."""
    if system == "apt":
        result = run(["dpkg-query", "-W", "-f=${Package}|${Essential}|${Priority}|${Installed-Size}\\n",
                      *names], runner, 60)
        info = {}
        for line in result.stdout.splitlines():
            parts = line.split("|")
            if len(parts) == 4:
                size = int(parts[3]) if parts[3].strip().isdigit() else None
                info[parts[0]] = {"essential": parts[1].strip().lower() == "yes",
                                  "priority": parts[2].strip().lower(), "size_kb": size}
        return info
    if system == "pacman":
        return parse_pacman_qi(run(["pacman", "-Qi", "--", *names], runner, 60).stdout)
    if system == "dnf":
        info = {}
        result = run(["rpm", "-q", "--qf", "%{NAME}|%{SIZE}\\n", "--", *names], runner, 60)
        for line in result.stdout.splitlines():
            name, sep, size = line.partition("|")
            if sep and size.strip().isdigit():
                info[name] = {"essential": False, "priority": "", "size_kb": int(size) // 1024}
        return info
    return {}


def parse_dnf_remove(text: str) -> list[str]:
    """Package names listed in the Removing sections of ``dnf remove --assumeno``."""
    header = re.compile(r"^Removing( dependent packages| unused dependencies)?:$")
    names, in_section, pending = [], False, ""
    for line in text.splitlines():
        stripped = line.strip()
        if header.match(stripped):
            in_section, pending = True, ""
            continue
        if stripped.startswith("Transaction Summary"):
            break
        if not in_section or not stripped:
            continue
        parts = ((pending + " " + stripped) if pending else stripped).split()
        if len(parts) == 1:
            pending = parts[0]  # long names wrap onto the next line
            continue
        pending = ""
        if parts[0] != "Package" and len(parts) >= 3:
            names.append(parts[0])
    return names


def simulate_removal(system: str, package: str, runner=subprocess.run) -> list[str] | str:
    """Other packages the removal would take along; a string is a refusal reason."""
    if system == "apt":
        result = run(["apt-get", "-s", "remove", "--", package], runner, 60)
        if result.returncode != 0:
            return first_line(result, "The removal could not be checked")
        names = {m.group(1).split(":")[0] for m in re.finditer(r"^Remv (\S+)", result.stdout, re.M)}
        return sorted(names - {package})
    if system == "pacman":
        result = run(["pacman", "-R", "-p", "--print-format", "%n", "--", package], runner, 60)
        if result.returncode != 0:
            return first_line(result, "The removal could not be checked")
        return sorted(set(result.stdout.split()) - {package})
    if system == "dnf":
        result = run(["dnf", "remove", "--assumeno", "--", package], runner, 120)
        if "Transaction Summary" not in result.stdout:
            return first_line(result, "The removal could not be checked")
        return sorted(set(parse_dnf_remove(result.stdout)) - {package})
    return "The removal could not be checked"


def removal_command(system: str, package: str) -> list[str]:
    """Privileged removal through polkit (pkexec); never run without owner confirmation."""
    if system == "pacman":
        return ["pkexec", "pacman", "-R", "--noconfirm", "--", package]
    if system == "dnf":
        return ["pkexec", "dnf", "remove", "-y", "--", package]
    if system == "zypper":
        return ["pkexec", "zypper", "--non-interactive", "remove", "--", package]
    if system == "apk":
        return ["pkexec", "apk", "del", "--", package]
    if system == "xbps":
        return ["pkexec", "xbps-remove", "-y", "--", package]
    return ["pkexec", "apt-get", "remove", "-y", "--", package]


# ---------------------------------------------------------------- package search & validation

_PKG_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._+\-:@/]{0,127}$")


def valid_package_name(name: str) -> bool:
    """True when ``name`` is a safe package identifier for apt/pacman/dnf/flatpak."""
    return isinstance(name, str) and bool(_PKG_NAME_RE.match(name)) and ".." not in name


def parse_apt_search(text: str) -> list[tuple[str, str]]:
    """``name - summary`` lines from ``apt-cache search``."""
    out: list[tuple[str, str]] = []
    for line in text.splitlines():
        name, sep, summary = line.partition(" - ")
        name = name.strip()
        if sep and valid_package_name(name):
            out.append((name, summary.strip()))
    return out


def parse_pacman_search(text: str) -> list[tuple[str, str, str, str]]:
    """Pairs of ``repo/name version ...`` and indented summary from ``pacman -Ss``."""
    out: list[tuple[str, str, str, str]] = []
    lines = text.splitlines()
    idx = 0
    while idx < len(lines):
        line = lines[idx]
        if not line.startswith(" ") and "/" in line:
            parts = line.split()
            repo, sep, name = parts[0].partition("/")
            version = parts[1] if len(parts) >= 2 else ""
            summary = ""
            if idx + 1 < len(lines) and lines[idx + 1].startswith(" "):
                summary = lines[idx + 1].strip()
                idx += 1
            if sep and repo and valid_package_name(name):
                out.append((repo, name, version, summary))
        idx += 1
    return out


def parse_dnf_search(text: str) -> list[tuple[str, str, str]]:
    """``name.arch : summary`` lines from ``dnf search -q``."""
    out: list[tuple[str, str, str]] = []
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith(("=", "Matched fields", "Last metadata")):
            continue
        left, sep, summary = stripped.partition(" : ")
        if not sep:
            continue
        token = left.strip()
        if "." in token:
            name, _dot, arch = token.rpartition(".")
        else:
            name, arch = token, ""
        if valid_package_name(name):
            out.append((name, arch, summary.strip()))
    return out


def parse_flatpak_search(text: str) -> list[tuple[str, str, str, str, str]]:
    """Tab-separated ``name, description, application, version, remotes`` rows."""
    out: list[tuple[str, str, str, str, str]] = []
    for line in text.splitlines():
        cols = [c.strip() for c in line.split("\t")]
        if len(cols) >= 5 and cols[2] and "." in cols[2] and valid_package_name(cols[2]):
            out.append((cols[0], cols[1], cols[2], cols[3], cols[4]))
    return out


def parse_zypper_search(text: str) -> list[tuple[str, str]]:
    """Pipe-delimited rows of ``zypper --non-interactive search``: (name, summary)."""
    out: list[tuple[str, str]] = []
    for line in text.splitlines():
        cols = [c.strip() for c in line.split("|")]
        if len(cols) >= 4 and cols[1] and cols[1] != "Name" and valid_package_name(cols[1]):
            out.append((cols[1], cols[2]))
    return out


def parse_apk_search(text: str) -> list[tuple[str, str]]:
    """``name-ver - summary`` rows from ``apk search -v``."""
    out: list[tuple[str, str]] = []
    for line in text.splitlines():
        left, sep, summary = line.partition(" - ")
        if not sep:
            continue
        match = re.match(r"^(.+?)-\d", left.strip())
        name = match.group(1) if match else left.strip()
        if valid_package_name(name):
            out.append((name, summary.strip()))
    return out


def parse_xbps_search(text: str) -> list[tuple[str, str]]:
    """``[*] pkg-ver summary`` rows from ``xbps-query -Rs``."""
    out: list[tuple[str, str]] = []
    for line in text.splitlines():
        match = re.match(r"^\[[^\]]+\]\s+(\S+)\s+(.*)$", line.strip())
        if not match:
            continue
        token, summary = match.group(1), match.group(2).strip()
        name_match = re.match(r"^(.+)-([0-9][^\s]*)$", token)
        name = name_match.group(1) if name_match else token
        if valid_package_name(name):
            out.append((name, summary))
    return out


# ---------------------------------------------------------------- flatpak

FLATPAK_EXPORT_DIRS = ("/flatpak/exports/share/applications",)


def flatpak_app_id(desktop_file: Path, home: str | None = None) -> tuple[str, str] | None:
    """(app id, installation) for a launcher inside a flatpak exports dir, else None."""
    for candidate in (str(desktop_file), os.path.realpath(desktop_file)):
        if any(part in candidate for part in FLATPAK_EXPORT_DIRS) or "/flatpak/app/" in candidate:
            installation = "user" if "/.local/share/flatpak" in candidate or \
                candidate.startswith((home or str(Path.home())) + "/") else "system"
            app_id = desktop_file.stem
            if re.fullmatch(r"[A-Za-z0-9_]+(\.[A-Za-z0-9_-]+)+", app_id):
                return app_id, installation
    return None
