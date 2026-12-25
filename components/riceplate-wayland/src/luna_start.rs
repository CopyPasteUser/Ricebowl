//! LX4: the schema-v13 XP Start menu painted at output resolution.
//!
//! Geometry (tiles, cascades, footer) stays in `native_menu`'s 320×304
//! logical units so pointer, keyboard and AT-SPI share one contract; this
//! painter maps every edge to output pixels with a single scale and renders
//! all text with a real face at the output pixel size (Tahoma when
//! `fonts-wine` is installed, else the embedded Liberation Sans). Panels,
//! rules, highlights and the footer are drawn natively; only the small
//! original pixel-art pictograms (12–34 logical px) are resampled.
//! Installed programs show their real PNG icon from the XDG icon theme
//! (`app_icons::start_icon`, rendered at exactly the output pixel size so it
//! stays sharp at scale 1, 1.5 and 2); anything without one keeps an
//! original glyph. No Microsoft artwork is used.

use crate::{
    app_icons,
    menu_chrome::{self, blend},
    native_menu::{self, FlyoutRow, Hit, MenuState, View},
    recent_documents::Document,
    recipe::{MenuContentKind, MenuPalette, NativeMenu, PanelStyle},
    start_fonts::StartFonts,
};

const ICON_SCRATCH_ROWS: u32 = 40;

/// Text sizes in logical pixels (scaled with the menu).
pub const TEXT_PX: f32 = 10.0;
pub const NAME_PX: f32 = 13.0;
pub const SMALL_PX: f32 = 9.0;

/// Uniform logical→output scale for a native Start surface.
pub fn scale(size: (u32, u32)) -> f64 {
    f64::from(size.1.max(1)) / f64::from(native_menu::HEIGHT)
}

/// P2-1: the face for a Start label. Titles (`px >= NAME_PX`, the user
/// name) use the real bold face; bold list rows use the regular face with
/// the 1 px synthetic emboldening, because unhinted Tahoma Bold is ~12%
/// wider than XP's hinted 8 pt Tahoma Bold and would truncate German rows.
pub(crate) fn text_face(
    fonts: &StartFonts,
    bold: bool,
    px: f32,
    size: f32,
) -> (&crate::style_art::FontSprites, bool) {
    let real = bold && px >= NAME_PX;
    let (face, synthetic) = fonts.face(real, size);
    (face, synthetic || (bold && !real))
}

/// Faces the painter will ask for at `size`; call before `paint`.
pub fn prepare_fonts(fonts: &mut StartFonts, size: (u32, u32)) {
    let s = scale(size) as f32;
    for (bold, px) in [
        (false, TEXT_PX),
        (true, NAME_PX),
        (false, SMALL_PX),
        (false, HINT_PX),
    ] {
        fonts.prepare(bold, px * s);
    }
}

struct Canvas<'a> {
    pixels: &'a mut [u8],
    w: u32,
    h: u32,
    s: f64,
}

impl Canvas<'_> {
    fn px(&self, logical: u32) -> u32 {
        (f64::from(logical) * self.s).round() as u32
    }

    /// Fill the logical rect, snapping each edge (not the size) to pixels.
    fn rect(&mut self, x: u32, y: u32, w: u32, h: u32, color: u32) {
        let (x0, y0) = (self.px(x), self.px(y));
        let (x1, y1) = (self.px(x + w), self.px(y + h));
        crate::raster::fill_rect(
            self.pixels,
            self.w,
            self.h,
            x0,
            y0,
            x1.saturating_sub(x0),
            y1.saturating_sub(y0),
            color,
        );
    }

    /// Source-over alpha-blended rect so flyout shadows darken opaque menu pixels
    /// instead of punching transparent holes through them.
    fn blend_rect(&mut self, x: u32, y: u32, w: u32, h: u32, rgb: u32, alpha: u8) {
        let (x0, y0) = (self.px(x), self.px(y));
        let x1 = self.px(x + w).min(self.w);
        let y1 = self.px(y + h).min(self.h);
        let a = u32::from(alpha);
        let sr = (rgb >> 16) & 0xff;
        let sg = (rgb >> 8) & 0xff;
        let sb = rgb & 0xff;
        for py in y0.min(self.h)..y1 {
            for px in x0.min(self.w)..x1 {
                let i = ((py * self.w + px) * 4) as usize;
                let da = u32::from(self.pixels[i + 3]);
                let out_a = a + (da * (255 - a) + 127) / 255;
                let inv = 255 - a;
                let db = u32::from(self.pixels[i]);
                let dg = u32::from(self.pixels[i + 1]);
                let dr = u32::from(self.pixels[i + 2]);
                self.pixels[i] = ((sb * a + db * inv + 127) / 255).min(255) as u8;
                self.pixels[i + 1] = ((sg * a + dg * inv + 127) / 255).min(255) as u8;
                self.pixels[i + 2] = ((sr * a + dr * inv + 127) / 255).min(255) as u8;
                self.pixels[i + 3] = out_a.min(255) as u8;
            }
        }
    }

    fn rounded(&mut self, x: u32, y: u32, w: u32, h: u32, radius: u32, color: u32) {
        let (x0, y0) = (self.px(x), self.px(y));
        let (x1, y1) = (self.px(x + w), self.px(y + h));
        crate::raster::fill_rounded_rect(
            self.pixels,
            self.w,
            self.h,
            x0,
            y0,
            x1.saturating_sub(x0),
            y1.saturating_sub(y0),
            self.px(radius).max(1),
            color,
        );
    }

    /// One output-pixel hairline at logical `y` (never blurred or doubled).
    fn hline(&mut self, x: u32, y: u32, w: u32, color: u32) {
        let (x0, x1, py) = (self.px(x), self.px(x + w), self.px(y));
        crate::raster::fill_rect(
            self.pixels,
            self.w,
            self.h,
            x0,
            py,
            x1.saturating_sub(x0),
            1,
            color,
        );
    }

    fn vline(&mut self, x: u32, y: u32, h: u32, color: u32) {
        let (y0, y1, px) = (self.px(y), self.px(y + h), self.px(x));
        crate::raster::fill_rect(
            self.pixels,
            self.w,
            self.h,
            px,
            y0,
            1,
            y1.saturating_sub(y0),
            color,
        );
    }

    /// Text whose visual centre sits at logical `center_y`.
    #[allow(clippy::too_many_arguments)]
    fn text(
        &mut self,
        fonts: &StartFonts,
        x: u32,
        center_y: f64,
        max_width: u32,
        label: &str,
        px: f32,
        bold: bool,
        color: u32,
    ) -> u32 {
        let size = px * self.s as f32;
        let (face, synthetic) = text_face(fonts, bold, px, size);
        let available = self.px(max_width);
        let fitted = fit(face, label, available);
        let top = (center_y * self.s - f64::from(size) * 0.66)
            .round()
            .max(0.0) as u32;
        let left = self.px(x);
        face.draw(
            self.pixels,
            self.w,
            self.h,
            left,
            top,
            &fitted,
            color,
            synthetic,
        );
        face.measure_text(&fitted) + u32::from(synthetic)
    }

    /// Resample one small piece of original 320-stride pixel art.
    fn art(
        &mut self,
        paint: impl FnOnce(&mut [u8]),
        source: (u32, u32, u32, u32),
        dest: (f64, f64, f64, f64),
    ) {
        let mut scratch = vec![0_u8; (native_menu::WIDTH * ICON_SCRATCH_ROWS * 4) as usize];
        paint(&mut scratch);
        let (sx, sy, sw, sh) = source;
        let (dx, dy, dw, dh) = (
            dest.0 * self.s,
            dest.1 * self.s,
            dest.2 * self.s,
            dest.3 * self.s,
        );
        let (x0, y0) = (dx.round().max(0.0) as u32, dy.round().max(0.0) as u32);
        let (x1, y1) = (
            ((dx + dw).round() as u32).min(self.w),
            ((dy + dh).round() as u32).min(self.h),
        );
        let sample = |x: i64, y: i64| -> [f64; 4] {
            if x < 0 || y < 0 || x >= i64::from(sw) || y >= i64::from(sh) {
                return [0.0; 4];
            }
            let index = (((sy + y as u32) * native_menu::WIDTH + sx + x as u32) * 4) as usize;
            let p = &scratch[index..index + 4];
            [
                f64::from(p[0]),
                f64::from(p[1]),
                f64::from(p[2]),
                f64::from(p[3]),
            ]
        };
        for py in y0..y1 {
            let fy = (f64::from(py) + 0.5 - dy) * f64::from(sh) / dh - 0.5;
            let (iy, ty) = (fy.floor() as i64, fy - fy.floor());
            for px in x0..x1 {
                let fx = (f64::from(px) + 0.5 - dx) * f64::from(sw) / dw - 0.5;
                let (ix, tx) = (fx.floor() as i64, fx - fx.floor());
                let (a, b, c, d) = (
                    sample(ix, iy),
                    sample(ix + 1, iy),
                    sample(ix, iy + 1),
                    sample(ix + 1, iy + 1),
                );
                let mut out = [0.0; 4];
                for k in 0..4 {
                    out[k] = (a[k] * (1.0 - tx) + b[k] * tx) * (1.0 - ty)
                        + (c[k] * (1.0 - tx) + d[k] * tx) * ty;
                }
                let alpha = out[3] / 255.0;
                if alpha <= 0.0 {
                    continue;
                }
                let index = ((py * self.w + px) * 4) as usize;
                if index + 4 > self.pixels.len() {
                    continue;
                }
                // Scratch pixels are opaque or fully transparent zeros, so
                // the interpolated value is already premultiplied.
                for (k, &value) in out.iter().take(3).enumerate() {
                    let dst = f64::from(self.pixels[index + k]);
                    self.pixels[index + k] =
                        (value + dst * (1.0 - alpha)).round().clamp(0.0, 255.0) as u8;
                }
                self.pixels[index + 3] = 255;
            }
        }
    }

    fn action_icon(&mut self, action: &str, selected: bool, x: f64, y: f64, size: f64) {
        if action == "search" {
            return self.art(
                |scratch| search_icon(scratch, 2, 2, selected),
                (2, 2, 13, 13),
                (x, y, size, size),
            );
        }
        self.art(
            |scratch| menu_chrome::action_icon(scratch, 2, 2, action, selected),
            (2, 2, 13, 13),
            (x, y, size, size),
        );
    }

    /// Blend a straight-alpha RGBA bitmap at its own pixel size (no
    /// resampling here: `app_icons::start_icon` already rendered it for this
    /// scale), with its top-left snapped to the logical `(x, y)`.
    fn bitmap(&mut self, bitmap: &app_icons::Bitmap, x: f64, y: f64) {
        let (x0, y0) = ((x * self.s).round() as u32, (y * self.s).round() as u32);
        let n = bitmap.size;
        for row in 0..n {
            for col in 0..n {
                let (px, py) = (x0 + col, y0 + row);
                if px >= self.w || py >= self.h {
                    continue;
                }
                let src = ((row * n + col) * 4) as usize;
                let a = u32::from(bitmap.rgba[src + 3]);
                if a == 0 {
                    continue;
                }
                let dst = ((py * self.w + px) * 4) as usize;
                if dst + 4 > self.pixels.len() {
                    continue;
                }
                for (channel, source) in [(0, 2), (1, 1), (2, 0)] {
                    let old = u32::from(self.pixels[dst + channel]);
                    let new = u32::from(bitmap.rgba[src + source]);
                    self.pixels[dst + channel] = ((new * a + old * (255 - a) + 127) / 255) as u8;
                }
                self.pixels[dst + 3] = 255;
            }
        }
    }

    /// One Start picture for `action` in a `size` logical box: the real PNG
    /// icon of an installed program when the theme has one, else the
    /// original glyph (Search has its own magnifier).
    fn glyph(
        &mut self,
        state: &MenuState,
        action: &str,
        selected: bool,
        x: f64,
        y: f64,
        size: f64,
    ) {
        let resolved = icon_action(state, action);
        if resolved.starts_with("desktop:") {
            let edge = (size * self.s).round() as u32;
            if let Some(bitmap) = state
                .app_path(resolved)
                .and_then(|path| app_icons::start_icon(path, edge))
            {
                return self.bitmap(&bitmap, x, y);
            }
        }
        self.action_icon(resolved, selected, x, y, size);
    }
}

