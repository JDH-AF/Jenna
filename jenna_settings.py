# -*- coding: utf-8 -*-
"""Окно настроек: вкладки «Настройки», «Модули» и «Справка».

Изменения копятся в черновике и применяются кнопкой «Сохранить изменения».
Сканирование программ это действие, оно запускается сразу.
"""
import copy
import threading

from PySide6.QtCore import QEasingCurve, QPropertyAnimation, QRectF, QSize, Qt, QVariantAnimation
from PySide6.QtGui import QColor, QKeySequence, QLinearGradient, QPainter, QPainterPath, QPen, QShortcut
from PySide6.QtWidgets import (QAbstractButton, QButtonGroup, QComboBox, QFrame, QGraphicsDropShadowEffect,
                               QGraphicsOpacityEffect, QHBoxLayout, QLabel, QLineEdit, QProgressBar, QPushButton,
                               QScrollArea, QStackedWidget, QVBoxLayout, QWidget)

import jenna_extra
import jenna_fast
import jenna_system
from jenna_actions import known_folder
from jenna_config import CONFIG_PATH, ROOT, save_json, voice_log
from jenna_ui import SIZES, later

HELLO = "Привет, я Дженна! Давай помогу тебе меня настроить."
TIPS = (("Как звать", "Скажи «Дженна» и команду, например «Дженна, открой ютуб»."),
        ("Чтобы замолчала", "«Дженна, стоп»."),
        ("Мышь", "Двойной щелчок открывает чат, правый щелчок открывает меню."),
        ("Что умею", "Открывать и закрывать программы, работать с файлами, менять громкость и яркость, "
                     "говорить погоду и новости, ставить таймер."),
        ("Музыка и кино", "Добавь ссылку на вкладке «Модули»."),
        ("Интернет", "Нужен для погоды, новостей, Википедии, первых загрузок и облачной модели. "
                     "Распознавание голоса и локальная модель работают на твоём компьютере."))
TABS = {"settings": 0, "modules": 1, "help": 2}
KINDS = (("music", "Музыка"), ("video", "Кино и видео"))
SWITCHES = (("chat_only", "Только чат", "не говорит и не слушает", False),
            ("animations", "Анимации", "зевает, потягивается, поправляет одежду", True),
            ("dance", "Танцы", "танцует, когда играет музыка", True),
            ("sounds", "Звуки", "когда гладят и когда падает", True),
            ("allow_power", "Питание компьютера", "выключать и перезагружать по просьбе", False))

ORANGE, AMBER, INK, CARD, TEXT, DIM = "#ff7a1a", "#ffb347", "#0f0d10", "#1a161b", "#f6eee8", "#9b8f93"

STYLE = f"""
QWidget {{ color: {TEXT}; font: 10pt "Segoe UI"; background: transparent; }}
QScrollArea {{ border: none; }}
QFrame#card {{ background: {CARD}; border: 1px solid #2b2329; border-radius: 12px; }}
QFrame#card:hover {{ border-color: #6b3a1c; }}
QLabel#head {{ color: {ORANGE}; font-weight: bold; letter-spacing: 1px; }}
QLabel#note {{ color: {DIM}; font-size: 9pt; }}
QLineEdit, QComboBox {{ background: #241e25; border: 1px solid #352c33; border-radius: 8px; padding: 6px 10px; }}
QLineEdit:focus, QComboBox:focus {{ border-color: {ORANGE}; }}
QComboBox::drop-down {{ border: none; width: 22px; }}
QComboBox QAbstractItemView {{ background: #241e25; selection-background-color: {ORANGE}; selection-color: {INK}; }}
QPushButton {{ background: #241e25; border: 1px solid #5a3820; border-radius: 9px; padding: 8px 14px; }}
QPushButton:hover {{ border-color: {ORANGE}; color: {AMBER}; }}
QPushButton:checked, QPushButton#save:enabled {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {ORANGE}, stop:1 {AMBER});
    color: {INK}; border: none; font-weight: bold; }}
QPushButton#save {{ padding: 11px; border-radius: 11px; }}
QPushButton#save:disabled {{ color: {DIM}; border-color: #2b2329; }}
QPushButton#flat {{ background: transparent; border: none; color: {DIM}; padding: 4px 10px; }}
QPushButton#flat:hover {{ color: {ORANGE}; }}
QPushButton#tab {{ background: transparent; border: none; color: {DIM}; padding: 9px 0; font-weight: bold; }}
QPushButton#tab:hover {{ color: {TEXT}; }}
QPushButton#tab:checked {{ color: {ORANGE}; }}
QProgressBar {{ background: #241e25; border: none; border-radius: 3px; }}
QProgressBar::chunk {{ background: {ORANGE}; border-radius: 3px; }}
QScrollBar:vertical {{ background: transparent; width: 8px; }}
QScrollBar::handle:vertical {{ background: #4a3527; border-radius: 4px; min-height: 30px; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
"""


