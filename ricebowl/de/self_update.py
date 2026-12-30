"""Update RiceBowl and the other Riceware programs from their GitHub releases.

RiceCooker asks this module which programs have a newer release and lets it
install them together, with one password request. RiceBowl itself is only touched
where it was installed from its own ``.deb`` packages; the applications (Ricefield,
Taskotto, ...) where their program file lies in ``/usr/local/bin``,
``~/.local/bin`` or ``~/.cargo/bin``. Whatever a distribution package owns is left
to that package manager.

Safety: only HTTPS to GitHub's own hosts, only known file names, bounded sizes,
and every file must match the release's checksum file (and GitHub's digest) and
report the expected version. Root checks the checksums once more on a private
copy, so a file swapped in between is refused. The replaced versions are kept, so
``rollback()`` works without a network.
"""
from __future__ import annotations

import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
import tarfile
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

from . import package_backends as pb

OWNER = "CopyPasteUser"
RICEBOWL = "RiceBowl"
# Name shown to the owner, repository, program file.
APPS = (("RiceField", "Ricefield", "ricefield"), ("Taskotto", "Taskotto", "taskotto"),
        ("RiceView", "Riceview", "riceview"), ("RicePaper", "Ricepaper", "ricepaper"),
        ("RiceCalc", "Ricecalc", "ricecalc"), ("RiceBale", "Ricebale", "ricebale"),
        ("RiceSack", "Ricesack", "ricesack"))
PACKAGES = ("ricebowl-wayland-core", "ricebowl-riceplate-native", "ricebowl-wayland-session",
            "ricebowl-wayland-desktop")
SYSTEM_BIN = Path("/usr/local/bin")
MAX_JSON = 2 * 1024 * 1024
MAX_PACKAGE = 400 * 1024 * 1024
CACHE_SECONDS = 6 * 3600

UNREACHABLE = "The Riceware release pages could not be reached."
BAD_RELEASE = "A Riceware release is incomplete or damaged; nothing was installed."
CANCELLED = "Authorisation was refused or cancelled"
RESTORED = "The Riceware update failed; the previous version was restored."
FAILED = "The Riceware update failed."
NO_PREVIOUS = "No earlier Riceware version is stored for going back."

_VERSION = re.compile(r"(\d{1,6})\.(\d{1,6})\.(\d{1,6})")
_SHA256 = re.compile(r"[0-9a-f]{64}")

# Arguments: extra apt option ("" for none), then groups of four: "deb" or "app",
# SHA-256, file, target program. Root copies each file first and checks the copy,
# never the file the user can change; nothing is installed before all are checked.
_ROOT_INSTALL = """set -eu
umask 022
extra=$1; shift
dir=$(mktemp -d /var/tmp/ricebowl-update.XXXXXXXX)
trap 'rm -rf -- "$dir"' EXIT
chmod 755 "$dir"
debs=0
stage() {
  n=0
  while [ "$#" -ge 4 ]; do
    n=$((n + 1))
    case "$1:$4" in
      deb:) debs=1 ;;
      app:/usr/local/bin/*[!a-z]*) exit 3 ;;
      app:/usr/local/bin/?*) ;;
      *) exit 3 ;;
    esac
    cp -- "$3" "$dir/$n.$1"
    printf '%s  %s\\n' "$2" "$dir/$n.$1" | sha256sum -c --quiet -
    shift 4
  done
}
place() {
  n=0
  while [ "$#" -ge 4 ]; do
    n=$((n + 1))
    if [ "$1" = app ]; then
      new="/usr/local/bin/.${4##*/}.new"
      rm -f -- "$new"
      cp -- "$dir/$n.app" "$new"
      chmod 755 "$new"
      mv -fT -- "$new" "$4"
    fi
    shift 4
  done
}
stage "$@"
if [ "$debs" = 1 ]; then
  DEBIAN_FRONTEND=noninteractive apt-get install -y --no-remove $extra \\
    -o DPkg::Lock::Timeout=120 -o Dpkg::Options::=--force-confdef \\
    -o Dpkg::Options::=--force-confold "$dir"/*.deb
fi
place "$@"
"""


class SelfUpdateError(RuntimeError):
    """The check or the update failed; the message is shown to the owner."""


@dataclass(frozen=True)
class File:
    """One verified file: a package (no target) or an application's program."""
    sha256: str
    path: Path
    target: Path | None = None


