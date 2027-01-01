from __future__ import annotations

import importlib
import logging
import os
import sys
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest
from PIL import Image

if not sys.platform.startswith("linux"):
    pytest.skip("Linux fixes tests", allow_module_level=True)

from module import platform_compat
from module.automation.input_handlers import linux_input, wayland_backend
from module.game_and_screen.x11_handle import X11Handle
from utils import schedule_helper

ocr_module = importlib.import_module("module.ocr.ocr")


def test_ensure_x11_auth_fallback_sets_devnull_when_missing(monkeypatch, tmp_path):
    monkeypatch.setenv("DISPLAY", ":0")
    monkeypatch.delenv("XAUTHORITY", raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))

    platform_compat.ensure_x11_auth_fallback()
    assert os.environ["XAUTHORITY"] == os.devnull


def test_ensure_x11_auth_fallback_preserves_existing_xauthority(monkeypatch, tmp_path):
    monkeypatch.setenv("DISPLAY", ":0")
    monkeypatch.setenv("XAUTHORITY", "/run/user/1000/xauth_custom")
    monkeypatch.setenv("HOME", str(tmp_path))

    platform_compat.ensure_x11_auth_fallback()
    assert os.environ["XAUTHORITY"] == "/run/user/1000/xauth_custom"


def test_drag_path_clamps_out_of_bounds_points_to_window_monitor_intersection(monkeypatch):
    handle = SimpleNamespace(
        rect=lambda _client: (100, 200, 1700, 1100),
        monitor_info={"Monitor": (0, 0, 1600, 1000)},
    )
    monkeypatch.setattr(linux_input.screen, "handle", handle)
    monkeypatch.setattr(linux_input, "is_wayland_session", lambda: False)
    backend = SimpleNamespace(moveTo=Mock(), mouseDown=Mock(), mouseUp=Mock())
    monkeypatch.setattr(linux_input, "pyautogui", backend)

    handler = object.__new__(linux_input.LinuxInput)
    handler._drag_path([((50, 150), 0), ((1800, 1300), 0.2)], move_back=False)

    assert backend.moveTo.call_args_list[0].args == (100, 200)
    assert backend.moveTo.call_args_list[1].args == (1599, 999)
    backend.mouseDown.assert_called_once()
    backend.mouseUp.assert_called_once()


def test_portal_mouse_down_sleeps_before_and_after_press(monkeypatch):
    events = []
    monkeypatch.setattr(wayland_backend.time, "sleep", lambda dt: events.append(("sleep", dt)))
    monkeypatch.setattr(
        wayland_backend,
        "portal_input",
        SimpleNamespace(button=lambda pressed: events.append(("button", pressed))),
    )

    backend = wayland_backend.PortalBackend()
    backend.mouseDown()

    assert events[0][0] == "sleep" and events[0][1] > 0
    assert events[1] == ("button", True)
    assert events[2][0] == "sleep" and events[2][1] > 0


def test_resolve_content_offset_crops_black_template_before_matching(monkeypatch):
    import cv2

    from module.config import cfg

    monkeypatch.setattr(cfg, "set_win_size", 1080)
    # Build a synthetic 2560x1440 black-background template with a distinct patch
    tpl = np.zeros((1440, 2560), dtype=np.uint8)
    rng = np.random.default_rng(42)
    patch = rng.integers(40, 240, size=(80, 120), dtype=np.uint8)
    tpl[200:280, 300:420] = patch

    scale = 1080 / 1440
    scaled_patch = cv2.resize(patch, None, fx=scale, fy=scale)
    h, w = scaled_patch.shape
    canvas = np.zeros((1080, 1920), dtype=np.uint8)
    canvas[150 : 150 + h, 225 : 225 + w] = scaled_patch
    img = Image.fromarray(canvas)

    monkeypatch.setattr(cv2, "imread", lambda _p, _f: tpl.copy())

    handle = X11Handle()
    offset = handle._resolve_content_offset(1920, 1080, img)
    assert offset == 0
    assert handle._content_offset_cache[(1920, 1080)] == 0


def test_configure_window_tries_target_height_first_and_restores_on_failure(monkeypatch):
    from module.config import cfg

    monkeypatch.setattr(cfg, "set_windows", True)
    monkeypatch.setattr(cfg, "set_win_size", 1080)

    handle = X11Handle()
    sizes = []
    monkeypatch.setattr(X11Handle, "isMinimized", property(lambda _self: False))
    monkeypatch.setattr(X11Handle, "isActive", property(lambda _self: True))
    monkeypatch.setattr(handle, "setForeground", Mock())
    monkeypatch.setattr(handle, "set_topmost", Mock())
    monkeypatch.setattr(handle, "width", lambda: 1920)
    monkeypatch.setattr(handle, "height", lambda: 1080)
    monkeypatch.setattr(handle, "monitor_size", lambda: (2560, 1440))
    monkeypatch.setattr(handle, "set_window_size", lambda w, h: sizes.append((w, h)))
    monkeypatch.setattr(handle, "capture_window_image", lambda: None)
    monkeypatch.setattr("module.game_and_screen.x11_handle.time.sleep", lambda _s: None)

    handle.configure_window()
    assert sizes[0] == (1920, 1080)
    assert sizes[-1] == (1920, 1080)


def test_schedule_helper_uses_appimage_and_data_dir_env(monkeypatch):
    monkeypatch.setenv("APPIMAGE", "/home/user/Apps/AALC.AppImage")
    monkeypatch.setenv("AALC_DATA_DIR", "/home/user/.local/share/AALC")

    assert schedule_helper._app_command_args("start --auto") == [
        "/home/user/Apps/AALC.AppImage",
        "start",
        "--auto",
    ]
    assert schedule_helper._app_working_dir() == "/home/user/.local/share/AALC"


def test_ocr_uses_posix_config_path_and_bundled_font(monkeypatch):
    captured = {}

    class FakeRapidOCR:
        def __init__(self, *, params=None, config_path=None):
            captured["params"] = params
            captured["config_path"] = config_path

    monkeypatch.setattr(ocr_module, "RapidOCR", FakeRapidOCR)
    ocr_module.OCR._instances.pop(ocr_module.OCR, None)
    try:
        ocr_module.OCR(logging.getLogger("test-ocr"))
    finally:
        ocr_module.OCR._instances.pop(ocr_module.OCR, None)

    assert "\\" not in captured["config_path"]
    assert captured["config_path"] == os.path.join("assets", "config", "default_rapidocr.yaml")
    assert captured["params"]["Global.font_path"].endswith(os.path.join("assets", "app", "fonts", "ChineseFont.ttf"))
