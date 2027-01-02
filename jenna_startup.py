# -*- coding: utf-8 -*-
"""Автозапуск Jenna при входе пользователя в Windows."""
import subprocess
import sys
from pathlib import Path

VALUE_NAME = "Jenna2D"
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"


def _command():
    """Команда запуска текущего проекта без консольного окна, если доступен pythonw."""
    executable = Path(sys.executable).resolve()
    if executable.name.lower() == "python.exe":
        windowless = executable.with_name("pythonw.exe")
        if windowless.exists():
            executable = windowless
    script = Path(__file__).resolve().with_name("Jenna.pyw")
    return subprocess.list2cmdline([str(executable), str(script)])


def set_autostart(enabled):
    """Включает или выключает автозапуск для текущего пользователя. Возвращает (ok, error)."""
    if sys.platform != "win32":
        return False, "Автозапуск этого приложения поддерживается только в Windows."
    try:
        import winreg
        with winreg.CreateKeyEx(
            winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE
        ) as key:
            if enabled:
                winreg.SetValueEx(key, VALUE_NAME, 0, winreg.REG_SZ, _command())
            else:
                try:
                    winreg.DeleteValue(key, VALUE_NAME)
                except FileNotFoundError:
                    pass
        return True, ""
    except OSError as exc:
        return False, str(exc)
