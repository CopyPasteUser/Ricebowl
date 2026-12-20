"""Explicit, bounded RiceSpice settings actions for the opt-in Wayland shell.

The GTK frontend is on demand. This module has no GTK dependency and never
starts a service, a privileged helper or a user-selected executable.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from datetime import datetime, timedelta
from typing import Any

from ricebowl import authorization


class SettingsError(ValueError):
    """A setting is unavailable, denied, stale, or cannot be verified."""


class SettingsDenied(SettingsError):
    """The OS (polkit/NetworkManager) refused authorization; no write happened.

    Raised only from the first mutating call of an action. Read-back or
    follow-up steps that hit the same refusal are re-wrapped as indeterminate
    by their callers, because an earlier write may already have been applied.
    """

    def __init__(self, message: str = authorization.DENIED_MESSAGE):
        super().__init__(message)


EXTERNAL_PAGES = {
    "connections": (("nm-connection-editor",),),
    "displays": (("wdisplays",),),
    "input": (("gnome-control-center", "mouse"),),
    "accessibility": (("gnome-control-center", "universal-access"),),
    "timezone": (("gnome-control-center", "datetime"),),
    # The existing Wayland Rice Creator owns editable wallpaper/recipe assets.
    "luna_creator": (("ricebowl", "creator"),),
}

_TIMEZONE = re.compile(r"[A-Za-z0-9_+.-]+(?:/[A-Za-z0-9_+.-]+){0,4}\Z")
_CONNECTION_UUID = re.compile(r"[0-9a-fA-F]{8}-(?:[0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12}\Z")
_PROFILE_TYPES = frozenset(("802-3-ethernet", "ethernet", "802-11-wireless", "wifi",
                           "vpn", "wireguard"))


def _timedatectl(*args: str) -> str:
    """Bounded, locale-independent systemd-timedated query or policy action."""
    binary = shutil.which("timedatectl")
    if binary is None:
        raise SettingsError("timedatectl is not installed")
    try:
        result = subprocess.run([binary, *args], stdin=subprocess.DEVNULL,
                                capture_output=True, timeout=8, check=False,
                                env={**os.environ, "LC_ALL": "C"})
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise SettingsError("System time service is unavailable or timed out") from exc
    if result.returncode and authorization.is_authorization_denial(result.stderr):
        raise SettingsDenied()
    if result.returncode or len(result.stdout) > 96 * 1024:
        raise SettingsError("System time service denied the request or returned invalid data")
    try:
        return result.stdout.decode("ascii").strip()
    except UnicodeDecodeError as exc:
        raise SettingsError("System time service returned invalid data") from exc


def _timezone_name(name: str) -> bool:
    return (type(name) is str and len(name) <= 80 and _TIMEZONE.fullmatch(name)
            is not None and not any(part in (".", "..") for part in name.split("/")))


def timezone_snapshot() -> dict[str, Any]:
    """Read the actual system timezone and allowlisted timezones on demand."""
    current = _timedatectl("show", "-p", "Timezone", "--value")
    rows = _timedatectl("list-timezones", "--no-pager").splitlines()
    if (not _timezone_name(current) or not 1 <= len(rows) <= 1000
            or any(not _timezone_name(item) for item in rows)
            or len(rows) != len(set(rows)) or current not in rows):
        raise SettingsError("System timezone inventory is invalid or incomplete")
    return {"current": current, "zones": tuple(sorted(rows))}


def ntp_snapshot() -> dict[str, bool]:
    """Read timedated's actual automatic time capability and state."""
    pairs = _timedatectl("show", "-p", "CanNTP", "-p", "NTP")
    rows = pairs.splitlines()
    if len(rows) != 2 or any("=" not in line for line in rows):
        raise SettingsError("timedated returned an invalid NTP state")
    values = dict(line.split("=", 1) for line in rows)
    if set(values) != {"CanNTP", "NTP"} or any(
            value not in ("yes", "no") for value in values.values()):
        raise SettingsError("timedated returned an invalid NTP state")
    return {"available": values["CanNTP"] == "yes", "enabled": values["NTP"] == "yes"}


def set_ntp(enabled: bool, *, expected: bool) -> dict[str, bool]:
    """Explicit polkit-gated system-wide time-sync action and verified readback."""
    if type(enabled) is not bool or type(expected) is not bool:
        raise SettingsError("Invalid automatic time selection")
    before = ntp_snapshot()
    if not before["available"]:
        raise SettingsError("This system does not offer automatic time synchronization")
    if before["enabled"] != expected:
        raise SettingsError("Automatic time state changed; refresh before applying")
    if enabled == expected:
        return before
    try:
        _timedatectl("set-ntp", "true" if enabled else "false")
    except SettingsDenied:
        raise
    except SettingsError as exc:
        # A system-bus timeout can occur after timedated applied the write.
        # Never silently replay a potentially successful global mutation.
        raise SettingsError(
            "Automatic time may have changed; outcome unknown; refresh before retrying") from exc
    try:
        after = ntp_snapshot()
    except SettingsError as exc:
        raise SettingsError(
            "Automatic time may have changed; verification unavailable; refresh") from exc
    if not after["available"] or after["enabled"] != enabled:
        raise SettingsError("Automatic time may have changed; verification failed")
    return after


