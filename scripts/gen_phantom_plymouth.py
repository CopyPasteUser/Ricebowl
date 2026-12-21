#!/usr/bin/env python3
"""Generate original geometric assets for the RiceBowl Phantom (Noir Comic) Plymouth theme."""
from __future__ import annotations

import math
from pathlib import Path

from PIL import Image, ImageDraw

OUT = Path(__file__).resolve().parents[1] / "assets" / "plymouth" / "ricebowl-phantom"


def _star(draw: ImageDraw.ImageDraw, cx: float, cy: float, r_out: float, r_in: float,
          angle_deg: float, fill: tuple[int, int, int, int]) -> None:
    pts = []
    for i in range(10):
        a = math.radians(angle_deg + i * 36.0)
        r = r_out if i % 2 == 0 else r_in
        pts.append((cx + math.cos(a) * r, cy + math.sin(a) * r))
    draw.polygon(pts, fill=fill)


def make_logo() -> Image.Image:
    # Render at 2x supersampling then downsample with Lanczos for razor-sharp edges.
    ss = 2
    size = 180 * ss
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    _star(draw, size / 2, size / 2, 82 * ss, 32 * ss, -18, (255, 255, 255, 255))
    _star(draw, size / 2, size / 2, 72 * ss, 27 * ss, -18, (10, 10, 12, 255))
    _star(draw, size / 2, size / 2, 54 * ss, 20 * ss, -18, (217, 4, 22, 255))
    return img.resize((180, 180), Image.Resampling.LANCZOS)


def make_track() -> Image.Image:
    img = Image.new("RGBA", (260, 10), (255, 255, 255, 255))
    draw = ImageDraw.Draw(img)
    draw.rectangle((1, 1, 258, 8), fill=(10, 10, 12, 255))
    return img


def make_fill() -> Image.Image:
    return Image.new("RGBA", (256, 6), (217, 4, 22, 255))


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    make_logo().save(OUT / "logo.png")
    make_track().save(OUT / "track.png")
    make_fill().save(OUT / "fill.png")
    (OUT / "ricebowl-phantom.plymouth").write_text(
        "[Plymouth Theme]\n"
        "Name=RiceBowl Phantom\n"
        "Description=Original Noir-Comic crimson star boot splash for RiceBowl Phantom\n"
        "ModuleName=script\n\n"
        "[script]\n"
        "ImageDir=/usr/share/plymouth/themes/ricebowl-phantom\n"
        "ScriptFile=/usr/share/plymouth/themes/ricebowl-phantom/ricebowl-phantom.script\n",
        encoding="utf-8",
    )
    (OUT / "ricebowl-phantom.script").write_text(
        """# RiceBowl Phantom Noir-Comic boot splash (original geometric artwork).
Window.SetBackgroundTopColor(0.04, 0.04, 0.05);
Window.SetBackgroundBottomColor(0.14, 0.01, 0.03);

screen_w = Window.GetWidth();
screen_h = Window.GetHeight();

logo_image = Image("logo.png");
logo_sprite = Sprite(logo_image);
logo_x = screen_w / 2 - logo_image.GetWidth() / 2;
logo_y = screen_h / 2 - logo_image.GetHeight() / 2 - 28;
logo_sprite.SetPosition(logo_x, logo_y + 12, 10);
logo_sprite.SetOpacity(0);

track_image = Image("track.png");
track_sprite = Sprite(track_image);
bar_x = screen_w / 2 - track_image.GetWidth() / 2;
bar_y = screen_h / 2 + logo_image.GetHeight() / 2 + 12;
track_sprite.SetPosition(bar_x, bar_y, 10);

fill_image = Image("fill.png");
fill_sprite = Sprite();
fill_sprite.SetPosition(bar_x + 2, bar_y + 2, 11);

shown_progress = 0;
done = 0;
frame = 0;

fun draw_progress() {
    if (shown_progress > 1) shown_progress = 1;
    width = Math.Int(fill_image.GetWidth() * shown_progress);
    if (width < 8) width = 8;
    if (width > fill_image.GetWidth()) width = fill_image.GetWidth();
    fill_sprite.SetImage(fill_image.Scale(width, fill_image.GetHeight()));
}

fun refresh() {
    if (done) return;
    frame++;
    if (frame <= 45) {
        t = frame / 45;
        ease = 1 - (1 - t) * (1 - t);
        logo_sprite.SetOpacity(ease);
        logo_sprite.SetY(logo_y + 12 * (1 - ease));
    } else {
        logo_sprite.SetOpacity(1);
        logo_sprite.SetY(logo_y);
    }
    floor_progress = frame / 450;
    if (floor_progress > 0.85) floor_progress = 0.85;
    if (floor_progress > shown_progress) {
        shown_progress = floor_progress;
        draw_progress();
    }
}
Plymouth.SetRefreshFunction(refresh);

fun boot_progress(duration, progress) {
    if (progress > shown_progress) {
        shown_progress = progress;
        draw_progress();
    }
}
draw_progress();
Plymouth.SetBootProgressFunction(boot_progress);

prompt_sprite = Sprite();
bullets_sprite = Sprite();
fun clear_prompt() {
    prompt_sprite.SetOpacity(0);
    bullets_sprite.SetOpacity(0);
}
fun display_password(prompt, bullets) {
    prompt_image = Image.Text(prompt, 1.0, 1.0, 1.0);
    prompt_sprite.SetImage(prompt_image);
    prompt_sprite.SetPosition(screen_w / 2 - prompt_image.GetWidth() / 2, bar_y + 38, 20);
    prompt_sprite.SetOpacity(1);
    text = "";
    for (i = 0; i < bullets; i++) text += "*";
    bullets_image = Image.Text(text, 0.85, 0.02, 0.09);
    bullets_sprite.SetImage(bullets_image);
    bullets_sprite.SetPosition(screen_w / 2 - bullets_image.GetWidth() / 2, bar_y + 68, 20);
    bullets_sprite.SetOpacity(1);
}
Plymouth.SetDisplayPasswordFunction(display_password);
fun display_question(prompt, entry) {
    display_password(prompt, 0);
    entry_image = Image.Text(entry, 1.0, 1.0, 1.0);
    bullets_sprite.SetImage(entry_image);
    bullets_sprite.SetPosition(screen_w / 2 - entry_image.GetWidth() / 2, bar_y + 68, 20);
}
Plymouth.SetDisplayQuestionFunction(display_question);
Plymouth.SetDisplayNormalFunction(clear_prompt);

message_sprite = Sprite();
fun display_message(text) {
    message_image = Image.Text(text, 0.9, 0.9, 0.9);
    message_sprite.SetImage(message_image);
    message_sprite.SetPosition(screen_w / 2 - message_image.GetWidth() / 2, bar_y + 106, 20);
    message_sprite.SetOpacity(1);
}
fun hide_message(text) {
    message_sprite.SetOpacity(0);
}
Plymouth.SetDisplayMessageFunction(display_message);
Plymouth.SetHideMessageFunction(hide_message);

fun quit_splash() {
    done = 1;
    shown_progress = 1;
    draw_progress();
    logo_sprite.SetOpacity(1);
}
Plymouth.SetQuitFunction(quit_splash);
""",
        encoding="utf-8",
    )
    (OUT / "PROVENANCE.md").write_text(
        "# Provenance\n\n"
        "Original geometric Noir-Comic star artwork generated in-repo by "
        "`scripts/gen_phantom_plymouth.py`. No third-party logos or characters.\n",
        encoding="utf-8",
    )
    print(f"Generated Phantom Plymouth theme in {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