@dataclass(frozen=True)
class Program:
    """An installed program this module can update."""
    name: str
    repository: str
    version: str
    packages: tuple[tuple[str, str, str], ...] = ()  # RiceBowl: (package, architecture, version)
    path: Path | None = None  # an application: its real program file


def parse_version(text: str) -> tuple[int, int, int] | None:
    """``1.2.3`` as numbers; anything else (pre-releases included) is None."""
    match = _VERSION.fullmatch(text)
    return tuple(int(part) for part in match.groups()) if match else None


# ----------------------------------------------------------------- installed

def _ricebowl(which, runner) -> Program | None:
    if not all(which(tool) for tool in ("dpkg-query", "dpkg-deb", "apt-get")):
        return None
    try:
        result = pb.run(["dpkg-query", "-W", "-f",
                         "${Package}\t${Version}\t${Architecture}\t${db:Status-Status}\n",
                         *PACKAGES], runner, 20)
        rows = [line.split("\t") for line in result.stdout.splitlines()]
    except (OSError, subprocess.SubprocessError, AttributeError):
        return None
    found = {row[0]: (row[1], row[2]) for row in rows
             if len(row) == 4 and row[0] in PACKAGES and row[3] == "installed"
             and parse_version(row[1])}
    if PACKAGES[0] not in found:
        return None
    # The oldest part counts, so a half-finished update is offered again.
    version = min((v for v, _arch in found.values()), key=parse_version)
    return Program(RICEBOWL, "Ricebowl", version,
                   tuple((name, arch, v) for name, (v, arch) in found.items()))


def _app_path(binary: str, which, env: dict) -> Path | None:
    """The program file, when it lies where our installers put it."""
    found = which(binary)
    if not found:
        return None
    path = Path(found).resolve()
    home = Path(env.get("HOME") or "~").expanduser().resolve()
    ours = (SYSTEM_BIN, home / ".local/bin", home / ".cargo/bin")
    return path if path.name == binary and path.parent in ours and path.is_file() else None


def _app_version(path: Path, runner) -> str | None:
    # Without a display even a very old version cannot open a window.
    env = {k: v for k, v in os.environ.items() if k not in ("DISPLAY", "WAYLAND_DISPLAY")}
    try:
        result = runner([str(path), "--version"], capture_output=True, text=True, timeout=10,
                        check=False, stdin=subprocess.DEVNULL, env=env)
        words = result.stdout.split()
    except (OSError, subprocess.SubprocessError, ValueError, AttributeError):
        return None
    return words[-1] if words and parse_version(words[-1]) else None


def installed(*, env: dict | None = None, which=shutil.which,
              runner=subprocess.run) -> dict[str, Program]:
    """The programs this module can update, by name."""
    env = os.environ if env is None else env
    found = {}
    if ricebowl := _ricebowl(which, runner):
        found[RICEBOWL] = ricebowl
    for name, repository, binary in APPS:
        if (path := _app_path(binary, which, env)) and (version := _app_version(path, runner)):
            found[name] = Program(name, repository, version, path=path)
    return found


# ------------------------------------------------------------------- network

def _host_allowed(url: str) -> bool:
    parts = urllib.parse.urlsplit(url)
    host = parts.hostname or ""
    return parts.scheme == "https" and (
        host in ("api.github.com", "github.com") or host.endswith(".githubusercontent.com"))


class _GitHubOnly(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not _host_allowed(newurl):
            raise urllib.error.URLError("redirect to an unexpected host")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *_args):
        return None


def _open(url: str, timeout: int):
    if not _host_allowed(url):
        raise SelfUpdateError(BAD_RELEASE)
    request = urllib.request.Request(url, headers={"User-Agent": "update-check"})
    return urllib.request.build_opener(_GitHubOnly).open(request, timeout=timeout)


def _fetch(url: str, limit: int = MAX_JSON) -> bytes:
    try:
        with _open(url, 15) as response:
            data = response.read(limit + 1)
    except (OSError, ValueError) as exc:  # URLError and timeouts are OSErrors
        raise SelfUpdateError(UNREACHABLE) from exc
    if len(data) > limit:
        raise SelfUpdateError(BAD_RELEASE)
    return data


