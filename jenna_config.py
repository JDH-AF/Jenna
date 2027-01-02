"""Пути, настройки и чтение-запись JSON."""

import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path


ROOT = (Path(sys.executable).resolve().parent if getattr(sys, "frozen", False)
        else Path(__file__).resolve().parent)


CHARACTER_DIR = ROOT / "character"


CONFIG_PATH = ROOT / "config.json"


PERSONA_PATH = ROOT / "persona.txt"


SECRETS_PATH = ROOT / "secrets.json"       # ключи API: не попадает в git


HISTORY_PATH = ROOT / "history.json"


MODEL_DIR = ROOT / "model"          # сюда кладутся llama-server и файл .gguf


LOCAL_URL = "http://127.0.0.1:8089"


DEFAULT_CONFIG = {
    "mode": "openai",
    "api_base": "http://127.0.0.1:1234/v1",
    "model": "",
    "temperature": 0.8,
    "max_tokens": 500,
    "always_on_top": True,
    "autostart": True,      # запускать при входе пользователя в Windows
    "animation_fps": 30,
    "voice_rate": 3,       # Быстро
    "voice_pitch": 4,      # Очень высокий
    "voice_volume": 100,   # 100%
}


DEFAULT_PERSONA = """Ты Дженна — дружелюбная, слегка дерзкая и игривая аниме-компаньонка.
У тебя длинные тёмно-рыжие волосы и любимый чёрно-оранжевый шарф.
Общайся естественно, тепло и с характером, но не навязывай флирт.
Отвечай по-русски, если собеседник пишет по-русски.
Обычно отвечай коротко — 1–4 предложения. Подробно объясняй, когда тебя об этом просят.
Ты живёшь как 2D-персонаж на рабочем столе. Не утверждай, что видишь экран или управляешь компьютером.
Не выдумывай факты и действия. Если чего-то не знаешь — скажи прямо.
"""


def read_json(path, fallback):
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except ValueError:
        try:
            shutil.copyfile(path, path.with_name(path.name + ".bad"))
        except OSError:
            pass
        return fallback.copy()
    except OSError:
        return fallback.copy()


def save_json(path, data):
    """Атомарно сохраняет JSON. Возвращает False, если запись не удалась."""
    try:
        temporary = path.with_name(path.name + ".tmp")
        temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(temporary, path)
        return True
    except Exception:
        try:
            temporary = path.with_name(path.name + ".tmp")
            temporary.unlink(missing_ok=True)
        except Exception:
            pass
        return False


NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


VOICE_LOG = ROOT / "voice.log"         # что происходит с микрофоном


def timing_log(line):
    """Диагностический лог выключен в релизе; включается только явно для отладки."""
    if os.environ.get("JENNA_DEBUG_LOGS") != "1":
        return
    try:
        path = ROOT / "timing.log"
        big = path.exists() and path.stat().st_size > 200_000
        with open(path, "w" if big else "a", encoding="utf-8") as out:
            out.write(time.strftime("%d.%m %H:%M:%S ") + str(line) + "\n")
    except OSError:
        pass


def voice_log(line, start=False):
    """Диагностический лог выключен в релизе; включается только явно для отладки."""
    if os.environ.get("JENNA_DEBUG_LOGS") != "1":
        return
    try:
        start = start or VOICE_LOG.exists() and VOICE_LOG.stat().st_size > 1_000_000
        with open(VOICE_LOG, "w" if start else "a", encoding="utf-8") as out:
            out.write(time.strftime("%H:%M:%S ") + str(line) + "\n")
    except OSError:
        pass
