"""Distro-agnostic, rice-native RiceCooker UI renderers for RiceSpice.

Every renderer drives the exact same real ``ricecooker`` backend (apt via
PackageKit, pacman + optional read-only AUR, dnf, zypper, apk, xbps, Flatpak)
while presenting each rice's authentic design language:

- Cobalt (``win10``): Windows 10 *Windows Update* hero, flat square buttons & bar
- Luna (``xp-luna``): Windows XP *Automatic Updates Properties* sheet + shield
- Meridian (``meridian``): macOS *Software Update* rounded card & grouped insets
- Phantom (``phantom``): Persona 5 Noir-Comic slanted banner, star & cut-paper cards
"""

from __future__ import annotations

import math
import time
from typing import Any

from . import ricecooker
from .ui_catalog import translate as _


# ---------------------------------------------------------------------------
# Pure, GTK-free view-model helpers (unit-tested in tests/test_updates_views.py)
# ---------------------------------------------------------------------------

def status_state(
    updates: list | None = None,
    *,
    error: str | None = None,
    checking: bool = False,
    reboot_needed: bool = False,
) -> dict[str, Any]:
    """Classify the updater state into a rice-neutral semantic record."""
    if error:
        return {"kind": "error", "count": 0, "security_count": 0}
    if checking:
        return {"kind": "checking", "count": 0, "security_count": 0}
    if reboot_needed:
        return {"kind": "reboot", "count": len(updates or ()), "security_count": 0}
    items = list(updates or ())
    sec = sum(1 for u in items if getattr(u, "kind", "normal") == "security")
    if sec:
        return {"kind": "security", "count": len(items), "security_count": sec}
    if items:
        return {"kind": "available", "count": len(items), "security_count": 0}
    return {"kind": "up_to_date", "count": 0, "security_count": 0}


def format_checked_time(timestamp: float | int | None) -> str:
    """Return a human-readable ``Last checked`` label."""
    if not timestamp:
        return _("Not checked yet")
    stamp = time.strftime("%Y-%m-%d %H:%M", time.localtime(float(timestamp)))
    return _("Last checked: {}").format(stamp)


def luna_schedule_mode(prefs: dict[str, Any]) -> str:
    """Map RiceCooker prefs onto XP Automatic Updates' 4 radio options."""
    check = prefs.get("check", "daily")
    notify = bool(prefs.get("notify", True))
    if check == "never":
        return "off"
    if check == "weekly":
        return "weekly"
    return "auto" if notify else "silent"


def prefs_for_luna_mode(mode: str) -> dict[str, Any]:
    """Map one XP Automatic Updates radio option back to RiceCooker prefs."""
    if mode == "off":
        return {"check": "never", "notify": False}
    if mode == "weekly":
        return {"check": "weekly", "notify": True}
    if mode == "silent":
        return {"check": "daily", "notify": False}
    return {"check": "daily", "notify": True}


def phantom_banner_texts(
    state: dict[str, Any],
    distro_name: str,
    sources_summary: str,
) -> dict[str, Any]:
    """Return Persona 5 uppercase callout and source stamp for the hero banner."""
    kind = state["kind"]
    count = state["count"]
    sec = state["security_count"]
    if kind == "checking":
        headline = "SCANNING SYSTEM..."
        accent = False
    elif kind == "error":
        headline = "SIGNAL LOST // ERROR"
        accent = True
    elif kind == "reboot":
        headline = "REBOOT REQUIRED"
        accent = True
    elif kind == "security":
        headline = f"SECURITY ALERT // {sec} PATCHES"
        accent = True
    elif kind == "available":
        headline = f"TARGET LOCKED // {count} UPDATES"
        accent = True
    else:
        headline = "ALL CLEAR // UP TO DATE"
        accent = False
    distro = (distro_name or "Linux").upper()[:28]
    sources = (sources_summary or "SYSTEM").upper()[:36]
    return {
        "headline": headline,
        "stamp": f"[ {distro} :: {sources} ]",
        "accent": accent,
    }


def _headline_for_state(state: dict[str, Any]) -> str:
    kind = state["kind"]
    if kind == "checking":
        return _("Checking for updates…")
    if kind == "error":
        return _("Check failed: {}")
    if kind == "reboot":
        return _("Restart required")
    if kind in ("available", "security"):
        return _("{} update(s) ready to install").format(state["count"])
    return _("You're up to date")


def _safe_run(work):
    try:
        return work()
    except ricecooker.RiceCookerError as exc:
        return exc


def _sources_line(rc_status: dict[str, Any]) -> str:
    distro = (rc_status.get("distro") or {}).get("pretty_name") or "Linux"
    summary = rc_status.get("summary") or ""
    if rc_status.get("aur_helper"):
        summary = f"{summary}, AUR ({rc_status['aur_helper']})" if summary else f"AUR ({rc_status['aur_helper']})"
    return f"{distro} · {summary}" if summary else distro


def _format_history_line(entry: dict[str, Any]) -> str:
    when = time.strftime("%Y-%m-%d %H:%M", time.localtime(entry["timestamp"]))
    sample = ", ".join(entry["packages"][:4])
    more = f" (+{entry['count'] - 4})" if entry["count"] > 4 else ""
    backend = "/".join(entry.get("backends") or [])
    if backend:
        return f"{when} · {entry['count']} ({backend}): {sample}{more}"
    return f"{when} · {entry['count']}: {sample}{more}"


# ---------------------------------------------------------------------------
# Original Cairo vector emblems (zero external image files -> SG4-clean)
# ---------------------------------------------------------------------------