def _download(url: str, target: Path, size: int, advance: Callable[[int], None]) -> str:
    """Stream one package to ``target`` and return its SHA-256."""
    digest, done = hashlib.sha256(), 0
    try:
        with _open(url, 60) as response, target.open("wb") as out:
            while chunk := response.read(256 * 1024):
                done += len(chunk)
                if done > size:
                    raise SelfUpdateError(BAD_RELEASE)
                digest.update(chunk)
                out.write(chunk)
                advance(len(chunk))
    except (OSError, ValueError) as exc:
        raise SelfUpdateError(UNREACHABLE) from exc
    if done != size:
        raise SelfUpdateError(BAD_RELEASE)
    return digest.hexdigest()


def latest_version(repository: str) -> str | None:
    """The newest published version, or None when nothing is published.

    The address the release page forwards to names it; unlike the API this has no
    hourly limit."""
    url = f"https://github.com/{OWNER}/{repository}/releases/latest"
    request = urllib.request.Request(url, method="HEAD", headers={"User-Agent": "update-check"})
    try:
        with urllib.request.build_opener(_NoRedirect).open(request, timeout=15):
            return None
    except urllib.error.HTTPError as exc:
        target = exc.headers.get("Location") or ""
        exc.close()
        if exc.code not in (301, 302, 303, 307, 308):
            raise SelfUpdateError(UNREACHABLE) from exc
    except (OSError, ValueError) as exc:
        raise SelfUpdateError(UNREACHABLE) from exc
    version = target.rpartition("/releases/tag/")[2].removeprefix("v")
    return version if parse_version(version) else None


def fetch_release(repository: str, version: str) -> dict[str, dict]:
    """The files of a published release: ``{name: {url, size, digest}}``."""
    url = f"https://api.github.com/repos/{OWNER}/{repository}/releases/tags/v{version}"
    try:
        data = json.loads(_fetch(url))
        if data["draft"] or data["tag_name"] != f"v{version}":
            raise SelfUpdateError(BAD_RELEASE)
        return {asset["name"]: {"url": asset["browser_download_url"], "size": int(asset["size"]),
                                "digest": asset.get("digest") or ""} for asset in data["assets"]}
    except (ValueError, KeyError, TypeError, AttributeError) as exc:
        raise SelfUpdateError(BAD_RELEASE) from exc


# --------------------------------------------------------------------- check

def _cache_dir(env: dict | None = None) -> Path:
    env = os.environ if env is None else env
    base = env.get("XDG_CACHE_HOME") or ""
    root = Path(base) if base.startswith("/") else Path(env.get("HOME", "~")).expanduser() / ".cache"
    return root / "ricebowl" / "self-update"


def _read(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8")) if path.stat().st_size < 65536 else {}
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _write(path: Path, data: dict) -> None:
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(data), encoding="utf-8")
    os.replace(temporary, path)


def check(*, refresh: bool = True, env: dict | None = None, which=shutil.which,
          runner=subprocess.run, now: float | None = None,
          ) -> tuple[list[tuple[Program, str]], str | None]:
    """Programs with their newer version, and why some could not be asked for.

    Without ``refresh`` answers younger than six hours are reused, so opening the
    Updates page does not ask GitHub each time."""
    programs = installed(env=env, which=which, runner=runner)
    if not programs:
        return [], None
    now = time.time() if now is None else now
    cache = _cache_dir(env) / "latest.json"
    known = _read(cache)
    problem = None

    def fresh(name: str) -> bool:
        entry = known.get(name)
        return (not refresh and isinstance(entry, dict)
                and isinstance(entry.get("checked"), (int, float))
                and 0 <= now - entry["checked"] < CACHE_SECONDS
                and (entry.get("version") is None or isinstance(entry["version"], str)
                     and parse_version(entry["version"]) is not None))

    def ask(program: Program):
        try:
            return program.name, latest_version(program.repository)
        except SelfUpdateError as exc:
            return program.name, exc

    asked = [program for name, program in programs.items() if not fresh(name)]
    if asked:
        with ThreadPoolExecutor(len(asked)) as pool:
            for name, answer in pool.map(ask, asked):
                if isinstance(answer, SelfUpdateError):
                    known.pop(name, None)
                    problem = str(answer)
                else:
                    known[name] = {"checked": now, "version": answer}
        try:
            _write(cache, known)
        except OSError:
            pass  # only a cache; the answers themselves are valid
    newer = []
    for name, program in programs.items():
        latest = (known.get(name) or {}).get("version")
        if latest and parse_version(latest) > parse_version(program.version):
            newer.append((program, latest))
    return newer, problem


# ------------------------------------------------------------------ download

