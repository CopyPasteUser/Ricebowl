"""Distro-agnostic, rice-native RiceCooker UI renderers for RiceSpice.

Every renderer drives the exact same real ``ricecooker`` backend (apt via
PackageKit, pacman + optional read-only AUR, dnf, zypper, apk, xbps, Flatpak)
while presenting each rice's authentic design language:

- Cobalt (``win10``): Windows 10 *Windows Update* hero, Cairo sync emblem, bounded list & links
- Luna (``xp-luna``): Windows XP *Automatic Updates Properties* sheet, semantic shield & sunken listbox
- Meridian (``meridian``): macOS *Software Update* rounded card, circular emblem, horizontal actions & pills
- Phantom (``phantom``): Persona 5 Noir-Comic slanted banner, action strip, balanced cut-paper cards
"""

from __future__ import annotations

import math
import time
from typing import Any

from . import ricecooker
from .system_switches_view import firmware_section
from .ui_catalog import translate as _


# ---------------------------------------------------------------------------
# Pure, GTK-free view-model helpers (unit-tested in tests/test_updates_views.py)
# ---------------------------------------------------------------------------

_APT_DISTROS = frozenset(
    ("debian", "ubuntu", "linuxmint", "pop", "elementary", "zorin", "kali", "raspbian")
)
_DNF_DISTROS = frozenset(("fedora", "rhel", "rocky", "almalinux", "centos"))
_BACKEND_LABELS = {
    "flatpak": "Flatpak",
    "pacman": "Pacman",
    "aur": "AUR",
    "dnf": "DNF",
    "zypper": "Zypper",
    "apk": "APK",
    "xbps": "XBPS",
    "apt": "APT",
    "steamos": "SteamOS",
    "riceware": "Riceware",
}


def source_badge_label(backend: str, rc_status: dict[str, Any] | None = None) -> str:
    """Return a clean human-facing package source badge (never raw ``packagekit``)."""
    key = str(backend or "").strip().lower()
    if key in _BACKEND_LABELS:
        return _BACKEND_LABELS[key]
    if key == "packagekit":
        status = rc_status or {}
        distro_id = str((status.get("distro") or {}).get("id") or "").strip().lower()
        summary = str(status.get("summary") or "").lower()
        if distro_id in _APT_DISTROS or "apt" in summary:
            return "APT"
        if distro_id in _DNF_DISTROS or "dnf" in summary:
            return "DNF"
        if distro_id.startswith(("opensuse", "suse")) or "zypper" in summary:
            return "Zypper"
        return "System"
    return backend.title() if backend else "System"


def display_package_name(update: Any, updates_list: list[Any]) -> str:
    """Disambiguate multi-arch sibling packages (e.g. ``libcaca0 (amd64)`` / ``(i386)``)."""
    name = getattr(update, "name", "")
    backend = getattr(update, "backend", "")
    arch = str(getattr(update, "arch", "") or "").strip()
    if not arch:
        return name
    arches = {
        str(getattr(item, "arch", "") or "").strip()
        for item in updates_list
        if getattr(item, "name", "") == name and getattr(item, "backend", "") == backend
    }
    arches.discard("")
    if len(arches) > 1:
        return f"{name} ({arch})"
    return name


def xp_shield_color(kind: str) -> str:
    """Map semantic update state onto the classic XP Security Center shield colour."""
    if kind == "up_to_date":
        return "green"
    if kind in ("available", "reboot"):
        return "amber"
    if kind in ("security", "error"):
        return "red"
    return "blue"


def status_state(
    updates: list | None = None,
    *,
    error: str | None = None,
    checking: bool = False,
    reboot_needed: bool = False,
    relogin_needed: bool = False,
) -> dict[str, Any]:
    """Classify the updater state into a rice-neutral semantic record."""
    if error:
        return {"kind": "error", "count": 0, "security_count": 0}
    if checking:
        return {"kind": "checking", "count": 0, "security_count": 0}
    if reboot_needed:
        return {"kind": "reboot", "count": len(updates or ()), "security_count": 0}
    if relogin_needed:  # drawn like a pending restart, worded as signing out
        return {"kind": "reboot", "relogin": True, "count": len(updates or ()), "security_count": 0}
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
        headline = "RE-ENTRY REQUIRED // SIGN OUT" if state.get("relogin") else "REBOOT REQUIRED"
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
    sources = (sources_summary or "SYSTEM").replace("PACKAGEKIT", "APT").replace("packagekit", "APT").upper()[:36]
    return {
        "headline": headline,
        "stamp": f"[ {distro} :: {sources} ]",
        "accent": accent,
    }


def _headline_for_state(state: dict[str, Any]) -> str:
    kind = state["kind"]
    count = int(state.get("count", 0))
    sec = int(state.get("security_count", 0))
    if kind == "checking":
        return _("Checking for updates…")
    if kind == "error":
        return _("Check failed: {}")
    if kind == "reboot":
        return _("Sign out and back in to use the new RiceBowl") if state.get("relogin") else _("Restart required")
    if kind == "security":
        if count == 1:
            return _("1 security update available")
        return _("{} updates available ({} security)").format(count, sec)
    if kind == "available":
        if count == 1:
            return _("1 update available")
        return _("{} updates available").format(count)
    return _("You're up to date")


def _safe_run(work):
    try:
        return work()
    except ricecooker.RiceCookerError as exc:
        return exc


def _clean_sources_summary(rc_status: dict[str, Any]) -> str:
    parts = []
    for item in rc_status.get("backends") or []:
        if item.get("usable"):
            label = source_badge_label(str(item.get("name") or ""), rc_status)
            if label not in parts:
                parts.append(label)
    if parts:
        summary = ", ".join(parts)
    else:
        summary = str(rc_status.get("summary") or "")
        summary = summary.replace("PackageKit", source_badge_label("packagekit", rc_status))
    if rc_status.get("aur_helper"):
        aur_label = f"AUR ({rc_status['aur_helper']})"
        summary = f"{summary}, {aur_label}" if summary else aur_label
    return summary


