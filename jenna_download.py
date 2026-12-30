# -*- coding: utf-8 -*-
"""Скачивание больших моделей по просьбе: с докачкой и проверкой места на диске."""
import shutil
import urllib.error
import urllib.request

HF = "https://huggingface.co/bartowski/"
# уровень -> что скачать. size: гигабайты (для вопроса и проверки места)
MODELS = {
    "high": {"title": "Qwen3.5 9B", "size": 6.2, "file": "Qwen_Qwen3.5-9B-Q4_K_M.gguf",
             "url": HF + "Qwen_Qwen3.5-9B-GGUF/resolve/main/Qwen_Qwen3.5-9B-Q4_K_M.gguf",
             "note": "Нужно примерно 12 ГБ оперативной памяти или больше."},
    "smart": {"title": "Gemma 4 12B", "size": 7.7, "file": "gemma-4-12B-it-Q4_K_M.gguf",
              "url": HF + "gemma-4-12B-it-GGUF/resolve/main/gemma-4-12B-it-Q4_K_M.gguf",
              "note": "Нужно 16 ГБ оперативной памяти, отвечает заметно медленнее."},
}


class Cancelled(Exception):
    pass


def free_gb(folder):
    return shutil.disk_usage(folder).free / 1e9


def download(url, target, cancelled, progress, opener=urllib.request.urlopen):
    """Качает в «имя.part», потом переименовывает. Прерванная загрузка продолжается с того же места."""
    target.parent.mkdir(parents=True, exist_ok=True)
    part = target.with_name(target.name + ".part")
    have = part.stat().st_size if part.exists() else 0
    headers = {"User-Agent": "Jenna2D/1.0"}
    if have:
        headers["Range"] = f"bytes={have}-"
    try:
        response = opener(urllib.request.Request(url, headers=headers), timeout=60)
    except urllib.error.HTTPError as exc:
        if exc.code != 416 or not have:              # 416: качать дальше нечего или кусок испорчен
            raise
        part.unlink()
        return download(url, target, cancelled, progress, opener)
    with response:
        resumed = have and getattr(response, "status", 200) == 206
        done = have if resumed else 0
        length = response.headers.get("Content-Length")
        total = done + int(length) if length else None
        with open(part, "ab" if resumed else "wb") as out:
            while True:
                if cancelled.is_set():
                    raise Cancelled()
                block = response.read(1 << 20)
                if not block:
                    break
                out.write(block)
                done += len(block)
                if total:
                    progress(done / total)
    if total and done < total:
        raise OSError("загрузка оборвалась, нажми ещё раз: продолжит с того же места")
    with open(part, "rb") as check:
        if check.read(4) != b"GGUF":
            part.unlink()
            raise OSError("скачался не файл модели")
    part.replace(target)
    return target
