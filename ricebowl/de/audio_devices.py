"""On-demand RiceSpice audio-device inventory and explicit default selection.

Use the existing PulseAudio-compatible server (including pipewire-pulse) via
fixed pactl arguments. No privileged helper, shell, config writes or daemon.
The native shell's existing WirePlumber volume controls remain independent.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from typing import Any


API_VERSION = 1
MAX_REPLY = 512 * 1024
MAX_DEVICES = 32
MAX_STREAMS = 64
_NAME = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.:+-]{0,159}\Z")
_KINDS = {"sink": "sinks", "source": "sources"}


class AudioDeviceError(ValueError):
    def __init__(self, message: str, code: str = "audio_unavailable",
                 *, may_have_changed: bool = False) -> None:
        super().__init__(message)
        self.code = code
        self.may_have_changed = may_have_changed


def _run(*args: str) -> str:
    binary = shutil.which("pactl")
    if binary is None:
        raise AudioDeviceError("pactl is not installed")
    try:
        result = subprocess.run([binary, *args], capture_output=True, timeout=4,
                                check=False, env={**os.environ, "LC_ALL": "C.UTF-8"})
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise AudioDeviceError("Audio server is unreachable or timed out") from exc
    if result.returncode:
        raise AudioDeviceError("Audio server rejected the requested operation")
    if len(result.stdout) > MAX_REPLY:
        raise AudioDeviceError("Audio server returned oversized device data",
                               "audio_response_invalid")
    try:
        return result.stdout.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise AudioDeviceError("Audio server returned invalid text",
                               "audio_response_invalid") from exc


def _unique_audio_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    """Reject ambiguous pactl JSON keys at every nesting level.

    A duplicate stream client, sink index, channel value or device name can
    otherwise replace the identity/state that the user actually reviewed.
    json.loads normally silently accepts the final occurrence.
    """
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate pactl JSON key")
        result[key] = value
    return result


def _devices(kind: str, payload: str) -> list[dict[str, Any]]:
    if kind not in _KINDS:
        raise AudioDeviceError("Unsupported audio device type", "invalid_audio_kind")
    try:
        entries = json.loads(payload, object_pairs_hook=_unique_audio_object)
    except (ValueError, RecursionError) as exc:
        raise AudioDeviceError("Audio device inventory is malformed",
                               "audio_response_invalid") from exc
    if type(entries) is not list or len(entries) > MAX_DEVICES:
        raise AudioDeviceError("Audio device inventory is missing or oversized",
                               "audio_response_invalid")
    result = []
    names = set()
    indices = set()
    for entry in entries:
        if type(entry) is not dict:
            raise AudioDeviceError("Invalid audio device entry", "audio_response_invalid")
        name, index, desc = (entry.get("name"), entry.get("index"),
                             entry.get("description", ""))
        if (type(name) is not str or not _NAME.fullmatch(name)
                or name in names or type(index) is not int or index in indices
                or not 0 <= index < 2**32 or type(desc) is not str):
            raise AudioDeviceError("Invalid or ambiguous audio device identity",
                                   "audio_response_invalid")
        properties = entry.get("properties", {})
        if type(properties) is not dict:
            raise AudioDeviceError("Malformed audio device metadata",
                                   "audio_response_invalid")
        # PipeWire exposes a per-object serial in pactl's device properties.
        # Indexes can be reused after reconnect, so retain this independent
        # identity when advertised. Older PulseAudio inventories lack it.
        serial = properties.get("object.serial")
        if serial is not None:
            if type(serial) is int:
                if not 0 <= serial < 2**64:
                    raise AudioDeviceError("Invalid audio object serial",
                                           "audio_response_invalid")
            elif (type(serial) is str and 1 <= len(serial) <= 20
                  and serial.isascii() and serial.isdecimal()
                  and int(serial) < 2**64):
                serial = int(serial)
            else:
                raise AudioDeviceError("Invalid audio object serial",
                                       "audio_response_invalid")
        names.add(name)
        indices.add(index)
        device = {"name": name, "index": index,
                  "description": "".join(ch for ch in desc[:160]
                                         if ch.isprintable())[:120]}
        if serial is not None:
            device["object_serial"] = serial
        result.append(device)
    return result


def _current(kind: str) -> str:
    command = "get-default-sink" if kind == "sink" else "get-default-source"
    value = _run(command).strip()
    if not _NAME.fullmatch(value):
        raise AudioDeviceError("Default audio device is unavailable",
                               "audio_response_invalid")
    return value


def _enumerate(kind: str) -> tuple[list[dict[str, Any]], str | None]:
    devices = _devices(kind, _run("--format=json", "list", _KINDS[kind]))
    if not devices:
        return [], None
    current = _current(kind)
    if current not in {device["name"] for device in devices}:
        raise AudioDeviceError("Default device is not in the current inventory",
                               "audio_response_invalid")
    return devices, current


def inspect() -> dict[str, Any]:
    """Read genuine playback/recording devices; no active setting is changed."""
    output, current_output = _enumerate("sink")
    inputs, current_input = _enumerate("source")
    return {"api_version": API_VERSION, "ok": True, "backend": "pactl",
            "read_only": True, "outputs": [{**d, "default": d["name"] == current_output}
                                           for d in output],
            "inputs": [{**d, "default": d["name"] == current_input} for d in inputs],
            "mutates_active_desktop": False}


def set_default(kind: str, name: str, *, expected_current: str | None = None) -> dict[str, Any]:
    """Change exactly one verified audio default after explicit user selection.

    This changes the default for new streams. Individual existing playback
    streams may stay routed to their previous devices, depending on the audio
    server's stream-restore policy.
    """
    if type(kind) is not str or kind not in _KINDS:
        raise AudioDeviceError("Choose sink or source", "invalid_audio_kind")
    if type(name) is not str or not _NAME.fullmatch(name):
        raise AudioDeviceError("Invalid audio device name", "invalid_audio_device")
    if expected_current is not None and (type(expected_current) is not str
                                         or not _NAME.fullmatch(expected_current)):
        raise AudioDeviceError("Invalid expected default device", "invalid_audio_device")
    devices, before = _enumerate(kind)
    target = next((device for device in devices if device["name"] == name), None)
    if target is None:
        raise AudioDeviceError("Selected audio device is not available", "audio_device_missing")
    if expected_current is not None and before != expected_current:
        raise AudioDeviceError("Default audio device changed since review",
                               "audio_selection_conflict")
    if before == name:
        return {"api_version": API_VERSION, "ok": True, "backend": "pactl",
                "changed": False, "kind": kind, "current": name,
                "mutates_active_desktop": False}
    try:
        _run("set-default-sink" if kind == "sink" else "set-default-source", name)
    except AudioDeviceError as exc:
        raise AudioDeviceError(str(exc), exc.code, may_have_changed=True) from exc
    try:
        # The new default must still be a live device, not only a name that
        # the server reports after an output was unplugged during the write.
        devices_after, after = _enumerate(kind)
        # A reconnect can reuse a device name for a different sink/source.
        # Verify the same advertised provider object, not just its label.
        if not any(device["name"] == name and device["index"] == target["index"]
                   and device.get("object_serial") == target.get("object_serial")
                   for device in devices_after):
            raise AudioDeviceError("Selected audio device identity changed during readback")
    except AudioDeviceError as exc:
        raise AudioDeviceError("Audio default may have changed; verification failed",
                               "audio_verification_failed", may_have_changed=True) from exc
    if after != name:
        raise AudioDeviceError("Audio default did not match the requested device",
                               "audio_verification_failed", may_have_changed=True)
    return {"api_version": API_VERSION, "ok": True, "backend": "pactl",
            "changed": True, "kind": kind, "previous": before, "current": after,
            "mutates_active_desktop": True}


def _streams(payload: str) -> list[dict[str, Any]]:
    """Parse bounded PulseAudio sink-inputs, preserving actual per-stream state."""
    try:
        records = json.loads(payload, object_pairs_hook=_unique_audio_object)
    except (ValueError, RecursionError) as exc:
        raise AudioDeviceError("Invalid playback-stream inventory") from exc
    if type(records) is not list or len(records) > MAX_STREAMS:
        raise AudioDeviceError("Playback-stream inventory is missing or oversized")
    found = set()
    streams = []
    for record in records:
        if type(record) is not dict:
            raise AudioDeviceError("Invalid playback-stream entry")
        index, sink, muted = record.get("index"), record.get("sink"), record.get("mute")
        client = record.get("client")
        # Real pactl JSON (PulseAudio 16 on Ubuntu 24.04) renders Client
        # identity as a decimal string, unlike its numeric sink/input IDs.
        # Normalize only canonical unsigned decimal IDs, never arbitrary
        # text, boolean, signed, locale-formatted or ownerless clients.
        if type(client) is str:
            if client == "n/a":
                client = None
            elif (1 <= len(client) <= 10 and client.isascii()
                  and client.isdecimal()
                  and (len(client) == 1 or client[0] != "0")):
                client = int(client)
            else:
                raise AudioDeviceError("Invalid playback-stream client identity")
        if (type(index) is not int or not 0 <= index < 2**32 or index in found
                or type(sink) is not int or not 0 <= sink < 2**32
                or type(muted) is not bool
                or (client is not None and
                    (type(client) is not int or not 0 <= client < 2**32))):
            raise AudioDeviceError("Invalid playback-stream identity or state")
        found.add(index)
        volume = record.get("volume")
        if type(volume) is not dict or not 1 <= len(volume) <= 32:
            raise AudioDeviceError("Invalid playback-stream volume")
        levels = []
        for channel in volume.values():
            value = channel.get("value") if type(channel) is dict else None
            if type(value) is not int or not 0 <= value <= 2**23:
                raise AudioDeviceError("Invalid playback-stream volume channel")
            levels.append(value)
        percent = round(sum(levels) / len(levels) * 100 / 65536)
        props = record.get("properties", {})
        if type(props) is not dict:
            raise AudioDeviceError("Invalid playback stream metadata")
        label = props.get("application.name") or props.get("media.name") or f"Stream {index}"
        if type(label) is not str:
            label = f"Stream {index}"
        label = "".join(ch for ch in label[:140] if ch.isprintable())[:100]
        streams.append({"index": index, "sink": sink, "mute": muted,
                        "client": client,
                        "volume": percent, "label": label or f"Stream {index}"})
    return streams


def playback_streams() -> dict[str, Any]:
    """Read real application streams and available playback device identities."""
    devices, _current = _enumerate("sink")
    streams = _streams(_run("--format=json", "list", "sink-inputs"))
    return {"outputs": devices, "streams": streams}


def _stream(index: int) -> dict[str, Any]:
    if type(index) is not int or not 0 <= index < 2**32:
        raise AudioDeviceError("Invalid playback stream identifier")
    current = next((item for item in playback_streams()["streams"]
                    if item["index"] == index), None)
    if current is None:
        raise AudioDeviceError("Playback stream disappeared; refresh before applying")
    return current


def _check_stream_client(current: dict[str, Any], expected_client: int | None) -> None:
    """Avoid mutating a different application after a sink-input index is reused.

    A PulseAudio/PipeWire client's numeric identity is present in pactl's
    sink-input snapshot for normal application streams. The GUI only enables
    mutations when that identity was available at initial inspection.
    """
    if expected_client is None:
        return  # Legacy CLI callers continue to use their existing state guards.
    if type(expected_client) is not int or not 0 <= expected_client < 2**32:
        raise AudioDeviceError("Invalid playback client identity")
    if current["client"] != expected_client:
        raise AudioDeviceError("Playback client changed; refresh before applying",
                               "audio_stream_changed")


def set_stream_output(index: int, sink: str, *, expected_sink: int,
                      expected_client: int | None = None) -> dict[str, Any]:
    if type(sink) is not str or not _NAME.fullmatch(sink) or type(expected_sink) is not int:
        raise AudioDeviceError("Choose an available playback output")
    before = playback_streams()
    current = next((item for item in before["streams"] if item["index"] == index), None)
    if (type(index) is not int or current is None or current["sink"] != expected_sink):
        raise AudioDeviceError("Playback stream changed; refresh before applying")
    _check_stream_client(current, expected_client)
    target = next((item for item in before["outputs"] if item["name"] == sink), None)
    if target is None:
        raise AudioDeviceError("Chosen output is unavailable")
    if target["index"] == current["sink"]:
        return current
    try:
        _run("move-sink-input", str(index), sink)
        # Verify the same stream client AND the same output identity from one
        # fresh provider inventory. An unplug/replug can reuse a sink name
        # with a different numeric index while the move is in flight.
        confirmed = playback_streams()
        after = next((entry for entry in confirmed["streams"]
                      if entry["index"] == index), None)
        if after is None:
            raise AudioDeviceError("Playback stream disappeared during readback")
        _check_stream_client(after, expected_client)
        if not any(device["name"] == sink and device["index"] == target["index"]
                   and device.get("object_serial") == target.get("object_serial")
                   for device in confirmed["outputs"]):
            raise AudioDeviceError("Playback output changed during readback")
    except AudioDeviceError as exc:
        raise AudioDeviceError("Stream routing may have changed; refresh and inspect",
                               "audio_verification_failed", may_have_changed=True) from exc
    if after["sink"] != target["index"]:
        raise AudioDeviceError("Stream routing could not be verified",
                               "audio_verification_failed", may_have_changed=True)
    return after


def set_stream_volume(index: int, percent: int, *, expected: int,
                      expected_client: int | None = None) -> dict[str, Any]:
    if (type(index) is not int or type(percent) is not int or type(expected) is not int
            or not 0 <= percent <= 150 or not 0 <= expected <= 1000):
        raise AudioDeviceError("Invalid playback stream volume")
    current = _stream(index)
    _check_stream_client(current, expected_client)
    if current["volume"] != expected:
        raise AudioDeviceError("Stream volume changed; refresh before applying")
    if current["volume"] == percent:
        return current
    try:
        _run("set-sink-input-volume", str(index), f"{percent}%")
        after = _stream(index)
        _check_stream_client(after, expected_client)
    except AudioDeviceError as exc:
        raise AudioDeviceError("Stream volume may have changed; refresh and inspect",
                               may_have_changed=True) from exc
    if abs(after["volume"] - percent) > 1:
        raise AudioDeviceError("Stream volume could not be verified", may_have_changed=True)
    return after


def set_stream_mute(index: int, enabled: bool, *, expected: bool,
                    expected_client: int | None = None) -> dict[str, Any]:
    if type(index) is not int or type(enabled) is not bool or type(expected) is not bool:
        raise AudioDeviceError("Invalid playback mute selection")
    current = _stream(index)
    _check_stream_client(current, expected_client)
    if current["mute"] != expected:
        raise AudioDeviceError("Stream mute changed; refresh before applying")
    if enabled == expected:
        return current
    try:
        _run("set-sink-input-mute", str(index), "1" if enabled else "0")
        after = _stream(index)
        _check_stream_client(after, expected_client)
    except AudioDeviceError as exc:
        raise AudioDeviceError("Stream mute may have changed; refresh and inspect",
                               may_have_changed=True) from exc
    if after["mute"] != enabled:
        raise AudioDeviceError("Stream mute could not be verified", may_have_changed=True)
    return after


_PERCENT = re.compile(r"/\s*(\d{1,4})%\s*/")


def _default_level(kind: str) -> dict[str, Any]:
    """Real level and mute of the default sink or source (no write)."""
    if kind not in _KINDS:
        raise AudioDeviceError("Choose sink or source", "invalid_audio_kind")
    name = _current(kind)
    volume = _run(f"get-{kind}-volume", name)
    mute = _run(f"get-{kind}-mute", name)
    match = _PERCENT.search(volume)
    state = re.search(r"Mute:\s*(yes|no)", mute)
    if match is None or state is None:
        raise AudioDeviceError("Audio server returned an unreadable volume",
                               "audio_response_invalid")
    return {"name": name, "volume": int(match[1]), "mute": state[1] == "yes"}


def default_levels() -> dict[str, Any]:
    """Master output and input level, read from the live audio server."""
    return {"output": _default_level("sink"), "input": _default_level("source")}


def set_default_level(kind: str, percent: int, *, expected: int) -> dict[str, Any]:
    """Set the default device volume (0-150 %); stale expectations are refused."""
    if (type(percent) is not int or type(expected) is not int
            or not 0 <= percent <= 150 or not 0 <= expected <= 1000):
        raise AudioDeviceError("Invalid volume", "invalid_audio_volume")
    current = _default_level(kind)
    if current["volume"] != expected:
        raise AudioDeviceError("Volume changed; refresh before applying",
                               "audio_selection_conflict")
    if current["volume"] == percent:
        return current
    try:
        _run(f"set-{kind}-volume", current["name"], f"{percent}%")
        after = _default_level(kind)
    except AudioDeviceError as exc:
        raise AudioDeviceError("Volume may have changed; refresh and inspect",
                               "audio_verification_failed", may_have_changed=True) from exc
    if after["name"] != current["name"] or abs(after["volume"] - percent) > 1:
        raise AudioDeviceError("Volume could not be verified",
                               "audio_verification_failed", may_have_changed=True)
    return after


def set_default_mute(kind: str, enabled: bool, *, expected: bool) -> dict[str, Any]:
    if type(enabled) is not bool or type(expected) is not bool:
        raise AudioDeviceError("Invalid mute selection", "invalid_audio_volume")
    current = _default_level(kind)
    if current["mute"] != expected:
        raise AudioDeviceError("Mute changed; refresh before applying",
                               "audio_selection_conflict")
    if enabled == expected:
        return current
    try:
        _run(f"set-{kind}-mute", current["name"], "1" if enabled else "0")
        after = _default_level(kind)
    except AudioDeviceError as exc:
        raise AudioDeviceError("Mute may have changed; refresh and inspect",
                               "audio_verification_failed", may_have_changed=True) from exc
    if after["mute"] != enabled:
        raise AudioDeviceError("Mute could not be verified",
                               "audio_verification_failed", may_have_changed=True)
    return after


_CHANNEL_PERCENT = re.compile(r"(\d+)%")
_BALANCE = re.compile(r"balance\s+(-?\d+(?:\.\d+)?)")


def default_balance() -> dict[str, Any]:
    """Left/right balance of the default sink: -100 (left) .. 100 (right).

    Only a two-channel output has a meaningful balance; anything else is
    reported as unavailable with the reason, never faked.
    """
    name = _current("sink")
    text = _run("get-sink-volume", name)
    channels = [int(value) for value in _CHANNEL_PERCENT.findall(text)]
    if len(channels) != 2:
        return {"name": name, "available": False, "balance": 0,
                "reason": "This output is not a two-channel (stereo) device"}
    match = _BALANCE.search(text)
    if match is not None:
        value = float(match[1])
    elif max(channels) > 0:
        value = (channels[1] - channels[0]) / max(channels)
    else:
        value = 0.0
    return {"name": name, "available": True, "volume": max(channels),
            "balance": max(-100, min(100, round(value * 100)))}


def set_default_balance(balance: int, *, expected: int) -> dict[str, Any]:
    """Keep the loudest channel's volume, shift the other one (stale reads refused)."""
    if (type(balance) is not int or type(expected) is not int
            or not -100 <= balance <= 100 or not -100 <= expected <= 100):
        raise AudioDeviceError("Invalid balance", "invalid_audio_volume")
    current = default_balance()
    if not current["available"]:
        raise AudioDeviceError(current["reason"], "audio_balance_unavailable")
    if current["balance"] != expected:
        raise AudioDeviceError("Balance changed; refresh before applying",
                               "audio_selection_conflict")
    loud = current["volume"]
    left = loud if balance <= 0 else round(loud * (100 - balance) / 100)
    right = loud if balance >= 0 else round(loud * (100 + balance) / 100)
    try:
        _run("set-sink-volume", current["name"], f"{left}%", f"{right}%")
        after = default_balance()
    except AudioDeviceError as exc:
        raise AudioDeviceError("Balance may have changed; refresh and inspect",
                               "audio_verification_failed", may_have_changed=True) from exc
    if not after["available"] or abs(after["balance"] - balance) > 2:
        raise AudioDeviceError("Balance could not be verified",
                               "audio_verification_failed", may_have_changed=True)
    return after


def peak_fraction(chunk: bytes) -> float:
    """Loudest sample of a signed 16-bit little-endian mono chunk, 0.0 .. 1.0."""
    import array
    import sys
    samples = array.array("h")
    samples.frombytes(chunk[: len(chunk) // 2 * 2])
    if sys.byteorder != "little":
        samples.byteswap()
    if not samples:
        return 0.0
    return min(1.0, max(abs(sample) for sample in samples) / 32768.0)


def invalid(error: AudioDeviceError) -> dict[str, Any]:
    return {"api_version": API_VERSION, "ok": False, "backend": "pactl",
            "may_have_changed": error.may_have_changed,
            "error": {"code": error.code, "message": str(error)}}
