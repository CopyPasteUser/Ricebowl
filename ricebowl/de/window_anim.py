"""Shared VSync window fade-in and fade-out helpers for RiceBowl GTK3 apps.

Upstream ``labwc 0.7.4`` does not provide compositor shaders for third-party
window open/close animations. RiceBowl's own GTK3 windows can still fade in on
map and fade out on close using GTK3 opacity driven by the Wayland frame clock
(VSync). Everything is skipped automatically when ``reduce_motion`` is enabled,
in headless/offscreen pytest runs, or when a window has no opacity support.
"""

from __future__ import annotations

import os
import time
from collections.abc import Mapping
from typing import Any

FADE_IN_MS = 175
FADE_OUT_MS = 125

_TRUTHY = frozenset({"1", "true", "yes", "on"})


def _is_truthy(value: str | None) -> bool:
    return isinstance(value, str) and value.strip().lower() in _TRUTHY


def ease_out_quint(t: float) -> float:
    """Fast start, silky settle curve matching RicePlate's ``ease_out_quint``."""
    x = 0.0 if t <= 0.0 else (1.0 if t >= 1.0 else t)
    return 1.0 - (1.0 - x) ** 5


def ease_out_cubic(t: float) -> float:
    """Gentle exit curve matching RicePlate's ``ease_out_cubic``."""
    x = 0.0 if t <= 0.0 else (1.0 if t >= 1.0 else t)
    return 1.0 - (1.0 - x) ** 3


def animations_enabled(env: Mapping[str, str] | None = None) -> bool:
    """Return True when RiceBowl GTK3 window fades should run."""
    source = os.environ if env is None else env
    if _is_truthy(source.get("RICEBOWL_NO_WINDOW_ANIM")) or _is_truthy(
        source.get("RICEBOWL_REDUCE_MOTION")
    ):
        return False
    if source.get("PYTEST_CURRENT_TEST") and not _is_truthy(
        source.get("RICEBOWL_FORCE_WINDOW_ANIM")
    ):
        return False
    if source.get("GDK_BACKEND", "").strip().lower() == "broadway":
        return False
    try:
        from . import meridian_settings

        if meridian_settings.load_appearance_flag("reduce_motion", source):
            return False
    except Exception:  # noqa: BLE001 - never block opening a window
        pass
    return True


def _import_glib() -> Any | None:
    try:
        from gi.repository import GLib  # type: ignore[import-not-found]

        return GLib
    except Exception:  # noqa: BLE001 - optional in pure unit tests
        return None


def _is_gtk_dialog(window: Any) -> bool:
    try:
        import gi  # type: ignore[import-not-found]

        gi.require_version("Gtk", "3.0")
        from gi.repository import Gtk  # type: ignore[import-not-found]

        return isinstance(window, Gtk.Dialog)
    except Exception:  # noqa: BLE001 - optional in pure unit tests
        return False