def _draw_xp_shield(widget, cr, color: str = "green") -> bool:
    """Crisp original shield emblem for the XP Automatic Updates sheet."""
    alloc = widget.get_allocation()
    w, h = float(alloc.width), float(alloc.height)
    cx = w / 2.0
    top, mid, bot = h * 0.08, h * 0.56, h * 0.92
    half = min(w, h) * 0.36
    cr.new_path()
    cr.move_to(cx, top)
    cr.line_to(cx + half, top + h * 0.14)
    cr.line_to(cx + half * 0.88, mid)
    cr.curve_to(cx + half * 0.72, h * 0.78, cx + half * 0.25, h * 0.88, cx, bot)
    cr.curve_to(cx - half * 0.25, h * 0.88, cx - half * 0.72, h * 0.78, cx - half * 0.88, mid)
    cr.line_to(cx - half, top + h * 0.14)
    cr.close_path()
    fill = (0.20, 0.62, 0.24) if color == "green" else (0.18, 0.45, 0.82)
    cr.set_source_rgb(*fill)
    cr.fill_preserve()
    cr.set_source_rgb(0.95, 0.97, 1.0)
    cr.set_line_width(2.0)
    cr.stroke()
    # Inner check / bar motif
    cr.set_source_rgb(1.0, 1.0, 1.0)
    cr.set_line_width(2.6)
    cr.move_to(cx - half * 0.36, h * 0.48)
    cr.line_to(cx - half * 0.06, h * 0.64)
    cr.line_to(cx + half * 0.40, h * 0.34)
    cr.stroke()
    return False


def _draw_phantom_star(cr, cx: float, cy: float, outer: float, inner: float) -> None:
    cr.new_path()
    for i in range(10):
        angle = -math.pi / 2.0 + i * math.pi / 5.0
        radius = outer if i % 2 == 0 else inner
        x = cx + math.cos(angle) * radius
        y = cy + math.sin(angle) * radius
        if i == 0:
            cr.move_to(x, y)
        else:
            cr.line_to(x, y)
    cr.close_path()


def _draw_phantom_banner(widget, cr, data: dict[str, Any]) -> bool:
    """Persona 5 Noir-Comic slanted hero banner with diagonal cuts and star."""
    alloc = widget.get_allocation()
    w, h = float(alloc.width), float(alloc.height)
    if w < 10 or h < 10:
        return False
    ink = (0.04, 0.04, 0.05)
    paper = (1.0, 1.0, 1.0)
    red = (0.85, 0.02, 0.09)

    # Outer offset shadow slab
    cr.new_path()
    cr.move_to(12, 12)
    cr.line_to(w - 4, 6)
    cr.line_to(w - 18, h - 4)
    cr.line_to(2, h - 2)
    cr.close_path()
    cr.set_source_rgb(*(paper if not data["accent"] else red))
    cr.fill()

    # Main black comic panel
    cr.new_path()
    cr.move_to(6, 8)
    cr.line_to(w - 10, 2)
    cr.line_to(w - 24, h - 10)
    cr.line_to(0, h - 8)
    cr.close_path()
    cr.set_source_rgb(*ink)
    cr.fill_preserve()
    cr.set_source_rgb(*paper)
    cr.set_line_width(3.0)
    cr.stroke()

    # Diagonal crimson slash strip on the left
    cr.new_path()
    cr.move_to(14, h - 10)
    cr.line_to(72, 6)
    cr.line_to(118, 5)
    cr.line_to(60, h - 9)
    cr.close_path()
    cr.set_source_rgb(*red)
    cr.fill()

    # 5-point Phantom star emblem
    _draw_phantom_star(cr, 62, h * 0.48, 25.0, 10.5)
    cr.set_source_rgb(*paper)
    cr.fill_preserve()
    cr.set_source_rgb(*ink)
    cr.set_line_width(2.5)
    cr.stroke()

    # Bold uppercase callout headline
    cr.select_font_face("Anton", 0, 1)
    cr.set_font_size(24.0)
    cr.set_source_rgb(*paper)
    cr.move_to(118, h * 0.46)
    cr.show_text(data["headline"])

    # Slanted white stamp tag with distro & sources
    stamp = data["stamp"]
    cr.select_font_face("Sans", 0, 1)
    cr.set_font_size(11.5)
    ext = cr.text_extents(stamp)
    tx, ty = 118.0, h * 0.60
    tw = min(w - tx - 38.0, ext.width + 20.0)
    th = 22.0
    cr.new_path()
    cr.move_to(tx + 6, ty)
    cr.line_to(tx + tw + 6, ty - 2)
    cr.line_to(tx + tw, ty + th - 2)
    cr.line_to(tx, ty + th)
    cr.close_path()
    cr.set_source_rgb(*paper)
    cr.fill_preserve()
    cr.set_source_rgb(*ink)
    cr.set_line_width(2.0)
    cr.stroke()

    cr.set_source_rgb(*ink)
    cr.move_to(tx + 12, ty + 14)
    cr.show_text(stamp)
    return False


# ---------------------------------------------------------------------------
# Shared real-backend action binder
# ---------------------------------------------------------------------------

