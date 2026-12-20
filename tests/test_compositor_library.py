"""The patched wlroots is used by labwc only and never from an unsafe place."""
import os
import subprocess

import pytest

from ricebowl.de import compositor_library


@pytest.fixture
def library(tmp_path):
    folder = tmp_path / "ricebowl-wlroots"
    folder.mkdir(mode=0o755)
    path = folder / "libwlroots.so.12"
    path.write_bytes(b"elf")
    path.chmod(0o644)
    folder.chmod(0o755)
    return path


def test_missing_library_changes_nothing(tmp_path):
    env = {}
    assert compositor_library.apply(env, "x", library=tmp_path / "none" / "lib") == "x"
    assert env == {}


@pytest.mark.parametrize("previous", [None, "/opt/a b/lib"])
def test_programs_get_their_own_library_path_back(library, previous):
    env = {"PATH": os.environ["PATH"]}
    if previous:
        env["LD_LIBRARY_PATH"] = previous
    command = compositor_library.apply(env, 'printf "%s" "${LD_LIBRARY_PATH-unset}"',
                                       library=library, owner=os.getuid())
    assert env["LD_LIBRARY_PATH"].split(":")[0] == str(library.parent)
    shown = subprocess.run(["sh", "-c", command], env=env, capture_output=True, text=True).stdout
    assert shown == (previous or "unset")


def test_replaceable_or_foreign_library_is_refused(library):
    uid = os.getuid()
    assert compositor_library.available(library, owner=uid)
    assert not compositor_library.available(library, owner=uid + 1)
    library.chmod(0o666)
    assert not compositor_library.available(library, owner=uid)
    library.unlink()
    library.symlink_to("/etc/passwd")
    assert not compositor_library.available(library, owner=uid)
