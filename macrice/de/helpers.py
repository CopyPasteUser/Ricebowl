"""One validated, data-first mapping for the helper programs the Luna session starts.

The terminal, the application launcher and the "open this file or folder"
opener used to be bound by name in many places (hotkeys, labwc menus, Waybar,
the password terminal, the removable-drive balloon, the native shell). They now
all read ``resources/helpers.json`` (the same file the Rust shell embeds):

* a built-in, ordered chain of candidates per helper id; the first candidate
  whose executable exists wins, so a host with ``foot`` and ``fuzzel`` behaves
  exactly as before and a host without them falls through ``xdg-terminal-exec``,
  ``x-terminal-emulator`` and other real alternatives;
* an optional user file ``~/.config/ricebowl/helpers.json`` that either picks a
  built-in candidate (``{"use": "kitty"}``) or gives an argv array. It is parsed
  with a strict schema and rejected as a whole when anything is off;
* an optional rice SUGGESTION of a built-in candidate id (never a command),
  weaker than the user file.

Nothing here ever runs a shell: commands are argv arrays, the only placeholders
are the allowlisted whole-element tokens ``{command}`` (spliced, last element)
and ``{target}`` (one value), and an executable that does not exist is reported
as unavailable with a reason instead of being started. The Rust shell
(``components/riceplate-wayland/src/helpers.rs``) implements the same rules and
is tested against the same conformance fixture.
"""
from __future__ import annotations

import json
import os
import re
import shlex
import shutil
import stat
import subprocess
import sys
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any

from . import session_text

TABLE_PATH = Path(__file__).resolve().parent / "resources" / "helpers.json"
CONFIG_VERSION = 1
MAX_CONFIG_BYTES = 16 * 1024
MAX_ARGV = 24
MAX_ELEMENT = 256
MAX_PATH = 1024
MAX_COMMAND_WORDS = 64
PLACEHOLDERS = {"command": "list", "target": "scalar"}
# Interpreters and privilege wrappers are refused as executables: an argv array
# that starts with one is a shell string in disguise. A real program is meant.
DENIED_EXECUTABLES = frozenset((
    "sh", "bash", "dash", "zsh", "fish", "ksh", "csh", "tcsh", "ash", "busybox", "env",
    "xargs", "nohup", "setsid", "script", "sudo", "doas", "su", "pkexec", "eval", "exec",
    "python", "python2", "python3", "perl", "ruby", "node", "nodejs", "lua", "php",
))
_BARE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._+-]{0,63}")
_ID = re.compile(r"[a-z][a-z0-9-]{0,31}")
_SCHEME = re.compile(r"[A-Za-z][A-Za-z0-9+.-]{1,31}:")
STUB_COMMAND = "ricebowl de helper --helper-id {}"
# The foot terminal starts through the per-rice terminal skin (plain foot when the skin is off).
TERMINAL_SKIN_COMMAND = "ricebowl de terminal"


class HelperError(ValueError):
    """A malformed table, user file or request; the message says what is wrong."""


@dataclass(frozen=True)
class Resolution:
    helper: str
    state: str                      # "ok" or "unavailable"
    argv: tuple[str, ...] = ()
    exec_argv: tuple[str, ...] = ()
    source: str = ""               # "override" | "suggestion" | "default" | ""
    candidate: str = ""
    reason: str = ""               # English msgid/template text when unavailable
    notes: tuple[str, ...] = field(default_factory=tuple)

    @property
    def ok(self) -> bool:
        return self.state == "ok"

    def as_dict(self) -> dict[str, Any]:
        return {"helper": self.helper, "state": self.state, "argv": list(self.argv),
                "exec": list(self.exec_argv), "source": self.source,
                "candidate": self.candidate, "reason": self.reason,
                "notes": list(self.notes)}


# --- argv validation (shared by the built-in table and the user file) ---------