_CLOCK_FORMAT = "%Y-%m-%d %H:%M:%S"


def set_system_clock(value: str, *, expected_ntp: bool = False) -> str:
    """Explicit, polkit-gated local system-clock change, never an automatic adjustment."""
    if type(value) is not str or type(expected_ntp) is not bool or expected_ntp:
        raise SettingsError("Select a full local date/time with NTP disabled")
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}", value):
        raise SettingsError("Use YYYY-MM-DD HH:MM:SS local time")
    try:
        target = datetime.strptime(value, _CLOCK_FORMAT)
    except ValueError as exc:
        raise SettingsError("Choose a valid local calendar date and time") from exc
    if not 1970 <= target.year <= 2099:
        raise SettingsError("System clock year is outside the supported range")
    current = ntp_snapshot()
    if current["enabled"]:
        raise SettingsError("Automatic time is enabled; disable it and refresh first")
    try:
        _timedatectl("set-time", value)
    except SettingsDenied:
        raise
    except SettingsError as exc:
        raise SettingsError(
            "System time may have changed; outcome unknown; refresh before retrying") from exc
    # Verify that manual time remains under manual control after the write.
    # Another service can re-enable NTP during the timedated round trip;
    # wall-clock agreement alone must not certify an unstable manual setting.
    try:
        after_ntp = ntp_snapshot()
    except SettingsError as exc:
        raise SettingsError(
            "System time may have changed; NTP verification unavailable; refresh") from exc
    if after_ntp["enabled"]:
        raise SettingsError(
            "System time may have changed; automatic time was re-enabled; refresh")
    # Compare within a bounded command/verification interval, not exact seconds.
    if abs(datetime.now() - target) > timedelta(seconds=15):
        raise SettingsError("System time may have changed; verification failed")
    return value


def set_timezone(name: str, *, expected: str) -> str:
    """Polkit-gated system timezone change with stale review and readback."""
    if not _timezone_name(name) or not _timezone_name(expected):
        raise SettingsError("Choose a supported timezone")
    before = timezone_snapshot()
    if before["current"] != expected:
        raise SettingsError("System timezone changed; refresh before applying")
    if name not in before["zones"]:
        raise SettingsError("Choose a timezone from the current system list")
    if name == expected:
        return name
    try:
        _timedatectl("set-timezone", name)
    except SettingsDenied:
        raise
    except SettingsError as exc:
        raise SettingsError(
            "Timezone may have changed; outcome unknown; refresh before retrying") from exc
    try:
        actual = _timedatectl("show", "-p", "Timezone", "--value")
    except SettingsError as exc:
        raise SettingsError(
            "Timezone may have changed; verification unavailable; refresh") from exc
    if actual != name:
        raise SettingsError("Timezone may have changed; verification failed")
    return name


def external_tool(page: str) -> tuple[str, ...] | None:
    """Return a fixed available tool, never a recipe-defined command."""
    if page not in EXTERNAL_PAGES:
        raise SettingsError("Unsupported settings page")
    for candidate in EXTERNAL_PAGES[page]:
        if shutil.which(candidate[0]):
            return candidate
    return None


def open_external(page: str) -> None:
    candidate = external_tool(page)
    if candidate is None:
        raise SettingsError("No supported settings application is installed")
    try:
        subprocess.Popen(list(candidate), stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         close_fds=True)
    except OSError as exc:
        raise SettingsError("Could not start the installed settings application") from exc


def _nmcli(*args: str) -> str:
    binary = shutil.which("nmcli")
    if not binary:
        raise SettingsError("NetworkManager nmcli is not installed")
    try:
        response = subprocess.run([binary, "--wait", "3", *args],
                                  stdin=subprocess.DEVNULL, capture_output=True,
                                  timeout=5, check=False, env={**os.environ, "LC_ALL": "C"})
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise SettingsError("NetworkManager is unavailable or timed out") from exc
    if response.returncode and authorization.is_authorization_denial(response.stderr):
        raise SettingsDenied()
    if response.returncode or len(response.stdout) > 4096:
        raise SettingsError("NetworkManager denied the request or returned invalid data")
    try:
        return response.stdout.decode("ascii").strip()
    except UnicodeDecodeError as exc:
        raise SettingsError("NetworkManager returned invalid radio state") from exc


def _nmcli_profile(*args: str, mutate: bool = False) -> str:
    """UTF-8 profile inventory/operations; no --show-secrets, shell, or credentials."""
    binary = shutil.which("nmcli")
    if not binary:
        raise SettingsError("NetworkManager nmcli is not installed")
    try:
        reply = subprocess.run([binary, "--wait", "15" if mutate else "3", *args],
                               stdin=subprocess.DEVNULL, capture_output=True,
                               timeout=19 if mutate else 6, check=False,
                               env={**os.environ, "LC_ALL": "C"})
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise SettingsError("NetworkManager profile request timed out or unavailable; "
                            "refresh before retrying") from exc
    if reply.returncode and authorization.is_authorization_denial(reply.stderr):
        raise SettingsDenied()
    if reply.returncode or len(reply.stdout) > 32 * 1024:
        raise SettingsError("NetworkManager rejected the profile request; "
                            "the connection may have changed, refresh before retrying")
    try:
        return reply.stdout.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise SettingsError("NetworkManager returned invalid profile data") from exc


