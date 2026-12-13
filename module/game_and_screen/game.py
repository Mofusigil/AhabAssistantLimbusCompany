import os
from time import monotonic, sleep, time

import psutil

from module.config import cfg
from module.platform_compat import IS_LINUX, IS_WINDOWS, open_uri
from module.proton_game import PROTON_START_TIMEOUT, find_proton_game_processes, stop_proton_game
from utils.singletonmeta import SingletonMeta


class Game(metaclass=SingletonMeta):
    def __init__(self, logger):
        self.game_path = cfg.game_path
        self.game_url = "steam://rungameid/1973530"
        self.log = logger
        self.process_name = cfg.game_process_name
        self.game_path_exists = True
        self.last_check_time = None
        self.check_in_short_time = 0
        self._proton_launch_at: float | None = None

    def check_game_alive(self):
        """识别实际的游戏进程；Windows 仍清理长期无窗口的进程。"""
        if IS_LINUX:
            return bool(find_proton_game_processes(self.process_name))
        if IS_WINDOWS:
            import win32gui

        for proc in psutil.process_iter(["name"]):
            try:
                if self.process_name in (proc.info["name"] or ""):
                    if not IS_WINDOWS or win32gui.FindWindow("UnityWndClass", cfg.game_title_name):
                        self.log.debug(f"游戏已启动：{self.process_name}，进程ID：{proc.pid}")
                        return True
                    if time() - proc.create_time() < 180:
                        return True
                    self.log.warning(f"发现无窗口的僵尸游戏进程 {proc.pid}，正在清理")
                    proc.kill()
            except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
                # 忽略已终止、无权限或僵尸进程
                continue
        return False

    def _start_linux_game(self) -> bool:
        # Steam 可能正在初始化 Proton；只记本次启动请求，不把辅助进程当作游戏。
        if self.check_game_alive() or (
            self._proton_launch_at is not None and monotonic() - self._proton_launch_at < PROTON_START_TIMEOUT
        ):
            return True
        try:
            open_uri(self.game_url)
        except Exception as error:
            self.log.error(f"启动游戏时发生错误: {error}")
            return False
        self._proton_launch_at = monotonic()
        self.log.info("使用 Steam 启动游戏，等待 Proton 窗口")
        return True

    def stop_linux_game(self) -> bool:
        if not stop_proton_game(self.process_name):
            return False
        self._proton_launch_at = None
        return True

    def start_game(self) -> bool:
        """启动游戏"""
        if IS_LINUX:
            return self._start_linux_game()
        if self.check_game_alive():
            if self.last_check_time is None or time() - self.last_check_time > 60:
                self.last_check_time = time()
                self.check_in_short_time = 0
            else:
                self.check_in_short_time += 1
            if self.check_in_short_time > 5:
                from tasks.base.retry import kill_game

                kill_game()
                self.check_in_short_time = 0
            else:
                return True

        if not os.path.exists(self.game_path):
            self.log.error(f"游戏路径不存在：{self.game_path}，使用steam命令启动...")
            self.game_path_exists = False

        try:
            # 调用系统协议处理器打开 steam:// 链接（触发 Steam 启动游戏）
            open_uri(self.game_url)
            self.log.info("使用steam命令启动游戏")
            sleep(5)
            # Steam 未启动游戏时，仅 Windows 能直接运行 exe。
            if not self.check_game_alive() and self.game_path_exists and IS_WINDOWS:
                from module.platform_compat import open_path

                open_path(self.game_path)
                self.log.info(f"游戏启动：{self.game_path}")
            return True
        except Exception as e:
            self.log.error(f"启动游戏时发生错误：{e}")
        return False