def _bind_software_search(win, container, Gtk, *, row_css: str | None = None,
                          progress_cb=None, use_meridian_card: bool = False) -> None:
    """Attach the real distro-agnostic software search + install UI."""
    search_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
    entry = Gtk.Entry()
    entry.set_placeholder_text(_("Search packages (e.g. htop, gimp)…"))
    entry.get_accessible().set_name(_("Search software"))
    btn = Gtk.Button(label=_("Search"))
    btn.get_style_context().add_class("suggested-action")
    search_row.pack_start(entry, True, True, 0)
    search_row.pack_start(btn, False, False, 0)
    container.pack_start(search_row, False, False, 2)

    status = Gtk.Label(xalign=0)
    status.set_line_wrap(True)
    status.get_style_context().add_class("ricespice-note")
    container.pack_start(status, False, False, 0)

    results_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
    container.pack_start(results_box, False, False, 4)

    def on_installed(res, pkg_name: str) -> None:
        if isinstance(res, Exception):
            status.set_text(_("Installation failed: {}").format(_(str(res))))
        else:
            status.set_text(_("Installed {} ({})").format(pkg_name, res["backend"]))

    def render_results(results) -> None:
        for child in results_box.get_children():
            results_box.remove(child)
        if isinstance(results, Exception):
            status.set_text(_("Search failed: {}").format(_(str(results))))
            return
        status.set_text(
            _("{} result(s)").format(len(results)) if results else _("No matching packages found.")
        )
        for item in results[:25]:
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            if row_css:
                row.get_style_context().add_class(row_css)
            label_text = (
                f"{item.name} [{item.backend}]"
                + (f" {item.version}" if item.version else "")
                + (f" — {item.summary}" if item.summary else "")
            )
            lbl = Gtk.Label(xalign=0, label=label_text)
            lbl.set_ellipsize(3)
            row.pack_start(lbl, True, True, 0)
            inst_btn = Gtk.Button(label=_("Install"))
            inst_btn.connect(
                "clicked",
                lambda _b, pkg=item: win._background(
                    lambda: _safe_run(lambda: ricecooker.install_package(
                        pkg.backend, pkg.install_id, progress=progress_cb
                    )),
                    lambda res, name=pkg.name: on_installed(res, name),
                ),
            )
            row.pack_end(inst_btn, False, False, 0)
            results_box.pack_start(row, False, False, 0)
        results_box.show_all()

    def trigger_search(_w=None) -> None:
        term = entry.get_text().strip()
        status.set_text(_("Searching…"))
        win._background(lambda: _safe_run(lambda: ricecooker.search(term)), render_results)

    btn.connect("clicked", trigger_search)
    entry.connect("activate", trigger_search)


def _populate_history(container, Gtk, history: list[dict[str, Any]], *,
                      row_css: str | None = None) -> None:
    if not history:
        lbl = Gtk.Label(xalign=0, label=_("No updates installed yet."))
        lbl.get_style_context().add_class("ricespice-note")
        container.pack_start(lbl, False, False, 0)
        return
    for entry in history[:10]:
        lbl = Gtk.Label(xalign=0, label=_format_history_line(entry))
        lbl.set_ellipsize(3)
        if row_css:
            lbl.get_style_context().add_class(row_css)
        container.pack_start(lbl, False, False, 0)


# ---------------------------------------------------------------------------
# Entry point: dispatch to the active rice's authentic renderer
# ---------------------------------------------------------------------------

def render_updates_page(win) -> None:
    """Populate ``win.content`` for the ``updates`` page using the active rice."""
    rc_status = ricecooker.status()
    reason = rc_status["reason"]
    if reason is not None:
        win._text(_("RiceCooker is unavailable: ") + _(reason), css="ricespice-note")
        win._show_content()
        return
    if getattr(win, "win10", False):
        _render_win10(win, rc_status)
    elif getattr(win, "luna", False):
        _render_luna(win, rc_status)
    elif getattr(win, "meridian", False):
        _render_meridian(win, rc_status)
    elif getattr(win, "phantom", False):
        _render_phantom(win, rc_status)
    else:
        _render_generic(win, rc_status)


# ---------------------------------------------------------------------------
# 1. Cobalt (Windows 10) — Windows Update
# ---------------------------------------------------------------------------

