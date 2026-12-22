"""Per-user session UI language preference for RiceBowl Wayland sessions."""

from __future__ import annotations

import json
import os
import tempfile
from collections.abc import Mapping, MutableMapping
from pathlib import Path

SUPPORTED = ("auto", "en", "de", "ro", "fr", "es", "it", "pt", "nl", "pl")

LANGUAGE_LABELS: dict[str, str] = {
    "auto": "Automatic (system locale)",
    "en": "English",
    "de": "Deutsch",
    "ro": "Română",
    "fr": "Français",
    "es": "Español",
    "it": "Italiano",
    "pt": "Português",
    "nl": "Nederlands",
    "pl": "Polski",
}

_LOCALE_MAP: dict[str, str] = {
    "en": "en_US.UTF-8",
    "de": "de_DE.UTF-8",
    "ro": "ro_RO.UTF-8",
    "fr": "fr_FR.UTF-8",
    "es": "es_ES.UTF-8",
    "it": "it_IT.UTF-8",
    "pt": "pt_PT.UTF-8",
    "nl": "nl_NL.UTF-8",
    "pl": "pl_PL.UTF-8",
}

FILE_NAME = "ui-language.json"


def _prefs_path(env: Mapping[str, str] | None = None) -> Path:
    e = os.environ if env is None else env
    cfg = Path(e.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    return cfg / "ricebowl" / FILE_NAME


def load(env: Mapping[str, str] | None = None) -> str:
    """Return the saved UI language code or ``"auto"`` when absent/corrupt."""
    path = _prefs_path(env)
    try:
        if not path.is_file() or path.is_symlink() or path.stat().st_size > 1024:
            return "auto"
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, UnicodeDecodeError):
        return "auto"
    if not isinstance(data, dict) or data.get("version") != 1:
        return "auto"
    code = data.get("language")
    return code if isinstance(code, str) and code in SUPPORTED else "auto"


def save(code: str, env: Mapping[str, str] | None = None) -> str:
    """Validate and atomically store the UI language preference (mode 0600)."""
    if code not in SUPPORTED:
        raise ValueError(f"Unsupported language code: {code!r}")
    path = _prefs_path(env)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps({"version": 1, "language": code}, sort_keys=True) + "\n"
    fd, tmp_name = tempfile.mkstemp(prefix=".ricebowl-lang-", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        os.chmod(tmp_name, 0o600)
        os.replace(tmp_name, path)
    except BaseException:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise
    return code


def apply(env: MutableMapping[str, str]) -> dict[str, str]:
    """Export LANGUAGE and LC_MESSAGES into ``env`` if a non-auto language is saved."""
    code = load(env)
    if code == "auto" or code not in _LOCALE_MAP:
        return {}
    applied = {
        "LANGUAGE": f"{code}:en",
        "LC_MESSAGES": _LOCALE_MAP[code],
    }
    env.update(applied)
    return applied
