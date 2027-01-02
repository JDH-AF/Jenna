# -*- coding: utf-8 -*-
"""Окно выбора и проверки локальных коммерчески допустимых голосов Silero."""

import os
import sys
import tempfile
import threading
import time
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget,
)

from jenna_ui import later
from jenna_voice import (
    COMMERCIAL_MODEL, RU_SPEAKERS, SILERO_DIR, Speaker,
)


STYLE = """
QWidget { background: #141215; color: #f6eee8; font: 10pt "Segoe UI"; }
QLabel#head { color: #ff7a1a; font-size: 11pt; font-weight: bold; }
QLabel#note { color: #aaa0a5; font-size: 9pt; }
QComboBox { background: #231f25; border: 1px solid #39313a; border-radius: 6px; padding: 8px; }
QComboBox QAbstractItemView { background: #231f25; selection-background-color: #ff7a1a; selection-color: #141215; }
QPushButton { background: #29232b; border: 0; border-radius: 6px; padding: 9px 12px; }
QPushButton:hover { color: #ff7a1a; }
QPushButton:disabled { color: #766e73; }
QPushButton#primary { background: #ff7a1a; color: #141215; font-weight: bold; }
"""


class VoiceManager(QWidget):
    """Проверка модели, прослушивание и выбор системного голоса Дженны."""

    def __init__(self, app):
        super().__init__()
        self.app = app
        self.busy = False
        self.setWindowTitle("Дженна — голоса")
        self.setWindowFlag(Qt.WindowStaysOnTopHint, True)
        self.setMinimumWidth(360)
        self.resize(420, 270)
        self.setStyleSheet(STYLE)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 18, 18, 16)
        layout.setSpacing(10)

        heading = QLabel("Голос Дженны")
        heading.setObjectName("head")
        layout.addWidget(heading)

        self.model_status = QLabel()
        self.model_status.setWordWrap(True)
        layout.addWidget(self.model_status)

        self.voice = QComboBox()
        for speaker_id, display_name in RU_SPEAKERS:
            self.voice.addItem(f"{display_name}  ·  {speaker_id}", speaker_id)
        current = self._current_speaker()
        index = self.voice.findData(current)
        self.voice.setCurrentIndex(index if index >= 0 else self.voice.findData("ru_zhazira"))
        self.voice.currentIndexChanged.connect(self.update_selected_label)
        layout.addWidget(self.voice)

        self.voice_status = QLabel()
        self.voice_status.setObjectName("note")
        self.voice_status.setWordWrap(True)
        layout.addWidget(self.voice_status)

        actions = QHBoxLayout()
        self.install_button = QPushButton("Проверить / скачать")
        self.install_button.clicked.connect(self.install_model)
        actions.addWidget(self.install_button, 1)

        self.preview_button = QPushButton("Прослушать")
        self.preview_button.clicked.connect(self.preview)
        actions.addWidget(self.preview_button, 1)
        layout.addLayout(actions)

        self.select_button = QPushButton("Сделать основным")
        self.select_button.setObjectName("primary")
        self.select_button.clicked.connect(self.select_voice)
        layout.addWidget(self.select_button)

        self.license = QLabel(
            'Модель: Silero V5 CIS Base NoStress · MIT. '
            '<a href="https://github.com/snakers4/silero-models/blob/master/LICENSE_CIS">Лицензия</a>'
        )
        self.license.setObjectName("note")
        self.license.setOpenExternalLinks(True)
        self.license.setWordWrap(True)
        layout.addWidget(self.license)

        self.refresh()

    def _current_speaker(self):
        parts = str(getattr(self.app.speaker, "voice", "")).split(":")
        return parts[2] if len(parts) == 3 and parts[0] == "silero" else "ru_zhazira"

    def selected_voice(self):
        speaker = self.voice.currentData()
        return f"silero:{COMMERCIAL_MODEL}:{speaker}"

    def refresh(self):
        path = SILERO_DIR / f"{COMMERCIAL_MODEL}.pt"
        if path.is_file() and path.stat().st_size:
            size_mb = path.stat().st_size / (1024 * 1024)
            loaded = self.app.speaker.silero.ready(COMMERCIAL_MODEL)
            state = "загружена в память" if loaded else "есть на диске"
            self.model_status.setText(f"Модель: {state} · {size_mb:.0f} МБ")
            if (SILERO_DIR / "v5_5_ru.pt").exists():
                self.model_status.setText(
                    self.model_status.text() + "\nНайдена старая v5_5_ru (NC). Она не используется; "
                    "удали файл вручную для очистки."
                )
            self.install_button.setText("Проверить / загрузить")
            self.preview_button.setEnabled(not self.busy)
            self.select_button.setEnabled(not self.busy)
        else:
            partial = path.with_suffix(".part")
            note = " · есть незавершённая загрузка" if partial.exists() else ""
            self.model_status.setText("Модель ещё не установлена" + note)
            self.install_button.setText("Скачать модель (MIT)")
            self.preview_button.setEnabled(False)
            self.select_button.setEnabled(False)

        self.update_selected_label()
        self.install_button.setEnabled(not self.busy)
        self.voice.setEnabled(not self.busy)
        self.select_button.setEnabled(not self.busy and path.is_file() and path.stat().st_size > 0)

    def update_selected_label(self, *_):
        self.voice_status.setText(
            f"Выбран: {self.voice.currentText()}\n"
            f"Доступно голосов в каталоге: {len(RU_SPEAKERS)}"
        )

    def set_busy(self, busy, message=""):
        self.busy = busy
        if message:
            self.model_status.setText(message)
        self.install_button.setEnabled(not busy)
        self.preview_button.setEnabled(not busy and (SILERO_DIR / f"{COMMERCIAL_MODEL}.pt").is_file())
        self.select_button.setEnabled(
            not busy and (SILERO_DIR / f"{COMMERCIAL_MODEL}.pt").is_file()
        )
        self.voice.setEnabled(not busy)

    def _run_worker(self, action, progress_text):
        if self.busy:
            return
        self.set_busy(True, progress_text)

        def work():
            error = ""
            try:
                action()
            except ImportError as exc:
                error = (
                    f"Не найдены зависимости: {exc}.\n"
                    "Установи их командой:\n"
                    "py -m pip install torch silero-stress"
                )
            except Exception as exc:
                error = str(exc)
            later(0, self._worker_finished, error)

        threading.Thread(target=work, daemon=True).start()

    def _worker_finished(self, error):
        self.set_busy(False)
        self.refresh()
        if error:
            self.model_status.setText("Ошибка: " + error)
        else:
            self.model_status.setText("Проверка завершена. Модель готова.")

    def install_model(self):
        self._run_worker(
            lambda: self.app.speaker.silero.prepare(COMMERCIAL_MODEL),
            "Проверяю модель и загружаю недостающие файлы…",
        )

    def preview(self):
        if not (SILERO_DIR / f"{COMMERCIAL_MODEL}.pt").is_file():
            self.model_status.setText("Сначала установи модель.")
            return
        if sys.platform != "win32":
            self.model_status.setText("Прослушивание поддерживается в Windows.")
            return

        speaker_id = self.voice.currentData()
        voice = self.selected_voice()
        pitch = int(self.app.config.get("voice_pitch", 4))
        rate = int(self.app.config.get("voice_rate", 3))
        volume = int(self.app.config.get("voice_volume", 100))

        def work():
            path = Path(tempfile.gettempdir()) / (
                f"jenna_voice_preview_{os.getpid()}_{int(time.time() * 1000)}.wav"
            )
            try:
                engine = self.app.speaker.silero
                engine.prepare(COMMERCIAL_MODEL)
                engine.synthesize(COMMERCIAL_MODEL, speaker_id, pitch,
                                  "Привет! Это пример моего голоса.", path, rate, volume)
                preview = Speaker(voice, pitch, rate, volume)
                played = preview.play(path, "waveaudio", preview.generation, lambda: None)
                if not played:
                    raise RuntimeError("Не удалось воспроизвести пример голоса.")
            finally:
                path.unlink(missing_ok=True)
            return

        self._run_worker(work, "Готовлю короткий пример голоса…")

    def select_voice(self):
        voice = self.selected_voice()
        path = SILERO_DIR / f"{COMMERCIAL_MODEL}.pt"
        if not path.is_file():
            self.model_status.setText("Сначала скачай модель.")
            return
        self.app.config["voice"] = voice
        self.app.speaker.voice = voice
        from jenna_config import CONFIG_PATH, save_json
        save_json(CONFIG_PATH, self.app.config)
        self.app.load_voice(voice)
        self.voice_status.setText(f"Основной голос сохранён: {self.voice.currentText()}")
        self.refresh()