/// Original 13 px magnifying glass (lens, gloss, handle) for Search, so it
/// no longer shares Help's question-mark tile.
pub(crate) fn search_icon(canvas: &mut [u8], x: u32, y: u32, selected: bool) {
    let (w, h) = (native_menu::WIDTH, ICON_SCRATCH_ROWS);
    let ring = if selected { 0xffff_ffff } else { 0xff1e_4e8f };
    let glass = if selected { 0xffd8_ebff } else { 0xffbf_e1fb };
    for step in 0..5_u32 {
        crate::raster::fill_rect(canvas, w, h, x + 7 + step, y + 7 + step, 3, 3, 0xffb2_7418);
    }
    crate::raster::fill_rounded_rect(canvas, w, h, x, y, 10, 10, 5, ring);
    crate::raster::fill_rounded_rect(canvas, w, h, x + 2, y + 2, 6, 6, 3, glass);
    crate::raster::fill_rect(canvas, w, h, x + 3, y + 3, 2, 1, 0xffff_ffff);
}

/// XP's Start menu has rounded top corners: clear them with an anti-aliased
/// quarter circle (premultiplied alpha, so the desktop shows through).
fn round_top_corners(c: &mut Canvas<'_>, radius: f64) {
    let r = (radius * c.s).round().max(2.0);
    let base_w = c.px(native_menu::WIDTH);
    for dy in 0..r as u32 {
        for dx in 0..r as u32 {
            let (fx, fy) = (r - f64::from(dx) - 0.5, r - f64::from(dy) - 0.5);
            let coverage = (r - (fx * fx + fy * fy).sqrt() + 0.5).clamp(0.0, 1.0);
            if coverage >= 1.0 {
                continue;
            }
            for x in [dx, base_w.saturating_sub(1 + dx)] {
                if x >= c.w || dy >= c.h {
                    continue;
                }
                let at = ((dy * c.w + x) * 4) as usize;
                if at + 4 > c.pixels.len() {
                    continue;
                }
                for k in 0..4 {
                    c.pixels[at + k] = (f64::from(c.pixels[at + k]) * coverage).round() as u8;
                }
            }
        }
    }
}

fn fit(face: &crate::style_art::FontSprites, label: &str, available: u32) -> String {
    if face.measure_text(label) <= available {
        return label.to_owned();
    }
    let end = face.fitting_prefix_end(label, available, '…');
    format!("{}…", &label[..end])
}

fn icon_action<'a>(state: &'a MenuState, action: &'a str) -> &'a str {
    match action {
        "internet" | "email" => state
            .default_app(action)
            .map_or("applications", |app| app.action.as_str()),
        "recent-documents" => "documents",
        file if file.starts_with("file:///") => "documents",
        "network" => "computer",
        "log-off" => "logout",
        _ => action,
    }
}

fn document_icon_action(name: &str) -> &'static str {
    let ext = name
        .rsplit_once('.')
        .map(|(_, ext)| ext.to_ascii_lowercase())
        .unwrap_or_default();
    match ext.as_str() {
        "png" | "jpg" | "jpeg" | "webp" | "gif" | "svg" | "bmp" => "pictures",
        "mp3" | "ogg" | "oga" | "flac" | "wav" | "m4a" | "opus" => "music",
        "html" | "htm" | "url" => "internet",
        _ => "documents",
    }
}

pub struct Inputs<'a> {
    pub menu: &'a NativeMenu,
    pub style: &'a PanelStyle,
    pub state: &'a MenuState,
    pub fonts: &'a StartFonts,
    pub logout_enabled: bool,
    pub user: &'a str,
}

fn header(c: &mut Canvas<'_>, fonts: &StartFonts, palette: MenuPalette, user: &str) {
    let rows = c.px(38);
    for py in 0..rows {
        let y = (f64::from(py) / c.s) as u32;
        let tone = if py == 0 {
            0xffd2_ecff
        } else if y <= 3 {
            blend(palette.header, 0xffb0_dcff, 174u32.saturating_sub(y * 18))
        } else if y <= 14 {
            blend(palette.header, 0xff64_a4f3, 110 - (y - 4) * 4)
        } else if y <= 29 {
            blend(palette.header, 0xff03_317c, (y - 14) * 5)
        } else {
            blend(palette.header, 0xff07_245c, 90 + (y - 30) * 10)
        };
        crate::raster::fill_rect(
            c.pixels,
            c.w,
            c.h,
            0,
            py,
            c.w.min(c.px(native_menu::WIDTH)),
            1,
            tone,
        );
    }
    let base_w = c.px(native_menu::WIDTH).max(1);
    for col in 0..base_w {
        let dist = ((col as f32 / base_w as f32) - 0.5).abs() * 2.0;
        let glow = ((1.0 - dist * dist).max(0.0) * 255.0).round() as u32;
        let top_rule = blend(0xff0b_3a8e, 0xffe7_9a3c, glow);
        let bot_rule = blend(0xff14_4fa8, 0xffff_d28a, glow);
        crate::raster::fill_rect(c.pixels, c.w, c.h, col, rows.saturating_sub(2), 1, 1, top_rule);
        crate::raster::fill_rect(c.pixels, c.w, c.h, col, rows.saturating_sub(1), 1, 1, bot_rule);
    }
    // Original penguin user picture (resampled pixel art) in a white frame.
    c.rounded(5, 2, 34, 34, 4, 0xffff_ffff);
    c.art(
        |scratch| menu_chrome::header(scratch, palette),
        (6, 3, 32, 32),
        (6.0, 3.0, 32.0, 32.0),
    );
    // Name with a soft drop shadow, as XP's account banner.
    c.text(fonts, 46, 20.0, 260, user, NAME_PX, true, 0xff0b_2a66);
    c.text(
        fonts,
        45,
        19.0,
        260,
        user,
        NAME_PX,
        true,
        palette.header_foreground,
    );
}