def _checksums(assets: dict[str, dict]) -> dict[str, str]:
    sums = {}
    for name, asset in assets.items():
        if name.endswith(("SHA256SUMS", "SHA256SUMS.txt", ".sha256")):
            for line in _fetch(asset["url"], 65536).decode("utf-8", "replace").splitlines():
                parts = line.split()
                if len(parts) == 2 and _SHA256.fullmatch(parts[0]):
                    sums[parts[1].lstrip("*")] = parts[0]
    return sums


def _wanted(program: Program, version: str) -> list[str]:
    if program.packages:
        return [f"{name}_{version}_{arch}.deb" for name, arch, _v in program.packages]
    return [f"{program.path.name}-v{version}-linux-{platform.machine()}.tar.gz"]


def _unpack(archive: Path, binary: str) -> Path:
    """Take only the program file out of an application's archive."""
    target = archive.parent / binary
    with tarfile.open(archive, "r:gz") as tar:
        for member in tar:
            if member.isreg() and re.fullmatch(rf"[^/]+/{binary}", member.name):
                if not 0 < member.size <= MAX_PACKAGE:
                    break
                with tar.extractfile(member) as source, target.open("wb") as out:
                    shutil.copyfileobj(source, out)
                target.chmod(0o700)
                return target
    raise SelfUpdateError(BAD_RELEASE)


def _sha256(path: Path) -> str:
    with path.open("rb") as source:
        digest = hashlib.sha256()
        while chunk := source.read(1 << 20):
            digest.update(chunk)
        return digest.hexdigest()


