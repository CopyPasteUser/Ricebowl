"""Tests for smart GPU / Nvidia / Low-RAM renderer preferences."""
from __future__ import annotations

from ricebowl.de import renderer_prefs


def test_detect_nvidia_checks_sys_and_dev(tmp_path):
    sys_root = tmp_path / "sys"
    dev_root = tmp_path / "dev"
    assert renderer_prefs.detect_nvidia(sys_root, dev_root) is False

    (sys_root / "module" / "nvidia").mkdir(parents=True)
    assert renderer_prefs.detect_nvidia(sys_root, dev_root) is True


def test_resolve_env_honors_explicit_override():
    env = {"RICEBOWL_LABWC_RENDERER": "pixman"}
    resolved = renderer_prefs.resolve_env(env, prefs={"mode": "auto"}, nvidia=True)
    assert resolved["WLR_RENDERER"] == "pixman"


def test_resolve_env_low_ram_forces_pixman():
    resolved = renderer_prefs.resolve_env({}, prefs={"mode": "low-ram"}, nvidia=False)
    assert resolved["WLR_RENDERER"] == "pixman"


def test_resolve_env_auto_on_intel_uses_hardware_default():
    resolved = renderer_prefs.resolve_env({"WLR_RENDERER": "pixman"}, prefs={"mode": "auto"}, nvidia=False)
    assert "WLR_RENDERER" not in resolved


def test_resolve_env_auto_on_nvidia_sets_gles2_and_cursor_workaround():
    resolved = renderer_prefs.resolve_env({}, prefs={"mode": "auto"}, nvidia=True, labwc_version=(0, 7))
    assert resolved["WLR_RENDERER"] == "gles2"
    assert resolved["GBM_BACKEND"] == "nvidia-drm"
    assert resolved["__GLX_VENDOR_LIBRARY_NAME"] == "nvidia"
    assert resolved["WLR_NO_HARDWARE_CURSORS"] == "1"
