"""Owner-private Quick Launch list for the XP Luna taskbar."""

from __future__ import annotations

import json
import os
import re
import tempfile
from collections.abc import Mapping
from pathlib import Path

MAX_ITEMS = 10
FILE_NAME = "native-quick-launch.json"
BUILTINS: tuple[tuple[str, str], ...] = (
    ("files", "Files"),
    ("terminal", "Terminal"),
    ("show-desktop", "Show Desktop"),
    ("applications", "Applications"),
)
_BUILTIN_IDS = frozenset(k for k, _ in BUILTINS)
DEFAULT_ITEMS: tuple[str, ...] = ("files", "terminal", "show-desktop")
_DESKTOP_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._\-@]{0,200}\.desktop$")


def _path(env: Mapping[str, str] | None = None) -> Path:
    e = os.environ if env is None else env
    cfg = Path(e.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    return cfg / "ricebowl" / FILE_NAME


def _valid_item(item: object) -> bool:
    if not isinstance(item, str):
        return False
    if item in _BUILTIN_IDS:
        return True
    if item.startswith("desktop:"):
        return bool(_DESKTOP_ID_RE.fullmatch(item[len("desktop:"):]))
    return False


def _validate_items(items: list[str]) -> list[str]:
    if not isinstance(items, list) or len(items) > MAX_ITEMS:
        raise ValueError("Quick Launch supports at most 10 items")
    cleaned: list[str] = []
    for item in items:
        if not _valid_item(item):
            raise ValueError(f"Unsupported Quick Launch item: {item!r}")
        if item not in cleaned:
            cleaned.append(item)
    return cleaned


def load(env: Mapping[str, str] | None = None) -> list[str]:
    """Return the saved Quick Launch list or ``DEFAULT_ITEMS`` when absent/corrupt."""
    p = _path(env)
    try:
        if not p.is_file() or p.is_symlink() or p.stat().st_size > 4096:
            return list(DEFAULT_ITEMS)
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError, UnicodeDecodeError):
        return list(DEFAULT_ITEMS)
    if not isinstance(data, dict) or data.get("version") != 1:
        return list(DEFAULT_ITEMS)
    items = data.get("items")
    if not isinstance(items, list):
        return list(DEFAULT_ITEMS)
    try:
        return _validate_items(items)
    except ValueError:
        return list(DEFAULT_ITEMS)


def save(items: list[str], env: Mapping[str, str] | None = None) -> list[str]:
    """Validate and atomically store the Quick Launch list (mode 0600)."""
    cleaned = _validate_items(items)
    p = _path(env)
    p.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps({"version": 1, "items": cleaned}, separators=(",", ":")) + "\n"
    fd, tmp_name = tempfile.mkstemp(prefix=".ricebowl-ql-", dir=p.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        os.chmod(tmp_name, 0o600)
        os.replace(tmp_name, p)
    except BaseException:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise
    return cleaned


def reset(env: Mapping[str, str] | None = None) -> list[str]:
    """Remove any custom Quick Launch file and return ``DEFAULT_ITEMS``."""
    p = _path(env)
    try:
        if p.is_file() and not p.is_symlink():
            p.unlink()
    except OSError:
        pass
    return list(DEFAULT_ITEMS)