def _render_win10(win, rc_status: dict[str, Any]) -> None:
    Gtk, GLib = win.Gtk, win.GLib
    state_disk = ricecooker.load_state()
    prefs = ricecooker.load_prefs()

    hero = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=16)
    hero.get_style_context().add_class("win10-update-hero")
    icon = Gtk.Image.new_from_icon_name("software-update-available-symbolic", Gtk.IconSize.DIALOG)
    icon.set_pixel_size(44)
    hero.pack_start(icon, False, False, 0)

    hero_text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
    headline = Gtk.Label(xalign=0, label=_("You're up to date"))
    headline.get_style_context().add_class("win10-update-headline")
    sub = Gtk.Label(xalign=0, label=format_checked_time(state_disk["checked"]))
    sub.get_style_context().add_class("ricespice-note")
    sources = Gtk.Label(xalign=0, label=_sources_line(rc_status))
    sources.get_style_context().add_class("ricespice-note")
    hero_text.pack_start(headline, False, False, 0)
    hero_text.pack_start(sub, False, False, 0)
    hero_text.pack_start(sources, False, False, 0)
    hero.pack_start(hero_text, True, True, 0)
    win.content.pack_start(hero, False, False, 4)

    for item in rc_status["backends"]:
        if not item["usable"]:
            win._text(item["display"] + ": " + _(item["reason"]), css="ricespice-note")

    bar = Gtk.ProgressBar()
    bar.set_no_show_all(True)
    bar.hide()
    win.content.pack_start(bar, False, False, 4)

    actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    listing = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
    win.content.pack_start(actions, False, False, 6)
    win.content.pack_start(listing, False, False, 4)

    def progress(percent: int, phase: str) -> None:
        def update_ui():
            bar.show()
            if percent < 0:
                bar.pulse()
            else:
                bar.set_fraction(max(0.0, min(1.0, percent / 100.0)))
            sub.set_text((_("Working…") if percent < 0 else _("Working… {}%").format(percent)) + f"  {phase}".strip())
            return False
        GLib.idle_add(update_ui)

    def show_updates(updates, reboot_needed: bool = False) -> None:
        bar.hide()
        for box in (listing, actions):
            for child in box.get_children():
                box.remove(child)
        if isinstance(updates, Exception):
            icon.set_from_icon_name("dialog-error-symbolic", Gtk.IconSize.DIALOG)
            headline.set_text(_("Check failed: {}").format(_(str(updates))))
            updates_list: list = []
        else:
            updates_list = list(updates)
            st = status_state(updates_list, reboot_needed=reboot_needed)
            icon_name = {
                "reboot": "system-reboot-symbolic",
                "security": "security-medium-symbolic",
                "available": "software-update-available-symbolic",
            }.get(st["kind"], "emblem-ok-symbolic")
            icon.set_from_icon_name(icon_name, Gtk.IconSize.DIALOG)
            headline.set_text(_headline_for_state(st))
            sub.set_text(format_checked_time(ricecooker.load_state()["checked"]))
        for u in updates_list[:100]:
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            row.get_style_context().add_class("win10-update-row")
            if u.kind == "security":
                tag = Gtk.Label(label=_("Security"))
                tag.get_style_context().add_class("win10-update-badge-sec")
                row.pack_start(tag, False, False, 0)
            lbl = Gtk.Label(
                xalign=0,
                label=f"{u.name} {u.version} [{u.backend}]"
                + (f" — {u.summary}" if u.summary else ""),
            )
            lbl.set_ellipsize(3)
            row.pack_start(lbl, True, True, 0)
            listing.pack_start(row, False, False, 0)
        if len(updates_list) > 100:
            listing.pack_start(Gtk.Label(xalign=0, label=_("…and {} more").format(
                len(updates_list) - 100)), False, False, 0)
        check_btn = Gtk.Button(label=_("Check for updates"))
        if not updates_list:
            check_btn.get_style_context().add_class("suggested-action")
        check_btn.connect("clicked", lambda _b: (
            bar.show(), bar.pulse(),
            headline.set_text(_("Checking for updates…")),
            win._background(lambda: _safe_run(lambda: ricecooker.check(progress=progress)), show_updates),
        ))
        actions.pack_start(check_btn, False, False, 0)
        if updates_list:
            ids = [u.package_id for u in updates_list]
            inst_btn = Gtk.Button(label=_("Download and install"))
            inst_btn.get_style_context().add_class("suggested-action")
            inst_btn.connect("clicked", lambda _b: (
                bar.show(), bar.pulse(),
                win._background(lambda: _safe_run(lambda: ricecooker.install(ids, progress=progress)), on_done),
            ))
            actions.pack_start(inst_btn, False, False, 0)
        listing.show_all()
        actions.show_all()

    def on_done(result) -> None:
        if isinstance(result, Exception):
            bar.hide()
            headline.set_text(_("Installation failed: {}").format(_(str(result))))
            return
        win._background(
            lambda: _safe_run(lambda: ricecooker.check(refresh=False)),
            lambda ups: show_updates(ups, reboot_needed=bool(result.get("reboot"))),
        )

    win._text("Automatic checks", css="ricespice-section")
    interval = Gtk.ComboBoxText()
    interval.get_accessible().set_name(_("Check for updates automatically"))
    for key, label in (("daily", "Daily"), ("weekly", "Weekly"), ("never", "Never")):
        interval.append(key, _(label))
    interval.set_active_id(prefs["check"])
    interval.connect("changed", lambda w: win._background(
        lambda: ricecooker.save_prefs({"check": w.get_active_id()}),
        lambda _p: win._state("Update preference saved"),
    ))
    cadence_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
    cadence_row.pack_start(Gtk.Label(xalign=0, label=_("Check automatically")), True, True, 0)
    cadence_row.pack_end(interval, False, False, 0)
    win.content.pack_start(cadence_row, False, False, 2)

    notify_sw = Gtk.Switch()
    notify_sw.set_active(bool(prefs["notify"]))
    notify_sw.get_accessible().set_name(_("Notify me when updates are ready"))
    notify_sw.connect("notify::active", lambda w, _p: win._background(
        lambda: ricecooker.save_prefs({"notify": bool(w.get_active())}),
        lambda _p: win._state("Update preference saved"),
    ))
    n_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
    n_row.pack_start(Gtk.Label(xalign=0, label=_("Notify me when updates are ready")), True, True, 0)
    n_row.pack_end(notify_sw, False, False, 0)
    win.content.pack_start(n_row, False, False, 2)

    win._text("Install software", css="ricespice-section")
    _bind_software_search(win, win.content, Gtk, row_css="win10-update-row", progress_cb=progress)

    win._text("Update history", css="ricespice-section")
    _populate_history(win.content, Gtk, ricecooker.load_history(), row_css="win10-update-row")

    win._show_content()
    win._background(lambda: _safe_run(lambda: ricecooker.check(refresh=False)), show_updates)


# ---------------------------------------------------------------------------
# 2. Luna (Windows XP) — Automatic Updates Properties Sheet
# ---------------------------------------------------------------------------