def _check_executable(name: str) -> None:
    if _BARE.fullmatch(name):
        base = name
    elif name.startswith("/") and len(name) <= MAX_PATH:
        parts = name.split("/")[1:]
        if (not all(parts) or any(part in (".", "..") for part in parts)
                or any(ord(char) < 32 or ord(char) == 127 for char in name)):
            raise HelperError(f"executable path {name!r} is not a clean absolute path")
        base = parts[-1]
    else:
        raise HelperError(f"executable {name!r} must be a plain program name or an absolute path")
    if base in DENIED_EXECUTABLES:
        raise HelperError(f"{base!r} is a shell, interpreter or privilege wrapper and is not allowed")


def validate_argv(argv: Any, *, allow: tuple[str, ...] = (), require: tuple[str, ...] = (),
                  label: str = "argv") -> tuple[str, ...]:
    """The strict argv rules; returns the argv as a tuple or raises HelperError."""
    if type(argv) is not list or not 1 <= len(argv) <= MAX_ARGV:
        raise HelperError(f"{label} must be a list of 1 to {MAX_ARGV} strings")
    seen: list[str] = []
    for index, item in enumerate(argv):
        if type(item) is not str or not 1 <= len(item) <= MAX_ELEMENT:
            raise HelperError(f"{label}[{index}] must be a string of 1 to {MAX_ELEMENT} characters")
        if any(ord(char) < 32 or ord(char) == 127 for char in item):
            raise HelperError(f"{label}[{index}] contains a control character")
        if item.startswith("{") and item.endswith("}") and item[1:-1] in PLACEHOLDERS:
            name = item[1:-1]
            if name not in allow:
                raise HelperError(f"{label}[{index}]: placeholder {item} is not allowed here")
            if index == 0:
                raise HelperError(f"{label}[0] must be a program, not a placeholder")
            if name in seen:
                raise HelperError(f"{label}: placeholder {item} may appear only once")
            if PLACEHOLDERS[name] == "list" and index != len(argv) - 1:
                raise HelperError(f"{label}: {item} must be the last element")
            seen.append(name)
        elif "{" in item or "}" in item:
            raise HelperError(f"{label}[{index}]: only the whole-element placeholders "
                              f"{', '.join('{' + name + '}' for name in allow) or '(none)'} are allowed")
    _check_executable(argv[0])
    missing = [name for name in require if name not in seen]
    if missing:
        raise HelperError(f"{label} must contain {{{missing[0]}}}")
    return tuple(argv)


def expand(template: tuple[str, ...], **values: Any) -> list[str]:
    """Fill the whole-element placeholders; a bad value raises, nothing is quoted."""
    out: list[str] = []
    for item in template:
        if item.startswith("{") and item.endswith("}") and item[1:-1] in PLACEHOLDERS:
            name = item[1:-1]
            if name not in values:
                raise HelperError(f"no value for {item}")
            value = values[name]
            if PLACEHOLDERS[name] == "list":
                if (type(value) not in (list, tuple) or not 1 <= len(value) <= MAX_COMMAND_WORDS
                        or any(type(word) is not str or not word or "\0" in word for word in value)
                        or value[0].startswith("-")):
                    raise HelperError("the command to run is not a clean argv list")
                out.extend(value)
            else:
                if (type(value) is not str or not value or "\0" in value or len(value) > 4096
                        or not (value.startswith("/") or _SCHEME.match(value))):
                    raise HelperError("the target must be an absolute path or a URI")
                out.append(value)
        else:
            out.append(item)
    return out


# --- the built-in table -------------------------------------------------------

@dataclass(frozen=True)
class Candidate:
    id: str
    argv: tuple[str, ...]
    exec_argv: tuple[str, ...] = ()


@dataclass(frozen=True)
class HelperSpec:
    id: str
    label: str
    overridable: bool
    forms: Mapping[str, Mapping[str, tuple[str, ...]]]
    candidates: tuple[Candidate, ...]


@dataclass(frozen=True)
class Table:
    helpers: Mapping[str, HelperSpec]
    fixed: Mapping[str, Mapping[str, str]]
    roles: Mapping[str, Mapping[str, Any]]


