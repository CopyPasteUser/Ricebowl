import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from ricebowl.de import emoji_data, emoji_picker, window_chrome

THUMBS = "\U0001F44D"
GRIN = "\U0001F600"


class DataTests(unittest.TestCase):
    def test_rows_are_well_formed_and_unique(self):
        self.assertGreater(len(emoji_data.EMOJI), 1000)
        seen = set()
        for text, name, category, tone in emoji_data.EMOJI:
            self.assertTrue(text and name)
            self.assertIn(category, range(len(emoji_data.CATEGORIES)))
            self.assertIs(type(tone), bool)
            self.assertNotIn(text, seen)
            seen.add(text)
        for index in range(len(emoji_data.CATEGORIES)):
            self.assertTrue(any(row[2] == index for row in emoji_data.EMOJI), index)

    def test_skin_tone_marks_people_and_hands_only(self):
        tone = {row[0] for row in emoji_data.EMOJI if row[3]}
        self.assertIn(THUMBS, tone)
        self.assertNotIn(GRIN, tone)

    def test_generated_file_is_current(self):
        font = Path("/usr/share/fonts/truetype/noto/NotoColorEmoji.ttf")
        if not font.is_file():
            self.skipTest("emoji font not installed")
        script = Path(__file__).resolve().parents[1] / "scripts" / "gen_emoji_data.py"
        self.assertEqual(subprocess.run(["python3", str(script), "--check"]).returncode, 0)


class SearchTests(unittest.TestCase):
    def test_words_must_all_match_the_name(self):
        names = [row[1] for row in emoji_picker.search("grinning face")]
        self.assertTrue(names)
        self.assertTrue(all("grinning" in n and "face" in n for n in names))
        self.assertEqual(emoji_picker.search("zzzznothing"), [])

    def test_empty_query_lists_a_category_in_full(self):
        rows = emoji_picker.search("", 2)
        self.assertEqual(len(rows), sum(1 for row in emoji_data.EMOJI if row[2] == 2))

    def test_search_across_categories_is_bounded(self):
        self.assertLessEqual(len(emoji_picker.search("a")), emoji_picker.SEARCH_MAX)


class ToneTests(unittest.TestCase):
    def test_tone_applies_only_to_supporting_emoji(self):
        self.assertEqual(emoji_picker.with_tone(THUMBS, 3), THUMBS + "\U0001F3FD")
        self.assertEqual(emoji_picker.with_tone(THUMBS, 0), THUMBS)
        self.assertEqual(emoji_picker.with_tone(GRIN, 3), GRIN)
        self.assertEqual(emoji_picker.with_tone(THUMBS, 9), THUMBS)

    def test_lookup_ignores_the_tone(self):
        toned = emoji_picker.with_tone(THUMBS, 5)
        self.assertEqual(emoji_picker.lookup(toned)[0], THUMBS)
        self.assertIsNone(emoji_picker.lookup("x"))


class RecentTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        patcher = mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": self.tmp.name})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(self.tmp.cleanup)

    def test_order_dedupe_and_cap(self):
        self.assertEqual(emoji_picker.load_recent(), [])
        emoji_picker.remember(GRIN)
        emoji_picker.remember(THUMBS)
        emoji_picker.remember(GRIN)
        self.assertEqual(emoji_picker.load_recent(), [GRIN, THUMBS])
        for row in emoji_data.EMOJI[:60]:
            emoji_picker.remember(row[0])
        self.assertEqual(len(emoji_picker.load_recent()), emoji_picker.RECENT_MAX)

    def test_unknown_text_is_refused(self):
        with self.assertRaises(ValueError):
            emoji_picker.remember("hello")

    def test_bad_file_is_ignored(self):
        directory = Path(self.tmp.name) / "ricebowl"
        directory.mkdir(mode=0o700)
        (directory / emoji_picker.RECENT_FILE).write_text("{not json", encoding="utf-8")
        (directory / emoji_picker.RECENT_FILE).chmod(0o600)
        self.assertEqual(emoji_picker.load_recent(), [])
        (directory / emoji_picker.RECENT_FILE).write_text(
            json.dumps({"version": 1, "items": [GRIN, "evil", 5, GRIN]}), encoding="utf-8")
        (directory / emoji_picker.RECENT_FILE).chmod(0o600)
        self.assertEqual(emoji_picker.load_recent(), [GRIN])


class InsertTests(unittest.TestCase):
    def test_copies_then_types(self):
        calls = []
        result = emoji_picker.insert(
            GRIN, run=lambda cmd, **kw: calls.append(cmd), which=lambda name: "/bin/" + name)
        self.assertEqual(result, "typed")
        self.assertEqual([c[0] for c in calls], ["/bin/wl-copy", "/bin/wtype"])
        self.assertEqual(calls[0][-1], GRIN)

    def test_without_wtype_it_is_only_copied(self):
        result = emoji_picker.insert(
            GRIN, run=lambda *a, **k: None,
            which=lambda name: None if name == "wtype" else "/bin/" + name)
        self.assertEqual(result, "copied")

    def test_failed_typing_is_reported_as_copied(self):
        def run(cmd, **kw):
            if cmd[0].endswith("wtype"):
                raise subprocess.CalledProcessError(1, cmd)

        self.assertEqual(emoji_picker.insert(GRIN, run=run, which=lambda n: "/bin/" + n), "copied")

    def test_no_clipboard_tool_is_an_honest_error(self):
        with self.assertRaises(RuntimeError):
            emoji_picker.insert(GRIN, which=lambda name: None)

    def test_failed_copy_is_an_error(self):
        def run(cmd, **kw):
            raise OSError("boom")

        with self.assertRaises(RuntimeError):
            emoji_picker.insert(GRIN, run=run, which=lambda n: "/bin/" + n)

    def test_only_known_emoji_are_inserted(self):
        with self.assertRaises(ValueError):
            emoji_picker.insert("rm -rf", run=lambda *a, **k: None, which=lambda n: "/bin/" + n)


class ShortcutTests(unittest.TestCase):
    def test_meridian_binds_the_picker(self):
        keys = dict(window_chrome._meridian_execute_keybinds({}, include_custom=False))
        self.assertIn("de emoji", keys["C-W-space"])


if __name__ == "__main__":
    unittest.main()