def mix(a, b, k):
    a, b = QColor(a), QColor(b)
    return QColor(*(round(x + (y - x) * k) for x, y in zip(a.getRgb()[:3], b.getRgb()[:3])))


class Switch(QAbstractButton):
    """Строка с названием, пояснением и плавным переключателем справа."""

    def __init__(self, title, note):
        super().__init__()
        self.title, self.note, self.place = title, note, 0.0
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedHeight(44)
        self.move_knob = QVariantAnimation(self)
        self.move_knob.setDuration(180)
        self.move_knob.setEasingCurve(QEasingCurve.OutBack)
        self.move_knob.valueChanged.connect(self.step)
        self.toggled.connect(self.animate_to)

    def sizeHint(self):
        return QSize(300, 44)

    def step(self, value):
        self.place = value
        self.update()

    def animate_to(self, on):
        self.move_knob.stop()
        self.move_knob.setStartValue(self.place)
        self.move_knob.setEndValue(1.0 if on else 0.0)
        self.move_knob.start()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        font = self.font()
        p.setFont(font)
        p.setPen(QColor(AMBER if self.underMouse() else TEXT))
        p.drawText(QRectF(0, 3, self.width() - 56, 20), Qt.AlignLeft | Qt.AlignVCenter, self.title)
        font.setPointSizeF(8.5)
        p.setFont(font)
        p.setPen(QColor(DIM))
        p.drawText(QRectF(0, 22, self.width() - 56, 18), Qt.AlignLeft | Qt.AlignVCenter, self.note)
        track = QRectF(self.width() - 46, 11, 44, 22)
        p.setPen(Qt.NoPen)
        p.setBrush(mix("#352c33", ORANGE, max(0.0, min(1.0, self.place))))
        p.drawRoundedRect(track, 11, 11)
        p.setBrush(mix("#b7abaf", "#ffffff", max(0.0, min(1.0, self.place))))
        p.drawEllipse(QRectF(track.x() + 3 + 22 * self.place, track.y() + 3, 16, 16))
        p.end()


class Header(QWidget):
    """Шапка вместо системной рамки: за неё окно перетаскивают."""

    def __init__(self, window):
        super().__init__()
        self.setFixedHeight(62)
        row = QHBoxLayout(self)
        row.setContentsMargins(18, 0, 10, 0)
        row.addStretch()
        close = QPushButton("✕")
        close.setObjectName("flat")
        close.setCursor(Qt.PointingHandCursor)
        close.clicked.connect(window.close)
        row.addWidget(close, 0, Qt.AlignVCenter)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        font = self.font()
        font.setPointSizeF(17)
        font.setBold(True)
        font.setLetterSpacing(font.SpacingType.AbsoluteSpacing, 4)
        glow = QLinearGradient(18, 0, 170, 0)
        glow.setColorAt(0, QColor(ORANGE))
        glow.setColorAt(1, QColor(AMBER))
        word = QPainterPath()
        word.addText(18, 33, font, "JENNA")
        p.fillPath(word, glow)
        font.setPointSizeF(8.5)
        font.setBold(False)
        font.setLetterSpacing(font.SpacingType.AbsoluteSpacing, 0)
        p.setFont(font)
        p.setPen(QColor(DIM))
        p.drawText(19, 51, "настройки")
        p.end()

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton and self.window().windowHandle():
            self.window().windowHandle().startSystemMove()