def _terse_fields(line: str) -> list[str]:
    """Decode NetworkManager's -t -e yes escaped colon/backslash format."""
    fields = []
    part = []
    escaped = False
    for char in line:
        if escaped:
            if char not in (":", "\\"):
                raise SettingsError("Malformed NetworkManager escaped profile")
            part.append(char)
            escaped = False
        elif char == "\\":
            escaped = True
        elif char == ":":
            fields.append("".join(part))
            part = []
        else:
            part.append(char)
    if escaped:
        raise SettingsError("Malformed NetworkManager escaped profile")
    fields.append("".join(part))
    return fields


def connection_profiles() -> list[dict[str, Any]]:
    """Read saved wired/Wi-Fi/VPN profiles without ever fetching credentials."""
    rows = _nmcli_profile("-t", "-e", "yes", "-f", "UUID,TYPE,NAME,DEVICE", "con", "show")
    active = _nmcli_profile("-t", "-e", "yes", "-f", "UUID", "con", "show", "--active")
    uuids = set()
    for item in active.splitlines():
        uuid = item.strip()
        if not _CONNECTION_UUID.fullmatch(uuid) or uuid in uuids:
            raise SettingsError("Invalid NetworkManager active profile identity")
        uuids.add(uuid)
    if len(uuids) > 128 or len(rows.splitlines()) > 128:
        raise SettingsError("Too many NetworkManager profiles")
    results = []
    found = set()
    for line in rows.splitlines():
        parts = _terse_fields(line)
        if len(parts) != 4:
            raise SettingsError("Malformed NetworkManager profile inventory")
        uuid, kind, name, device = parts
        if not _CONNECTION_UUID.fullmatch(uuid) or uuid in found:
            raise SettingsError("Invalid or duplicate NetworkManager profile")
        found.add(uuid)
        if kind not in _PROFILE_TYPES:
            continue
        if len(name) > 160 or len(device) > 80:
            raise SettingsError("Invalid NetworkManager profile label")
        label = "".join(ch for ch in name if ch.isprintable())[:120] or "Unnamed profile"
        results.append({"uuid": uuid, "kind": kind, "name": label,
                        "device": device if device != "--" else "",
                        "active": uuid in uuids})
    return results


def set_connection_profile(uuid: str, enabled: bool, *, expected: bool) -> dict[str, Any]:
    """Activate/deactivate a previously saved profile with stale-state readback."""
    if (type(uuid) is not str or not _CONNECTION_UUID.fullmatch(uuid)
            or type(enabled) is not bool or type(expected) is not bool):
        raise SettingsError("Select a saved network profile")
    before = next((item for item in connection_profiles() if item["uuid"] == uuid), None)
    if before is None or before["active"] != expected:
        raise SettingsError("Network profile changed; refresh before applying")
    if enabled == expected:
        return before
    try:
        _nmcli_profile("con", "up" if enabled else "down", "uuid", uuid, mutate=True)
    except SettingsDenied:
        raise
    except SettingsError as exc:
        raise SettingsError("Network profile may have changed; refresh the current state") from exc
    try:
        # A successful nmcli exit is not proof that NetworkManager applied the
        # request. The provider can disappear after the mutation but before
        # the independent inventory read. Do not classify that as a safe retry.
        inventory = connection_profiles()
    except SettingsError as exc:
        raise SettingsError(
            "Network profile may have changed; provider readback unavailable; "
            "refresh before retrying") from exc
    after = next((item for item in inventory if item["uuid"] == uuid), None)
    if after is None or after["active"] != enabled:
        raise SettingsError(
            "Network profile may have changed; provider verification failed; refresh")
    # UUID reuse or a replaced profile must not certify a different saved
    # connection even when the replacement has the same NetworkManager type.
    # The activation device can legitimately change; the saved profile label
    # must not change during the reviewed operation.
    if after["kind"] != before["kind"] or after["name"] != before["name"]:
        raise SettingsError(
            "Network profile identity changed during verification; refresh")
    return after


def wifi_state() -> bool:
    state = _nmcli("radio", "wifi")
    if state not in ("enabled", "disabled"):
        raise SettingsError("Wi-Fi radio state is unavailable")
    return state == "enabled"


