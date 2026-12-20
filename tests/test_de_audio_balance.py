"""Sound pane extras: stereo balance and the microphone level meter, with pactl faked."""

import struct
import unittest
from unittest import mock

from ricebowl.de import audio_devices

SINK = "alsa_output.pci-0000_00_1b.0.analog-stereo"


class FakeSink:
    """Minimal stateful stand-in for pactl's default sink."""

    def __init__(self, left, right, channels=2):
        self.left, self.right, self.channels = left, right, channels
        self.writes = []

    def __call__(self, *args):
        if args[0] == "get-default-sink":
            return SINK + "\n"
        if args[0] == "get-sink-volume":
            if self.channels != 2:
                return "Volume: front-left: 100 / 100% / 0.00 dB\n"
            high = max(self.left, self.right) or 1
            balance = (self.right - self.left) / high
            return (f"Volume: front-left: {self.left * 655} / {self.left}% / 0 dB,"
                    f"   front-right: {self.right * 655} / {self.right}% / 0 dB\n"
                    f"        balance {balance:.2f}\n")
        if args[0] == "set-sink-volume":
            self.left, self.right = int(args[2][:-1]), int(args[3][:-1])
            self.writes.append(args[2:])
            return ""
        return ""


class BalanceTests(unittest.TestCase):
    def test_centered_and_shifted_balance_are_read(self):
        with mock.patch.object(audio_devices, "_run", FakeSink(60, 60)):
            self.assertEqual(audio_devices.default_balance()["balance"], 0)
        with mock.patch.object(audio_devices, "_run", FakeSink(100, 50)):
            self.assertEqual(audio_devices.default_balance()["balance"], -50)

    def test_mono_output_is_reported_unavailable_not_faked(self):
        with mock.patch.object(audio_devices, "_run", FakeSink(100, 100, channels=1)):
            result = audio_devices.default_balance()
        self.assertFalse(result["available"])
        self.assertIn("stereo", result["reason"])

    def test_set_balance_keeps_loudest_channel_and_verifies(self):
        sink = FakeSink(80, 80)
        with mock.patch.object(audio_devices, "_run", sink):
            after = audio_devices.set_default_balance(50, expected=0)
        self.assertEqual(sink.writes, [("40%", "80%")])
        self.assertAlmostEqual(after["balance"], 50, delta=2)

    def test_stale_expected_value_is_refused_without_writing(self):
        sink = FakeSink(80, 80)
        with mock.patch.object(audio_devices, "_run", sink):
            with self.assertRaises(audio_devices.AudioDeviceError):
                audio_devices.set_default_balance(20, expected=-30)
        self.assertEqual(sink.writes, [])

    def test_out_of_range_balance_is_rejected(self):
        with self.assertRaises(audio_devices.AudioDeviceError):
            audio_devices.set_default_balance(101, expected=0)


class PeakTests(unittest.TestCase):
    def test_peak_of_silence_and_full_scale(self):
        self.assertEqual(audio_devices.peak_fraction(b""), 0.0)
        self.assertEqual(audio_devices.peak_fraction(struct.pack("<4h", 0, 0, 0, 0)), 0.0)
        self.assertEqual(audio_devices.peak_fraction(struct.pack("<2h", 100, -32768)), 1.0)

    def test_odd_trailing_byte_is_ignored(self):
        chunk = struct.pack("<h", 16384) + b"\x7f"
        self.assertAlmostEqual(audio_devices.peak_fraction(chunk), 0.5)


if __name__ == "__main__":
    unittest.main()