class Tabs(QWidget):
    """Названия вкладок и оранжевая черта, которая переезжает к выбранной."""

    def __init__(self, titles, choose):
        super().__init__()
        self.setFixedHeight(40)
        row = QHBoxLayout(self)
        row.setContentsMargins(12, 0, 12, 0)
        row.setSpacing(0)
        self.buttons, self.place = [], 0.0
        group = QButtonGroup(self)
        for index, title in enumerate(titles):
            button = QPushButton(title)
            button.setObjectName("tab")
            button.setCheckable(True)
            button.setCursor(Qt.PointingHandCursor)
            button.clicked.connect(lambda _=False, i=index: choose(i))
            group.addButton(button)
            row.addWidget(button, 1)
            self.buttons.append(button)
        self.slide = QVariantAnimation(self)
        self.slide.setDuration(260)
        self.slide.setEasingCurve(QEasingCurve.OutCubic)
        self.slide.valueChanged.connect(self.step)

    def step(self, value):
        self.place = value
        self.update()

    def select(self, index):
        self.buttons[index].setChecked(True)
        self.slide.stop()
        self.slide.setStartValue(self.place)
        self.slide.setEndValue(float(index))
        self.slide.start()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        width = (self.width() - 24) / len(self.buttons)
        p.fillRect(QRectF(12, self.height() - 1, self.width() - 24, 1), QColor("#2b2329"))
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(ORANGE))
        p.drawRoundedRect(QRectF(12 + width * self.place + 14, self.height() - 3, width - 28, 3), 1.5, 1.5)
        p.end()


def label(text, name=None):
    result = QLabel(text)
    result.setWordWrap(True)
    result.setTextFormat(Qt.PlainText)
    if name:
        result.setObjectName(name)
    return result


def card(title, parent_layout):
    frame = QFrame()
    frame.setObjectName("card")
    layout = QVBoxLayout(frame)
    layout.setContentsMargins(14, 10, 14, 12)
    layout.addWidget(label(title.upper(), "head"))
    parent_layout.addWidget(frame)
    return layout


def page():
    """Страница вкладки с прокруткой: помещается и на низком экране."""
    body = QWidget()
    layout = QVBoxLayout(body)
    layout.setContentsMargins(14, 12, 14, 8)
    layout.setSpacing(10)
    scroll = QScrollArea()
    scroll.setWidgetResizable(True)
    scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    scroll.setWidget(body)
    scroll.viewport().setAutoFillBackground(False)
    body.setAutoFillBackground(False)
    return scroll, layout