fn shelf(c: &mut Canvas<'_>, palette: MenuPalette) {
    let split = native_menu::COLUMNS_SPLIT;
    let (top, bottom) = (c.px(38), c.px(native_menu::LUNA_FOOTER_Y));
    let (split_px, width_px) = (c.px(split), c.px(native_menu::WIDTH));
    for py in top..bottom {
        let progress = (py - top) * 255 / (bottom - top).max(1);
        let warm = blend(palette.background, 0xfff0_e9d9, progress / 13);
        crate::raster::fill_rect(c.pixels, c.w, c.h, 0, py, split_px, 1, warm);
        let blue = blend(palette.selection, 0xffff_ffff, 5 + 43 * progress / 255);
        crate::raster::fill_rect(
            c.pixels,
            c.w,
            c.h,
            split_px,
            py,
            width_px - split_px,
            1,
            blue,
        );
    }
    let h = native_menu::LUNA_FOOTER_Y - 39;
    c.vline(split, 39, h, 0xff71_96d0);
    crate::raster::fill_rect(
        c.pixels,
        c.w,
        c.h,
        split_px + 1,
        c.px(39),
        1,
        c.px(39 + h) - c.px(39),
        0xfff4_faff,
    );
    crate::raster::fill_rect(
        c.pixels,
        c.w,
        c.h,
        width_px - 1,
        top,
        1,
        bottom - top,
        0xff86_a7d5,
    );
    crate::raster::fill_rect(c.pixels, c.w, c.h, 0, top, 1, bottom - top, 0xff86_a7d5);
}

fn left_rule(c: &mut Canvas<'_>, y: u32) {
    let span = native_menu::COLUMNS_SPLIT - 20;
    c.hline(10, y, span, 0xffbd_bab0);
    let py = c.px(y) + 1;
    let (x0, x1) = (c.px(10), c.px(10 + span));
    crate::raster::fill_rect(c.pixels, c.w, c.h, x0, py, x1 - x0, 1, 0xffff_ffff);
}

fn right_rule(c: &mut Canvas<'_>, y: u32) {
    let x = native_menu::COLUMNS_SPLIT + 8;
    let span = native_menu::WIDTH - native_menu::COLUMNS_SPLIT - 18;
    c.hline(x, y, span, 0xffa7_c5e8);
    let py = c.px(y) + 1;
    let (x0, x1) = (c.px(x), c.px(x + span));
    crate::raster::fill_rect(c.pixels, c.w, c.h, x0, py, x1 - x0, 1, 0xfff7_ffff);
}

fn footer(
    c: &mut Canvas<'_>,
    fonts: &StartFonts,
    palette: MenuPalette,
    hovered: Option<Hit>,
    logout: bool,
    language: crate::ui_language::Language,
) {
    let top = native_menu::LUNA_FOOTER_Y;
    let (y0, y1) = (c.px(top), c.px(native_menu::HEIGHT));
    let base_w = c.px(native_menu::WIDTH);
    for py in y0..y1 {
        let local = ((f64::from(py - y0)) / c.s) as u32;
        let shade = if local < 3 {
            blend(palette.header, 0xffa3_cfff, 115 - local * 20)
        } else if local < 17 {
            blend(palette.header, 0xff2e_73d1, 46)
        } else {
            blend(palette.header, 0xff00_174e, 40 + (local - 17) * 5)
        };
        crate::raster::fill_rect(c.pixels, c.w, c.h, 0, py, base_w, 1, shade);
    }
    crate::raster::fill_rect(c.pixels, c.w, c.h, 0, y0, base_w, 1, 0xffac_d5ff);
    for (rect, hit, label, tint, glyph, enabled) in [
        (
            native_menu::LUNA_LOCK_RECT,
            Hit::FooterLock,
            language.label("Lock", "Sperren"),
            0xff3d_70be_u32,
            0_u8,
            true,
        ),
        (
            native_menu::LUNA_START_LOGOFF_RECT,
            Hit::FooterLogout,
            language.label("Log Off", "Abmelden"),
            0xffb7_7a12,
            1,
            logout,
        ),
        (
            native_menu::LUNA_START_TURNOFF_RECT,
            Hit::FooterTurnOff,
            language.label("Turn Off Computer", "Ausschalten"),
            0xffc2_3a22,
            2,
            true,
        ),
    ] {
        let hover = hovered == Some(hit) && enabled;
        let span = rect.1 - rect.0;
        // XP footer: a small glossy square icon followed by white text.
        let icon_x = rect.0 + 4;
        let base = if enabled { tint } else { 0xff64_7895 };
        if hover {
            c.rounded(
                rect.0,
                top + 3,
                span,
                22,
                3,
                blend(palette.header, 0xffff_ffff, 60),
            );
        }
        c.rounded(icon_x, top + 5, 18, 18, 4, blend(base, 0xff00_1039, 94));
        c.rounded(
            icon_x + 1,
            top + 6,
            16,
            16,
            3,
            blend(base, 0xffff_ffff, if hover { 80 } else { 30 }),
        );
        match glyph {
            0 => {
                c.rounded(icon_x + 5, top + 8, 8, 8, 4, 0xffde_ecff);
                c.rect(icon_x + 4, top + 12, 10, 7, 0xffff_cb68);
            }
            1 => {
                // Authentic XP amber Key icon for Log Off.
                let key_ink = if enabled { 0xffff_f6d6 } else { 0xffa5_b5c9 };
                c.rounded(icon_x + 3, top + 10, 7, 7, 3, key_ink);
                c.rounded(icon_x + 5, top + 12, 3, 3, 1, blend(base, 0xffff_ffff, 30));
                c.rect(icon_x + 9, top + 13, 6, 2, key_ink);
                c.rect(icon_x + 12, top + 15, 2, 2, key_ink);
                c.rect(icon_x + 14, top + 15, 1, 2, key_ink);
            }
            _ => {
                c.rounded(
                    icon_x + 4,
                    top + 9,
                    10,
                    10,
                    5,
                    if enabled { 0xffff_f2d8 } else { 0xffa5_b5c9 },
                );
                c.rounded(icon_x + 6, top + 11, 6, 6, 3, blend(base, 0xffff_ffff, 30));
                c.rect(
                    icon_x + 8,
                    top + 7,
                    2,
                    7,
                    if enabled { 0xffff_f2d8 } else { 0xffa5_b5c9 },
                );
            }
        }
        let color = if enabled { 0xffff_ffff } else { 0xffb4_c3d8 };
        c.text(
            fonts,
            icon_x + 22,
            f64::from(top) + 14.5,
            span.saturating_sub(26),
            label,
            TEXT_PX,
            false,
            color,
        );
    }
}

fn disabled_color(style: &PanelStyle) -> u32 {
    if style.disabled != 0 {
        style.disabled
    } else {
        0xff8c_8c8c
    }
}

/// Gap between a disabled row's label and its right-aligned reason.
const HINT_GAP: u32 = 3;
/// A reason narrower than this would be an ellipsis alone: omit it instead.
const MIN_HINT_ROOM: u32 = 14;
/// Reason text size: smaller than the label so the longest German pair
/// ("Drucker und Faxgeräte" + "Kein Dienst") still shares a 174 px row.
const HINT_PX: f32 = 8.0;

/// Short on-row reason for a disabled right-column entry (msgid, English).
/// The long form stays in `MenuState::unavailable_reason` (notice, AT-SPI);
/// this one is what fits beside the label without hover. Entries whose
/// reason is not known (or that are enabled) return `None`: nothing is
/// guessed.
pub(crate) fn disabled_hint(state: &MenuState, action: &str) -> Option<&'static str> {
    use crate::start_backends::Printers;
    match action {
        "pictures" | "music" => state.unavailable_reason(action).map(|_| "No folder"),
        "printers" => match state.printers() {
            Printers::Available => None,
            Printers::Unknown => Some("Checking…"),
            Printers::NoCups => Some("No service"),
            Printers::NoPrinters => Some("No printers"),
            Printers::NoSettingsTool => Some("No tool"),
        },
        _ => None,
    }
}

/// Logical width of a reason's text, rounded up.
fn hint_room(c: &Canvas<'_>, fonts: &StartFonts, hint: &str) -> u32 {
    let size = HINT_PX * c.s as f32;
    let (face, synthetic) = text_face(fonts, false, HINT_PX, size);
    let wide = face.measure_text(hint) + u32::from(synthetic);
    (f64::from(wide) / c.s).ceil() as u32
}

