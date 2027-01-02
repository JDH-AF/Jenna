# -*- coding: utf-8 -*-
"""Глобальная горячая клавиша Alt+J для Windows."""
import ctypes
import sys
from ctypes import wintypes

from PySide6.QtCore import QAbstractNativeEventFilter, QTimer


class GlobalHotkey(QAbstractNativeEventFilter):
    WM_HOTKEY = 0x0312
    HOTKEY_ID = 0x4A4E
    MOD_ALT = 0x0001
    MOD_NOREPEAT = 0x4000
    VK_J = 0x4A

    def __init__(self, callback):
        super().__init__()
        self.callback = callback
        self.user32 = None
        self.registered = False
        self.error = ""
        if sys.platform != "win32":
            self.error = "Глобальная клавиша доступна только в Windows."
            return
        try:
            self.user32 = ctypes.WinDLL("user32", use_last_error=True)
            self.user32.RegisterHotKey.argtypes = (
                wintypes.HWND, wintypes.INT, wintypes.UINT, wintypes.UINT
            )
            self.user32.RegisterHotKey.restype = wintypes.BOOL
            self.user32.UnregisterHotKey.argtypes = (wintypes.HWND, wintypes.INT)
            self.user32.UnregisterHotKey.restype = wintypes.BOOL
            self.registered = bool(self.user32.RegisterHotKey(
                None, self.HOTKEY_ID, self.MOD_ALT | self.MOD_NOREPEAT, self.VK_J
            ))
            if not self.registered:
                code = ctypes.get_last_error()
                self.error = ctypes.FormatError(code).strip() if code else "комбинация уже занята"
        except Exception as exc:
            self.error = str(exc)

    def nativeEventFilter(self, event_type, message):
        if not self.registered:
            return False, 0
        try:
            native = ctypes.cast(int(message), ctypes.POINTER(wintypes.MSG)).contents
            if native.message == self.WM_HOTKEY and native.wParam == self.HOTKEY_ID:
                QTimer.singleShot(0, self.callback)
                return True, 0
        except (TypeError, ValueError, OSError):
            pass
        return False, 0

    def unregister(self):
        if self.registered and self.user32 is not None:
            try:
                self.user32.UnregisterHotKey(None, self.HOTKEY_ID)
            except Exception:
                pass
            self.registered = False
