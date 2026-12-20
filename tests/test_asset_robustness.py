"""Robustness (fuzz-style) tests for untrusted rice-pack art: PNG, icon, TTF, archive.

Everything here is deterministic (fixed seeds, exhaustive truncation) so a
failure reproduces. Contract under test, from SECURITY.md: hostile or damaged
bytes are rejected with the module's own clean error (``AssetError``,
``StyleAssetError``, ``PackError``) - never another exception type, never a
crash, never an unbounded wait or an unbounded allocation.
"""

import io
import json
import os
import random
import signal
import stat
import struct
import tempfile
import time
import unittest
import zipfile
import zlib
from contextlib import contextmanager
from pathlib import Path
from unittest import mock

from ricebowl.de import assets, pack, style_assets

SIGNATURE = b"\x89PNG\r\n\x1a\n"
PER_CASE_SECONDS = 2.0
ATTRIBUTION = {"author": "RiceBowl Tests", "license": "CC0-1.0",
               "origin": "original", "source_reference": "generated in the test"}


def chunk(name: bytes, data: bytes) -> bytes:
    return (struct.pack(">I", len(data)) + name + data
            + struct.pack(">I", zlib.crc32(name + data)))


def make_png(width=1, height=1, color=6, *, raster=None, extra=b"") -> bytes:
    channels = 3 if color == 2 else 4
    raw = raster if raster is not None else (b"\x00" + b"\x40" * (width * channels)) * height
    return (SIGNATURE
            + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, color, 0, 0, 0))
            + extra + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


def fix_crcs(data: bytes) -> bytes:
    """Recompute every chunk CRC so a mutation reaches the checks behind the checksum."""
    out, index = bytearray(data[:8]), 8
    while index + 12 <= len(data):
        length = struct.unpack_from(">I", data, index)[0]
        end = index + 8 + length
        if end + 4 > len(data):
            break
        body = data[index + 4:end]
        out += data[index:index + 4] + body + struct.pack(">I", zlib.crc32(body))
        index = end + 4
    return bytes(out) + data[index:]


def make_ttf(tags=(b"cmap", b"head", b"hhea", b"hmtx", b"maxp", b"loca", b"glyf"),
             size=16) -> bytes:
    start = 12 + 16 * len(tags)
    directory = b"".join(struct.pack(">4sIII", tag, 0, start + i * size, size)
                         for i, tag in enumerate(tags))
    return (b"\x00\x01\x00\x00" + struct.pack(">HHHH", len(tags), 0, 0, 0)
            + directory + b"\x01" * (size * len(tags)))


class Timeout(Exception):
    pass


@contextmanager
def bounded(seconds=PER_CASE_SECONDS):
    """Turn a hang into a test failure (SIGALRM; tests run in the main thread)."""
    def fire(_signum, _frame):
        raise Timeout(f"did not finish within {seconds}s")
    previous = signal.signal(signal.SIGALRM, fire)
    signal.setitimer(signal.ITIMER_REAL, seconds)
    try:
        yield
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, previous)


def expect_clean(testcase, check, error, data, label):
    """``check(data)`` either passes or raises exactly ``error``, within the time bound."""
    started = time.monotonic()
    try:
        with bounded():
            check(data)
    except error:
        pass
    except Timeout as exc:
        testcase.fail(f"{label}: {exc}")
    except Exception as exc:  # noqa: BLE001 - the point of the test
        testcase.fail(f"{label}: raised {type(exc).__name__}: {exc}")
    testcase.assertLess(time.monotonic() - started, PER_CASE_SECONDS, label)