def _render_luna(win, rc_status: dict[str, Any]) -> None:
    Gtk, GLib = win.Gtk, win.GLib
    state_disk = ricecooker.load_state()
    prefs = ricecooker.load_prefs()

    # Tab 1: Updates ("System updates")
    win._text("System updates", css="ricespice-section")
    banner = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
    banner.get_style_context().add_class("luna-update-banner")
    shield = Gtk.DrawingArea()
    shield.set_size_request(42, 46)
    shield.connect("draw", lambda w, cr: _draw_xp_shield(w, cr, "green"))
    banner.pack_start(shield, False, False, 0)
    banner_text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
    banner_title = Gtk.Label(xalign=0, label=format_checked_time(state_disk["checked"]))
    banner_sub = Gtk.Label(xalign=0, label=_sources_line(rc_status))
    banner_sub.set_line_wrap(True)
    banner_sub.get_style_context().add_class("ricespice-note")
    banner_text.pack_start(banner_title, False, False, 0)
    banner_text.pack_start(banner_sub, False, False, 0)
    banner.pack_start(banner_text, True, True, 0)
    win.content.pack_start(banner, False, False, 4)

    for item in rc_status["backends"]:
        if not item["usable"]:
            win._text(item["display"] + ": " + _(item["reason"]), css="ricespice-note")

    status = Gtk.Label(xalign=0)
    status.set_line_wrap(True)
    win.content.pack_start(status, False, False, 2)
    bar = Gtk.ProgressBar()
    bar.set_no_show_all(True)
    bar.hide()
    win.content.pack_start(bar, False, False, 2)

    listing = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
    actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    win.content.pack_start(listing, False, False, 4)
    win.content.pack_start(actions, False, False, 4)

    def progress(percent: int, phase: str) -> None:
        def update_ui():
            bar.show()
            if percent < 0:
                bar.pulse()
            else:
                bar.set_fraction(max(0.0, min(1.0, percent / 100.0)))
            status.set_text((_("Working…") if percent < 0 else _("Working… {}%").format(percent)) + f"  {phase}".strip())
            return False
        GLib.idle_add(update_ui)

    def show_updates(updates) -> None:
        bar.hide()
        for box in (listing, actions):
            for child in box.get_children():
                box.remove(child)
        if isinstance(updates, Exception):
            status.set_text(_("Check failed: {}").format(_(str(updates))))
            updates_list: list = []
        else:
            updates_list = list(updates)
            status.set_text(_("{} update(s) ready to install").format(len(updates_list))
                            if updates_list else _("Your software is up to date"))
        for update in updates_list[:100]:
            tag = _("Security") + " · " if update.kind == "security" else ""
            row = Gtk.Label(
                xalign=0,
                label=f"{tag}{update.name} {update.version}"
                + (f" — {update.summary}" if update.summary else ""),
            )
            row.set_ellipsize(3)
            listing.pack_start(row, False, False, 0)
        if len(updates_list) > 100:
            listing.pack_start(Gtk.Label(xalign=0, label=_("…and {} more").format(
                len(updates_list) - 100)), False, False, 0)
        check_btn = Gtk.Button(label=_("Check for updates"))
        check_btn.connect("clicked", lambda _b: win._background(
            lambda: _safe_run(lambda: ricecooker.check(progress=progress)), show_updates))
        actions.pack_start(check_btn, False, False, 0)
        if updates_list:
            ids = [u.package_id for u in updates_list]
            inst_btn = Gtk.Button(label=_("Install all updates"))
            inst_btn.get_style_context().add_class("suggested-action")
            inst_btn.connect("clicked", lambda _b: win._background(
                lambda: _safe_run(lambda: ricecooker.install(ids, progress=progress)), installed))
            actions.pack_start(inst_btn, False, False, 0)
        listing.show_all()
        actions.show_all()

    def installed(result) -> None:
        if isinstance(result, Exception):
            bar.hide()
            status.set_text(_("Installation failed: {}").format(_(str(result))))
            return
        message = _("{} updates installed.").format(result["installed"])
        if result["reboot"]:
            message += " " + _("Restart the computer to finish.")
        win._background(lambda: _safe_run(lambda: ricecooker.check(refresh=False)),
                        lambda ups: (show_updates(ups), status.set_text(message)))

    # Tab 2: Automatic Updates (XP 4 radio buttons)
    win._text("Automatic Updates", css="ricespice-section")
    current_mode = luna_schedule_mode(prefs)
    group = None
    for mode_id, label in (
        ("auto", "Automatic (recommended)"),
        ("weekly", "Check weekly and notify me"),
        ("silent", "Check daily without notifying"),
        ("off", "Turn off Automatic Updates"),
    ):
        radio = (Gtk.RadioButton.new_with_label_from_widget(group, _(label))
                 if group else Gtk.RadioButton.new_with_label(None, _(label)))
        group = group or radio
        radio.set_active(mode_id == current_mode)
        radio.connect("toggled", lambda b, m=mode_id: b.get_active() and win._background(
            lambda: ricecooker.save_prefs(prefs_for_luna_mode(m)),
            lambda _p: win._state("Update preference saved"),
        ))
        win.content.pack_start(radio, False, False, 2)

    # Tab 3: Software & History
    win._text("Install software", css="ricespice-section")
    _bind_software_search(win, win.content, Gtk, progress_cb=progress)
    win._text("Update history", css="ricespice-section")
    _populate_history(win.content, Gtk, ricecooker.load_history())

    win._show_content()
    win._background(lambda: _safe_run(lambda: ricecooker.check(refresh=False)), show_updates)


# ---------------------------------------------------------------------------
# 3. Meridian (macOS) — Software Update
# ---------------------------------------------------------------------------

