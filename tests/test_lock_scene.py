"""Luna lock screen (XP Welcome style): scene data, account identity, rendering, argv.

The locker stays swaylock; these tests pin that only the *picture* and its
indicator geometry are added, that every problem falls back to the static
backdrop, and that nothing weakens the lock.
"""

from __future__ import annotations

import io
import json
import os
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from PIL import Image

from ricebowl.de import lock, lock_scene, recipes, session, ui_catalog
from ricebowl.de.wayland_displays import Output

ROOT = Path(__file__).resolve().parents[1]
LUNA = recipes.parse((ROOT / "examples/wayland/xp-luna-columns.json").read_bytes())


def output(name="eDP-1", mode="1366x768@60.000Hz", scale=1.0, transform="normal"):
    return Output(name, mode, (mode,), scale, (0, 0), None, transform)


def png_bytes(color=(200, 30, 30), size=(64, 64), fmt="PNG"):
    buffer = io.BytesIO()
    Image.new("RGB", size, color).save(buffer, fmt)
    return buffer.getvalue()


class SceneDataTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.good = json.loads(lock_scene.SCENE_FILE.read_text())

    def _write(self, data, name="scene.json"):
        path = self.tmp / name
        path.write_text(data if isinstance(data, str) else json.dumps(data))
        return path

    def test_shipped_scene_is_valid(self):
        scene = lock_scene.load_scene()
        self.assertEqual(set(scene.strings), set(lock_scene._STRING_KEYS))
        self.assertEqual(scene.colors["field"], (0x5a, 0x7e, 0xdc))

    def test_every_scene_string_has_german(self):
        for key, text in lock_scene.load_scene().strings.items():
            with self.subTest(key=key):
                self.assertNotEqual(ui_catalog.translate(text, "de"), text)

    def test_malformed_scenes_are_rejected(self):
        def mutated(change):
            data = json.loads(json.dumps(self.good))
            change(data)
            return data
        bad = {
            "version": mutated(lambda d: d.update(version=2)),
            "colour": mutated(lambda d: d["colors"].update(field="zzzzzz")),
            "colour3": mutated(lambda d: d["colors"].update(field="abc")),
            "extra colour": mutated(lambda d: d["colors"].update(sparkle="ffffff")),
            "missing colour": mutated(lambda d: d["colors"].pop("halo")),
            "range": mutated(lambda d: d["layout"].update(ring_radius=5)),
            "bool": mutated(lambda d: d["layout"].update(ring_radius=True)),
            "order": mutated(lambda d: d["layout"].update(ring_min=150, ring_max=60)),
            "extra layout": mutated(lambda d: d["layout"].update(shell="rm")),
            "control char": mutated(lambda d: d["strings"].update(state="a\x00b")),
            "empty string": mutated(lambda d: d["strings"].update(state="")),
            "section": mutated(lambda d: d.update(colors=[])),
        }
        for label, data in bad.items():
            with self.subTest(label=label):
                with self.assertRaises(lock_scene.SceneError):
                    lock_scene.load_scene(self._write(data))
        for label, raw in (("not json", "{nope"), ("array", "[]")):
            with self.subTest(label=label), self.assertRaises(lock_scene.SceneError):
                lock_scene.load_scene(self._write(raw))
        with self.assertRaises(lock_scene.SceneError):
            lock_scene.load_scene(self._write("{" + " " * 9000 + "}"))
        with self.assertRaises(lock_scene.SceneError):
            lock_scene.load_scene(self.tmp / "missing.json")
        link = self.tmp / "link.json"
        link.symlink_to(lock_scene.SCENE_FILE)
        with self.assertRaises(lock_scene.SceneError):
            lock_scene.load_scene(link)


class IdentityTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.home = Path(self._tmp.name)
        self.env = {"HOME": str(self.home), "USER": "ricer"}

    def _passwd(self, gecos, name="ricer"):
        return lambda _uid: mock.Mock(pw_gecos=gecos, pw_name=name)

    def test_real_name_is_the_first_gecos_field(self):
        self.assertEqual(lock_scene.display_name(
            self.env, "User", self._passwd("Rita Reis,Room 4,,")), "Rita Reis")

    def test_empty_gecos_falls_back_to_login_then_generic(self):
        self.assertEqual(lock_scene.display_name(self.env, "User", self._passwd(",,,")), "ricer")
        self.assertEqual(lock_scene.display_name(self.env, "User", self._passwd("", "")), "User")

    def test_missing_account_uses_environment_login(self):
        def gone(_uid):
            raise KeyError(_uid)
        self.assertEqual(lock_scene.display_name(self.env, "User", gone), "ricer")

    def test_control_characters_are_stripped_and_length_is_bounded(self):
        evil = "Ri\x1b[31mta‮  \n Reis" + "x" * 200
        name = lock_scene.display_name(self.env, "User", self._passwd(evil))
        self.assertLessEqual(len(name), lock_scene.MAX_NAME_CHARS)
        self.assertTrue(name.startswith("Ri[31mta Reis"))
        for char in name:
            self.assertFalse(char < " " or char == "‮")

    def test_regular_face_file_is_found_and_decoded(self):
        face = self.home / ".face"
        face.write_bytes(png_bytes())
        data, source = lock_scene.find_avatar(self.env, "ricer")
        self.assertEqual(source, "face")
        decoded = lock_scene.decode_avatar(data)
        self.assertEqual(decoded.size, (64, 64))
        self.assertEqual(decoded.getpixel((3, 3))[:3], (200, 30, 30))

    def test_jpeg_face_is_accepted(self):
        (self.home / ".face").write_bytes(png_bytes(fmt="JPEG"))
        found = lock_scene.find_avatar(self.env, "ricer")
        self.assertIsNotNone(lock_scene.decode_avatar(found[0]))

    def test_symlinked_oversize_empty_and_foreign_owned_faces_are_ignored(self):
        target = self.home / "real.png"
        target.write_bytes(png_bytes())
        (self.home / ".face").symlink_to(target)
        self.assertIsNone(lock_scene.find_avatar(self.env, "ricer"))
        (self.home / ".face").unlink()
        (self.home / ".face").write_bytes(b"")
        self.assertIsNone(lock_scene.find_avatar(self.env, "ricer"))
        (self.home / ".face").write_bytes(b"\0" * (lock_scene.MAX_AVATAR_BYTES + 1))
        self.assertIsNone(lock_scene.find_avatar(self.env, "ricer"))
        (self.home / ".face").write_bytes(png_bytes())
        with mock.patch.object(lock_scene.os, "getuid", return_value=os.getuid() + 1):
            self.assertIsNone(lock_scene.find_avatar(self.env, "ricer"))
        fifo = self.home / ".face.icon"
        os.mkfifo(fifo)
        (self.home / ".face").unlink()
        self.assertIsNone(lock_scene.find_avatar(self.env, "ricer"))

    def test_accountsservice_icon_is_a_second_source(self):
        icons = self.home / "icons"
        icons.mkdir()
        (icons / "ricer").write_bytes(png_bytes((10, 90, 200)))
        with mock.patch.object(lock_scene, "ACCOUNTS_ICONS", icons):
            data, source = lock_scene.find_avatar(self.env, "ricer")
        self.assertEqual(source, "accountsservice")
        # An unsafe login name never builds a path.
        with mock.patch.object(lock_scene, "ACCOUNTS_ICONS", icons):
            self.assertIsNone(lock_scene.find_avatar(self.env, "../ricer"))

    def test_undecodable_and_decompression_bomb_avatars_become_placeholders(self):
        self.assertIsNone(lock_scene.decode_avatar(b"GIF89a not a real image"))
        self.assertIsNone(lock_scene.decode_avatar(b"\x89PNG\r\n\x1a\ngarbage"))
        self.assertIsNone(lock_scene.decode_avatar(png_bytes(size=(8, 8))))
        huge = png_bytes(size=(lock_scene.MAX_AVATAR_EDGE + 1, 16))
        self.assertIsNone(lock_scene.decode_avatar(huge))


