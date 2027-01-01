# -*- coding: utf-8 -*-
"""При запуске докачивает llama-server (вместе с DLL) и модель Standard."""
import hashlib
import shutil
import sys
import threading
import zipfile

import jenna_fast
from jenna_config import MODEL_DIR
from jenna_download import MODELS, download, free_gb
from jenna_ui import later, messagebox

# Версия закреплена, чтобы новый релиз llama.cpp ничего не сломал
TAG = "b11803"
ZIP = f"llama-{TAG}-bin-win-vulkan-x64.zip"
URL = f"https://github.com/ggml-org/llama.cpp/releases/download/{TAG}/{ZIP}"
SHA256 = "01d38d95c7cb22eb615c2ea3269c9e1623d64b663b9df72c71de3ab1fec72716"


def has_engine():
    return any(MODEL_DIR.rglob("llama-server.exe"))


def install_engine(cancelled, progress):
    archive = download(URL, MODEL_DIR / ZIP, cancelled, progress, magic=b"PK")
    if hashlib.sha256(archive.read_bytes()).hexdigest() != SHA256:
        archive.unlink()
        raise OSError("архив llama.cpp повреждён, запусти ещё раз")
    temp, final = MODEL_DIR / "llama.tmp", MODEL_DIR / "llama"
    shutil.rmtree(temp, ignore_errors=True)
    with zipfile.ZipFile(archive) as z:
        z.extractall(temp)
    shutil.rmtree(final, ignore_errors=True)
    temp.rename(final)  # папка появляется только целиком
    archive.unlink()


def ensure(app):
    if sys.platform != "win32" or app.config.get("cloud"):
        return
    MODEL_DIR.mkdir(parents=True, exist_ok=True)
    need_engine = not has_engine()
    need_model = jenna_fast.tier_file(MODEL_DIR, "standard") is None
    if not (need_engine or need_model):
        return
    info = MODELS["standard"]
    if need_model and free_gb(MODEL_DIR) < info["size"] + 1:
        messagebox.showerror("Дженна", "Не хватает места на диске для модели.")
        return
    cancelled, shown = threading.Event(), [-1]

    def show(text):
        app.label_text = text

    def progress_for(title):
        def progress(part):
            percent = int(part * 100)
            if percent != shown[0]:
                shown[0] = percent
                later(0, show, f"{title}: {percent}%")
        return progress

    def finished(error):
        show("")
        if error:
            messagebox.showerror("Дженна: загрузка не удалась", error)
        elif app.server is None:
            app.start_local_model()

    def work():
        error = ""
        try:
            if need_engine:
                install_engine(cancelled, progress_for("llama"))
            if need_model:
                download(info["url"], MODEL_DIR / "standard" / info["file"],
                         cancelled, progress_for("модель"))
        except Exception as exc:
            error = str(exc)
        later(0, finished, error)

    threading.Thread(target=work, daemon=True).start()
