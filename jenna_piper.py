# -*- coding: utf-8 -*-
"""Голос Piper. Работает отдельной программой (локальный сервер), сам качает голос.

Нужно один раз: py -m pip install "piper-tts[http]"
Голос natasha: лицензия данных CC BY 4.0, автора надо указать в «О программе» и README.
"""
import atexit
import json
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request

from jenna_config import ROOT
from jenna_download import download

NAME = "ru_RU-natasha-medium"
BASE = "https://huggingface.co/rhasspy/piper-voices/resolve/main/ru/ru_RU/natasha/medium/"
FOLDER = ROOT / "voices"
PORT = 5055
ADDRESS = f"http://127.0.0.1:{PORT}"


class Piper:
    def __init__(self):
        self.server = None
        self.lock = threading.Lock()
        atexit.register(self.close)

    def prepare(self, progress=lambda part: None):
        """Скачивает голос и запускает сервер. Вызывать из фонового потока."""
        with self.lock:
            if self.server is not None and self.server.poll() is None:
                return
            cancelled = threading.Event()
            for suffix in (".onnx.json", ".onnx"):
                target = FOLDER / (NAME + suffix)
                if not target.exists():
                    download(BASE + NAME + suffix, target, cancelled, progress, magic=None)
            with open(FOLDER / "piper.log", "wb") as log:
                self.server = subprocess.Popen(
                    [sys.executable, "-m", "piper.http_server", "-m", str(FOLDER / (NAME + ".onnx")),
                     "--host", "127.0.0.1", "--port", str(PORT)],
                    stdout=log, stderr=subprocess.STDOUT,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            self._wait()

    def _wait(self):
        for _ in range(60):
            if self.server.poll() is not None:
                raise RuntimeError("Piper не запустился, смотри voices/piper.log")
            try:
                self._post("тест")
                return
            except OSError:
                time.sleep(0.5)
        raise RuntimeError("Piper слишком долго запускается")

    def _post(self, text):
        body = json.dumps({"text": text}).encode("utf-8")
        for path in ("/synthesize", "/"):  # адрес зависит от версии Piper
            request = urllib.request.Request(ADDRESS + path, body, {"Content-Type": "application/json"})
            try:
                with urllib.request.urlopen(request, timeout=30) as response:
                    return response.read()
            except urllib.error.HTTPError as exc:
                if exc.code not in (404, 405) or path == "/":
                    raise

    def wav(self, text):
        """Готовый WAV (bytes) для текста."""
        self.prepare()
        return self._post(text)

    def close(self):
        if self.server is not None and self.server.poll() is None:
            self.server.terminate()
