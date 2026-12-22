#!/usr/bin/env python3
"""Draw the original Noir-Comic icon pack of the RiceBowl Phantom rice.

Every icon is described below by its own polygons, circles and lines on a
128 x 128 grid: white, crimson and ink shapes, leaned a little to the right,
inside a black and a crimson sticker outline. No image is read, so nothing is
traced or cut from a mockup, and no mask, logo or third-party artwork appears.

    python3 scripts/gen_phantom_icon_pack.py            # write assets/icons/phantom
"""
from __future__ import annotations

import math
import sys
from pathlib import Path

import cairo

SIZE = 128
OUT = Path(__file__).resolve().parents[1] / "assets" / "icons" / "phantom"
W, R, K = (1, 1, 1), (0.85, 0.016, 0.086), (0.035, 0.035, 0.045)
INK = 3.6  # contour between two shapes
LEAN = -0.07


class Path_:
    """One shape: how to trace it, its fill, its line width and colour."""

    def __init__(self, trace, fill=None, width=INK, colour=K) -> None:
        self.trace, self.fill, self.width, self.colour = trace, fill, width, colour


def poly(points, fill=W, width=INK, colour=K) -> Path_:
    def trace(cr) -> None:
        for x, y in points:
            cr.line_to(x, y)
        cr.close_path()
    return Path_(trace, fill, width, colour)


def box(x, y, w, h, fill=W, width=INK, cut=0.0) -> Path_:
    """Rectangle, optionally with its top right corner cut off."""
    corner = [(x + w - cut, y), (x + w, y + cut)] if cut else [(x + w, y)]
    return poly([(x, y), *corner, (x + w, y + h), (x, y + h)], fill, width)


def line(points, width, colour=W) -> Path_:
    def trace(cr) -> None:
        for x, y in points:
            cr.line_to(x, y)
    return Path_(trace, None, width, colour)


def arc(x, y, r, start=0.0, end=360.0, width=INK, colour=K, fill=None) -> Path_:
    def trace(cr) -> None:
        cr.new_sub_path()
        cr.arc(x, y, r, math.radians(start), math.radians(end))
        if end - start >= 360:
            cr.close_path()
    return Path_(trace, fill, width, colour)


def disc(x, y, r, fill=W, width=INK) -> Path_:
    return arc(x, y, r, width=width, fill=fill)


def text(x, y, size, label, colour=K) -> Path_:
    """Bundled OFL lettering (Anton), centred on x."""
    def trace(cr) -> None:
        cr.select_font_face("Anton")
        cr.set_font_size(size)
        extents = cr.text_extents(label)
        cr.move_to(x - extents.width / 2 - extents.x_bearing, y)
        cr.text_path(label)
    return Path_(trace, colour, 0, colour)


def spikes(x, y, outer, inner, count, turn=-90.0) -> list:
    return [(x + math.cos(math.radians(turn + i * 180 / count)) * (inner if i % 2 else outer),
             y + math.sin(math.radians(turn + i * 180 / count)) * (inner if i % 2 else outer))
            for i in range(count * 2)]


def star(x, y, r=17.0, turn=-100.0) -> list:
    return [poly(spikes(x, y, r, r * 0.42, 5, turn)),
            poly(spikes(x, y, r * 0.5, r * 0.21, 5, turn), R, 0)]


def spark(x, y, r=14.0) -> list:
    return [poly(spikes(x, y, r, r * 0.26, 4))]


def gear(x, y, r, fill=W, teeth=8, hole=0.36) -> list:
    points = []
    for i in range(teeth):
        for offset, reach in ((-0.29, 0.76), (-0.2, 1.0), (0.2, 1.0), (0.29, 0.76)):
            a = math.tau * (i + offset) / teeth
            points.append((x + math.cos(a) * r * reach, y + math.sin(a) * r * reach))
    return [poly(points, fill), disc(x, y, r * hole, K, 0)]


