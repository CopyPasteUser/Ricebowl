"""``ricebowl-wayland-app de support-bundle --out FILE``: one file to attach to an issue.

Standard library only, read-only toward the desktop: nothing is installed,
started, selected or changed. The bundle holds

* a redacted excerpt of this boot's user journal for RiceBowl and its
  companions (if ``journalctl`` is available; otherwise it says so),
* the same report as ``de check --json``,
* version facts (RiceBowl, Python, kernel, distribution, ``labwc``, installed
  ``ricebowl-*`` packages), and
* the active rice id (and the previous one) from the RiceBowl selection state.

It deliberately **refuses** to include secrets, Wi-Fi passwords or the
contents of the home directory (``EXCLUDED`` below is written into every
bundle). Log lines that look like they carry a secret are withheld whole,
the home path becomes ``~``, the account name, Wi-Fi network names, e-mail
addresses, MAC and IP addresses are masked. Redaction is best-effort: read
the file before you attach it. The output is a new owner-only file; an
existing file is never overwritten.
"""

from __future__ import annotations

import json
import os
import platform
import re
import subprocess
import sys
import time
from collections.abc import Callable, Mapping
from pathlib import Path

SCHEMA = 1
LOG_SCAN_LINES = 4000        # newest journal lines examined
LOG_KEEP_LINES = 300         # newest matching lines kept
LOG_LINE_CHARS = 400
COMMAND_TIMEOUT_S = 5
COMMAND_OUTPUT_CHARS = 2_000_000

# Components whose lines are kept; every other journal line is dropped.
LOG_TOKENS = ("ricebowl", "riceplate", "ricepop", "ricespice", "riceclip", "riceshot",
              "labwc", "mako", "macrice")

# Everything below is NEVER read or included. Written into the bundle so the
# reader (and a reviewer) can see the promise.
EXCLUDED = (
    "passwords, passphrases, pre-shared keys, tokens, API keys, private keys and cookies",
    "Wi-Fi passwords and NetworkManager / wpa_supplicant connection files",
    "the contents of the home directory (no file listing, no file contents, no config "
    "folders, no documents, pictures, browser or keyring data)",
    "clipboard history, notification text history and screenshots",
)

_SECRET = re.compile(
    r"pass(?:word|wd|phrase)|\bpsk\b|secret|token|api[_-]?key|private[_-]?key|credential|"
    r"authori[sz]ation|bearer|cookie|\bwpa\b|\bsae\b|\beap\b|identity|\bpin\b|keyring|"
    r"login\s*=|\bkey\s*=", re.IGNORECASE)
_SSID = re.compile(r"(ssid\s*[=:]\s*)(\"[^\"]*\"|'[^']*'|\S+)|(\bnetwork\s+')[^']*(')",
                   re.IGNORECASE)
_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_MAC = re.compile(r"\b(?:[0-9A-Fa-f]{2}[:-]){5}[0-9A-Fa-f]{2}\b")
_IPV4 = re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b")
_IPV6 = re.compile(r"\b(?:[0-9A-Fa-f]{1,4}:){3,7}[0-9A-Fa-f]{1,4}\b")


class BundleError(Exception):
    """Invalid request (bad output path); nothing was written."""


def redact_line(line: str, *, home: str = "", user: str = "", host: str = "") -> str | None:
    """Return the masked line, or ``None`` when it may carry a secret."""
    if _SECRET.search(line):
        return None
    line = _EMAIL.sub("<email>", line)
    line = _MAC.sub("<mac>", line)
    line = _IPV4.sub("<ip>", line)
    line = _IPV6.sub("<ip>", line)
    if home and len(home) > 1:
        line = line.replace(home, "~")
    if user and len(user) > 1:
        line = re.sub(rf"(?<![A-Za-z0-9_]){re.escape(user)}(?![A-Za-z0-9_])", "<user>", line)
    if host and len(host) > 1:
        line = re.sub(rf"(?<![A-Za-z0-9_-]){re.escape(host)}(?![A-Za-z0-9_-])", "<host>", line)
    line = _SSID.sub(lambda m: (m.group(1) + "<ssid>") if m.group(1) else
                     (m.group(3) + "<ssid>" + m.group(4)), line)
    if len(line) > LOG_LINE_CHARS:
        line = line[:LOG_LINE_CHARS] + "…"
    return line


def redact_log(text: str, *, home: str = "", user: str = "",
               host: str = "") -> dict[str, object]:
    """Keep the newest RiceBowl-related lines, masked; count what was withheld."""
    lines = text.splitlines()[-LOG_SCAN_LINES:]
    kept: list[str] = []
    withheld = 0
    for line in lines:
        lowered = line.lower()
        if not any(token in lowered for token in LOG_TOKENS):
            continue
        masked = redact_line(line, home=home, user=user, host=host)
        if masked is None:
            withheld += 1
        else:
            kept.append(masked)
    kept = kept[-LOG_KEEP_LINES:]
    return {"lines": kept, "withheld_secret_like_lines": withheld,
            "scanned_lines": len(lines)}


