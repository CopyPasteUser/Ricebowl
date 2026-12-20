#!/usr/bin/env python3
"""CI only: real third-party clients as real windows of the XP Luna session.

Starts the real full-login labwc launch for the saved XP Luna selection (the
same recorded exec as smoke_luna_appearance.py, so labwc carries the Luna
theme, rc.xml and the session-only GTK/icon/font/cursor/Qt environment) in a
throw-away HOME, XDG_RUNTIME_DIR and private D-Bus, plus the real
``riceplate-native`` Luna panel. The supervisor, idle lock and polkit agent of
a real login are not started. Then three unmodified distribution programs run
as ordinary Wayland clients, driven with a virtual pointer (wayland_pointer_click)
and a virtual keyboard (wtype), and observed through grim, the panel's window
trace, AT-SPI and the files they write:

* ``thunar``            GTK3 file manager, server-side decoration by labwc
* ``gnome-text-editor`` GTK4 + libadwaita editor, client-side decoration
* ``featherpad``        Qt5 editor (QT_QPA_PLATFORM=wayland, gtk3 platform theme)

Each client: window chrome (exact Luna title band and red close button for the
server-side ones, no server band for the GTK4 client-side one), a taskbar
button (panel trace + AT-SPI), theme as the client itself shows it, a real
save or create operation checked on disk, the close path (a close request with
unsaved work is answered by the application's own prompt, Escape keeps the
window, saving then closing exits it), and the task button going away.

Not covered, by design: Wayland touch/pen (see roadmap section 9), real hardware,
apps that need a portal or GVfs. This is headless pixman on a labwc binary from
PATH (prefix /opt/labwc-sg5 for the 0.7.2 pin), not the ThinkPad.
Usage: smoke_luna_real_clients.py RUNTIME ARTIFACT_DIR
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import pyatspi  # noqa: E402
from PIL import Image  # noqa: E402

import gtk_keyboard  # noqa: E402
import smoke_luna_appearance as appearance  # noqa: E402
import smoke_luna_window_chrome as chrome  # noqa: E402

WIDTH, HEIGHT = 1366, 768
TARGET = Path(os.environ.get("RICEBOWL_TARGET_DIR", ROOT / "components/riceplate-wayland/target"))
NATIVE = TARGET / "release/riceplate-native"
CLICKER = TARGET / "release/examples/wayland_pointer_click"
RECIPE = ROOT / "examples/wayland/xp-luna-columns.json"
# The panel publishes no AT-SPI extents; the first task button of the 1366x768 Luna taskbar
# (to the right of Quick Launch) is a fixed 150 x 26 px cell, as in the other Luna smokes.
FIRST_TASK_BUTTON = (290, 755)
KEY_HOLD_MS = 400
receipts: list[str] = []


class Fail(Exception):
    pass


def passed(cell: str) -> None:
    receipts.append(cell)
    print("PASS: " + cell, flush=True)


def require(condition, message: str) -> None:
    if not condition:
        raise Fail(message)


def wait_for(predicate, message: str, timeout: float = 15.0, step: float = 0.2):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            value = predicate()
        except (LookupError, RuntimeError, OSError, subprocess.SubprocessError, ValueError):
            value = None
        if value:
            return value
        time.sleep(step)
    raise Fail("timeout: " + message)


def wait_for_quiet(predicate, timeout: float):
    """Like wait_for, but None instead of a failure when the condition never holds."""
    try:
        return wait_for(predicate, "condition", timeout)
    except Fail:
        return None


class Session:
    """The Luna labwc session, the panel, and the helpers to drive clients."""

    def __init__(self, base: Path, artifacts: Path):
        self.base, self.artifacts = base, artifacts
        self.home, self.config = appearance.fake_user(base)
        self.runtime = chrome.fresh_runtime(base, "clients")
        env = appearance.session_env(self.runtime, self.home, self.config)
        launch = appearance.recorded_login(self.runtime, env, "xp-luna-columns")
        self.env = {**launch["env"], "WAYLAND_DISPLAY": "wayland-0", "GIO_USE_VFS": "local"}
        argv = launch["argv"][:launch["argv"].index("--startup")] + ["--startup", "true"]
        self.compositor = chrome.Compositor(self.runtime, "labwc")
        process = self.compositor.spawn(argv, launch["env"])
        self.compositor.wait_socket(process, self.runtime / "wayland-0")
        self.keeper = self.compositor.spawn(["wtype", "-k", "F13", "-s", "1800000", "-k", "F13"],
                                            self.env)
        time.sleep(0.5)
        require(self.keeper.poll() is None, "keyboard keeper did not start")
        self.width, self.height = WIDTH, HEIGHT
        self.set_mode(WIDTH, HEIGHT)
        recipe = self.runtime / "luna.json"
        shutil.copy(RECIPE, recipe)
        recipe.chmod(0o600)
        self.panel_log = self.runtime / "panel.log"
        panel_env = {**self.env, "RICEBOWL_DE_TRACE_WINDOWS": "1", "RICEBOWL_DE_NESTED": "0",
                     "RICEBOWL_DE_SCREEN_READER": "1"}
        subprocess.run(["dbus-send", "--session", "--print-reply", "--reply-timeout=5000",
                        "--dest=org.a11y.Bus", "/org/a11y/bus",
                        "org.freedesktop.DBus.Properties.Set", "string:org.a11y.Status",
                        "string:IsEnabled", "variant:boolean:true"],
                       env=self.env, check=True, capture_output=True, timeout=10)
        self.panel_file = self.panel_log.open("wb")
        self.panel = subprocess.Popen([str(NATIVE), "--recipe", str(recipe)], env=panel_env,
                                      stdout=self.panel_file, stderr=subprocess.STDOUT)
        self.compositor.processes.append(self.panel)
        wait_for(lambda: (self.runtime / "riceplate-luna-desktop.sock").exists(),
                 "panel IPC socket", 20)
        time.sleep(1.5)
        self.clients: list[subprocess.Popen] = []

    def set_mode(self, width: int, height: int) -> None:
        for _ in range(40):
            listing = chrome.wayland(self.env, "wlr-randr", check=False).stdout.decode()
            if listing.strip():
                break
            time.sleep(0.25)
        chrome.wayland(self.env, "wlr-randr", "--output", listing.split()[0], "--custom-mode",
                       f"{width}x{height}@60Hz", "--scale", "1")
        self.width, self.height = width, height
        time.sleep(1.0)

    # -- clients ---------------------------------------------------------
    def launch(self, argv: list[str], **extra_env: str) -> subprocess.Popen:
        name = Path(argv[0]).name
        log = (self.runtime / f"{name}.log").open("ab")
        process = subprocess.Popen(argv, env={**self.env, **extra_env}, stdin=subprocess.DEVNULL,
                                   stdout=log, stderr=subprocess.STDOUT)
        self.clients.append(process)
        return process

    def close(self) -> None:
        for process in self.clients:
            if process.poll() is None:
                process.terminate()
        for process in self.clients:
            try:
                process.wait(5)
            except subprocess.TimeoutExpired:
                process.kill()
        self.compositor.close()

    # -- panel window trace ----------------------------------------------
    def events(self, app_id: str) -> list[dict]:
        result = []
        for line in self.panel_log.read_text(errors="replace").splitlines():
            match = re.search(r'RicePlate window event=(\w+) app_id="([^"]*)"(.*)', line)
            if match and match.group(2) == app_id:
                flags = dict(re.findall(r"(\w+)=(\w+)", match.group(3)))
                result.append({"event": match.group(1), **flags})
        return result

    def last_state(self, app_id: str) -> dict:
        ready = [e for e in self.events(app_id) if e["event"] == "ready"]
        return ready[-1] if ready else {}

    def closed_count(self, app_id: str) -> int:
        return sum(1 for e in self.events(app_id) if e["event"] == "closed")

    # -- input -----------------------------------------------------------
    def click(self, x: int, y: int) -> None:
        subprocess.run([str(CLICKER), "--move-only", str(x), str(y), str(self.width), str(self.height)],
                       env=self.env, check=True, timeout=10, capture_output=True)
        time.sleep(0.25)
        subprocess.run([str(CLICKER), str(x), str(y), str(self.width), str(self.height)],
                       env=self.env, check=True, timeout=10, capture_output=True)
        time.sleep(0.4)

    def keys(self, *argv: str, pause: float = 0.5) -> None:
        # GDK3 never matches the highest keycode of wtype's throw-away keymap (see
        # scripts/gtk_keyboard.py), so a named key travels with one unbound pad key.
        args = list(argv)
        if "-k" in args and "-m" not in args:
            args += ["-k", gtk_keyboard.GTK_PAD_KEY]
        # wtype destroys its virtual keyboard when it exits; GTK and Qt translate queued key
        # events late, so a trailing sleep keeps the keymap they were typed with alive until
        # they have been handled (without it labwc 0.7.2 lost keys intermittently, see README).
        args += ["-s", str(KEY_HOLD_MS)]
        subprocess.run(["wtype", *args], env=self.env, check=True, timeout=15)
        time.sleep(pause)

    def ctrl(self, key: str, shift: bool = False, pause: float = 0.6) -> None:
        argv = ["-M", "ctrl"] + (["-M", "shift"] if shift else []) + ["-k", key,
                "-k", gtk_keyboard.GTK_PAD_KEY] + (["-m", "shift"] if shift else []) + ["-m", "ctrl"]
        self.keys(*argv, pause=pause)

    def alt_f4(self) -> None:
        self.keys("-M", "alt", "-k", "F4", "-m", "alt", pause=0.8)

    def type_text(self, text: str) -> None:
        self.keys("-d", "20", text, pause=0.5)

    def shot(self, name: str) -> Path:
        path = self.artifacts / f"luna-clients-{name}.png"
        chrome.capture(self.env, path)
        return path

    # -- accessibility ---------------------------------------------------
    def task_buttons(self) -> list[dict]:
        desktop = pyatspi.Registry.getDesktop(0)
        found = []
        for index in range(min(desktop.childCount, 40)):
            app = desktop.getChildAtIndex(index)
            if app is None or app.name != "riceplate-native":
                continue
            stack = [app]
            while stack:
                node = stack.pop()
                try:
                    if (node.getRoleName() == "push button" and node.name
                            and node.parent is not None and node.parent.getRoleName() == "tool bar"):
                        found.append({"name": node.name})
                    for child_index in range(min(node.childCount, 200)):
                        child = node.getChildAtIndex(child_index)
                        if child is not None:
                            stack.append(child)
                except (LookupError, RuntimeError):
                    continue
        return found

    def app_nodes(self, app_name: str) -> list[tuple[str, str]]:
        """(role, name) of every accessible below the named client application."""
        desktop = pyatspi.Registry.getDesktop(0)
        found: list[tuple[str, str]] = []
        for index in range(min(desktop.childCount, 40)):
            app = desktop.getChildAtIndex(index)
            if app is None or app.name != app_name:
                continue
            stack = [(app, 0)]
            while stack:
                node, depth = stack.pop()
                try:
                    found.append((node.getRoleName(), node.name))
                    if depth < 14:
                        for child_index in range(min(node.childCount, 200)):
                            child = node.getChildAtIndex(child_index)
                            if child is not None:
                                stack.append((child, depth + 1))
                except (LookupError, RuntimeError):
                    continue
        return found

    def has_node(self, app_name: str, role: str, needle: str) -> bool:
        return any(r == role and needle in n for r, n in self.app_nodes(app_name))

    def dump_atspi(self, name: str) -> None:
        lines = []
        desktop = pyatspi.Registry.getDesktop(0)

        def walk(node, depth):
            try:
                box = node.queryComponent().getExtents(pyatspi.DESKTOP_COORDS)
                where = f" @{box.x},{box.y} {box.width}x{box.height}"
            except (NotImplementedError, LookupError, RuntimeError):
                where = ""
            lines.append("  " * depth + f"{node.getRoleName()} {node.name!r}{where}")
            if depth < 8:
                for index in range(min(node.childCount, 100)):
                    child = node.getChildAtIndex(index)
                    if child is not None:
                        walk(child, depth + 1)

        for index in range(min(desktop.childCount, 40)):
            app = desktop.getChildAtIndex(index)
            if app is not None:
                walk(app, 0)
        (self.artifacts / f"luna-clients-atspi-{name}.txt").write_text("\n".join(lines) + "\n")

    def task_button(self, needle: str) -> dict | None:
        for button in self.task_buttons():
            if needle.lower() in button["name"].lower():
                return button
        return None


def words(path: Path) -> str:
    """File text with every run of white space (editors add a final newline) as one space."""
    return " ".join(path.read_text().split())


def environ_of(pid: int) -> dict[str, str]:
    raw = Path(f"/proc/{pid}/environ").read_bytes().split(b"\0")
    return dict(item.decode(errors="replace").split("=", 1) for item in raw if b"=" in item)


def server_chrome(path: Path) -> dict:
    """Exact Luna title band and red close glyph, as the chrome smoke measures them."""
    image = Image.open(path).convert("RGB")
    band = chrome.title_band(image, chrome.ACTIVE)
    require(band is not None and band["columns"] > 150, f"no server-side Luna title band: {band}")
    require(band["height"] == chrome.TITLE, f"title band {band['height']} px != {chrome.TITLE}")
    close = chrome.close_button(image, band)
    require(close["red"] >= 120 and close["white"] >= 15, f"red close button missing: {close}")
    # The window frame: first non-black pixel on a row just below the title, right of the icons.
    row = band["top"] + band["height"] + 40
    band["left"] = next(x for x in range(150, image.width) if image.getpixel((x, row)) != (0, 0, 0))
    band["close_x"] = band["x1"] + 13
    band["max_x"] = band["x1"] - 13
    band["min_x"] = band["x1"] - 39
    band["mid_y"] = band["top"] + band["height"] // 2
    return band


def no_server_chrome(path: Path) -> dict:
    image = Image.open(path).convert("RGB")
    band = chrome.title_band(image, chrome.ACTIVE)
    require(band is None or band["columns"] < 50,
            f"labwc drew a Luna title band on a client-side-decorated window: {band}")
    return {"server_band": band}


def count_near(image: Image.Image, color: tuple[int, int, int], box: tuple[int, int, int, int],
               tolerance: int = 6) -> int:
    pixels = image.load()
    total = 0
    for y in range(box[1], box[3]):
        for x in range(box[0], box[2]):
            value = pixels[x, y][:3]
            if all(abs(a - b) <= tolerance for a, b in zip(value, color)):
                total += 1
    return total


def client_theme_evidence(pid: int, label: str) -> dict:
    env = environ_of(pid)
    keys = ("GTK_THEME", "XCURSOR_THEME", "QT_QPA_PLATFORMTHEME", "FONTCONFIG_FILE", "DCONF_PROFILE")
    seen = {key: env.get(key) for key in keys}
    require(seen["GTK_THEME"] == "RiceBowl-Luna", f"{label}: GTK_THEME {seen}")
    require(seen["XCURSOR_THEME"] == "RiceBowl-Luna-Cursors", f"{label}: cursor {seen}")
    return {key: bool(value) if key.endswith(("FILE", "PROFILE")) else value
            for key, value in seen.items()}


# ------------------------------------------------------------------ Thunar --
def run_thunar(session: Session, work: Path) -> dict:
    folder = work / "files"
    folder.mkdir()
    (folder / "docs").mkdir()
    (folder / "notes.txt").write_text("notes\n")
    (folder / "report.txt").write_text("report\n")
    process = session.launch(["thunar", str(folder)])
    wait_for(lambda: session.last_state("thunar"), "Thunar window in the panel", 30)
    wait_for(lambda: session.task_button("files"), "Thunar task button in AT-SPI", 20)
    time.sleep(1.5)
    shot = session.shot("thunar-open")
    band = server_chrome(shot)
    button = session.task_button("files")
    passed("Thunar: labwc draws the Luna title band (%d px) with a red close button; "
           "taskbar button %r is in the panel and in AT-SPI" % (band["height"], button["name"]))
    state = session.last_state("thunar")
    require(state.get("active") == "true", f"Thunar not active: {state}")

    # Theme as the client itself shows it.
    image = Image.open(shot).convert("RGB")
    left = band["left"]
    top = band["top"] + band["height"]
    view = count_near(image, (255, 255, 255), (left + 260, top + 90, left + 600, top + 340), 0)
    require(view > 30000, f"Thunar file view is not the Luna white base colour ({view})")
    side = image.getpixel((left + 40, top + 260))
    require(side[2] > side[0] + 25 and side[2] > 200, f"Thunar side pane is not Luna blue: {side}")
    theme = client_theme_evidence(process.pid, "thunar")
    passed("Thunar: Luna GTK theme as drawn (white base view, blue places pane) and in the "
           "client environment %s" % json.dumps(theme, sort_keys=True))

    # The File menu, opened by the pointer, is the real themed GTK3 menu.
    session.click(left + 25, top + 17)
    session.shot("thunar-file-menu")
    session.keys("-k", "Escape", pause=0.8)

    # A real file operation checked on disk: select notes.txt with the pointer, F2 opens
    # Thunar's rename dialog, Ctrl+A, a new name, Enter. (Menu items chosen with arrow keys and
    # Shift+Ctrl chords were not reliable through wtype on labwc 0.7.2, so they are not used.)
    # Each input is verified through Thunar's own AT-SPI tree (selection status text, dialog) and
    # repeated at most twice more; the number of attempts is part of the receipt.
    attempts = {"select": 0, "rename dialog": 0}

    def select_item(name: str, x: int) -> None:
        for _ in range(3):
            attempts["select"] += 1
            session.click(x, top + 125)
            if wait_for_quiet(lambda: session.has_node("thunar", "status bar", f'"{name}"'), 4):
                return
        raise Fail(f"Thunar never showed {name!r} as selected (AT-SPI status bar)")

    select_item("notes.txt", left + 286)
    for _ in range(3):
        attempts["rename dialog"] += 1
        session.keys("-k", "F2", pause=0.8)
        if wait_for_quiet(lambda: session.has_node("thunar", "dialog", "Rename"), 4):
            break
    require(session.has_node("thunar", "dialog", "Rename"), "F2 never opened Thunar's rename dialog")
    time.sleep(0.5)
    session.shot("thunar-rename-dialog")
    session.ctrl("a", pause=0.3)
    session.type_text("renamed by luna.txt")
    session.keys("-k", "Return", pause=1.2)
    wait_for(lambda: (folder / "renamed by luna.txt").read_text() == "notes\n"
             and not (folder / "notes.txt").exists(),
             "Thunar renamed the file on disk and kept its content", 10)
    time.sleep(0.8)
    session.shot("thunar-renamed")
    passed("Thunar: pointer-select notes.txt, F2, new name, Enter: the file on disk is now "
           "'renamed by luna.txt' with its content intact, notes.txt is gone "
           "(inputs needed %d selection click(s), %d F2 press(es))"
           % (attempts["select"], attempts["rename dialog"]))

    # Opening a folder retitles the window; the taskbar button follows the title.
    select_item("docs", left + 211)               # folders sort first
    session.keys("-k", "Return", pause=1.5)
    follow = wait_for(lambda: session.task_button("docs"),
                      "taskbar button follows the Thunar window title", 15)
    session.shot("thunar-navigated")
    passed("Thunar: Enter on the selected folder opened it; the window is retitled and the "
           "taskbar button now reads %r" % follow["name"])

    # Taskbar button minimises and restores; chrome buttons maximise and restore.
    session.click(*FIRST_TASK_BUTTON)
    wait_for(lambda: session.last_state("thunar").get("minimized") == "true",
             "taskbar click minimised Thunar", 10)
    session.shot("thunar-minimized")
    session.click(*FIRST_TASK_BUTTON)
    wait_for(lambda: session.last_state("thunar").get("minimized") == "false"
             and session.last_state("thunar").get("active") == "true",
             "taskbar click restored Thunar", 10)
    passed("Thunar: taskbar button click minimised it, a second click restored and activated it")
    time.sleep(0.8)
    band = server_chrome(session.shot("thunar-restored"))
    session.click(band["max_x"], band["mid_y"])
    wait_for(lambda: session.last_state("thunar").get("maximized") == "true",
             "chrome maximise button", 10)
    time.sleep(0.8)
    maxed = chrome.title_band(Image.open(session.shot("thunar-maximized")).convert("RGB"),
                              chrome.ACTIVE)
    require(maxed is not None and maxed["top"] == 0 and maxed["height"] == chrome.TITLE
            and maxed["x1"] - maxed["x0"] > session.width - 120,
            "maximised Luna title band is not flush with the top and full width: %r" % maxed)
    # Buttons of a maximised window sit at the right edge: close, restore, minimise.
    session.click(session.width - 40, chrome.TITLE // 2)
    wait_for(lambda: session.last_state("thunar").get("maximized") == "false",
             "chrome restore button", 10)
    passed("Thunar: Luna maximise button filled the output width, the same button restored it")
    time.sleep(0.8)
    band = server_chrome(session.shot("thunar-restored-again"))

    # Close through the Luna close button: process exits, button disappears.
    before = session.closed_count("thunar")
    session.click(band["close_x"], band["mid_y"])
    code = wait_for(lambda: process.poll() is not None and (process.returncode, True),
                    "Thunar exits after the chrome close button", 15)
    wait_for(lambda: session.closed_count("thunar") > before, "panel dropped the Thunar task", 10)
    require(session.task_button("docs") is None, "Thunar task button is still in AT-SPI")
    session.shot("thunar-closed")
    passed("Thunar: the Luna close button ended the process (exit %s) and removed its task button"
           % code[0])
    return {"title_band": band, "exit": code[0], "theme": theme}


# ------------------------------------------------------- editors (shared) --
def save_via_dialog(session: Session, shot_prefix: str, target: Path, expected: str) -> None:
    session.ctrl("s", pause=1.8)
    session.shot(f"{shot_prefix}-save-dialog")
    session.ctrl("a", pause=0.3)       # the dialog preselects only part of the suggested name
    session.type_text(str(target))
    session.keys("-k", "Return", pause=1.0)
    wait_for(lambda: target.exists() and words(target) == expected,
             f"{shot_prefix} wrote {target.name} with the typed text", 15)


# --------------------------------------------------------- GTK4 text editor --
def run_gtk4(session: Session, work: Path) -> dict:
    target = work / "gtk4-note.txt"
    process = session.launch(["gnome-text-editor"])
    app_id = "org.gnome.TextEditor"
    wait_for(lambda: session.last_state(app_id), "GTK4 editor window in the panel", 30)
    wait_for(lambda: session.task_button("document"), "GTK4 editor task button in AT-SPI", 20)
    time.sleep(1.5)
    shot = session.shot("gtk4-open")
    info = no_server_chrome(shot)
    image = Image.open(shot).convert("RGB")
    # libadwaita's header bar takes the Luna headerbar token (#245edb) from the theme's gtk-4.0.
    blue = count_near(image, (0x24, 0x5E, 0xDB), (0, 0, WIDTH, HEIGHT - 40), 40)
    require(blue > 4000, f"GTK4 header bar is not drawn in the Luna headerbar blue ({blue} px)")
    theme = client_theme_evidence(process.pid, "gnome-text-editor")
    passed("GTK4 editor: client-side decorated (labwc draws no Luna title band), header bar in the "
           "Luna blue (%d px), task button %r; environment %s"
           % (blue, session.task_button("document")["name"], json.dumps(theme, sort_keys=True)))

    session.type_text("luna gtk4 save test")
    time.sleep(0.5)
    save_via_dialog(session, "gtk4", target, "luna gtk4 save test")
    passed("GTK4 editor: typed text, Ctrl+S, typed the path in the real GTK file chooser, Enter: "
           "%s holds the text" % target.name)
    wait_for(lambda: session.task_button("gtk4-note"), "task button follows the saved file name", 15)
    session.shot("gtk4-saved")
    passed("GTK4 editor: the task button now reads %r"
           % session.task_button("gtk4-note")["name"])

    # Unsaved change + close request: the app answers with its own prompt.
    session.type_text(" and more")
    time.sleep(0.5)
    session.alt_f4()
    time.sleep(1.2)
    session.shot("gtk4-close-prompt")
    require(process.poll() is None, "GTK4 editor closed with unsaved changes (no prompt)")
    session.keys("-k", "Escape", pause=0.8)
    require(process.poll() is None, "Escape on the prompt closed the editor")
    require(words(target) == "luna gtk4 save test", "file changed without a save")
    passed("GTK4 editor: Alt+F4 with unsaved changes did not close it (own prompt), Escape kept "
           "the window and the file on disk unchanged")
    session.ctrl("s", pause=1.2)
    wait_for(lambda: words(target) == "luna gtk4 save test and more",
             "Ctrl+S saved the later text", 10)
    before = session.closed_count(app_id)
    session.alt_f4()
    code = wait_for(lambda: process.poll() is not None and (process.returncode, True),
                    "GTK4 editor exits when saved and asked to close", 15)
    wait_for(lambda: session.closed_count(app_id) > before, "panel dropped the editor task", 10)
    require(session.task_button("gtk4-note") is None, "editor task button still in AT-SPI")
    session.shot("gtk4-closed")
    passed("GTK4 editor: after the save, Alt+F4 ended it (exit %s) and removed the task button"
           % code[0])
    return {"exit": code[0], "header_blue_px": blue, "theme": theme, **info}


# ---------------------------------------------------------------- Qt editor --
def run_qt(session: Session, work: Path) -> dict:
    target = work / "qt-note.txt"
    process = session.launch(["featherpad"], QT_QPA_PLATFORM="wayland")
    app_id = "featherpad"
    wait_for(lambda: session.last_state(app_id), "Qt editor window in the panel", 30)
    wait_for(lambda: session.task_button("untitled"), "Qt editor task button in AT-SPI", 20)
    time.sleep(1.5)
    shot = session.shot("qt-open")
    band = server_chrome(shot)
    env = environ_of(process.pid)
    require(env.get("QT_QPA_PLATFORM") == "wayland" and env.get("QT_QPA_PLATFORMTHEME") == "gtk3",
            f"Qt environment: {env.get('QT_QPA_PLATFORM')} {env.get('QT_QPA_PLATFORMTHEME')}")
    passed("Qt5 editor (wayland plugin, gtk3 platform theme): labwc draws the Luna title band "
           "(%d px) with a red close button; task button %r"
           % (band["height"], session.task_button("untitled")["name"]))

    session.type_text("luna qt save test")
    time.sleep(0.5)
    save_via_dialog(session, "qt", target, "luna qt save test")
    passed("Qt5 editor: typed text, Ctrl+S, typed the path in the file dialog, Enter: %s holds "
           "the text" % target.name)
    wait_for(lambda: session.task_button("/tmp/"),   # FeatherPad titles the window with the full path
             "task button follows the saved file name", 15)
    session.shot("qt-saved")
    band = server_chrome(session.shot("qt-saved-check"))

    session.type_text(" and more")
    time.sleep(0.5)
    session.click(band["close_x"], band["mid_y"])
    time.sleep(1.5)
    session.shot("qt-close-prompt")
    require(process.poll() is None, "Qt editor closed with unsaved changes (no prompt)")
    session.keys("-k", "Escape", pause=0.8)
    require(process.poll() is None, "Escape on the Qt prompt closed the editor")
    require(words(target) == "luna qt save test", "file changed without a save")
    passed("Qt5 editor: the Luna close button with unsaved changes raised the application's own "
           "prompt, Escape kept the window and the file unchanged")
    session.ctrl("s", pause=1.2)
    wait_for(lambda: words(target) == "luna qt save test and more",
             "Ctrl+S saved the later text", 10)
    band = server_chrome(session.shot("qt-saved-again"))
    before = session.closed_count(app_id)
    session.click(band["close_x"], band["mid_y"])
    code = wait_for(lambda: process.poll() is not None and (process.returncode, True),
                    "Qt editor exits after the chrome close button", 15)
    wait_for(lambda: session.closed_count(app_id) > before, "panel dropped the Qt task", 10)
    require(session.task_button("/tmp/") is None, "Qt task button still in AT-SPI")
    session.shot("qt-closed")
    passed("Qt5 editor: after the save, the Luna close button ended it (exit %s) and removed the "
           "task button" % code[0])
    return {"exit": code[0], "title_band": band}


# ------------------------------------------------- smaller screen, same client --
def run_small_screen(session: Session, work: Path) -> dict:
    session.set_mode(1024, 768)
    folder = work / "small"
    folder.mkdir()
    process = session.launch(["thunar", str(folder)])
    wait_for(lambda: session.last_state("thunar").get("active") == "true",
             "Thunar window at 1024x768", 30)
    wait_for(lambda: session.task_button("small"), "Thunar task button at 1024x768", 20)
    time.sleep(1.5)
    band = server_chrome(session.shot("small-1024-open"))
    session.click(band["max_x"], band["mid_y"])
    wait_for(lambda: session.last_state("thunar").get("maximized") == "true",
             "chrome maximise button at 1024x768", 10)
    time.sleep(0.8)
    maxed = chrome.title_band(Image.open(session.shot("small-1024-maximized")).convert("RGB"),
                              chrome.ACTIVE)
    require(maxed is not None and maxed["top"] == 0 and maxed["x1"] - maxed["x0"] > 1024 - 120,
            "maximised Luna title band is not full width at 1024x768: %r" % maxed)
    require(session.task_button("small") is not None, "task button lost while maximised")
    session.click(1024 - 40, chrome.TITLE // 2)
    wait_for(lambda: session.last_state("thunar").get("maximized") == "false",
             "chrome restore button at 1024x768", 10)
    time.sleep(0.8)
    band = server_chrome(session.shot("small-1024-restored"))
    before = session.closed_count("thunar")
    session.click(band["close_x"], band["mid_y"])
    wait_for(lambda: process.poll() is not None, "Thunar exits at 1024x768", 15)
    wait_for(lambda: session.closed_count("thunar") > before, "panel dropped the task", 10)
    passed("1024x768: the same Thunar gets the Luna title band, its task button, a full-width "
           "maximise and restore, and closes (exit %s)" % process.returncode)
    return {"exit": process.returncode}


def main() -> int:
    base, artifacts = Path(sys.argv[1]), Path(sys.argv[2])
    artifacts.mkdir(parents=True, exist_ok=True)
    base.mkdir(mode=0o700, exist_ok=True)
    labwc = shutil.which("labwc")
    require(labwc is not None, "labwc missing")
    version = subprocess.run([labwc, "--version"], capture_output=True, text=True,
                             check=True).stdout.strip()
    packages = {}
    for package in ("thunar", "gnome-text-editor", "featherpad", "qtwayland5", "libgtk-4-1"):
        out = subprocess.run(["dpkg-query", "-W", "-f=${Version}", package],
                             capture_output=True, text=True)
        packages[package] = out.stdout.strip() or None
    print(f"[luna-clients] {labwc} ({version}) clients {packages}", flush=True)
    session = Session(base, artifacts)
    summary: dict[str, object] = {"labwc": version, "packages": packages}
    work = base / "work"
    work.mkdir()
    try:
        for name, step in (("thunar", run_thunar), ("gtk4-editor", run_gtk4),
                           ("qt-editor", run_qt), ("small-screen", run_small_screen)):
            summary[name] = step(session, work)
            time.sleep(1.0)
        require(session.panel.poll() is None, "the panel exited during the run")
    except BaseException:
        try:
            session.shot("failure")
            session.dump_atspi("failure")
        except BaseException:
            pass
        for log in sorted(session.runtime.glob("*.log")):
            sys.stderr.write(f"--- {log.name}\n{log.read_text(errors='replace')[-2500:]}\n")
        raise
    finally:
        session.close()
    summary["receipt"] = receipts
    (artifacts / "luna-clients-receipt.json").write_text(
        json.dumps(summary, indent=1, sort_keys=True) + "\n")
    (artifacts / "luna-clients-receipt.txt").write_text(
        "\n".join("PASS: " + cell for cell in receipts) + "\n")
    print(f"PASS: {len(receipts)} real-client cells on {version}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