def _render_meridian(win, rc_status: dict[str, Any]) -> None:
    Gtk, GLib = win.Gtk, win.GLib
    state_disk = ricecooker.load_state()
    prefs = ricecooker.load_prefs()

    # Hero card
    hero_card = win._meridian_card()
    hero_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
    hero_row.get_style_context().add_class("meridian-update-hero")
    badge = Gtk.Box()
    badge.get_style_context().add_class("meridian-badge-large")
    badge.get_style_context().add_class("meridian-badge-slate")
    badge.set_halign(Gtk.Align.CENTER)
    badge.set_valign(Gtk.Align.CENTER)
    b_icon = Gtk.Image.new_from_icon_name("software-update-available-symbolic", Gtk.IconSize.DND)
    b_icon.set_pixel_size(28)
    badge.pack_start(b_icon, True, True, 0)
    hero_row.pack_start(badge, False, False, 0)

    mid = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
    headline = Gtk.Label(xalign=0, label=_("You're up to date"))
    headline.get_style_context().add_class("meridian-pane-title")
    sub = Gtk.Label(xalign=0, label=_sources_line(rc_status))
    sub.get_style_context().add_class("meridian-pane-desc")
    checked_lbl = Gtk.Label(xalign=0, label=format_checked_time(state_disk["checked"]))
    checked_lbl.get_style_context().add_class("ricespice-note")
    mid.pack_start(headline, False, False, 0)
    mid.pack_start(sub, False, False, 0)
    mid.pack_start(checked_lbl, False, False, 0)
    hero_row.pack_start(mid, True, True, 0)

    action_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
    action_box.set_valign(Gtk.Align.CENTER)
    hero_row.pack_end(action_box, False, False, 0)
    hero_card.pack_start(hero_row, False, False, 0)

    bar = Gtk.ProgressBar()
    bar.set_no_show_all(True)
    bar.hide()
    hero_card.pack_start(bar, False, False, 6)

    for item in rc_status["backends"]:
        if not item["usable"]:
            win._text(item["display"] + ": " + _(item["reason"]), css="ricespice-note")

    updates_card = win._meridian_card("Available updates")
    listing = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
    updates_card.pack_start(listing, False, False, 0)

    def progress(percent: int, phase: str) -> None:
        def update_ui():
            bar.show()
            if percent < 0:
                bar.pulse()
            else:
                bar.set_fraction(max(0.0, min(1.0, percent / 100.0)))
            checked_lbl.set_text((_("Working…") if percent < 0 else _("Working… {}%").format(percent)) + f"  {phase}".strip())
            return False
        GLib.idle_add(update_ui)

    def show_updates(updates, reboot_needed: bool = False) -> None:
        bar.hide()
        for box in (listing, action_box):
            for child in box.get_children():
                box.remove(child)
        if isinstance(updates, Exception):
            headline.set_text(_("Check failed: {}").format(_(str(updates))))
            updates_list: list = []
        else:
            updates_list = list(updates)
            st = status_state(updates_list, reboot_needed=reboot_needed)
            headline.set_text(_headline_for_state(st))
            checked_lbl.set_text(format_checked_time(ricecooker.load_state()["checked"]))
        if not updates_list:
            none_lbl = Gtk.Label(xalign=0, label=_("Your software is up to date"))
            none_lbl.get_style_context().add_class("ricespice-note")
            listing.pack_start(none_lbl, False, False, 2)
        for u in updates_list[:100]:
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            row.get_style_context().add_class("meridian-row")
            if u.kind == "security":
                pill = Gtk.Label(label=_("Security"))
                pill.get_style_context().add_class("meridian-update-pill")
                row.pack_start(pill, False, False, 0)
            name = Gtk.Label(xalign=0, label=f"{u.name} {u.version}")
            name.get_style_context().add_class("meridian-row-label")
            name.set_ellipsize(3)
            row.pack_start(name, True, True, 0)
            repo = Gtk.Label(xalign=1, label=u.backend)
            repo.get_style_context().add_class("meridian-row-value")
            row.pack_end(repo, False, False, 0)
            listing.pack_start(row, False, False, 0)
        if len(updates_list) > 100:
            listing.pack_start(Gtk.Label(xalign=0, label=_("…and {} more").format(
                len(updates_list) - 100)), False, False, 0)
        if updates_list:
            ids = [u.package_id for u in updates_list]
            upd_btn = Gtk.Button(label=_("Update Now"))
            upd_btn.get_style_context().add_class("suggested-action")
            upd_btn.connect("clicked", lambda _b: (
                bar.show(), bar.pulse(),
                win._background(lambda: _safe_run(lambda: ricecooker.install(ids, progress=progress)), on_done),
            ))
            action_box.pack_start(upd_btn, False, False, 0)
        chk_btn = Gtk.Button(label=_("Check for updates"))
        chk_btn.connect("clicked", lambda _b: (
            bar.show(), bar.pulse(),
            headline.set_text(_("Checking for updates…")),
            win._background(lambda: _safe_run(lambda: ricecooker.check(progress=progress)), show_updates),
        ))
        action_box.pack_start(chk_btn, False, False, 0)
        listing.show_all()
        action_box.show_all()

    def on_done(result) -> None:
        if isinstance(result, Exception):
            bar.hide()
            headline.set_text(_("Installation failed: {}").format(_(str(result))))
            return
        win._background(
            lambda: _safe_run(lambda: ricecooker.check(refresh=False)),
            lambda ups: show_updates(ups, reboot_needed=bool(result.get("reboot"))),
        )

    auto_card = win._meridian_card("Automatic checks")
    interval = Gtk.ComboBoxText()
    interval.get_accessible().set_name(_("Check for updates automatically"))
    for key, label in (("daily", "Daily"), ("weekly", "Weekly"), ("never", "Never")):
        interval.append(key, _(label))
    interval.set_active_id(prefs["check"])
    interval.connect("changed", lambda w: win._background(
        lambda: ricecooker.save_prefs({"check": w.get_active_id()}),
        lambda _p: win._state("Update preference saved"),
    ))
    win._meridian_row(auto_card, "Check automatically", interval)

    notify_sw = Gtk.Switch()
    notify_sw.set_active(bool(prefs["notify"]))
    notify_sw.get_accessible().set_name(_("Notify me when updates are ready"))
    notify_sw.connect("notify::active", lambda w, _p: win._background(
        lambda: ricecooker.save_prefs({"notify": bool(w.get_active())}),
        lambda _p: win._state("Update preference saved"),
    ))
    win._meridian_row(auto_card, "Notify me when updates are ready", notify_sw)

    sw_card = win._meridian_card("Install software")
    _bind_software_search(win, sw_card, Gtk, row_css="meridian-row", progress_cb=progress,
                          use_meridian_card=True)

    hist_card = win._meridian_card("Update history")
    _populate_history(hist_card, Gtk, ricecooker.load_history(), row_css="meridian-row")

    win._show_content()
    win._background(lambda: _safe_run(lambda: ricecooker.check(refresh=False)), show_updates)