def _run(argv: list[str]) -> tuple[int, str]:
    """Run one fixed argv (no shell); (-1, reason) when it cannot run."""
    try:
        done = subprocess.run(argv, stdin=subprocess.DEVNULL, capture_output=True, text=True,
                              errors="replace", timeout=COMMAND_TIMEOUT_S, check=False)
    except (OSError, subprocess.SubprocessError) as exc:
        return -1, type(exc).__name__
    return done.returncode, (done.stdout or "")[-COMMAND_OUTPUT_CHARS:]


def _os_release(path: str = "/etc/os-release") -> str | None:
    try:
        for line in Path(path).read_text(encoding="utf-8", errors="replace").splitlines():
            if line.startswith("PRETTY_NAME="):
                return line.split("=", 1)[1].strip().strip("\"'")
    except OSError:
        return None
    return None


def collect(*, environment: Mapping[str, str] | None = None,
            run: Callable[[list[str]], tuple[int, str]] = _run,
            now: float | None = None) -> dict[str, object]:
    """Gather the bundle in memory. Only fixed commands, no shell, no home reads."""
    env = os.environ if environment is None else environment
    home = str(env.get("HOME", ""))
    user = str(env.get("USER") or env.get("LOGNAME") or "")
    host = platform.node()
    from ricebowl import __version__
    from . import diagnostics

    bundle: dict[str, object] = {
        "schema": SCHEMA,
        "kind": "ricebowl-support-bundle",
        "generated_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ",
                                       time.gmtime(time.time() if now is None else now)),
        "refuses_to_include": list(EXCLUDED),
        "redaction": "best-effort; read this file before you attach it",
    }

    try:
        from . import recipes
        active, previous = recipes.current_selection()
        bundle["rice"] = {"active": active, "previous": previous}
    except Exception as exc:  # the selection state may be absent or invalid
        bundle["rice"] = {"active": None, "previous": None,
                          "error": f"selection unreadable ({type(exc).__name__})"}

    versions: dict[str, object] = {
        "ricebowl": __version__,
        "python": platform.python_version(),
        "kernel": platform.release(),
        "machine": platform.machine(),
        "distribution": _os_release(),
        "session_type": str(env.get("XDG_SESSION_TYPE", "")) or None,
    }
    code, out = run(["labwc", "--version"])
    versions["labwc"] = out.strip().splitlines()[0] if code == 0 and out.strip() else None
    code, out = run(["dpkg-query", "-W", "-f", "${Package} ${Version}\n", "ricebowl-*"])
    versions["packages"] = ([line for line in out.splitlines() if line.strip()]
                            if code == 0 else [])
    bundle["versions"] = versions

    bundle["check"] = diagnostics.inspect(environment=env).as_dict()

    code, out = run(["journalctl", "--user", "-b", "--no-pager", "-o", "short-iso",
                     "-n", str(LOG_SCAN_LINES)])
    if code == 0:
        bundle["log"] = {"source": "journalctl --user -b (filtered to RiceBowl components)",
                         "available": True, **redact_log(out, home=home, user=user, host=host)}
    else:
        bundle["log"] = {"source": "journalctl --user -b", "available": False,
                         "reason": ("journalctl could not run" if code == -1 else
                                    f"journalctl exited with status {code} (no user journal?)"),
                         "lines": []}
    return bundle


def validate_output(path: Path) -> Path:
    """Absolute, new file in an existing directory, no symlink in the way."""
    if not path.is_absolute():
        raise BundleError("--out must be an absolute path")
    if path.name in ("", ".", ".."):
        raise BundleError("--out must name a file")
    if os.path.lexists(path):
        raise BundleError(f"{path} already exists; choose a new file name (never overwritten)")
    parent = path.parent
    if parent.is_symlink() or not parent.is_dir():
        raise BundleError(f"{parent} is not an existing directory")
    return path


def write(path: Path, bundle: Mapping[str, object]) -> None:
    """Create ``path`` owner-only and exclusively; never follow a symlink."""
    validate_output(path)
    data = (json.dumps(bundle, indent=2, ensure_ascii=False, sort_keys=False) + "\n").encode()
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
    try:
        descriptor = os.open(path, flags, 0o600)
    except OSError as exc:
        raise BundleError(f"cannot create {path}: {exc.strerror}") from exc
    with os.fdopen(descriptor, "wb") as handle:
        handle.write(data)
        handle.flush()
        os.fsync(handle.fileno())


def create(path: Path, **kwargs) -> dict[str, object]:
    """Validate the target first (so a bad path costs nothing), collect, write."""
    validate_output(path)
    bundle = collect(**kwargs)
    write(path, bundle)
    log = bundle["log"]
    return {"path": str(path), "rice": bundle["rice"],
            "log_available": bool(log["available"]), "log_lines": len(log["lines"]),
            "withheld_secret_like_lines": log.get("withheld_secret_like_lines", 0)}


def main_summary(summary: Mapping[str, object], *, file=None) -> None:
    file = file or sys.stdout
    print(f"Support bundle written: {summary['path']}", file=file)
    print("It holds a redacted log excerpt, 'de check' results, version facts and the "
          "rice id.", file=file)
    print("It never includes passwords, Wi-Fi keys or the contents of your home "
          "folder. Read it before you attach it.", file=file)
    if not summary["log_available"]:
        print("Note: no user journal was available, so the log section is empty.", file=file)
