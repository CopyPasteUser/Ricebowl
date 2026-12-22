"""Forget a saved network, join a hidden one, read and change IP and DNS.

Everything goes through NetworkManager's ``nmcli`` without a shell. Passwords
travel on stdin only. A changed address that does not come up is put back.
"""

from __future__ import annotations

import ipaddress
import re
from dataclasses import dataclass, field

from . import network_enrollment, settings_backend as backend

_FIELDS = ("connection.type", "connection.autoconnect", "ipv4.method", "ipv4.addresses",
           "ipv4.gateway", "ipv4.dns", "ipv4.ignore-auto-dns", "ipv6.method", "ipv6.dns",
           "ipv6.ignore-auto-dns")
_WIRED = ("802-3-ethernet", "ethernet")
_WIFI = ("802-11-wireless", "wifi")


@dataclass(frozen=True)
class Settings:
    """What the owner may change: the IPv4 address and the name servers."""
    manual: bool = False
    address: str = ""            # with prefix length, "192.168.1.20/24"
    gateway: str = ""
    dns: tuple[str, ...] = ()    # empty: use what the network announces


@dataclass(frozen=True)
class Details:
    uuid: str
    name: str
    active: bool
    device: str
    settings: Settings
    editable: bool
    current: tuple[tuple[str, str], ...] = field(default=())


def _profile(uuid: str) -> dict:
    if type(uuid) is not str or not backend._CONNECTION_UUID.fullmatch(uuid):
        raise backend.SettingsError("Select a saved network profile")
    found = next((item for item in backend.connection_profiles() if item["uuid"] == uuid), None)
    if found is None:
        raise backend.SettingsError("Network profile changed; refresh before applying")
    return found


# --- forget -----------------------------------------------------------------------

def forget(uuid: str, *, name: str) -> None:
    """Delete one saved profile together with its stored password."""
    found = _profile(uuid)
    if found["name"] != name:
        raise backend.SettingsError("Network profile changed; refresh before applying")
    try:
        backend._nmcli_profile("con", "delete", "uuid", uuid, mutate=True)
    except backend.SettingsDenied:
        raise
    except backend.SettingsError as exc:
        raise backend.SettingsError(
            "Network profile may have changed; refresh the current state") from exc
    if any(item["uuid"] == uuid for item in backend.connection_profiles()):
        raise backend.SettingsError("The saved network could not be removed")


# --- hidden network ---------------------------------------------------------------

def connect_hidden(ssid: str, password: str = "") -> None:
    """Join a network that does not announce its name."""
    if (type(ssid) is not str or not ssid.strip() or not ssid.isprintable()
            or ssid.startswith("-") or len(ssid.encode("utf-8", "replace")) > 32):
        raise backend.SettingsError("Enter the exact network name (up to 32 characters)")
    if type(password) is not str or (password and (
            not 8 <= len(password) <= 63 or not password.isprintable())):
        raise backend.SettingsError("The Wi-Fi password must contain 8 to 63 characters")
    if not backend.wifi_state():
        raise backend.SettingsError("Turn Wi-Fi on first")
    arguments = ("device", "wifi", "connect", ssid, "hidden", "yes")
    try:
        if password:
            network_enrollment._run("--ask", *arguments, secret=password + "\n", wait=30)
        else:
            network_enrollment._run(*arguments, wait=30)
    except backend.SettingsDenied:
        raise
    except backend.SettingsError as exc:
        raise backend.SettingsError(
            "Could not join this network; check its name and password") from exc


# --- IP and DNS -------------------------------------------------------------------

def _list(value: str) -> tuple[str, ...]:
    return tuple(part for part in re.split(r"[,;|\s]+", value.strip()) if part)


def _stored(uuid: str) -> dict[str, str]:
    raw = backend._nmcli_profile("-e", "no", "-g", ",".join(_FIELDS),
                                 "con", "show", "uuid", uuid)
    lines = raw.split("\n")
    if len(lines) == len(_FIELDS) + 1 and not lines[-1]:
        lines.pop()
    if len(lines) != len(_FIELDS):
        raise backend.SettingsError("NetworkManager returned invalid profile data")
    return dict(zip(_FIELDS, (line.strip() for line in lines)))


def _current(device: str) -> tuple[tuple[str, str], ...]:
    """Addresses in use right now, as (English label, value) pairs."""
    if not re.fullmatch(r"[A-Za-z0-9_.:-]{1,32}", device or ""):
        return ()
    raw = backend._nmcli_profile("-t", "-e", "no", "-f", "GENERAL,CAPABILITIES,IP4,IP6",
                                 "device", "show", device)
    labels = {"IP4.ADDRESS": "IPv4 address", "IP4.GATEWAY": "Gateway", "IP4.DNS": "DNS servers",
              "IP6.ADDRESS": "IPv6 address", "IP6.GATEWAY": "IPv6 gateway",
              "IP6.DNS": "IPv6 DNS servers", "GENERAL.HWADDR": "Hardware address",
              "CAPABILITIES.SPEED": "Speed"}
    values: dict[str, list[str]] = {}
    for line in raw.splitlines():
        key, _colon, value = line.partition(":")
        label = labels.get(re.sub(r"\[\d+\]\Z", "", key))
        value = value.strip()
        if label and value and value not in ("--", "unknown") and value.isprintable():
            values.setdefault(label, []).append(value[:80])
    return tuple((label, ", ".join(values[label][:4])) for label in labels.values()
                 if label in values)


