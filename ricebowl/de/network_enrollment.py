"""Bounded native RiceSpice NetworkManager profile enrollment.

Only password-based PEAP/TTLS with verified server identity is authored here.
Passwords travel through nmcli's ``passwd-file /dev/stdin`` channel, never argv,
disk, diagnostics, or the persistent connection profile. Other EAP/VPN methods
remain available through NetworkManager's established import/editor tooling.
"""

from __future__ import annotations

import os
import re
import shutil
import stat
import subprocess
import uuid as uuidlib
from pathlib import Path

from ricebowl import authorization

from . import settings_backend as backend


_DOMAIN_LABEL = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?\Z")
_SAFE_TEXT = re.compile(r"[^\x00-\x1f\x7f]{1,160}\Z")
_UUID = backend._CONNECTION_UUID
_IMPORT_TYPES = {".ovpn": "openvpn", ".conf": "wireguard"}
_SUPPORTED_EAP = frozenset({("peap", "mschapv2"), ("ttls", "pap"),
                           ("ttls", "mschapv2")})


def _text(value: str, title: str, *, limit: int = 128) -> str:
    if (type(value) is not str or len(value) > limit or not _SAFE_TEXT.fullmatch(value)
            or value != value.strip()):
        raise backend.SettingsError(f"Enter a valid {title} without control characters")
    return value


def _domain(value: str) -> str:
    domain = _text(value, "authentication-server domain", limit=253).lower()
    if ("." not in domain or len(domain.encode("ascii", "ignore")) != len(domain)
            or any(not _DOMAIN_LABEL.fullmatch(part) for part in domain.split("."))):
        raise backend.SettingsError("Enter the domain provided by your network administrator")
    return domain


def _certificate(value: str) -> str | None:
    if value == "":
        return None
    if type(value) is not str or "\x00" in value or len(value) > 2048:
        raise backend.SettingsError("Choose a readable CA certificate file")
    path = Path(value)
    if not path.is_absolute():
        raise backend.SettingsError("Use an absolute path for the CA certificate")
    try:
        info = path.stat()
        if (not stat.S_ISREG(info.st_mode) or info.st_size > 1024 * 1024
                or not os.access(path, os.R_OK)):
            raise OSError("not a readable regular certificate file")
    except OSError as exc:
        raise backend.SettingsError("CA certificate is missing or not readable") from exc
    return str(path)


def _stored_ca_path(value: str) -> str:
    """Normalize nmcli's path-scheme CA readback; never accept remote URIs."""
    return value[7:] if value.startswith("file:///") else value


def _run(*args: str, secret: str | None = None, wait: int = 12) -> str:
    """Execute fixed, non-shell nmcli argv; no secrets in argv or stderr."""
    binary = shutil.which("nmcli")
    if binary is None:
        raise backend.SettingsError("NetworkManager nmcli is not installed")
    try:
        stdin = {} if secret is not None else {"stdin": subprocess.DEVNULL}
        result = subprocess.run(
            [binary, "--wait", str(wait), *args],
            input=secret, text=True, capture_output=True, check=False,
            timeout=wait + 5, env={**os.environ, "LC_ALL": "C"}, **stdin,
        )
    except (OSError, subprocess.TimeoutExpired, UnicodeError) as exc:
        raise backend.SettingsError(
            "NetworkManager request unavailable or returned invalid text; refresh saved profiles"
        ) from exc
    if result.returncode and authorization.is_authorization_denial(result.stderr):
        raise backend.SettingsDenied()
    if result.returncode or len(result.stdout) > 32 * 1024:
        raise backend.SettingsError("NetworkManager rejected the profile operation; "
                                    "check permissions, credentials or server settings")
    return result.stdout.strip()


def _profile_setting(uuid: str, field: str) -> str:
    return _run("-g", field, "con", "show", "uuid", uuid)