def pencil(x, y, k=1.0) -> list:
    """Pencil whose tip stands at (x, y), leaning up to the right."""
    def at(a, b):
        return x + (a * 0.707 + b * 0.707) * k, y + (-a * 0.707 + b * 0.707) * k
    return [poly([at(0, 0), at(14, -7), at(14, 7)]),
            poly([at(14, -7), at(46, -7), at(46, 7), at(14, 7)], R),
            poly([at(46, -7), at(55, -7), at(55, 7), at(46, 7)]),
            poly([at(0, 0), at(6, -3), at(6, 3)], K, 0)]


def bolt(x, y, k=1.0) -> list:
    shape = [(8, -26), (-13, 3), (-2, 3), (-8, 25), (14, -6), (3, -6)]
    return [poly([(x + a * k, y + b * k) for a, b in shape])]


def padlock(x, y, k=1.0, fill=W) -> list:
    return [line([(x - 13 * k, y), (x - 13 * k, y - 14 * k), (x - 6 * k, y - 23 * k),
                  (x + 6 * k, y - 23 * k), (x + 13 * k, y - 14 * k), (x + 13 * k, y)], 8 * k),
            box(x - 22 * k, y - 3 * k, 44 * k, 34 * k, fill),
            disc(x, y + 11 * k, 5 * k, K, 0),
            poly([(x - 2.5 * k, y + 12 * k), (x + 2.5 * k, y + 12 * k),
                  (x + 4.5 * k, y + 23 * k), (x - 4.5 * k, y + 23 * k)], K, 0)]


def window(title=R, pane=W) -> list:
    return [box(14, 24, 98, 82, pane, cut=12), poly([(14, 24), (100, 24), (112, 36), (112, 44),
                                                     (14, 44)], title),
            *[box(21 + i * 11, 31, 6, 6, W, 0) for i in range(3)]]


def folder(front=R) -> list:
    return [poly([(12, 28), (46, 24), (54, 36), (104, 33), (106, 96), (14, 102)], K),
            poly([(22, 42), (98, 38), (100, 90), (24, 94)]),
            poly([(10, 56), (52, 52), (58, 46), (118, 43), (108, 102), (18, 108)], front)]


def page(lines=True, short=False) -> list:
    rows = [line([(34, y), (78 if y < 60 and not short else 88 if not short else 66, y)], 4.4, K)
            for y in (50, 61, 72, 83)] if lines else []
    return [poly([(22, 14), (76, 12), (102, 38), (104, 112), (24, 114)]),
            poly([(76, 12), (102, 38), (78, 40)], R), *rows]


def speaker() -> list:
    return [box(12, 47, 22, 34, R), poly([(34, 47), (66, 20), (66, 108), (34, 81)])]


def battery(cells, fill=R) -> list:
    return [box(110, 52, 10, 24), box(12, 38, 98, 52), box(20, 46, 82, 36, K, 0),
            *[poly([(26 + i * 19, 50), (40 + i * 19, 50), (38 + i * 19, 78), (24 + i * 19, 78)], fill, 0)
              for i in range(cells)]]


def note(x, y, k=1.0) -> list:
    return [line([(x - 12 * k, y + 16 * k), (x - 12 * k, y - 18 * k)], 5.5 * k),
            line([(x + 14 * k, y + 10 * k), (x + 14 * k, y - 24 * k)], 5.5 * k),
            poly([(x - 15 * k, y - 20 * k), (x + 17 * k, y - 28 * k), (x + 17 * k, y - 15 * k),
                  (x - 15 * k, y - 7 * k)], W, 0),
            disc(x - 18 * k, y + 17 * k, 9 * k, W, 0), disc(x + 8 * k, y + 11 * k, 9 * k, W, 0)]


def picture(x, y, w, h, frame=W) -> list:
    return [box(x, y, w, h, frame), box(x + w * 0.1, y + h * 0.12, w * 0.8, h * 0.62, K, 0),
            poly([(x + w * 0.1, y + h * 0.74), (x + w * 0.36, y + h * 0.36), (x + w * 0.54, y + h * 0.58),
                  (x + w * 0.66, y + h * 0.46), (x + w * 0.9, y + h * 0.74)], R, 0),
            disc(x + w * 0.7, y + h * 0.28, w * 0.07, W, 0)]


