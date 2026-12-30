"""Live wallpapers: validation, stills, renderer choice and the native player."""
from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from ricebowl.de import live_wallpaper, rust_supervisor, wallpaper_galleries, wallpaper_prefs

HAVE_FFMPEG = bool(shutil.which("ffmpeg") and shutil.which("ffprobe"))
BOTH = {name: f"/usr/bin/{name}" for name in ("riceplate-native", "swaybg", "ffmpeg", "ffprobe")}


def make_clip(path: Path) -> Path:
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i",
                    "color=c=0x2060c0:s=64x36:r=10:d=0.5", str(path)], check=True, timeout=30)
    return path


class LiveWallpaperTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        env = mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": str(self.dir / "cfg"),
                                           "XDG_CACHE_HOME": str(self.dir / "cache"),
                                           "RICEBOWL_DE_RECIPE": "classic"})
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("RICEBOWL_WALLPAPER_BACKEND", None)

    def test_video_plays_only_where_the_native_renderer_and_ffmpeg_exist(self):
        still, video = Path("/p/still.jpg"), Path("/v/sea.mp4")

        def argv(tools, env=None):
            return rust_supervisor.wallpaper_command(tools.get, still, "fit", env or {}, video)

        self.assertEqual(argv(BOTH), ["/usr/bin/riceplate-native", "--wallpaper", "--image",
                                      str(still), "--mode", "fit", "--video", str(video)])
        for missing in ("ffmpeg", "ffprobe"):
            tools = {k: v for k, v in BOTH.items() if k != missing}
            self.assertNotIn("--video", argv(tools))
        self.assertEqual(argv(BOTH, {"RICEBOWL_WALLPAPER_BACKEND": "swaybg"}),
                         ["/usr/bin/swaybg", "--image", str(still), "--mode", "fit"])
        self.assertNotIn("--video", rust_supervisor.wallpaper_command(BOTH.get, still, "fit", {}))

    def test_python_supervisor_swaps_swaybg_for_the_native_player(self):
        swaybg = ["/usr/bin/swaybg", "--image", "/p/still.jpg", "--mode", "fill"]
        self.assertEqual(live_wallpaper.command(swaybg, None, BOTH.get, {}), swaybg)
        self.assertEqual(
            live_wallpaper.command(swaybg, Path("/v/a.gif"), BOTH.get, {}),
            ["/usr/bin/riceplate-native", "--wallpaper", "--image", "/p/still.jpg",
             "--mode", "fill", "--video", "/v/a.gif"])
        self.assertEqual(live_wallpaper.command(swaybg, Path("/v/a.gif"),
                                                {"swaybg": "/usr/bin/swaybg"}.get, {}), swaybg)

    def test_without_ffmpeg_a_video_is_refused_with_the_reason(self):
        clip = self.dir / "sea.mp4"
        clip.write_bytes(b"x" * 64)
        with mock.patch.object(live_wallpaper.shutil, "which", return_value=None), \
                self.assertRaisesRegex(ValueError, "Install the ffmpeg package"):
            wallpaper_prefs.save(clip)
        self.assertIsNone(wallpaper_prefs.load())

    @unittest.skipUnless(HAVE_FFMPEG, "ffmpeg is not installed")
    def test_video_and_gif_are_saved_with_a_still_for_everything_else(self):
        from PIL import Image
        default = wallpaper_prefs.bundled_wallpapers()[0][2]
        for name in ("sea.mp4", "it's 100%, rain.gif"):
            clip = make_clip(self.dir / name)
            wallpaper_prefs.save(clip, "fit")
            still, mode = wallpaper_prefs.resolve(default)
            self.assertEqual((wallpaper_prefs.video_for("classic"), mode), (clip.resolve(), "fit"))
            self.assertIsNone(wallpaper_prefs.video_for("xp-luna-columns"))
            with Image.open(still) as image:
                self.assertEqual(image.size, (64, 36))
                red, _green, blue = image.convert("RGB").getpixel((30, 18))
            self.assertGreater(blue, red)
            self.assertEqual(live_wallpaper.cached_poster(clip.resolve()), still)
        clip.unlink()
        self.assertEqual(wallpaper_prefs.resolve(default), (default, "fill"))
        self.assertIsNone(wallpaper_prefs.video_for("classic"))

    @unittest.skipUnless(HAVE_FFMPEG, "ffmpeg is not installed")
    def test_a_broken_video_is_refused_and_the_old_choice_stays(self):
        good = make_clip(self.dir / "good.mp4")
        wallpaper_prefs.save(good)
        bad = self.dir / "bad.mp4"
        bad.write_bytes(b"no video" * 20)
        playlist = self.dir / "list.mp4"
        playlist.write_text("#EXTM3U\n#EXTINF:1,\nhttp://127.0.0.1:9/a.ts\n", encoding="utf-8")
        for path in (bad, playlist):
            with self.assertRaisesRegex(ValueError, "cannot play"):
                wallpaper_prefs.save(path)
        self.assertEqual(wallpaper_prefs.video_for("classic"), good.resolve())
        self.assertEqual(list((self.dir / "cache/ricebowl/live-wallpaper").glob(".poster-*")), [])

    def test_videos_have_their_own_size_limit(self):
        clip = self.dir / "big.mp4"
        with clip.open("wb") as handle:
            handle.truncate(64 * 1024 * 1024)
        self.assertEqual(wallpaper_prefs._validate_image(clip), clip.resolve())
        picture = clip.rename(self.dir / "big.png")
        with self.assertRaisesRegex(ValueError, "32 MB"):
            wallpaper_prefs._validate_image(picture)
        empty = self.dir / "empty.webm"
        empty.touch()
        with self.assertRaises(ValueError):
            wallpaper_prefs._validate_image(empty)

    def test_galleries_list_videos(self):
        for name in ("a.png", "b.mp4", "c.GIF", "d.txt"):
            (self.dir / name).write_bytes(b"x")
        names = [Path(p).name for p in wallpaper_galleries.scan(str(self.dir)).pictures]
        self.assertEqual(names, ["a.png", "b.mp4", "c.GIF"])

    def test_live_reload_hands_the_video_to_the_native_renderer(self):
        clip = self.dir / "sea.mp4"
        still = self.dir / "still.jpg"
        still.write_bytes(b"x")
        with mock.patch.object(wallpaper_prefs, "for_recipe", return_value=(still, "fill")), \
                mock.patch.object(wallpaper_prefs, "video_for", return_value=clip) as video_for, \
                mock.patch.object(rust_supervisor, "shutil", SimpleNamespace(which=BOTH.get)), \
                mock.patch("ricebowl.de.wallpaper_tint.publish") as publish, \
                mock.patch.object(rust_supervisor, "_ok", side_effect=lambda payload: payload):
            reply = rust_supervisor._reload_wallpaper("classic", {})
        self.assertEqual(reply["command"]["argv"][-2:], ["--video", str(clip)])
        video_for.assert_called_once()
        publish.assert_called_once_with(still, {})  # the panel tint needs a picture


if __name__ == "__main__":
    unittest.main()
