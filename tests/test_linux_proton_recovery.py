import os
import sys
from types import SimpleNamespace
from unittest.mock import Mock

import psutil
import pytest

if not sys.platform.startswith("linux"):
    pytest.skip("Linux Proton recovery", allow_module_level=True)

from module import proton_game
from module.game_and_screen import game as game_module
from module.game_and_screen import x11_handle
from module.my_error.my_error import withOutGameWinError

_NAME = "LimbusCompany.exe"
_PATH = r"Z:\Games\LimbusCompany.exe"


def _process(name, argv, *, status=psutil.STATUS_SLEEPING, uid=None):
    proc = Mock()
    proc.info = {
        "name": name,
        "cmdline": argv,
        "uids": SimpleNamespace(real=os.getuid() if uid is None else uid),
        "status": status,
    }
    proc.status.return_value = status
    return proc


def test_game_process_match_handles_wine_truncation_but_excludes_wrappers(monkeypatch):
    game = _process("LimbusCompany.e", [_PATH])
    preloader = _process("wine64-preloader", [_PATH])
    wrapper = _process("steam.exe", ["steam.exe", _PATH])
    other_executable = _process("wine64-preloader", [r"Z:\Games\OtherLimbusCompany.exe"])
    zombie = _process("LimbusCompany.e", [_PATH], status=psutil.STATUS_ZOMBIE)
    other_user = _process("LimbusCompany.e", [_PATH], uid=os.getuid() + 1)
    monkeypatch.setattr(
        psutil, "process_iter", lambda _: iter([wrapper, game, other_executable, zombie, other_user, preloader])
    )

    assert proton_game.find_proton_game_processes(_NAME) == [game, preloader]


def test_close_kills_only_the_original_game_process_if_term_times_out(monkeypatch):
    game = _process("LimbusCompany.e", [_PATH])
    wrapper = _process("steam.exe", ["steam.exe", _PATH])
    scan = Mock(side_effect=[[game, wrapper], [wrapper]])
    wait = Mock(side_effect=[([], [game]), ([game], [])])
    monkeypatch.setattr(psutil, "process_iter", scan)
    monkeypatch.setattr(psutil, "wait_procs", wait)

    assert proton_game.stop_proton_game(_NAME)
    game.terminate.assert_called_once_with()
    game.kill.assert_called_once_with()
    wrapper.terminate.assert_not_called()
    wrapper.kill.assert_not_called()
    assert wait.call_count == 2


def test_restart_is_blocked_if_game_cannot_be_closed(monkeypatch):
    from tasks.base import retry

    monkeypatch.setattr(retry, "cfg", SimpleNamespace(simulator=False))
    monkeypatch.setattr(retry, "game_process", SimpleNamespace(stop_linux_game=lambda: False))
    restart = Mock()
    monkeypatch.setattr(retry, "restart_game", restart)

    with pytest.raises(withOutGameWinError, match="无法确认 Linux 游戏进程已退出"):
        retry.check_times(retry.time.time() - 100, timeout=30, logs=False)
    restart.assert_not_called()


def test_recorded_steam_request_is_bounded_and_cleared_on_exit(monkeypatch):
    game = object.__new__(game_module.Game)
    game._proton_launch_at = None
    game.process_name = _NAME
    game.game_url = "steam://rungameid/1973530"
    game.log = Mock()
    open_steam = Mock()
    clock = [0]
    monkeypatch.setattr(game_module, "monotonic", lambda: clock[0])
    monkeypatch.setattr(game_module, "open_uri", open_steam)
    monkeypatch.setattr(game_module, "find_proton_game_processes", lambda _: [])
    monkeypatch.setattr(game_module, "stop_proton_game", lambda _: True)

    assert game.start_game()
    assert game.start_game()
    open_steam.assert_called_once_with(game.game_url)
    clock[0] += proton_game.PROTON_START_TIMEOUT
    assert game.start_game()
    assert open_steam.call_count == 2
    assert game.stop_linux_game()
    assert game.start_game()
    assert open_steam.call_count == 3


@pytest.mark.parametrize(("stop_succeeds", "second_window"), [(True, True), (True, False), (False, False)])
def test_window_wait_retries_at_most_once_after_confirmed_exit(monkeypatch, stop_succeeds, second_window):
    clock = [0]

    def sleep(seconds):
        clock[0] += seconds

    game = SimpleNamespace(start_game=Mock(return_value=True), stop_linux_game=Mock(return_value=stop_succeeds))
    window = SimpleNamespace(init_handle=lambda title: 10 if game.start_game.call_count == 2 and second_window else 0)
    monkeypatch.setattr(x11_handle, "time", SimpleNamespace(monotonic=lambda: clock[0], sleep=sleep))
    monkeypatch.setattr(x11_handle, "PROTON_START_TIMEOUT", 3)

    assert x11_handle.X11Handle.init_game_handle(window, "LimbusCompany", game) is second_window
    game.stop_linux_game.assert_called_once_with()
    assert game.start_game.call_count == 1 + int(stop_succeeds)
    assert clock[0] == (6 if stop_succeeds and not second_window else 3)


def test_unavailable_linux_window_ends_task_before_input_is_prepared(monkeypatch):
    from tasks.base import script_task_scheme

    screen = SimpleNamespace(init_handle=Mock(return_value=False))
    auto = SimpleNamespace(init_input=Mock(), prepare_input=Mock())
    monkeypatch.setattr(script_task_scheme, "cfg", SimpleNamespace(simulator=False))
    monkeypatch.setattr(script_task_scheme, "screen", screen)
    monkeypatch.setattr(script_task_scheme, "auto", auto)

    with pytest.raises(withOutGameWinError, match="未找到游戏窗口"):
        script_task_scheme.init_game()
    screen.init_handle.assert_called_once_with()
    auto.prepare_input.assert_not_called()
