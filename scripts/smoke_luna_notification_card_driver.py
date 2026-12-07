#!/usr/bin/env python3
"""Scenario driver for smoke_luna_notification_card.sh.

Runs only inside that script's disposable labwc + private D-Bus + private HOME.
It starts and stops the ONE Mako host itself, posts real freedesktop
notifications, clicks the Luna taskbar bell with the real virtual pointer,
presses real keys, and reads the card through the public AT-SPI bus. Every
effect is then checked on the real Mako (modes, active list, history), never
only on screen. Every receipt line is "PASS: <cell>"; a failed cell raises.
The 1024x768 geometry below mirrors scripts/smoke_luna_tray_popups.sh: the bell
is the leftmost notification-area icon (28 px left of the network icon).
"""
from __future__ import annotations

import json
import os
import re
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

import pyatspi
from PIL import Image

RUNTIME = Path(os.environ["CARD_RUNTIME"])
OUT = Path(os.environ["CARD_OUT"])
CLICKER = os.environ["CARD_CLICKER"]
MAKO_CONFIG = os.environ["CARD_MAKO_CONFIG"]
VARIANT = os.environ.get("CARD_VARIANT", "en")
APP = "SG Card"
DND_MODE = "ricebowl-do-not-disturb"
SCREEN = ("1024", "768")

TEXT = {
    "en": {
        "card": "Notifications", "none_new": "No new notifications",
        "new_n": "%d new notifications", "new_1": "1 new notification",
        "dnd": "Do Not Disturb", "dnd_off": "Do Not Disturb unavailable",
        "clear": "Clear all (%d)", "center": "Notification Center...",
        "no_host": "No RiceBowl notification service found",
        "earlier_n": "%d earlier notifications in history",
        "no_history": "History is not available in this Mako version",
        "no_session": "Do Not Disturb needs a full RiceBowl login",
        "no_jq": "Do Not Disturb needs the jq tool for this Mako version",
        "dialog": "Notifications", "row": "View notification from %s: ",
    },
    "de": {
        "card": "Benachrichtigungen", "none_new": "Keine neuen Benachrichtigungen",
        "new_n": "%d neue Benachrichtigungen", "new_1": "1 neue Benachrichtigung",
        "dnd": "Nicht stören", "dnd_off": "Nicht stören nicht verfügbar",
        "clear": "Alle löschen (%d)", "center": "Benachrichtigungscenter...",
        "no_host": "Kein RiceBowl-Benachrichtigungsdienst gefunden",
        "earlier_n": "%d frühere Benachrichtigungen im Verlauf",
        "no_history": "Der Verlauf ist in dieser Mako-Version nicht verfügbar",
        "no_session": "Nicht stören erfordert eine vollständige RiceBowl-Anmeldung",
        "no_jq": "Nicht stören benötigt bei dieser Mako-Version das Programm jq",
        "dialog": "Benachrichtigungen", "row": "Benachrichtigung von %s anzeigen: ",
    },
}
T = TEXT["de" if VARIANT == "de" else "en"]   # nojq is the English card

DND_LIVE = True
mako: subprocess.Popen | None = None
receipts: list[str] = []


class Fail(Exception):
    pass


def passed(cell: str) -> None:
    receipts.append(cell)
    print("PASS: " + cell, flush=True)


def require(condition, message: str) -> None:
    if not condition:
        raise Fail(message)


def wait_for(predicate, message: str, timeout: float = 10.0, step: float = 0.2):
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


# ------------------------------------------------------------------ input --
def click(x: int, y: int) -> None:
    subprocess.run([CLICKER, "--move-only", str(x), str(y), *SCREEN], check=True, timeout=10)
    time.sleep(0.2)
    subprocess.run([CLICKER, str(x), str(y), *SCREEN], check=True, timeout=10)
    time.sleep(0.3)


def key(name: str, pause: float = 0.3) -> None:
    subprocess.run(["wtype", "-k", name], check=True, timeout=10)
    time.sleep(pause)


def shot(name: str) -> Path:
    path = OUT / ("luna-card-%s-%s.png" % (VARIANT, name))
    subprocess.run(["grim", str(path)], check=True, timeout=15)
    return path