def _sources_line(rc_status: dict[str, Any]) -> str:
    distro = (rc_status.get("distro") or {}).get("pretty_name") or "Linux"
    summary = _clean_sources_summary(rc_status)
    return f"{distro} · {summary}" if summary else distro


def _hex_to_rgb(value: str | None, fallback: tuple[float, float, float]) -> tuple[float, float, float]:
    if not isinstance(value, str):
        return fallback
    s = value.strip().lstrip("#")
    if len(s) != 6:
        return fallback
    try:
        return (int(s[0:2], 16) / 255.0, int(s[2:4], 16) / 255.0, int(s[4:6], 16) / 255.0)
    except ValueError:
        return fallback


def _format_history_line(entry: dict[str, Any], rc_status: dict[str, Any] | None = None) -> str:
    when = time.strftime("%Y-%m-%d %H:%M", time.localtime(entry["timestamp"]))
    sample = ", ".join(entry["packages"][:4])
    more = f" (+{entry['count'] - 4})" if entry["count"] > 4 else ""
    backend = "/".join(source_badge_label(b, rc_status) for b in (entry.get("backends") or []))
    if backend:
        return f"{when} · {entry['count']} ({backend}): {sample}{more}"
    return f"{when} · {entry['count']}: {sample}{more}"


def _scrolled_list(
    Gtk,
    child,
    *,
    min_height: int = 150,
    max_height: int = 215,
    css: str | None = None,
):
    scroll = Gtk.ScrolledWindow()
    scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
    scroll.set_propagate_natural_height(True)
    scroll.set_min_content_height(min_height)
    scroll.set_max_content_height(max_height)
    scroll.set_shadow_type(Gtk.ShadowType.NONE)
    if css:
        scroll.get_style_context().add_class(css)
    scroll.add(child)
    return scroll


# ---------------------------------------------------------------------------
# Original Cairo vector emblems (zero external image files -> SG4-clean)
# ---------------------------------------------------------------------------

def _draw_sync_arrows(cr, cx: float, cy: float, r: float, color: tuple[float, float, float], width: float) -> None:
    """Crisp circular dual-arrow sync emblem."""
    cr.set_source_rgb(*color)
    cr.set_line_width(width)
    cr.set_line_cap(1)  # ROUND
    gap = 0.42
    # Top-right arc + arrowhead
    a0, a1 = -math.pi + gap, -gap
    cr.new_path()
    cr.arc(cx, cy, r, a0, a1)
    cr.stroke()
    ex, ey = cx + math.cos(a1) * r, cy + math.sin(a1) * r
    cr.new_path()
    cr.move_to(ex - width * 2.1, ey - width * 0.4)
    cr.line_to(ex, ey)
    cr.line_to(ex + width * 0.5, ey - width * 2.1)
    cr.stroke()
    # Bottom-left arc + arrowhead
    b0, b1 = gap, math.pi - gap
    cr.new_path()
    cr.arc(cx, cy, r, b0, b1)
    cr.stroke()
    ex2, ey2 = cx + math.cos(b1) * r, cy + math.sin(b1) * r
    cr.new_path()
    cr.move_to(ex2 + width * 2.1, ey2 + width * 0.4)
    cr.line_to(ex2, ey2)
    cr.line_to(ex2 - width * 0.5, ey2 + width * 2.1)
    cr.stroke()


def _draw_win10_sync_icon(
    widget,
    cr,
    kind: str,
    accent_rgb: tuple[float, float, float],
) -> bool:
    """Crisp 48x48 Windows 10 status glyph (never a jagged polygon starburst)."""
    alloc = widget.get_allocation()
    w, h = float(alloc.width), float(alloc.height)
    cx, cy = w / 2.0, h / 2.0
    r = min(w, h) * 0.38
    if kind == "up_to_date":
        cr.set_source_rgb(0.18, 0.65, 0.32)
        cr.set_line_width(2.4)
        cr.new_path()
        cr.arc(cx, cy, r, 0, 2 * math.pi)
        cr.stroke()
        cr.set_line_width(2.6)
        cr.move_to(cx - r * 0.42, cy + r * 0.04)
        cr.line_to(cx - r * 0.10, cy + r * 0.36)
        cr.line_to(cx + r * 0.46, cy - r * 0.28)
        cr.stroke()
    elif kind == "error":
        cr.set_source_rgb(0.86, 0.22, 0.22)
        cr.set_line_width(2.4)
        cr.new_path()
        cr.arc(cx, cy, r, 0, 2 * math.pi)
        cr.stroke()
        d = r * 0.36
        cr.move_to(cx - d, cy - d)
        cr.line_to(cx + d, cy + d)
        cr.move_to(cx + d, cy - d)
        cr.line_to(cx - d, cy + d)
        cr.stroke()
    elif kind == "security":
        cr.set_source_rgb(0.92, 0.62, 0.12)
        cr.set_line_width(2.4)
        cr.new_path()
        cr.arc(cx, cy, r, 0, 2 * math.pi)
        cr.stroke()
        cr.move_to(cx, cy - r * 0.42)
        cr.line_to(cx, cy + r * 0.14)
        cr.stroke()
        cr.new_path()
        cr.arc(cx, cy + r * 0.38, 1.8, 0, 2 * math.pi)
        cr.fill()
    elif kind == "reboot":
        _draw_sync_arrows(cr, cx, cy, r * 0.9, (0.92, 0.62, 0.12), 2.5)
    else:
        _draw_sync_arrows(cr, cx, cy, r * 0.92, accent_rgb, 2.5)
    return False