def attach(
    window: Any,
    *,
    fade_in_ms: int = FADE_IN_MS,
    fade_out_ms: int = FADE_OUT_MS,
    env: Mapping[str, str] | None = None,
    fade_out: bool = True,
) -> bool:
    """Attach VSync fade-in on map and optional fade-out on delete-event.

    Idempotent: calling ``attach`` more than once on the same window is a no-op.
    Returns ``True`` if hooks were installed, ``False`` if skipped.
    """
    if getattr(window, "_rice_window_anim_attached", False):
        return False
    if not (hasattr(window, "set_opacity") and hasattr(window, "connect")):
        return False
    if not animations_enabled(env):
        return False

    window._rice_window_anim_attached = True
    state: dict[str, Any] = {
        "closing": False,
        "destroyed": False,
        "fade_in_tick": 0,
        "fade_out_tick": 0,
        "fallback_timer": 0,
        "faded_in": False,
    }
    glib = _import_glib()

    def _clear_timer() -> None:
        tid = state["fallback_timer"]
        state["fallback_timer"] = 0
        if tid and glib is not None:
            try:
                glib.source_remove(tid)
            except Exception:  # noqa: BLE001
                pass

    def _clear_tick(key: str) -> None:
        tid = state[key]
        state[key] = 0
        if tid and hasattr(window, "remove_tick_callback"):
            try:
                window.remove_tick_callback(tid)
            except Exception:  # noqa: BLE001
                pass

    def _safe_set_opacity(value: float) -> None:
        if state["destroyed"]:
            return
        try:
            window.set_opacity(max(0.0, min(1.0, float(value))))
        except Exception:  # noqa: BLE001
            pass

    def _on_destroy(_w: Any) -> None:
        state["destroyed"] = True
        _clear_timer()
        _clear_tick("fade_in_tick")
        _clear_tick("fade_out_tick")

    def _start_fade_in(_w: Any = None) -> None:
        if state["destroyed"] or state["closing"] or state["faded_in"]:
            return
        state["faded_in"] = True
        if fade_in_ms <= 0:
            _safe_set_opacity(1.0)
            return
        _safe_set_opacity(0.0)
        start_wall = time.monotonic()
        start_us: int | None = None
        dur_us = float(fade_in_ms) * 1000.0
        dur_s = float(fade_in_ms) / 1000.0

        def _finish_in() -> bool:
            state["fallback_timer"] = 0
            if not state["closing"] and not state["destroyed"]:
                _clear_tick("fade_in_tick")
                _safe_set_opacity(1.0)
            return False

        if not hasattr(window, "add_tick_callback"):
            _safe_set_opacity(1.0)
            return

        def _tick(_widget: Any, frame_clock: Any) -> bool:
            nonlocal start_us
            if state["destroyed"] or state["closing"]:
                state["fade_in_tick"] = 0
                return False
            try:
                ft = int(frame_clock.get_frame_time()) if frame_clock is not None else 0
            except Exception:  # noqa: BLE001
                ft = 0
            if ft > 0:
                if start_us is None:
                    start_us = ft
                p = (ft - start_us) / dur_us
            else:
                p = (time.monotonic() - start_wall) / dur_s
            if p >= 1.0:
                state["fade_in_tick"] = 0
                _clear_timer()
                _safe_set_opacity(1.0)
                return False
            _safe_set_opacity(ease_out_quint(p))
            return True

        try:
            state["fade_in_tick"] = int(window.add_tick_callback(_tick))
        except Exception:  # noqa: BLE001
            _safe_set_opacity(1.0)
            return
        # Safety net: never leave a window invisible if the compositor stalls frame callbacks.
        if glib is not None and hasattr(glib, "timeout_add"):
            try:
                state["fallback_timer"] = int(glib.timeout_add(fade_in_ms + 80, _finish_in))
            except Exception:  # noqa: BLE001
                pass

    def _on_delete(_w: Any, _event: Any = None) -> bool:
        if state["destroyed"] or state["closing"]:
            return False
        if fade_out_ms <= 0 or not animations_enabled(env):
            return False
        state["closing"] = True
        _clear_timer()
        _clear_tick("fade_in_tick")

        def _finish_out() -> bool:
            state["fallback_timer"] = 0
            _clear_tick("fade_out_tick")
            if not state["destroyed"]:
                state["destroyed"] = True
                try:
                    window.destroy()
                except Exception:  # noqa: BLE001
                    pass
            return False

        if not hasattr(window, "add_tick_callback"):
            return False

        try:
            start_opacity = float(window.get_opacity()) if hasattr(window, "get_opacity") else 1.0
        except Exception:  # noqa: BLE001
            start_opacity = 1.0
        start_opacity = max(0.05, min(1.0, start_opacity))
        start_wall = time.monotonic()
        start_us: int | None = None
        dur_us = float(fade_out_ms) * 1000.0
        dur_s = float(fade_out_ms) / 1000.0

        def _tick(_widget: Any, frame_clock: Any) -> bool:
            nonlocal start_us
            if state["destroyed"]:
                state["fade_out_tick"] = 0
                return False
            try:
                ft = int(frame_clock.get_frame_time()) if frame_clock is not None else 0
            except Exception:  # noqa: BLE001
                ft = 0
            if ft > 0:
                if start_us is None:
                    start_us = ft
                p = (ft - start_us) / dur_us
            else:
                p = (time.monotonic() - start_wall) / dur_s
            if p >= 1.0:
                state["fade_out_tick"] = 0
                _clear_timer()
                _safe_set_opacity(0.0)
                _finish_out()
                return False
            _safe_set_opacity(start_opacity * (1.0 - ease_out_cubic(p)))
            return True

        try:
            state["fade_out_tick"] = int(window.add_tick_callback(_tick))
        except Exception:  # noqa: BLE001
            state["closing"] = False
            return False
        if glib is not None and hasattr(glib, "timeout_add"):
            try:
                state["fallback_timer"] = int(glib.timeout_add(fade_out_ms + 80, _finish_out))
            except Exception:  # noqa: BLE001
                pass
        return True

    window.connect("destroy", _on_destroy)
    window.connect("map", _start_fade_in)
    if fade_out and hasattr(window, "connect_after") and not _is_gtk_dialog(window):
        window.connect_after("delete-event", _on_delete)
    return True
