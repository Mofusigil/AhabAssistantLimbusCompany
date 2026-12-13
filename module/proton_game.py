"""Identify and stop the Linux game process without touching Steam's helpers."""

import os

import psutil

PROTON_START_TIMEOUT = 120
_WINE_NAMES = {"wine", "wine64", "wine-preloader", "wine64-preloader"}
_EXITED = {psutil.STATUS_ZOMBIE, psutil.STATUS_DEAD}


def _exe_name(path: str) -> str:
    return path.replace("\\", "/").rsplit("/", 1)[-1].casefold()


def find_proton_game_processes(executable: str) -> list[psutil.Process]:
    target = _exe_name(executable.strip())
    if not target:
        return []

    uid = os.getuid()
    matches = []
    for proc in psutil.process_iter(["name", "cmdline", "uids", "status"]):
        try:
            info = proc.info
            uids = info["uids"]
            if uids is None or uids.real != uid or info["status"] in _EXITED:
                continue
            name = (info["name"] or "").casefold()
            argv = info["cmdline"] or ()
            # Linux comm may truncate the game name to 15 characters. The
            # real Wine process uses the game's path as argv[0]; launch
            # wrappers only mention it in their remaining arguments.
            if name == target or (
                (name == target[:15] or name in _WINE_NAMES) and argv and _exe_name(argv[0]) == target
            ):
                matches.append(proc)
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    return matches


def stop_proton_game(executable: str) -> bool:
    """Give the game time to exit; only kill the same processes if needed."""
    processes = find_proton_game_processes(executable)
    if not processes:
        return True
    try:
        for proc in processes:
            try:
                proc.terminate()
            except psutil.NoSuchProcess:
                pass
        _, alive = psutil.wait_procs(processes, timeout=5)
        for proc in alive:
            try:
                if proc.status() not in _EXITED:
                    proc.kill()
            except psutil.NoSuchProcess:
                pass
        if alive:
            psutil.wait_procs(alive, timeout=5)
    except psutil.AccessDenied:
        return False
    return not find_proton_game_processes(executable)