class SettingsWindow(QWidget):
    def __init__(self, app):
        super().__init__()
        self.app = app
        self.scanning = self.loading = self.closing_asked = False
        self.loaded, self.modules = {}, []
        self.setWindowTitle("Дженна: настройки")
        self.setWindowFlags(Qt.Window | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setStyleSheet(STYLE)
        self.resize(420, 640)
        QShortcut(QKeySequence(Qt.Key_Escape), self, self.close)

        box = QVBoxLayout(self)
        box.setContentsMargins(1, 1, 1, 1)
        box.setSpacing(0)
        box.addWidget(Header(self))
        self.tabs = Tabs(("Настройки", "Модули", "Справка"), self.choose_tab)
        box.addWidget(self.tabs)
        self.pages = QStackedWidget()
        box.addWidget(self.pages, 1)
        self.build_footer(box)
        self.build_settings()
        self.build_modules()
        self.build_help()
        self.load()
        self.tabs.select(0)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setBrush(QColor(INK))
        p.setPen(QPen(QColor("#7a3d14"), 1))
        p.drawRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 16, 16)
        p.end()

    def choose_tab(self, index):
        self.tabs.select(index)
        if index == self.pages.currentIndex():
            return
        self.pages.setCurrentIndex(index)
        shown = self.pages.currentWidget()
        effect = QGraphicsOpacityEffect(shown)
        shown.setGraphicsEffect(effect)
        self.fade = QPropertyAnimation(effect, b"opacity", self)
        self.fade.setDuration(220)
        self.fade.setStartValue(0.0)
        self.fade.setEndValue(1.0)
        self.fade.finished.connect(lambda: shown.setGraphicsEffect(None))
        self.fade.start()

    # ---------- низ окна: сохранение ----------
    def build_footer(self, box):
        foot = QVBoxLayout()
        foot.setContentsMargins(14, 6, 14, 14)
        self.state = label("", "note")
        self.state.setAlignment(Qt.AlignCenter)
        foot.addWidget(self.state)
        self.save_button = QPushButton("Сохранить изменения")
        self.save_button.setObjectName("save")
        self.save_button.setCursor(Qt.PointingHandCursor)
        self.save_button.clicked.connect(self.save)
        foot.addWidget(self.save_button)
        box.addLayout(foot)
        self.glow = QGraphicsDropShadowEffect(self.save_button)
        self.glow.setColor(QColor(ORANGE))
        self.glow.setOffset(0, 0)
        self.glow.setBlurRadius(0)
        self.save_button.setGraphicsEffect(self.glow)
        self.pulse = QVariantAnimation(self)                 # кнопка «дышит», пока есть что сохранять
        self.pulse.setDuration(1400)
        self.pulse.setStartValue(4.0)
        self.pulse.setKeyValueAt(0.5, 26.0)
        self.pulse.setEndValue(4.0)
        self.pulse.setLoopCount(-1)
        self.pulse.valueChanged.connect(self.glow.setBlurRadius)

    # ---------- вкладка «Настройки» ----------
    def build_settings(self):
        tab, layout = page()

        box = card("Размер", layout)
        row = QHBoxLayout()
        self.sizes, group = {}, QButtonGroup(self)
        for key, (title, factor) in SIZES.items():
            button = QPushButton(title)
            button.setCheckable(True)
            button.setCursor(Qt.PointingHandCursor)
            button.setToolTip(f"{round(factor * 100)}%")
            button.clicked.connect(self.changed)
            group.addButton(button)
            row.addWidget(button, 1)
            self.sizes[key] = button
        box.addLayout(row)

        box = card("Поведение", layout)
        self.checks = {}
        for key, title, note, _ in SWITCHES:
            switch = Switch(title, note)
            switch.clicked.connect(self.changed)
            box.addWidget(switch)
            self.checks[key] = switch

        box = card("О тебе", layout)
        self.name = QLineEdit()
        self.name.setMaxLength(30)
        self.name.setPlaceholderText("Как тебя зовут")
        self.city = QLineEdit()
        self.city.setMaxLength(40)
        self.city.setPlaceholderText(f"Город для погоды ({jenna_extra.DEFAULT_CITY})")
        self.country = QComboBox()
        self.country.addItems([entry[1] for entry in jenna_extra.COUNTRIES])
        self.country.setToolTip("Страна для новостей")
        self.name.textEdited.connect(self.changed)
        self.city.textEdited.connect(self.changed)
        self.country.activated.connect(self.changed)
        for widget in (self.name, self.city, self.country):
            box.addWidget(widget)

        box = card("Игры и программы", layout)
        self.scan_button = QPushButton("Просканировать")
        self.scan_button.setCursor(Qt.PointingHandCursor)
        self.scan_button.clicked.connect(self.scan)
        box.addWidget(self.scan_button)
        self.scan_bar = QProgressBar()
        self.scan_bar.setTextVisible(False)
        self.scan_bar.setFixedHeight(6)
        self.scan_bar.hide()
        box.addWidget(self.scan_bar)
        self.scan_status = label("Запоминаю названия, чтобы открывать их по просьбе.", "note")
        box.addWidget(self.scan_status)
        layout.addStretch()
        self.pages.addWidget(tab)

    # ---------- черновик ----------
    def stored(self):
        """То, что сейчас действует (часть можно менять и фразами в чате)."""
        config = self.app.config
        size = config.get("size")
        result = {key: bool(config.get(key, default)) for key, _, _, default in SWITCHES}
        result.update(size=size if size in SIZES else "standard", user_name=config.get("user_name", ""),
                      city=config.get("city", ""),
                      country=config.get("country", jenna_extra.DEFAULT_COUNTRY),
                      modules=copy.deepcopy(config.get("modules", [])))
        return result

    def draft(self):
        result = {key: switch.isChecked() for key, switch in self.checks.items()}
        result.update(size=next(key for key, b in self.sizes.items() if b.isChecked()),
                      user_name=self.name.text().strip(), city=self.city.text().strip(),
                      country=self.country.currentText(), modules=copy.deepcopy(self.modules))
        return result

    def dirty(self):
        return bool(self.link.text().strip()) or self.draft() != self.loaded

    def load(self):
        self.loading = True
        values = self.stored()
        self.sizes[values["size"]].setChecked(True)
        for key, switch in self.checks.items():
            switch.setChecked(values[key])
        self.name.setText(values["user_name"])
        self.city.setText(values["city"])
        self.country.setCurrentText(values["country"])
        self.modules = copy.deepcopy(values["modules"])
        self.link.clear()
        self.title.clear()
        self.module_error.setText("")
        self.fill_modules()
        self.loaded = self.draft()
        self.loading = False
        self.changed()

    def changed(self, *_):
        if self.loading:
            return
        dirty = self.dirty()
        self.closing_asked = False
        self.save_button.setEnabled(dirty)
        self.save_button.setText("Сохранить изменения")
        self.state.setText("Есть несохранённые изменения" if dirty else "Всё сохранено")
        if dirty and self.pulse.state() != QVariantAnimation.Running:
            self.pulse.start()
        elif not dirty:
            self.pulse.stop()
            self.glow.setBlurRadius(0)

    def save(self):
        if self.link.text().strip() and not self.add_module():    # вписал ссылку и сразу «Сохранить»
            self.choose_tab(TABS["modules"])
            return
        values, app = self.draft(), self.app
        new = {key: value for key, value in values.items() if value != self.loaded[key]}
        setters = {"size": app.set_size, "chat_only": app.set_chat_only, "animations": app.set_animations,
                   "dance": app.set_dance, "sounds": app.set_sounds, "allow_power": app.set_power}
        for key, value in new.items():
            if key in setters:
                setters[key](value)
            elif key == "city" and not value:
                app.config.pop("city", None)
            else:
                app.config[key] = value
        save_json(CONFIG_PATH, app.config)
        self.load()
        self.save_button.setText("✓ Сохранено")
        self.state.setText("Настройки записаны и уже действуют")

    # ---------- сканирование ----------
    def scan(self):
        if self.scanning:
            return
        self.scanning = True
        self.scan_button.setEnabled(False)
        self.scan_bar.setRange(0, 0)                 # бегущая полоса, пока нет первых цифр
        self.scan_bar.show()
        self.scan_status.setText("Сканирую игры и программы…")

        def progress(done, total):
            later(0, self.scan_progress, done, total)

        def work():
            try:
                count, error = jenna_fast.scan(known_folder, ROOT, progress), ""
                voice_log(f"сканирование: программ {count}")
            except Exception as exc:
                count, error = 0, str(exc)
                voice_log(f"сканирование не удалось: {exc!r}")
            later(0, self.scan_finished, count, error)
        threading.Thread(target=work, daemon=True).start()

    def scan_progress(self, done, total):
        self.scan_bar.setRange(0, total)
        self.scan_bar.setValue(done)
        self.scan_status.setText(f"Сканирую: папка {done} из {total}…")

    def scan_finished(self, count, error):
        self.scanning = False
        self.scan_button.setEnabled(True)
        self.scan_bar.setRange(0, 1)
        self.scan_bar.setValue(0 if error else 1)
        self.scan_status.setText(f"Не получилось: {error}" if error else
                                 f"Готово. Запомнила программ и игр: {count}.")

    # ---------- вкладка «Модули» ----------
    def build_modules(self):
        tab, layout = page()
        self.module_rows = card("Мои модули", layout)

        box = card("Добавить", layout)
        self.link = QLineEdit()
        self.link.setPlaceholderText("Ссылка или путь к папке")
        self.title = QLineEdit()
        self.title.setPlaceholderText("Как называть")
        self.kind = QComboBox()
        self.kind.addItems([title for _, title in KINDS])
        self.guessed = ""
        self.link.textChanged.connect(self.guess)
        self.link.textChanged.connect(self.changed)
        self.link.returnPressed.connect(self.add_module)
        self.title.returnPressed.connect(self.add_module)
        box.addWidget(self.link)
        row = QHBoxLayout()
        row.addWidget(self.title, 1)
        row.addWidget(self.kind)
        box.addLayout(row)
        add = QPushButton("＋ Добавить в список")
        add.setCursor(Qt.PointingHandCursor)
        add.clicked.connect(self.add_module)
        box.addWidget(add)
        self.module_error = label("", "note")
        box.addWidget(self.module_error)
        layout.addWidget(label("Подойдёт ссылка «Поделиться» из Яндекс Музыки, Спотифай, Ютуба или Кинопоиска, "
                               "а ещё путь к своей папке с музыкой. Потом скажи «включи музыку», «включи кино» "
                               "или «включи» и название.", "note"))
        layout.addStretch()
        self.pages.addWidget(tab)

    def guess(self, text):
        """Подставляет название и вид по ссылке, не затирая то, что вписано руками."""
        link = text.strip().strip('"')
        name, kind = jenna_system.guess_service(link) if link else ("", "music")
        if self.title.text() == self.guessed:
            self.title.setText(name)
            self.guessed = name
        self.kind.setCurrentIndex([key for key, _ in KINDS].index(kind))

    def add_module(self):
        """Кладёт модуль в черновик. False, если ссылка или название не годятся."""
        link, name = self.link.text().strip().strip('"'), self.title.text().strip()
        if not link or not jenna_system.valid_link(link):
            self.module_error.setText("Нужна ссылка https://…, spotify:… или путь к папке, песне или видео.")
            return False
        if not name:
            self.module_error.setText("Напиши, как это называть.")
            return False
        self.modules = [m for m in self.modules if m["name"].lower() != name.lower()]
        self.modules.append({"name": name, "url": link, "kind": KINDS[self.kind.currentIndex()][0]})
        self.guessed = ""
        self.title.clear()
        self.link.clear()
        self.module_error.setText(f"«{name}» в списке. Нажми «Сохранить изменения».")
        self.fill_modules()
        self.changed()
        return True

    def remove_module(self, name):
        self.modules = [m for m in self.modules if m["name"] != name]
        self.module_error.setText("")
        self.fill_modules()
        self.changed()

    def fill_modules(self):
        while self.module_rows.count() > 1:          # первым идёт заголовок карточки
            widget = self.module_rows.takeAt(1).widget()
            widget.hide()
            widget.deleteLater()
        if not self.modules:
            self.module_rows.addWidget(label("Пока ничего не добавлено.", "note"))
        kinds = dict(KINDS)
        for module in self.modules:
            line = QWidget()
            row = QHBoxLayout(line)
            row.setContentsMargins(0, 0, 0, 0)
            text = label(f"{'♪' if module.get('kind') == 'music' else '▶'}  {module['name']}  ·  "
                         f"{kinds.get(module.get('kind'), '')}")
            text.setToolTip(module["url"])
            row.addWidget(text, 1)
            remove = QPushButton("✕")
            remove.setObjectName("flat")
            remove.setToolTip("Убрать")
            remove.setCursor(Qt.PointingHandCursor)
            remove.clicked.connect(lambda _=False, n=module["name"]: self.remove_module(n))
            row.addWidget(remove)
            self.module_rows.addWidget(line)

    # ---------- вкладка «Справка» ----------
    def build_help(self):
        tab, layout = page()
        for title, text in TIPS:
            card(title, layout).addWidget(label(text))
        layout.addStretch()
        self.pages.addWidget(tab)

    # ---------- открыть и закрыть ----------
    def open_tab(self, tab):
        if not self.isVisible() or not self.dirty():
            self.load()
        first = not self.isVisible()
        self.choose_tab(TABS[tab])
        self.showNormal()
        self.raise_()
        self.activateWindow()
        if first:
            self.appear = QPropertyAnimation(self, b"windowOpacity", self)
            self.appear.setDuration(220)
            self.appear.setStartValue(0.0)
            self.appear.setEndValue(1.0)
            self.appear.start()

    def closeEvent(self, event):
        if self.dirty() and not self.closing_asked:  # один раз переспросит прямо в окне
            self.closing_asked = True
            self.state.setText("Не сохранено! Закрой ещё раз, чтобы выйти без сохранения.")
            event.ignore()
            return
        self.pulse.stop()
        super().closeEvent(event)