def set_wifi(enabled: bool, *, expected: bool) -> bool:
    """Optimistic concurrency guard prevents stale one-click radio changes."""
    if type(enabled) is not bool or type(expected) is not bool:
        raise SettingsError("Wi-Fi selection must be explicit")
    if wifi_state() != expected:
        raise SettingsError("Wi-Fi state changed; refresh before applying")
    if enabled == expected:
        return enabled
    try:
        _nmcli("radio", "wifi", "on" if enabled else "off")
    except SettingsDenied:
        raise
    except SettingsError as exc:
        # A CLI timeout/error does not prove NetworkManager rejected a write.
        # Do not report a definitive failure or automatically replay it.
        raise SettingsError(
            "Wi-Fi radio may have changed; outcome unknown; refresh before retrying") from exc
    try:
        actual = wifi_state()
    except SettingsError as exc:
        # The first write completed; a provider failure during readback is
        # indeterminate. Do not present it as a safe-to-retry failed toggle.
        raise SettingsError(
            "Wi-Fi may have changed; verification unavailable; refresh before retrying") from exc
    if actual != enabled:
        raise SettingsError("Wi-Fi may have changed; verification failed")
    return enabled


def _verify_visible_wifi_security(ssid: str, security: str) -> None:
    """Re-read raw BSS security before joining an SSID.

    The shared tray intentionally groups access points by SSID. That is fine
    for display, but loses an important distinction: an open and a WPA BSS
    can advertise the same SSID. Never send a passphrase or initiate a join
    while NetworkManager reports conflicting security for that name.
    """
    raw = _nmcli_profile("-t", "-e", "yes", "-f", "SSID,SECURITY",
                         "device", "wifi", "list", "--rescan", "no")
    rows = raw.splitlines()
    if len(rows) > 256:
        raise SettingsError("Wi-Fi security scan returned too many access points")
    variants: set[str] = set()
    for line in rows:
        fields = _terse_fields(line)
        if len(fields) != 2:
            raise SettingsError("Malformed NetworkManager Wi-Fi security scan")
        name, advertised = fields
        if name == ssid:
            variants.add(advertised.strip())
    # Multiple APs with the SAME security are normal roaming. A changed or
    # conflicting security mode needs NetworkManager's full BSSID editor.
    if variants != {security.strip()}:
        raise SettingsError(
            "Wi-Fi security changed or conflicting access points share this name; "
            "refresh or use the NetworkManager connection editor")


def wifi_snapshot(*, rescan: bool = False,
                  verify_security: str | None = None) -> dict[str, Any]:
    """Read Wi-Fi inventory; optionally verify all BSS security before a join."""
    from ricebowl import hardware_status

    if (type(rescan) is not bool
            or (verify_security is not None
                and (type(verify_security) is not str or not verify_security))):
        raise SettingsError("Wi-Fi scan selection must be explicit")
    enabled = wifi_state()
    networks = ()
    if enabled:
        try:
            networks = hardware_status.read_wifi_networks(rescan=rescan, fail_on_error=True)
        except (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired) as exc:
            # A disconnected/crashed NetworkManager provider is not a user
            # input error or an empty scan result. Do not claim "no networks".
            raise SettingsError(
                "Wi-Fi scan unavailable; reconnect NetworkManager and refresh") from exc
    visible = [
        {"ssid": item.ssid, "signal": item.signal, "security": item.security,
         "connected": item.connected} for item in networks]
    if verify_security is not None:
        # Verify only on explicit connection, not for normal list rendering.
        selected = [entry for entry in visible
                    if entry["ssid"] == verify_security and not entry["connected"]]
        if not enabled or len(selected) != 1:
            raise SettingsError("Wi-Fi network changed; scan again before connecting")
        _verify_visible_wifi_security(verify_security, selected[0]["security"])
    return {"enabled": enabled, "networks": visible}


def _visible_wifi(ssid: str) -> dict[str, Any]:
    if type(ssid) is not str or not ssid or "\x00" in ssid:
        raise SettingsError("Select a visible Wi-Fi network")
    try:
        if len(ssid.encode("utf-8")) > 32:
            raise SettingsError("Wi-Fi network name is invalid")
    except UnicodeEncodeError as exc:
        raise SettingsError("Wi-Fi network name is invalid") from exc
    snapshot = wifi_snapshot(verify_security=ssid)
    selected = next((entry for entry in snapshot["networks"]
                     if entry["ssid"] == ssid and not entry["connected"]), None)
    if not snapshot["enabled"] or selected is None:
        raise SettingsError("Wi-Fi network changed; scan again before connecting")
    return selected


def connect_visible_wifi(ssid: str) -> bool:
    """Join only a currently visible SSID; saved credentials stay with NetworkManager."""
    from ricebowl import hardware_status

    _visible_wifi(ssid)
    try:
        verified = hardware_status.connect_wifi(ssid)
    except authorization.AuthorizationDenied as exc:
        raise SettingsDenied() from exc
    except (OSError, RuntimeError, ValueError) as exc:
        raise SettingsError("Wi-Fi connection failed; saved credentials may be missing") from exc
    if not verified:
        raise SettingsError("Wi-Fi may have changed; connection could not be verified")
    return True


