"""Общее для окон: вызов из других потоков, диалоги, прозрачное окно персонажа."""

import sys
from pathlib import Path

from PySide6.QtCore import QObject, QPointF, Qt, QTimer, Signal
from PySide6.QtGui import QFontMetricsF, QColor, QFont, QGuiApplication, QIcon, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QApplication, QMessageBox, QWidget

import jenna_looks


class _Invoker(QObject):
    """Позволяет из любого потока попросить выполнить функцию в потоке окна."""
    request = Signal(int, object, object)

    def __init__(self):
        super().__init__()
        self.request.connect(self._schedule, Qt.QueuedConnection)

    def _schedule(self, ms, function, args):
        QTimer.singleShot(ms, lambda: function(*args))


INVOKER = None


def later(ms, function, *args):
    INVOKER.request.emit(int(ms), function, args)


class messagebox:
    @staticmethod
    def _box(icon, title, text, parent=None):
        box = QMessageBox(icon, title, text, parent=parent if isinstance(parent, QWidget) else None)
        box.setWindowFlag(Qt.WindowStaysOnTopHint, True)
        return box

    @classmethod
    def showinfo(cls, title, text, parent=None):
        cls._box(QMessageBox.Information, title, text, parent).exec()

    @classmethod
    def showerror(cls, title, text, parent=None):
        cls._box(QMessageBox.Critical, title, text, parent).exec()

    @classmethod
    def askyesno(cls, title, text, parent=None):
        box = cls._box(QMessageBox.Question, title, text, parent)
        yes = box.addButton("Да", QMessageBox.YesRole)
        no = box.addButton("Нет", QMessageBox.NoRole)
        box.setDefaultButton(no)
        box.exec()
        return box.clickedButton() is yes


GRAVITY = 2600                         # ускорение падения, пикселей в секунду за секунду


SIDE_MARGIN = 60                       # пустые поля по бокам спрайта


PAD_X, PAD_TOP, PAD_BOTTOM = 90, 55, 18   # запас окна вокруг спрайта, чтобы руки и ноги не обрезались


PAD = QPointF(PAD_X, PAD_TOP)


SIZES = {"standard": ("Стандартный", 1.0), "medium": ("Средний", 0.8), "small": ("Маленький", 0.65)}


def work_area(root, x, y, width, height):
    """(слева, сверху, справа, снизу) экрана под окном без панели задач."""
    middle = QPointF(x + width / 2, y + height / 2).toPoint()
    screen = QGuiApplication.screenAt(middle)
    if screen is None:                           # окно за краем: берём ближайший монитор
        screen = min(QGuiApplication.screens(),
                     key=lambda s: (s.geometry().center() - middle).manhattanLength())
    area = screen.availableGeometry()
    return area.x(), area.y(), area.x() + area.width(), area.y() + area.height()


class Avatar(QWidget):
    """Прозрачное окно без рамки: рисует персонажа и подпись, передаёт мышь приложению."""
    def __init__(self, app, on_top):
        super().__init__()
        self.app = app
        flags = Qt.FramelessWindowHint | Qt.Tool | Qt.NoDropShadowWindowHint
        if on_top:
            flags |= Qt.WindowStaysOnTopHint
        self.setWindowFlags(flags)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setWindowTitle("Jenna 2D")
        self.setMouseTracking(True)
        self.resize_to(1.0)

    def resize_to(self, scale):
        width, height = self.app.character.size
        self.setFixedSize(round((width + 2 * PAD_X) * scale), round((height + PAD_TOP + PAD_BOTTOM) * scale))

    def sprite_point(self, point):
        """Точка окна -> координаты спрайта в обычном размере."""
        point = point / self.app.scale - PAD
        if self.app.mirrored:
            point.setX(self.app.character.size[0] - point.x())
        return point

    def paintEvent(self, event):
        p = QPainter(self)
        p.scale(self.app.scale, self.app.scale)
        p.translate(PAD)
        if self.app.change is None:
            self.app.character.paint(p, self.app.pose)
        else:
            jenna_looks.paint_change(p, self.app.character, self.app.pose, *self.app.change_state())
        self.app.ball.paint(p, self.app.mirrored)
        text = self.app.label_text
        if text:                                 # полупрозрачная подпись у головы
            font = QFont("Segoe UI", 13)
            font.setItalic(True)
            p.resetTransform()                   # подпись не уменьшается вместе с Дженной
            corner = (PAD + QPointF(262, 40)) * self.app.scale
            x = min(corner.x(), self.width() - QFontMetricsF(font).horizontalAdvance(text) - 6)
            path = QPainterPath()
            path.addText(x, max(18, corner.y()), font, text)
            p.setRenderHint(QPainter.Antialiasing)
            p.setOpacity(0.75)
            p.strokePath(path, QPen(QColor("#2a1420"), 3))
            p.fillPath(path, QColor("#ffd9b8"))
        p.end()

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.app.start_drag(self.sprite_point(event.position()), event.globalPosition())
        else:
            self.app.show_menu(event.globalPosition())

    def mouseMoveEvent(self, event):
        self.app.pet(self.sprite_point(event.position()))

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.app.stop_drag()

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.app.open_chat()


def dark_title_bar(window):
    """Заголовок окна Windows в цветах меню. Где система это не умеет, остаётся обычным."""
    if sys.platform != "win32":
        return
    try:
        import ctypes
        handle = ctypes.c_void_p(int(window.winId()))
        # тёмный режим (Windows 10+); рамка, фон и текст заголовка (Windows 11), цвета в виде 0x00BBGGRR
        for attribute, value in ((20, 1), (34, 0x00143D7A), (35, 0x00151114), (36, 0x00E8EEF6)):
            number = ctypes.c_int(value)
            ctypes.windll.dwmapi.DwmSetWindowAttribute(handle, attribute, ctypes.byref(number), ctypes.sizeof(number))
    except (OSError, AttributeError):
        pass


def app_icon():
    """Единая иконка Jenna для окна чата, панели задач и системных диалогов."""
    root = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent
    picture = QPixmap(str(root / "JennaIcon.jpg"))
    if not picture.isNull():
        return QIcon(picture)
    # Запасной значок на случай, если файл изображения отсутствует.
    picture = QPixmap(64, 64)
    picture.fill(Qt.transparent)
    p = QPainter(picture)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor("#ff7a1a"))
    p.drawEllipse(2, 2, 60, 60)
    font = QFont("Segoe UI")
    font.setPixelSize(38)
    font.setBold(True)
    p.setFont(font)
    p.setPen(QColor("#141115"))
    p.drawText(picture.rect(), Qt.AlignCenter, "Д")
    p.end()
    return QIcon(picture)


def make_application():
    global INVOKER
    if sys.platform == "win32":             # иначе в панели задач будет значок Python
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("JDH.Jenna")
        except (OSError, AttributeError):
            pass
    qt = QApplication.instance() or QApplication(sys.argv[:1])
    qt.setWindowIcon(app_icon())
    qt.setQuitOnLastWindowClosed(False)         # type: ignore # закрытие чата не закрывает Дженну
    if INVOKER is None:
        INVOKER = _Invoker()
    return qt
