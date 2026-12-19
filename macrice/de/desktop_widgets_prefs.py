"""Per-look desktop widget preferences (shown/hidden, saved positions).

File: ``$XDG_CONFIG_HOME/ricebowl/desktop-widgets.json`` (fallback
``~/.config``), ``{"version":1,"<look>":{"hidden":bool,"disabled":[id,...],"positions":{id:[x,y]}}}``.
The native shell owns positions; Settings toggles ``hidden``, switches single
widgets off (``disabled``) and resets ``positions``. Malformed files are ignored.
"""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

from .desktop_icons import LOOKS, notify_shell

MAX_BYTES = 64 * 1024


def config_path(env: dict | None = None) -> Path:
    env = os.environ if env is None else env
    base = env.get("XDG_CONFIG_HOME") or ""
    root = Path(base) if base.startswith("/") else Path(env.get("HOME", "~")).expanduser() / ".config"
    return root / "ricebowl" / "desktop-widgets.json"


def _read(env: dict | None) -> dict:
    try:
        path = config_path(env)
        if path.is_symlink() or path.stat().st_size > MAX_BYTES:
            return {}
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict) or data.get("version") != 1:
        return {}
    return {k: v for k, v in data.items() if k != "version" and isinstance(v, dict)}


def _write(env: dict | None, looks: dict) -> None:
    path = config_path(env)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=".desktop-widgets-", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as out:
            json.dump({"version": 1, **looks}, out, indent=1, sort_keys=True)
        os.replace(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)


def _check(look: str) -> None:
    if look not in LOOKS:
        raise ValueError("Unknown look")


def load(env: dict | None, look: str) -> dict:
    """``{"hidden": bool, "positions": {...}}`` for ``look`` (defaults if absent)."""
    entry = _read(env).get(look, {})
    positions = entry.get("positions")
    return {"hidden": entry.get("hidden") is True,
            "positions": dict(positions) if isinstance(positions, dict) else {}}


def set_hidden(env: dict | None, look: str, hidden: bool, notify: bool = True) -> None:
    _check(look)
    looks = _read(env)
    looks.setdefault(look, {})["hidden"] = bool(hidden)
    _write(env, looks)
    if notify:
        notify_shell()


def reset_positions(env: dict | None, look: str, notify: bool = True) -> None:
    _check(look)
    looks = _read(env)
    if look in looks:
        looks[look].pop("positions", None)
        _write(env, looks)
    if notify:
        notify_shell()


MAX_DISABLED = 16


def load_disabled(env: dict | None, look: str) -> list[str]:
    """Widget ids the owner switched off for ``look`` (junk entries dropped)."""
    raw = _read(env).get(look, {}).get("disabled")
    if not isinstance(raw, list):
        return []
    return [i for i in raw if isinstance(i, str) and 2 <= len(i) <= 24][:MAX_DISABLED]


def set_disabled(env: dict | None, look: str, ids, notify: bool = True) -> None:
    """Replace the list of switched-off widgets of ``look``."""
    _check(look)
    clean = sorted({i for i in ids if isinstance(i, str) and 2 <= len(i) <= 24})[:MAX_DISABLED]
    looks = _read(env)
    entry = looks.setdefault(look, {})
    if clean:
        entry["disabled"] = clean
    else:
        entry.pop("disabled", None)
    _write(env, looks)
    if notify:
        notify_shell()


def recipe_widgets(look: str) -> list[tuple[str, str]]:
    """``(id, kind)`` of the widgets the look's recipe declares (may be empty)."""
    from . import recipes
    try:
        token = recipes.selected_recipe()
        if token is None and look in recipes.SHIPPED_PRESETS:
            token = look
        recipe = recipes.load(token) if token else None
    except Exception:  # noqa: BLE001 - settings must open even with a broken recipe
        return []
    composition = getattr(recipe, "composition", None)
    if composition is None:
        return []
    return [(w.widget_id, w.kind) for w in composition.widgets]