fn tiles(c: &mut Canvas<'_>, input: &Inputs<'_>, palette: MenuPalette, highlight: bool) {
    let (menu, state, fonts) = (input.menu, input.state, input.fonts);
    let Some(start) = menu.start.as_ref() else {
        return;
    };
    let sections = state.start_sections_for_paint(menu, start);
    let mut right_seen = false;
    left_rule(c, native_menu::START_ALL_PROGRAMS_Y - 4);
    for section in &sections {
        let right = section.x >= native_menu::COLUMNS_SPLIT;
        // XP: the first right-hand group (My Documents ... My Computer) is bold.
        let first_right_group = right && !right_seen;
        if right {
            if right_seen {
                right_rule(c, section.top);
            }
            right_seen = true;
        } else if section.kind == MenuContentKind::Frequent
            && section
                .items
                .first()
                .is_some_and(|tile| tile.y > section.top + 1)
        {
            left_rule(c, section.top);
        }
        for tile in &section.items {
            let selected = highlight && tile.index == state.selected;
            let available = state.action_available(tile.action, input.logout_enabled);
            if selected {
                c.rounded(
                    tile.x + 1,
                    tile.y + 1,
                    tile.width - 2,
                    tile.height - 2,
                    2,
                    palette.header,
                );
            }
            let fg = if !available {
                disabled_color(input.style)
            } else if selected {
                palette.header_foreground
            } else {
                palette.foreground
            };
            let label = state.visible_label(menu, tile.action, input.logout_enabled);
            let (th, ty) = (f64::from(tile.height), f64::from(tile.y));
            match section.kind {
                MenuContentKind::Pinned => {
                    let icon = (th - 4.0).min(26.0);
                    c.glyph(
                        state,
                        tile.action,
                        selected,
                        f64::from(tile.x) + 3.0,
                        ty + (th - icon) / 2.0,
                        icon,
                    );
                    let (text_x, width, _) = label_box(tile, section.kind, first_right_group);
                    let sub = state
                        .default_app(tile.action)
                        .map(|app| app.name.as_str())
                        .or_else(|| {
                            state
                                .unavailable_reason(tile.action)
                                .map(|reason| state.language.tr(reason))
                        })
                        .unwrap_or("");
                    c.text(
                        fonts,
                        text_x,
                        ty + th * 0.34,
                        width,
                        label,
                        TEXT_PX,
                        true,
                        fg,
                    );
                    let sub_color = if selected {
                        palette.header_foreground
                    } else {
                        0xff6d_6d6d
                    };
                    c.text(
                        fonts,
                        text_x,
                        ty + th * 0.74,
                        width,
                        sub,
                        SMALL_PX,
                        false,
                        sub_color,
                    );
                }
                _ if tile.action == "applications" => {
                    let (text_x, width, _) = label_box(tile, section.kind, first_right_group);
                    let w = c.text(
                        fonts,
                        text_x,
                        ty + th / 2.0,
                        width,
                        state.ui("All Programs", "Alle Programme"),
                        TEXT_PX,
                        true,
                        fg,
                    );
                    let chevron_x = f64::from(text_x + 4) + f64::from(w) / c.s;
                    c.art(
                        |scratch| menu_chrome::all_programs_chevron(scratch, 2, 2, selected),
                        (2, 2, 17, 17),
                        (chevron_x, ty + (th - 15.0) / 2.0, 15.0, 15.0),
                    );
                }
                _ => {
                    let icon = (th - 4.0).clamp(10.0, 18.0);
                    c.glyph(
                        state,
                        tile.action,
                        selected,
                        f64::from(tile.x) + 4.0,
                        ty + (th - icon) / 2.0,
                        icon,
                    );
                    // Only My Recent Documents cascades; the rest act.
                    let arrow = tile.action == "recent-documents";
                    let (text_x, width, _) = label_box(tile, section.kind, first_right_group);
                    // A disabled entry says why on the row itself (no hover
                    // needed): a short, right-aligned note in the same grey.
                    // The label keeps priority; the note shrinks (with an
                    // ellipsis) rather than overlap it.
                    c.text(
                        fonts,
                        text_x,
                        ty + th / 2.0,
                        width,
                        label,
                        TEXT_PX,
                        first_right_group,
                        fg,
                    );
                    if let Some(msgid) = (!available)
                        .then(|| disabled_hint(state, tile.action))
                        .flatten()
                    {
                        let hint = state.language.tr(msgid);
                        let (lface, lsyn) =
                            text_face(fonts, first_right_group, TEXT_PX, TEXT_PX * c.s as f32);
                        let label_w = (f64::from(lface.measure_text(label) + u32::from(lsyn)) / c.s)
                            .ceil() as u32;
                        let spare = width.saturating_sub(label_w + HINT_GAP);
                        let wanted = hint_room(c, fonts, hint);
                        let room = wanted.min(spare);
                        if room >= MIN_HINT_ROOM {
                            c.text(
                                fonts,
                                text_x + width - room,
                                ty + th / 2.0,
                                room,
                                hint,
                                HINT_PX,
                                false,
                                fg,
                            );
                        }
                    }
                    if arrow {
                        submenu_arrow(c, tile.x + tile.width - 9, tile.y + tile.height / 2, fg);
                    }
                }
            }
        }
    }
}

/// Where a Start tile's label starts, how much room it has and whether it
/// is bold: the ONE geometry the painter and the truncation test share.
pub(crate) fn label_box(
    tile: &native_menu::MenuTile<'_>,
    kind: MenuContentKind,
    first_right_group: bool,
) -> (u32, u32, bool) {
    let th = f64::from(tile.height);
    match kind {
        MenuContentKind::Pinned => {
            let icon = (th - 4.0).min(26.0);
            let text_x = tile.x + 6 + icon as u32;
            (text_x, tile.width.saturating_sub(text_x - tile.x + 4), true)
        }
        _ if tile.action == "applications" => (tile.x + 24, tile.width.saturating_sub(46), true),
        _ => {
            let icon = (th - 4.0).clamp(10.0, 18.0);
            let arrow = tile.action == "recent-documents";
            let text_x = tile.x + 7 + icon as u32;
            let width = tile
                .width
                .saturating_sub(text_x - tile.x + if arrow { 11 } else { 4 });
            (text_x, width, first_right_group)
        }
    }
}

/// Every painted Start label with its room: `(action, label, room, bold)`.
#[cfg(test)]
pub(crate) fn start_label_boxes<'a>(
    state: &'a MenuState,
    menu: &'a crate::recipe::NativeMenu,
) -> Vec<(&'a str, &'a str, u32, bool)> {
    let Some(start) = menu.start.as_ref() else {
        return Vec::new();
    };
    let mut out = Vec::new();
    let mut right_seen = false;
    for section in state.start_sections_for_paint(menu, start) {
        let right = section.x >= native_menu::COLUMNS_SPLIT;
        let first_right_group = right && !right_seen;
        right_seen |= right;
        for tile in &section.items {
            let (_, room, bold) = label_box(tile, section.kind, first_right_group);
            let label = if section.kind != MenuContentKind::Pinned && tile.action == "applications"
            {
                state.ui("All Programs", "Alle Programme")
            } else {
                state.visible_label(menu, tile.action, true)
            };
            out.push((tile.action, label, room, bold));
        }
    }
    out
}

fn submenu_arrow(c: &mut Canvas<'_>, x: u32, center_y: u32, color: u32) {
    // A small solid ▸ drawn per output row.
    let (x0, cy) = (c.px(x), c.px(center_y));
    let half = c.px(4).max(3);
    for dy in 0..=half * 2 {
        let reach = half - dy.abs_diff(half);
        crate::raster::fill_rect(
            c.pixels,
            c.w,
            c.h,
            x0,
            (cy + dy).saturating_sub(half),
            reach.max(1),
            1,
            color,
        );
    }
}

fn flyouts(c: &mut Canvas<'_>, input: &Inputs<'_>, palette: MenuPalette) {
    let state = input.state;
    let fonts = input.fonts;
    for column in state.flyout_columns(input.menu) {
        let (x, y, w, h) = (column.x, column.y, column.width, column.height());
        // Source-over drop shadow, XP's blue frame and white body.
        c.blend_rect(x + 2, y + 2, w, h, 0x0000_0000, 0x55);
        c.rect(x, y, w, h, 0xff7a_96df);
        c.rect(x + 1, y + 1, w - 2, h - 2, 0xffff_ffff);
        for (visible, row) in column.rows.iter().enumerate() {
            let (rx, ry, rw, rh) = column.row_rect(visible);
            let selected = column.selected == Some(column.first + visible)
                && !matches!(row, FlyoutRow::Note(_));
            if selected {
                let fill = if column.focused {
                    palette.header
                } else {
                    0xffcb_dffa
                };
                c.rect(rx, ry, rw, rh, fill);
            }
            let fg = if selected && column.focused {
                palette.header_foreground
            } else {
                palette.foreground
            };
            let center = f64::from(ry) + f64::from(rh) / 2.0;
            let icon_y = f64::from(ry) + (f64::from(rh) - 16.0) / 2.0;
            match row {
                FlyoutRow::Category(category, count) => {
                    c.action_icon("applications", selected, f64::from(rx) + 3.0, icon_y, 16.0);
                    let label = state.category_label(*category);
                    let _ = count;
                    c.text(fonts, rx + 22, center, rw - 36, label, TEXT_PX, false, fg);
                    submenu_arrow(c, rx + rw - 9, ry + rh / 2, fg);
                }
                FlyoutRow::App(action) => {
                    c.glyph(state, action, selected, f64::from(rx) + 3.0, icon_y, 16.0);
                    c.text(
                        fonts,
                        rx + 22,
                        center,
                        rw - 26,
                        state.label(action),
                        TEXT_PX,
                        false,
                        fg,
                    );
                }
                FlyoutRow::Document(Document { name, .. }) => {
                    let doc_icon = document_icon_action(name);
                    c.action_icon(doc_icon, selected, f64::from(rx) + 3.0, icon_y, 16.0);
                    c.text(fonts, rx + 22, center, rw - 26, name, TEXT_PX, false, fg);
                }
                FlyoutRow::Note(note) => {
                    c.text(
                        fonts,
                        rx + 8,
                        center,
                        rw - 12,
                        state.language.tr(note),
                        TEXT_PX,
                        false,
                        0xff80_8080,
                    );
                }
            }
        }
        if column.total > column.rows.len() {
            // Bounded list: a scroll position hint, not a fake control.
            let more = state.language.trf(
                "{}–{} of {}",
                &[
                    &(column.first + 1),
                    &(column.first + column.rows.len()),
                    &column.total,
                ],
            );
            c.text(
                fonts,
                x + w - 64,
                f64::from(y + h) - 2.0,
                60,
                &more,
                SMALL_PX - 1.5,
                false,
                0xff9a_9a9a,
            );
        }
    }
}

