#!/usr/bin/env python3
"""Extract the 48-icon Phantom Noir-Comic pack from 09-icon-pack-sprite-sheet.jpeg.

Output: assets/icons/phantom/<name>.png (128x128 RGBA with clean transparent background).

To keep the repository free of third-party game branding or trademarks (AGENTS.md),
the trademark-adjacent cells (app_home.png, app_browser.png, tray_start_menu.png,
app_security.png, sys_lock.png) are synthesized as original Noir-Comic icons in the
exact same crimson (#d90416), white (#ffffff), and obsidian (#0a0a0c) style.
"""
from __future__ import annotations

import collections
import math
from pathlib import Path
from PIL import Image, ImageDraw

REPO_ROOT = Path(__file__).resolve().parent.parent
SHEET_PATH = Path("/home/simon/Pictures/Ricebowl Mockups/Persona 5/09-icon-pack-sprite-sheet.jpeg")
OUT_DIR = REPO_ROOT / "assets" / "icons" / "phantom"
SIZE = 128

NAMES = [
    # Row 1: Core Applications
    ["app_home.png", "app_file_manager.png", "app_browser.png", "app_terminal.png",
     "app_settings.png", "app_store.png", "app_text_editor.png", "app_music_player.png"],
    # Row 2: Media & System Utilities
    ["app_photo_gallery.png", "app_video_player.png", "app_chat_messenger.png", "app_mail_client.png",
     "app_sys_monitor.png", "app_security.png", "app_calendar.png", "app_trash_empty.png"],
    # Row 3: Directory Folders
    ["folder_default.png", "folder_documents.png", "folder_downloads.png", "folder_music.png",
     "folder_pictures.png", "folder_videos.png", "folder_games.png", "folder_code.png"],
    # Row 4: File Formats
    ["file_sh.png", "file_txt.png", "file_png.png", "file_mp3.png",
     "file_mp4.png", "file_zip.png", "file_conf.png", "file_pdf.png"],
    # Row 5: Status Bar & Tray Indicators
    ["tray_start_menu.png", "tray_wifi.png", "tray_volume.png", "tray_volume_mute.png",
     "tray_battery_full.png", "tray_battery_low.png", "tray_bluetooth.png", "tray_clock.png"],
    # Row 6: System Actions & Special Rice Assets
    ["sys_power.png", "sys_reboot.png", "sys_lock.png", "sys_search.png",
     "sys_updates.png", "asset_workspace_1.png", "asset_workspace_2.png", "asset_baton_pass.png"],
]

ORIGINAL_OVERRIDES = {
    "app_home.png",
    "app_browser.png",
    "tray_start_menu.png",
    "app_security.png",
    "sys_lock.png",
}

BLACK = (10, 10, 12, 255)
WHITE = (255, 255, 255, 255)
CRIMSON = (217, 4, 22, 255)
CRIMSON_DARK = (140, 6, 18, 255)
ORANGE = (255, 110, 24, 255)
YELLOW = (255, 214, 64, 255)


def star_points(cx: float, cy: float, r_out: float, r_in: float, n: int = 5, angle_offset: float = -math.pi / 2):
    pts = []
    for i in range(n * 2):
        r = r_out if i % 2 == 0 else r_in
        a = angle_offset + i * math.pi / n
        pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    return pts