def create_enterprise_wifi(*, ssid: str, identity: str, domain: str,
                           eap: str, inner: str, ca_certificate: str = "") -> str:
    """Create a non-autoconnecting, password-not-saved secure EAP profile.

    This does not join the network; an explicit Connect action must follow.
    """
    name = _text(ssid, "Wi-Fi name", limit=32)
    if len(name.encode("utf-8")) > 32:
        raise backend.SettingsError("Wi-Fi names are limited to 32 UTF-8 bytes")
    username = _text(identity, "network username")
    host = _domain(domain)
    if type(eap) is not str or type(inner) is not str or (
        (eap, inner) not in _SUPPORTED_EAP
    ):
        raise backend.SettingsError("Unsupported enterprise authentication combination")
    cert = _certificate(ca_certificate)
    identifier = str(uuidlib.uuid4())
    before = backend.connection_profiles()
    args = ["con", "add", "type", "wifi", "ifname", "*",
            "con-name", f"RiceSpice · {name}", "ssid", name,
            "connection.uuid", identifier, "connection.autoconnect", "no",
            "802-11-wireless-security.key-mgmt", "wpa-eap",
            "802-1x.eap", eap, "802-1x.phase2-auth", inner,
            "802-1x.identity", username, "802-1x.domain-suffix-match", host,
            "802-1x.password-flags", "2"]
    if cert is None:
        args.extend(("802-1x.system-ca-certs", "yes"))
    else:
        # A system CA trust bundle can override a custom CA in NetworkManager.
        # The selected certificate must be the one used to verify the server.
        args.extend(("802-1x.system-ca-certs", "no", "802-1x.ca-cert", cert))
    try:
        _run(*args)
    except backend.SettingsDenied:
        raise
    except backend.SettingsError as exc:
        # NetworkManager may commit the profile before its CLI reply is lost.
        # Reissuing "con add" could create a second credential-bearing profile.
        raise backend.SettingsError(
            "Enterprise profile creation outcome unknown; refresh saved profiles "
            "before retrying") from exc
    try:
        after = backend.connection_profiles()
    except backend.SettingsError as exc:
        raise backend.SettingsError(
            "Enterprise profile may have been created; provider readback unavailable; "
            "refresh saved profiles before retrying") from exc
    new = next((item for item in after if item["uuid"] == identifier), None)
    if (new is None or new["kind"] not in ("802-11-wireless", "wifi")
            or new["active"] or identifier in {item["uuid"] for item in before}):
        raise backend.SettingsError("Enterprise profile creation could not be verified; "
                                    "refresh before retrying")
    # NetworkManager may accept an 'add' request yet ignore a security
    # property. Check the saved configuration before we advertise this as a
    # non-autoconnecting, password-not-saved profile; never silently connect.
    try:
        if _profile_setting(identifier, "connection.autoconnect").lower() not in (
                "no", "false", "0"):
            raise backend.SettingsError("Enterprise Wi-Fi autoconnect is not disabled")
        _, saved_eap, saved_inner, saved_domain, system_ca, stored_ca, _ = (
            _enterprise_password_policy(identifier))
        if (_profile_setting(identifier, "802-11-wireless.ssid") != name
                or _profile_setting(identifier, "802-1x.identity") != username
                or (saved_eap, saved_inner, saved_domain) != (eap, inner, host)):
            raise backend.SettingsError("Enterprise Wi-Fi identity or security settings changed")
        if cert is None:
            if system_ca not in ("yes", "true", "1"):
                raise backend.SettingsError("System enterprise CA trust was overridden")
        else:
            if system_ca not in ("no", "false", "0"):
                raise backend.SettingsError("Custom enterprise CA trust was overridden")
            if stored_ca != cert:
                raise backend.SettingsError("Custom enterprise CA certificate changed")
    except backend.SettingsError as exc:
        raise backend.SettingsError(
            "Enterprise profile was added, but its safety settings could not be "
            "verified; review or delete it in NetworkManager before connecting"
        ) from exc
    return identifier