def play(x, y, r, fill=W) -> list:
    return [poly([(x - r * 0.6, y - r), (x + r, y), (x - r * 0.6, y + r)], fill)]


def film(x, y, w, h) -> list:
    holes = [box(x + side, y + h * (0.1 + 0.3 * i), w * 0.12, h * 0.16, K, 0)
             for side in (w * 0.05, w * 0.83) for i in range(3)]
    return [box(x, y, w, h), box(x + w * 0.22, y + h * 0.1, w * 0.56, h * 0.8, K, 0), *holes,
            *play(x + w * 0.48, y + h * 0.5, w * 0.15, R)]


def burst(x, y, r, fill=R) -> list:
    return [poly(spikes(x, y, r, r * 0.76, 11), fill)]


def workspace(number) -> list:
    return [*window(), text(63, 97, 46, number)]


ICONS = {
    "app_home": [box(86, 24, 13, 26), poly([(24, 58), (102, 58), (100, 112), (26, 112)]),
                 poly([(64, 12), (120, 64), (106, 70), (64, 34), (22, 70), (8, 64)], R),
                 poly([(52, 112), (52, 78), (74, 74), (74, 112)], K, 0), disc(68, 94, 2.6, W, 0)],
    "app_file_manager": [poly([(30, 34), (36, 10), (88, 16), (86, 40)]),
                         line([(46, 21), (76, 24)], 4, K), box(18, 34, 90, 80, R),
                         box(26, 42, 74, 28), box(26, 78, 74, 28),
                         box(50, 51, 26, 9, K, 0), box(50, 87, 26, 9, K, 0)],
    "app_browser": [disc(60, 62, 46, R), arc(60, 62, 46, width=4, colour=W),
                    line([(60, 16), (60, 108)], 4), line([(14, 62), (106, 62)], 4),
                    line([(60, 16), (36, 40), (36, 84), (60, 108)], 4),
                    line([(60, 16), (84, 40), (84, 84), (60, 108)], 4),
                    poly([(72, 62), (116, 92), (96, 95), (106, 114), (94, 119), (86, 100), (72, 112)])],
    "app_terminal": [*window(R, K), line([(26, 58), (42, 71), (26, 84)], 8),
                     line([(50, 86), (74, 86)], 8, R), *star(100, 98, 21)],
    "app_settings": [*gear(50, 54, 41), *gear(94, 92, 27, R, 7)],
    "app_store": [line([(44, 46), (44, 26), (54, 14), (74, 14), (84, 26), (84, 46)], 7),
                  poly([(20, 40), (108, 36), (114, 112), (14, 114)], R), *star(64, 78, 27)],
    "app_text_editor": [box(18, 22, 76, 92), box(18, 22, 76, 18, R),
                        *[box(26 + i * 17, 12, 7, 18) for i in range(4)],
                        *[line([(30, y), (76, y)], 4.4, K) for y in (54, 67, 80, 93)], *pencil(60, 104, 1.1)],
    "app_music_player": [box(12, 20, 104, 90), disc(56, 65, 39, K, 0), arc(56, 65, 30, 200, 260, 3, W),
                         arc(56, 65, 30, 20, 80, 3, W), arc(56, 65, 22, 200, 260, 3, W),
                         arc(56, 65, 22, 20, 80, 3, W), disc(56, 65, 14, R), disc(56, 65, 3.4, W, 0),
                         line([(103, 34), (103, 70), (84, 88)], 9, K), line([(103, 34), (103, 70), (84, 88)], 4, R),
                         disc(103, 34, 7, R)],
    "app_photo_gallery": [box(24, 24, 20, 14, R), poly([(46, 36), (54, 18), (82, 18), (90, 36)]),
                          box(10, 34, 106, 76), box(10, 54, 106, 38, K, 0), disc(62, 73, 29),
                          disc(62, 73, 21, R), disc(62, 73, 11, K, 0), disc(56, 66, 4.6, W, 0),
                          *spark(102, 28, 21)],
    "app_video_player": [disc(56, 58, 46), *[disc(56 + 26 * math.cos(a), 58 + 26 * math.sin(a), 11, K, 0)
                                            for a in [math.tau * (i / 5 - 0.25) for i in range(5)]],
                         disc(56, 58, 5, K, 0), box(64, 70, 54, 44, R), *play(89, 92, 14)],
    "app_chat_messenger": [poly([(50, 46), (118, 42), (116, 94), (106, 94), (110, 116), (86, 95), (52, 96)], R),
                           poly([(10, 16), (94, 12), (92, 72), (46, 74), (24, 94), (28, 74), (12, 74)]),
                           *[disc(33 + i * 19, 44, 5.6, K, 0) for i in range(3)]],
    "app_mail_client": [poly([(10, 34), (114, 26), (118, 98), (14, 106)]),
                        line([(14, 104), (52, 66)], 4, K), line([(117, 96), (76, 64)], 4, K),
                        poly([(10, 34), (114, 26), (64, 78)], R), *star(64, 74, 17)],
    "app_sys_monitor": [disc(63, 64, 50), arc(63, 64, 38, 140, 290, 12, K), arc(63, 64, 38, 298, 400, 12, R),
                        poly([(60, 74), (56, 66), (92, 38)], K, 0), disc(60, 68, 9, R),
                        *[box(44 + i * 13, 96 - i * 4, 9, 6 + i * 4, K, 0) for i in range(3)]],
    "app_security": [poly([(62, 8), (112, 26), (106, 78), (62, 120), (18, 78), (12, 26)], R),
                     *padlock(62, 60, 1.0)],
    "app_calendar": [box(14, 22, 98, 92), box(14, 22, 98, 26, R), box(32, 10, 9, 24), box(85, 10, 9, 24),
                     *[box(25 + c * 20, 57 + r * 18, 13, 11, R if (c, r) == (2, 1) else K, 0)
                       for r in range(3) for c in range(4)]],
    "app_trash_empty": [poly([(24, 44), (102, 44), (94, 116), (32, 116)]),
                        *[line([(44 + i * 19, 56), (46 + i * 17, 104)], 6, K) for i in range(3)],
                        poly([(46, 24), (52, 10), (80, 14), (80, 28)], W),
                        poly([(12, 28), (112, 20), (114, 38), (14, 44)], R)],
    "folder_default": [*folder(), *star(88, 88, 23)],
    "folder_documents": [*folder()[:2], poly([(38, 12), (88, 18), (84, 66), (34, 60)]),
                         line([(48, 25), (76, 28)], 4.4, K), line([(47, 36), (75, 39)], 4.4, K), folder()[2]],
    "folder_downloads": [*folder(), poly([(56, 54), (72, 53), (72, 72), (84, 71), (64, 92), (44, 74), (56, 73)]),
                         line([(44, 99), (84, 96)], 5)],
    "folder_music": [*folder(), *note(76, 82, 1.15)],
    "folder_pictures": [*folder(), *picture(60, 58, 54, 52)],
    "folder_videos": [*folder(), *film(58, 62, 58, 48)],
    "folder_games": [*folder(), poly([(54, 66), (106, 62), (120, 104), (106, 112), (94, 96), (66, 98),
                                      (54, 116), (40, 108)]),
                     line([(62, 74), (62, 90)], 6, K), line([(54, 82), (70, 82)], 6, K),
                     disc(92, 76, 4.4, R, 0), disc(101, 84, 4.4, R, 0)],
    "folder_code": [*folder(), line([(46, 64), (32, 77), (48, 89)], 7), line([(82, 61), (98, 73), (84, 87)], 7),
                    line([(71, 58), (59, 93)], 7)],
    "file_sh": [*page(False), line([(34, 50), (50, 63), (34, 76)], 8, K), line([(54, 80), (74, 80)], 8, R),
                *bolt(96, 90, 1.05)],
    "file_txt": [*page(), *pencil(66, 112, 0.95)],
    "file_png": [*page(False), *picture(32, 50, 62, 52, K)[1:]],
    "file_mp3": [*page(False), line([(54, 88), (54, 50)], 6, K), line([(82, 82), (82, 44)], 6, K),
                 poly([(51, 48), (85, 40), (85, 54), (51, 62)], K, 0), disc(46, 89, 10, R), disc(74, 83, 10, R)],
    "file_mp4": [poly([(12, 34), (110, 10), (115, 28), (17, 52)]),
                 *[poly([(26 + i * 28, 32 - i * 7), (38 + i * 28, 29 - i * 7), (34 + i * 28, 48 - i * 7),
                         (22 + i * 28, 51 - i * 7)], K, 0) for i in range(3)],
                 box(14, 52, 100, 60, R), *play(62, 82, 17)],
    "file_zip": [*page(False), box(48, 13, 15, 62, K, 0),
                 *[box(48 + (i % 2) * 8, 18 + i * 8, 7, 5, W, 0) for i in range(7)],
                 poly([(46, 74), (66, 74), (70, 104), (42, 104)], R), box(51, 88, 10, 9, W, 0)],
    "file_conf": [*page(short=True), *gear(88, 90, 28, R)],
    "file_pdf": [*page()[:4], poly([(12, 62), (112, 56), (114, 94), (14, 100)], R),
                 text(63, 93, 31, "PDF", W)],
    "tray_start_menu": [*burst(64, 64, 54), *star(64, 65, 38)],
    "tray_wifi": [*[arc(64, 100, r, 222, 318, 13, W) for r in (30, 52, 74)], disc(64, 100, 11, R, 3)],
    "tray_volume": [*speaker(), *[arc(60, 64, r, -42, 42, 8, W) for r in (24, 40, 56)]],
    "tray_volume_mute": [*speaker(), line([(80, 46), (114, 82)], 11, R), line([(114, 46), (80, 82)], 11, R)],
    "tray_battery_full": battery(4),
    "tray_battery_low": [*battery(1), poly([(86, 54), (118, 112), (54, 112)], R),
                         line([(86, 72), (86, 92)], 7), disc(86, 102, 4, W, 0)],
    "tray_bluetooth": [line([(36, 44), (88, 88), (62, 110), (62, 24), (88, 46), (36, 90)], 11)],
    "tray_clock": [disc(64, 64, 50, R), disc(64, 64, 40),
                   *[line([(64 + 30 * math.cos(a), 64 + 30 * math.sin(a)), (64 + 36 * math.cos(a),
                                                                         64 + 36 * math.sin(a))], 4, K)
                     for a in [math.tau * i / 12 for i in range(12)]],
                   line([(64, 36), (64, 64), (84, 76)], 7, K), disc(64, 64, 5.5, R, 0)],
    "sys_power": [arc(64, 68, 42, -52, 232, 14, W), line([(64, 12), (64, 62)], 14, R)],
    "sys_reboot": [arc(62, 72, 41, -20, 268, 14, W), poly([(58, 11), (96, 33), (58, 54)], R)],
    "sys_logout": [poly([(14, 16), (72, 10), (72, 118), (14, 112)]), disc(60, 65, 5, K, 0),
                   poly([(66, 52), (88, 52), (88, 32), (122, 64), (88, 96), (88, 76), (66, 76)], R)],
    "sys_lock": padlock(64, 58, 1.7, R),
    "sys_search": [line([(78, 80), (108, 110)], 19, R), disc(52, 52, 38), disc(52, 52, 27, K, 0),
                   arc(52, 52, 18, 185, 265, 5, W), *spark(100, 28, 19)],
    "sys_updates": [poly([(62, 10), (112, 34), (112, 90), (62, 118), (12, 90), (12, 34)]),
                    poly([(62, 60), (112, 34), (112, 90), (62, 118)], R), line([(12, 34), (62, 60)], 4, K),
                    poly([(30, 25), (80, 50), (94, 43), (44, 18)], K, 0),
                    poly([(87, 60), (102, 74), (94, 78), (94, 94), (82, 100), (82, 84), (73, 88)])],
    "sys_user": [poly([(12, 116), (20, 84), (46, 74), (82, 74), (108, 84), (116, 116)], R),
                 poly([(50, 74), (78, 74), (64, 94)]), poly([(64, 12), (90, 26), (86, 60), (64, 76), (42, 60), (38, 26)]),
                 poly([(36, 34), (40, 14), (64, 6), (90, 14), (92, 34), (72, 26)], K, 0)],
    "sys_printer": [poly([(34, 12), (90, 12), (94, 50), (32, 50)]), poly([(10, 46), (118, 46), (114, 94), (14, 94)], R),
                    poly([(32, 74), (96, 74), (102, 116), (26, 116)]), line([(42, 88), (86, 88)], 4.4, K),
                    line([(40, 101), (88, 101)], 4.4, K), disc(102, 58, 4.4, W, 0)],
    "sys_fingerprint": [poly([(64, 6), (108, 26), (114, 72), (92, 118), (36, 118), (14, 72), (20, 26)], R),
                        *[arc(64, 58, r, 180, 360, 7, W) for r in (13, 27, 41)],
                        line([(23, 58), (26, 76)], 7), line([(105, 58), (102, 80)], 7), line([(37, 58), (44, 102)], 7),
                        line([(91, 58), (84, 104)], 7), line([(51, 58), (58, 84)], 7), line([(77, 58), (68, 106)], 7)],
    "sys_input": [poly([(10, 40), (118, 34), (120, 78), (8, 84)]),
                  *[box(19 + c * 16, 44 + r * 12 - c * 0.8, 10, 7, R if (c, r) == (5, 1) else K, 0)
                    for r in range(2) for c in range(6)], line([(34, 74), (82, 71)], 6, K),
                  poly([(76, 66), (106, 64), (114, 82), (110, 114), (78, 116), (70, 84)], R),
                  line([(91, 68), (91, 86)], 5)],
    "sys_display": [poly([(50, 88), (78, 88), (84, 114), (44, 114)], R), poly([(8, 18), (118, 14), (120, 90), (10, 94)]),
                    poly([(18, 28), (109, 24), (110, 80), (20, 84)], K, 0),
                    poly([(18, 84), (62, 26), (86, 25), (44, 83)], R, 0), *spark(92, 48, 13)],
    "sys_access": [disc(64, 64, 52, R), disc(64, 34, 10, W, 0), line([(32, 48), (64, 56), (96, 48)], 9),
                   poly([(55, 54), (73, 54), (74, 76), (54, 76)], W, 0), line([(58, 74), (48, 100)], 9),
                   line([(70, 74), (80, 100)], 9)],
    "asset_workspace_1": workspace("01"),
    "asset_workspace_2": workspace("02"),
    "asset_baton_pass": [line([(94, 28), (32, 64), (94, 100)], 9), disc(94, 28, 16, R), disc(32, 64, 18),
                         disc(94, 100, 16, R)],
}