def connect_secure_visible_wifi(ssid: str, password: str) -> bool:
    """Send a transient WPA-Personal passphrase through the existing stdin adapter."""
    from ricebowl import hardware_status

    if type(password) is not str:
        raise SettingsError("WPA passphrase must be 8–63 UTF-8 bytes without line breaks")
    try:
        size = len(password.encode("utf-8"))
    except UnicodeEncodeError as exc:
        raise SettingsError("WPA passphrase contains invalid Unicode") from exc
    if not 8 <= size <= 63 or any(char in password for char in ("\r", "\n", "\x00")):
        raise SettingsError("WPA passphrase must be 8–63 UTF-8 bytes without line breaks")
    network = _visible_wifi(ssid)
    security = network["security"].upper()
    if "WPA" not in security or "802.1X" in security or "EAP" in security:
        raise SettingsError("This network requires an external authentication editor")
    try:
        verified = hardware_status.connect_wifi_secured(ssid, password)
    except authorization.AuthorizationDenied as exc:
        raise SettingsDenied() from exc
    except (OSError, RuntimeError, ValueError) as exc:
        raise SettingsError("Wi-Fi authentication failed; check password or network settings") from exc
    if not verified:
        raise SettingsError("Wi-Fi may have changed; connection could not be verified")
    return True


def bluetooth_snapshot() -> dict[str, Any]:
    from ricebowl import bluetooth_dbus

    try:
        powered, path, devices = bluetooth_dbus.snapshot()
    except Exception as exc:
        # A soft rfkill block removes the adapter object; show it as Off so
        # the switch can unblock it (riceplate's tray does the same).
        if bluetooth_soft_blocked():
            return {"powered": False, "adapter": BLOCKED_ADAPTER, "devices": []}
        raise SettingsError("BlueZ Bluetooth service is unavailable") from exc
    try:
        levels = bluetooth_dbus.battery_levels()
    except Exception:  # noqa: BLE001 - battery level is optional; never fail the list for it
        levels = {}
    return {"powered": powered, "adapter": path,
            "devices": [{"address": address, "label": name[:80],
                         "paired": paired, "connected": connected,
                         "battery": levels.get(address)}
                        for address, name, paired, connected in devices]}


BLOCKED_ADAPTER = "/org/bluez/rfkill"
RFKILL_ROOT = "/sys/class/rfkill"


def bluetooth_soft_blocked(root: str = RFKILL_ROOT) -> bool:
    """True when a Bluetooth radio is soft-blocked and none is hard-blocked."""
    soft = False
    try:
        names = os.listdir(root)
    except OSError:
        return False
    for name in names:
        try:
            with open(os.path.join(root, name, "type"), encoding="ascii") as handle:
                if handle.read().strip() != "bluetooth":
                    continue
            with open(os.path.join(root, name, "hard"), encoding="ascii") as handle:
                if handle.read().strip() == "1":
                    return False
            with open(os.path.join(root, name, "soft"), encoding="ascii") as handle:
                soft = soft or handle.read().strip() == "1"
        except OSError:
            continue
    return soft


def _unblock_bluetooth() -> dict[str, Any]:
    """Lift the soft rfkill block and wait for BlueZ to publish the adapter."""
    import time

    try:
        subprocess.run(["rfkill", "unblock", "bluetooth"], check=True, timeout=5,
                       stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                       stderr=subprocess.PIPE)
    except FileNotFoundError as exc:
        raise SettingsError("rfkill is not installed; Bluetooth was not turned on") from exc
    except (subprocess.SubprocessError, OSError) as exc:
        raise SettingsError("Bluetooth radio could not be unblocked") from exc
    for _ in range(40):
        time.sleep(0.15)
        snapshot = bluetooth_snapshot()
        if snapshot["adapter"] != BLOCKED_ADAPTER:
            return snapshot
    raise SettingsError("Bluetooth adapter did not appear after unblocking")


def set_bluetooth_power(enabled: bool, *, expected: bool,
                        expected_adapter: str | None = None) -> dict[str, Any]:
    if (type(enabled) is not bool or type(expected) is not bool
            or (expected_adapter is not None and type(expected_adapter) is not str)):
        raise SettingsError("Bluetooth selection must be explicit")
    before = bluetooth_snapshot()
    if expected_adapter is not None and before["adapter"] != expected_adapter:
        raise SettingsError("Bluetooth adapter changed; refresh before applying")
    if before["powered"] != expected:
        raise SettingsError("Bluetooth adapter changed; refresh before applying")
    if enabled and before["adapter"] == BLOCKED_ADAPTER:
        before = _unblock_bluetooth()
        expected = before["powered"]
        if before["powered"]:
            return before
    if enabled != expected:
        from ricebowl import bluetooth_dbus

        try:
            bluetooth_dbus.set_power(before["adapter"], enabled)
        except Exception as exc:
            if authorization.is_authorization_denial(str(exc)):
                raise SettingsDenied() from exc
            if enabled and "rfkill" in str(exc).casefold():
                raise SettingsError(
                    "Bluetooth radio is blocked by rfkill; unblock it in system "
                    "settings; Bluetooth was not turned on") from exc
            # D-Bus can lose its reply after BlueZ has applied the new state.
            # Never present a transport failure as proof of a failed write.
            raise SettingsError(
                "Bluetooth power may have changed; outcome unknown; refresh") from exc
    try:
        after = bluetooth_snapshot()
    except SettingsError as exc:
        if enabled != expected:
            raise SettingsError(
                "Bluetooth power may have changed; verification unavailable; refresh") from exc
        raise
    if after["adapter"] != before["adapter"]:
        raise SettingsError("Bluetooth adapter changed; refresh before applying")
    if after["powered"] != enabled:
        raise SettingsError("Bluetooth power state could not be verified")
    return after


