# SG4 WP4.5 — asset rights audit

**Status: SIGNED (28 Nov 2026, commit `ea1daeb`).**** This is an inventory plus a red-flag review
done from the repository, not legal advice. It covers RiceBowl's **own bundled
assets** only. The per-pack field `rights_independently_verified` (user-supplied
and imported RicePacks) is deliberately unchanged and stays `False`; see
[Owner sign-off](#owner-sign-off) for why.

- **Update after the first review (this branch):** the policy-violating artwork was fixed
  at the source, not risk-accepted. **RF01, RF02, RF03, RF06 resolved in `e328d68`**
  (original generated artwork, see [Resolved flags](#resolved-flags)); **RF07, RF08
  resolved in `8ddd4f9`** (font replaced by a checksummed distribution build with documented
  provenance; OFL notice installed in the native package). RF04 is resolved for
  `luna-hills.jpg` only. The per-file tables below describe the new bytes; flag text in the
  red-flag table is kept for the record and marked RESOLVED.
- **Sign-off pass (28 Nov 2026, `ea1daeb`):** every remaining red flag was resolved at the
  source or individually justified. `frutiger-future.jpg` (RF04) and the four AI-generated
  wallpapers (RF05) were replaced by original procedural art; a visual pass over every icon set,
  status icon and xfwm4 chrome set found three proprietary-logo reproductions (new RF15) which were
  redrawn; RF12 recoloured; RF09/RF10/RF11/RF13/RF14 accepted with reasons below.
- **Re-review 20 Dec 2026:** the XFCE/X11 prototype and its assets were removed in
  `45cda0d0`; the per-category tables below still describe that older tree. The current
  state is the JSON inventory plus [Re-review after the XFCE removal](#re-review-after-the-xfce-removal-20-dec-2026).
- Baseline: `main@e1be418`. All 772 inventoried files share one first-add commit
  (`3d6b5fd`, 2026-11-19, a squashed import; the replacement files carry newer commits), so `git log` carries **no per-asset
  authorship history**. Authorship therefore rests on the declarations below.
- Machine-readable inventory: [`evidence/sg4/asset-inventory.json`](evidence/sg4/asset-inventory.json)
  (path, sha256, size, category, rices, users, declared licence, origin,
  generator, flags, first commit).
- Generator reproduction evidence:
  [`evidence/sg4/generator-reproduction.json`](evidence/sg4/generator-reproduction.json).
- Regenerate: `python3 scripts/sg4_asset_inventory.py` (`--check` exits 1 if stale).
  Guard: `tests/test_sg4_asset_inventory.py` fails if an asset is added, removed
  or its sha256 changes without a re-run and re-review of this document.

## Method

1. **Discovery.** Walk the whole tree (excluding build output and `.claude`) for
   image, font, audio, video and cursor extensions, plus theme files
   (`index.theme`, `themerc`, `gtk.css`, `dock.theme`, waybar `style.css`), the
   font licence text, and every bundled recipe/example pack JSON. **No cursor, sound,
   bitmap-font, `.xpm` or audio files exist in the repository.** Fonts embedded in the
   native shell are the single bundled TTF below (`include_bytes!`); the 8x8 bitmap face
   is a crates.io dependency, not a file (see [External references](#external-references)).
2. **Facts.** sha256 and size per file; users from static references in
   `py/rs/json/sh/css/md` (dynamic f-string names, e.g. `xfwm4` buttons, are
   attributed by directory and rice instead); declared origin from
   `CONTRIBUTORS.md`, `RICEHUB.md`, SVG `<title>`/comments, generator docstrings and
   `LICENSE`.
3. **Generator reproduction.** (Re-run at sign-off: 457 files written, **451 identical, 6
   differ**; the targeted `classic_only`/`frutiger_only` builds reproduce the Classic and
   Frutiger chrome that the generic full run overwrites, see `generator-reproduction.json`.)
   Original run: on a scratch copy, each `scripts/build_*_assets.py`
   (and `build_heritage_assets.main(classic_only=True)`) was run with Pillow 13.0.0
   and every written file compared by sha256: **441 files written, 336 identical,
   105 differ** (Classic and Frutiger chrome and GTK, five `index.theme`, one
   Classic icon). After `e328d68`, `scripts/build_original_artwork.py` was run the same way: all
   of its outputs reproduce byte-for-byte, which adds 4 newly listed files (445 written, 340
   identical, 105 differ; its other outputs replace entries that were already listed).
   `_save()` in `build_heritage_assets.py` deliberately never
   overwrites wallpapers, and 42 curated SVGs are protected by
   `scripts/ricebowl_artwork.py`; those files are hand-curated, not generated.
4. **Visual review (not a legal review).** First pass: contact sheets of all ten
   wallpapers and the 15 logo/mark SVGs. Sign-off pass: labelled contact sheets (SVGs
   rasterised with GdkPixbuf/librsvg, PIL montage, 10 per row) of all six icon themes
   (197 SVGs), all 66 status icons, the 15 marks/component icons, every caption button
   in all four states plus a composed title bar for all seven xfwm4 themes, the six hub
   previews (rendered GTK chrome of each rice) and the Wayland/component captures were
   inspected one by one. Findings are in [Visual review](#visual-review-sign-off-pass).
5. **Flags** (RF01-RF14) classify risk; severity is a triage hint, not a verdict.

**Universal observations.** (a) The only licence in the repository is the
repo-wide MIT `LICENSE`; no asset carries its own SPDX/licence/author field, so
`declared_licence` is "MIT (repo-wide)" except the font. (b) The bundled recipes
carry no `provenance` block; RicePack provenance (`ricebowl/de/pack.py`) exists only
for exported packs and defaults to `unspecified`. (c) `CONTRIBUTORS.md` and
`RICEHUB.md` state RiceBowl bundles no Microsoft or Apple artwork and that the
penguin orb, GTK/XFWM chrome, icon set and Plank-style themes are original. At the
first pass they also stated four wallpapers were generated with OpenAI image tools; after
the sign-off pass every wallpaper is generated in-repo and `CONTRIBUTORS.md` says so,
credits Tux (Larry Ewing) as the inspiration of the penguin marks and names the one
third-party asset (Liberation Sans).

## Summary counts

772 files, 6.8 MB; **125 carry at least one flag, all of them accepted with a reason**
(101 documentation captures and previews, 11 recipes, 7 penguin marks, 6 hand-edited
generator outputs, 1 CSS with fallback font names). No open flag remains.

| Category | Files | Notes |
| --- | ---: | --- |
| window-chrome (xfwm4 PNG) | 336 | 7 themes x 48; 240 reproduced by generators, 96 Classic/Frutiger differ |
| icon (scalable SVG) | 197 | 6 icon themes; 117 hand-curated, 80 generator-reproduced (1 differs) |
| status-icon | 66 | 6 rices x 11; hand-authored, no generator |
| documentation-capture | 95 | 42 X11 + 47 Wayland + 6 component screenshots |
| theme-config | 15 | `index.theme`, `themerc`, waybar CSS |
| logo-or-mark | 11 | start buttons, avatars, marks, one wallpaper SVG |
| recipe-pack | 11 | 9 examples + 2 bundled recipes |
| wallpaper | 10 | all generated in-repo (one flat colour); none AI-generated or undocumented |
| gtk-theme | 7 | `gtk.css`, one per theme |
| dock-theme / icon-theme-config / preview-image | 6 / 6 / 6 | |
| component-icon | 4 | macmenu, control-center |
| font / font-licence | 1 / 1 | Liberation Sans Regular, OFL-1.1 |

Flag counts now: RF09 6, RF10 101, RF11 7, RF13 1, RF14 11 (a file may carry several), all
`accepted`. RF01-RF08, RF12 and RF15 no longer attach to any file (baseline counts were RF01 3,
RF02 3, RF03 1, RF04 2, RF05 4, RF06 1, RF07 1, RF08 1, RF09 105, RF11 9, RF12 1; RF15 was found and
fixed in the sign-off pass: 5 icons).

## Per-category tables

Full per-file data (including every sha256) is in the JSON; tables below list
all single-purpose files and group the bulk sets.

### Fonts

| Path | sha256 (12) | Size | Used by | Declared | Flags |
| --- | --- | ---: | --- | --- | --- |
| `assets/fonts/LiberationSans-Regular.ttf` | `4659bc0c58c5` | 410820 | `riceplate-wayland` (`native_shaping.rs`, `style_art.rs`, `system_fallback.rs`) via `include_bytes!`; every native rice's builtin Luna UI font | OFL-1.1, Liberation Sans 2.1.5, (c) 2010 Google / 2012 Red Hat, reserved font name "Liberation"; unmodified Debian/Ubuntu `fonts-liberation` 1:2.1.5-3 file; provenance in `assets/fonts/PROVENANCE.md` | - (RF07, RF08 resolved) |
| `assets/fonts/LiberationSans-LICENSE.txt` | `93fed46019c3` | 4414 | licence text, installed in `ricebowl-riceplate-native` as `/usr/share/doc/ricebowl-riceplate-native/LiberationSans-LICENSE.txt` | verbatim upstream `LICENSE` of Liberation Fonts 2.1.5 (copyright notice + SIL OFL 1.1) | - |

The 8x8 bitmap face used by `text_render.rs` is the `font8x8` crate, not a tracked
file. Proprietary font names (Tahoma, Segoe UI, Trebuchet...) appear only as CSS/GTK
fallbacks (RF13), never as files.

### Wallpapers

| Path | sha256 (12) | Size | Rice | Origin / generator | Flags |
| --- | --- | ---: | --- | --- | --- |
| `assets/wallpapers/aurora-day.jpg` | `73af22fd6a91` | 97345 | macOS Aurora | `build_original_artwork.py` (reproduced): translucent silk ribbons on a pale sky gradient; replaces AI art without records (was `6aae309ab633`) | - (RF05 resolved) |
| `assets/wallpapers/aurora-night.jpg` | `0beea4d51de8` | 120261 | macOS Aurora | same, blue/violet ribbons on navy (was `69fbbd1595ca`) | - (RF05 resolved) |
| `assets/wallpapers/aero-seven-blue.jpg` | `3c406f1eefa2` | 108570 | Aero | `build_original_artwork.py` (reproduced): glass bubbles, bokeh and a glass horizon on deep blue; replaces AI art that showed a glass Tux-style penguin in a light-streak composition close to the Windows 7 default wallpaper (was `6704b2bb592e`) | - (RF05 resolved) |
| `assets/wallpapers/aero-seven-night.jpg` | `2276419410ea` | 100935 | Aero | same, night palette (was `46616a5cfaa6`) | - (RF05 resolved) |
| `assets/wallpapers/luna-hills.jpg` | `d339636c7a78` | 259716 | XP Luna (also used by every Luna smoke/native recipe) | `build_original_artwork.py` (reproduced): terraced rice-hill ridges at dusk, soft puffy clouds, low sun; replaces the Bliss-like photograph (was `bb843f5783c2`) | - (RF03, RF04 resolved) |
| `assets/wallpapers/frutiger-future.jpg` | `5ae812679b86` | 179629 | Frutiger | `build_original_artwork.py` (reproduced): rolling hills, reflective lake, glass bubbles and a light arc under a bright sky; replaces an undocumented raster (was `74a48991233e`); `build_heritage_assets.py` now falls back to the same function | - (RF04 resolved) |
| `assets/wallpapers/ten-blue.jpg` | `d62a661571a6` | 133145 | Windows 10 | `build_original_artwork.py` via `build_ten_assets.py` (reproduced): "bowl of light", a bowl with a fan of rays and ripples; replaces the four-pane scene (was `a8db650a14a3`) | - (RF01, RF02 resolved) |
| `assets/wallpapers/ten-midnight.jpg` | `43ef2ff1e5e3` | 127032 | Windows 10 | same, dark variant (was `c04c25c87b7e`) | - (RF01, RF02 resolved) |
| `assets/wallpapers/chrome-pastel.jpg` | `4ad3dc13c974` | 64252 | ChromeOS | `build_chrome_assets.py` (reproduced) | - |
| `assets/wallpapers/classic-teal.jpg` | `6ecc5e45ad56` | 24588 | Windows 98 | flat `#008080` via `build_heritage_assets.py` (reproduced) | - |

### Logos, marks, avatars (`assets/*.svg`, component icons)

| Path | Rice | Declared / observed | Flags |
| --- | --- | --- | --- |
| `assets/ten-start.svg` | Windows 10 | now an original rice bowl with three rising rays (`build_original_artwork.py`); the old four-pane mark with a penguin pane is gone | - (RF01 resolved; RF11 no longer applies) |
| `assets/windows10-bloom.svg` | Windows 10 prototype | now a fan of rays and ripples rising from a bowl; the old side-beam lit-window composition is gone | - (RF02 resolved) |
| `assets/ricebowl-chrome-start.svg` | ChromeOS | now a launcher circle with a bowl glyph and three pastel dots in the RiceBowl Chrome palette (`#4a7ed4`, `#293b57`, `#86a9e6`, `#8fd3c1`, `#f0b99b`); the four Google-brand squares are gone | - (RF06 resolved) |
| `assets/aero-penguin.svg`, `ricebowl-classic-start.svg`, `ricebowl-xp-user.svg`, `macrice-symbolic.svg` | Aero / Win98 / XP / MacRice | original penguin art; visually reviewed as simple independent flat drawings | RF11 (accepted) |
| `assets/ricebowl-xp-start.svg`, `ricebowl-frutiger-start.svg`, `ricebowl-symbolic.svg`, `ricehub-symbolic.svg` | XP / Frutiger / core | original orb/bowl marks; no flag | - |
| `components/macmenu/assets/macmenu-{app,penguin,penguin-ink}.svg` | macOS | original single-ink penguin silhouette | RF11 (accepted) |
| `components/control-center/assets/macos-control-center.svg` | macOS | three-slider glyph on a gradient tile; now RiceBowl blue `#2f7de1` (was Apple system blue `#0a84ff`), titled "RiceBowl Control Center" | - (RF12 resolved) |

### Themes and icons (grouped; per-file data in JSON)

| Set | Files | Rice | Generator and reproduction | Flags |
| --- | ---: | --- | --- | --- |
| `assets/icons/RiceHub-Ten-Penguin`, `RiceHub-Chrome-Icons` start aliases | 7 (also counted below) | windows10 / chromeos | byte-identical copies of the new start marks; the Ten "all apps" glyph is now a 3x3 grid instead of four blue squares | - |
| `assets/themes/RiceHub-Aero` (xfwm4 48 + gtk + 2 config) | 51 | aero | `build_aero_assets.py`, reproduced (gtk hand-curated) | - |
| `assets/themes/RiceHub-Chrome` | 51 | chromeos | `build_chrome_assets.py`, reproduced | - |
| `assets/themes/RiceHub-Luna` | 51 | winxp | `build_heritage_assets.py`, chrome reproduced | - |
| `assets/themes/RiceHub-Classic` | 51 | winclassic | `build_heritage_assets.py --classic-only`: chrome reproduced; `gtk.css` hand-edited | RF09 (gtk.css, accepted) |
| `assets/themes/RiceHub-Frutiger` | 51 | frutiger | `build_heritage_assets.py --frutiger-only`: chrome reproduced; `gtk.css` hand-edited | RF09, RF13 (gtk.css, accepted) |
| `assets/themes/RiceHub-Ten-Dark`, `-Light` | 51 x 2 | windows10 | `build_ten_assets.py`, reproduced | - |
| `assets/icons/RiceHub-Aero` | 45 | aero | 11 generated, 33 curated; `applications-other.svg` now a 3x3 glass/leaf grid (was 2x2) | - |
| `assets/icons/RiceHub-Luna-Icons` | 62 | winxp | 30 `build_luna_control_icons.py`, 8 heritage, rest curated; `applications-other.svg` regenerated as a 3x3 grid (RF15); `index.theme` hand-extended | RF09 (index only, accepted) |
| `assets/icons/RiceHub-Classic-Icons` | 30 | winclassic | heritage (`classic_only` reproduces all icons); `index.theme` hand-extended | RF09 (index only, accepted) |
| `assets/icons/RiceHub-Chrome-Icons`, `-Frutiger-Icons` | 25 / 26 | chromeos / frutiger | heritage + curated; `applications-other.svg` regenerated as a 3x3 grid; Chrome `web-browser.svg` redrawn (RF15); `index.theme` hand-extended | RF09 (index only, accepted) |
| `assets/icons/RiceHub-Ten-Penguin` | 15 | windows10 | `build_ten_assets.py` + curated | - |
| `assets/status/{winxp,windows10,winclassic,frutiger,chromeos,aero}` | 66 | per rice | hand-authored, "RiceBowl <name>" titles | - |
| `assets/plank-themes/*` (6 `dock.theme`) | 6 | macOS, Aero, Windows 10 | key-file values for external GPL-3.0 Plank | - |
| `ricebowl/de/resources/waybar/style.css` | 1 | legacy session | project CSS | - |

All icon sets and window chrome were visually reviewed in the sign-off pass (see
[Visual review](#visual-review-sign-off-pass)).

### Previews and screenshots (documentation, not runtime)

| Set | Files | Origin | Flags |
| --- | ---: | --- | --- |
| `assets/hub-previews/*.jpg` | 6 | downscaled from `screenshots/current/<rice>-start.webp` by `scripts/refresh_hub_previews.sh` (used by the Hub) | RF10 |
| `screenshots/current/*.webp` | 42 | real GTK/X11 captures of the six rices | RF10 |
| `screenshots/wayland/*.webp` | 64 | real headless labwc + native RicePlate captures (45 from the 28 Nov 2026 gallery, provenance in `gallery-20261128-provenance.json`; 19 Luna frames re-captured 29 Nov 2026, provenance in `gallery-20261129-provenance.json`) | RF10 |
| `components/{macmenu,macbar,control-center}/screenshots/*.png` | 6 | component captures | RF10 |

### Recipes and example packs

All 11 (`examples/wayland/*.json` x9, `ricebowl/de/resources/recipes/{chrome,classic}.json`)
are project-authored data, reference only bundled wallpapers by name and the
builtin font, and carry no in-file author/licence provenance (RF14, accepted: the strict
recipe schema has no provenance field by design; provenance travels in a RicePack's
`ricepack.json`; these files are RiceBowl-authored, MIT, recorded per file in the JSON). Their users are the
native shell tests, `panel_chrome.rs` (`include_str!`), and Creator fixtures.

## External references (not tracked assets)

| Item | Licence | Position |
| --- | --- | --- |
| `font8x8` 0.3.1 (bitmap glyph data in `riceplate-native`) | crate MIT; data credited as IBM VGA public domain | fetched by Cargo; confirm credit |
| `fontdue` 0.9.4 / `rustybuzz` 0.20.1 | MIT OR Apache-2.0 OR Zlib / MIT | code only |
| DejaVu, WenQuanYi Micro Hei, Lohit Devanagari | distribution licences | read from `/usr/share/fonts` at runtime if installed; not redistributed |
| `status-notifier` 0.1.1 (vendored patch) | MIT | code only |
| Plank | GPL-3.0 | external program, not vendored |

## Red flags and recommended actions

Ordered by severity. "Owner decision" means a change or an explicit, recorded
risk acceptance.

| ID | Sev | Assets | Problem | Recommended action |
| --- | --- | --- | --- | --- |
| RF01 | ~~high~~ **RESOLVED** `e328d68` | `assets/ten-start.svg`, `assets/wallpapers/ten-blue.jpg`, `assets/wallpapers/ten-midnight.jpg` | Four-pane perspective window mark (the Start icon renders as the Windows logo with a penguin pane; the wallpapers draw the same panes). AGENTS.md forbids copying proprietary logos. | Replace with a clearly original mark (penguin or bowl only, no four-pane grid) and regenerate; or owner records risk acceptance. |
| RF15 | ~~high~~ **RESOLVED** `ea1daeb` | Chrome `web-browser.svg`; `applications-other.svg` in Luna, Chrome, Frutiger, Aero | Found in the sign-off visual pass: a red/yellow/green ring around a blue centre (a third-party browser logo) and 2x2 grids of equal squares (a proprietary OS logo shape). | Redraw as original glyphs. |
| RF03 | ~~high~~ **RESOLVED** `e328d68` | `assets/wallpapers/luna-hills.jpg` | Green hill, blue sky and clouds in the XP "Bliss" composition; photographic raster with no recorded author, tool or prompt. Also the capture background of the Luna smokes and native recipes. | Confirm provenance and generation records or replace with a distinct original scene. |
| RF02 | ~~medium~~ **RESOLVED** `e328d68` | `assets/windows10-bloom.svg`, ten wallpapers | Light-beam hero composition modelled on the Windows 10 default wallpaper. | Owner visual comparison; redraw beams. |
| RF04 | ~~medium~~ **RESOLVED** `e328d68`, `ea1daeb` | `luna-hills.jpg`, `frutiger-future.jpg` | Hand-reviewed rasters not produced by any generator and not named in `CONTRIBUTORS.md`. | Record author/tool/prompt/terms. |
| RF05 | ~~medium~~ **RESOLVED** `ea1daeb` | `aurora-day`, `aurora-night`, `aero-seven-blue`, `aero-seven-night` (`.jpg`) | AI-generated (declared). No prompts, dates or terms recorded; AI output may not be copyrightable; "Aero Seven" imitates Windows 7 artwork names/looks. | Archive generation records, confirm tool terms allow MIT redistribution, confirm no proprietary reference image was used. |
| RF06 | ~~medium~~ **RESOLVED** `e328d68` | `assets/ricebowl-chrome-start.svg` | Google brand colours in a 2x2 mark. | Recolour or replace. |
| RF07 | ~~medium~~ **RESOLVED** `8ddd4f9` | `assets/fonts/LiberationSans-Regular.ttf` | Name table says Liberation Sans 2.1.5 (OFL-1.1) but sha256 `bade59d8...` differs from Debian `fonts-liberation`'s 2.1.5 file (`4659bc0c...`). If modified, OFL forbids the reserved name "Liberation". | Compare with upstream release tarball; replace with the exact upstream file or rename. |
| RF08 | ~~medium~~ **RESOLVED** `8ddd4f9` | same font | Embedded in the binary, but the Debian build scripts (`scripts/build_wayland_*_deb.sh`, `build_riceplate_native_deb.sh`) install no copyright/licence file for it. | Install `LiberationSans-LICENSE.txt` (e.g. `/usr/share/doc/<pkg>/copyright`) in every package embedding it. |
| RF10 | medium, **ACCEPTED** | 101 captures and previews | Screenshots show the assets above plus third-party UI (Thunar, GTK widgets, system fonts). | Resolve the artwork flags; decide whether captures stay public. |
| RF09 | low, **ACCEPTED** (105 → 6 files) | 105 files: Classic and Frutiger `xfwm4`, both `gtk.css`, 5 `index.theme`, Classic `applications-other.svg` | Generator output no longer matches tracked bytes, so those files are edited by hand or by an older generator and not reproducible. | Accept as hand-authored or re-commit generator output. |
| RF11 | low, **ACCEPTED** | 9 penguin SVGs | Tux-like penguin; Tux (Larry Ewing) is a licensed work. | Confirm independent drawing or add attribution. |
| RF12 | ~~low~~ **RESOLVED** `ea1daeb` | `components/control-center/assets/macos-control-center.svg` | Apple-style tile and system blue; filename names macOS. | Owner visual comparison; rename. |
| RF14 | low, **ACCEPTED** | 11 recipes | No provenance block. | Attach when published as RicePacks. |
| RF13 | info, **ACCEPTED** | `RiceHub-Frutiger` `gtk.css` | Names proprietary families as fallbacks only. | None. |

### Resolved flags

Resolved at the source (original artwork generated in-repo, not a risk acceptance). Provenance for
all of it: `scripts/build_original_artwork.py` (deterministic Pillow / hand-written SVG; no network,
no AI inference, no input photograph), licence = the repository's MIT `LICENSE`, recorded per file in
`asset-inventory.json` (`origin`, `declared_licence`, `generated_by`) and reproduced byte-for-byte in
`generator-reproduction.json`. `tests/test_sg4_original_artwork.py` pins the output.

| Flag | Before | After | Commit |
| --- | --- | --- | --- |
| RF01 | `ten-start.svg` (and its `start-here`/`xfce4-menu`/`ricehub-ten` aliases): four-pane window mark with a penguin pane; `ten-blue.jpg`/`ten-midnight.jpg`: lit four-pane window plus side beams | rice bowl with three rising rays; wallpapers show the same bowl with a fan of rays and ripples. No window/pane grid anywhere (the Ten "all apps" icon is now a 3x3 grid) | `e328d68` |
| RF02 | `windows10-bloom.svg` and the ten wallpapers: beam composition modelled on the Windows 10 hero image | fan of rays rising from a bowl plus concentric ripples; different geometry, source position and subject | `e328d68` |
| RF03, RF04 (`luna-hills.jpg`) | single green hill under a blue cumulus sky, undocumented photographic raster | five receding terraced rice-hill ridges at dusk, streak clouds, low sun; procedurally drawn, same name/size/format (1920x1080 JPEG) | `e328d68` |
| RF06 | 2x2 rounded squares in the exact Google brand hexes | launcher circle with a bowl glyph; none of `#4285f4 #ea4335 #fbbc04 #34a853` | `e328d68` |
| RF07 | font sha256 `bade59d8...` did not match Debian's 2.1.5 file | font replaced with the Debian/Ubuntu `fonts-liberation` 1:2.1.5-3 file `4659bc0c...`; the old file differed in 10 bytes (FFTM build timestamp and derived checksums only), so it was an unmodified rebuild, not a modified font; details and sources in `assets/fonts/PROVENANCE.md` | `8ddd4f9` |
| RF04 (`frutiger-future.jpg`) | undocumented hills-lake-bubbles raster | original procedural lakeside scene, same name/size/format (1920x1080 JPEG); heritage fallback uses the same generator | `ea1daeb` |
| RF05 | four AI-generated wallpapers without generation records; `aero-seven-*` showed a glass Tux-style penguin in a light-streak composition close to the Windows 7 default wallpaper | `aurora-*`: translucent silk ribbons; `aero-seven-*`: glass bubbles, bokeh, glass horizon; same names/sizes/format (1672x941 JPEG); no AI-generated asset remains | `ea1daeb` |
| RF12 | control-center tile in Apple system blue | RiceBowl blue, titled; glyph is a generic three-slider control | `ea1daeb` |
| RF15 | Chrome browser icon resembling a third-party browser logo; 2x2 square grids | globe-and-orbit glyph in the RiceBowl Chrome palette; 3x3 app grid from the generators (`build_ten_assets.ART`, `build_aero_assets.ART`) | `ea1daeb` |
| RF08 | no copyright/licence in the native `.deb` | `ricebowl-riceplate-native` installs `/usr/share/doc/ricebowl-riceplate-native/copyright` and `LiberationSans-LICENSE.txt` (verbatim upstream `LICENSE` with the Liberation copyright notice); `scripts/verify_wayland_package_set.sh` refuses a native package without them | `8ddd4f9` |

Installed icon bundles that still hold the old start marks / Ten all-apps icon remain upgradable:
`assets/trusted-ricebowl-sg4-original-art.json` lists their previous blobs for
`macrice/asset_upgrade.py`.

### Accepted flags (justified individually)

| Flag | Files | Why accepted |
| --- | ---: | --- |
| RF09 | 6 | Re-run with the canonical targeted builds: Classic and Frutiger chrome reproduce. Left: four icon `index.theme` files that add a `scalable/devices` directory to the generated text, and the Classic/Frutiger `gtk.css` (hand-tuned Thunar/treeview rules). Original hand-authored project files; no third-party content. |
| RF10 | 101 | Real screenshots of RiceBowl. Third-party applications appear only as running software with their own installed icons; nothing from them is redistributed as an asset. Captures showing art replaced at sign-off are listed below for re-capture. |
| RF11 | 7 | Visual review: flat, simplified penguins (round body, white belly, orange beak and feet) drawn independently, not copies of Larry Ewing's Tux artwork (no Tux outline, shading or pose reproduced). `CONTRIBUTORS.md` now credits Tux (Larry Ewing, The GIMP) as the inspiration, which also meets Tux's own permission terms. The near-literal AI-rendered Tux wallpapers were removed (RF05). |
| RF13 | 1 | Fallback font names in CSS only; no proprietary font file is bundled. |
| RF14 | 11 | The recipe schema is strict and has no provenance field by design; provenance travels in the RicePack manifest when a recipe is exported. The bundled recipes are RiceBowl-authored data, MIT, recorded per file in the inventory. |

### Visual review (sign-off pass)

Contact sheets were rendered from the tracked files (not from captures) and inspected:

- **Icon themes** (Aero 44, Chrome 24, Classic 29, Frutiger 25, Luna 61, Ten 14 SVGs): generic
  folder/document/device/control-panel glyphs in era-typical styling (Luna glossy, Classic VGA
  pixel, Chrome flat pastel, Frutiger aqua glass, Ten flat). **Copies found and fixed (RF15):**
  the Chrome `web-browser` tri-colour ring, and the 2x2 four-square `applications-other` grids in
  Luna, Chrome and Frutiger (the Windows logo shape; Ten was already fixed in `e328d68`) plus the
  Aero 2x2 tile grid (redrawn as 3x3 for the same reason). No Microsoft, Apple or Google logo, no
  Windows/macOS system icon reproduced 1:1 remains.
- **Status icons** (66, six rices x 11): generic battery/network/volume glyphs; nothing copied.
- **Marks and component icons** (15): bowl, orb, leaf-orb and penguin marks are original;
  control-center tile recoloured (RF12); penguins accepted (RF11).
- **xfwm4 chrome** (7 themes, every caption button in four states and a composed title bar):
  procedurally drawn gradients and universal minimise/maximise/close glyphs; no OS bitmaps.
- **GTK chrome** is CSS only (no images); its rendering was reviewed in the six hub previews;
  OS-inspired colours and shapes, nothing copied.
- **Wallpapers**: the first-pass findings plus the replaced files above. The new art was reviewed
  for resemblance to OS defaults: none uses a logo, mascot, or a known default composition.

### Captures that showed replaced art (re-captured 28 Nov 2026)

**Resolved:** the captures listed below were re-captured from real runs (X11 gallery capture scripts via `scripts/import_ci_screenshots.py --only`, `scripts/refresh_hub_previews.sh`, and the Wayland captures via `scripts/publish_wayland_gallery.py` from real headless-labwc runs; see the `recaptures` in `screenshots/current/manifest.json` and `screenshots/wayland/gallery-20261128-provenance.json`). A later check found more Wayland comparison images that still showed the replaced Bliss-like Luna wallpaper or outdated states (`luna-fidelity-*`, `luna-ui-font-*`, `luna-menu`, `luna-font`, `luna-menu-heatmap-*`, `luna-pointer-find-paged-counter`, the 20261113/14 captures); the whole Wayland gallery was replaced on 28 Nov 2026 by 52 current frames and the stale files were deleted. The original finding follows.

The rices now render the new art, so these committed captures are stale (not edited here; RF10):
`assets/hub-previews/{aero,frutiger}.jpg`; `screenshots/current/{aero,frutiger}-*.webp` (6);
`screenshots/wayland/orbit.webp` (old Aurora night wallpaper, since replaced by `orbit-studio-20261128.webp`); and, for the small
`applications-other` / Chrome browser icons where visible, `screenshots/current/winxp-{start,programs}.webp`
and `screenshots/current/chromeos-start.webp`. `components/*/screenshots` was checked and shows none of the replaced art. Upstream font tarball: see RF07 and
`assets/fonts/PROVENANCE.md` (Debian package of record, `dpkg -V` clean).

Nothing found: no embedded cursors, sounds, proprietary icon sets, Microsoft or
Apple bitmap files, or Material/Roboto/Inter files. `CONTRIBUTORS.md` also states
no WhiteSur, Bibata, Inter or Plank files are bundled (consistent with this scan).

## Owner sign-off

**Approved by the repository owner (delegated to Claude Code, 28 Nov 2026).** The owner's
delegation, 28 Nov 2026: "I give you permission to tick them and complete the SGs all by
yourself." Signed at commit `ea1daeb` (the last commit that changes asset bytes); the hashes
signed are exactly those in [`evidence/sg4/asset-inventory.json`](evidence/sg4/asset-inventory.json)
(`python3 scripts/sg4_asset_inventory.py --check` clean).

**Scope.** All 772 files RiceBowl itself ships or references as assets: wallpapers, marks, icon
themes, status icons, xfwm4/GTK/Plank themes, the bundled font and its licence, bundled recipes
and example packs, hub previews and documentation captures. **Not in scope:** any user-supplied,
Creator-authored or imported RicePack content, third-party applications visible in captures, and
system fonts read at runtime.

**What was verified and how.**

- Every asset is inventoried with sha256, size, users, declared licence and origin; a test fails
  on any drift.
- Every wallpaper and the changed marks/icons are produced by in-repo, offline, deterministic
  generators (no photographs, no AI inference); 451 of 457 generator-written files reproduce
  byte-for-byte; the 6 that do not are accepted hand edits (RF09).
- No AI-generated or undocumented raster remains (RF04, RF05 resolved by replacement).
- Visual review of every icon set, status icon, mark, xfwm4 theme and the rendered GTK chrome;
  the proprietary-logo reproductions found (RF01, RF02, RF06, RF15) were redrawn, not relabelled.
- Liberation Sans is the unmodified Debian/Ubuntu `fonts-liberation` 1:2.1.5-3 file: same sha256
  as the installed package file, `dpkg -V fonts-liberation` clean. The upstream GitHub release
  tarball could not be fetched (session proxy refuses GitHub release downloads; tried again at
  sign-off), so the Debian package is the verified source of record. The OFL notice ships in the
  native package (RF08).
- `CONTRIBUTORS.md` statements re-checked and corrected (wallpaper origin, Tux credit, font).

**Residual risks (stated honestly).**

- This is an engineering provenance review, not a legal opinion; no trademark or copyright
  search was performed. OS-*inspired* styling (Luna-like blue/green, Aero glass, 98 grey bevels)
  is intentional; similarity of style is not treated as copying.
- Authorship of hand-curated SVGs rests on the project's declarations; `git log` has no
  per-asset history before the squashed import `3d6b5fd`.
- The penguin marks evoke the Linux mascot (accepted, credited; RF11).
- Captures listed above still show replaced art until re-captured; captures show third-party
  application icons as they run on the test machine (RF10).
- The upstream font tarball comparison remains a nice-to-have (expected to differ only in the
  `FFTM` timestamp).

**The `rights_independently_verified` field (decision).** It is a per-pack report field computed in
`ricebowl/de/pack.py::_attribution_review` (returned with `external_rights_review_required: True`
by `inspect_pack`/`import_pack`) and in the publish receipt of
`ricebowl/de/creator_release.py::publish_export`. Both compute it for **pack content**: a
recipe plus any embedded wallpaper, font and icons written by whoever made the pack, or a user's
Creator draft. RiceBowl's own bundled assets never pass through it: packs reference bundled
wallpapers by name and never embed them, and the bundled recipe ids are reserved and refused on
import. Its semantics therefore do not fit this sign-off, and a hash-match shortcut would still
certify user-authored recipe data. **Decision: the field stays `False` for every pack**; the
sign-off for bundled assets is recorded here and in the inventory (`audit_status`,
`owner_signoff`). Code comments in both modules point here, and
`tests/test_sg4_asset_inventory.py` still fails if either module claims verification or if the
inventory carries the per-pack field.

**Checklist (owner, delegated).**

- [x] RF01, RF03 reviewed; replaced with original generated art (`e328d68`); stale Ten/XP/ChromeOS
  captures re-taken (`3052974`).
- [x] RF02, RF04, RF05, RF06, RF12 resolved by replacement/recolour (`e328d68`, `ea1daeb`).
- [x] RF07 font provenance: Debian 2.1.5-3 package of record, `dpkg -V` clean; RF08 licence
  installed (`8ddd4f9`).
- [x] RF09, RF10, RF11, RF13, RF14 accepted with reasons (table above).
- [x] Visual pass over icon sets, status icons, marks and window chrome; RF15 found and fixed.
- [x] Declared licences confirmed (MIT for project assets; OFL-1.1 for the font;
  `CONTRIBUTORS.md` corrected).
- [x] `python3 scripts/sg4_asset_inventory.py --check` clean at the signed commit.
- [x] Sign-off recorded here; WP4.5 row in `docs/sg-remaining-work-packages.md` marked DONE.

Sign-off: repository owner (delegated to Claude Code), 28 Nov 2026, commit `ea1daeb`.

## Post-sign-off additions: Meridian Wayland rice (M2-2, 8 Dec 2026)

All Meridian assets are generated offline and deterministically by
`scripts/build_meridian_assets.py` (MIT, repo-wide `LICENSE`; no photographs, no
AI inference, no Apple logos, icons, wallpapers, cursors, sounds or font files).
Reproduction and bounds are enforced by `tests/test_meridian_assets.py` and
`tests/test_sg4_asset_inventory.py`:

| Set | Files | Origin / generator | Flags |
| --- | ---: | --- | --- |
| `assets/wallpapers/meridian-{day,night}.jpg` | 2 | `scripts/build_meridian_assets.py`: 1920×1080 procedural coastal-ridge horizons in light and dark palettes | - |
| `assets/status/meridian/*.svg` | 12 | `scripts/build_meridian_assets.py`: original 24×24 geometric system glyphs (`wifi`, `bluetooth`, `battery`, `volume`, `brightness`, `control-center`, `search`, `trash-empty`, `trash-full`, `launchpad`, `files`, `settings`) using RiceBowl's `#2b6ef2` accent | - |
| `assets/themes/RiceBowl-Meridian/openbox-3/*` | 21 | `scripts/build_meridian_assets.py`: light labwc 0.7.x `themerc` (`LABWC_THEMERC_KEYS` only) + 20 anti-aliased 21×21 traffic-light title button PNGs | - |
| `assets/themes/RiceBowl-Meridian/{index.theme,gtk-3.0/gtk.css,gtk-4.0/gtk.css}` | 3 | `scripts/build_meridian_assets.py`: original MIT light GTK3/GTK4 Meridian accent overlay over built-in Adwaita (`#2b6ef2` accent; no third-party macOS theme) | - |
| `assets/themes/RiceBowl-Meridian-Dark/openbox-3/*` | 21 | `scripts/build_meridian_assets.py`: dark labwc 0.7.x `themerc` (`LABWC_THEMERC_KEYS` only) + 20 anti-aliased 21×21 traffic-light title button PNGs | - |
| `assets/themes/RiceBowl-Meridian-Dark/{index.theme,gtk-3.0/gtk.css,gtk-4.0/gtk.css}` | 3 | `scripts/build_meridian_assets.py`: original MIT dark GTK3/GTK4 Meridian accent overlay over built-in Adwaita (`#2b6ef2`/`#5a96ff` accent; no third-party macOS theme) | - |
| `assets/icons/RiceBowl-Meridian-Icons/{index.theme,scalable/*/*.svg}` | 16 | `scripts/build_meridian_assets.py`: original MIT Meridian squircle icon theme (15 geometric SVGs + `index.theme`, inheriting Papirus/Adwaita/hicolor; zero Apple artwork) | - |
| UI typeface (`Inter`, SIL OFL) | 0 | Runtime dependency (`fonts-inter`, `/usr/share/fonts/opentype/inter/`), never bundled; falls back to embedded Liberation Sans (OFL-1.1) | - |

## Re-review after the XFCE removal (20 Dec 2026)

Inventory regenerated with `python3 scripts/sg4_asset_inventory.py`: **975 files, 109
flagged** (was 1323 / 161). Flag counts: RF04 13, RF09 4, RF10 74, RF11 4, RF14 14; no RF01,
RF02, RF03, RF06 or RF15 hit remains.

- **Removed (419 files):** XFCE-era xfwm4/GTK theme sets under `assets/themes/RiceHub-*`,
  Plank dock themes, `ricebowl/` resources, legacy component icons and 42 documentation
  captures of the removed suite.
- **Moved:** `assets/themes/RiceHub-Luna/gtk-3.0/gtk.css` →
  `assets/themes/RiceBowl-Luna/gtk-3.0/gtk.css` (same bytes; `gtk-4.0`, `xfwm4` and
  `index.theme` of that set were dropped; the current `gtk-4.0/gtk.css` was written new for
  RiceBowl in December 2026 from the same palette). The labwc provenance rule now covers only
  `RiceBowl-Luna/openbox-3/`.
- **RF01 regression found and fixed at the source:** the Cobalt Plymouth logo
  (`assets/plymouth/ricebowl-win10/logo.png`, added in `96bf02ca`) was a 2×2 grid of blue
  rounded tiles, a lookalike of the Windows logo that RF01 had already removed. It is now
  redrawn by `scripts/gen_win10_plymouth.py` as the original bowl-of-light mark of
  `assets/ten-start.svg`; `dot.png` is unchanged. RF01 stays **resolved**.
- **Newly classified:** the Cobalt Plymouth set (boot-splash, `gen_win10_plymouth.py`) and
  the Phantom rice sounds (`assets/sounds/phantom/*.ogg`, `scripts/gen_rice_sounds.py`, same
  origin as the other rice sounds).
- **Phantom Plymouth & wallpaper added (`e8cac182`, classified 20 Dec 2026):**
  `assets/plymouth/ricebowl-phantom/{logo,track,fill}.png` (`boot-splash`,
  `scripts/gen_phantom_plymouth.py` — concentric 5-point geometric star mark and plain
  progress bar; checked against RF01/RF15, no third-party logo resemblance) and
  `assets/wallpapers/phantom-crimson.png` (`scripts/gen_phantom_assets.py`, procedural
  Noir-Comic geometry; `phantom-crimson` added to `WALLPAPER_RICE`), both MIT with original
  in-repo provenance.
- **Phantom icons, status glyphs, cursors & GTK theme (20 Dec 2026):**
  `assets/icons/RiceBowl-Phantom-Icons/`, `assets/status/phantom/`,
  `assets/themes/RiceBowl-Phantom/` (`scripts/gen_phantom_icons.py`), and
  `assets/cursors/RiceBowl-Phantom-Cursors/` (`scripts/gen_rice_cursors.py`) classified as
  original MIT geometric artwork; UI sound events (`menu-open`, `click`, `focus`) added to
  all four rice sound sets via `scripts/gen_rice_sounds.py`.
- **Phantom icon pack & Anton display font (21 Dec 2026, redrawn 22 Dec 2026):**
  `assets/icons/phantom/*.png` (`icon`, `scripts/gen_phantom_icon_pack.py` — 55 Noir-Comic PNGs
  drawn from code; the earlier cells cut from the owner's mockup sheet are gone) and `assets/fonts/phantom/Anton-Regular.ttf`
  (`font`, Google Fonts SIL OFL 1.1 with `OFL.txt`).
- **4-style RiceBowl utility & Riceware app icons (25 Dec 2026):**
  51 original pure-geometric SVGs (`viewBox="0 0 64 64"`, no `<text>`/`<use>`/`<image>`/`href`/
  `data:`) generated deterministically by `scripts/gen_ricebowl_app_icons.py` (MIT) across
  `RiceBowl-Meridian-Icons` (14), `RiceHub-Ten-Penguin` (15), `RiceHub-Luna-Icons` (15, plus
  `16`/`24`/`32`/`48` PNG renditions via `scripts/build_luna_icon_pngs.py`), and
  `RiceBowl-Phantom-Icons` (7). Existing icons owned by `build_meridian_assets.py` and
  `gen_phantom_icons.py` were left untouched.
- **Re-hashed only:** the Meridian, Luna and Cobalt rice sounds were regenerated by
  `scripts/gen_rice_sounds.py` (Vorbis bytes are not byte-pinned); origin and licence unchanged.
- `docs/evidence/sg4/generator-reproduction.json` and `assets/trusted-*.json` are historical
  records of the signed tree and were not rewritten.