/// Generic Search / Saved result list (same rows as `MenuState::hit`).
fn list_view(c: &mut Canvas<'_>, input: &Inputs<'_>, palette: MenuPalette) {
    let (menu, state, fonts) = (input.menu, input.state, input.fonts);
    let base_w = c.px(native_menu::WIDTH);
    for py in c.px(38)..c.px(native_menu::LUNA_FOOTER_Y) {
        crate::raster::fill_rect(c.pixels, c.w, c.h, 0, py, base_w, 1, palette.background);
    }
    let title = match state.view {
        View::Saved => state
            .language
            .trf("Saved actions: {}", &[&state.actions(menu).len()]),
        _ => state
            .language
            .trf("Search: {}", &[&state.displayed_query()]),
    };
    c.text(
        fonts,
        12,
        95.0,
        210,
        &title,
        TEXT_PX,
        true,
        palette.foreground,
    );
    if state.view == View::Search {
        // Say plainly what Search covers; it never indexes the whole disk.
        for (line, text) in state.search_scope().iter().enumerate() {
            c.text(
                fonts,
                12,
                52.0 + line as f64 * 12.0,
                296,
                text,
                SMALL_PX,
                false,
                0xff4a_5f86,
            );
        }
    }
    let actions = state.actions(menu);
    if actions.is_empty() {
        let empty = state.language.tr(if state.view == View::Saved {
            "No saved actions"
        } else {
            "No matching actions"
        });
        c.text(
            fonts,
            17,
            139.0,
            290,
            empty,
            TEXT_PX,
            false,
            palette.foreground,
        );
    }
    let first = state.first_action_row();
    for (row, action) in actions
        .iter()
        .skip(first)
        .take(native_menu::VISIBLE_ACTIONS)
        .enumerate()
    {
        let index = first + row;
        let top = native_menu::ACTION_TOP + row as u32 * native_menu::ACTION_HEIGHT;
        let selected = index == state.selected;
        if selected {
            c.rounded(
                8,
                top + 2,
                native_menu::WIDTH - 16,
                native_menu::ACTION_HEIGHT - 4,
                3,
                palette.header,
            );
        }
        let fg = if selected {
            palette.header_foreground
        } else {
            palette.foreground
        };
        c.glyph(state, action, selected, 14.0, f64::from(top) + 12.0, 18.0);
        let label = state.visible_label(menu, action, input.logout_enabled);
        c.text(
            fonts,
            40,
            f64::from(top) + 21.0,
            270,
            label,
            TEXT_PX,
            false,
            fg,
        );
    }
    if let Some((first, last, total)) = state.page_status(menu, native_menu::VISIBLE_ACTIONS) {
        // On the title's line, ending where the rows below end.
        let status = state
            .language
            .trf("{first}–{last} of {total}", &[&first, &last, &total]);
        let (face, _) = text_face(fonts, false, SMALL_PX, SMALL_PX * c.s as f32);
        let width = (f64::from(face.measure_text(&status)) / c.s).ceil() as u32;
        c.text(
            fonts,
            native_menu::WIDTH.saturating_sub(12 + width),
            95.0,
            width + 1,
            &status,
            SMALL_PX,
            false,
            0xff6d_6d6d,
        );
    }
}

/// Paint the whole native Start surface (`size` is in output pixels).
pub fn paint(pixels: &mut [u8], size: (u32, u32), input: &Inputs<'_>) {
    let Some(palette) = input.menu.palette else {
        return;
    };
    // Cascade extension area stays fully transparent.
    pixels.fill(0);
    let mut c = Canvas {
        pixels,
        w: size.0,
        h: size.1,
        s: scale(size),
    };
    let base_w = c.px(native_menu::WIDTH);
    crate::raster::fill_rect(c.pixels, c.w, c.h, 0, 0, base_w, c.h, palette.background);
    header(&mut c, input.fonts, palette, input.user);
    round_top_corners(&mut c, 7.0);
    let state = input.state;
    if matches!(state.view, View::Search | View::Saved)
        || (state.view == View::Programs && !state.flyout().programs)
    {
        list_view(&mut c, input, palette);
    } else {
        shelf(&mut c, palette);
        tiles(
            &mut c,
            input,
            palette,
            state.view == View::Groups && !state.flyout().recent && !state.selection_hidden,
        );
        if state.view == View::Programs {
            let query = state.displayed_query();
            if !query.is_empty() {
                c.text(
                    input.fonts,
                    10,
                    48.0,
                    150,
                    &state.language.trf("Find: {query}", &[&query]),
                    SMALL_PX,
                    true,
                    palette.foreground,
                );
            }
        }
    }
    if let Some(notice) = state.notice {
        c.rounded(8, 40, native_menu::COLUMNS_SPLIT - 12, 15, 3, 0xffff_ffe1);
        c.text(
            input.fonts,
            12,
            47.5,
            native_menu::COLUMNS_SPLIT - 20,
            state.language.tr(notice),
            SMALL_PX,
            false,
            0xff40_3000,
        );
    }
    footer(
        &mut c,
        input.fonts,
        palette,
        state.footer_hover,
        input.logout_enabled,
        state.language,
    );
    flyouts(&mut c, input, palette);
}

#[cfg(test)]
mod tests {
    use super::*;

    fn luna() -> PanelStyle {
        crate::recipe::parse(
            include_str!("../../../examples/wayland/xp-luna-columns.json"),
            Some("xp-luna-columns"),
        )
        .unwrap()
    }

    fn render(state: &MenuState, size: (u32, u32)) -> Vec<u8> {
        let style = luna();
        let mut fonts = StartFonts::from_sources(None);
        prepare_fonts(&mut fonts, size);
        let mut pixels = vec![0x55; (size.0 * size.1 * 4) as usize];
        paint(
            &mut pixels,
            size,
            &Inputs {
                menu: style.menu.as_ref().unwrap(),
                style: &style,
                state,
                fonts: &fonts,
                logout_enabled: true,
                user: "xpuser",
            },
        );
        pixels
    }

    fn pixel(pixels: &[u8], width: u32, x: u32, y: u32) -> u32 {
        let index = ((y * width + x) * 4) as usize;
        u32::from_le_bytes(pixels[index..index + 4].try_into().unwrap())
    }

    #[test]
    fn start_is_painted_at_output_resolution_with_crisp_rules_and_text() {
        let mut state = MenuState::default();
        state.open();
        let background = luna().menu.unwrap().palette.unwrap().background;
        for size in [(400, 380), (480, 456), (560, 532), (600, 570)] {
            let pixels = render(&state, size);
            let s = scale(size);
            let px = |v: u32| (f64::from(v) * s).round() as u32;
            // The column divider is one output pixel wide, not a blurred band.
            let split = px(native_menu::COLUMNS_SPLIT);
            let y = px(150);
            assert_eq!(pixel(&pixels, size.0, split, y), 0xff71_96d0, "{size:?}");
            assert_ne!(pixel(&pixels, size.0, split - 1, y), 0xff71_96d0);
            // Real glyph ink in the footer label ("Turn Off Computer").
            let (x0, x1) = (px(200), px(300));
            let rows = px(native_menu::LUNA_FOOTER_Y + 8)..px(native_menu::LUNA_FOOTER_Y + 22);
            let white = rows
                .flat_map(|y| (x0..x1).map(move |x| (x, y)))
                .filter(|&(x, y)| {
                    let p = pixel(&pixels, size.0, x, y);
                    (0..3).all(|k| (p >> (8 * k)) & 0xff > 0xd0)
                })
                .count();
            assert!(white > 20, "{size:?}: {white}");
            // No Find/Saved header buttons: the banner's right edge is the
            // blue gradient, never the menu background colour.
            for x in px(native_menu::WIDTH - 116)..px(native_menu::WIDTH - 4) {
                assert_ne!(pixel(&pixels, size.0, x, px(16)), background);
            }
        }
    }

