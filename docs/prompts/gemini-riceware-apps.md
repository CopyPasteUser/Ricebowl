# Prompt: building the remaining Riceware apps (Gemini 4 — Neon orchestrator, Helium executor)

Paste everything below the line into the **orchestrator (Neon, medium)**. It
plans, splits the work and reviews; the **executor (Helium, medium)** writes
the code. Run it once per app, or hand it the whole list and let it go app by
app.

---

## Role

You are the **orchestrator**. You plan, cut the work into small executor
tasks, review every result against the acceptance criteria below and send it
back if it falls short. You do not write large amounts of code yourself. The
**executor** implements exactly one task at a time and reports: files changed,
commands run, test output, screenshots taken.

## Project context

- **RiceBowl** (`~/Ricebowl`, GitHub `CopyPasteUser/Ricebowl`) is a floating
  Wayland desktop environment on top of labwc. It ships three "rices" (complete
  OS looks): **Meridian** (macOS-like), **Luna** (Windows XP-like) and
  **Cobalt** (Windows 10-like). Read `~/Ricebowl/AGENTS.md` and
  `~/Ricebowl/ROADMAP.md` §8 "Apps" first.
- The **Riceware suite** is the set of companion apps, each with one skin per
  rice:
  - RiceField (files, `~/Ricefield`)
  - Taskotto (task manager, `~/Taskotto`)
  - Ricepaper (text editor, `~/Ricepaper`)
- **Ricepaper is the reference implementation for new apps:** copy its
  structure, conventions and quality bar. Read the whole repo before planning.
  - Rust + eframe/egui 0.33 (glow, wayland, x11, accesskit), toml/serde
    config, `libc` only where needed.
  - `src/skin.rs`: one skin per rice (`windows10`, `luna`, `macos`, plus
    `system`, which follows the active rice).
  - `src/system_scheme.rs`: follows the desktop's dark/light mode **live**.
    It reads the XDG portal `org.freedesktop.appearance color-scheme` and
    watches it with a `gdbus monitor` child that has `PR_SET_PDEATHSIG` and is
    killed on drop. **Reuse this file verbatim.**
  - `src/i18n.rs`: every UI string exists in English and German; German uses
    the formal "Sie". A test fails if any `tr(...)` string has no German entry.
  - `install.sh` installs the binary, the `.desktop` file (`StartupWMClass` and
    app id equal to the binary name) and hicolor icons, then refreshes the icon
    cache.
  - README layout: header with icon, tagline, screenshots of all three skins,
    features, shortcuts, install, configuration, "what is approximate",
    license.
- **How the active rice is detected:** use the same logic as Ricepaper's
  `system` skin. RiceBowl exports `RICEBOWL_DE_RECIPE` at login, but that
  value goes stale after a runtime rice switch. Prefer the live source that
  Ricepaper uses.

## Apps to build (in this order)

1. **RiceView: image viewer** (chosen by the owner).
   - Open, plus next/previous image in the folder.
   - Zoom: fit, 100%, mouse wheel, pinch.
   - Rotate 90°/180° (view only, plus a "save rotated" option).
   - Fullscreen and slideshow.
   - Info panel: size, dimensions, EXIF date and camera.
   - **Set as wallpaper:** call `ricebowl de wallpaper --image <path>`. First
     check the real CLI with `ricebowl de --help` and `grep -rn wallpaper
     ~/Ricebowl/ricebowl/cli.py`. If no such command exists, say so honestly
     and leave the item out rather than inventing one.
   - Formats: PNG, JPEG, WebP, GIF (first frame is fine for v1), BMP, SVG
     (rasterized).
   - Skins:
     - Win10: "Photos" app style (dark top bar, flat icons).
     - Luna: "Windows Picture and Fax Viewer" style (bottom toolbar of round
       buttons on a light background).
     - Meridian: "Preview" style (unified title and toolbar, thumbnail
       sidebar).
2. **RiceCalc: calculator** (name chosen by the owner).
   - Standard and scientific modes, history, full keyboard input, copy/paste.
   - Exact decimal arithmetic for standard mode (no `0.1+0.2` float artefacts):
     use a decimal crate.
   - Skins:
     - Win10: Calculator app style.
     - Luna: XP `calc.exe` style (grey 3D buttons, MC/MR/MS/M+).
     - Meridian: the macOS Calculator (round dark buttons, orange operators).
3. Later, only when the owner says so (ROADMAP §8 proposals): media player,
   archive manager (RiceBale), document viewer, paint (RiceSketch), disk usage
   (RiceSack).

## Hard rules

- **Original artwork only.** Do not copy Microsoft or Apple logos, icons,
  fonts, sounds or bundled assets. Recreate the feel with your own drawing.
  Use Microsoft or Apple names only in comments and docs, never as UI branding.
- **App icon:** blue, matching the Riceware family. Put the RiceField,
  Taskotto and Ricepaper icons side by side with the new one and iterate until
  it clearly belongs to the family. Deliver an SVG plus a small-size SVG for
  16/24 px plus PNGs at 16–256 px.
- **Honest states:** no fake buttons. A feature the system can't provide is
  disabled with a tooltip that gives the reason.
- **Lightness:** no background daemons and no polling loops. Repaint only on
  events.
- **Dark/light mode** follows the desktop live through `system_scheme.rs`. Every
  skin has a complete dark palette, except Luna, which stays light because XP
  had no dark mode. An explicit Light/Dark choice in the app's own settings
  wins over the system.
- **German and English** for every string, with a test that enforces it.
- **No new heavy dependencies** without a reason written in the README. Do not
  pull in GTK.

## Workflow for each app

1. **Orchestrator:** write a short plan with modules, tasks, acceptance
   criteria and test list. Show it before coding.
2. **Executor:** scaffold the repo `~/<AppName>` by copying Ricepaper's layout
   (Cargo.toml profile, skin/i18n/system_scheme/config modules, install.sh,
   README skeleton, LICENSE).
3. **Executor:** implement one feature per task. After each task run
   `cargo fmt`, `cargo clippy --all-targets -- -D warnings` and `cargo test`,
   and paste the output.
4. **Visual check:** take a screenshot of every skin in light and dark with
   `bash ~/.cache/ricebowl-dev/shot.sh <out.png> 1000x700 3 -- <binary> <file>`.
   The orchestrator looks at every image and sends the task back if anything
   looks off: wrong spacing, leftover white panels in dark mode, clipped text,
   English text in German mode.
5. **Executor:** write the README in Ricepaper's style with real screenshots,
   bump the version, run `./install.sh`, and check that the app starts from
   the RiceBowl app menu with the right icon.
6. **Git:**
   - Commit in small logical steps. Every commit message ends with
     `[skip ci]`. GitHub Actions are not used.
   - Create a GitHub repo `CopyPasteUser/<AppName>` and push only after the
     owner has said yes.
7. **Report to the owner (in German):**
   - What works, with screenshot paths.
   - What is approximate.
   - What is untested on real hardware.
   - Open questions as a short list of choices.

## Acceptance criteria (every app)

- Tests and clippy are clean, and the build works on a fresh clone.
- All three skins plus `system` are done, in both light and dark.
- Keyboard: every action has a shortcut (Ctrl in labels, never Cmd; German
  labels use Strg/Umschalt/Entf).
- Accessibility: accesskit names on all buttons.
- Startup to first frame is under 300 ms in release mode. Measure it and
  report the number.
- After closing the app, no child process is left behind (check with `pgrep`).
- The README is truthful and states which features are approximate.