# ---------------------------------------------------------------------------
# 4. Phantom (Persona 5 Noir-Comic) — Slanted Hero Banner + Cut-Paper Cards
# ---------------------------------------------------------------------------

def _render_phantom(win, rc_status: dict[str, Any]) -> None:
    Gtk, GLib = win.Gtk, win.GLib
    state_disk = ricecooker.load_state()
    prefs = ricecooker.load_prefs()
    distro_name = (rc_status.get("distro") or {}).get("pretty_name") or "Linux"
    sources_sum = rc_status.get("summary") or "SYSTEM"
    banner_data = phantom_banner_texts(status_state(), distro_name, sources_sum)

    banner = Gtk.DrawingArea()
    banner.set_size_request(-1, 108)
    banner.get_style_context().add_class("phantom-banner")
    banner.get_style_context().add_class("phantom-done")
    banner.connect("draw", lambda w, cr: _draw_phantom_banner(w, cr, banner_data))
    win.content.pack_start(banner, False, False, 4)

    win._text("Pending patches", css="ricespice-section")
    status = Gtk.Label(xalign=0, label=format_checked_time(state_disk["checked"]))
    status.set_line_wrap(True)
    status.get_style_context().add_class("ricespice-note")
    win.content.pack_start(status, False, False, 0)

    bar = Gtk.ProgressBar()
    bar.get_style_context().add_class("phantom-update-bar")
    bar.set_no_show_all(True)
    bar.hide()
    win.content.pack_start(bar, False, False, 4)

    listing = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
    actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    win.content.pack_start(listing, False, False, 4)
    win.content.pack_start(actions, False, False, 4)

    def set_banner(st: dict[str, Any]) -> None:
        banner_data.update(phantom_banner_texts(st, distro_name, sources_sum))
        banner.queue_draw()

    def progress(percent: int, phase: str) -> None:
        def update_ui():
            bar.show()
            if percent < 0:
                bar.pulse()
            else:
                bar.set_fraction(max(0.0, min(1.0, percent / 100.0)))
            status.set_text((_("Working…") if percent < 0 else _("Working… {}%").format(percent)) + f"  {phase}".strip())
            return False
        GLib.idle_add(update_ui)

    def show_updates(updates, reboot_needed: bool = False) -> None:
        bar.hide()
        for box in (listing, actions):
            for child in box.get_children():
                box.remove(child)
        if isinstance(updates, Exception):
            set_banner(status_state(error=str(updates)))
            status.set_text(_("Check failed: {}").format(_(str(updates))))
            updates_list: list = []
        else:
            updates_list = list(updates)
            st = status_state(updates_list, reboot_needed=reboot_needed)
            set_banner(st)
            status.set_text(_("{} update(s) ready to install").format(len(updates_list))
                            if updates_list else _("Your software is up to date"))
        for u in updates_list[:100]:
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            row.get_style_context().add_class("phantom-update-pkg")
            if u.kind == "security":
                tag = Gtk.Label(label="★ " + _("Security").upper())
                tag.get_style_context().add_class("phantom-update-sec")
                row.pack_start(tag, False, False, 0)
            lbl = Gtk.Label(xalign=0, label=f"{u.name.upper()}  {u.version}  [{u.backend.upper()}]")
            lbl.set_ellipsize(3)
            row.pack_start(lbl, True, True, 0)
            listing.pack_start(row, False, False, 0)
        if len(updates_list) > 100:
            listing.pack_start(Gtk.Label(xalign=0, label=_("…and {} more").format(
                len(updates_list) - 100)), False, False, 0)
        chk_btn = Gtk.Button(label=_("Check for updates"))
        chk_btn.connect("clicked", lambda _b: (
            set_banner(status_state(checking=True)),
            bar.show(), bar.pulse(),
            win._background(lambda: _safe_run(lambda: ricecooker.check(progress=progress)), show_updates),
        ))
        actions.pack_start(chk_btn, False, False, 0)
        if updates_list:
            ids = [u.package_id for u in updates_list]
            inst_btn = Gtk.Button(label=_("Install all updates"))
            inst_btn.get_style_context().add_class("suggested-action")
            inst_btn.connect("clicked", lambda _b: (
                bar.show(), bar.pulse(),
                win._background(lambda: _safe_run(lambda: ricecooker.install(ids, progress=progress)), on_done),
            ))
            actions.pack_start(inst_btn, False, False, 0)
        listing.show_all()
        actions.show_all()

    def on_done(result) -> None:
        if isinstance(result, Exception):
            bar.hide()
            set_banner(status_state(error=str(result)))
            status.set_text(_("Installation failed: {}").format(_(str(result))))
            return
        win._background(
            lambda: _safe_run(lambda: ricecooker.check(refresh=False)),
            lambda ups: show_updates(ups, reboot_needed=bool(result.get("reboot"))),
        )

    win._text("Install software", css="ricespice-section")
    _bind_software_search(win, win.content, Gtk, row_css="phantom-update-pkg", progress_cb=progress)

    win._text("Automatic checks", css="ricespice-section")
    interval = Gtk.ComboBoxText()
    interval.get_accessible().set_name(_("Check for updates automatically"))
    for key, label in (("daily", "Daily"), ("weekly", "Weekly"), ("never", "Never")):
        interval.append(key, _(label))
    interval.set_active_id(prefs["check"])
    interval.connect("changed", lambda w: win._background(
        lambda: ricecooker.save_prefs({"check": w.get_active_id()}),
        lambda _p: win._state("Update preference saved"),
    ))
    win.content.pack_start(Gtk.Label(xalign=0, label=_("Check automatically")), False, False, 0)
    win.content.pack_start(interval, False, False, 0)
    notify_cb = Gtk.CheckButton(label=_("Notify me when updates are ready"))
    notify_cb.set_active(bool(prefs["notify"]))
    notify_cb.connect("toggled", lambda w: win._background(
        lambda: ricecooker.save_prefs({"notify": bool(w.get_active())}),
        lambda _p: win._state("Update preference saved"),
    ))
    win.content.pack_start(notify_cb, False, False, 0)

    win._text("Update history", css="ricespice-section")
    _populate_history(win.content, Gtk, ricecooker.load_history(), row_css="phantom-update-pkg")

    win._show_content()
    win._background(lambda: _safe_run(lambda: ricecooker.check(refresh=False)), show_updates)