def _no_duplicates(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key, value in pairs:
        if key in out:
            raise HelperError(f"duplicate key {key!r}")
        out[key] = value
    return out


def _strict(obj: Any, keys: set[str], where: str, optional: tuple[str, ...] = ()) -> dict[str, Any]:
    if type(obj) is not dict:
        raise HelperError(f"{where} must be an object")
    unknown = set(obj) - keys - set(optional)
    absent = keys - set(obj)
    if unknown or absent:
        raise HelperError(f"{where}: unexpected {sorted(unknown)} / missing {sorted(absent)}")
    return obj


def parse_table(text: str) -> Table:
    try:
        data = json.loads(text, object_pairs_hook=_no_duplicates)
    except (ValueError, RecursionError) as exc:
        raise HelperError(f"helper table is not valid JSON: {exc}") from exc
    data = _strict(data, {"format", "version", "helpers", "fixed", "roles"}, "table")
    if data["format"] != "ricebowl-helpers" or data["version"] != CONFIG_VERSION:
        raise HelperError("unsupported helper table version")
    helpers: dict[str, HelperSpec] = {}
    for hid, raw in data["helpers"].items():
        if not _ID.fullmatch(hid):
            raise HelperError(f"bad helper id {hid!r}")
        raw = _strict(raw, {"label", "overridable", "forms", "candidates"}, hid)
        forms: dict[str, dict[str, tuple[str, ...]]] = {}
        for form, rules in raw["forms"].items():
            rules = _strict(rules, {"allow"}, f"{hid}.{form}", ("require",))
            forms[form] = {"allow": tuple(rules["allow"]), "require": tuple(rules.get("require", ()))}
        if "argv" not in forms or set(forms) - {"argv", "exec"}:
            raise HelperError(f"{hid}: forms must be argv and optionally exec")
        candidates: list[Candidate] = []
        for item in raw["candidates"]:
            item = _strict(item, {"id", "argv"}, f"{hid} candidate", ("exec",))
            if not _ID.fullmatch(item["id"]) or any(item["id"] == c.id for c in candidates):
                raise HelperError(f"{hid}: bad or duplicate candidate id {item['id']!r}")
            argv = validate_argv(item["argv"], label=f"{hid}.{item['id']}.argv",
                                 **{k: forms["argv"][k] for k in ("allow", "require")})
            run = ()
            if "exec" in forms:
                run = validate_argv(item["exec"], label=f"{hid}.{item['id']}.exec",
                                    **{k: forms["exec"][k] for k in ("allow", "require")})
            candidates.append(Candidate(item["id"], argv, run))
        if not candidates:
            raise HelperError(f"{hid}: no candidates")
        helpers[hid] = HelperSpec(hid, raw["label"], raw["overridable"] is True, forms,
                                  tuple(candidates))
    return Table(helpers, data["fixed"], data["roles"])


@lru_cache(maxsize=1)
def table() -> Table:
    return parse_table(TABLE_PATH.read_text(encoding="utf-8"))


# --- user file and rice suggestions ------------------------------------------

def config_path(env: Mapping[str, str] | None = None) -> Path:
    env = os.environ if env is None else env
    raw = env.get("XDG_CONFIG_HOME")
    base = Path(raw) if raw and os.path.isabs(raw) else Path(env.get("HOME") or Path.home()) / ".config"
    return base / "ricebowl" / "helpers.json"


@dataclass(frozen=True)
class Override:
    use: str | None = None
    argv: tuple[str, ...] = ()
    exec_argv: tuple[str, ...] = ()


def parse_config(text: str, spec_table: Table | None = None) -> dict[str, Override]:
    """Validate the user file as a whole: any problem rejects the whole file."""
    spec_table = spec_table or table()
    if len(text.encode("utf-8", "replace")) > MAX_CONFIG_BYTES:
        raise HelperError("helper file is larger than 16 KiB")
    try:
        data = json.loads(text, object_pairs_hook=_no_duplicates)
    except (ValueError, RecursionError) as exc:
        raise HelperError(f"helper file is not valid JSON: {exc}") from exc
    data = _strict(data, {"version", "helpers"}, "helper file")
    if type(data["version"]) is not int or isinstance(data["version"], bool) \
            or data["version"] != CONFIG_VERSION:
        raise HelperError("unsupported helper file version (expected 1)")
    if type(data["helpers"]) is not dict:
        raise HelperError("helpers must be an object")
    out: dict[str, Override] = {}
    for hid, raw in data["helpers"].items():
        spec = spec_table.helpers.get(hid)
        if spec is None:
            fixed = spec_table.fixed.get(hid)
            if fixed:
                raise HelperError(f"{hid} cannot be replaced: {fixed['reason']}")
            raise HelperError(f"unknown helper {hid!r}")
        if type(raw) is not dict:
            raise HelperError(f"{hid} must be an object")
        if "use" in raw:
            raw = _strict(raw, {"use"}, hid)
            if type(raw["use"]) is not str or not any(c.id == raw["use"] for c in spec.candidates):
                raise HelperError(f"{hid}: use must name one of "
                                  f"{', '.join(c.id for c in spec.candidates)}")
            out[hid] = Override(use=raw["use"])
            continue
        raw = _strict(raw, {"argv"}, hid, ("exec",))
        argv = validate_argv(raw["argv"], label=f"{hid}.argv",
                             **{k: spec.forms["argv"][k] for k in ("allow", "require")})
        run: tuple[str, ...] = ()
        if "exec" in spec.forms:
            if "exec" in raw:
                run = validate_argv(raw["exec"], label=f"{hid}.exec",
                                    **{k: spec.forms["exec"][k] for k in ("allow", "require")})
            else:  # documented default: <argv> -e {command}
                run = validate_argv([*argv, "-e", "{command}"], label=f"{hid}.exec",
                                    **{k: spec.forms["exec"][k] for k in ("allow", "require")})
        elif "exec" in raw:
            raise HelperError(f"{hid} has no run-a-command form")
        out[hid] = Override(argv=argv, exec_argv=run)
    return out


def load_config(env: Mapping[str, str] | None = None) -> tuple[dict[str, Override], str]:
    """(overrides, error). A missing file is fine; a bad one yields ({}, reason)."""
    path = config_path(env)
    try:
        info = path.lstat()
    except FileNotFoundError:
        return {}, ""
    except OSError as exc:
        return {}, f"cannot read {path.name}: {exc.strerror or exc}"
    if not stat.S_ISREG(info.st_mode):
        return {}, f"{path.name} is not a regular file"
    if info.st_uid != os.geteuid() or info.st_mode & 0o022:
        return {}, f"{path.name} must be owned by you and not writable by others"
    if info.st_size > MAX_CONFIG_BYTES:
        return {}, f"{path.name} is larger than 16 KiB"
    try:
        return parse_config(path.read_text(encoding="utf-8")), ""
    except (OSError, UnicodeDecodeError) as exc:
        return {}, f"cannot read {path.name}: {exc}"
    except HelperError as exc:
        return {}, str(exc)


def validate_suggestions(data: Any, spec_table: Table | None = None) -> dict[str, str]:
    """A rice may only name built-in candidate ids; any command text is rejected."""
    spec_table = spec_table or table()
    if type(data) is not dict:
        raise HelperError("helper suggestions must be an object of helper id to candidate id")
    out: dict[str, str] = {}
    for hid, cid in data.items():
        spec = spec_table.helpers.get(hid)
        if spec is None or not spec.overridable:
            raise HelperError(f"a rice cannot suggest for {hid!r}")
        if type(cid) is not str or not any(c.id == cid for c in spec.candidates):
            raise HelperError(f"{hid}: a rice may only suggest one of "
                              f"{', '.join(c.id for c in spec.candidates)}")
        out[hid] = cid
    return out


# --- resolution ---------------------------------------------------------------

def _exists(name: str, which: Callable[[str], str | None]) -> bool:
    if name.startswith("/"):
        return os.path.isfile(name) and os.access(name, os.X_OK)
    return bool(which(name))


def _unavailable_reason(spec: HelperSpec) -> str:
    tools = ", ".join(dict.fromkeys(c.argv[0] for c in spec.candidates))
    return f"{spec.label}: no supported program is installed (looked for: {tools})."


def resolve(helper: str, *, env: Mapping[str, str] | None = None,
            which: Callable[[str], str | None] | None = None,
            suggestions: Mapping[str, str] | None = None,
            config: tuple[dict[str, Override], str] | None = None) -> Resolution:
    spec = table().helpers.get(helper)
    if spec is None:
        raise HelperError(f"unknown helper {helper!r}")
    which = which or shutil.which
    overrides, config_error = load_config(env) if config is None else config
    notes: list[str] = []
    if config_error:
        notes.append(f"helpers.json ignored: {config_error}")

    def candidate_by_id(cid: str) -> Candidate | None:
        return next((c for c in spec.candidates if c.id == cid), None)

    override = overrides.get(helper)
    if override is not None:
        if override.use:
            chosen = candidate_by_id(override.use)
            argv = chosen.argv if chosen else ()
            run = chosen.exec_argv if chosen else ()
            cid = override.use
        else:
            argv, run, cid = override.argv, override.exec_argv, "custom"
        if argv and _exists(argv[0], which):
            return Resolution(helper, "ok", argv, run, "override", cid, notes=tuple(notes))
        notes.append(f"{spec.id} override ignored: "
                     f"{argv[0] if argv else override.use} was not found")
    suggested = (suggestions or {}).get(helper)
    if suggested:
        chosen = candidate_by_id(suggested)
        if chosen and _exists(chosen.argv[0], which):
            return Resolution(helper, "ok", chosen.argv, chosen.exec_argv, "suggestion",
                              chosen.id, notes=tuple(notes))
        notes.append(f"rice suggests {suggested}, which is not installed")
    for chosen in spec.candidates:
        if _exists(chosen.argv[0], which):
            return Resolution(helper, "ok", chosen.argv, chosen.exec_argv, "default",
                              chosen.id, notes=tuple(notes))
    return Resolution(helper, "unavailable", reason=_unavailable_reason(spec), notes=tuple(notes))


def resolve_all(**kwargs: Any) -> dict[str, Resolution]:
    return {hid: resolve(hid, **kwargs) for hid in table().helpers}


def command_string(argv: tuple[str, ...] | list[str]) -> str:
    """The argv as one POSIX-quoted string for labwc ``Execute`` and Waybar ``on-click``."""
    return shlex.join(argv)


def helper_command(helper: str, *, which: Callable[[str], str | None] | None = None,
                   env: Mapping[str, str] | None = None) -> str:
    """The command a menu, hotkey or panel button runs for a placeholder-free helper.

    An available helper is baked in as its real command. An unavailable one runs
    ``ricebowl de helper --helper-id <id>``, which re-checks at press time (an
    install after login works) and says why nothing started, never a silent no-op.
    """
    result = resolve(helper, env=env, which=which)
    if result.ok and helper == "terminal" and result.candidate == "foot":
        return TERMINAL_SKIN_COMMAND
    return command_string(result.argv) if result.ok else STUB_COMMAND.format(helper)


def known_commands(helper: str, *, env: Mapping[str, str] | None = None) -> set[str]:
    """Every command string this module may have written for ``helper`` on any host."""
    spec = table().helpers[helper]
    commands = {STUB_COMMAND.format(helper)}
    if helper == "terminal":
        commands.add(TERMINAL_SKIN_COMMAND)
    commands.update(command_string(c.argv) for c in spec.candidates
                    if not any("{" in word for word in c.argv))
    overrides, _error = load_config(env)
    mine = overrides.get(helper)
    if mine is not None and mine.argv and not any("{" in word for word in mine.argv):
        commands.add(command_string(mine.argv))
    return commands


def fixed_tools() -> dict[str, str]:
    """Helper programs the session needs with a fixed protocol: id -> executable."""
    return {hid: item["tool"] for hid, item in table().fixed.items()}


def label_text(helper: str, environ: Mapping[str, str] | None = None) -> str:
    return session_text.tr(table().helpers[helper].label, environ)


def reason_text(result: Resolution, environ: Mapping[str, str] | None = None) -> str:
    """The unavailable reason in the session language."""
    spec = table().helpers[result.helper]
    tools = ", ".join(dict.fromkeys(c.argv[0] for c in spec.candidates))
    return session_text.trf("No supported program is installed (looked for: {tools}).", environ,
                            tools=tools)


def snapshot(*, env: Mapping[str, str] | None = None,
             which: Callable[[str], str | None] | None = None) -> dict[str, Any]:
    """Read-only state of every helper, for ``ricebowl de helper`` and diagnostics."""
    overrides, error = load_config(env)
    rows = {hid: resolve(hid, env=env, which=which, config=(overrides, error)).as_dict()
            for hid in table().helpers}
    which = which or shutil.which
    fixed = {hid: {"tool": tool, "available": bool(which(tool))}
             for hid, tool in fixed_tools().items()}
    return {"helpers_version": CONFIG_VERSION, "config": str(config_path(env)),
            "config_error": error, "helpers": rows, "fixed": fixed}


def run(helper: str, *, env: Mapping[str, str] | None = None,
        which: Callable[[str], str | None] | None = None,
        notify: Callable[[str, str], object] | None = None,
        popen: Callable[..., Any] = subprocess.Popen) -> int:
    """Start a placeholder-free helper; tell the user why when that is impossible."""
    result = resolve(helper, env=env, which=which)
    if any("{" in word for word in table().helpers[helper].candidates[0].argv):
        raise HelperError(f"{helper} needs a target and cannot be started on its own")
    title = label_text(helper)
    if not result.ok:
        body = reason_text(result)
        print(f"RiceBowl: {result.reason}", file=sys.stderr)
        (notify or _balloon)(title, body)
        return 1
    try:
        popen(list(result.argv), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
              stderr=subprocess.DEVNULL, start_new_session=True)
    except OSError as exc:
        print(f"RiceBowl: {result.argv[0]} could not start: {exc.strerror or exc}", file=sys.stderr)
        (notify or _balloon)(title, session_text.trf("{program} could not be started.",
                                                      program=result.argv[0]))
        return 1
    return 0


def _balloon(title: str, body: str) -> object:
    from .capture import balloon
    return balloon(title, body, icon="dialog-warning", urgency="normal")


def open_target(target: str, *, env: Mapping[str, str] | None = None,
                which: Callable[[str], str | None] | None = None) -> list[str]:
    """argv that opens a path or URI with the user's opener; raises when none exists."""
    result = resolve("open", env=env, which=which)
    if not result.ok:
        raise HelperError(result.reason)
    return expand(result.argv, target=target)


def labwc_xml_commands(text: str, *, which: Callable[[str], str | None] | None = None,
                       env: Mapping[str, str] | None = None) -> str:
    """Swap the packaged ``foot``/``fuzzel`` Execute commands of rc.xml / menu.xml.

    Byte-identical when the defaults are installed (the command text is unchanged).
    """
    from xml.sax.saxutils import quoteattr
    for attrs, helper in ((("ricebowl de terminal", "foot"), "terminal"),
                          (("fuzzel",), "launcher")):
        for attr in attrs:
            old = f'command="{attr}"'
            if old in text:
                quoted = quoteattr(helper_command(helper, which=which, env=env))
                text = text.replace(old, f"command={quoted}")
    return text


def tool_names() -> tuple[str, ...]:
    """Every executable name the table can start (for diagnostics and PATH probes)."""
    names = [c.argv[0] for spec in table().helpers.values() for c in spec.candidates]
    names += list(fixed_tools().values())
    return tuple(dict.fromkeys(names))


def desktop_ids(role: str) -> tuple[str, ...]:
    return tuple(table().roles[role]["desktop_ids"])
