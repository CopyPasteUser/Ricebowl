"""P0-6: the setup balloon appears once per missing-tool set, not every login."""

import os
import stat
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from ricebowl.de import session_services


class SetupNoticeStateTests(unittest.TestCase):
    A = "No polkit authentication agent is installed."
    B = "The network applet is not installed."

    def run_state(self, *sets):
        with tempfile.TemporaryDirectory() as state:
            with mock.patch.dict(os.environ, {"XDG_STATE_HOME": state}):
                results = [session_services.unseen_notices(list(items)) for items in sets]
                mode = {}
                path = Path(state) / "ricebowl" / "setup-notice.json"
                if path.exists():
                    mode = {"file": stat.S_IMODE(path.stat().st_mode),
                            "dir": stat.S_IMODE(path.parent.stat().st_mode)}
            return results, mode

    def test_first_login_shows_everything_second_login_nothing(self):
        results, mode = self.run_state([self.A, self.B], [self.A, self.B])
        self.assertEqual(results, [[self.A, self.B], []])
        self.assertEqual(mode, {"file": 0o600, "dir": 0o700})

    def test_only_a_newly_missing_tool_notifies_again(self):
        results, _ = self.run_state([self.A], [self.A, self.B], [self.B], [self.A, self.B])
        # B is new on login 2; shrinking to B is silent; A missing again is new.
        self.assertEqual(results, [[self.A], [self.B], [], [self.A]])

    def test_empty_set_resets_so_a_later_gap_notifies(self):
        results, _ = self.run_state([self.A], [], [self.A])
        self.assertEqual(results, [[self.A], [], [self.A]])

    def test_corrupt_foreign_or_symlinked_state_fails_open(self):
        with tempfile.TemporaryDirectory() as state:
            directory = Path(state) / "ricebowl"
            directory.mkdir(mode=0o700)
            path = directory / "setup-notice.json"
            with mock.patch.dict(os.environ, {"XDG_STATE_HOME": state}):
                path.write_text("{not json")
                path.chmod(0o600)
                self.assertEqual(session_services.unseen_notices([self.A]), [self.A])
                path.unlink()
                target = Path(state) / "elsewhere"
                target.write_text('["%s"]' % self.A)
                path.symlink_to(target)
                self.assertEqual(session_services.unseen_notices([self.A]), [self.A])
                self.assertEqual(target.read_text(), '["%s"]' % self.A)  # never written through
                path.unlink()
                path.write_text('["%s"]' % self.A)
                path.chmod(0o666)  # group/world writable state is ignored
                self.assertEqual(session_services.unseen_notices([self.A]), [self.A])


if __name__ == "__main__":
    unittest.main()