# ---------------------------------------------------------------------------
# 5. Generic distro-agnostic fallback
# ---------------------------------------------------------------------------

def _render_generic(win, rc_status: dict[str, Any]) -> None:
    Gtk, GLib = win.Gtk, win.GLib
    state_disk = ricecooker.load_state()
    prefs = ricecooker.load_prefs()
    win._text("RiceCooker", css="ricespice-section")
    win._text(_sources_line(rc_status), css="ricespice-note")
    status = Gtk.Label(xalign=0, label=format_checked_time(state_disk["checked"]))
    status.set_line_wrap(True)
    win.content.pack_start(status, False, False, 0)
    listing = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
    actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    win.content.pack_start(listing, False, False, 4)
    win.content.pack_start(actions, False, False, 4)

    def progress(percent: int, phase: str) -> None:
        text = _("Working…") if percent < 0 else _("Working… {}%").format(percent)
        GLib.idle_add(status.set_text, f"{text}  {phase}".strip())

    def show_updates(updates) -> None:
        for box in (listing, actions):
            for child in box.get_children():
                box.remove(child)
        if isinstance(updates, Exception):
            status.set_text(_("Check failed: {}").format(_(str(updates))))
            updates_list: list = []
        else:
            updates_list = list(updates)
            status.set_text(_("{} update(s) ready to install").format(len(updates_list))
                            if updates_list else _("Your software is up to date"))
        for u in updates_list[:100]:
            tag = _("Security") + " · " if u.kind == "security" else ""
            row = Gtk.Label(xalign=0, label=f"{tag}{u.name} {u.version} [{u.backend}]")
            row.set_ellipsize(3)
            listing.pack_start(row, False, False, 0)
        if len(updates_list) > 100:
            listing.pack_start(Gtk.Label(xalign=0, label=_("…and {} more").format(
                len(updates_list) - 100)), False, False, 0)
        chk = Gtk.Button(label=_("Check for updates"))
        chk.connect("clicked", lambda _b: win._background(
            lambda: _safe_run(lambda: ricecooker.check(progress=progress)), show_updates))
        actions.pack_start(chk, False, False, 0)
        if updates_list:
            ids = [u.package_id for u in updates_list]
            inst = Gtk.Button(label=_("Install all updates"))
            inst.get_style_context().add_class("suggested-action")
            inst.connect("clicked", lambda _b: win._background(
                lambda: _safe_run(lambda: ricecooker.install(ids, progress=progress)),
                lambda _r: win._background(lambda: _safe_run(lambda: ricecooker.check(refresh=False)), show_updates),
            ))
            actions.pack_start(inst, False, False, 0)
        listing.show_all()
        actions.show_all()

    win._text("Install software", css="ricespice-section")
    _bind_software_search(win, win.content, Gtk, progress_cb=progress)
    win._text("Automatic checks", css="ricespice-section")
    interval = Gtk.ComboBoxText()
    interval.get_accessible().set_name(_("Check for updates automatically"))
    for key, label in (("daily", "Daily"), ("weekly", "Weekly"), ("never", "Never")):
        interval.append(key, _(label))
    interval.set_active_id(prefs["check"])
    interval.connect("changed", lambda w: win._background(
        lambda: ricecooker.save_prefs({"check": w.get_active_id()}),
        lambda _p: win._state("Update preference saved"),
    ))
    win.content.pack_start(interval, False, False, 0)
    win._text("Update history", css="ricespice-section")
    _populate_history(win.content, Gtk, ricecooker.load_history())
    win._show_content()
    win._background(lambda: _safe_run(lambda: ricecooker.check(refresh=False)), show_updates)