def mutations(valid: bytes, seed: int, count: int):
    """Truncations, byte/bit flips, insertions, deletions and splices of a valid file."""
    rng = random.Random(seed)
    for cut in range(len(valid) + 1):
        yield f"truncated at {cut}", valid[:cut]
    for _ in range(count):
        data = bytearray(valid)
        for _ in range(rng.randint(1, 4)):
            kind = rng.randrange(5)
            at = rng.randrange(len(data)) if data else 0
            if kind == 0 and data:
                data[at] ^= 1 << rng.randrange(8)
            elif kind == 1 and data:
                data[at] = rng.choice((0, 0xFF, 0x7F, 0x80, rng.randrange(256)))
            elif kind == 2:
                data[at:at] = bytes(rng.randrange(256) for _ in range(rng.randint(1, 16)))
            elif kind == 3 and data:
                del data[at:at + rng.randint(1, 16)]
            elif kind == 4 and len(data) > 8:
                data[at:at + 4] = rng.choice((b"\xff\xff\xff\xff", b"\x7f\xff\xff\xff",
                                              b"\x00\x00\x00\x00", b"\x80\x00\x00\x00"))
        yield "mutated", bytes(data)


class PngRobustnessTests(unittest.TestCase):
    CORPUS = (make_png(), make_png(3, 2, 2), make_png(48, 48, 6))

    def test_every_truncation_and_random_mutation_is_clean(self):
        for index, valid in enumerate(self.CORPUS):
            assets.validate_png(valid)  # the corpus itself is accepted
            for label, data in mutations(valid, 1000 + index, 400):
                expect_clean(self, assets.validate_png, assets.AssetError, data, label)
                # Same mutation with fixed checksums: reaches the structural checks.
                expect_clean(self, assets.validate_png, assets.AssetError, fix_crcs(data),
                             label + " (crc fixed)")

    def test_random_bytes_and_signature_prefixed_noise(self):
        rng = random.Random(7)
        for size in (0, 1, 7, 8, 12, 33, 64, 4096, 70_000):
            noise = bytes(rng.randrange(256) for _ in range(size))
            expect_clean(self, assets.validate_png, assets.AssetError, noise, f"noise {size}")
            expect_clean(self, assets.validate_png, assets.AssetError, SIGNATURE + noise,
                         f"signature+noise {size}")

    def test_hostile_header_dimensions_and_lengths_are_rejected_quickly(self):
        for width, height in ((0, 1), (1, 0), (4097, 1), (1, 4097), (65535, 65535),
                              (0x7FFFFFFF, 0x7FFFFFFF), (0xFFFFFFFF, 0xFFFFFFFF),
                              (4096, 4096)):  # in range per side, over the pixel budget
            data = (SIGNATURE + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0))
                    + chunk(b"IDAT", zlib.compress(b"\x00")) + chunk(b"IEND", b""))
            with self.assertRaises(assets.AssetError, msg=f"{width}x{height}"):
                with bounded():
                    assets.validate_png(data)
        for length in (0xFFFFFFFF, 0x7FFFFFFF, 0x80000000, 2 * 1024 * 1024 + 1):
            data = SIGNATURE + struct.pack(">I", length) + b"IHDR" + b"\x00" * 20
            with self.assertRaises(assets.AssetError, msg=hex(length)):
                with bounded():
                    assets.validate_png(data)

    def test_decompression_bomb_in_a_small_file_is_bounded(self):
        # 4096x2160 RGBA is the largest accepted raster (~35 MB). A stream that
        # inflates to many times that must be refused without inflating it all.
        width, height = 4096, 2160
        for factor in (1, 8):
            compressor = zlib.compressobj(9)
            payload = bytearray()
            zeros = b"\x00" * (1 << 20)
            for _ in range((1 + width * 4) * height * factor // len(zeros) + 1):
                payload += compressor.compress(zeros)
            payload += compressor.flush()
            self.assertLess(len(payload), assets.MAX_IMAGE_BYTES)
            data = (SIGNATURE + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0))
                    + chunk(b"IDAT", bytes(payload)) + chunk(b"IEND", b""))
            started = time.monotonic()
            with self.assertRaises(assets.AssetError, msg=f"bomb x{factor}"):
                with bounded(5):
                    assets.validate_png(data)
            self.assertLess(time.monotonic() - started, 5)

    def test_oversized_file_is_refused_before_parsing(self):
        data = make_png() + b"\x00" * assets.MAX_IMAGE_BYTES
        with self.assertRaises(assets.AssetError):
            assets.validate_png(data)

    def test_chunk_flood_is_bounded(self):
        many = b"".join(chunk(b"tEXt", b"k\x00v") for _ in range(5000))
        expect_clean(self, assets.validate_png, assets.AssetError, make_png(extra=many),
                     "5000 ancillary chunks")

    def test_unknown_critical_chunk_and_bad_ordering_are_rejected(self):
        for extra in (chunk(b"XXXX", b""), chunk(b"IHDR", b"\x00" * 13)):
            with self.assertRaises(assets.AssetError):
                assets.validate_png(make_png(extra=extra))


