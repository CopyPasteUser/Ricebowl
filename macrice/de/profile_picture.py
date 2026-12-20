"""The user's profile picture: ``~/.face``, which the Meridian lock screen already shows.

Only a verified PNG/JPEG becomes the picture. It is cropped to a square, scaled
down and re-encoded, so the stored file is never the untrusted original.
"""
from __future__ import annotations

import io
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Mapping

from . import lock_scene

SIZE = 256
MAX_SOURCE_BYTES = 24 * 1024 * 1024
PRESET_DIRS = (
    Path(__file__).resolve().parents[2] / "assets" / "avatars",
    Path("/usr/lib/ricebowl-wayland/assets/avatars"),
)


def list_presets() -> list[dict[str, str]]:
    """Return bundled original avatar presets sorted by label."""
    for directory in PRESET_DIRS:
        if directory.is_dir():
            items = []
            for path in sorted(directory.glob("*.png")):
                if path.is_file() and not path.is_symlink():
                    items.append({
                        "id": path.stem,
                        "label": path.stem.replace("-", " ").title(),
                        "path": str(path),
                    })
            if items:
                return items
    return []


def _sync_accounts_service(env: Mapping[str, str], icon_path: str) -> None:
    """Best-effort AccountsService icon sync when editing the real user's HOME."""
    if env.get("RICEBOWL_TEST_NO_DBUS") == "1" or os.environ.get("RICEBOWL_TEST_NO_DBUS") == "1":
        return
    home = env.get("HOME", "")
    if not home or Path(home) != Path.home():
        return
    busctl = shutil.which("busctl")
    if not busctl:
        return
    try:
        subprocess.run(
            [
                busctl,
                "call",
                "org.freedesktop.Accounts",
                f"/org/freedesktop/Accounts/User{os.getuid()}",
                "org.freedesktop.Accounts.User",
                "SetIconFile",
                "s",
                icon_path,
            ],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=2,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        pass


class PictureError(ValueError):
    """The picture was refused; the message is shown to the user."""


def face_path(env: Mapping[str, str]) -> Path:
    home = env.get("HOME", "")
    if not home or not os.path.isabs(home):
        raise PictureError("Your home folder is not known")
    return Path(home) / ".face"


def set_picture(env: Mapping[str, str], source: str | Path) -> Path:
    from PIL import Image

    target = face_path(env)
    path = Path(source)
    try:
        if not path.is_absolute() or not path.is_file():
            raise PictureError("Choose an image file")
        if path.stat().st_size > MAX_SOURCE_BYTES:
            raise PictureError("That image is larger than 24 MB")
        with Image.open(path, formats=("PNG", "JPEG", "WEBP")) as image:
            if image.width < 16 or image.height < 16:
                raise PictureError("That image is too small")
            if image.format == "JPEG":
                image.draft("RGB", (SIZE * 2, SIZE * 2))
            image.load()
            picture = image.convert("RGBA")
    except PictureError:
        raise
    except Exception as exc:  # noqa: BLE001 - any decoder problem is "not a usable picture"
        raise PictureError("That file is not a usable PNG, JPEG or WebP image") from exc
    side = min(picture.size)
    left, top = (picture.width - side) // 2, (picture.height - side) // 2
    picture = picture.crop((left, top, left + side, top + side)).resize(
        (SIZE, SIZE), Image.LANCZOS)
    buffer = io.BytesIO()
    picture.save(buffer, "PNG", optimize=True)
    try:
        if target.is_symlink():
            raise PictureError("~/.face is a link; remove it first")
        fd, temporary = tempfile.mkstemp(dir=target.parent, prefix=".face-")
        try:
            with os.fdopen(fd, "wb") as stream:
                stream.write(buffer.getvalue())
            os.chmod(temporary, 0o644)
            os.replace(temporary, target)
        except BaseException:
            Path(temporary).unlink(missing_ok=True)
            raise
    except OSError as exc:
        raise PictureError(f"Could not save the picture: {exc}") from exc
    _sync_accounts_service(env, str(target))
    return target


def set_preset(env: Mapping[str, str], preset_id: str) -> Path:
    """Apply one of the bundled original avatar presets."""
    for item in list_presets():
        if item["id"] == preset_id:
            return set_picture(env, item["path"])
    raise PictureError(f"Unknown avatar preset: {preset_id}")


def remove_picture(env: Mapping[str, str]) -> None:
    target = face_path(env)
    if target.is_symlink():
        raise PictureError("~/.face is a link; remove it first")
    try:
        target.unlink()
    except FileNotFoundError:
        pass
    except OSError as exc:
        raise PictureError(f"Could not remove the picture: {exc}") from exc
    _sync_accounts_service(env, "")


def current_picture(env: Mapping[str, str], login: str) -> tuple[bytes, str] | None:
    """Raw PNG/JPEG bytes and source name of the picture the lock screen would use."""
    return lock_scene.find_avatar(env, login)


def pixbuf(env: Mapping[str, str], login: str, size: int, *, round_: bool = True):
    """The one loader for the user's picture as a ``GdkPixbuf`` (or None).

    Same source order as the lock screen (``~/.face``, then the
    AccountsService icon), so every settings surface shows the picture the
    user actually set. None when no usable picture exists.
    """
    found = current_picture(env, login)
    if found is None:
        return None
    try:
        import io
        from PIL import Image, ImageDraw
        from gi.repository import GdkPixbuf
        face = lock_scene.decode_avatar(found[0])
        if face is None:
            return None
        side = min(face.size)
        left, top = (face.width - side) // 2, (face.height - side) // 2
        face = face.crop((left, top, left + side, top + side)).resize(
            (size, size), Image.LANCZOS)
        if round_:
            mask = Image.new("L", (size * 4, size * 4), 0)
            ImageDraw.Draw(mask).ellipse((0, 0, size * 4 - 1, size * 4 - 1), fill=255)
            face.putalpha(mask.resize((size, size), Image.LANCZOS))
        data = io.BytesIO()
        face.save(data, "PNG")
        loader = GdkPixbuf.PixbufLoader()
        loader.write(data.getvalue())
        loader.close()
        return loader.get_pixbuf()
    except Exception:  # noqa: BLE001 - unreadable picture: caller shows its fallback
        return None