def _draw_xp_shield(widget, cr, color: str = "green") -> bool:
    """Classic XP Security Center shield emblem with glossy highlight and semantic colour."""
    alloc = widget.get_allocation()
    w, h = float(alloc.width), float(alloc.height)
    cx = w / 2.0
    top, mid, bot = h * 0.08, h * 0.56, h * 0.92
    half = min(w, h) * 0.37

    def shield_path():
        cr.new_path()
        cr.move_to(cx, top)
        cr.line_to(cx + half, top + h * 0.14)
        cr.line_to(cx + half * 0.88, mid)
        cr.curve_to(cx + half * 0.72, h * 0.78, cx + half * 0.25, h * 0.88, cx, bot)
        cr.curve_to(cx - half * 0.25, h * 0.88, cx - half * 0.72, h * 0.78, cx - half * 0.88, mid)
        cr.line_to(cx - half, top + h * 0.14)
        cr.close_path()

    palette = {
        "green": ((0.20, 0.64, 0.25), (0.36, 0.76, 0.40)),
        "amber": ((0.85, 0.54, 0.07), (0.96, 0.74, 0.24)),
        "red": ((0.79, 0.14, 0.11), (0.93, 0.32, 0.26)),
        "blue": ((0.17, 0.42, 0.87), (0.38, 0.62, 0.96)),
    }
    fill, highlight = palette.get(color, palette["blue"])

    shield_path()
    cr.set_source_rgb(*fill)
    cr.fill_preserve()
    cr.set_source_rgb(0.96, 0.97, 1.0)
    cr.set_line_width(2.0)
    cr.stroke()

    # Glossy left-upper facet for authentic XP sheen
    cr.save()
    shield_path()
    cr.clip()
    cr.set_source_rgba(*highlight, 0.52)
    cr.rectangle(cx - half, top, half, h * 0.42)
    cr.fill()
    cr.restore()

    # Inner semantic glyph
    cr.set_source_rgb(1.0, 1.0, 1.0)
    cr.set_line_width(2.6)
    cr.set_line_cap(1)
    if color == "green":
        cr.move_to(cx - half * 0.36, h * 0.49)
        cr.line_to(cx - half * 0.06, h * 0.65)
        cr.line_to(cx + half * 0.40, h * 0.34)
        cr.stroke()
    elif color in ("amber", "red"):
        cr.move_to(cx, h * 0.30)
        cr.line_to(cx, h * 0.56)
        cr.stroke()
        cr.new_path()
        cr.arc(cx, h * 0.69, 2.0, 0, 2 * math.pi)
        cr.fill()
    else:
        _draw_sync_arrows(cr, cx, h * 0.48, half * 0.42, (1.0, 1.0, 1.0), 2.1)
    return False


def _draw_meridian_status_emblem(
    widget,
    cr,
    kind: str,
    accent_rgb: tuple[float, float, float],
) -> bool:
    """Clean 44x44 circular macOS Software Update status badge."""
    alloc = widget.get_allocation()
    w, h = float(alloc.width), float(alloc.height)
    cx, cy = w / 2.0, h / 2.0
    r = min(w, h) * 0.43
    bg = {
        "up_to_date": (0.19, 0.68, 0.34),
        "security": (0.84, 0.14, 0.18),
        "error": (0.84, 0.14, 0.18),
        "reboot": (0.90, 0.58, 0.10),
    }.get(kind, accent_rgb)
    cr.set_source_rgb(*bg)
    cr.new_path()
    cr.arc(cx, cy, r, 0, 2 * math.pi)
    cr.fill()
    if kind == "up_to_date":
        cr.set_source_rgb(1.0, 1.0, 1.0)
        cr.set_line_width(2.7)
        cr.set_line_cap(1)
        cr.move_to(cx - r * 0.38, cy + r * 0.04)
        cr.line_to(cx - r * 0.08, cy + r * 0.34)
        cr.line_to(cx + r * 0.42, cy - r * 0.28)
        cr.stroke()
    elif kind in ("security", "error"):
        cr.set_source_rgb(1.0, 1.0, 1.0)
        cr.set_line_width(2.9)
        cr.set_line_cap(1)
        cr.move_to(cx, cy - r * 0.40)
        cr.line_to(cx, cy + r * 0.14)
        cr.stroke()
        cr.new_path()
        cr.arc(cx, cy + r * 0.38, 2.0, 0, 2 * math.pi)
        cr.fill()
    else:
        _draw_sync_arrows(cr, cx, cy, r * 0.50, (1.0, 1.0, 1.0), 2.3)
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

    cr.new_path()
    cr.move_to(12, 12)
    cr.line_to(w - 4, 6)
    cr.line_to(w - 18, h - 4)
    cr.line_to(2, h - 2)
    cr.close_path()
    cr.set_source_rgb(*(paper if not data["accent"] else red))
    cr.fill()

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

    cr.new_path()
    cr.move_to(14, h - 10)
    cr.line_to(72, 6)
    cr.line_to(118, 5)
    cr.line_to(60, h - 9)
    cr.close_path()
    cr.set_source_rgb(*red)
    cr.fill()

    _draw_phantom_star(cr, 62, h * 0.48, 24.0, 10.0)
    cr.set_source_rgb(*paper)
    cr.fill_preserve()
    cr.set_source_rgb(*ink)
    cr.set_line_width(2.5)
    cr.stroke()

    cr.select_font_face("Anton", 0, 1)
    cr.set_font_size(24.0)
    cr.set_source_rgb(*paper)
    cr.move_to(118, h * 0.46)
    cr.show_text(data["headline"])

    stamp = data["stamp"]
    cr.select_font_face("Sans", 0, 1)
    cr.set_font_size(11.0)
    ext = cr.text_extents(stamp)
    tx, ty = 118.0, h * 0.59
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

