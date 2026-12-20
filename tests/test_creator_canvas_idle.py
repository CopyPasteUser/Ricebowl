"""The Creator's schematic canvas must not re-render on every size-allocate emission.

Found while diagnosing the slow sg4 keyboard traversal: setting the canvas pixbuf re-allocates
the canvas with an unchanged size and emits size-allocate again, so an unconditional handler
re-rendered (cairo -> PNG -> pixbuf) ~40 times a second forever and kept one CPU core at 100 %
while the window was idle, starving the accessibility server running in the same main loop.
"""
import re
import unittest
from pathlib import Path

import ricebowl.creator_gui as creator_gui

SOURCE = Path(creator_gui.__file__).read_text(encoding="utf-8")


class CanvasIdle(unittest.TestCase):
    def test_size_allocate_is_not_an_unconditional_refresh(self):
        connects = re.findall(r'self\.canvas\.connect\("size-allocate", (.+)\)\n', SOURCE)
        self.assertEqual(connects, ["self._canvas_allocated"], connects)

    def test_handler_only_queues_on_a_real_size_change(self):
        match = re.search(r"def _canvas_allocated\(self, _widget, allocation\):\n(.*?)\n        def ",
                          SOURCE, re.S)
        self.assertIsNotNone(match)
        body = match.group(1)
        self.assertIn("size != self._canvas_rendered_size", body)
        self.assertLess(body.index("size != self._canvas_rendered_size"), body.index("self._queue_canvas()"))

    def test_handler_behaviour_with_a_fake_allocation(self):
        # Execute the handler body against a stand-in object (no display needed).
        match = re.search(r"        def _canvas_allocated\(self, _widget, allocation\):\n(.*?)\n        def ",
                          SOURCE, re.S)
        lines = ["def handler(self, _widget, allocation):"]
        lines += [line[8:] for line in match.group(1).splitlines()]
        namespace: dict = {}
        exec("\n".join(lines), namespace)  # noqa: S102 - our own source text

        class Fake:
            _canvas_rendered_size = None
            queued = 0

            def _queue_canvas(self):
                self.queued += 1

        class Alloc:
            def __init__(self, width, height):
                self.width, self.height = width, height

        fake = Fake()
        for size, expected in (((706, 283), 1), ((706, 283), 1), ((706, 283), 1), ((800, 283), 2), ((800, 283), 2)):
            namespace["handler"](fake, None, Alloc(*size))
            self.assertEqual(fake.queued, expected, size)


if __name__ == "__main__":
    unittest.main()
