import sys
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

if sys.platform != "linux":
    pytest.skip("Linux X11 window sizing", allow_module_level=True)

from PIL import Image

from module.game_and_screen import x11_handle
from module.game_and_screen.x11_handle import X11Handle


@pytest.mark.parametrize("actual_offset", [0, 30])
def test_content_offset_uses_icon_position_for_both_candidates(monkeypatch, actual_offset):
    monkeypatch.setattr(x11_handle, "cfg", SimpleNamespace(set_win_size=720))
    handle = object.__new__(X11Handle)
    handle._content_offset_cache = {}
    frame = Image.new("L", (1280, 750), color=36)
    # These assets are 2560x1440 canvases with small icons on a black background.
    with Image.open("assets/images/default/share/home/drive_assets.png") as asset:
        full = asset.convert("L").resize((1280, 720), Image.Resampling.BOX)
    bbox = full.getbbox()
    assert bbox is not None
    frame.paste(full.crop(bbox), (bbox[0], bbox[1] + actual_offset))

    assert handle._resolve_content_offset(1280, 750, frame) == actual_offset
    assert handle._content_offset_cache[(1280, 750)] == actual_offset
    assert handle._known_content_offset(1280, 750) == actual_offset


def test_unrecognized_frame_is_not_cropped(monkeypatch):
    monkeypatch.setattr(x11_handle, "cfg", SimpleNamespace(set_win_size=720))
    handle = object.__new__(X11Handle)
    handle._content_offset_cache = {}

    assert handle._resolve_content_offset(1280, 750, Image.new("L", (1280, 750), 36)) == 0
    assert handle._known_content_offset(1280, 750) == 0
    assert not handle._content_offset_cache


def test_new_game_window_does_not_reuse_old_content_offset(monkeypatch):
    handle = object.__new__(X11Handle)
    handle._hwnd = 10
    handle._enum_windows_list = []
    handle._content_offset_cache = {(1280, 750): 30}
    monkeypatch.setattr(handle, "_enum_windows", lambda: [{"wid": 11, "title": "LimbusCompany", "cls": "Unity"}])

    assert handle.init_handle() == 11
    assert handle._known_content_offset(1280, 750) == 0


@pytest.mark.parametrize("fullscreen", [False, True])
def test_fullscreen_uses_window_state_instead_of_dimensions(monkeypatch, fullscreen):
    handle = object.__new__(X11Handle)
    handle._hwnd = 10
    handle._disp = Mock()
    handle._disp.intern_atom.return_value = 123
    window = Mock()
    window.get_geometry.return_value = SimpleNamespace(width=1600, height=900)
    monkeypatch.setattr(handle, "_window_obj", lambda *_: window)
    monkeypatch.setattr(handle, "_get_atom_value", lambda *_: [123] if fullscreen else None)

    assert handle._is_windowed_at_size(1600, 900) is not fullscreen


@pytest.mark.parametrize("exact_resize_succeeds", [True, False])
def test_configure_window_prefers_and_restores_exact_size(monkeypatch, exact_resize_succeeds):
    monkeypatch.setattr(x11_handle, "cfg", SimpleNamespace(set_windows=True, set_win_size=720))
    monkeypatch.setattr(x11_handle.time, "sleep", lambda _: None)
    handle = SimpleNamespace(
        isMinimized=False,
        isActive=True,
        setForeground=Mock(),
        set_topmost=Mock(),
        _is_fullscreen=Mock(return_value=False),
        switchFullScreenMode=Mock(),
        _is_windowed_at_size=Mock(side_effect=[False, exact_resize_succeeds]),
        set_window_size=Mock(),
        capture_window_image=Mock(return_value=Image.new("L", (1280, 750), 36)),
        _content_offset_cache={},
    )

    X11Handle.configure_window(handle)

    sizes = [call.args for call in handle.set_window_size.call_args_list]
    handle.switchFullScreenMode.assert_not_called()
    assert sizes[0] == (1280, 720)
    assert sizes[-1] == (1280, 720)
    if exact_resize_succeeds:
        assert len(sizes) == 1
        handle.capture_window_image.assert_not_called()
    else:
        assert (1280, 750) in sizes[1:-1]