class IconRobustnessTests(unittest.TestCase):
    def test_icon_mutations_only_raise_style_asset_error(self):
        valid = make_png(48, 48, 6)
        style_assets.validate(valid, "icon")
        for label, data in mutations(valid, 2024, 300):
            expect_clean(self, lambda d: style_assets.validate(d, "icon"),
                         style_assets.StyleAssetError, fix_crcs(data), label)
        for wrong in (make_png(47, 48), make_png(48, 48, 2), make_png(96, 96)):
            with self.assertRaises(style_assets.StyleAssetError):
                style_assets.validate(wrong, "icon")
        with self.assertRaises(style_assets.StyleAssetError):
            style_assets.validate(valid + b"\x00" * style_assets.MAX_ICON_BYTES, "icon")


class FontRobustnessTests(unittest.TestCase):
    def check(self, data):
        style_assets.validate(data, "font")

    def test_minimal_font_is_accepted_and_mutations_are_clean(self):
        valid = make_ttf()
        self.check(valid)
        for label, data in mutations(valid, 4242, 800):
            expect_clean(self, self.check, style_assets.StyleAssetError, data, label)

    def test_hostile_table_directories(self):
        base = bytearray(make_ttf())
        cases = {}
        for tables in (0, 1, 6, 65, 255, 0xFFFF):
            data = bytearray(base)
            struct.pack_into(">H", data, 4, tables)
            cases[f"numTables={tables}"] = bytes(data)
        for field, value in ((8, 0xFFFFFFFF), (12, 0xFFFFFFFF), (12, 0), (8, 0)):
            for entry in (0, 3, 6):
                data = bytearray(base)
                struct.pack_into(">I", data, 12 + entry * 16 + field, value)
                cases[f"entry {entry} field {field}={value:#x}"] = bytes(data)
        duplicate = bytearray(base)
        duplicate[12 + 16:12 + 16 + 4] = b"cmap"
        cases["duplicate tag"] = bytes(duplicate)
        cases["overlapping tables"] = make_ttf(size=16)[:12 + 16 * 7] + b"\x01" * 16
        cases["short header"] = b"\x00\x01\x00\x00" + b"\x00" * 7
        cases["wrong magic"] = b"OTTO" + bytes(base[4:])
        cases["empty"] = b""
        for label, data in cases.items():
            with self.assertRaises(style_assets.StyleAssetError, msg=label):
                with bounded():
                    self.check(data)

    def test_oversized_and_missing_tables(self):
        with self.assertRaises(style_assets.StyleAssetError):
            self.check(make_ttf() + b"\x00" * style_assets.MAX_FONT_BYTES)
        with self.assertRaises(style_assets.StyleAssetError):
            self.check(make_ttf(tags=(b"cmap", b"head", b"hhea", b"hmtx", b"maxp", b"loca",
                                      b"name")))

    def test_unknown_kind_is_rejected(self):
        with self.assertRaises(style_assets.StyleAssetError):
            style_assets.validate(make_ttf(), "script")


class PackArchiveRobustnessTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)
        target = Path(cls.tmp.name) / "valid.ricepack"
        metadata = Path(cls.tmp.name) / "license.json"
        metadata.write_text(json.dumps(ATTRIBUTION), encoding="utf-8")
        pack.export_pack("classic", target, metadata=metadata)
        cls.valid = target.read_bytes()
        with zipfile.ZipFile(io.BytesIO(cls.valid)) as archive:
            cls.members = {name: archive.read(name) for name in archive.namelist()}

    @staticmethod
    def archive(items, *, compressed=False, mode=stat.S_IFREG | 0o644):
        output = io.BytesIO()
        with zipfile.ZipFile(output, "w") as zf:
            for name, payload in items:
                info = zipfile.ZipInfo(name)
                info.compress_type = zipfile.ZIP_DEFLATED if compressed else zipfile.ZIP_STORED
                info.external_attr = mode << 16
                zf.writestr(info, payload)
        return output.getvalue()

    def check(self, data):
        pack._validate_archive(data)

    def test_the_unmodified_pack_is_valid(self):
        self.check(self.valid)

    def test_truncations_and_mutations_raise_only_pack_error(self):
        for label, data in mutations(self.valid, 99, 300):
            expect_clean(self, self.check, pack.PackError, data, label)

    def test_random_bytes_and_zip_signature_noise(self):
        rng = random.Random(5)
        for size in (0, 1, 21, 22, 100, 5000):
            noise = bytes(rng.randrange(256) for _ in range(size))
            expect_clean(self, self.check, pack.PackError, noise, f"noise {size}")
            expect_clean(self, self.check, pack.PackError, b"PK\x03\x04" + noise,
                         f"local-header noise {size}")
            expect_clean(self, self.check, pack.PackError,
                         noise + b"PK\x05\x06" + b"\x00" * 18, f"eocd noise {size}")

    def test_hostile_archive_structures_are_rejected(self):
        members = dict(self.members)
        recipe, manifest = members["recipe.json"], members["ricepack.json"]
        cases = {
            "path traversal": self.archive([("ricepack.json", manifest), ("recipe.json", recipe),
                                            ("../evil.sh", b"#!/bin/sh\n")]),
            "absolute path": self.archive([("ricepack.json", manifest), ("recipe.json", recipe),
                                           ("/etc/cron.d/x", b"x")]),
            "script entry": self.archive([("ricepack.json", manifest), ("recipe.json", recipe),
                                          ("assets/run.py", b"import os")]),
            "duplicate entry": self.archive([("ricepack.json", manifest), ("recipe.json", recipe),
                                             ("recipe.json", recipe)]),
            "symlink entry": self.archive([("ricepack.json", manifest), ("recipe.json", recipe)],
                                          mode=stat.S_IFLNK | 0o777),
            "deflated entry": self.archive([("ricepack.json", manifest),
                                            ("recipe.json", recipe)], compressed=True),
            "too many entries": self.archive(
                [("ricepack.json", manifest), ("recipe.json", recipe)]
                + [(f"assets/x{i}.png", b"x") for i in range(200)]),
            "huge manifest": self.archive([("ricepack.json", b"{" + b" " * 70_000 + b"}"),
                                           ("recipe.json", recipe)]),
            "empty archive": self.archive([]),
            "manifest not json": self.archive([("ricepack.json", b"\xff\xfe\x00"),
                                               ("recipe.json", recipe)]),
            "manifest is a list": self.archive([("ricepack.json", b"[]"),
                                                ("recipe.json", recipe)]),
            "recipe is not json": self.archive([("ricepack.json", manifest),
                                                ("recipe.json", b"\x00" * 100)]),
        }
        for label, data in cases.items():
            with self.assertRaises(pack.PackError, msg=label):
                with bounded():
                    self.check(data)

    def test_zip_bomb_entry_is_rejected_by_declared_size_without_inflating(self):
        bomb = zlib.compress(b"\x00" * (200 * 1024 * 1024), 9)
        data = self.archive([("ricepack.json", self.members["ricepack.json"]),
                             ("recipe.json", bomb)], compressed=True)
        self.assertLess(len(data), pack.MAX_PACK_BYTES)
        started = time.monotonic()
        with self.assertRaises(pack.PackError):
            with bounded(5):
                self.check(data)
        self.assertLess(time.monotonic() - started, 5)
        with self.assertRaises(pack.PackError):  # whole-archive size cap
            self.check(self.valid + b"\x00" * pack.MAX_PACK_BYTES)

    def test_tampered_embedded_art_never_crashes_the_importer(self):
        """A pack whose wallpaper/icon/font bytes are damaged but whose container is sane."""
        for name in ("recipe.json", "ricepack.json"):
            for label, data in mutations(self.members[name], 31, 60):
                items = [(n, data if n == name else payload)
                         for n, payload in self.members.items()]
                expect_clean(self, self.check, pack.PackError, self.archive(items), label)


