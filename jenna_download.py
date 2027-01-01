# -*- coding: utf-8 -*-
"""Скачивание больших файлов: с докачкой и проверкой, что скачалось то самое."""
import shutil
import urllib.error
import urllib.request

HF = "https://huggingface.co/igorls/"
# уровень -> что скачать. size: гигабайты, для вопроса и проверки места
MODELS = {
    "standard": {"title": "Standard", "size": 3.5, "file": "gemma-4-E2B-it-heretic-Q4_K_M.gguf",
                 "url": HF + "gemma-4-E2B-it-heretic-GGUF/resolve/main/gemma-4-E2B-it-heretic-Q4_K_M.gguf"},
    "high": {"title": "High", "size": 5.3, "file": "gemma-4-E4B-it-heretic-Q4_K_M.gguf",
             "url": HF + "gemma-4-E4B-it-heretic-GGUF/resolve/main/gemma-4-E4B-it-heretic-Q4_K_M.gguf"},
    "smart": {"title": "Smart", "size": 7.4, "file": "gemma-4-12B-it-heretic-Q4_K_M.gguf",
              "url": HF + "gemma-4-12B-it-heretic-GGUF/resolve/main/gemma-4-12B-it-heretic-Q4_K_M.gguf"},
}


class Cancelled(Exception):
    pass


def free_gb(folder):
    return shutil.disk_usage(folder).free / 1e9


def download(url, target, cancelled, progress, opener=urllib.request.urlopen, magic=b"GGUF"):
    """Качает в «имя.part», потом переименовывает. Прерванная загрузка продолжается с того же места.
    magic: первые байты нужного файла (None: не проверять)."""
    target.parent.mkdir(parents=True, exist_ok=True)
    part = target.with_name(target.name + ".part")
    have = part.stat().st_size if part.exists() else 0
    headers = {"User-Agent": "Jenna2D/1.0"}
    if have:
        headers["Range"] = f"bytes={have}-"
    try:
        response = opener(urllib.request.Request(url, headers=headers), timeout=60)
    except urllib.error.HTTPError as exc:
        if exc.code != 416 or not have:  # 416: качать дальше нечего или кусок испорчен
            raise
        part.unlink()
        return download(url, target, cancelled, progress, opener, magic)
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
        raise OSError("загрузка оборвалась, запусти ещё раз: продолжит с того же места")
    if magic:
        with open(part, "rb") as check:
            head = check.read(len(magic))
        if head != magic:
            part.unlink()
            raise OSError("скачался не тот файл")
    part.replace(target)
    return target
