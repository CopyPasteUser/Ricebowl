#!/usr/bin/env python3
"""Generate original animated XP Luna Plymouth boot splash assets."""
from __future__ import annotations

from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

OUT = Path(__file__).resolve().parents[1] / "assets" / "plymouth" / "ricebowl-xp-luna"


def _font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = [
        "/usr/share/fonts/truetype/inter/Inter-Bold.ttf" if bold else "/usr/share/fonts/truetype/inter/Inter-Regular.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ]
    for path in candidates:
        if Path(path).is_file():
            return ImageFont.truetype(path, size)
    return ImageFont.load_default()


def make_logo() -> None:
    img = Image.new("RGBA", (260, 130), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    # Original 4-tile geometric RiceBowl emblem
    tiles = [
        (110, 12, (217, 72, 59, 255)),
        (132, 12, (73, 168, 69, 255)),
        (110, 34, (47, 122, 229, 255)),
        (132, 34, (240, 180, 41, 255)),
    ]
    for x, y, color in tiles:
        draw.rounded_rectangle([x, y, x + 18, y + 18], radius=4, fill=color)
    title_font = _font(26, bold=True)
    sub_font = _font(15, bold=False)
    draw.text((130, 76), "RiceBowl", fill=(255, 255, 255, 255), font=title_font, anchor="mm")
    draw.text((130, 106), "XP Luna", fill=(128, 178, 255, 255), font=sub_font, anchor="mm")
    img.save(OUT / "logo.png")


def make_track() -> None:
    img = Image.new("RGBA", (220, 20), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    draw.rounded_rectangle([0, 0, 219, 19], radius=6, fill=(14, 18, 26, 255), outline=(140, 152, 170, 255), width=2)
    img.save(OUT / "track.png")


def make_blocks() -> None:
    img = Image.new("RGBA", (54, 12), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    for idx, color in enumerate(((48, 118, 232, 255), (68, 142, 248, 255), (96, 165, 255, 255))):
        x0 = idx * 18
        draw.rounded_rectangle([x0, 0, x0 + 14, 11], radius=3, fill=color)
    img.save(OUT / "blocks.png")


def make_masks() -> None:
    mask = Image.new("RGBA", (60, 20), (0, 0, 0, 255))
    mask.save(OUT / "mask_left.png")
    mask.save(OUT / "mask_right.png")


def write_text_files() -> None:
    (OUT / "ricebowl-xp-luna.plymouth").write_text(
        "[Plymouth Theme]\n"
        "Name=RiceBowl XP Luna\n"
        "Description=Original animated XP Luna boot splash for RiceBowl\n"
        "ModuleName=script\n\n"
        "[script]\n"
        "ImageDir=/usr/share/plymouth/themes/ricebowl-xp-luna\n"
        "ScriptFile=/usr/share/plymouth/themes/ricebowl-xp-luna/ricebowl-xp-luna.script\n",
        encoding="utf-8",
    )
    (OUT / "ricebowl-xp-luna.script").write_text(
        "# RiceBowl XP Luna animated boot splash (original geometric artwork).\n"
        "Window.SetBackgroundTopColor(0.0, 0.0, 0.0);\n"
        "Window.SetBackgroundBottomColor(0.0, 0.0, 0.0);\n\n"
        "screen_w = Window.GetWidth();\n"
        "screen_h = Window.GetHeight();\n\n"
        "logo_image = Image(\"logo.png\");\n"
        "logo_sprite = Sprite(logo_image);\n"
        "logo_sprite.SetPosition(screen_w / 2 - logo_image.GetWidth() / 2,\n"
        "                        screen_h / 2 - logo_image.GetHeight() / 2 - 28, 10);\n\n"
        "track_image = Image(\"track.png\");\n"
        "track_sprite = Sprite(track_image);\n"
        "bar_x = screen_w / 2 - track_image.GetWidth() / 2;\n"
        "bar_y = screen_h / 2 + logo_image.GetHeight() / 2 + 10;\n"
        "track_sprite.SetPosition(bar_x, bar_y, 10);\n\n"
        "blocks_image = Image(\"blocks.png\");\n"
        "blocks_sprite = Sprite(blocks_image);\n"
        "anim_x = bar_x - blocks_image.GetWidth();\n"
        "blocks_sprite.SetPosition(anim_x, bar_y + 4, 15);\n\n"
        "mask_left = Image(\"mask_left.png\");\n"
        "mask_left_sprite = Sprite(mask_left);\n"
        "mask_left_sprite.SetPosition(bar_x - mask_left.GetWidth() + 3, bar_y, 20);\n\n"
        "mask_right = Image(\"mask_right.png\");\n"
        "mask_right_sprite = Sprite(mask_right);\n"
        "mask_right_sprite.SetPosition(bar_x + track_image.GetWidth() - 3, bar_y, 20);\n\n"
        "fun refresh_callback() {\n"
        "    anim_x += 3;\n"
        "    if (anim_x > bar_x + track_image.GetWidth()) {\n"
        "        anim_x = bar_x - blocks_image.GetWidth();\n"
        "    }\n"
        "    blocks_sprite.SetPosition(anim_x, bar_y + 4, 15);\n"
        "}\n"
        "Plymouth.SetRefreshFunction(refresh_callback);\n\n"
        "prompt_sprite = Sprite();\n"
        "bullets_sprite = Sprite();\n\n"
        "fun clear_prompt() {\n"
        "    prompt_sprite.SetOpacity(0);\n"
        "    bullets_sprite.SetOpacity(0);\n"
        "}\n\n"
        "fun display_password(prompt, bullets) {\n"
        "    prompt_image = Image.Text(prompt, 1.0, 1.0, 1.0);\n"
        "    prompt_sprite.SetImage(prompt_image);\n"
        "    prompt_sprite.SetPosition(screen_w / 2 - prompt_image.GetWidth() / 2, bar_y + 40, 30);\n"
        "    prompt_sprite.SetOpacity(1);\n"
        "    text = \"\";\n"
        "    for (i = 0; i < bullets; i++) text += \"*\";\n"
        "    bullets_image = Image.Text(text, 1.0, 1.0, 1.0);\n"
        "    bullets_sprite.SetImage(bullets_image);\n"
        "    bullets_sprite.SetPosition(screen_w / 2 - bullets_image.GetWidth() / 2, bar_y + 70, 30);\n"
        "    bullets_sprite.SetOpacity(1);\n"
        "}\n"
        "Plymouth.SetDisplayPasswordFunction(display_password);\n\n"
        "fun display_question(prompt, entry) {\n"
        "    display_password(prompt, 0);\n"
        "    entry_image = Image.Text(entry, 1.0, 1.0, 1.0);\n"
        "    bullets_sprite.SetImage(entry_image);\n"
        "    bullets_sprite.SetPosition(screen_w / 2 - entry_image.GetWidth() / 2, bar_y + 70, 30);\n"
        "}\n"
        "Plymouth.SetDisplayQuestionFunction(display_question);\n"
        "Plymouth.SetDisplayNormalFunction(clear_prompt);\n\n"
        "message_sprite = Sprite();\n"
        "fun display_message(text) {\n"
        "    message_image = Image.Text(text, 0.8, 0.8, 0.8);\n"
        "    message_sprite.SetImage(message_image);\n"
        "    message_sprite.SetPosition(screen_w / 2 - message_image.GetWidth() / 2, bar_y + 110, 30);\n"
        "}\n"
        "fun hide_message(text) {\n"
        "    message_sprite.SetOpacity(0);\n"
        "}\n"
        "Plymouth.SetDisplayMessageFunction(display_message);\n"
        "Plymouth.SetHideMessageFunction(hide_message);\n",
        encoding="utf-8",
    )
    (OUT / "PROVENANCE.md").write_text(
        "# RiceBowl XP Luna Plymouth Boot Splash\n\n"
        "Original geometric artwork generated by `scripts/gen_xp_luna_plymouth.py`. "
        "No proprietary logos or assets were copied. Licence: MIT.\n",
        encoding="utf-8",
    )


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    make_logo()
    make_track()
    make_blocks()
    make_masks()
    write_text_files()


if __name__ == "__main__":
    main()
