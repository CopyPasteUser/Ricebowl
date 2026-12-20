"""Import sources: group write is fine only on a user-private group (Mint umask 0002)."""

import os
import stat
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from ricebowl.de import trusted_source


def _info(mode: int, gid: int | None = None) -> os.stat_result:
    gid = os.getegid() if gid is None else gid
    return os.stat_result((stat.S_IFREG | mode, 1, 1, 1, os.geteuid(), gid, 0, 0, 0, 0))


class _Group:
    def __init__(self, members):
        self.gr_mem = members


class _Entry:
    def __init__(self, uid, gid):
        self.pw_uid, self.pw_gid = uid, gid


class WritableByOthersTests(unittest.TestCase):
    def private(self, members=(), others=()):
        uid, gid = os.geteuid(), os.getegid()
        stack = [
            mock.patch.object(trusted_source.pwd, "getpwuid",
                              return_value=mock.Mock(pw_name="me")),
            mock.patch.object(trusted_source.grp, "getgrgid",
                              return_value=_Group(list(members))),
            mock.patch.object(trusted_source.pwd, "getpwall",
                              return_value=[_Entry(uid, gid), *others]),
        ]
        for patcher in stack:
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_plain_and_private_modes_are_trusted(self):
        self.private()
        for mode in (0o600, 0o644, 0o664, 0o660):
            self.assertFalse(trusted_source.writable_by_others(_info(mode)), oct(mode))

    def test_world_write_is_always_refused(self):
        self.private()
        for mode in (0o602, 0o666, 0o646):
            self.assertTrue(trusted_source.writable_by_others(_info(mode)), oct(mode))

    def test_group_write_refused_on_shared_or_foreign_groups(self):
        self.private(members=["me", "other"])
        self.assertTrue(trusted_source.writable_by_others(_info(0o664)))
        self.private(others=[_Entry(os.geteuid() + 1, os.getegid())])
        self.assertTrue(trusted_source.writable_by_others(_info(0o664)))
        self.assertTrue(trusted_source.writable_by_others(_info(0o664, os.getegid() + 7)))

    def test_lookup_failure_fails_closed(self):
        with mock.patch.object(trusted_source.grp, "getgrgid", side_effect=KeyError):
            self.assertTrue(trusted_source.writable_by_others(_info(0o664)))
        self.assertFalse(trusted_source.writable_by_others(_info(0o644)))

    def test_import_of_a_mint_style_0664_png_is_accepted(self):
        from ricebowl.de import assets
        from tests.test_de_portable_wallpapers import png
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "mint.png"
            target.write_bytes(png())
            os.chmod(target, 0o664)
            self.private()
            self.assertTrue(assets._read_owned_png(target))
            os.chmod(target, 0o666)
            with self.assertRaises(assets.AssetError):
                assets._read_owned_png(target)


if __name__ == "__main__":
    unittest.main()
