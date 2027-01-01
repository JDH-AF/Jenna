"""Окно загрузки: видно вместо Дженны, пока греются модель и голос."""

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QLabel, QProgressBar, QVBoxLayout, QWidget

from jenna_ui import dark_title_bar

STYLE = """
QWidget { background: #141115; color: #f6eee8; font: 10pt "Segoe UI"; }
QProgressBar { background: #33282f; border: none; border-radius: 4px; }
QProgressBar::chunk { background: #ff7a1a; border-radius: 4px; }
"""


class Splash(QWidget):
    """Обычное окно Windows: есть в панели задач, двигается и сворачивается. Крестик закрывает Дженну."""
    def __init__(self, on_cancel):
        super().__init__()
        self.on_cancel, self.finished = on_cancel, False
        self.setWindowTitle("Дженна — загрузка")
        self.setWindowFlags(Qt.Window | Qt.CustomizeWindowHint | Qt.WindowTitleHint
                            | Qt.WindowMinimizeButtonHint | Qt.WindowCloseButtonHint)
        self.setStyleSheet(STYLE)
        self.label = QLabel()
        bar = QProgressBar()
        bar.setRange(0, 0)              # сколько осталось, неизвестно: полоска просто бежит
        bar.setTextVisible(False)
        bar.setFixedHeight(8)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 18)
        layout.setSpacing(10)
        layout.addWidget(self.label)
        layout.addWidget(bar)
        self.setFixedSize(320, self.sizeHint().height())
        area = QGuiApplication.primaryScreen().availableGeometry()
        self.move(area.center() - self.rect().center())
        dark_title_bar(self)

    def set_stage(self, text):
        if self.label.text() != text:
            self.label.setText(text)

    def finish(self):
        """Всё загрузилось: окно закрывается, Дженна остаётся."""
        self.finished = True
        self.close()

    def closeEvent(self, event):
        if not self.finished:           # закрыл пользователь
            self.finished = True
            self.on_cancel()
        event.accept()