def _get(program: Program, version: str, folder: Path, progress, runner) -> list[File]:
    """Download and verify the files of ``program`` in ``version``."""
    assets = fetch_release(program.repository, version)
    names = _wanted(program, version)
    if not all(name in assets for name in names):
        raise SelfUpdateError(BAD_RELEASE)
    sums = _checksums(assets)
    total = sum(assets[name]["size"] for name in names)
    if not 0 < total <= MAX_PACKAGE:
        raise SelfUpdateError(BAD_RELEASE)
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir(mode=0o700, parents=True)
    done, shown, files = 0, -1, []

    def advance(count: int) -> None:
        nonlocal done, shown
        done += count
        percent = min(99, done * 100 // total)
        if progress and percent != shown:
            shown = percent
            progress(percent, f"{program.name} {version}")

    for index, name in enumerate(names):
        asset, path = assets[name], folder / name
        digest = _download(asset["url"], path, asset["size"], advance)
        if digest != sums.get(name) or asset["digest"] not in ("", f"sha256:{digest}"):
            raise SelfUpdateError(BAD_RELEASE)
        if program.packages:
            package, arch, _version = program.packages[index]
            control = pb.run(["dpkg-deb", "-f", str(path), "Package", "Version", "Architecture"],
                             runner, 30)
            fields = dict(line.split(": ", 1) for line in control.stdout.splitlines() if ": " in line)
            if control.returncode != 0 or fields != {"Package": package, "Version": version,
                                                     "Architecture": arch}:
                raise SelfUpdateError(BAD_RELEASE)
            files.append(File(digest, path))
        else:
            try:
                binary = _unpack(path, program.path.name)
            except (tarfile.TarError, EOFError) as exc:
                raise SelfUpdateError(BAD_RELEASE) from exc
            path.unlink()
            # Also proves that it starts on this system.
            if _app_version(binary, runner) != version:
                raise SelfUpdateError(BAD_RELEASE)
            files.append(File(_sha256(binary), binary, program.path))
    return files


# ------------------------------------------------------------------- install

def _place(files: list[File], progress, which, runner, *, downgrade: bool = False) -> None:
    """Install the files: as root in one step what needs it, the rest directly."""
    def own(file: File) -> bool:
        return file.target is not None and file.target.parent != SYSTEM_BIN
    root = [file for file in files if not own(file)]
    if root:
        if not which("pkexec"):
            raise SelfUpdateError(pb.MISSING_REASONS["pkexec"])
        if progress:
            progress(-1, "Riceware")
        arguments = [part for f in root for part in
                     ("app" if f.target else "deb", f.sha256, str(f.path), str(f.target or ""))]
        result = pb.run(["pkexec", "/bin/sh", "-c", _ROOT_INSTALL, "ricebowl-update",
                         "--allow-downgrades" if downgrade else "", *arguments], runner, 3600)
        if result.returncode in (126, 127):
            raise SelfUpdateError(CANCELLED)
        if result.returncode != 0:
            raise SelfUpdateError(f"{FAILED} {pb.first_line(result, 'apt-get failed')}")
    for file in filter(own, files):
        temporary = file.target.with_name(f".{file.target.name}.new")
        shutil.copyfile(file.path, temporary)
        temporary.chmod(0o755)
        os.replace(temporary, file.target)


def _load_previous(folder: Path) -> tuple[str, list[File]] | None:
    data = _read(folder / "files.json")
    try:
        files = [File(digest, folder / name, Path(target) if target else None)
                 for name, digest, target in data["files"]
                 if _SHA256.fullmatch(digest) and "/" not in name]
        if files and len(files) == len(data["files"]) and all(f.path.is_file() for f in files):
            return str(data["version"]), files
    except (KeyError, TypeError, ValueError):
        pass
    return None


def _keep_previous(program: Program, env, progress, runner) -> bool:
    """Store the running version's files before replacing them."""
    folder = _cache_dir(env) / "previous" / program.name
    stored = _load_previous(folder)
    if program.packages and stored and stored[0] == program.version \
            and len(stored[1]) == len(program.packages):
        return True
    fresh = folder.with_name(f"{program.name}.new")
    try:
        if program.packages:
            files = _get(program, program.version, fresh, progress, runner)
        else:
            shutil.rmtree(fresh, ignore_errors=True)
            fresh.mkdir(mode=0o700, parents=True)
            copy = fresh / program.path.name
            shutil.copyfile(program.path, copy)
            files = [File(_sha256(copy), copy, program.path)]
        _write(fresh / "files.json", {"version": program.version, "files": [
            [f.path.name, f.sha256, str(f.target or "")] for f in files]})
        shutil.rmtree(folder, ignore_errors=True)
        os.replace(fresh, folder)
    except (OSError, subprocess.SubprocessError, SelfUpdateError):
        shutil.rmtree(fresh, ignore_errors=True)
        return False
    return True


def install(versions: dict[str, str], *, progress=None, env: dict | None = None,
            which=shutil.which, runner=subprocess.run) -> dict:
    """Install ``{program name: version}``; on failure put the previous files back."""
    programs = installed(env=env, which=which, runner=runner)
    for name, version in versions.items():
        if (name not in programs or not parse_version(version)
                or parse_version(version) <= parse_version(programs[name].version)):
            raise SelfUpdateError(BAD_RELEASE)
    folder = _cache_dir(env) / "new"
    try:
        files = [file for name, version in versions.items()
                 for file in _get(programs[name], version, folder / name, progress, runner)]
        kept = [name for name in versions if _keep_previous(programs[name], env, progress, runner)]
        _write(_cache_dir(env) / "last.json", {"programs": kept})
        problem = ""
        try:
            _place(files, progress, which, runner)
        except SelfUpdateError as exc:
            if str(exc) == CANCELLED:
                raise
            problem = str(exc).removeprefix(FAILED).strip()
        after = installed(env=env, which=which, runner=runner)
        now = {name: after[name].version if name in after else "" for name in versions}
        if not problem and now == versions:
            return {"installed": now, "rollback": sorted(kept) == sorted(versions)}
        changed = [name for name in versions if after.get(name) != programs[name]]
        if changed and set(changed) <= set(kept):
            rollback(changed, progress=progress, env=env, which=which, runner=runner)
            raise SelfUpdateError(f"{RESTORED} {problem}".strip())
        raise SelfUpdateError(f"{FAILED} {problem}".strip())
    except (OSError, subprocess.SubprocessError) as exc:
        raise SelfUpdateError(f"{FAILED} {exc}") from exc
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def rollback(names: list[str] | None = None, *, progress=None, env: dict | None = None,
             which=shutil.which, runner=subprocess.run) -> dict[str, str]:
    """Install the stored files from before the last update again."""
    cache = _cache_dir(env)
    if names is None:
        listed = _read(cache / "last.json").get("programs")
        known = {RICEBOWL, *(app[0] for app in APPS)}
        names = [n for n in listed if n in known] if isinstance(listed, list) else []
    versions, files = {}, []
    for name in names:
        if stored := _load_previous(cache / "previous" / name):
            versions[name] = stored[0]
            files += stored[1]
    if not files:
        raise SelfUpdateError(NO_PREVIOUS)
    try:
        _place(files, progress, which, runner, downgrade=True)
    except (OSError, subprocess.SubprocessError) as exc:
        raise SelfUpdateError(f"{FAILED} {exc}") from exc
    return versions