class HostileFilePathTests(unittest.TestCase):
    """Readers must not follow links, block on FIFOs or trust foreign files."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        os.chmod(self.root, 0o700)
        for name in ("config", "state"):
            (self.root / name).mkdir(mode=0o700)
        patcher = mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": str(self.root / "config"),
                                               "XDG_STATE_HOME": str(self.root / "state")})
        patcher.start()
        self.addCleanup(patcher.stop)

    def hostile_files(self, suffix, good):
        real = self.root / f"real{suffix}"
        real.write_bytes(good)
        os.chmod(real, 0o600)
        link = self.root / f"link{suffix}"
        link.symlink_to(real)
        fifo = self.root / f"fifo{suffix}"
        os.mkfifo(fifo, 0o600)
        wide = self.root / f"wide{suffix}"
        wide.write_bytes(good)
        os.chmod(wide, 0o666)
        big = self.root / f"big{suffix}"
        big.write_bytes(b"\x00" * (8 * 1024 * 1024))
        os.chmod(big, 0o600)
        return {"symlink": link, "fifo": fifo, "world-writable": wide, "oversized": big,
                "relative": Path(f"real{suffix}"), "missing": self.root / f"none{suffix}",
                "directory": self.root, "wrong suffix": self.root / "real.bin"}

    def test_wallpaper_import_rejects_hostile_paths_without_hanging(self):
        for label, path in self.hostile_files(".png", make_png()).items():
            with self.assertRaises(assets.AssetError, msg=label):
                with bounded(5):
                    assets.import_png(path)

    def test_creator_reference_screenshot_rejects_hostile_paths_without_hanging(self):
        from ricebowl.de import creator_reference
        for label, path in self.hostile_files(".png", make_png()).items():
            if label in ("relative", "missing", "directory", "wrong suffix", "oversized"):
                continue  # name checks, or within this reader's larger limit; open() must not block
            with self.assertRaises(creator_reference.ReferenceError, msg=label):
                with bounded(5):
                    creator_reference._source_bytes(path)

    def test_icon_and_font_import_reject_hostile_paths_without_hanging(self):
        cases = (("icon", ".png", make_png(48, 48, 6)), ("font", ".ttf", make_ttf()))
        for kind, suffix, good in cases:
            for label, path in self.hostile_files(suffix, good).items():
                with self.assertRaises(style_assets.StyleAssetError, msg=f"{kind} {label}"):
                    with bounded(5):
                        style_assets.import_asset(path, kind=kind, label="Test asset",
                                                  provenance=ATTRIBUTION)

    def test_pack_inspection_rejects_hostile_paths_without_hanging(self):
        archive = self.root / "good.ricepack"
        metadata = self.root / "license.json"
        metadata.write_text(json.dumps(ATTRIBUTION), encoding="utf-8")
        os.chmod(metadata, 0o600)
        pack.export_pack("classic", archive, metadata=metadata)
        payload = archive.read_bytes()
        for label, path in self.hostile_files(".ricepack", payload).items():
            with self.assertRaises(pack.PackError, msg=label):
                with bounded(5):
                    pack.inspect_pack(path)

    def test_private_store_refuses_a_tampered_or_swapped_asset(self):
        asset_id, location = assets.store(make_png())
        self.assertEqual(assets.read(asset_id)[0], location)
        location.write_bytes(make_png(2, 2))  # different content under the same name
        with self.assertRaises(assets.AssetError):
            assets.read(asset_id)
        location.unlink()
        os.mkfifo(location, 0o600)
        with self.assertRaises(assets.AssetError):
            with bounded(5):
                assets.read(asset_id)
        location.unlink()
        location.symlink_to(self.root / "elsewhere.png")
        with self.assertRaises(assets.AssetError):
            assets.read(asset_id)
        with self.assertRaises(assets.AssetError):
            assets.read("asset-" + "0" * 63)  # malformed id: never reaches the filesystem
        with self.assertRaises(assets.AssetError):
            assets.read("../" + asset_id)


if __name__ == "__main__":
    unittest.main()
