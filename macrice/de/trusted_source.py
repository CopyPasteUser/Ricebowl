"""Write-permission test for user-chosen import sources (wallpapers, recipes, screenshots).

Mint and Ubuntu give every user a private group and ``umask 0002``, so a PNG saved by
a browser or screenshot tool is ``0664``.  Rejecting all group-write bits turned
ordinary files in ``~/Pictures`` away.  Group write is harmless only while nobody
else is in that group, so it is accepted exactly then.  World write is always
refused, and so is group write on a shared group (``users``, ``sudo``, ...).
"""

from __future__ import annotations

import grp
import os
import pwd
import stat


def _private_group(gid: int) -> bool:
    """True when only the effective user belongs to ``gid`` (a user-private group)."""
    if gid != os.getegid():
        return False
    try:
        me = pwd.getpwuid(os.geteuid()).pw_name
        members = set(grp.getgrgid(gid).gr_mem)
        if members - {me}:
            return False
        return all(entry.pw_uid == os.geteuid() or entry.pw_gid != gid
                   for entry in pwd.getpwall())
    except (KeyError, OSError):
        return False


def writable_by_others(info: os.stat_result) -> bool:
    """True when somebody other than the owner could have written the file."""
    mode = info.st_mode
    if mode & stat.S_IWOTH:
        return True
    return bool(mode & stat.S_IWGRP) and not _private_group(info.st_gid)
