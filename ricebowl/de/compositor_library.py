"""Use RiceBowl's patched wlroots for the session compositor only.

Ubuntu 24.04's wlroots 0.17.1 crashes the whole session when a client drags the
same data source twice (``packaging/wlroots/drag-source-reuse.patch``). The
optional package ``ricebowl-wlroots`` keeps a fixed copy beside the system one;
programs started in the session keep their own library path.
"""
from __future__ import annotations

import shlex
import stat
from pathlib import Path
from typing import MutableMapping

LIBRARY = Path("/usr/lib/ricebowl-wlroots/libwlroots.so.12")
VARIABLE = "LD_LIBRARY_PATH"


def available(library: Path = LIBRARY, *, owner: int = 0) -> bool:
    """Only a regular file that nobody but ``owner`` can replace is loaded."""
    try:
        for path in (library.parent, library):
            info = path.lstat()
            if info.st_uid != owner or info.st_mode & 0o022:
                return False
        return stat.S_ISREG(info.st_mode)
    except OSError:
        return False


def apply(env: MutableMapping[str, str], command: str, *, library: Path = LIBRARY,
          owner: int = 0) -> str:
    """Point ``env`` at the fixed library and return ``command`` without it."""
    if not available(library, owner=owner):
        return command
    previous = env.get(VARIABLE)
    folder = str(library.parent)
    env[VARIABLE] = f"{folder}:{previous}" if previous else folder
    restore = (f"export {VARIABLE}={shlex.quote(previous)}" if previous
               else f"unset {VARIABLE}")
    return f"{restore}; {command}"