def set_bluetooth_connection(address: str, connected: bool, *, expected: bool,
                             expected_adapter: str | None = None) -> dict[str, Any]:
    if (type(connected) is not bool or type(expected) is not bool
            or (expected_adapter is not None and type(expected_adapter) is not str)):
        raise SettingsError("Bluetooth connection selection must be explicit")
    before = bluetooth_snapshot()
    if expected_adapter is not None and before["adapter"] != expected_adapter:
        raise SettingsError("Bluetooth adapter changed; refresh before applying")
    device = next((device for device in before["devices"] if device["address"] == address), None)
    if device is None or device["connected"] != expected:
        raise SettingsError("Bluetooth device changed; refresh before applying")
    if connected and not device["paired"]:
        raise SettingsError("Pair the device in a Bluetooth manager first")
    if connected != expected:
        from ricebowl import bluetooth_dbus

        try:
            bluetooth_dbus.set_connection(
                address, connected, expected_adapter=before["adapter"])
        except Exception as exc:
            if authorization.is_authorization_denial(str(exc)):
                raise SettingsDenied() from exc
            # A device operation may have succeeded before the bus reply was
            # lost. Require explicit refresh instead of encouraging a retry.
            raise SettingsError(
                "Bluetooth connection may have changed; outcome unknown; refresh") from exc
    try:
        after = bluetooth_snapshot()
    except SettingsError as exc:
        if connected != expected:
            raise SettingsError(
                "Bluetooth connection may have changed; verification unavailable; refresh") from exc
        raise
    if after["adapter"] != before["adapter"]:
        raise SettingsError("Bluetooth adapter changed; refresh before applying")
    actual = next((item for item in after["devices"] if item["address"] == address), None)
    if actual is None or actual["connected"] != connected:
        raise SettingsError("Bluetooth connection change could not be verified")
    return after


_BT_ADDR = re.compile(r"^[0-9A-Fa-f]{2}(:[0-9A-Fa-f]{2}){5}\Z")