def _settings(stored: dict[str, str]) -> Settings:
    addresses = _list(stored["ipv4.addresses"])
    own_dns = _list(stored["ipv4.dns"]) + _list(stored["ipv6.dns"])
    return Settings(manual=stored["ipv4.method"] == "manual",
                    address=addresses[0] if addresses else "",
                    gateway=stored["ipv4.gateway"].replace("--", ""), dns=own_dns)


def details(uuid: str) -> Details:
    found = _profile(uuid)
    stored = _stored(uuid)
    simple = (stored["ipv4.method"] in ("auto", "manual")
              and len(_list(stored["ipv4.addresses"])) <= 1)
    return Details(uuid=uuid, name=found["name"], active=found["active"],
                   device=found["device"], settings=_settings(stored),
                   editable=simple and found["kind"] in (*_WIRED, *_WIFI),
                   current=_current(found["device"]) if found["active"] else ())


def parse_settings(*, manual: bool, address: str, gateway: str, dns: str) -> Settings:
    """Turn the typed text into checked settings or say which entry is wrong."""
    servers = []
    for part in _list(dns):
        try:
            servers.append(str(ipaddress.ip_address(part)))
        except ValueError as exc:
            raise backend.SettingsError(
                "Enter DNS servers as addresses, for example 9.9.9.9") from exc
    if len(servers) > 6 or len(set(servers)) != len(servers):
        raise backend.SettingsError("Enter up to six different DNS servers")
    if not manual:
        return Settings(dns=tuple(servers))
    text = address.strip()
    try:
        if "/" not in text:
            raise ValueError
        interface = ipaddress.IPv4Interface(text)
    except ValueError as exc:
        raise backend.SettingsError(
            "Enter the address with its prefix, for example 192.168.1.20/24") from exc
    network = interface.network
    if (interface.is_multicast or interface.is_loopback or interface.is_unspecified
            or (network.prefixlen < 31 and interface.ip in (network.network_address,
                                                            network.broadcast_address))):
        raise backend.SettingsError("This address cannot be used for a computer")
    route = ""
    if gateway.strip():
        try:
            router = ipaddress.IPv4Address(gateway.strip())
        except ValueError as exc:
            raise backend.SettingsError(
                "Enter the gateway as an address, for example 192.168.1.1") from exc
        if router not in network or router == interface.ip:
            raise backend.SettingsError("The gateway must be another address in the same network")
        route = str(router)
    return Settings(manual=True, address=str(interface), gateway=route, dns=tuple(servers))


def _arguments(settings: Settings) -> tuple[str, ...]:
    four = [item for item in settings.dns if ":" not in item]
    six = [item for item in settings.dns if ":" in item]
    own = "yes" if settings.dns else "no"
    return ("ipv4.method", "manual" if settings.manual else "auto",
            "ipv4.addresses", settings.address if settings.manual else "",
            "ipv4.gateway", settings.gateway if settings.manual else "",
            "ipv4.dns", ",".join(four), "ipv4.ignore-auto-dns", own,
            "ipv6.dns", ",".join(six), "ipv6.ignore-auto-dns", own)


def _modify(uuid: str, arguments: tuple[str, ...]) -> None:
    backend._nmcli_profile("con", "modify", "uuid", uuid, *arguments, mutate=True)


def apply(uuid: str, settings: Settings, *, expected: Settings) -> Details:
    """Save the settings and use them at once if the network is connected."""
    before = details(uuid)
    if before.settings != expected or not before.editable:
        raise backend.SettingsError("Network profile changed; refresh before applying")
    if settings == expected:
        return before
    stored = _stored(uuid)
    old = tuple(part for name in ("ipv4.method", "ipv4.addresses", "ipv4.gateway", "ipv4.dns",
                                  "ipv4.ignore-auto-dns", "ipv6.dns", "ipv6.ignore-auto-dns")
                for part in (name, ",".join(_list(stored[name].replace("--", "")))))
    _modify(uuid, _arguments(settings))
    try:
        if before.active:
            backend._nmcli_profile("con", "up", "uuid", uuid, mutate=True)
        after = details(uuid)
        if after.settings != settings:
            raise backend.SettingsError("NetworkManager stored other values")
        return after
    except backend.SettingsError as exc:
        try:
            _modify(uuid, old)
            if before.active:
                backend._nmcli_profile("con", "up", "uuid", uuid, mutate=True)
        except backend.SettingsError as second:
            raise backend.SettingsError(
                "The new network settings failed and the old ones could not be restored; "
                "check this connection") from second
        raise backend.SettingsError(
            "The network did not come up with these settings; the old ones are back") from exc


def wired_devices() -> tuple[tuple[str, str], ...]:
    """(device, English state) for every network cable socket."""
    states = {"connected": "Connected", "disconnected": "Disconnected",
              "unavailable": "No cable connected", "unmanaged": "Not managed here"}
    result = []
    for line in backend._nmcli_profile("-t", "-e", "yes", "-f", "DEVICE,TYPE,STATE",
                                       "device", "status").splitlines():
        parts = backend._terse_fields(line)
        if len(parts) == 3 and parts[1] == "ethernet" and parts[0].isprintable():
            state = parts[2].split(" (", 1)[0]
            known = "Connecting…" if state.startswith("connecting") else states.get(state)
            result.append((parts[0][:32], known or "State unknown"))
    return tuple(result[:16])