def connect_enterprise_wifi(uuid: str, password: str, *, expected_active: bool = False) -> bool:
    """Activate an EAP profile with an ephemeral stdin password, no secret persistence."""
    if type(expected_active) is not bool:
        raise backend.SettingsError("Expected enterprise Wi-Fi state must be explicit")
    if type(uuid) is not str or not _UUID.fullmatch(uuid):
        raise backend.SettingsError("Choose a saved enterprise Wi-Fi profile")
    if (type(password) is not str or not 1 <= len(password) <= 512
            or len(password.splitlines()) != 1 or any(ord(char) < 32 for char in password)):
        raise backend.SettingsError("Enter a network password without line breaks")
    current = next((item for item in backend.connection_profiles() if item["uuid"] == uuid), None)
    if (current is None or current["kind"] not in ("802-11-wireless", "wifi")
            or current["active"] != expected_active or expected_active
            or type(current.get("name")) is not str or not current["name"]):
        raise backend.SettingsError("Enterprise Wi-Fi profile changed; refresh first")
    # Keep the reviewed SSID, account and EAP server trust bound to this
    # exact profile. A reused UUID alone must not authorize a new provider
    # object to receive the password during a disconnect/reconnect.
    reviewed_policy = _enterprise_password_policy(uuid)
    reviewed_identity = (_profile_setting(uuid, "802-11-wireless.ssid"),
                         _profile_setting(uuid, "802-1x.identity"))
    if not all(reviewed_identity):
        raise backend.SettingsError("Enterprise Wi-Fi identity is unavailable; refresh first")
    try:
        _run("con", "up", "uuid", uuid, "passwd-file", "/dev/stdin",
             secret="802-1x.password:" + password + "\n", wait=45)
    except backend.SettingsDenied:
        raise
    except backend.SettingsError as exc:
        # NetworkManager can apply the join before dropping its reply.
        # Never retry a potentially completed secret-bearing operation.
        raise backend.SettingsError(
            "Wi-Fi activation outcome unknown; refresh before retrying") from exc
    try:
        after = next((item for item in backend.connection_profiles()
                      if item["uuid"] == uuid), None)
        if after is None:
            raise backend.SettingsError("Enterprise Wi-Fi profile disappeared")
        confirmed_policy = _enterprise_password_policy(uuid)
        confirmed_identity = (_profile_setting(uuid, "802-11-wireless.ssid"),
                              _profile_setting(uuid, "802-1x.identity"))
    except backend.SettingsError as exc:
        raise backend.SettingsError(
            "Wi-Fi activation may have changed; identity readback unavailable; "
            "refresh before retrying") from exc
    if (not after["active"] or after["kind"] != current["kind"]
            or after.get("name") != current["name"]
            or confirmed_policy != reviewed_policy
            or confirmed_identity != reviewed_identity):
        raise backend.SettingsError(
            "Wi-Fi activation identity or security changed; inspect NetworkManager "
            "before retrying")
    return True


def _enterprise_password_policy(uuid: str) -> tuple[str, ...]:
    """Read the credential and CA policy for a specific NM profile identity."""
    if type(uuid) is not str or not _UUID.fullmatch(uuid):
        raise backend.SettingsError("Choose a saved enterprise Wi-Fi profile")
    method = _profile_setting(uuid, "802-11-wireless-security.key-mgmt")
    if method != "wpa-eap":
        raise backend.SettingsError("This is not an enterprise Wi-Fi password profile")
    eap = _profile_setting(uuid, "802-1x.eap")
    inner = _profile_setting(uuid, "802-1x.phase2-auth")
    if (eap, inner) not in _SUPPORTED_EAP:
        raise backend.SettingsError("The selected profile does not use supported password EAP")
    domain = _profile_setting(uuid, "802-1x.domain-suffix-match")
    try:
        _domain(domain)
    except backend.SettingsError as exc:
        raise backend.SettingsError("This profile has no trusted EAP server domain") from exc
    system_ca = _profile_setting(uuid, "802-1x.system-ca-certs")
    cert = _stored_ca_path(_profile_setting(uuid, "802-1x.ca-cert"))
    if system_ca.lower() not in ("yes", "true", "1"):
        try:
            if _certificate(cert) is None:
                raise backend.SettingsError("Missing CA")
        except backend.SettingsError as exc:
            raise backend.SettingsError("This profile does not verify a CA certificate") from exc
    # The native dialog promises that credentials are not stored. Do not
    # solicit a secret for existing agent-owned or saved-secret profiles:
    # those must be managed through NetworkManager's own credential editor.
    flags = _profile_setting(uuid, "802-1x.password-flags")
    if flags != "2":
        raise backend.SettingsError(
            "This profile may save passwords; use NetworkManager to manage its credentials")
    return (method, eap, inner, domain, system_ca.lower(), cert, flags)


