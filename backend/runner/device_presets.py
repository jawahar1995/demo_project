"""Playwright device emulation presets for mobile testing.

Provides `apply_device_overrides(ctx_kwargs, device_name)` which mutates
the context kwargs dict with viewport, device scale factor, mobile flags
for common devices. Lightweight — no import of playwright required at
load time.
"""
from __future__ import annotations

DEVICE_PRESETS = {
    "Desktop Chrome": {
        "viewport": {"width": 1280, "height": 720},
        "is_mobile": False,
        "has_touch": False,
        "device_scale_factor": 1,
    },
    "iPhone 14": {
        "viewport": {"width": 390, "height": 844},
        "is_mobile": True,
        "has_touch": True,
        "device_scale_factor": 3,
    },
    "iPhone 14 Pro Max": {
        "viewport": {"width": 430, "height": 932},
        "is_mobile": True,
        "has_touch": True,
        "device_scale_factor": 3,
    },
    "Pixel 7": {
        "viewport": {"width": 412, "height": 915},
        "is_mobile": True,
        "has_touch": True,
        "device_scale_factor": 2.625,
    },
    "Pixel 5": {
        "viewport": {"width": 393, "height": 851},
        "is_mobile": True,
        "has_touch": True,
        "device_scale_factor": 2.75,
    },
    "iPad Pro": {
        "viewport": {"width": 1024, "height": 1366},
        "is_mobile": True,
        "has_touch": True,
        "device_scale_factor": 2,
    },
}


def list_devices() -> list[str]:
    return sorted(DEVICE_PRESETS.keys())


def apply_device_overrides(ctx_kwargs: dict, device_name: str | None) -> dict:
    """Apply viewport, device_scale_factor, is_mobile, has_touch from
    the device preset. Returns ctx_kwargs (mutated in place)."""
    if not device_name:
        return ctx_kwargs
    preset = DEVICE_PRESETS.get(device_name)
    if not preset:
        return ctx_kwargs
    ctx_kwargs["viewport"] = preset["viewport"]
    ctx_kwargs["is_mobile"] = preset["is_mobile"]
    ctx_kwargs["has_touch"] = preset["has_touch"]
    ctx_kwargs["device_scale_factor"] = preset["device_scale_factor"]
    return ctx_kwargs