    #[test]
    fn cascade_area_is_transparent_outside_its_columns() {
        let style = luna();
        let menu = style.menu.as_ref().unwrap();
        let mut state = MenuState::default();
        state.open();
        state.show_recent_from(crate::recent_documents::Recent::Unavailable(
            "No recent documents",
        ));
        let wide =
            native_menu::start_surface_size((400, 380), state.start_logical_width(menu), 1016);
        assert_eq!(wide, (588, 380));
        let pixels = render(&state, wide);
        // Below the flyout, the extension is fully transparent.
        assert_eq!(pixel(&pixels, wide.0, 580, 370) >> 24, 0);
        // Inside the flyout: the white body.
        let column = &state.flyout_columns(menu)[0];
        let x = (f64::from(column.x + 100) * 1.25) as u32;
        let y = (f64::from(column.y + column.height() - 2) * 1.25) as u32;
        assert_eq!(pixel(&pixels, wide.0, x, y), 0xffff_ffff);
    }

    #[test]
    fn recent_documents_flyout_and_search_scope_are_painted() {
        let style = luna();
        let menu = style.menu.as_ref().unwrap();
        let size = (400, 380);
        let s = scale(size);
        let at = |x: u32, y: u32| {
            (
                (f64::from(x) * s).round() as u32,
                (f64::from(y) * s).round() as u32,
            )
        };
        let wide = (native_menu::start_surface_size(size, 620, 2000).0, size.1);
        let mut state = MenuState::default();
        state.open();
        state.set_start_viewport(620);
        state.show_recent_from(crate::recent_documents::Recent::Unavailable(
            "No recent documents",
        ));
        assert!(state.flyout_columns(menu).len() == 1);
        let column_y = state.flyout_columns(menu)[0].y;
        let pixels = render(&state, wide);
        // White flyout body inside the blue frame, transparent below it.
        let (x, y) = at(322, column_y + 4);
        assert_eq!(pixel(&pixels, wide.0, x, y), 0xffff_ffff);
        let (x, y) = at(322, 290);
        assert_eq!(pixel(&pixels, wide.0, x, y), 0);
        // Search states what it covers.
        let background = menu.palette.unwrap().background;
        let mut state = MenuState::default();
        state.open();
        state.start_search();
        let pixels = render(&state, size);
        let (x0, x1) = at(12, 308);
        let (y0, y1) = at(48, 66);
        let ink = (y0..y1)
            .flat_map(|y| (x0..x1).map(move |x| (x, y)))
            .filter(|&(x, y)| pixel(&pixels, size.0, x, y) != background)
            .count();
        assert!(ink > 30, "scope text ink: {ink}");
    }

    // ----- P1-2 Start correctness -----

    use std::path::{Path, PathBuf};

    fn temp_dir(tag: &str) -> PathBuf {
        let dir = std::env::temp_dir().join(format!(
            "riceplate-start-{tag}-{}-{}",
            std::process::id(),
            std::time::SystemTime::now()
                .duration_since(std::time::UNIX_EPOCH)
                .unwrap()
                .as_nanos()
        ));
        std::fs::create_dir_all(&dir).unwrap();
        dir
    }

    /// A 32 px icon: left half `a`, right half `b`, fully opaque.
    fn write_icon(path: &Path, a: [u8; 3], b: [u8; 3]) {
        let mut encoder = png::Encoder::new(std::fs::File::create(path).unwrap(), 32, 32);
        encoder.set_color(png::ColorType::Rgba);
        encoder.set_depth(png::BitDepth::Eight);
        let mut writer = encoder.write_header().unwrap();
        let data: Vec<u8> = (0..32 * 32)
            .flat_map(|i| {
                let c = if i % 32 < 16 { a } else { b };
                [c[0], c[1], c[2], 255]
            })
            .collect();
        writer.write_image_data(&data).unwrap();
    }

    fn app_with_icon(dir: &Path, id: &str, icon: Option<&Path>) -> crate::installed_apps::App {
        let desktop = dir.join(id);
        let mut text = String::from("[Desktop Entry]\nType=Application\nName=Demo\n");
        if let Some(icon) = icon {
            text.push_str(&format!("Icon={}\n", icon.display()));
        }
        std::fs::write(&desktop, text).unwrap();
        crate::installed_apps::App {
            action: format!("desktop:{id}"),
            name: id.trim_end_matches(".desktop").to_owned(),
            search_text: id.to_owned(),
            path: desktop,
            category: crate::installed_apps::Category::Other,
        }
    }

    fn state_with(apps: Vec<crate::installed_apps::App>) -> MenuState {
        let mut state = MenuState::default();
        state.apps = apps;
        state.open();
        state
    }