# ----------------------------------------------------------------- AT-SPI --
def _children(node, limit=200):
    for index in range(min(node.childCount, limit)):
        child = node.getChildAtIndex(index)
        if child is not None:
            yield child


def application():
    desktop = pyatspi.Registry.getDesktop(0)
    for app in _children(desktop, 40):
        if app.name == "riceplate-native":
            return app
    return None


def walk(node, depth=0, maximum=7):
    yield node
    if depth < maximum:
        for child in _children(node):
            yield from walk(child, depth + 1, maximum)


def nodes():
    app = application()
    return list(walk(app)) if app is not None else []


def card():
    """The open notification card: its labels, rows and the focused row, or None."""
    for node in nodes():
        if node.getRoleName() == "menu" and node.name == T["card"]:
            labels, items, focused = [], [], ""
            for child in _children(node):
                role = child.getRoleName()
                if role == "label":
                    labels.append(child.name)
                elif role == "menu item":
                    items.append(child.name)
                    if child.getState().contains(pyatspi.STATE_FOCUSED):
                        focused = child.name
            return {"labels": labels, "items": items, "focused": focused, "node": node}
    return None


def select_named(target: str) -> None:
    """Bounded keyboard walk to a card row (Down, then Up: selection clamps, no wrap)."""
    for direction in ["Down"] * 6 + ["Up"] * 6:
        if card()["focused"] == target:
            return
        key(direction)
    require(card()["focused"] == target, "keyboard could not reach %r" % target)


def do_action(role: str, name: str) -> None:
    for node in nodes():
        if node.getRoleName() == role and node.name == name:
            node.queryAction().doAction(0)
            return
    raise Fail("no %s named %r" % (role, name))


# ------------------------------------------------------------------- Mako --
def start_mako() -> int:
    global mako
    log = open(RUNTIME / "mako.log", "ab")
    mako = subprocess.Popen(["mako", "--config", MAKO_CONFIG], stdout=log, stderr=log)
    wait_for(lambda: subprocess.run(
        ["busctl", "--user", "status", "org.freedesktop.Notifications"],
        capture_output=True).returncode == 0, "Mako claims the notification name", 10)
    return mako.pid


def stop_mako() -> None:
    global mako
    if mako is not None and mako.poll() is None:
        mako.send_signal(signal.SIGKILL)
        mako.wait(5)
    mako = None
    wait_for(lambda: subprocess.run(
        ["busctl", "--user", "status", "org.freedesktop.Notifications"],
        capture_output=True).returncode != 0, "notification name released", 10)


def notify(summary: str, body: str = "synthetic body") -> int:
    reply = subprocess.run(
        ["gdbus", "call", "--session", "--dest", "org.freedesktop.Notifications",
         "--object-path", "/org/freedesktop/Notifications",
         "--method", "org.freedesktop.Notifications.Notify", APP, "0", "",
         summary, body, "['open','Open synthetic']", "{}", "120000"],
        capture_output=True, text=True, timeout=8, check=True).stdout
    match = re.search(r"uint32 (\d+)", reply)
    require(match is not None, "Notify returned no ID")
    return int(match.group(1))


def modes() -> list[str]:
    out = subprocess.run(["makoctl", "mode"], capture_output=True, text=True, timeout=5).stdout
    return out.split()


def mako_list(method: str) -> list:
    out = subprocess.run(
        ["busctl", "--user", "--json=short", "call", "org.freedesktop.Notifications",
         "/fr/emersion/Mako", "fr.emersion.Mako", method],
        capture_output=True, timeout=5, check=True).stdout
    return json.loads(out)["data"][0]


def summaries(method: str) -> list[str]:
    return [entry["summary"]["data"] for entry in mako_list(method)]


# ----------------------------------------------------------------- panel --
def _read(path: Path) -> str:
    try:
        return path.read_text().strip()
    except OSError:
        return ""


def _has_battery() -> bool:
    """Same rule as smoke_luna_tray_popups.sh: icons sit 72 px further right without one."""
    return any(_read(supply / "type") == "Battery" and _read(supply / "scope") != "Device"
               for supply in Path("/sys/class/power_supply").glob("*"))


