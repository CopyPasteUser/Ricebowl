"""Owner-private desktop Sticky Note storage for the ``notes`` desktop widget.

File: ``$XDG_CONFIG_HOME/ricebowl/sticky-note.json`` (fallback ``~/.config``),
``{"version": 1, "title": str (<= 40), "body": str (<= 320)}``, mode ``0600``.
Symlinks and oversized/malformed files are ignored safely.
"""

from __future__ import annotations

import json
import os
import stat
import tempfile
from collections.abc import Mapping
from pathlib import Path

from .desktop_icons import notify_shell

MAX_BYTES = 4096
MAX_TITLE = 40
MAX_BODY = 320


def config_path(env: Mapping[str, str] | None = None) -> Path:
    source = os.environ if env is None else env
    base = source.get("XDG_CONFIG_HOME") or ""
    if base.startswith("/"):
        root = Path(base)
    else:
        root = Path(source.get("HOME", "~")).expanduser() / ".config"
    return root / "ricebowl" / "sticky-note.json"


def _sanitize_text(value: object, *, limit: int, allow_newlines: bool) -> str:
    if not isinstance(value, str):
        return ""
    cleaned = []
    for ch in value.replace("\r\n", "\n").replace("\r", "\n"):
        if ch == "\n":
            cleaned.append("\n" if allow_newlines else " ")
        elif ord(ch) >= 32 and ord(ch) != 127:
            cleaned.append(ch)
        if len(cleaned) >= limit:
            break
    return "".join(cleaned).strip() if not allow_newlines else "".join(cleaned).rstrip()


def load(env: Mapping[str, str] | None = None) -> dict[str, str]:
    """Read the owner-private sticky note; returns empty strings if absent/invalid."""
    path = config_path(env)
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as stream:
            meta = os.fstat(stream.fileno())
            if not stat.S_ISREG(meta.st_mode) or meta.st_size > MAX_BYTES:
                return {"title": "", "body": ""}
            raw = stream.read(MAX_BYTES + 1)
            if len(raw) > MAX_BYTES:
                return {"title": "", "body": ""}
        data = json.loads(raw.decode("utf-8"))
    except (OSError, ValueError):
        return {"title": "", "body": ""}
    if not isinstance(data, dict) or data.get("version") != 1:
        return {"title": "", "body": ""}
    return {
        "title": _sanitize_text(data.get("title"), limit=MAX_TITLE, allow_newlines=False),
        "body": _sanitize_text(data.get("body"), limit=MAX_BODY, allow_newlines=True),
    }


def save(
    env: Mapping[str, str] | None,
    title: str,
    body: str,
    notify: bool = True,
) -> dict[str, str]:
    """Atomically save the owner-private sticky note and optionally notify the shell."""
    path = config_path(env)
    if path.is_symlink():
        raise ValueError("Refusing to overwrite symlinked sticky note")
    payload_obj = {
        "version": 1,
        "title": _sanitize_text(title, limit=MAX_TITLE, allow_newlines=False),
        "body": _sanitize_text(body, limit=MAX_BODY, allow_newlines=True),
    }
    encoded = (json.dumps(payload_obj, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    if len(encoded) > MAX_BYTES:
        raise ValueError("Sticky note exceeds maximum allowed size")
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=".sticky-note-", dir=str(path.parent))
    try:
        with os.fdopen(fd, "wb") as out:
            os.fchmod(out.fileno(), 0o600)
            out.write(encoded)
            out.flush()
            os.fsync(out.fileno())
        os.replace(tmp_name, path)
    finally:
        if os.path.lexists(tmp_name):
            os.unlink(tmp_name)
    if notify:
        notify_shell()
    return {"title": payload_obj["title"], "body": payload_obj["body"]}