def _bind_software_search(
    win,
    container,
    Gtk,
    *,
    rc_status: dict[str, Any] | None = None,
    row_css: str | None = None,
    source_css: str | None = None,
    progress_cb=None,
) -> None:
    """Attach the real distro-agnostic software search + install UI (compact when idle)."""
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
    status.set_no_show_all(True)
    status.hide()
    container.pack_start(status, False, False, 2)

    results_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
    results_scroll = _scrolled_list(Gtk, results_box, min_height=0, max_height=180)
    results_scroll.set_no_show_all(True)
    results_scroll.hide()
    container.pack_start(results_scroll, False, False, 2)

    def on_installed(res, pkg_name: str) -> None:
        status.show()
        if isinstance(res, Exception):
            status.set_text(_("Installation failed: {}").format(_(str(res))))
        else:
            src = source_badge_label(res["backend"], rc_status)
            status.set_text(_("Installed {} ({})").format(pkg_name, src))

    def render_results(results) -> None:
        for child in results_box.get_children():
            results_box.remove(child)
        status.show()
        if isinstance(results, Exception):
            results_scroll.hide()
            status.set_text(_("Search failed: {}").format(_(str(results))))
            return
        status.set_text(
            _("{} result(s)").format(len(results)) if results else _("No matching packages found.")
        )
        if not results:
            results_scroll.hide()
            return
        for item in results[:25]:
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            if row_css:
                row.get_style_context().add_class(row_css)
            info = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
            head = f"{item.name}" + (f"  {item.version}" if item.version else "")
            lbl = Gtk.Label(xalign=0, label=head)
            lbl.set_ellipsize(3)
            info.pack_start(lbl, False, False, 0)
            if item.summary:
                desc = Gtk.Label(xalign=0, label=item.summary)
                desc.set_ellipsize(3)
                desc.get_style_context().add_class("ricespice-note")
                info.pack_start(desc, False, False, 0)
            row.pack_start(info, True, True, 0)
            right = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            right.set_valign(Gtk.Align.CENTER)
            src_lbl = Gtk.Label(label=source_badge_label(item.backend, rc_status))
            if source_css:
                src_lbl.get_style_context().add_class(source_css)
            right.pack_start(src_lbl, False, False, 0)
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
            right.pack_start(inst_btn, False, False, 0)
            row.pack_end(right, False, False, 0)
            results_box.pack_start(row, False, False, 0)
        results_scroll.set_no_show_all(False)
        results_scroll.set_min_content_height(min(180, len(results[:25]) * 44))
        results_scroll.show_all()

    def trigger_search(_w=None) -> None:
        term = entry.get_text().strip()
        status.show()
        status.set_text(_("Searching…"))
        win._background(lambda: _safe_run(lambda: ricecooker.search(term)), render_results)

    btn.connect("clicked", trigger_search)
    entry.connect("activate", trigger_search)


def _populate_history(
    container,
    Gtk,
    history: list[dict[str, Any]],
    *,
    rc_status: dict[str, Any] | None = None,
    row_css: str | None = None,
    scroll: bool = False,
    max_height: int = 120,
) -> None:
    if not history:
        lbl = Gtk.Label(xalign=0, label=_("No updates installed yet."))
        lbl.get_style_context().add_class("ricespice-note")
        container.pack_start(lbl, False, False, 0)
        return
    target = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3) if scroll else container
    for entry in history[:10]:
        lbl = Gtk.Label(xalign=0, label=_format_history_line(entry, rc_status))
        lbl.set_ellipsize(3)
        if row_css:
            lbl.get_style_context().add_class(row_css)
        target.pack_start(lbl, False, False, 0)
    if scroll:
        container.pack_start(
            _scrolled_list(Gtk, target, min_height=min(max_height, 72), max_height=max_height),
            False, False, 0,
        )


# ---------------------------------------------------------------------------
# Entry point: dispatch to the active rice's authentic renderer
# ---------------------------------------------------------------------------

