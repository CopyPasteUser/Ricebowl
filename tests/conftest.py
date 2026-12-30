"""Keep the test run away from the developer's live Wayland session.

A test run started from inside a RiceBowl session inherits its environment. Several code paths act
on that session when a test does not stub them: ``labwc --exit`` ends the session named by
``LABWC_PID``; ``app_close.request_close_windows`` talks to the live RicePlate socket in
``XDG_RUNTIME_DIR`` and closes every open window; ``app_close.terminate_apps`` SIGTERMs every GUI
client of ``WAYLAND_DISPLAY``. So the test process gets a private empty runtime dir and no
session variables. Tests that need a variable set it themselves (``mock.patch.dict``).
"""
import atexit
import os
import shutil
import tempfile

for _name in ("LABWC_PID", "WAYLAND_DISPLAY", "WAYLAND_SOCKET", "RICEBOWL_DE_LIVE",
              "RICEBOWL_DE_SESSION_CONFIG", "RICEBOWL_DE_SHELL_CHILD", "RICEBOWL_DM_SESSION",
              "DBUS_SESSION_BUS_ADDRESS"):
    os.environ.pop(_name, None)

_runtime = tempfile.mkdtemp(prefix="ricebowl-test-runtime-")
os.chmod(_runtime, 0o700)
os.environ["XDG_RUNTIME_DIR"] = _runtime
# Nor may a test write the developer's state, such as the time of the last update check.
os.environ["XDG_STATE_HOME"] = os.path.join(_runtime, "state")
# Nor the settings: a test that activated Luna once switched the look of the running desktop.
os.environ["HOME"] = os.path.join(_runtime, "home")
os.mkdir(os.environ["HOME"], 0o700)
os.mkdir(os.path.join(os.environ["HOME"], ".config"), 0o700)
for _name in ("XDG_CONFIG_HOME", "XDG_CACHE_HOME", "XDG_DATA_HOME"):
    os.environ.pop(_name, None)
# No test may become root: recipe switches would rebuild the real boot splash.
_bin = os.path.join(_runtime, "bin")
os.mkdir(_bin)
with open(os.path.join(_bin, "sudo"), "w", encoding="utf-8") as _sudo:
    _sudo.write("#!/bin/sh\nexit 1\n")
os.chmod(_sudo.name, 0o755)
os.environ["PATH"] = _bin + os.pathsep + os.environ.get("PATH", "/usr/bin:/bin")
atexit.register(shutil.rmtree, _runtime, ignore_errors=True)