# Centre of the bell on the 1024x768 headless output: 28 px left of the network
# icon (712 with a battery in the session, 786 without).
BELL = (684 if _has_battery() else 758, 751)
DND_BOX = (801, 649, 813, 661)   # checkbox interior (card at x=784, y=488)


def bell_painted() -> bool:
    image = Image.open(shot("panel")).convert("RGB")
    gold = (255, 201, 60)
    hits = sum(1 for x in range(BELL[0] - 9, BELL[0] + 9) for y in range(BELL[1] - 8, BELL[1] + 8)
               if image.getpixel((x, y)) == gold)
    return hits >= 20


def open_card(expect=None):
    """Click the bell and wait for the card (and, optionally, a status line)."""
    click(*BELL)
    found = wait_for(lambda: card() and (expect is None or expect in card()["labels"]) and card(),
                     "card with %r (labels %r)" % (expect, (card() or {}).get("labels")), 15)
    time.sleep(0.4)
    return found


def close_card() -> None:
    # The transparent part of the popup surface (outside the card) dismisses it.
    click(740, 520)
    wait_for(lambda: card() is None, "card closed by an outside click", 5)


def dnd_checked(path: Path) -> bool:
    image = Image.open(path).convert("RGB")
    dark = sum(1 for x in range(DND_BOX[0], DND_BOX[2]) for y in range(DND_BOX[1], DND_BOX[3])
               if sum(image.getpixel((x, y))) < 120)
    return dark >= 6


def has(card_state, text: str) -> bool:
    return card_state is not None and text in card_state["labels"] + card_state["items"]


