"""Окно переписки."""

import queue
import threading
import time

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont, QTextCharFormat, QTextCursor
from PySide6.QtWidgets import QHBoxLayout, QLabel, QLineEdit, QPushButton, QTextEdit, QVBoxLayout, QWidget

from jenna_config import HISTORY_PATH, save_json, voice_log
from jenna_ui import later
from jenna_model import recent_window, strip_thinking
from jenna_voice import speech_text


CHAT_STYLE = """
QWidget#chat { background: #211b25; }
QLabel#title { background: #302536; color: #ff9b55; font: bold 13pt "Segoe UI"; padding: 12px 14px; }
QLabel#status { color: #bcaebb; font: 8pt "Segoe UI"; padding: 4px 12px 0 12px; }
QTextEdit { background: #18141b; color: #f4eaf2; border: none; padding: 8px; font: 10pt "Segoe UI"; }
QLineEdit { background: #332a38; color: white; border: none; padding: 10px; font: 10pt "Segoe UI"; }
QPushButton { background: #d8753f; color: white; border: none; padding: 10px 14px; }
QPushButton:disabled { background: #6d5247; }
"""


class ChatWindow(QWidget):
    def __init__(self, app):
        super().__init__()
        self.app = app
        self.setObjectName("chat")
        self.setAttribute(Qt.WA_StyledBackground)
        self.setWindowTitle("Jenna — локальный компаньон")
        self.setWindowFlag(Qt.WindowStaysOnTopHint, True)
        self.setStyleSheet(CHAT_STYLE)
        self.resize(440, 570)
        self.setMinimumSize(380, 440)

        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        title = QLabel("JENNA")
        title.setObjectName("title")
        box.addWidget(title)
        self.status = QLabel("Локальный режим • двойной клик по персонажу открывает чат")
        self.status.setObjectName("status")
        self.status.setWordWrap(True)
        box.addWidget(self.status)
        self.log = QTextEdit()
        self.log.setReadOnly(True)
        box.addWidget(self.log, 1)
        bottom = QHBoxLayout()
        bottom.setContentsMargins(10, 0, 10, 10)
        self.entry = QLineEdit()
        self.entry.returnPressed.connect(lambda: self.send())
        bottom.addWidget(self.entry, 1)
        self.send_btn = QPushButton("Отправить")
        self.send_btn.clicked.connect(lambda: self.send())
        bottom.addWidget(self.send_btn)
        box.addLayout(bottom)

        self.history = self.app.history[-24:]
        self.live = None                 # ответ, который ещё пишется
        self.notes = []
        if not self.history:
            self.add_line("jenna", "Привет! Я Дженна. Дважды кликни по мне, чтобы открыть чат, а правой кнопкой вызови меню.")
        else:
            for item in self.history[-14:]:
                role = "user" if item.get("role") == "user" else "jenna"
                self.add_line(role, item.get("content", ""))
        self.entry.setFocus()

    def write(self, text, tag=None):
        style = QTextCharFormat()
        colour, weight = {"user": ("#ffc08f", QFont.Bold), "jenna": ("#eea5cb", QFont.Bold),
                          "system": ("#a99aaa", QFont.Normal)}.get(tag, ("#f4eaf2", QFont.Normal))
        style.setForeground(QColor(colour))
        style.setFontWeight(weight)
        style.setFontItalic(tag == "system")
        cursor = QTextCursor(self.log.document())
        cursor.movePosition(QTextCursor.End)
        cursor.insertText(text, style)
        bar = self.log.verticalScrollBar()
        bar.setValue(bar.maximum())

    def add_line(self, who, text):
        label = "Ты" if who == "user" else ("Дженна" if who == "jenna" else "Система")
        self.write(label + ":\n", who if who in ("user", "jenna", "system") else "system")
        self.write(text.strip() + "\n\n")

    def set_status(self, text):
        self.status.setText(text)

    def remember(self, role, content):
        self.history.append({"role": role, "content": content})
        self.app.history = self.history[-24:]
        save_json(HISTORY_PATH, self.app.history)

    def show_notes(self):
        for line in self.notes:
            self.add_line("system", line)
        self.notes = []

    def send(self, spoken=None):
        text = spoken or self.entry.text().strip()
        if not text or self.app.replying:
            return
        if spoken is None:
            self.entry.clear()
        self.app.voice_turn = spoken is not None
        self.app.speaker.stop()
        self.app.replying = True
        self.add_line("user", text)
        self.remember("user", text)
        self.send_btn.setEnabled(False)
        self.set_status("Дженна думает…")

        def worker():
            started = time.monotonic()
            try:
                answer = self.app.ask_model(
                    recent_window(self.history),
                    on_sentence=lambda part: later(0, self.stream_part, part))
                error = None
            except Exception as exc:
                answer = ""
                error = str(exc)
            voice_log(f"модель ответила за {time.monotonic() - started:.0f} с, букв: {len(answer)}")
            later(0, self.finish, answer, error)
        threading.Thread(target=worker, daemon=True).start()

    def finish(self, answer, error):
        self.notes = list(self.app.action_log)
        self.app.action_log = []
        if self.live is None:
            self.show_notes()
        if self.app.pending_joy:
            self.app.pending_joy = False
            self.app.celebrate()
        if self.live is not None:
            self.stream_finish(answer, error)
            return
        if error:
            if not self.isVisible():
                self.app.speaker.speak("Не получилось. Открой чат и посмотри.", lambda: None, lambda: None)
            self.app.replying = False
            self.send_btn.setEnabled(True)
            hint = ("Проверь ключ, название модели и интернет." if self.app.config.get("cloud") else
                    "Проверь, что сервер модели запущен: подробности в файле model/llama.log.")
            self.add_line("system", "Не получилось связаться с моделью.\n" + error + "\n\n" + hint)
            self.set_status("Модель пока не подключена.")
            return
        answer = strip_thinking(answer) or "…"
        self.remember("assistant", answer)
        self.set_status("Дженна отвечает…")
        self.write("Дженна:\n", "jenna")
        spoken = speech_text(answer)
        if not spoken:
            self.app.set_talking(True)
            self.type_text(answer, 0)
            return
        if not self.app.config.get("chat_only"):
            self.set_status("Дженна готовит голос…")
        def start():
            self.app.set_talking(True)
            self.set_status("Дженна отвечает…")
            self.type_text(answer, 0, 30 if self.app.config.get("chat_only") else 60)
        self.app.say(spoken, start)

    def stream_part(self, part):
        """Очередное предложение от модели: сразу в голос и в чат."""
        if self.live is None:
            app = self.app
            self.live = {"text": "", "shown": 0, "final": False, "speech": queue.Queue()}
            self.write("Дженна:\n", "jenna")
            live = self.live

            def start():
                app.set_talking(True)
                self.set_status("Дженна отвечает…")
                self.type_live(live, 60 if app.speaking else 30)

            voice_log("начала отвечать")
            app.say(live["speech"], start)
        self.live["text"] += part
        spoken = speech_text(part)
        if spoken:
            self.live["speech"].put(spoken)

    def stream_finish(self, answer, error):
        live = self.live
        if error:
            voice_log("ответ оборвался: " + error[:200])
        else:
            answer = strip_thinking(answer)
            if answer.startswith(live["text"].strip()):
                self.stream_part(answer[len(live["text"].strip()):])
            self.remember("assistant", answer)
        live["speech"].put(None)
        live["final"] = True
        self.live = None

    def type_live(self, live, delay):
        if not self.app.speaking:            # без голоса: пока модель думает, рот закрыт
            self.app.set_talking(live["shown"] < len(live["text"]))
        if live["shown"] < len(live["text"]):
            self.write(live["text"][live["shown"]])
            live["shown"] += 1
        elif live["final"]:
            self.type_text("", 0)               # конец ответа
            return
        later(delay, self.type_live, live, delay)

    def type_text(self, text, position, delay=30):
        done = position >= len(text)
        self.write("\n\n" if done else text[position])
        if done:
            self.show_notes()
            self.app.replying = False
            if not self.app.speaking:
                self.app.set_talking(False)
            self.send_btn.setEnabled(True)
            self.set_status("Онлайн локально • история сохраняется на этом компьютере")
        else:
            later(delay, self.type_text, text, position + 1, delay)