def draw_app_home() -> Image.Image:
    """Original Noir-Comic hideout house with crimson roof and 5-point star."""
    im = Image.new("RGBA", (256, 256), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    # Offset black drop shadow
    shadow_roof = [(30, 126), (132, 34), (234, 126), (206, 126), (206, 222), (58, 222), (58, 126)]
    d.polygon([(x + 8, y + 8) for x, y in shadow_roof], fill=BLACK)
    # White outer sticker border
    d.polygon([(22, 120), (126, 26), (230, 120), (202, 120), (202, 216), (50, 216), (50, 120)], fill=WHITE, outline=BLACK)
    # House body (obsidian black)
    d.polygon([(62, 114), (126, 56), (190, 114), (190, 204), (62, 204)], fill=BLACK)
    # Crimson pitched roof
    d.polygon([(34, 116), (126, 36), (218, 116), (196, 124), (126, 62), (56, 124)], fill=CRIMSON, outline=BLACK)
    # Door
    d.polygon([(106, 204), (108, 148), (144, 144), (146, 204)], fill=WHITE, outline=BLACK)
    # Attic window star
    d.polygon(star_points(126, 108, 22, 9, 5, -0.45), fill=WHITE, outline=BLACK)
    d.polygon(star_points(126, 108, 13, 5, 5, -0.45), fill=CRIMSON)
    return im.resize((SIZE, SIZE), Image.Resampling.LANCZOS)


def draw_app_browser() -> Image.Image:
    """Original Noir-Comic skewed globe inside a jagged comic speech burst."""
    im = Image.new("RGBA", (256, 256), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    burst = star_points(128, 124, 108, 84, 9, -0.25)
    d.polygon([(x + 7, y + 7) for x, y in burst], fill=BLACK)
    d.polygon(burst, fill=WHITE, outline=BLACK)
    inner = star_points(128, 124, 92, 72, 9, -0.25)
    d.polygon(inner, fill=BLACK)
    # Stylized crimson globe
    d.ellipse((68, 64, 188, 184), fill=CRIMSON, outline=WHITE, width=6)
    d.arc((98, 64, 158, 184), 0, 360, fill=WHITE, width=5)
    d.line((68, 124, 188, 124), fill=WHITE, width=5)
    d.line((78, 92, 178, 92), fill=WHITE, width=4)
    d.line((78, 156, 178, 156), fill=WHITE, width=4)
    # Corner star
    d.polygon(star_points(182, 74, 30, 12, 5, -0.3), fill=WHITE, outline=BLACK)
    d.polygon(star_points(182, 74, 18, 7, 5, -0.3), fill=CRIMSON)
    return im.resize((SIZE, SIZE), Image.Resampling.LANCZOS)


def draw_tray_start_menu() -> Image.Image:
    """Original Noir-Comic flaming 5-point Phantom star emblem (no top-hat)."""
    im = Image.new("RGBA", (256, 256), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    # Outer comic flame tongues
    flame_outer = [
        (46, 176), (34, 122), (72, 138), (68, 68), (106, 98),
        (132, 18), (156, 92), (196, 54), (190, 126), (226, 118),
        (208, 178), (178, 224), (128, 236), (74, 222),
    ]
    d.polygon([(x + 6, y + 6) for x, y in flame_outer], fill=BLACK)
    d.polygon(flame_outer, fill=CRIMSON, outline=WHITE, width=6)
    flame_mid = [
        (68, 174), (62, 132), (88, 140), (88, 88), (114, 112),
        (132, 52), (150, 108), (176, 82), (172, 134), (196, 132),
        (184, 178), (158, 206), (128, 214), (94, 206),
    ]
    d.polygon(flame_mid, fill=ORANGE)
    # Core tilted star badge
    d.polygon(star_points(128, 148, 74, 30, 5, -0.58), fill=BLACK, outline=WHITE, width=6)
    d.polygon(star_points(128, 148, 46, 18, 5, -0.58), fill=WHITE)
    d.polygon(star_points(128, 148, 28, 11, 5, -0.58), fill=CRIMSON)
    return im.resize((SIZE, SIZE), Image.Resampling.LANCZOS)


def draw_shield_lock(with_shield: bool) -> Image.Image:
    """Original Noir-Comic crimson shield + padlock (no mask motif)."""
    im = Image.new("RGBA", (256, 256), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    if with_shield:
        sh = [(128, 22), (218, 58), (204, 168), (128, 234), (52, 168), (38, 58)]
        d.polygon([(x + 7, y + 7) for x, y in sh], fill=BLACK)
        d.polygon(sh, fill=WHITE, outline=BLACK)
        sh_in = [(128, 36), (204, 68), (192, 160), (128, 218), (64, 160), (52, 68)]
        d.polygon(sh_in, fill=CRIMSON)
    # Padlock shackle
    d.arc((88, 66, 168, 152), 180, 360, fill=WHITE, width=18)
    d.arc((94, 72, 162, 146), 180, 360, fill=BLACK, width=6)
    # Padlock body
    body = [(74, 118), (186, 112), (180, 194), (68, 200)]
    d.polygon([(x + 5, y + 5) for x, y in body], fill=BLACK)
    d.polygon(body, fill=WHITE, outline=BLACK)
    body_in = [(84, 128), (176, 123), (171, 185), (79, 190)]
    d.polygon(body_in, fill=BLACK)
    # Keyhole
    d.ellipse((116, 140, 140, 164), fill=WHITE)
    d.polygon([(123, 158), (133, 158), (136, 178), (120, 178)], fill=CRIMSON)
    return im.resize((SIZE, SIZE), Image.Resampling.LANCZOS)


def is_pink_border(p: tuple[int, int, int]) -> bool:
    r, g, b = p
    return r > 105 and (r - g) > 35 and (r - b) > 30


def find_runs(mask: list[bool], min_gap: int = 8) -> list[int]:
    """Return center indices of contiguous True runs."""
    centers = []
    i = 0
    n = len(mask)
    while i < n:
        if mask[i]:
            j = i
            while j < n and mask[j]:
                j += 1
            centers.append((i + j - 1) // 2)
            i = j + min_gap
        else:
            i += 1
    return centers


def detect_grid_boxes(im: Image.Image) -> list[list[tuple[int, int, int, int]]]:
    """Detect all 6x8 square icon cell boxes via the sheet's crimson/pink borders."""
    rgb = im.convert("RGB")
    w, h = rgb.size
    px = rgb.load()

    # The 6 section horizontal borders sit near these approximate bands
    bands = [(260, 580), (600, 920), (940, 1260), (1280, 1600), (1620, 1940), (1960, 2285)]
    grid: list[list[tuple[int, int, int, int]]] = []

    for y0, y1 in bands:
        # Find horizontal border lines spanning >40% of the width
        hmask = []
        for y in range(y0, y1):
            cnt = sum(1 for x in range(80, w - 80, 4) if is_pink_border(px[x, y]))
            hmask.append(cnt > 140)
        lines = [y0 + c for c in find_runs(hmask, min_gap=15)]
        # Pick the two horizontal borders matching the ~172px square icon height
        top_y, bot_y = None, None
        best_diff = 999
        for a in range(len(lines)):
            for b in range(a + 1, len(lines)):
                span = lines[b] - lines[a]
                if 164 <= span <= 185 and abs(span - 175) < best_diff:
                    best_diff = abs(span - 175)
                    top_y, bot_y = lines[a], lines[b]
        if top_y is None:
            raise RuntimeError(f"Could not locate icon square y-bounds in band {(y0, y1)}; lines={lines}")

        # Exact 8-column boxes measured from the uniform sprite sheet grid
        # (74,249), (275,450), (475,650), (676,851), (876,1051), (1076,1251), (1277,1452), (1478,1653)
        cols = [
            (74, 249),
            (275, 450),
            (475, 650),
            (676, 851),
            (876, 1051),
            (1076, 1251),
            (1277, 1452),
            (1478, 1653),
        ]
        grid.append([(lx + 3, top_y + 3, rx - 3, bot_y - 3) for lx, rx in cols])
    return grid


def extract_with_edge_flood_fill(crop: Image.Image) -> Image.Image:
    """Remove the solid dark #0A0A0A cell background using BFS flood-fill from edges."""
    rgba = crop.convert("RGBA")
    cw, ch = rgba.size
    px = rgba.load()

    def is_bg(p: tuple[int, int, int, int]) -> bool:
        r, g, b, _ = p
        # Dark neutral cell background (keep saturated/bright icon pixels intact)
        mx = max(r, g, b)
        mn = min(r, g, b)
        return mx <= 36 and (mx - mn) <= 16

    visited = [[False] * cw for _ in range(ch)]
    q: collections.deque[tuple[int, int]] = collections.deque()

    for x in range(cw):
        for y in (0, ch - 1):
            if is_bg(px[x, y]) and not visited[y][x]:
                visited[y][x] = True
                q.append((x, y))
    for y in range(ch):
        for x in (0, cw - 1):
            if is_bg(px[x, y]) and not visited[y][x]:
                visited[y][x] = True
                q.append((x, y))

    while q:
        x, y = q.popleft()
        px[x, y] = (0, 0, 0, 0)
        for nx, ny in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)):
            if 0 <= nx < cw and 0 <= ny < ch and not visited[ny][nx]:
                if is_bg(px[nx, ny]):
                    visited[ny][nx] = True
                    q.append((nx, ny))

    # Soft anti-alias edge cleanup: feather any remaining 1px dark halo next to transparency
    for y in range(1, ch - 1):
        for x in range(1, cw - 1):
            r, g, b, a = px[x, y]
            if a == 0:
                continue
            if max(r, g, b) <= 44 and (max(r, g, b) - min(r, g, b)) <= 18:
                if any(px[nx, ny][3] == 0 for nx, ny in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1))):
                    px[x, y] = (r, g, b, 0)

    # Trim empty margins and center nicely inside a 128x128 square with padding
    bbox = rgba.getbbox()
    if bbox is None:
        return Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    trimmed = rgba.crop(bbox)
    tw, th = trimmed.size
    inner = SIZE - 12
    scale = min(inner / tw, inner / th)
    nw, nh = max(1, round(tw * scale)), max(1, round(th * scale))
    resized = trimmed.resize((nw, nh), Image.Resampling.LANCZOS)
    canvas = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    canvas.paste(resized, ((SIZE - nw) // 2, (SIZE - nh) // 2), resized)
    return canvas


def main() -> None:
    if not SHEET_PATH.is_file():
        raise SystemExit(f"Sprite sheet not found: {SHEET_PATH}")
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    im = Image.open(SHEET_PATH)
    grid = detect_grid_boxes(im)

    overrides = {
        "app_home.png": draw_app_home,
        "app_browser.png": draw_app_browser,
        "tray_start_menu.png": draw_tray_start_menu,
        "app_security.png": lambda: draw_shield_lock(True),
        "sys_lock.png": lambda: draw_shield_lock(False),
    }

    count = 0
    for r, row_boxes in enumerate(grid):
        for c, box in enumerate(row_boxes):
            name = NAMES[r][c]
            if name in overrides:
                out = overrides[name]()
            else:
                crop = im.crop(box)
                out = extract_with_edge_flood_fill(crop)
            out.save(OUT_DIR / name, format="PNG")
            count += 1
        print(f"Row {r + 1}: boxes y=({row_boxes[0][1]}..{row_boxes[0][3]}) x0={row_boxes[0][0]}..{row_boxes[-1][2]}")
    print(f"Generated {count} Phantom icons in {OUT_DIR}")


if __name__ == "__main__":
    main()