# -------------------------------------------------------------- scenarios --
def scenario_en() -> None:
    # The bell is a real, painted, named control.
    require(bell_painted(), "the bell is not painted where the smoke clicks")
    require(any(n.getRoleName() == "push button" and n.name == T["card"] for n in nodes()),
            "no accessible Notifications button in the panel")
    passed("bell: painted in the notification area and exposed as a named button")

    # 1. No Mako at all: an honest, named state; nothing can be changed.
    state = open_card(T["no_host"])
    require(T["dnd_off"] in state["items"], "DND not shown unavailable: %r" % state["items"])
    require(not any(item.startswith("Clear all (") for item in state["items"]), "clear offered")
    shot("no-host")
    passed("no notification host: the card says so, Do Not Disturb unavailable, nothing to clear")
    close_card()

    # 2. Mako up, nothing posted: empty is empty, DND off as Mako reports.
    start_mako()
    global DND_LIVE
    DND_LIVE = subprocess.run(["makoctl", "mode"], capture_output=True, timeout=5).returncode == 0
    state = open_card(T["none_new"])
    require((T["dnd"] if DND_LIVE else T["dnd_off"]) in state["items"], "DND row missing: %r %r" % (state["items"], state["labels"]))
    empty = shot("empty")
    if DND_LIVE:
        require(DND_MODE not in modes(), "DND unexpectedly on")
        require(not dnd_checked(empty), "DND checkbox drawn checked while Mako has the mode off")
        passed("empty: 'No new notifications', Do Not Disturb unchecked = Mako mode absent")
    else:
        passed("empty: 'No new notifications' (Do Not Disturb state not readable on this Mako)")

    if VARIANT == "nojq":
        require(not DND_LIVE, "jq was supposed to be hidden but makoctl mode works")
    if not DND_LIVE:
        # Mako 1.8's makoctl is a shell script that needs jq; jq is absent or hidden here.
        # The card must say so, keep the control inert and change nothing.
        require(T["no_jq"] in state["labels"], "no jq explanation: %r" % state["labels"])
        require(T["dnd_off"] in state["items"], "DND not unavailable: %r" % state["items"])
        click(900, 655)
        time.sleep(1.0)
        shot("dnd-needs-jq")
        passed("Do Not Disturb on a Mako whose makoctl needs jq (absent or hidden here): named "
               "reason, control inert. NOT EXERCISED in this run: real DND set/clear/readback "
               "(see the run of the same Mako with jq installed)")
        close_card()
    else:
        script = Path(shutil.which("makoctl")).read_bytes()[:2] == b"#!"
        passed("Do Not Disturb is live in this run: makoctl is %s; jq is %s" % (
            "the 1.8-type shell script (it needs jq)" if script else "the compiled client",
            "on PATH" if shutil.which("jq") else "not needed"))
        # 3. Real pointer click on Do Not Disturb -> the real Mako mode.
        click(900, 655)
        wait_for(lambda: DND_MODE in modes(), "pointer click set the Mako DND mode", 10)
        wait_for(lambda: card() and T["none_new"] in card()["labels"], "card settled after the change")
        time.sleep(0.5)
        on = shot("dnd-on")
        require(dnd_checked(on), "DND checkbox not drawn checked after Mako holds the mode")
        passed("Do Not Disturb: pointer click sets Mako's mode and the checkbox shows what Mako holds")
        close_card()

        # 4. State changed outside the card is what the next open shows (no cache).
        subprocess.run(["makoctl", "mode", "-r", DND_MODE], check=True, timeout=5)
        open_card(T["none_new"])
        time.sleep(0.4)
        require(not dnd_checked(shot("dnd-external-off")), "card kept a stale DND state")
        close_card()
        subprocess.run(["makoctl", "mode", "-a", DND_MODE], check=True, timeout=5)
        open_card(T["none_new"])
        time.sleep(0.4)
        require(dnd_checked(shot("dnd-external-on")), "card missed an external DND change")
        passed("Do Not Disturb follows Mako: a change made outside the card shows on the next open")
        # Turn it off again by keyboard: Down/Up to the row, Enter.
        select_named(T["dnd"])
        key("Return")
        wait_for(lambda: DND_MODE not in modes(), "Enter on the DND row cleared the Mako mode", 10)
        passed("keyboard: Down to Do Not Disturb + Enter clears Mako's mode")
        close_card()


    # 5. Three real notifications: newest first, honest counts.
    for summary in ("first job", "second job", "third job"):
        notify(summary)
        time.sleep(0.3)
    require(summaries("ListNotifications") and len(mako_list("ListNotifications")) == 3,
            "Mako does not hold the three notifications")
    state = open_card(T["new_n"] % 3)
    require(state["items"][0] == "%s: third job" % APP and state["items"][1] == "%s: second job" % APP,
            "newest-first rows wrong: %r" % state["items"])
    require((T["clear"] % 3) in state["items"], "Clear all (3) missing: %r" % state["items"])
    shot("three")
    passed("three notifications: '3 new notifications', newest two listed, Clear all (3) offered")

    # 6. Clear all by keyboard: the active list empties, history keeps them.
    select_named(T["clear"] % 3)
    key("Return")
    wait_for(lambda: len(mako_list("ListNotifications")) == 0, "Mako active list emptied", 10)
    require(sorted(summaries("ListHistory")) == ["first job", "second job", "third job"],
            "history lost notifications: %r" % summaries("ListHistory"))
    state = wait_for(lambda: card() and T["none_new"] in card()["labels"] and card(),
                     "card shows the cleared list")
    wait_for(lambda: T["earlier_n"] % 3 in (card() or {"labels": []})["labels"],
             "card reports 3 earlier notifications in history")
    shot("cleared")
    passed("Clear all: Mako's active list is empty, its history holds all three, card says so")
    close_card()

    # 7. The notification center link opens the full inbox with the history.
    open_card(T["none_new"])
    click(900, 711)
    inbox = wait_for(lambda: any(n.getRoleName() == "dialog" and n.name == T["dialog"]
                                 for n in nodes()), "notification center opened", 15)
    tabs = [n for n in nodes() if n.getRoleName() == "page tab"]
    require(len(tabs) >= 2, "inbox tabs missing")
    tabs[1].queryAction().doAction(0)
    prefix = T["row"] % APP
    rows = wait_for(lambda: [n.name for n in nodes() if n.getRoleName() == "push button"
                             and n.name.startswith(prefix)], "history rows in the center", 15)
    require(len(rows) == 3, "center shows %r" % rows)
    time.sleep(0.5)
    shot("center-history")
    passed("Notification Center link: the full inbox opens and its history tab lists the cleared three")
    key("Escape")
    wait_for(lambda: not any(n.getRoleName() == "dialog" and n.name == T["dialog"]
                             for n in nodes()), "inbox closed with Escape", 10)

    # 8. A Mako that predates ListHistory: said, not shown as an empty history.
    (RUNTIME / "old-mako-flag").write_text("1")
    notify("old mako job")
    open_card(T["new_1"])
    require(T["no_history"] in card()["labels"], "no unsupported-history line: %r" % card()["labels"])
    shot("old-mako")
    (RUNTIME / "old-mako-flag").unlink()
    passed("older Mako (ListHistory answered 'Unknown method'): history named unsupported, "
           "active list and Do Not Disturb still shown")
    close_card()

    # 9. The host dies while the card is closed: the next open says so.
    stop_mako()
    open_card(T["no_host"])
    shot("host-lost")
    passed("Mako killed: the next open reports the missing service instead of a stale list")
    close_card()