def scan_bluetooth(seconds: int = 6) -> dict[str, Any]:
    """Run a bounded BlueZ discovery scan via bluetoothctl and return updated devices."""
    seconds = max(2, min(15, int(seconds)))
    binary = shutil.which("bluetoothctl")
    if not binary:
        raise SettingsError("bluetoothctl is not installed")
    before = bluetooth_snapshot()
    if not before["powered"]:
        raise SettingsError("Turn Bluetooth on before scanning for devices")
    try:
        subprocess.run((binary, "--timeout", str(seconds), "scan", "on"),
                       stdin=subprocess.DEVNULL, capture_output=True,
                       timeout=seconds + 6, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise SettingsError("Bluetooth scan timed out or failed") from exc
    return bluetooth_snapshot()


def pair_bluetooth(address: str) -> dict[str, Any]:
    """Pair, trust and connect a discovered Bluetooth device via bluetoothctl."""
    if type(address) is not str or not _BT_ADDR.fullmatch(address):
        raise SettingsError("Invalid Bluetooth device address")
    binary = shutil.which("bluetoothctl")
    if not binary:
        raise SettingsError("bluetoothctl is not installed")
    for verb in ("pair", "trust", "connect"):
        try:
            proc = subprocess.run((binary, verb, address),
                                  stdin=subprocess.DEVNULL, capture_output=True,
                                  text=True, timeout=20, check=False)
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise SettingsError(f"Bluetooth {verb} timed out") from exc
        if proc.returncode != 0 and verb == "pair":
            detail = (proc.stderr or proc.stdout or "").strip()
            if authorization.is_authorization_denial(detail):
                raise SettingsDenied()
            raise SettingsError("Bluetooth pairing failed; make sure the device is in pairing mode")
    return bluetooth_snapshot()


def remove_bluetooth(address: str) -> dict[str, Any]:
    """Remove (unpair) a known Bluetooth device via bluetoothctl."""
    if type(address) is not str or not _BT_ADDR.fullmatch(address):
        raise SettingsError("Invalid Bluetooth device address")
    binary = shutil.which("bluetoothctl")
    if not binary:
        raise SettingsError("bluetoothctl is not installed")
    try:
        proc = subprocess.run((binary, "remove", address),
                              stdin=subprocess.DEVNULL, capture_output=True,
                              text=True, timeout=12, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise SettingsError("Removing Bluetooth device timed out") from exc
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or "").strip()
        if authorization.is_authorization_denial(detail):
            raise SettingsDenied()
        raise SettingsError("Could not remove Bluetooth device")
    return bluetooth_snapshot()


_LOGIND_ACTIONS = {
    "suspend": ("CanSuspend", "Suspend"),
    "poweroff": ("CanPowerOff", "PowerOff"),
    "reboot": ("CanReboot", "Reboot"),
    "hibernate": ("CanHibernate", "Hibernate"),
}
#: logind ``Can*`` answers -> Turn Off dialog state. ``challenge`` means polkit
#: will ask (the session's supervised agent shows the prompt); ``no``/``na``
#: disable the button with a reason.
LOGIND_STATES = {"yes": "enabled", "challenge": "needs-auth", "no": "disabled", "na": "disabled"}
_LOGIND_REASONS = {"no": "not-permitted", "na": "not-supported"}
_BUSCTL_STRING = re.compile(r's "([a-z-]{1,16})"')
_QUERY_TIMEOUT = 5
# A "challenge" waits for the user at the polkit prompt: bounded, not forever.
_ACTION_TIMEOUT = 90
_TIMEOUT_MESSAGE = "The power service did not answer in time; nothing was confirmed"


class PowerTimeout(SettingsError):
    """logind (or its polkit prompt) did not answer in time; nothing confirmed."""


class AppsOpen(SettingsError):
    """Applications were asked to close but some are still running (maybe unsaved work)."""

    def __init__(self, names: list[str]):
        self.names = names
        from .app_close import AppsStillOpen
        super().__init__(str(AppsStillOpen(names)))


class AppsCancelled(SettingsError):
    """The owner pressed Cancel in the "Waiting for" dialog: nothing was changed."""


def _close_open_apps(force: bool, closer: Any) -> None:
    """Ask GUI windows to close like their X button (RicePlate's close-windows
    verb) before the session ends. SIGTERM is sent only after the owner chose
    End Now in the waiting dialog; Cancel aborts the whole request."""
    from .app_close import CloseCancelled
    if closer is None:
        from .app_close import close_apps as closer
    try:
        left = closer()
    except CloseCancelled as exc:
        raise AppsCancelled(str(exc)) from exc
    if left and not force:
        raise AppsOpen(left)


def _nested(nested: bool) -> bool:
    return nested or os.environ.get("RICEBOWL_DE_NESTED") == "1"


def _logind_call(busctl: str, method: str, *args: str, timeout: int) -> str:
    """One fixed-argv logind Manager call over the system bus (``busctl``).

    ``DBUS_SYSTEM_BUS_ADDRESS`` is honoured, which is how the LX3 smoke points
    this at a private bus with a fake ``org.freedesktop.login1`` fixture.
    """
    argv = [busctl, "--system", f"--timeout={timeout}", "call", "org.freedesktop.login1",
            "/org/freedesktop/login1", "org.freedesktop.login1.Manager", method, *args]
    try:
        result = subprocess.run(argv, stdin=subprocess.DEVNULL, capture_output=True,
                                timeout=timeout + 2, check=False)
    except subprocess.TimeoutExpired as exc:
        raise PowerTimeout(_TIMEOUT_MESSAGE) from exc
    except OSError as exc:
        raise SettingsError("Power service could not complete the request") from exc
    if result.returncode:
        if authorization.is_authorization_denial(result.stderr):
            raise SettingsDenied()
        stderr = result.stderr if isinstance(result.stderr, (bytes, bytearray)) else b""
        if b"timed out" in bytes(stderr[:4096]).lower():
            raise PowerTimeout(_TIMEOUT_MESSAGE)
        raise SettingsError(f"logind refused {method}; nothing was changed")
    out = result.stdout
    return bytes(out).decode("utf-8", "replace") if isinstance(out, (bytes, bytearray)) else ""


def _can(busctl: str, action: str) -> str:
    method = _LOGIND_ACTIONS[action][0]
    match = _BUSCTL_STRING.fullmatch(_logind_call(busctl, method, timeout=_QUERY_TIMEOUT).strip())
    if not match:
        raise SettingsError(f"logind returned an unreadable {method} answer")
    return match.group(1)


def power_query(*, nested: bool = False) -> dict[str, Any]:
    """Read-only Turn Off dialog state: only logind ``Can*`` methods are called.

    Each action is ``enabled``, ``needs-auth`` or ``disabled`` with a reason
    code (``nested``, ``not-permitted``, ``not-supported``, ``timeout``,
    ``unavailable``). A nested preview disables all without touching D-Bus.
    """
    actions: dict[str, dict[str, Any]] = {}
    if _nested(nested):
        for action in _LOGIND_ACTIONS:
            actions[action] = {"state": "disabled", "logind": None, "reason": "nested"}
        return {"nested": True, "actions": actions}
    busctl = shutil.which("busctl")
    for action in _LOGIND_ACTIONS:
        answer = None
        reason = "unavailable"
        if busctl:
            try:
                answer = _can(busctl, action)
            except PowerTimeout:
                reason = "timeout"
            except SettingsError:
                pass
        state = LOGIND_STATES.get(answer or "", "disabled")
        if state != "disabled":
            reason = None
        elif answer in _LOGIND_REASONS:
            reason = _LOGIND_REASONS[answer]
        actions[action] = {"state": state, "logind": answer, "reason": reason}
    return {"nested": False, "actions": actions}


def power_action(action: str, *, nested: bool = False, force: bool = False,
                 close_apps: Any = None) -> None:
    """Lock, or ask logind to suspend / power off / reboot / hibernate.

    Callers reach this only after an explicit confirmation (the Turn Off
    dialog button or the Settings power page). Suspend and hibernate first
    lock the screen with the shared swaylock argv: swaylock -f returns only
    after the compositor has accepted the lock surface and the locker has
    forked, so a failed lock never reaches logind. ``Can*`` is re-checked
    right before the call; hibernate needs ``CanHibernate=yes``. Nested
    previews never reach logind.
    """
    if action != "lock" and action not in _LOGIND_ACTIONS:
        raise SettingsError("Unsupported power action")
    if action != "lock" and _nested(nested):
        raise SettingsError("Power actions are disabled in isolated nested previews")
    locks = action in ("lock", "suspend", "hibernate")
    locker = shutil.which("swaylock") if locks else None
    if locks and not locker:
        raise SettingsError("swaylock is not installed; screen cannot be secured")
    busctl = shutil.which("busctl") if action != "lock" else None
    if action != "lock" and not busctl:
        raise SettingsError("busctl is not installed; logind is unreachable")
    if busctl:
        answer = _can(busctl, action)
        if answer not in (("yes",) if action == "hibernate" else ("yes", "challenge")):
            raise SettingsError(f"logind does not allow {action} here ({answer}); "
                                "nothing was changed")
    if locker:
        from .lock import swaylock_argv
        try:
            # No pipes: the daemonized (-f) swaylock inherits them and would
            # keep run() waiting for EOF until the timeout, after a good lock.
            locked = subprocess.run(
                swaylock_argv(locker), stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                timeout=8, check=False)
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise SettingsError("Screen lock failed; nothing was requested") from exc
        if locked.returncode:
            raise SettingsError("Screen lock failed; suspend was not requested")
    if action in ("poweroff", "reboot"):
        _close_open_apps(force, close_apps)
    if busctl:
        # interactive=true: a "challenge" is answered by the session polkit agent.
        _logind_call(busctl, _LOGIND_ACTIONS[action][1], "b", "true", timeout=_ACTION_TIMEOUT)


def log_off(*, nested: bool = False, which: Any = shutil.which, play: Any = None,
            force: bool = False, close_apps: Any = None) -> None:
    """End the labwc session after the Log Off dialog's explicit confirmation.

    Plays the optional LX9 log-off chime first (fire and forget, only when the
    owner enabled Luna sounds). Refused in nested previews and outside a
    labwc-managed session, exactly like RicePlate's existing logout guard.
    """
    if _nested(nested):
        raise SettingsError("Log Off is disabled in isolated nested previews")
    pid = os.environ.get("LABWC_PID", "")
    if not pid.isdigit() or int(pid) <= 1:
        raise SettingsError("Log Off needs a labwc-managed session")
    labwc = which("labwc")
    if not labwc:
        raise SettingsError("labwc is not installed")
    _close_open_apps(force, close_apps)
    if play is None:
        from .rice_sounds import play
    play("logout", which=which)
    try:
        result = subprocess.run([labwc, "--exit"], stdin=subprocess.DEVNULL,
                                capture_output=True, timeout=8, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise SettingsError("labwc did not accept the Log Off request") from exc
    if result.returncode:
        raise SettingsError("labwc did not accept the Log Off request")


def power_snapshot() -> dict[str, Any]:
    """Read existing power-profile and battery services without changing state."""
    from ricebowl import hardware_status

    try:
        current, supported = hardware_status.read_power_profiles()
    except (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired) as exc:
        raise SettingsError("Power profile provider unavailable; refresh") from exc
    try:
        battery = hardware_status.read_battery()
    except (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired) as exc:
        raise SettingsError("Battery provider unavailable; refresh") from exc
    return {"current": current, "supported": supported,
            "battery": None if battery is None else {
                "percent": battery.percent, "charging": battery.charging,
                "label": battery.label}}


def set_power_profile(name: str, *, expected: str) -> str:
    """Reject stale or unsupported selections and verify the service's result."""
    from ricebowl import hardware_status

    if type(name) is not str or type(expected) is not str:
        raise SettingsError("Select a supported power profile")
    try:
        current, supported = hardware_status.read_power_profiles()
    except (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired) as exc:
        # No mutation when the authoritative provider cannot be read.
        raise SettingsError(
            "Power profile provider unavailable; refresh before applying") from exc
    if current != expected or current not in supported:
        raise SettingsError("Power profile changed; refresh before applying")
    if name not in supported:
        raise SettingsError("Power profile is not supported by this device")
    if name == current:
        return name
    try:
        hardware_status.set_power_profile(name)
    except authorization.AuthorizationDenied as exc:
        raise SettingsDenied() from exc
    except (OSError, RuntimeError, ValueError) as exc:
        # A failed service reply is not a transaction rollback guarantee.
        raise SettingsError(
            "Power profile may have changed; outcome unknown; refresh") from exc
    try:
        actual, _ = hardware_status.read_power_profiles()
    except (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired) as exc:
        # The earlier write may already have taken effect. Never report a
        # successful profile change or blindly retry after provider loss.
        raise SettingsError(
            "Power profile may have changed; verification unavailable; refresh") from exc
    if actual != name:
        raise SettingsError("Power profile change could not be verified")
    return name
