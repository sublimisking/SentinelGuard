"""Bekci surec: koruma acikken uygulama oldurulurse siren susmasin.

Uygulama koruma acilinca bekciyi baslatir. Bekci uygulamanin bitmesini bekler.
Koruma kapatilmadan biterse sireni kendisi calar ve uygulamayi PIN ekraniyla
yeniden acar. Uygulama da bekciyi izler; bekci oldurulurse siren calar.

Sinir: ikisini ayni anda olduren ya da bilgisayari kapatan birini durdurmaz.
"""

import ctypes
import logging
import os
import subprocess
import sys
import time
from ctypes import wintypes

from sentinelguard.core import app_log, protection_state

logger = logging.getLogger(__name__)

LAUNCH_ARG = "--guard"
WATCH_ARG = "--guard-watch"
REVIVE_ARG = "--after-kill"

MAX_REVIVES = 3
REVIVE_WAIT_SECONDS = 5.0
# Geri acilan uygulamanin sireni app.REVIVE_ALARM_DELAY_MS sonra baslar. Bekci ondan
# az once susup ses ayarini geri verir; ust uste binerlerse %100 ses kalici olurdu.
HANDOVER_SECONDS = 1.2

SYNCHRONIZE = 0x00100000
WAIT_TIMEOUT = 0x102
ERROR_ALREADY_EXISTS = 183

_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
_kernel32.OpenProcess.restype = wintypes.HANDLE
_kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
_kernel32.WaitForSingleObject.restype = wintypes.DWORD
_kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
_kernel32.CreateMutexW.restype = wintypes.HANDLE
_kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
_kernel32.OpenMutexW.restype = wintypes.HANDLE
_kernel32.OpenMutexW.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR]
_kernel32.CloseHandle.argtypes = [wintypes.HANDLE]


def _command(*args):
    if getattr(sys, "frozen", False):
        return [sys.executable, *args]
    return [sys.executable, "-m", "sentinelguard", *args]


def _spawn(*args):
    return subprocess.Popen(
        _command(*args), close_fds=True, stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP,
    )


def _mutex_name(pid):
    return f"Local\\SentinelGuardWatch-{pid}"


# --- Uygulama tarafi ---

def start(pid=None):
    """Bekciyi baslatir. Calistigini alive() soyler; acilisi birkac saniye surer."""
    _spawn(LAUNCH_ARG, str(pid or os.getpid()))


def alive(pid=None):
    handle = _kernel32.OpenMutexW(SYNCHRONIZE, False, _mutex_name(pid or os.getpid()))
    if not handle:
        return False
    _kernel32.CloseHandle(handle)
    return True


# --- Bekci tarafi ---

def _disarmed():
    """Yalniz acikca yazilmis 'kapali' kaydi sayilir; silinen ya da bozulan sayilmaz."""
    try:
        return protection_state.read_state() is False
    except (OSError, ValueError, RecursionError):
        return False


def _stamp():
    try:
        return protection_state.default_path().read_bytes()
    except OSError:
        return None


def watch(pid):
    """Uygulama korumayi kapatmadan biterse True doner."""
    mutex = _kernel32.CreateMutexW(None, False, _mutex_name(pid))
    if ctypes.get_last_error() == ERROR_ALREADY_EXISTS:
        _kernel32.CloseHandle(mutex)
        return False
    process = _kernel32.OpenProcess(SYNCHRONIZE, False, pid)
    try:
        # Tutamac yoksa uygulama biz acilmadan bitmistir.
        while process and _kernel32.WaitForSingleObject(process, 500) == WAIT_TIMEOUT:
            if _disarmed():
                return False
        return not _disarmed()
    finally:
        if process:
            _kernel32.CloseHandle(process)
        _kernel32.CloseHandle(mutex)


def _start_siren():
    from sentinelguard.core.alarm_manager import AlarmManager
    from sentinelguard.core.audio_manager import AudioManager

    siren = AlarmManager(AudioManager())
    siren.start_alarm()
    return siren


def respond(siren_factory=_start_siren, spawn=_spawn, clock=time.monotonic, sleep=time.sleep):
    """Sireni cal, uygulamayi geri ac, koruma yeniden kaydedilince devret."""
    before = _stamp()
    siren = None
    try:
        siren = siren_factory()
    except Exception:
        # Ses acilamasa da uygulama geri acilmali; o kendi yedeklerini dener.
        logger.exception("Bekci sireni baslatamadi")

    app, launches, next_launch = None, 0, clock()
    try:
        while _stamp() in (before, None):
            gone = app is None or app.poll() is not None
            if gone and launches < MAX_REVIVES and clock() >= next_launch:
                launches += 1
                next_launch = clock() + REVIVE_WAIT_SECONDS
                try:
                    app = spawn(REVIVE_ARG)
                except OSError:
                    logger.exception("Uygulama yeniden acilamadi")
            # Siren kendi yedekleriyle birlikte dustuyse yeniden dene.
            if siren is not None and not siren.alarm_active:
                siren.start_alarm()
            sleep(0.1)
        if not _disarmed():
            sleep(HANDOVER_SECONDS)
    finally:
        if siren is not None:
            siren.stop_alarm()


def main(args):
    mode, pid = args[0], int(args[1])
    if mode == LAUNCH_ARG:
        # Ara surec hemen biter. Boylece bekci uygulamanin surec agacinda
        # gorunmez ve "gorev agacini sonlandir" onu da kapatmaz.
        _spawn(WATCH_ARG, str(pid))
        return 0
    app_log.setup(app_log.default_path("guard.log"))
    logger.info("Bekci basladi, uygulama %s", pid)
    if watch(pid):
        logger.warning("Uygulama koruma acikken bitti, siren caliyor")
        respond()
    logger.info("Bekci bitti")
    return 0