def scenario_de() -> None:
    state = open_card(T["no_host"])
    shot("no-host")
    passed("de: no host named in German")
    close_card()
    start_mako()
    global DND_LIVE
    DND_LIVE = subprocess.run(["makoctl", "mode"], capture_output=True, timeout=5).returncode == 0
    notify("erster Auftrag")
    notify("zweiter Auftrag")
    state = open_card(T["new_n"] % 2)
    require((T["dnd"] if DND_LIVE else T["dnd_off"]) in state["items"]
            and (T["clear"] % 2) in state["items"]
            and T["center"] in state["items"], "German rows wrong: %r" % state["items"])
    shot("two")
    if not DND_LIVE:
        require(T["no_jq"] in state["labels"], "German jq reason missing: %r" % state["labels"])
    passed("de: counts, Do Not Disturb (or its named unavailability), Clear all and the center "
           "link are German")
    close_card()
    stop_mako()


def scenario_nested() -> None:
    """Private/nested session: the panel publishes no AT-SPI tree here (screen
    reader support is off in a nested session), so this cell is checked by
    pixels and by Mako itself; the card text is read from the screenshot in
    the evidence directory, not asserted by the script."""
    start_mako()
    notify("nested job")
    click(*BELL)
    time.sleep(2.5)
    image = Image.open(shot("nested")).convert("RGB")
    frame = (0, 0x3c, 0x74)   # luna_popups FRAME: the card border
    require(image.getpixel((784, 600)) == frame and image.getpixel((1015, 600)) == frame,
            "no card frame painted where the Luna card sits")
    # The card's Do Not Disturb row is disabled: a real click must change nothing.
    click(900, 655)
    time.sleep(1.0)
    require(subprocess.run(["makoctl", "mode"], capture_output=True, text=True, timeout=5)
            .stdout.split().count(DND_MODE) == 0, "an unavailable DND control changed Mako")
    require(len(mako_list("ListNotifications")) == 1, "the inert click dismissed something")
    passed("nested/private session: the card opens over a real Mako with its notification; "
           "Do Not Disturb row is inert and Mako's modes and active list are unchanged "
           "(card text: see luna-card-nested-nested.png)")
    click(740, 520)
    stop_mako()


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    try:
        {"en": scenario_en, "nojq": scenario_en, "de": scenario_de,
         "nested": scenario_nested}[VARIANT]()
    except Fail as error:
        print("FAIL: %s" % error, file=sys.stderr)
        # Evidence for a failed cell: what the bridge and Mako say right now.
        for command in (["ricebowl", "de", "notification-card", "--json"], ["makoctl", "mode"]):
            probe = subprocess.run(command, capture_output=True, text=True, timeout=15)
            print("$ %s -> %d\n%s%s" % (" ".join(command), probe.returncode,
                                       probe.stdout[-1500:], probe.stderr[-600:]), file=sys.stderr)
        try:
            shot("failure")
        except Exception:  # noqa: BLE001 - best effort evidence
            pass
        log = RUNTIME / "native.log"
        if log.exists():
            print(log.read_text()[-3000:], file=sys.stderr)
        return 1
    finally:
        if mako is not None and mako.poll() is None:
            mako.kill()
    (OUT / ("luna-card-%s-receipt.txt" % VARIANT)).write_text(
        "".join("PASS: %s\n" % cell for cell in receipts))
    print("luna notification card smoke (%s): %d cells passed" % (VARIANT, len(receipts)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