def enterprise_password_ready(uuid: str) -> bool:
    """Only accept trusted PEAP/TTLS profiles before requesting a secret."""
    _enterprise_password_policy(uuid)
    return True


def import_vpn_profile(path: str) -> str:
    """Import a local OpenVPN/WireGuard configuration without reading its keys."""
    if type(path) is not str or "\x00" in path or len(path) > 2048:
        raise backend.SettingsError("Choose an OpenVPN .ovpn or WireGuard .conf file")
    source = Path(path)
    kind = _IMPORT_TYPES.get(source.suffix.lower())
    if kind is None or not source.is_absolute():
        raise backend.SettingsError("Choose an absolute .ovpn or .conf configuration file")
    try:
        info = source.stat()
        if (not stat.S_ISREG(info.st_mode) or not 1 <= info.st_size <= 256 * 1024
                or not os.access(source, os.R_OK)):
            raise OSError("invalid VPN configuration file")
    except OSError as exc:
        raise backend.SettingsError("VPN configuration file is missing or unreadable") from exc
    expected_kind = "wireguard" if kind == "wireguard" else "vpn"
    before = {entry["uuid"] for entry in backend.connection_profiles()}
    try:
        _run("con", "import", "type", kind, "file", str(source))
    except backend.SettingsDenied:
        raise
    except backend.SettingsError as exc:
        # Timeout/disconnect is not proof of an aborted import.
        raise backend.SettingsError(
            "VPN import outcome is unknown; refresh saved profiles before retrying") from exc
    # Match the unique NEW profile of the correct provider type. Never
    # accidentally select a concurrently created, unrelated VPN profile.
    try:
        additions = [entry for entry in backend.connection_profiles()
                     if entry["uuid"] not in before]
    except backend.SettingsError as exc:
        raise backend.SettingsError(
            "VPN may have been imported, but profile inventory is unavailable; "
            "refresh saved profiles before retrying") from exc
    if len(additions) != 1 or additions[0]["kind"] != expected_kind:
        raise backend.SettingsError(
            "VPN import identity could not be verified; inspect newly saved "
            "NetworkManager profiles before retrying")
    identifier = additions[0]["uuid"]
    # Imported profiles may already exist when a later step fails. Never
    # retry the import or delete a profile after an indeterminate write.
    try:
        _run("con", "modify", "uuid", identifier, "connection.autoconnect", "no")
        autoconnect = _profile_setting(identifier, "connection.autoconnect").lower()
    except backend.SettingsError as exc:
        raise backend.SettingsError(
            "VPN imported, but autoconnect state is unverified; inspect the "
            "saved profile immediately before retrying") from exc
    if autoconnect not in ("no", "false", "0"):
        raise backend.SettingsError("VPN imported, but autoconnect could not be disabled; "
                                    "review the saved profile immediately")
    try:
        current = next((item for item in backend.connection_profiles()
                        if item["uuid"] == identifier), None)
    except backend.SettingsError as exc:
        raise backend.SettingsError(
            "VPN imported, but profile readback failed; inspect the saved "
            "profile before retrying") from exc
    if (current is None or current["kind"] != expected_kind or current["active"]):
        raise backend.SettingsError(
            "VPN imported, but the profile changed or became active; "
            "review its connection state before using it")
    return identifier
