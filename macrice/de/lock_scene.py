"""XP-Welcome-style lock scene for the Luna rice: original art, real account.

swaylock owns the lock (ext-session-lock), the keyboard and the password; it
is never replaced here. What this module adds is only the *picture* swaylock
shows behind its own indicator ring: a per-output PNG with the real account
display name and avatar (or a generated original silhouette), an honest static
state line, and the key hints. The ring is placed over the avatar so that the
live states (typing, "Verifying", "Wrong", "Caps Lock") are swaylock's own
truthful ones. No password, PAM or unlock logic exists in this file.

The scene is data (``resources/luna_lock_scene.json``, version 1, strictly
validated). Every failure path returns ``None`` and the caller keeps the plain
static Luna backdrop, so styling can never stop the screen from locking.
"""

from __future__ import annotations

import hashlib
import io
import json
import math
import os
import pwd
import re
import stat
import subprocess
import unicodedata
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path

SCENE_FILE = Path(__file__).resolve().parent / "resources" / "luna_lock_scene.json"
MERIDIAN_SCENE_FILE = Path(__file__).resolve().parent / "resources" / "meridian_lock_scene.json"
_WALLPAPER_DIRS = (
    Path(__file__).resolve().parents[2] / "assets" / "wallpapers",
    Path("/usr/share/ricebowl/assets/wallpapers"),
)
MAX_SCENE_BYTES = 8192
MAX_AVATAR_BYTES = 1024 * 1024
MAX_AVATAR_EDGE = 4096
MAX_IMAGE_PIXELS = 24_000_000
MAX_NAME_CHARS = 48
ACCOUNTS_ICONS = Path("/var/lib/AccountsService/icons")
_HEX = re.compile(r"[0-9a-f]{6}\Z")
_SAFE_OUTPUT = re.compile(r"[A-Za-z0-9_.-]{1,80}\Z")  # no ':' (swaylock output:path)
_FONT_FALLBACKS = {
    True: ("/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
           "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
    False: ("/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
}

_COLOR_KEYS = ("field", "glow", "top_band", "top_edge", "bottom_band", "bottom_edge",
               "divider", "text", "text_shadow", "muted", "avatar_placeholder",
               "avatar_figure", "wordmark_bowl", "wordmark_rice", "halo")
_LAYOUT_RANGES = {
    "top_band": (0.0, 0.3), "bottom_band": (0.0, 0.3), "ring_radius": (0.03, 0.2),
    "ring_min": (24, 200), "ring_max": (24, 400), "ring_thickness_ratio": (0.04, 0.25),
    "divider_x": (0.3, 0.7), "tile_offset": (0.0, 0.2), "name_size": (0.01, 0.08),
    "state_size": (0.01, 0.06), "hint_size": (0.01, 0.05), "wordmark_size": (0.01, 0.12),
    "wordmark_bowl": (0.02, 0.25),
}
_STRING_KEYS = ("state", "prompt", "left", "footer", "name_fallback")


class SceneError(ValueError):
    """The scene file or an input to it is not acceptable."""


@dataclass(frozen=True)
class Scene:
    colors: dict[str, tuple[int, int, int]]
    layout: dict[str, float]
    strings: dict[str, str]


@dataclass(frozen=True)
class Identity:
    name: str
    avatar_source: str  # "face", "accountsservice" or "generated"


@dataclass(frozen=True)
class OutputPlan:
    name: str
    logical: tuple[int, int]
    scale: float


@dataclass(frozen=True)
class LockScene:
    """What the swaylock argv needs: per-output images and the indicator geometry."""
    images: tuple[tuple[str, Path], ...]
    radius: int
    thickness: int
    center: tuple[int, int] | None  # logical px; None = swaylock's own screen centre
    layout: str                     # "split" or "centered"
    identity: Identity


def load_scene(path: Path = SCENE_FILE) -> Scene:
    """Parse and validate the scene data; raises SceneError on anything unexpected."""
    try:
        info = path.lstat()
        if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_SCENE_BYTES:
            raise SceneError("scene file is not a bounded regular file")
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise SceneError(f"scene file unreadable: {exc}") from exc
    if not isinstance(raw, dict) or raw.get("version") != 1:
        raise SceneError("unsupported scene version")
    colors_raw, layout_raw, strings_raw = (raw.get("colors"), raw.get("layout"),
                                           raw.get("strings"))
    if not all(isinstance(item, dict) for item in (colors_raw, layout_raw, strings_raw)):
        raise SceneError("scene sections missing")
    if set(colors_raw) != set(_COLOR_KEYS):
        raise SceneError("scene colours must be exactly the supported keys")
    colors = {}
    for key in _COLOR_KEYS:
        value = colors_raw[key]
        if not isinstance(value, str) or not _HEX.fullmatch(value):
            raise SceneError(f"invalid colour {key}")
        colors[key] = (int(value[0:2], 16), int(value[2:4], 16), int(value[4:6], 16))
    if set(layout_raw) != set(_LAYOUT_RANGES):
        raise SceneError("scene layout must be exactly the supported keys")
    layout = {}
    for key, (low, high) in _LAYOUT_RANGES.items():
        value = layout_raw[key]
        if (isinstance(value, bool) or not isinstance(value, (int, float))
                or not low <= value <= high):
            raise SceneError(f"layout value out of range: {key}")
        layout[key] = float(value)
    if layout["ring_min"] > layout["ring_max"]:
        raise SceneError("ring_min exceeds ring_max")
    if set(strings_raw) != set(_STRING_KEYS):
        raise SceneError("scene strings must be exactly the supported keys")
    strings = {}
    for key in _STRING_KEYS:
        value = strings_raw[key]
        if not isinstance(value, str) or not 1 <= len(value) <= 120 or any(
                unicodedata.category(char).startswith("C") for char in value):
            raise SceneError(f"invalid string {key}")
        strings[key] = value
    return Scene(colors, layout, strings)


# ---------------------------------------------------------------- identity

def display_name(env: Mapping[str, str], fallback: str,
                 getpwuid: Callable[[int], pwd.struct_passwd] = pwd.getpwuid) -> str:
    """The account's real name (GECOS first field), else its login name, else *fallback*."""
    try:
        entry = getpwuid(os.getuid())
        raw = entry.pw_gecos.split(",", 1)[0].strip() or entry.pw_name
    except (KeyError, OSError):
        raw = env.get("USER", "")
    cleaned = "".join(char for char in raw if not unicodedata.category(char).startswith("C"))
    cleaned = " ".join(cleaned.split())
    return cleaned[:MAX_NAME_CHARS] if cleaned else fallback


def _open_regular(path: Path, owners: tuple[int, ...]) -> bytes | None:
    """Bounded no-follow read of a regular file owned by one of *owners*."""
    try:
        descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError:
        return None
    try:
        info = os.fstat(descriptor)
        if (not stat.S_ISREG(info.st_mode) or info.st_uid not in owners
                or not 0 < info.st_size <= MAX_AVATAR_BYTES):
            return None
        with os.fdopen(descriptor, "rb", closefd=False) as handle:
            data = handle.read(MAX_AVATAR_BYTES + 1)
        return data if len(data) <= MAX_AVATAR_BYTES else None
    except OSError:
        return None
    finally:
        os.close(descriptor)


def _avatar_candidates(env: Mapping[str, str], login: str) -> list[tuple[Path, str, tuple[int, ...]]]:
    home = env.get("HOME", "")
    mine = os.getuid()
    found: list[tuple[Path, str, tuple[int, ...]]] = []
    if home and os.path.isabs(home):
        found.append((Path(home) / ".face", "face", (mine,)))
        found.append((Path(home) / ".face.icon", "face", (mine,)))
    if _SAFE_OUTPUT.fullmatch(login):
        found.append((ACCOUNTS_ICONS / login, "accountsservice", (0, mine)))
    return found


def find_avatar(env: Mapping[str, str], login: str) -> tuple[bytes, str] | None:
    """Raw bytes and source of the first usable avatar file, else None.

    ``~/.face`` (and ``.face.icon``) must be a regular, non-symlink file owned
    by the user; the AccountsService icon must be owned by root or the user.
    """
    for path, source, owners in _avatar_candidates(env, login):
        data = _open_regular(path, owners)
        if data is not None:
            return data, source
    return None


def decode_avatar(data: bytes):
    """Decode PNG/JPEG avatar bytes into an RGBA image, or None if unacceptable."""
    try:
        from PIL import Image
        with Image.open(io.BytesIO(data), formats=("PNG", "JPEG")) as image:
            width, height = image.size
            if not (16 <= width <= MAX_AVATAR_EDGE and 16 <= height <= MAX_AVATAR_EDGE):
                return None
            if image.format == "JPEG":
                image.draft("RGB", (640, 640))  # decode a big photo at reduced size
            image.load()
            return image.convert("RGBA")
    except Exception:  # noqa: BLE001 - any decoder problem means "use the placeholder"
        return None


# ---------------------------------------------------------------- planning

def inventory(env: Mapping[str, str],
              runner: Callable[..., subprocess.CompletedProcess] = subprocess.run) -> tuple:
    """Enabled outputs from ``wlr-randr`` (read-only, 2 s cap so a lock is never held up)."""
    import shutil

    from . import wayland_displays
    binary = shutil.which("wlr-randr")
    if not binary or not env.get("WAYLAND_DISPLAY"):
        raise SceneError("no output inventory available")
    answer = runner([binary], env=dict(env), stdin=subprocess.DEVNULL, capture_output=True,
                    timeout=2, check=False)
    if answer.returncode or len(answer.stdout) > 64 * 1024:
        raise SceneError("wlr-randr did not answer")
    return wayland_displays.parse(answer.stdout.decode("utf-8"))


def plan_outputs(outputs: tuple) -> tuple[list[OutputPlan], str]:
    """Logical sizes per output and the layout kind (identical sizes -> "split")."""
    plans = []
    for output in outputs:
        from . import wayland_displays
        size = wayland_displays.logical_size(output.current_mode, output.scale, output.transform)
        if size is None or not _SAFE_OUTPUT.fullmatch(output.name):
            continue
        plans.append(OutputPlan(output.name, size, float(output.scale)))
    kind = "split" if plans and len({plan.logical for plan in plans}) == 1 else "centered"
    return plans, kind


def ring_geometry(scene: Scene, plans: list[OutputPlan], kind: str
                  ) -> tuple[int, int, tuple[int, int] | None]:
    """Indicator radius, thickness and (split layout only) centre in logical px."""
    layout = scene.layout
    smallest = min(plan.logical[1] for plan in plans)
    radius = int(min(layout["ring_max"], max(layout["ring_min"],
                                            round(layout["ring_radius"] * smallest))))
    thickness = max(3, round(radius * layout["ring_thickness_ratio"]))
    if kind != "split":
        return radius, thickness, None
    width, height = plans[0].logical
    center_x = round(width * layout["divider_x"] + width * layout["tile_offset"] + radius)
    return radius, thickness, (center_x, round(height / 2))


# ---------------------------------------------------------------- drawing

class _Fonts:
    """Resolve requested family via fontconfig, else Liberation Sans / DejaVu."""

    def __init__(self, runner: Callable[..., subprocess.CompletedProcess],
                 family: str = "Tahoma") -> None:
        self._runner = runner
        self._family = family
        self._paths: dict[bool, str | None] = {}

    def _path(self, bold: bool) -> str | None:
        if bold not in self._paths:
            candidates: list[str] = []
            try:
                query = f"{self._family}:bold" if bold else self._family
                answer = self._runner(
                    ["fc-match", "-f", "%{file}", query],
                    capture_output=True, text=True, timeout=2, check=False)
                if answer.returncode == 0 and answer.stdout.strip():
                    candidates.append(answer.stdout.strip())
            except (OSError, subprocess.SubprocessError):
                pass
            candidates.extend(_FONT_FALLBACKS[bold])
            self._paths[bold] = None
            for candidate in candidates:
                try:
                    info = os.stat(candidate)
                except OSError:
                    continue
                if stat.S_ISREG(info.st_mode) and info.st_size < 32 * 1024 * 1024:
                    self._paths[bold] = candidate
                    break
        return self._paths[bold]

    def get(self, bold: bool, size: float):
        from PIL import ImageFont
        size = max(8, round(size))
        path = self._path(bold)
        if path:
            try:
                return ImageFont.truetype(path, size)
            except OSError:
                pass
        try:
            return ImageFont.load_default(size)
        except TypeError:  # Pillow < 10.1 has a single bitmap size
            return ImageFont.load_default()


def _fit(text: str, font, limit: float) -> str:
    """*text* shortened with an ellipsis until it is at most *limit* pixels wide."""
    if font.getlength(text) <= limit:
        return text
    while len(text) > 1 and font.getlength(text + "…") > limit:
        text = text[:-1]
    return text.rstrip() + "…"


def _supersampled(size: tuple[int, int], paint: Callable, factor: int = 4):
    from PIL import Image, ImageDraw
    layer = Image.new("RGBA", (size[0] * factor, size[1] * factor), (0, 0, 0, 0))
    paint(ImageDraw.Draw(layer), factor)
    return layer.resize(size, Image.LANCZOS)


def _avatar_disc(diameter: int, scene: Scene, avatar):
    """Round avatar picture: the real image centre-cropped, or an original silhouette."""
    from PIL import Image, ImageDraw
    colors = scene.colors
    if avatar is not None:
        side = min(avatar.size)
        left, top = (avatar.width - side) // 2, (avatar.height - side) // 2
        picture = avatar.crop((left, top, left + side, top + side)).resize(
            (diameter, diameter), Image.LANCZOS)
    else:
        picture = Image.new("RGBA", (diameter, diameter), colors["avatar_placeholder"] + (255,))
        shade = Image.linear_gradient("L").resize((diameter, diameter))
        lighter = Image.new("RGBA", (diameter, diameter), (255, 255, 255, 255))
        picture = Image.composite(picture, lighter, shade.point(lambda v: 255 - v // 4))
        figure = _supersampled((diameter, diameter), lambda draw, k: (
            draw.ellipse((diameter * 0.34 * k, diameter * 0.18 * k, diameter * 0.66 * k,
                          diameter * 0.50 * k), fill=colors["avatar_figure"] + (255,)),
            draw.ellipse((diameter * 0.14 * k, diameter * 0.56 * k, diameter * 0.86 * k,
                          diameter * 1.20 * k), fill=colors["avatar_figure"] + (255,))))
        picture.alpha_composite(figure)
    mask = _supersampled((diameter, diameter), lambda draw, k: draw.ellipse(
        (0, 0, diameter * k - 1, diameter * k - 1), fill=(255, 255, 255, 255)))
    result = Image.new("RGBA", (diameter, diameter), (0, 0, 0, 0))
    result.paste(picture, (0, 0), mask.getchannel("A"))
    return result


def _wordmark_bowl(size: int, scene: Scene):
    """Original bowl-of-rice pictogram: a plain bowl with a heaped mound."""
    colors = scene.colors

    def paint(draw, k):
        unit, rim = size * k, 0.44
        draw.pieslice((unit * 0.22, unit * (rim - 0.36), unit * 0.78, unit * (rim + 0.36)),
                      180, 360, fill=colors["wordmark_rice"] + (255,))
        draw.pieslice((unit * 0.04, unit * (rim - 0.5), unit * 0.96, unit * (rim + 0.5)),
                      0, 180, fill=colors["wordmark_bowl"] + (255,))
        draw.rectangle((unit * 0.04, unit * (rim - 0.02), unit * 0.96, unit * (rim + 0.03)),
                       fill=colors["wordmark_bowl"] + (255,))
        draw.rectangle((unit * 0.32, unit * 0.9, unit * 0.68, unit * 0.97),
                       fill=colors["wordmark_bowl"] + (255,))
    return _supersampled((size, size), paint)


def render(scene: Scene, *, name: str, avatar, logical: tuple[int, int], factor: int,
           kind: str, radius: int, thickness: int, center: tuple[int, int] | None,
           translate: Callable[[str], str] = lambda text: text,
           runner: Callable[..., subprocess.CompletedProcess] = subprocess.run):
    """One output's backdrop at ``logical * factor`` pixels (a Pillow RGB image)."""
    from PIL import Image, ImageDraw
    colors, layout = scene.colors, scene.layout
    fonts = _Fonts(runner)
    width, height = logical[0] * factor, logical[1] * factor
    image = Image.new("RGB", (width, height), colors["field"])

    def px(value: float) -> int:  # logical units -> pixels
        return round(value * factor)

    glow = Image.radial_gradient("L").resize((px(logical[0] * 0.9), height))
    image.paste(Image.new("RGB", glow.size, colors["glow"]), (-px(logical[0] * 0.25), 0),
                glow.point(lambda value: max(0, 255 - value * 255 // 180) * 6 // 10))  # 0 at the rim
    draw = ImageDraw.Draw(image)
    top = round(height * layout["top_band"])
    bottom = round(height * (1 - layout["bottom_band"]))
    edge = max(2, px(2))
    draw.rectangle((0, 0, width, top), fill=colors["top_band"])
    draw.rectangle((0, top, width, top + edge), fill=colors["top_edge"])
    draw.rectangle((0, bottom, width, height), fill=colors["bottom_band"])
    draw.rectangle((0, bottom - edge, width, bottom), fill=colors["bottom_edge"])

    ring_x, ring_y = (center if center else (logical[0] // 2, logical[1] // 2))
    ring_x, ring_y = px(ring_x), px(ring_y)
    r_px, t_px = px(radius), px(thickness)
    # The avatar sits under swaylock's ring stroke so no gap shows between them.
    diameter = 2 * r_px - t_px
    disc = _avatar_disc(diameter, scene, avatar)
    halo = _supersampled((diameter + px(16), diameter + px(16)), lambda d, k: d.ellipse(
        (0, 0, (diameter + px(16)) * k - 1, (diameter + px(16)) * k - 1),
        fill=colors["halo"] + (46,)))
    image.paste(halo, (ring_x - halo.width // 2, ring_y - halo.height // 2), halo)
    image.paste(disc, (ring_x - diameter // 2, ring_y - diameter // 2), disc)

    heading = translate(scene.strings["state"])
    name_font = fonts.get(True, height * layout["name_size"])
    state_font = fonts.get(True, height * layout["state_size"])
    hint_font = fonts.get(False, height * layout["hint_size"])
    plain_font = fonts.get(False, height * layout["state_size"])
    shadow = colors["text_shadow"]

    def put(x: float, y: float, text: str, font, fill, anchor: str) -> None:
        draw.text((x + max(1, factor // 2 + 1), y + max(1, factor // 2 + 1)), text, font=font,
                  fill=shadow, anchor=anchor)
        draw.text((x, y), text, font=font, fill=fill, anchor=anchor)

    mark_font = fonts.get(True, height * layout["wordmark_size"])
    bowl_size = px(logical[1] * layout["wordmark_bowl"])
    bowl = _wordmark_bowl(bowl_size, scene)

    def wordmark(anchor_x: int, baseline: int, align: str) -> int:
        """Bowl pictogram + "RiceBowl"; *align* r = right edge at x, m = centred on x."""
        gap = px(logical[1] * 0.012)
        text_width = round(mark_font.getlength("RiceBowl"))
        total = bowl_size + gap + text_width
        left_edge = anchor_x - total if align == "r" else anchor_x - total // 2
        image.paste(bowl, (left_edge, baseline - bowl_size + px(logical[1] * 0.012)), bowl)
        put(left_edge + bowl_size + gap, baseline, "RiceBowl", mark_font, colors["text"], "ls")
        return total

    prompt = translate(scene.strings["prompt"])
    if kind == "split":
        text_x = ring_x + r_px + px(logical[0] * 0.018)
        limit = width - text_x - px(logical[0] * 0.03)
        label = _fit(name, name_font, limit)
        put(text_x, ring_y - px(logical[1] * 0.012), label, name_font, colors["text"], "ls")
        put(text_x, ring_y + px(logical[1] * 0.026), heading, state_font, colors["muted"], "ls")
        put(text_x, ring_y + px(logical[1] * 0.062), _fit(prompt, plain_font, limit),
            plain_font, colors["text"], "ls")
        divider_x = round(width * layout["divider_x"])
        fade = Image.linear_gradient("L").resize((1, bottom - top - edge * 4)).point(
            lambda value: 255 - abs(value - 128) * 2)
        strip = Image.new("RGB", (max(1, px(1.5)), fade.height), colors["divider"])
        image.paste(strip, (divider_x - strip.width // 2, top + edge * 2),
                    fade.resize(strip.size))
        left = divider_x - px(logical[0] * 0.03)
        mark_y = ring_y - px(logical[1] * 0.02)
        wordmark(left, mark_y, "r")
        put(left, mark_y + px(logical[1] * 0.045), translate(scene.strings["left"]),
            plain_font, colors["muted"], "rs")
    else:
        middle = width // 2
        label = _fit(name, name_font, width * 0.8)
        y = ring_y + r_px + px(logical[1] * 0.07)
        put(middle, y, label, name_font, colors["text"], "ms")
        put(middle, y + px(logical[1] * 0.04), heading, state_font, colors["muted"], "ms")
        put(middle, y + px(logical[1] * 0.077), _fit(prompt, plain_font, width * 0.8),
            plain_font, colors["text"], "ms")
        wordmark(middle, ring_y - r_px - px(logical[1] * 0.045), "m")
    footer = _fit(translate(scene.strings["footer"]), hint_font, width * 0.92)
    put(width * 0.04, (bottom + height) / 2, footer, hint_font, colors["text"], "lm")
    return image


# ---------------------------------------------------------------- files

def _private_dir(env: Mapping[str, str]) -> Path | None:
    raw = env.get("RICEBOWL_DE_SESSION_CONFIG", "")
    path = Path(raw)
    if not raw or not path.is_absolute() or not path.name.startswith("ricebowl-labwc-"):
        return None
    try:
        info = path.lstat()
    except OSError:
        return None
    if (not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid()
            or stat.S_IMODE(info.st_mode) & 0o077):
        return None
    return path


def _write_png(image, target: Path) -> None:
    temporary = target.with_name(f".{target.name}.tmp")
    temporary.unlink(missing_ok=True)
    with os.fdopen(os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                           0o600), "wb") as handle:
        image.save(handle, "PNG", compress_level=1)
    os.replace(temporary, target)


def _prune(folder: Path, keep: set[str], prefix: str = "luna-lock-scene-*.png") -> None:
    for old in folder.glob(prefix):
        if old.name not in keep:
            try:
                old.unlink()
            except OSError:
                pass


def _meridian_wallpaper_path(dark: bool) -> Path | None:
    filename = "meridian-night.jpg" if dark else "meridian-day.jpg"
    for root in _WALLPAPER_DIRS:
        candidate = root / filename
        try:
            info = candidate.lstat()
            if stat.S_ISREG(info.st_mode) and 0 < info.st_size <= 16 * 1024 * 1024:
                return candidate
        except OSError:
            continue
    return None


def _cover_blurred_wallpaper(width: int, height: int, dark: bool, blur_radius: float,
                             fallback_rgb: tuple[int, int, int]):
    """Load the Meridian wallpaper, scale-to-cover, blur, and apply a readable scrim."""
    from PIL import Image, ImageFilter
    source = _meridian_wallpaper_path(dark)
    if source is not None:
        try:
            with Image.open(source) as raw:
                img = raw.convert("RGB")
                sw, sh = img.size
                scale = max(width / max(1, sw), height / max(1, sh))
                nw, nh = max(width, round(sw * scale)), max(height, round(sh * scale))
                img = img.resize((nw, nh), Image.LANCZOS)
                left = (nw - width) // 2
                top = (nh - height) // 2
                img = img.crop((left, top, left + width, top + height))
                img = img.filter(ImageFilter.GaussianBlur(radius=blur_radius))
                scrim_alpha = 115 if dark else 88
                scrim = Image.new("RGBA", (width, height), (14, 18, 28, scrim_alpha))
                return Image.alpha_composite(img.convert("RGBA"), scrim).convert("RGB")
        except OSError:
            pass
    return Image.new("RGB", (width, height), fallback_rgb)


def meridian_field_geometry(logical: tuple[int, int], radius: int) -> dict[str, int]:
    """Logical-px geometry of the Meridian login field and the live ring inside it.
    The avatar sits above the name; the pill under the name is the password field and
    swaylock's own indicator ring is placed at its right end, so key presses, "Verifying"
    and "Wrong" show inside the field. Everything is derived from the output size only.
    """
    width, height = logical
    avatar_cy = round(height * 0.38)
    name_y = avatar_cy + radius + round(height * 0.055)
    pill_h = max(40, round(height * 0.058))
    pill_w = min(round(width * 0.9), max(240, min(340, round(width * 0.26))))
    pill_cy = name_y + round(height * 0.058)
    pill_x = width // 2 - pill_w // 2
    ring_r = pill_h // 2 - 5
    return {
        "avatar_cy": avatar_cy, "name_y": name_y, "pill_w": pill_w, "pill_h": pill_h,
        "pill_x": pill_x, "pill_cy": pill_cy, "ring_r": ring_r,
        "ring_thickness": max(2, round(ring_r * 0.16)),
        "ring_cx": pill_x + pill_w - pill_h // 2, "ring_cy": pill_cy,
    }
def render_meridian(scene: Scene, *, name: str, avatar, logical: tuple[int, int], factor: int,
                    radius: int, thickness: int, dark: bool = False,
                    field: dict[str, int] | None = None,
                    translate: Callable[[str], str] = lambda text: text,
                    runner: Callable[..., subprocess.CompletedProcess] = subprocess.run):
    """Render the Meridian lock backdrop: blurred wallpaper + centred avatar and user name.

    swaylock owns the lock and draws its own live input indicator ring centred over the
    avatar disc; no password, PAM or unlock logic lives here.
    """
    from PIL import ImageDraw
    colors, layout = scene.colors, scene.layout
    fonts = _Fonts(runner, family="Inter")
    width, height = logical[0] * factor, logical[1] * factor

    def px(value: float) -> int:
        return round(value * factor)

    image = _cover_blurred_wallpaper(
        width, height, dark, blur_radius=max(14.0, float(px(22))),
        fallback_rgb=colors["field"])
    draw = ImageDraw.Draw(image)

    ring_x, ring_y = width // 2, height // 2
    if field is not None:
        ring_y = px(field["avatar_cy"])
    r_px, t_px = px(radius), px(thickness)
    diameter = 2 * r_px - t_px
    disc = _avatar_disc(diameter, scene, avatar)
    halo = _supersampled((diameter + px(14), diameter + px(14)), lambda d, k: d.ellipse(
        (0, 0, (diameter + px(14)) * k - 1, (diameter + px(14)) * k - 1),
        fill=colors["halo"] + (54,)))
    image.paste(halo, (ring_x - halo.width // 2, ring_y - halo.height // 2), halo)
    image.paste(disc, (ring_x - diameter // 2, ring_y - diameter // 2), disc)

    name_font = fonts.get(True, height * layout["name_size"])
    state_font = fonts.get(False, height * layout["state_size"])
    hint_font = fonts.get(False, height * layout["hint_size"])
    shadow = colors["text_shadow"]

    def put(x: float, y: float, text: str, font, fill, anchor: str) -> None:
        offset = max(1, factor // 2 + 1)
        draw.text((x + offset, y + offset), text, font=font, fill=shadow, anchor=anchor)
        draw.text((x, y), text, font=font, fill=fill, anchor=anchor)

    label = _fit(name, name_font, width * 0.72)
    name_y = ring_y + r_px + px(logical[1] * 0.055)
    put(ring_x, name_y, label, name_font, colors["text"], "ms")
    if field is not None:
        pill_w, pill_h = px(field["pill_w"]), px(field["pill_h"])
        prompt = _fit(translate(scene.strings["state"]), state_font, pill_w * 0.62)
        pill_x, pill_y = px(field["pill_x"]), px(field["pill_cy"]) - pill_h // 2
        shape = _supersampled((pill_w, pill_h), lambda d, k: d.rounded_rectangle(
            (0, 0, pill_w * k - 1, pill_h * k - 1), radius=pill_h * k // 2,
            fill=(255, 255, 255, 70), outline=(255, 255, 255, 150), width=max(1, k)))
        image.paste(shape, (pill_x, pill_y), shape)
        put(pill_x + round(pill_h * 0.5), pill_y + pill_h // 2, prompt, state_font,
            colors["muted"], "lm")
        footer = _fit(translate(scene.strings["prompt"]), hint_font, width * 0.85)
        put(ring_x, height - px(logical[1] * 0.045), footer, hint_font, colors["muted"], "ms")
        return image
    prompt = _fit(translate(scene.strings["state"]), state_font, width * 0.72)
    prompt_y = name_y + px(logical[1] * 0.052)
    # A rounded, translucent field outline under the name, like the Big Sur login
    # field. It is only a visual cue: swaylock owns the real input and draws the ring.
    pill_w = min(width * 0.5, max(px(190), round(draw.textlength(prompt, font=state_font)) + px(56)))
    pill_h = round(height * 0.052)
    pill_x = ring_x - pill_w // 2
    pill_y = prompt_y - round(pill_h * 0.68)
    field = _supersampled((pill_w, pill_h), lambda d, k: d.rounded_rectangle(
        (0, 0, pill_w * k - 1, pill_h * k - 1), radius=pill_h * k // 2,
        fill=(255, 255, 255, 46), outline=(255, 255, 255, 92), width=max(1, k)))
    image.paste(field, (pill_x, pill_y), field)
    put(ring_x, prompt_y, prompt, state_font, colors["muted"], "ms")
    footer = _fit(translate(scene.strings["prompt"]), hint_font, width * 0.85)
    put(ring_x, height - px(logical[1] * 0.045), footer, hint_font, colors["muted"], "ms")
    return image


def prepare_meridian(env: Mapping[str, str], *,
                     outputs: Callable[[Mapping[str, str]], tuple] | None = None,
                     runner: Callable[..., subprocess.CompletedProcess] = subprocess.run,
                     scene_file: Path = MERIDIAN_SCENE_FILE) -> LockScene | None:
    """Render the Meridian blurred-wallpaper lock backdrops per active output; None on error."""
    try:
        from PIL import Image  # noqa: F401
        from . import meridian_appearance, ui_catalog
        scene = load_scene(scene_file)
        folder = _private_dir(env)
        if folder is None:
            return None
        if outputs is None:
            outputs = lambda environment: inventory(environment, runner)  # noqa: E731
        plans, _ = plan_outputs(outputs(env))
        if not plans or len(plans) > 8:
            return None
        radius, thickness, _ = ring_geometry(scene, plans, "centered")
        # With identical outputs the live ring moves into the password field; mixed sizes keep
        # the ring around the avatar, because swaylock takes one indicator position for all.
        uniform = len({plan.logical for plan in plans}) == 1
        field = meridian_field_geometry(plans[0].logical, radius) if uniform else None
        dark = meridian_appearance.prefers_dark(None, env)
        translate = ui_catalog.translate
        language = ui_catalog.language(env)
        try:
            login = pwd.getpwuid(os.getuid()).pw_name
        except KeyError:
            login = env.get("USER", "")
        name = display_name(env, translate(scene.strings["name_fallback"], language))
        found = find_avatar(env, login)
        avatar = decode_avatar(found[0]) if found else None
        identity = Identity(name, "generated" if avatar is None else found[1])
        avatar_key = hashlib.sha256(found[0]).hexdigest() if avatar is not None else "-"
        images: list[tuple[str, Path]] = []
        for plan in plans:
            factor = _factor(plan.scale, plan.logical)
            key = hashlib.sha256("|".join((
                "meridian-v2", "dark" if dark else "light", name, avatar_key, language,
                str(plan.logical), str(factor), str(radius), str(thickness), str(field),
                scene_file.read_text(encoding="utf-8"),
            )).encode()).hexdigest()[:20]
            target = folder / f"meridian-lock-scene-{key}.png"
            if not target.is_file() or target.is_symlink():
                picture = render_meridian(
                    scene, name=name, avatar=avatar, logical=plan.logical,
                    factor=factor, radius=radius, thickness=thickness, dark=dark, field=field,
                    translate=lambda text, _l=language: translate(text, _l),
                    runner=runner)
                _write_png(picture, target)
            images.append((plan.name, target))
        _prune(folder, {path.name for _, path in images}, prefix="meridian-lock-scene-*.png")
        if field is not None:
            return LockScene(tuple(images), field["ring_r"], field["ring_thickness"],
                             (field["ring_cx"], field["ring_cy"]), "field", identity)
        return LockScene(tuple(images), radius, thickness, None, "centered", identity)
    except Exception:  # noqa: BLE001 - styling must never block locking
        return None


def _factor(scale: float, logical: tuple[int, int]) -> int:
    factor = max(1, min(3, math.ceil(scale - 1e-6)))
    while factor > 1 and logical[0] * logical[1] * factor * factor > MAX_IMAGE_PIXELS:
        factor -= 1
    return factor


def prepare(env: Mapping[str, str], *,
            outputs: Callable[[Mapping[str, str]], tuple] | None = None,
            runner: Callable[..., subprocess.CompletedProcess] = subprocess.run,
            scene_file: Path = SCENE_FILE) -> LockScene | None:
    """Render the Luna welcome backdrops for every active output; None on any problem."""
    try:
        from PIL import Image  # noqa: F401 - declared dependency; absent -> static backdrop
        from . import ui_catalog
        scene = load_scene(scene_file)
        folder = _private_dir(env)
        if folder is None:
            return None
        if outputs is None:
            outputs = lambda environment: inventory(environment, runner)  # noqa: E731
        plans, kind = plan_outputs(outputs(env))
        if not plans or len(plans) > 8:
            return None
        radius, thickness, center = ring_geometry(scene, plans, kind)
        translate = ui_catalog.translate
        language = ui_catalog.language(env)
        login = ""
        try:
            login = pwd.getpwuid(os.getuid()).pw_name
        except KeyError:
            login = env.get("USER", "")
        name = display_name(env, translate(scene.strings["name_fallback"], language))
        found = find_avatar(env, login)
        avatar = decode_avatar(found[0]) if found else None
        identity = Identity(name, "generated" if avatar is None else found[1])
        avatar_key = hashlib.sha256(found[0]).hexdigest() if avatar is not None else "-"
        images: list[tuple[str, Path]] = []
        for plan in plans:
            factor = _factor(plan.scale, plan.logical)
            key = hashlib.sha256("|".join((
                name, avatar_key, language, kind, str(plan.logical), str(factor), str(radius),
                str(thickness), str(center), scene_file.read_text(encoding="utf-8"),
            )).encode()).hexdigest()[:20]
            target = folder / f"luna-lock-scene-{key}.png"
            if not target.is_file() or target.is_symlink():
                picture = render(scene, name=name, avatar=avatar, logical=plan.logical,
                                 factor=factor, kind=kind, radius=radius, thickness=thickness,
                                 center=center,
                                 translate=lambda text, _l=language: translate(text, _l),
                                 runner=runner)
                _write_png(picture, target)
            images.append((plan.name, target))
        _prune(folder, {path.name for _, path in images})
        return LockScene(tuple(images), radius, thickness, center, kind, identity)
    except Exception:  # noqa: BLE001 - styling must never block locking
        return None
