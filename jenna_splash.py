"""Полоса загрузки: видна вместо Дженны, пока греются модель и голос."""

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QHBoxLayout, QLabel, QProgressBar, QPushButton, QVBoxLayout, QWidget

STYLE = """
QWidget { background: #2a1420; color: #ffd9b8; font: 10pt "Segoe UI"; }
QProgressBar { background: #4a2a38; border: none; border-radius: 4px; }
QProgressBar::chunk { background: #e8833a; border-radius: 4px; }
QPushButton { border: none; padding: 0 4px; }
"""


class Splash(QWidget):
    def __init__(self, on_cancel):
        super().__init__()
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.Tool | Qt.WindowStaysOnTopHint)
        self.setStyleSheet(STYLE)
        self.label = QLabel()
        close = QPushButton("✕")
        close.setToolTip("Закрыть Дженну")
        close.clicked.connect(on_cancel)
        bar = QProgressBar()
        bar.setRange(0, 0)              # сколько осталось, неизвестно: полоска просто бежит
        bar.setTextVisible(False)
        bar.setFixedHeight(8)
        top = QHBoxLayout()
        top.addWidget(self.label, 1)
        top.addWidget(close)
        layout = QVBoxLayout(self)
        layout.addLayout(top)
        layout.addWidget(bar)
        self.setFixedWidth(260)
        self.adjustSize()
        area = QGuiApplication.primaryScreen().availableGeometry()
        self.move(area.x() + area.width() - self.width() - 28,
                  area.y() + area.height() - self.sizeHint().height() - 28)

    def set_stage(self, text):
        if self.label.text() != text:
            self.label.setText(text)