class PlanTests(unittest.TestCase):
    def setUp(self):
        self.scene = lock_scene.load_scene()

    def test_identical_outputs_use_the_split_layout(self):
        plans, kind = lock_scene.plan_outputs((output("A"), output("B")))
        self.assertEqual((kind, [p.logical for p in plans]), ("split", [(1366, 768)] * 2))

    def test_different_outputs_fall_back_to_the_centered_layout(self):
        plans, kind = lock_scene.plan_outputs(
            (output("A"), output("B", "2560x1440@60.000Hz")))
        self.assertEqual(kind, "centered")
        radius, _thickness, center = lock_scene.ring_geometry(self.scene, plans, kind)
        self.assertIsNone(center)
        self.assertEqual(radius, 65)  # from the smallest output so it fits on both

    def test_rotation_and_fractional_scale_change_the_logical_size(self):
        plans, _ = lock_scene.plan_outputs((
            output("R", "1366x768@60.000Hz", 1.0, "90"),
            output("H", "2560x1440@60.000Hz", 1.5)))
        self.assertEqual([p.logical for p in plans], [(768, 1366), (1707, 960)])

    def test_unsafe_output_names_are_skipped(self):
        plans, _ = lock_scene.plan_outputs((output("a:b"), output("eDP-1")))
        self.assertEqual([p.name for p in plans], ["eDP-1"])

    def test_ring_geometry_at_both_reference_sizes(self):
        for size, radius, centre in (((1366, 768), 65, (830, 384)),
                                     ((2560, 1440), 96, (1530, 720))):
            with self.subTest(size=size):
                plans = [lock_scene.OutputPlan("X", size, 1.0)]
                got = lock_scene.ring_geometry(self.scene, plans, "split")
                self.assertEqual((got[0], got[2]), (radius, centre))
                self.assertLess(got[2][0] + got[0], size[0])  # ring is on screen