def render_updates_page(win) -> None:
    """Populate ``win.content`` for the ``updates`` page using the active rice."""
    rc_status = ricecooker.status()
    reason = rc_status["reason"]
    if reason is not None:
        win._text(_("RiceCooker is unavailable: ") + _(reason), css="ricespice-note")
        firmware_section(win)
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
    try:
        from . import ten_settings
        accent_rgb = _hex_to_rgb(ten_settings.load_win10_prefs().get("accent"), (0.0, 0.47, 0.84))
    except Exception:  # noqa: BLE001
        accent_rgb = (0.0, 0.47, 0.84)
    icon_state = {"kind": "up_to_date"}

    hero = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=16)
    hero.get_style_context().add_class("win10-update-hero")
    icon = Gtk.DrawingArea()
    icon.set_size_request(48, 48)
    icon.set_valign(Gtk.Align.CENTER)
    icon.connect("draw", lambda w, cr: _draw_win10_sync_icon(w, cr, icon_state["kind"], accent_rgb))
    hero.pack_start(icon, False, False, 0)

    hero_text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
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
    win.content.pack_start(hero, False, False, 2)

    for item in rc_status["backends"]:
        if not item["usable"]:
            win._text(item["display"] + ": " + _(item["reason"]), css="ricespice-note")

    actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    win.content.pack_start(actions, False, False, 4)

    bar = Gtk.ProgressBar()
    bar.set_no_show_all(True)
    bar.hide()
    win.content.pack_start(bar, False, False, 4)

    listing = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
    listing_scroll = _scrolled_list(Gtk, listing, min_height=150, max_height=215, css="win10-update-list-wrap")
    listing_scroll.set_no_show_all(True)
    listing_scroll.hide()
    win.content.pack_start(listing_scroll, False, False, 6)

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

    def show_updates(updates, reboot_needed: bool = False, relogin_needed: bool = False) -> None:
        bar.hide()
        for box in (listing, actions):
            for child in box.get_children():
                box.remove(child)
        if isinstance(updates, Exception):
            icon_state["kind"] = "error"
            icon.queue_draw()
            headline.set_text(_("Check failed: {}").format(_(str(updates))))
            updates_list: list = []
        else:
            updates_list = list(updates)
            st = status_state(updates_list, reboot_needed=reboot_needed, relogin_needed=relogin_needed)
            icon_state["kind"] = st["kind"]
            icon.queue_draw()
            headline.set_text(_headline_for_state(st))
            sub.set_text(format_checked_time(ricecooker.load_state()["checked"]))
        if updates_list:
            for u in updates_list[:100]:
                row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
                row.get_style_context().add_class("win10-update-row")
                left = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
                top_line = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
                name_lbl = Gtk.Label(xalign=0, label=display_package_name(u, updates_list))
                name_lbl.get_style_context().add_class("win10-update-pkg-name")
                name_lbl.set_ellipsize(3)
                top_line.pack_start(name_lbl, False, False, 0)
                if u.version:
                    ver_lbl = Gtk.Label(xalign=0, label=u.version)
                    ver_lbl.get_style_context().add_class("win10-update-pkg-ver")
                    ver_lbl.set_ellipsize(3)
                    top_line.pack_start(ver_lbl, True, True, 0)
                left.pack_start(top_line, False, False, 0)
                if u.summary:
                    desc_lbl = Gtk.Label(xalign=0, label=u.summary)
                    desc_lbl.get_style_context().add_class("win10-update-pkg-sub")
                    desc_lbl.set_ellipsize(3)
                    left.pack_start(desc_lbl, False, False, 0)
                row.pack_start(left, True, True, 0)

                badges = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
                badges.set_valign(Gtk.Align.CENTER)
                if u.kind == "security":
                    tag = Gtk.Label(label=_("Security"))
                    tag.get_style_context().add_class("win10-update-badge-sec")
                    badges.pack_start(tag, False, False, 0)
                src = Gtk.Label(label=source_badge_label(u.backend, rc_status))
                src.get_style_context().add_class("win10-update-source")
                badges.pack_start(src, False, False, 0)
                row.pack_end(badges, False, False, 0)
                listing.pack_start(row, False, False, 0)
            if len(updates_list) > 100:
                listing.pack_start(Gtk.Label(xalign=0, label=_("…and {} more").format(
                    len(updates_list) - 100)), False, False, 2)
            listing_scroll.set_no_show_all(False)
            listing_scroll.show_all()
        else:
            listing_scroll.hide()

        check_btn = Gtk.Button(label=_("Check for updates"))
        if not updates_list:
            check_btn.get_style_context().add_class("suggested-action")
        check_btn.connect("clicked", lambda _b: (
            icon_state.__setitem__("kind", "checking"), icon.queue_draw(),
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
        actions.show_all()

    def on_done(result) -> None:
        if isinstance(result, Exception):
            bar.hide()
            icon_state["kind"] = "error"
            icon.queue_draw()
            headline.set_text(_("Installation failed: {}").format(_(str(result))))
            return
        win._background(
            lambda: _safe_run(lambda: ricecooker.check(refresh=False)),
            lambda ups: show_updates(ups, reboot_needed=bool(result.get("reboot")),
                                     relogin_needed=bool(result.get("relogin"))),
        )

    firmware_section(win)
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
    _bind_software_search(
        win, win.content, Gtk,
        rc_status=rc_status, row_css="win10-update-row",
        source_css="win10-update-source", progress_cb=progress,
    )

    win._text("Update history", css="ricespice-section")
    _populate_history(
        win.content, Gtk, ricecooker.load_history(),
        rc_status=rc_status, row_css="win10-update-row", scroll=True, max_height=120,
    )

    win._show_content()
    win._background(lambda: _safe_run(lambda: ricecooker.check(refresh=False)), show_updates)


# ---------------------------------------------------------------------------
# 2. Luna (Windows XP) — Automatic Updates Properties Sheet
# ---------------------------------------------------------------------------

def _render_luna(win, rc_status: dict[str, Any]) -> None:
    Gtk, GLib = win.Gtk, win.GLib
    state_disk = ricecooker.load_state()
    prefs = ricecooker.load_prefs()
    shield_state = {"color": "blue"}

    # Tab 1: Updates ("System updates")
    win._text("System updates", css="ricespice-section")
    banner = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
    banner.get_style_context().add_class("luna-update-banner")
    shield = Gtk.DrawingArea()
    shield.set_size_request(44, 48)
    shield.set_valign(Gtk.Align.CENTER)
    shield.connect("draw", lambda w, cr: _draw_xp_shield(w, cr, shield_state["color"]))
    banner.pack_start(shield, False, False, 0)

    banner_text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
    status = Gtk.Label(xalign=0, label=_("Checking for updates…"))
    status.set_line_wrap(True)
    status.get_style_context().add_class("luna-update-status-bold")
    banner_title = Gtk.Label(xalign=0, label=format_checked_time(state_disk["checked"]))
    banner_title.get_style_context().add_class("ricespice-note")
    banner_sub = Gtk.Label(xalign=0, label=_sources_line(rc_status))
    banner_sub.set_line_wrap(True)
    banner_sub.get_style_context().add_class("ricespice-note")
    banner_text.pack_start(status, False, False, 0)
    banner_text.pack_start(banner_title, False, False, 0)
    banner_text.pack_start(banner_sub, False, False, 0)
    banner.pack_start(banner_text, True, True, 0)
    win.content.pack_start(banner, False, False, 2)

    for item in rc_status["backends"]:
        if not item["usable"]:
            win._text(item["display"] + ": " + _(item["reason"]), css="ricespice-note")

    # Action buttons ALWAYS sit directly beneath the banner (above the fold!)
    actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    win.content.pack_start(actions, False, False, 4)

    bar = Gtk.ProgressBar()
    bar.set_no_show_all(True)
    bar.hide()
    win.content.pack_start(bar, False, False, 2)

    listing = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
    listing_scroll = _scrolled_list(Gtk, listing, min_height=150, max_height=215, css="luna-update-listbox")
    listing_scroll.set_no_show_all(True)
    listing_scroll.hide()
    win.content.pack_start(listing_scroll, False, False, 4)

    def progress(percent: int, phase: str) -> None:
        def update_ui():
            bar.show()
            if percent < 0:
                bar.pulse()
            else:
                bar.set_fraction(max(0.0, min(1.0, percent / 100.0)))
            status.set_text(
                (_("Working…") if percent < 0 else _("Working… {}%").format(percent))
                + (f"  {phase.strip()}" if phase.strip() else "")
            )
            return False
        GLib.idle_add(update_ui)

    def show_updates(updates) -> None:
        bar.hide()
        for box in (listing, actions):
            for child in box.get_children():
                box.remove(child)
        if isinstance(updates, Exception):
            shield_state["color"] = xp_shield_color("error")
            shield.queue_draw()
            status.set_text(_("Check failed: {}").format(_(str(updates))))
            updates_list: list = []
        else:
            updates_list = list(updates)
            st = status_state(updates_list)
            shield_state["color"] = xp_shield_color(st["kind"])
            shield.queue_draw()
            if updates_list:
                from . import ui_catalog as _uc
                if _uc.language() == "de":
                    status.set_text(_("{} Update(s) bereit zur Installation").format(len(updates_list)))
                else:
                    status.set_text(_headline_for_state(st))
            else:
                status.set_text(_headline_for_state(st))
            banner_title.set_text(format_checked_time(ricecooker.load_state()["checked"]))
        if updates_list:
            for idx, update in enumerate(updates_list[:100]):
                row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
                row.get_style_context().add_class("luna-update-row")
                if idx % 2 == 1:
                    row.get_style_context().add_class("luna-update-row-alt")
                left = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
                name_lbl = Gtk.Label(xalign=0, label=display_package_name(update, updates_list))
                name_lbl.get_style_context().add_class("luna-update-pkg-name")
                name_lbl.set_ellipsize(3)
                left.pack_start(name_lbl, False, False, 0)
                if update.version:
                    ver_lbl = Gtk.Label(xalign=0, label=update.version)
                    ver_lbl.get_style_context().add_class("luna-update-pkg-ver")
                    ver_lbl.set_ellipsize(3)
                    left.pack_start(ver_lbl, True, True, 0)
                row.pack_start(left, True, True, 0)
                badges = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
                badges.set_valign(Gtk.Align.CENTER)
                if update.kind == "security":
                    sec = Gtk.Label(label=_("Security"))
                    sec.get_style_context().add_class("luna-update-sec")
                    badges.pack_start(sec, False, False, 0)
                src = Gtk.Label(label=source_badge_label(update.backend, rc_status))
                src.get_style_context().add_class("luna-update-source")
                badges.pack_start(src, False, False, 0)
                row.pack_end(badges, False, False, 0)
                listing.pack_start(row, False, False, 0)
            if len(updates_list) > 100:
                listing.pack_start(Gtk.Label(xalign=0, label=_("…and {} more").format(
                    len(updates_list) - 100)), False, False, 2)
            listing_scroll.set_no_show_all(False)
            listing_scroll.show_all()
        else:
            listing_scroll.hide()

        check_btn = Gtk.Button(label=_("Check for updates"))
        check_btn.connect("clicked", lambda _b: (
            shield_state.__setitem__("color", "blue"), shield.queue_draw(),
            bar.show(), bar.pulse(),
            status.set_text(_("Checking for updates…")),
            win._background(lambda: _safe_run(lambda: ricecooker.check(progress=progress)), show_updates),
        ))
        actions.pack_start(check_btn, False, False, 0)
        if updates_list:
            ids = [u.package_id for u in updates_list]
            inst_btn = Gtk.Button(label=_("Install all updates"))
            inst_btn.get_style_context().add_class("suggested-action")
            inst_btn.connect("clicked", lambda _b: (
                bar.show(), bar.pulse(),
                win._background(lambda: _safe_run(lambda: ricecooker.install(ids, progress=progress)), installed),
            ))
            actions.pack_start(inst_btn, False, False, 0)
        actions.show_all()

    def installed(result) -> None:
        if isinstance(result, Exception):
            bar.hide()
            shield_state["color"] = xp_shield_color("error")
            shield.queue_draw()
            status.set_text(_("Installation failed: {}").format(_(str(result))))
            return
        message = _("{} updates installed.").format(result["installed"])
        if result["reboot"]:
            message += " " + _("Restart the computer to finish.")
        elif result.get("relogin"):
            message += " " + _("Sign out and back in to use the new RiceBowl") + "."
        win._background(lambda: _safe_run(lambda: ricecooker.check(refresh=False)),
                        lambda ups: (show_updates(ups), status.set_text(message)))

    firmware_section(win)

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
    _bind_software_search(
        win, win.content, Gtk,
        rc_status=rc_status, row_css="luna-update-row",
        source_css="luna-update-source", progress_cb=progress,
    )
    win._text("Update history", css="ricespice-section")
    _populate_history(
        win.content, Gtk, ricecooker.load_history(),
        rc_status=rc_status, row_css="luna-update-row", scroll=True, max_height=120,
    )

    win._show_content()
    win._background(lambda: _safe_run(lambda: ricecooker.check(refresh=False)), show_updates)


# ---------------------------------------------------------------------------
# 3. Meridian (macOS) — Software Update
# ---------------------------------------------------------------------------

def _render_meridian(win, rc_status: dict[str, Any]) -> None:
    Gtk, GLib = win.Gtk, win.GLib
    state_disk = ricecooker.load_state()
    prefs = ricecooker.load_prefs()
    try:
        from . import meridian_settings
        accent_rgb = _hex_to_rgb(meridian_settings.load_appearance_accent(), (0.17, 0.43, 0.95))
    except Exception:  # noqa: BLE001
        accent_rgb = (0.17, 0.43, 0.95)
    emblem_state = {"kind": "up_to_date"}

    # Hero card
    hero_card = win._meridian_card()
    hero_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
    hero_row.get_style_context().add_class("meridian-update-hero")
    emblem = Gtk.DrawingArea()
    emblem.set_size_request(44, 44)
    emblem.set_valign(Gtk.Align.CENTER)
    emblem.connect("draw", lambda w, cr: _draw_meridian_status_emblem(w, cr, emblem_state["kind"], accent_rgb))
    hero_row.pack_start(emblem, False, False, 0)

    mid = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
    mid.set_valign(Gtk.Align.CENTER)
    headline = Gtk.Label(xalign=0, label=_("Your computer is up to date"))
    headline.get_style_context().add_class("meridian-pane-title")
    sub = Gtk.Label(xalign=0, label=_sources_line(rc_status))
    sub.get_style_context().add_class("meridian-pane-desc")
    checked_lbl = Gtk.Label(xalign=0, label=format_checked_time(state_disk["checked"]))
    checked_lbl.get_style_context().add_class("ricespice-note")
    mid.pack_start(headline, False, False, 0)
    mid.pack_start(sub, False, False, 0)
    mid.pack_start(checked_lbl, False, False, 0)
    hero_row.pack_start(mid, True, True, 0)

    action_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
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
    updates_card.set_no_show_all(True)
    updates_card.hide()
    listing = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
    listing_scroll = _scrolled_list(Gtk, listing, min_height=0, max_height=215, css="meridian-update-scroll")
    updates_card.pack_start(listing_scroll, False, False, 0)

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

    def show_updates(updates, reboot_needed: bool = False, relogin_needed: bool = False) -> None:
        bar.hide()
        for box in (listing, action_box):
            for child in box.get_children():
                box.remove(child)
        if isinstance(updates, Exception):
            emblem_state["kind"] = "error"
            emblem.queue_draw()
            headline.set_text(_("Check failed: {}").format(_(str(updates))))
            updates_list: list = []
        else:
            updates_list = list(updates)
            st = status_state(updates_list, reboot_needed=reboot_needed, relogin_needed=relogin_needed)
            emblem_state["kind"] = st["kind"]
            emblem.queue_draw()
            headline.set_text(_headline_for_state(st))
            checked_lbl.set_text(format_checked_time(ricecooker.load_state()["checked"]))
        # show_all() does nothing on a widget that is still marked no_show_all.
        updates_card.set_no_show_all(False)
        updates_card.show_all()
        if not updates_list:
            if not isinstance(updates, Exception):
                none_lbl = Gtk.Label(xalign=0, label=_("Your software is up to date"))
                none_lbl.get_style_context().add_class("ricespice-note")
                listing.pack_start(none_lbl, False, False, 4)
            listing_scroll.set_min_content_height(32)
        else:
            listing_scroll.set_min_content_height(min(215, max(120, len(updates_list) * 34)))
            for u in updates_list[:100]:
                row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
                row.get_style_context().add_class("meridian-update-item")
                left = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
                name = Gtk.Label(xalign=0, label=display_package_name(u, updates_list))
                name.get_style_context().add_class("meridian-row-label")
                name.set_ellipsize(3)
                left.pack_start(name, False, False, 0)
                if u.version:
                    ver = Gtk.Label(xalign=0, label=u.version)
                    ver.get_style_context().add_class("meridian-update-ver")
                    ver.set_ellipsize(3)
                    left.pack_start(ver, True, True, 0)
                row.pack_start(left, True, True, 0)
                pills = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
                pills.set_valign(Gtk.Align.CENTER)
                if u.kind == "security":
                    pill = Gtk.Label(label=_("Security"))
                    pill.get_style_context().add_class("meridian-update-pill")
                    pills.pack_start(pill, False, False, 0)
                src = Gtk.Label(label=source_badge_label(u.backend, rc_status))
                src.get_style_context().add_class("meridian-source-pill")
                pills.pack_start(src, False, False, 0)
                row.pack_end(pills, False, False, 0)
                listing.pack_start(row, False, False, 0)
            if len(updates_list) > 100:
                listing.pack_start(Gtk.Label(xalign=0, label=_("…and {} more").format(
                    len(updates_list) - 100)), False, False, 4)

        chk_btn = Gtk.Button(label=_("Check for updates"))
        chk_btn.connect("clicked", lambda _b: (
            emblem_state.__setitem__("kind", "checking"), emblem.queue_draw(),
            bar.show(), bar.pulse(),
            headline.set_text(_("Checking for updates…")),
            win._background(lambda: _safe_run(lambda: ricecooker.check(progress=progress)), show_updates),
        ))
        action_box.pack_start(chk_btn, False, False, 0)
        if updates_list:
            ids = [u.package_id for u in updates_list]
            upd_btn = Gtk.Button(label=_("Update Now"))
            upd_btn.get_style_context().add_class("suggested-action")
            upd_btn.connect("clicked", lambda _b: (
                bar.show(), bar.pulse(),
                win._background(lambda: _safe_run(lambda: ricecooker.install(ids, progress=progress)), on_done),
            ))
            action_box.pack_start(upd_btn, False, False, 0)
        listing.show_all()
        action_box.show_all()

    def on_done(result) -> None:
        if isinstance(result, Exception):
            bar.hide()
            emblem_state["kind"] = "error"
            emblem.queue_draw()
            headline.set_text(_("Installation failed: {}").format(_(str(result))))
            return
        win._background(
            lambda: _safe_run(lambda: ricecooker.check(refresh=False)),
            lambda ups: show_updates(ups, reboot_needed=bool(result.get("reboot")),
                                     relogin_needed=bool(result.get("relogin"))),
        )

    firmware_section(win)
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
    _bind_software_search(
        win, sw_card, Gtk,
        rc_status=rc_status, row_css="meridian-update-item",
        source_css="meridian-source-pill", progress_cb=progress,
    )

    hist_card = win._meridian_card("Update history")
    _populate_history(
        hist_card, Gtk, ricecooker.load_history(),
        rc_status=rc_status, row_css="meridian-update-item", scroll=True, max_height=120,
    )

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
    sources_sum = _clean_sources_summary(rc_status) or "SYSTEM"
    banner_data = phantom_banner_texts(status_state(), distro_name, sources_sum)

    banner = Gtk.DrawingArea()
    banner.set_size_request(-1, 102)
    banner.get_style_context().add_class("phantom-banner")
    banner.get_style_context().add_class("phantom-done")
    banner.connect("draw", lambda w, cr: _draw_phantom_banner(w, cr, banner_data))
    win.content.pack_start(banner, False, False, 2)

    # Full-width action strip directly under the hero banner (ALWAYS above the fold!)
    action_strip = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
    action_strip.get_style_context().add_class("phantom-banner")
    action_strip.get_style_context().add_class("phantom-done")
    action_strip.get_style_context().add_class("phantom-update-actions")

    status_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
    status_col.set_valign(Gtk.Align.CENTER)
    status = Gtk.Label(xalign=0, label=_("Checking for updates…"))
    status.get_style_context().add_class("phantom-update-status")
    checked_lbl = Gtk.Label(xalign=0, label=format_checked_time(state_disk["checked"]))
    checked_lbl.get_style_context().add_class("ricespice-note")
    status_col.pack_start(status, False, False, 0)
    status_col.pack_start(checked_lbl, False, False, 0)
    action_strip.pack_start(status_col, True, True, 0)

    actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    actions.set_valign(Gtk.Align.CENTER)
    action_strip.pack_end(actions, False, False, 0)
    win.content.pack_start(action_strip, False, False, 4)

    bar = Gtk.ProgressBar()
    bar.get_style_context().add_class("phantom-banner")
    bar.get_style_context().add_class("phantom-done")
    bar.get_style_context().add_class("phantom-update-bar")
    bar.set_no_show_all(True)
    bar.hide()
    win.content.pack_start(bar, False, False, 2)

    win._text("Pending patches", css="ricespice-section")
    listing = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
    listing_scroll = _scrolled_list(Gtk, listing, min_height=185, max_height=240, css="phantom-update-scroll")
    win.content.pack_start(listing_scroll, False, False, 2)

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
            status.set_text(
                (_("Working…") if percent < 0 else _("Working… {}%").format(percent))
                + (f"  {phase.strip()}" if phase.strip() else "")
            )
            return False
        GLib.idle_add(update_ui)

    def show_updates(updates, reboot_needed: bool = False, relogin_needed: bool = False) -> None:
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
            st = status_state(updates_list, reboot_needed=reboot_needed, relogin_needed=relogin_needed)
            set_banner(st)
            status.set_text(_headline_for_state(st))
            checked_lbl.set_text(format_checked_time(ricecooker.load_state()["checked"]))
        if not updates_list:
            none_lbl = Gtk.Label(xalign=0, label=_("Your software is up to date"))
            none_lbl.get_style_context().add_class("ricespice-note")
            listing.pack_start(none_lbl, False, False, 4)
        for u in updates_list[:100]:
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            row.get_style_context().add_class("phantom-update-pkg")
            left = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            name_lbl = Gtk.Label(xalign=0, label=display_package_name(u, updates_list).upper())
            name_lbl.get_style_context().add_class("phantom-update-name")
            name_lbl.set_ellipsize(3)
            left.pack_start(name_lbl, False, False, 0)
            if u.version:
                ver_lbl = Gtk.Label(xalign=0, label=u.version)
                ver_lbl.get_style_context().add_class("phantom-update-ver")
                ver_lbl.set_ellipsize(3)
                left.pack_start(ver_lbl, True, True, 0)
            row.pack_start(left, True, True, 0)

            badges = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            badges.set_valign(Gtk.Align.CENTER)
            if u.kind == "security":
                tag = Gtk.Label(label="★ " + _("Security").upper())
                tag.get_style_context().add_class("phantom-update-sec")
                badges.pack_start(tag, False, False, 0)
            src = Gtk.Label(label=source_badge_label(u.backend, rc_status).upper())
            src.get_style_context().add_class("phantom-update-source")
            badges.pack_start(src, False, False, 0)
            row.pack_end(badges, False, False, 0)
            listing.pack_start(row, False, False, 0)
        if len(updates_list) > 100:
            listing.pack_start(Gtk.Label(xalign=0, label=_("…and {} more").format(
                len(updates_list) - 100)), False, False, 0)

        chk_btn = Gtk.Button(label=_("Check for updates").upper())
        chk_btn.connect("clicked", lambda _b: (
            set_banner(status_state(checking=True)),
            bar.show(), bar.pulse(),
            status.set_text(_("Checking for updates…")),
            win._background(lambda: _safe_run(lambda: ricecooker.check(progress=progress)), show_updates),
        ))
        actions.pack_start(chk_btn, False, False, 0)
        if updates_list:
            ids = [u.package_id for u in updates_list]
            inst_btn = Gtk.Button(label=_("Install all updates").upper())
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
            lambda ups: show_updates(ups, reboot_needed=bool(result.get("reboot")),
                                     relogin_needed=bool(result.get("relogin"))),
        )

    win._text("Install software", css="ricespice-section")
    _bind_software_search(
        win, win.content, Gtk,
        rc_status=rc_status, row_css="phantom-update-pkg",
        source_css="phantom-update-source", progress_cb=progress,
    )

    firmware_section(win)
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
    _populate_history(
        win.content, Gtk, ricecooker.load_history(),
        rc_status=rc_status, row_css="phantom-update-pkg", scroll=True, max_height=110,
    )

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
    actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    win.content.pack_start(actions, False, False, 4)
    listing = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
    win.content.pack_start(_scrolled_list(Gtk, listing, min_height=120, max_height=220), False, False, 4)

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
            status.set_text(_headline_for_state(status_state(updates_list)))
        for u in updates_list[:100]:
            tag = _("Security") + " · " if u.kind == "security" else ""
            src = source_badge_label(u.backend, rc_status)
            row = Gtk.Label(xalign=0, label=f"{tag}{display_package_name(u, updates_list)} {u.version} [{src}]")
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
    _bind_software_search(win, win.content, Gtk, rc_status=rc_status, progress_cb=progress)
    firmware_section(win)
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
    _populate_history(win.content, Gtk, ricecooker.load_history(), rc_status=rc_status, scroll=True)
    win._show_content()
    win._background(lambda: _safe_run(lambda: ricecooker.check(refresh=False)), show_updates)
