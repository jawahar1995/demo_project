"""Test Playwright device emulation presets."""
import pytest

# Chunk C2 — pytest tier split. All tests in this module are pure-Python
# (no Mongo, no HTTP, no live LLM) → safe for the fast unit lane.
pytestmark = pytest.mark.unit
from runner.device_presets import (
    list_devices, apply_device_overrides, DEVICE_PRESETS,
)


def test_list_devices_returns_sorted_names():
    devices = list_devices()
    assert "Desktop Chrome" in devices
    assert "iPhone 14" in devices
    assert "Pixel 7" in devices
    assert devices == sorted(devices)


def test_desktop_chrome_preset():
    preset = DEVICE_PRESETS["Desktop Chrome"]
    assert preset["viewport"] == {"width": 1280, "height": 720}
    assert preset["is_mobile"] is False
    assert preset["has_touch"] is False


def test_iphone_14_preset():
    preset = DEVICE_PRESETS["iPhone 14"]
    assert preset["viewport"] == {"width": 390, "height": 844}
    assert preset["is_mobile"] is True
    assert preset["has_touch"] is True
    assert preset["device_scale_factor"] == 3


def test_apply_device_overrides_mutates_kwargs():
    kwargs = {"viewport": {"width": 1920, "height": 1080}}
    result = apply_device_overrides(kwargs, "iPhone 14")
    assert result is kwargs  # mutates in place
    assert kwargs["viewport"] == {"width": 390, "height": 844}
    assert kwargs["is_mobile"] is True
    assert kwargs["has_touch"] is True
    assert kwargs["device_scale_factor"] == 3


def test_apply_device_unknown_name_noop():
    kwargs = {"viewport": {"width": 1920, "height": 1080}}
    apply_device_overrides(kwargs, "NonexistentDevice")
    assert kwargs["viewport"] == {"width": 1920, "height": 1080}


def test_apply_device_none_name_noop():
    kwargs = {"viewport": {"width": 1280, "height": 800}}
    apply_device_overrides(kwargs, None)
    assert kwargs["viewport"] == {"width": 1280, "height": 800}