class RenderTests(unittest.TestCase):
    def setUp(self):
        self.scene = lock_scene.load_scene()

    def _render(self, size=(1366, 768), factor=1, kind="split", name="Rita Reis", avatar=None):
        plans = [lock_scene.OutputPlan("X", size, 1.0)]
        radius, thickness, center = lock_scene.ring_geometry(self.scene, plans, kind)
        image = lock_scene.render(self.scene, name=name, avatar=avatar, logical=size,
                                  factor=factor, kind=kind, radius=radius,
                                  thickness=thickness, center=center)
        return image, radius, thickness, center or (size[0] // 2, size[1] // 2)

    def test_exact_pixel_sizes_at_the_reference_resolutions_and_scale(self):
        for size, factor in (((1366, 768), 1), ((2560, 1440), 1), ((1707, 960), 2)):
            with self.subTest(size=size, factor=factor):
                image, *_ = self._render(size, factor)
                self.assertEqual(image.size, (size[0] * factor, size[1] * factor))

    def test_real_avatar_sits_under_the_ring_and_placeholder_is_original(self):
        red = Image.new("RGBA", (80, 60), (200, 30, 30, 255))
        with_avatar, radius, _t, (cx, cy) = self._render(avatar=red)
        self.assertEqual(with_avatar.getpixel((cx, cy)), (200, 30, 30))
        outer = with_avatar.getpixel((cx + radius + 12, cy))
        self.assertNotEqual(outer, (200, 30, 30))
        placeholder, *_ = self._render()
        self.assertNotEqual(placeholder.getpixel((cx, cy)), (200, 30, 30))
        # Silhouette: light figure over a blue tile, not a blank disc.
        samples = {placeholder.getpixel((cx + dx, cy + dy))
                   for dx in range(-radius // 2, radius // 2, 6)
                   for dy in range(-radius // 2, radius // 2, 6)}
        self.assertGreater(len(samples), 6)

    def test_account_name_changes_the_picture_and_long_names_stay_on_screen(self):
        one, *_ = self._render(name="Al")
        two, *_ = self._render(name="Rita Reis")
        self.assertNotEqual(one.tobytes(), two.tobytes())
        for size in ((1366, 768), (2560, 1440)):
            for kind in ("split", "centered"):
                with self.subTest(size=size, kind=kind):
                    image, _r, _t, (cx, cy) = self._render(size, 1, kind, "W" * 48)
                    band = image.crop((0, cy - size[1] // 10, size[0], cy + size[1] // 10))
                    xs = [x for x in range(band.width) for y in range(0, band.height, 2)
                          if min(band.getpixel((x, y))) > 245]
                    self.assertTrue(xs)
                    self.assertLess(max(xs), size[0] * 0.985)

    def test_layout_adapts_between_small_and_large_screens(self):
        for size in ((1366, 768), (2560, 1440)):
            image, radius, _t, (cx, cy) = self._render(size)
            with self.subTest(size=size):
                # Name block right of the ring, wordmark left of the divider.
                right = image.crop((cx + radius, cy - 40, size[0], cy + 80))
                left = image.crop((0, cy - 60, size[0] // 2 - 10, cy + 60))
                for region in (right, left):
                    white = sum(1 for p in region.getdata() if min(p) > 240)
                    self.assertGreater(white, 200)
                self.assertGreaterEqual(radius, 48)
                self.assertLessEqual(radius * 2, size[1] * 0.25)

    def test_german_renders_without_error_and_differs(self):
        plans = [lock_scene.OutputPlan("X", (1366, 768), 1.0)]
        radius, thickness, center = lock_scene.ring_geometry(self.scene, plans, "split")
        args = dict(name="Rita", avatar=None, logical=(1366, 768), factor=1, kind="split",
                    radius=radius, thickness=thickness, center=center)
        english = lock_scene.render(self.scene, **args)
        german = lock_scene.render(
            self.scene, translate=lambda text: ui_catalog.translate(text, "de"), **args)
        self.assertNotEqual(english.tobytes(), german.tobytes())


class PrepareTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        root = Path(self._tmp.name)
        self.home = root / "home"
        self.home.mkdir()
        self.config = root / "ricebowl-labwc-test"
        self.config.mkdir(mode=0o700)
        self.env = {"HOME": str(self.home), "LANG": "en_US.UTF-8",
                    "RICEBOWL_DE_SESSION_CONFIG": str(self.config)}
        # Never pick up the host's real AccountsService icon for the current user.
        patcher = mock.patch.object(lock_scene, "ACCOUNTS_ICONS", root / "no-accounts-icons")
        patcher.start()
        self.addCleanup(patcher.stop)

    def _prepare(self, outputs=(output(),), **kw):
        return lock_scene.prepare(self.env, outputs=lambda _env: tuple(outputs), **kw)

    def test_private_owner_only_pngs_one_per_output(self):
        scene = self._prepare((output("A"), output("B")))
        self.assertEqual([name for name, _ in scene.images], ["A", "B"])
        self.assertEqual(scene.layout, "split")
        for _name, path in scene.images:
            self.assertEqual(path.parent, self.config)
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
            with Image.open(path) as image:
                self.assertEqual(image.size, (1366, 768))
        self.assertEqual(scene.identity.avatar_source, "generated")

    def test_cache_hit_avoids_rerender_and_stale_files_are_pruned(self):
        first = self._prepare()
        with mock.patch.object(lock_scene, "render", side_effect=AssertionError("re-rendered")):
            again = self._prepare()
        self.assertEqual(first.images, again.images)
        bigger = self._prepare((output("eDP-1", "2560x1440@60.000Hz"),))
        files = sorted(path.name for path in self.config.glob("luna-lock-scene-*.png"))
        self.assertEqual(files, [bigger.images[0][1].name])

    def test_face_changes_the_cache_key_and_is_reported(self):
        before = self._prepare()
        (self.home / ".face").write_bytes(png_bytes())
        after = self._prepare()
        self.assertNotEqual(before.images[0][1], after.images[0][1])
        self.assertEqual(after.identity.avatar_source, "face")

    def test_hidpi_scale_renders_the_ceil_scale_buffer(self):
        scene = self._prepare((output("eDP-1", "2560x1440@60.000Hz", 1.5),))
        with Image.open(scene.images[0][1]) as image:
            self.assertEqual(image.size, (1707 * 2, 960 * 2))

    def test_every_problem_yields_none_never_an_exception(self):
        def boom(_env):
            raise lock_scene.SceneError("no wlr-randr")
        self.assertIsNone(lock_scene.prepare(self.env, outputs=boom))
        self.assertIsNone(self._prepare(()))
        self.assertIsNone(lock_scene.prepare({**self.env, "RICEBOWL_DE_SESSION_CONFIG": ""},
                                             outputs=lambda _e: (output(),)))
        wrong_name = self.config.parent / "other"
        wrong_name.mkdir(mode=0o700)
        self.assertIsNone(lock_scene.prepare(
            {**self.env, "RICEBOWL_DE_SESSION_CONFIG": str(wrong_name)},
            outputs=lambda _e: (output(),)))
        self.config.chmod(0o755)
        self.assertIsNone(self._prepare())
        self.config.chmod(0o700)
        broken = self.config.parent / "scene.json"
        broken.write_text("{}")
        self.assertIsNone(self._prepare(scene_file=broken))
        with mock.patch.object(lock_scene, "render", side_effect=OSError("disk")):
            self.assertIsNone(self._prepare((output("Z", "1024x768@60.000Hz"),)))

    def test_inventory_needs_a_wayland_display_and_a_clean_answer(self):
        fake = mock.Mock(returncode=0, stdout=b"")
        with mock.patch("shutil.which", return_value="/usr/bin/wlr-randr"):
            with self.assertRaises(lock_scene.SceneError):
                lock_scene.inventory({}, mock.Mock(return_value=fake))
            with self.assertRaises(lock_scene.SceneError):
                lock_scene.inventory({"WAYLAND_DISPLAY": "w"},
                                     mock.Mock(return_value=mock.Mock(returncode=1, stdout=b"")))
            runner = mock.Mock(return_value=fake)
            with self.assertRaises(ValueError):  # empty inventory: parse() rejects it
                lock_scene.inventory({"WAYLAND_DISPLAY": "w"}, runner)
            self.assertEqual(runner.call_args.kwargs["timeout"], 2)


class ArgvTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        runtime = Path(self._tmp.name)
        runtime.chmod(0o700)
        self.config = session._custom_labwc_config(LUNA, str(runtime))
        self.env = {"RICEBOWL_DE_SESSION_CONFIG": str(self.config)}

    def _scene(self, center=(830, 384), kind="split"):
        return lock_scene.LockScene(
            (("eDP-1", self.config / "luna-lock-scene-x.png"),), 65, 6, center, kind,
            lock_scene.Identity("Rita", "generated"))

    def test_welcome_scene_argv(self):
        with mock.patch.object(lock.lock_scene, "prepare", return_value=self._scene()):
            argv = lock.swaylock_argv("/usr/bin/swaylock", self.env)
        self.assertEqual(argv[:3], ["/usr/bin/swaylock", "-f", "--indicator-idle-visible"])
        image_args = [argv[i + 1] for i, a in enumerate(argv) if a == "--image"]
        self.assertEqual(image_args, [str(self.config / "luna-lock.png"),
                                      f"eDP-1:{self.config / 'luna-lock-scene-x.png'}"])
        value = lambda option: argv[argv.index(option) + 1]  # noqa: E731
        self.assertEqual(value("--scaling"), "stretch")
        self.assertEqual(value("--inside-color"), "00000000")  # avatar shows through
        self.assertEqual(value("--inside-wrong-color"), "c4402b")  # state text stays opaque
        self.assertEqual(value("--inside-caps-lock-color"), "b45309")
        self.assertIn("--indicator-caps-lock", argv)
        self.assertEqual((value("--indicator-radius"), value("--indicator-thickness")),
                         ("65", "6"))
        self.assertEqual((value("--indicator-x-position"), value("--indicator-y-position")),
                         ("830", "384"))

    def test_centered_layout_leaves_the_indicator_at_the_screen_centre(self):
        with mock.patch.object(lock.lock_scene, "prepare",
                               return_value=self._scene(None, "centered")):
            argv = lock.swaylock_argv("/usr/bin/swaylock", self.env)
        self.assertIn("--indicator-radius", argv)
        self.assertNotIn("--indicator-x-position", argv)
        self.assertNotIn("--indicator-y-position", argv)

    def test_no_scene_keeps_the_opaque_static_lock_with_caps_lock_colours(self):
        with mock.patch.object(lock.lock_scene, "prepare", return_value=None):
            argv = lock.swaylock_argv("/usr/bin/swaylock", self.env)
        self.assertEqual(argv[argv.index("--inside-color") + 1], "2b55c0")
        self.assertIn("--indicator-caps-lock", argv)
        self.assertNotIn("--indicator-radius", argv)
        self.assertEqual(len([a for a in argv if a == "--image"]), 1)

    def test_other_rices_never_get_the_scene_or_a_render(self):
        classic = session._custom_labwc_config(None, str(Path(self._tmp.name)))
        with mock.patch.object(lock.lock_scene, "prepare",
                               side_effect=AssertionError("rendered for classic")):
            self.assertEqual(lock.swaylock_argv(
                "/usr/bin/swaylock", {"RICEBOWL_DE_SESSION_CONFIG": str(classic)}),
                ["/usr/bin/swaylock", "-f"])

    def test_nothing_weakens_the_locker(self):
        weakening = {"--ignore-empty-password", "--no-unlock-indicator", "-e", "-u",
                     "--disable-caps-lock-text", "-L"}
        with mock.patch.object(lock.lock_scene, "prepare", return_value=self._scene()):
            argv = lock.swaylock_argv("/usr/bin/swaylock", self.env)
        self.assertFalse(weakening & set(argv))
        self.assertEqual(argv[1], "-f")  # still confirmed-lock-then-return

    def test_a_crashing_scene_cannot_stop_the_lock_argv(self):
        # prepare() itself never raises; an unexpected error there still must not
        # reach lock_screen as anything but a locked screen with the static look.
        with mock.patch.object(lock_scene, "load_scene", side_effect=RuntimeError("boom")):
            argv = lock.swaylock_argv("/usr/bin/swaylock", self.env)
        self.assertEqual(argv[:2], ["/usr/bin/swaylock", "-f"])
        self.assertNotIn("--indicator-radius", argv)


class UnavailableLockerTests(unittest.TestCase):
    ENV = {"WAYLAND_DISPLAY": "wayland-0", "LANG": "en_US.UTF-8"}

    def test_failure_is_announced_as_a_critical_notification(self):
        run = mock.Mock()
        self.assertTrue(lock.announce_failure(
            "swaylock is unavailable; screen not locked", environment=self.ENV,
            which=lambda _n: "/usr/bin/notify-send", run=run))
        argv = run.call_args.args[0]
        self.assertEqual(argv[0], "/usr/bin/notify-send")
        self.assertIn("--urgency=critical", argv)
        self.assertEqual(argv[-2:], ["Screen not locked",
                                     "swaylock is unavailable; screen not locked"])

    def test_german_notice(self):
        run = mock.Mock()
        lock.announce_failure("swaylock is unavailable; screen not locked",
                              environment={**self.ENV, "LANG": "de_DE.UTF-8"},
                              which=lambda _n: "/x/notify-send", run=run)
        self.assertEqual(run.call_args.args[0][-2], "Bildschirm nicht gesperrt")

    def test_no_notifier_or_display_or_error_is_quiet_and_never_raises(self):
        self.assertFalse(lock.announce_failure("x", environment=self.ENV, which=lambda _n: None))
        self.assertFalse(lock.announce_failure(
            "x", environment={}, which=lambda _n: "/usr/bin/notify-send", run=mock.Mock()))
        self.assertFalse(lock.announce_failure(
            "x", environment=self.ENV, which=lambda _n: "/usr/bin/notify-send",
            run=mock.Mock(side_effect=subprocess.TimeoutExpired("n", 5))))

    def test_cli_announces_and_still_fails_when_the_locker_is_missing(self):
        from ricebowl.cli import main as cli
        error = lock.ScreenLockError("swaylock is unavailable; screen not locked")
        with mock.patch.object(lock, "lock_screen", side_effect=error), \
                mock.patch.object(lock, "announce_failure") as announce, \
                mock.patch("sys.stderr", new_callable=io.StringIO):
            code = cli(["de", "lock"])
        self.assertNotEqual(code, 0)
        announce.assert_called_once_with("swaylock is unavailable; screen not locked")


if __name__ == "__main__":
    unittest.main()