def draw(shapes: list, scale: int = 1) -> cairo.ImageSurface:
    """All shapes thrice: crimson sticker edge, ink edge, then the art itself."""
    surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, SIZE * scale, SIZE * scale)
    cr = cairo.Context(surface)
    cr.scale(scale, scale)
    cr.translate(SIZE / 2, SIZE / 2)
    cr.transform(cairo.Matrix(1, 0, LEAN, 1, 0, 0))
    cr.scale(0.86, 0.86)
    cr.translate(-SIZE / 2 - 1, -SIZE / 2)
    cr.set_miter_limit(2.5)
    for edge, tint in ((14.0, R), (7.0, K), (0.0, None)):
        for shape in shapes:
            cr.new_path()
            shape.trace(cr)
            if shape.fill is not None:
                cr.set_source_rgb(*(tint or shape.fill))
                cr.fill_preserve()
            if shape.width + edge > 0:
                cr.set_line_width(shape.width + edge)
                cr.set_source_rgb(*(tint or shape.colour))
                cr.stroke()
    return surface


def main() -> int:
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else OUT
    out.mkdir(parents=True, exist_ok=True)
    for name, shapes in ICONS.items():
        draw(shapes).write_to_png(str(out / f"{name}.png"))
    print(f"{len(ICONS)} icons written to {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
