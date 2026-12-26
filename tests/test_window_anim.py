"""Unit tests for shared GTK3 VSync window fade-in/out helpers."""
from __future__ import annotations

from ricebowl.de import window_anim


class _FakeClock:
    def __init__(self, frame_time_us: int = 0) -> None:
        self.frame_time_us = frame_time_us

    def get_frame_time(self) -> int:
        return self.frame_time_us


class _FakeWindow:
    def __init__(self) -> None:
        self.opacity = 1.0
        self.signals: dict[str, list] = {}
        self.after_signals: dict[str, list] = {}
        self.ticks: dict[int, object] = {}
        self._next_tick = 1
        self.destroyed = False

    def set_opacity(self, value: float) -> None:
        self.opacity = value

    def get_opacity(self) -> float:
        return self.opacity

    def connect(self, name: str, callback) -> int:
        self.signals.setdefault(name, []).append(callback)
        return len(self.signals[name])

    def connect_after(self, name: str, callback) -> int:
        self.after_signals.setdefault(name, []).append(callback)
        return len(self.after_signals[name])

    def add_tick_callback(self, callback) -> int:
        tid = self._next_tick
        self._next_tick += 1
        self.ticks[tid] = callback
        return tid

    def remove_tick_callback(self, tid: int) -> None:
        self.ticks.pop(tid, None)

    def destroy(self) -> None:
        self.destroyed = True
        for cb in list(self.signals.get("destroy", [])):
            cb(self)


def test_easing_bounds_and_monotonicity():
    assert window_anim.ease_out_quint(-0.5) == 0.0
    assert window_anim.ease_out_quint(0.0) == 0.0
    assert window_anim.ease_out_quint(1.0) == 1.0
    assert window_anim.ease_out_quint(2.0) == 1.0
    assert window_anim.ease_out_quint(0.5) > 0.9

    assert window_anim.ease_out_cubic(0.0) == 0.0
    assert window_anim.ease_out_cubic(1.0) == 1.0
    assert 0.8 < window_anim.ease_out_cubic(0.5) < 0.95


def test_animations_enabled_respects_env_and_reduce_motion(tmp_path):
    base = {"HOME": str(tmp_path), "XDG_CONFIG_HOME": str(tmp_path / ".config")}
    # Under pytest without RICEBOWL_FORCE_WINDOW_ANIM it defaults off.
    assert window_anim.animations_enabled(base) is True
    assert window_anim.animations_enabled({**base, "PYTEST_CURRENT_TEST": "t"}) is False
    assert window_anim.animations_enabled(
        {**base, "PYTEST_CURRENT_TEST": "t", "RICEBOWL_FORCE_WINDOW_ANIM": "1"}
    ) is True
    assert window_anim.animations_enabled({**base, "RICEBOWL_NO_WINDOW_ANIM": "1"}) is False
    assert window_anim.animations_enabled({**base, "RICEBOWL_REDUCE_MOTION": "1"}) is False
    assert window_anim.animations_enabled({**base, "GDK_BACKEND": "broadway"}) is False

    from ricebowl.de import meridian_settings

    meridian_settings.save_appearance_flag("reduce_motion", True, env=base)
    assert window_anim.animations_enabled(base) is False


def test_attach_fade_in_and_fade_out_lifecycle(tmp_path):
    env = {
        "HOME": str(tmp_path),
        "XDG_CONFIG_HOME": str(tmp_path / ".config"),
        "RICEBOWL_FORCE_WINDOW_ANIM": "1",
    }
    win = _FakeWindow()
    assert window_anim.attach(win, fade_in_ms=100, fade_out_ms=100, env=env) is True
    # Idempotent
    assert window_anim.attach(win, fade_in_ms=100, fade_out_ms=100, env=env) is False

    # Map starts at 0.0 and ticks to 1.0
    win.signals["map"][0](win)
    assert win.opacity == 0.0
    tick_id, tick_cb = next(iter(win.ticks.items()))
    assert tick_cb(win, _FakeClock(1_000_000)) is True
    assert tick_cb(win, _FakeClock(1_050_000)) is True
    assert 0.9 < win.opacity < 1.0
    assert tick_cb(win, _FakeClock(1_110_000)) is False
    assert win.opacity == 1.0
    win.ticks.pop(tick_id, None)

    # Delete-event defers destroy, fades out, then destroys
    defer = win.after_signals["delete-event"][0](win, None)
    assert defer is True
    assert win.destroyed is False
    out_cb = next(iter(win.ticks.values()))
    assert out_cb(win, _FakeClock(2_000_000)) is True
    assert out_cb(win, _FakeClock(2_050_000)) is True
    assert 0.0 < win.opacity < 0.25
    assert out_cb(win, _FakeClock(2_120_000)) is False
    assert win.destroyed is True
