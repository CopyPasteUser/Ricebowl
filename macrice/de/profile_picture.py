"""The user's profile picture: ``~/.face``, which the Meridian lock screen already shows.

Only a verified PNG/JPEG becomes the picture. It is cropped to a square, scaled
down and re-encoded, so the stored file is never the untrusted original.
"""
from __future__ import annotations

import io
import os
import tempfile
from pathlib import Path
from typing import Mapping

from . import lock_scene

SIZE = 256
MAX_SOURCE_BYTES = 24 * 1024 * 1024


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
            os.chmod(temporary, 0o600)
            os.replace(temporary, target)
        except BaseException:
            Path(temporary).unlink(missing_ok=True)
            raise
    except OSError as exc:
        raise PictureError(f"Could not save the picture: {exc}") from exc
    return target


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


def current_picture(env: Mapping[str, str], login: str) -> tuple[bytes, str] | None:
    """Raw PNG/JPEG bytes and source name of the picture the lock screen would use."""
    return lock_scene.find_avatar(env, login)