    fn tile_of<'a>(
        state: &'a MenuState,
        menu: &'a crate::recipe::NativeMenu,
        action: &str,
    ) -> native_menu::MenuTile<'a> {
        state
            .start_tiles(menu)
            .into_iter()
            .find(|tile| tile.action == action)
            .unwrap_or_else(|| panic!("{action} tile"))
    }

    fn rgb(p: u32) -> [u8; 3] {
        [(p >> 16) as u8, (p >> 8) as u8, p as u8]
    }

    /// Every pixel of the physical `edge` square at logical `(x, y)`.
    fn square(pixels: &[u8], width: u32, s: f64, x: f64, y: f64, edge: u32) -> Vec<u32> {
        let (x0, y0) = ((x * s).round() as u32, (y * s).round() as u32);
        (y0..y0 + edge)
            .flat_map(|py| (x0..x0 + edge).map(move |px| pixel(pixels, width, px, py)))
            .collect()
    }

    #[test]
    fn installed_programs_show_their_own_png_icon_crisp_at_scale_1_1_5_and_2() {
        let dir = temp_dir("icons");
        let (left, right) = ([210, 30, 40], [30, 120, 220]);
        let icon = dir.join("demo.png");
        write_icon(&icon, left, right);
        // firefox.desktop makes the pinned Internet tile resolve to this app;
        // the others fill the MFU list.
        let style = luna();
        let menu = style.menu.as_ref().unwrap();
        let state = state_with(vec![
            app_with_icon(&dir, "firefox.desktop", Some(&icon)),
            app_with_icon(&dir, "plain.desktop", Some(&icon)),
        ]);
        let frequent = tile_of(&state, menu, "desktop:plain.desktop");
        let pinned = tile_of(&state, menu, "internet");
        for size in [(320, 304), (480, 456), (640, 608)] {
            let pixels = render(&state, size);
            let s = scale(size);
            for (tile, logical, dx) in [
                (
                    &frequent,
                    (f64::from(frequent.height) - 4.0).clamp(10.0, 18.0),
                    4.0,
                ),
                (&pinned, (f64::from(pinned.height) - 4.0).min(26.0), 3.0),
            ] {
                let edge = (logical * s).round() as u32;
                let y = f64::from(tile.y) + (f64::from(tile.height) - logical) / 2.0;
                let colors = square(&pixels, size.0, s, f64::from(tile.x) + dx, y, edge);
                let (mut a, mut b, mut blended) = (0, 0, 0);
                for color in &colors {
                    match rgb(*color) {
                        c if c == left => a += 1,
                        c if c == right => b += 1,
                        _ => blended += 1,
                    }
                }
                // Shrinking (or copying) a 32 px icon never blends: every
                // pixel is exactly one of the two source colours. Only an
                // enlargement beyond the file may smooth the single edge.
                let allowed = if edge > 32 { 2 * edge as usize } else { 0 };
                assert!(
                    blended <= allowed,
                    "{size:?} edge {edge}: {blended} blended pixels (not crisp)"
                );
                // Both halves are present and the icon fills its square.
                assert!(a > colors.len() / 3 && b > colors.len() / 3, "{size:?}");
            }
        }
        std::fs::remove_dir_all(dir).unwrap();
    }

    #[test]
    fn all_programs_rows_show_the_program_icon_at_16_logical_px() {
        let dir = temp_dir("flyout-icons");
        let (left, right) = ([200, 60, 20], [20, 160, 60]);
        let icon = dir.join("demo.png");
        write_icon(&icon, left, right);
        let style = luna();
        let menu = style.menu.as_ref().unwrap();
        let mut state = state_with(vec![app_with_icon(&dir, "plain.desktop", Some(&icon))]);
        state.set_start_viewport(620);
        state.show_programs_cascade();
        let columns = state.flyout_columns(menu);
        assert_eq!(columns.len(), 2, "{columns:?}");
        let wide =
            |s: f64| (native_menu::start_surface_size((320, 304), 620, 4000).0 as f64 * s) as u32;
        for size in [(320_u32, 304_u32), (480, 456), (640, 608)] {
            let s = scale(size);
            let surface = (wide(s).max(size.0), size.1);
            let pixels = render(&state, surface);
            let programs = &columns[1];
            let (rx, ry, _, rh) = programs.row_rect(0);
            let y = f64::from(ry) + (f64::from(rh) - 16.0) / 2.0;
            let edge = (16.0 * s).round() as u32;
            let colors = square(&pixels, surface.0, s, f64::from(rx) + 3.0, y, edge);
            assert!(
                colors.iter().all(|c| {
                    let c = rgb(*c);
                    c == left || c == right
                }),
                "{size:?}: icon not crisp"
            );
        }
        std::fs::remove_dir_all(dir).unwrap();
    }

    #[test]
    fn programs_without_a_png_keep_the_original_glyph_and_never_panic() {
        let dir = temp_dir("fallback");
        let style = luna();
        let menu = style.menu.as_ref().unwrap();
        let state = state_with(vec![
            app_with_icon(&dir, "noicon.desktop", None),
            app_with_icon(
                &dir,
                "svg.desktop",
                Some(Path::new("/nonexistent/icon.svg")),
            ),
        ]);
        let background = menu.palette.unwrap().background;
        for id in ["desktop:noicon.desktop", "desktop:svg.desktop"] {
            let tile = tile_of(&state, menu, id);
            let pixels = render(&state, (400, 380));
            let s = scale((400, 380));
            let edge = (14.0 * s).round() as u32;
            let y = f64::from(tile.y) + (f64::from(tile.height) - 14.0) / 2.0;
            let colors = square(&pixels, 400, s, f64::from(tile.x) + 4.0, y, edge);
            // The original generic glyph drew something over the shelf.
            let distinct: std::collections::HashSet<_> = colors.iter().collect();
            assert!(
                distinct.len() > 2 && !colors.iter().all(|c| *c == background),
                "{id}"
            );
        }
        std::fs::remove_dir_all(dir).unwrap();
    }

    #[test]
    fn pointer_open_paints_no_highlight_until_hover_or_key() {
        let style = luna();
        let menu = style.menu.as_ref().unwrap();
        let palette = menu.palette.unwrap();
        let mut state = state_with(Vec::new());
        let tile = tile_of(&state, menu, "internet");
        let size = (400, 380);
        let s = scale(size);
        // Inside the row, right of the text: only the highlight paints there.
        let (x, y) = (
            ((f64::from(tile.x + tile.width) - 6.0) * s).round() as u32,
            ((f64::from(tile.y) + f64::from(tile.height) / 2.0) * s).round() as u32,
        );
        assert_eq!(pixel(&render(&state, size), size.0, x, y), palette.header);
        state.hide_selection();
        let hidden = pixel(&render(&state, size), size.0, x, y);
        assert_ne!(hidden, palette.header, "pre-highlight painted");
        // Hover (or any key) brings it back.
        state.reveal_selection();
        assert_eq!(pixel(&render(&state, size), size.0, x, y), palette.header);
    }

    /// Dark/ink pixels of the label row, relative to that row's background
    /// (sampled at the empty right edge of the tile).
    fn ink(pixels: &[u8], width: u32, s: f64, tile: &native_menu::MenuTile<'_>, from: u32) -> u32 {
        let x0 = (f64::from(from) * s).round() as u32;
        let x1 = (f64::from(tile.x + tile.width - 14) * s).round() as u32;
        let (y0, y1) = (
            ((f64::from(tile.y) + 2.0) * s).round() as u32,
            ((f64::from(tile.y + tile.height) - 2.0) * s).round() as u32,
        );
        let mut count = 0;
        for y in y0..y1 {
            let bg = rgb(pixel(pixels, width, x1 + 2, y));
            for x in x0..x1 {
                let p = rgb(pixel(pixels, width, x, y));
                let diff: i32 = (0..3)
                    .map(|k| (i32::from(p[k]) - i32::from(bg[k])).abs())
                    .sum();
                if diff > 90 {
                    count += 1;
                }
            }
        }
        count
    }

    #[test]
    fn first_right_hand_group_is_bold_and_the_rest_regular() {
        let style = luna();
        let menu = style.menu.as_ref().unwrap();
        let palette = menu.palette.unwrap();
        let state = state_with(Vec::new());
        let size = (480, 456);
        let s = scale(size);
        let pixels = render(&state, size);
        let mut fonts = StartFonts::from_sources(None);
        prepare_fonts(&mut fonts, size);
        // The very same label drawn bold and regular over the same shelf
        // background (its text area wiped first), measured with the same
        // ink counter as the painted menu.
        let reference = |tile: &native_menu::MenuTile<'_>, from: u32, label: &str, bold: bool| {
            let mut canvas = pixels.clone();
            let x1 = (f64::from(tile.x + tile.width - 14) * s).round() as u32;
            let x0 = (f64::from(from) * s).round() as u32;
            for y in ((f64::from(tile.y) * s) as u32)..(f64::from(tile.y + tile.height) * s) as u32
            {
                let bg = pixel(&canvas, size.0, x1 + 2, y).to_le_bytes();
                for x in x0..x1 {
                    let at = ((y * size.0 + x) * 4) as usize;
                    canvas[at..at + 4].copy_from_slice(&bg);
                }
            }
            let mut c = Canvas {
                pixels: &mut canvas,
                w: size.0,
                h: size.1,
                s,
            };
            c.text(
                &fonts,
                from,
                f64::from(tile.y) + f64::from(tile.height) / 2.0,
                tile.width - (from - tile.x) - 4,
                label,
                TEXT_PX,
                bold,
                palette.foreground,
            );
            ink(&canvas, size.0, s, tile, from)
        };
        for (action, bold) in [
            ("documents", true),
            ("pictures", true),
            ("computer", true),
            ("settings", false),
            ("run", false),
        ] {
            let label = state.visible_label(menu, action, true);
            let tile = tile_of(&state, menu, action);
            let from = tile.x + 7 + (f64::from(tile.height) - 4.0).clamp(10.0, 18.0) as u32;
            let painted = ink(&pixels, size.0, s, &tile, from);
            let (b, r) = (
                reference(&tile, from, label, true),
                reference(&tile, from, label, false),
            );
            assert!(b > r, "{label}: bold {b} must out-ink regular {r}");
            // The painted label is exactly the bold or the regular render.
            let expected = if bold { b } else { r };
            assert_eq!(
                painted, expected,
                "{action}: painted {painted}, bold {b}, regular {r}"
            );
        }
    }

    #[test]
    fn search_has_its_own_magnifier_icon_distinct_from_help() {
        let state = MenuState::default();
        assert_eq!(icon_action(&state, "search"), "search");
        assert_eq!(icon_action(&state, "help"), "help");
        let draw = |paint: &dyn Fn(&mut [u8])| {
            let mut scratch = vec![0_u8; (native_menu::WIDTH * ICON_SCRATCH_ROWS * 4) as usize];
            paint(&mut scratch);
            scratch
        };
        let search = draw(&|c| search_icon(c, 2, 2, false));
        let help = draw(&|c| menu_chrome::action_icon(c, 2, 2, "help", false));
        let selected = draw(&|c| search_icon(c, 2, 2, true));
        assert_ne!(search, help);
        assert_ne!(search, selected, "selected state recolours the lens ring");
        let drawn = |buf: &[u8]| buf.chunks_exact(4).filter(|p| p[3] != 0).count();
        // A lens plus a handle: more ink than a bare ring, inside the 13 px box.
        assert!(drawn(&search) > 40 && drawn(&search) < 13 * 13);
        // And in the painted menu the Search and Help rows differ.
        let style = luna();
        let menu = style.menu.as_ref().unwrap();
        let state = state_with(Vec::new());
        let size = (480, 456);
        let s = scale(size);
        let pixels = render(&state, size);
        let icon = |action: &str| {
            let tile = tile_of(&state, menu, action);
            let logical = (f64::from(tile.height) - 4.0).clamp(10.0, 18.0);
            let y = f64::from(tile.y) + (f64::from(tile.height) - logical) / 2.0;
            square(
                &pixels,
                size.0,
                s,
                f64::from(tile.x) + 4.0,
                y,
                (logical * s).round() as u32,
            )
        };
        let (a, b) = (icon("search"), icon("help"));
        // Shelf gradient rows differ, so compare the ink shapes.
        let shape = |v: &[u32]| {
            v.iter()
                .zip(v.iter().skip(1))
                .filter(|(p, q)| p != q)
                .count()
        };
        assert_ne!(a, b);
        assert!(shape(&a) > 10 && shape(&b) > 10);
    }

    #[test]
    fn the_header_has_rounded_top_corners_and_the_footer_stays_square() {
        let style = luna();
        let state = state_with(Vec::new());
        for size in [(320, 304), (400, 380), (480, 456), (640, 608)] {
            let pixels = render(&state, size);
            let s = scale(size);
            let r = (7.0 * s).round() as u32;
            let right = (f64::from(native_menu::WIDTH) * s).round() as u32 - 1;
            let alpha = |x: u32, y: u32| pixel(&pixels, size.0, x, y) >> 24;
            // The extreme corner pixels are transparent, the edges opaque.
            assert_eq!(alpha(0, 0), 0, "{size:?}");
            assert_eq!(alpha(right, 0), 0, "{size:?}");
            assert_eq!(alpha(r + 1, 0), 0xff, "{size:?} top edge");
            assert_eq!(alpha(0, r + 1), 0xff, "{size:?} left edge");
            assert_eq!(alpha(right, r + 1), 0xff, "{size:?} right edge");
            assert_eq!(alpha(r, r), 0xff, "{size:?} inside the arc");
            // The edge pixels of the arc are anti-aliased (partial alpha).
            let partial = (0..r)
                .flat_map(|y| (0..r).map(move |x| (x, y)))
                .filter(|&(x, y)| (1..0xff).contains(&alpha(x, y)))
                .count();
            assert!(partial >= 2, "{size:?}: {partial}");
            // Square bottom corners: the footer fills them.
            assert_eq!(alpha(0, size.1 - 1), 0xff, "{size:?}");
            assert_eq!(alpha(right, size.1 - 1), 0xff, "{size:?}");
            // Premultiplied: a partly transparent pixel never exceeds its alpha.
            for (x, y) in [(1, 1), (2, 1), (1, 2)] {
                let p = pixel(&pixels, size.0, x, y);
                let a = p >> 24;
                assert!(
                    (0..3).all(|k| (p >> (8 * k)) & 0xff <= a),
                    "{size:?} {x},{y}"
                );
            }
        }
        let _ = style;
    }

    /// P1-1 / D-L7: every German Start label fits its painted box at
    /// 1024x768 (and the larger Luna sizes): no ellipsis anywhere.
    #[test]
    fn german_start_labels_fit_without_truncation_at_1024x768() {
        german_start_labels_fit(|| StartFonts::from_sources(None));
    }

    /// P2-1: the same no-truncation gate with the installed Tahoma pair
    /// (real bold), which is the production face when `fonts-wine` exists.
    #[test]
    fn german_start_labels_fit_with_installed_tahoma() {
        let (Some(regular), Some(bold)) = (
            crate::start_fonts::read_face(std::path::Path::new(crate::start_fonts::TAHOMA_REGULAR)),
            crate::start_fonts::read_face(std::path::Path::new(crate::start_fonts::TAHOMA_BOLD)),
        ) else {
            return; // fonts-wine not installed on this host
        };
        german_start_labels_fit(|| StartFonts::from_sources(Some((regular.clone(), bold.clone()))));
    }

    fn german_start_labels_fit(make: impl Fn() -> StartFonts) {
        let style = luna();
        let menu = style.menu.as_ref().unwrap();
        let mut state = state_with(Vec::new());
        state.language = crate::ui_language::Language::German;
        let base = native_menu::fitted_luna_size(1024, 768, style.height);
        assert_eq!(base, (400, 380), "1024x768 Luna Start surface");
        let mut cut = Vec::new();
        for size in [base, (480, 456), (560, 532)] {
            let s = scale(size);
            let mut fonts = make();
            prepare_fonts(&mut fonts, size);
            let fits = |label: &str, room: u32, bold: bool| {
                let (face, synthetic) = text_face(&fonts, bold, TEXT_PX, TEXT_PX * s as f32);
                let wanted = face.measure_text(label) + u32::from(synthetic);
                let room_px = (f64::from(room) * s).round() as u32;
                (wanted <= room_px, wanted, room_px)
            };
            let boxes = start_label_boxes(&state, menu);
            assert!(boxes.len() >= 12, "{boxes:?}");
            for (action, label, room, bold) in boxes {
                let (ok, wanted, room_px) = fits(label, room, bold);
                if !ok {
                    cut.push(format!(
                        "{size:?} {action}: {label:?} needs {wanted} px, has {room_px} px"
                    ));
                }
            }
            for (rect, label) in [
                (native_menu::LUNA_LOCK_RECT, "Sperren"),
                (native_menu::LUNA_START_LOGOFF_RECT, "Abmelden"),
                (native_menu::LUNA_START_TURNOFF_RECT, "Ausschalten"),
            ] {
                let (ok, wanted, room_px) =
                    fits(label, (rect.1 - rect.0).saturating_sub(26), false);
                if !ok {
                    cut.push(format!(
                        "{size:?} footer {label:?} needs {wanted} px, has {room_px} px"
                    ));
                }
            }
        }
        assert!(
            cut.is_empty(),
            "truncated German labels:\n{}",
            cut.join("\n")
        );
        let recent = start_label_boxes(&state, menu)
            .into_iter()
            .find(|entry| entry.0 == "recent-documents")
            .unwrap();
        assert_eq!(recent.1, "Zuletzt verwendete Dokumente");
    }

    /// Item 6 of the daily-driver audit: a disabled right-column entry says
    /// why on its own row, honestly per cause, never for an enabled one.
    #[test]
    fn disabled_entries_carry_an_honest_reason_hint() {
        use crate::start_backends::Printers;
        let mut state = state_with(Vec::new());
        state.set_places([true, true]);
        state.set_start_backends([None, None], Printers::Available);
        for action in ["pictures", "music", "printers", "documents", "settings"] {
            assert_eq!(disabled_hint(&state, action), None, "{action} is enabled");
        }
        state.set_places([false, true]);
        assert_eq!(disabled_hint(&state, "pictures"), Some("No folder"));
        assert_eq!(disabled_hint(&state, "music"), None);
        for (printers, hint) in [
            (Printers::Unknown, "Checking…"),
            (Printers::NoCups, "No service"),
            (Printers::NoPrinters, "No printers"),
            (Printers::NoSettingsTool, "No tool"),
        ] {
            state.set_start_backends([None, None], printers);
            assert_eq!(disabled_hint(&state, "printers"), Some(hint));
        }
        // Entries with a reason of their own elsewhere (pinned Internet) or no
        // reason at all get no right-column hint.
        assert_eq!(disabled_hint(&state, "internet"), None);
        // Every hint has a German form.
        for hint in [
            "No folder",
            "Checking…",
            "No service",
            "No printers",
            "No tool",
        ] {
            assert_ne!(
                crate::ui_language::Language::German.tr(hint),
                hint,
                "{hint}"
            );
        }
    }

    /// The reason is painted on the row without hover: the right half of the
    /// My Pictures and Printers rows gains ink only when they are disabled.
    #[test]
    fn disabled_reason_is_painted_on_the_row_without_hover() {
        use crate::start_backends::Printers;
        let style = luna();
        let menu = style.menu.as_ref().unwrap();
        let size = (400, 380);
        let s = scale(size);
        let mut ok = state_with(Vec::new());
        ok.set_places([true, true]);
        ok.set_start_backends([None, None], Printers::Available);
        let mut off = state_with(Vec::new());
        off.set_places([false, false]);
        off.set_start_backends([None, None], Printers::NoCups);
        let (a, b) = (render(&ok, size), render(&off, size));
        for action in ["pictures", "music", "printers"] {
            let tile = tile_of(&off, menu, action);
            let x0 = ((f64::from(tile.x + tile.width) - 52.0) * s) as u32;
            let x1 = (f64::from(tile.x + tile.width - 3) * s) as u32;
            let y0 = (f64::from(tile.y + 2) * s) as u32;
            let y1 = (f64::from(tile.y + tile.height - 2) * s) as u32;
            // Left of x0 only the (identical) label is painted, so any
            // difference right of it is the reason.
            let changed = (y0..y1)
                .flat_map(|y| (x0..x1).map(move |x| (x, y)))
                .filter(|&(x, y)| pixel(&a, size.0, x, y) != pixel(&b, size.0, x, y))
                .count();
            assert!(changed > 20, "{action}: {changed} px of reason ink");
        }
    }

    /// Label and reason share the row without overlap or an ellipsis, in
    /// English and German, at every Luna Start size.
    #[test]
    fn disabled_label_and_reason_fit_one_row() {
        use crate::start_backends::Printers;
        let style = luna();
        let menu = style.menu.as_ref().unwrap();
        for language in [
            crate::ui_language::Language::English,
            crate::ui_language::Language::German,
        ] {
            for printers in [
                Printers::Unknown,
                Printers::NoCups,
                Printers::NoPrinters,
                Printers::NoSettingsTool,
            ] {
                let mut state = state_with(Vec::new());
                state.language = language;
                state.set_places([false, false]);
                state.set_start_backends([None, None], printers);
                for size in [(400, 380), (480, 456), (560, 532), (600, 570)] {
                    let s = scale(size);
                    let mut fonts = StartFonts::from_sources(None);
                    prepare_fonts(&mut fonts, size);
                    let canvas = Canvas {
                        pixels: &mut [],
                        w: size.0,
                        h: size.1,
                        s,
                    };
                    for (action, label, room, _bold) in start_label_boxes(&state, menu) {
                        let Some(hint) = disabled_hint(&state, action) else {
                            continue;
                        };
                        let hint = state.language.tr(hint);
                        let (face, syn) = text_face(&fonts, false, TEXT_PX, TEXT_PX * s as f32);
                        let label_w = (f64::from(face.measure_text(label) + u32::from(syn)) / s)
                            .ceil() as u32;
                        let reason_w = hint_room(&canvas, &fonts, hint);
                        assert!(
                            label_w + HINT_GAP + reason_w <= room,
                            "{language:?} {size:?} {action}: {label:?} ({label_w}) + {hint:?} \
                             ({reason_w}) exceed the {room} px row"
                        );
                    }
                }
            }
        }
    }
}
