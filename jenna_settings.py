# -*- coding: utf-8 -*-
"""Окно настроек: вкладки «Настройки», «Модули», «Справка» и «Лицензии».

Изменения копятся в черновике и применяются кнопкой «Сохранить изменения».
Сканирование программ это действие, оно запускается сразу.
"""
import copy
import threading

from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QColor, QKeySequence, QPainter, QShortcut
from PySide6.QtWidgets import (QAbstractButton, QButtonGroup, QComboBox, QGridLayout, QHBoxLayout, QLabel,
                               QLineEdit, QProgressBar, QPushButton, QScrollArea, QSlider, QStackedWidget,
                               QVBoxLayout, QWidget)

import jenna_extra
import jenna_fast
import jenna_system
import jenna_startup
from jenna_license import show_license
from jenna_actions import known_folder
from jenna_config import CONFIG_PATH, ROOT, save_json, voice_log
from jenna_ui import SIZES, later

HELLO = "Привет, я Дженна! Давай помогу тебе меня настроить."
# раздел -> строки (что сказать или сделать, что будет)
TIPS = (
    ("Начни с этого", (("«Дженна, …»", "позови по имени и скажи, что нужно"),
                       ("«Дженна, стоп»", "замолчит"))),
    ("Мышь и клавиатура", (("Двойной щелчок", "открыть чат"),
              ("Alt + J", "открыть чат из любой программы"),
              ("Правая кнопка", "меню"),
              ("Потянуть", "перенести"),
              ("Погладить голову", "обрадуется, а если долго, то смутится"))),
    ("Компьютер", (("«открой ютуб»", "сайт, игра или программа"),
                   ("«закрой блокнот»", "закроет окно"),
                   ("«создай папку Учёба»", "папка на рабочем столе"),
                   ("«погромче», «яркость 50»", "звук и экран"))),
    ("Узнать", (("«который час»", "время"),
                ("«какая погода»", "прогноз"),
                ("«какие новости»", "три заголовка"),
                ("«таймер на 5 минут»", "напомнит"))),
    ("Развлечься", (("«включи музыку»", "нужна ссылка во вкладке «Модули»"),
                    ("«сними шарф»", "переоденется"),
                    ("«спрячься», «вернись»", "уйдёт и придёт"))),
)
TABS = {"settings": 0, "modules": 1, "help": 2, "licenses": 3}
KINDS = (("music", "Музыка"), ("video", "Кино и видео"))
SWITCHES = (("chat_only", "Только чат (без голоса и микрофона)", False),
            ("animations", "Анимации", True),
            ("dance", "Танцы под музыку", True),
            ("sounds", "Звуки", True),
            ("reactions", "Реакции и реплики без просьбы", True),
            ("watch_apps", "Комментировать открытые программы", True),
            ("allow_power", "Разрешить выключать компьютер", False),
            ("autostart", "Запускать Дженну при включении компьютера", True))

VOICE_RATE_LABELS = ("Очень медленно", "Медленно", "Обычно", "Быстро", "Очень быстро")
VOICE_PITCH_LABELS = ("Очень низкий", "Низкий", "Обычный", "Высокий", "Очень высокий")

ORANGE, BACK, FIELD, TEXT, DIM = "#ff7a1a", "#141215", "#231f25", "#f6eee8", "#9b9095"

STYLE = f"""
QWidget {{ color: {TEXT}; font: 10pt "Segoe UI"; }}
QWidget#settings, QWidget#page, QScrollArea {{ background: {BACK}; border: none; }}
QLabel#head {{ color: {ORANGE}; font-weight: bold; padding-top: 10px; }}
QLabel#note {{ color: {DIM}; font-size: 9pt; }}
QLabel#link, QLabel#link a {{ color: {ORANGE}; font-size: 9pt; }}
QLineEdit, QComboBox {{ background: {FIELD}; border: 1px solid {FIELD}; border-radius: 6px; padding: 6px 8px; }}
QLineEdit:focus, QComboBox:focus {{ border-color: {ORANGE}; }}
QComboBox QAbstractItemView {{ background: {FIELD}; selection-background-color: {ORANGE}; selection-color: {BACK}; }}
QPushButton {{ background: {FIELD}; border: none; border-radius: 6px; padding: 8px 14px; }}
QPushButton:hover {{ color: {ORANGE}; }}
QPushButton:checked, QPushButton#save:enabled {{ background: {ORANGE}; color: {BACK}; font-weight: bold; }}
QPushButton#save:disabled {{ color: {DIM}; }}
QPushButton#flat {{ background: transparent; color: {DIM}; padding: 4px 10px; }}
QPushButton#tab {{ background: {BACK}; color: {DIM}; border-radius: 0; border-bottom: 2px solid {FIELD}; }}
QPushButton#tab:checked {{ color: {ORANGE}; border-bottom: 2px solid {ORANGE}; }}
QProgressBar {{ background: {FIELD}; border: none; }}
QProgressBar::chunk {{ background: {ORANGE}; }}
QScrollBar:vertical {{ background: {BACK}; width: 8px; }}
QScrollBar::handle:vertical {{ background: {FIELD}; border-radius: 4px; min-height: 30px; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
"""


class Switch(QAbstractButton):
    """Строка с названием и переключателем справа."""

    def __init__(self, title):
        super().__init__()
        self.setText(title)
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedHeight(30)

    def sizeHint(self):
        return QSize(300, 30)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QColor(TEXT))
        p.drawText(QRectF(0, 0, self.width() - 48, self.height()), Qt.AlignLeft | Qt.AlignVCenter, self.text())
        on = self.isChecked()
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(ORANGE if on else "#3a333c"))
        p.drawRoundedRect(QRectF(self.width() - 38, 6, 36, 18), 9, 9)
        p.setBrush(QColor("#ffffff"))
        p.drawEllipse(QRectF(self.width() - (18 if on else 36), 8, 14, 14))
        p.end()


def label(text, name=None):
    result = QLabel(text)
    result.setWordWrap(True)
    result.setTextFormat(Qt.PlainText)
    if name:
        result.setObjectName(name)
    return result


def link_label(text, url):
    """Кликабельная ссылка на лицензию или официальный источник."""
    result = QLabel(f'<a href="{url}">{text}</a>')
    result.setTextFormat(Qt.RichText)
    result.setOpenExternalLinks(True)
    result.setWordWrap(True)
    result.setObjectName("link")
    return result


def page():
    """Страница вкладки с прокруткой: помещается и на низком экране."""
    body = QWidget()
    body.setObjectName("page")
    layout = QVBoxLayout(body)
    layout.setContentsMargins(16, 4, 16, 8)
    layout.setSpacing(8)
    scroll = QScrollArea()
    scroll.setWidgetResizable(True)
    scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    scroll.setWidget(body)
    return scroll, layout


class SettingsWindow(QWidget):
    def __init__(self, app):
        super().__init__()
        self.app = app
        self.scanning = self.loading = self.closing_asked = False
        self.loaded, self.modules = {}, []
        self.setObjectName("settings")
        self.setAttribute(Qt.WA_StyledBackground)
        self.setWindowTitle("Дженна: настройки")
        self.setWindowFlag(Qt.WindowStaysOnTopHint, True)
        self.setStyleSheet(STYLE)
        self.resize(390, 600)
        QShortcut(QKeySequence(Qt.Key_Escape), self, self.close)

        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(0)
        tabs = QHBoxLayout()
        tabs.setSpacing(0)
        self.tab_buttons, group = [], QButtonGroup(self)
        for index, title in enumerate(("Настройки", "Модули", "Справка", "Лицензии")):
            button = QPushButton(title)
            button.setObjectName("tab")
            button.setCheckable(True)
            button.clicked.connect(lambda _=False, i=index: self.choose_tab(i))
            group.addButton(button)
            tabs.addWidget(button, 1)
            self.tab_buttons.append(button)
        box.addLayout(tabs)
        self.pages = QStackedWidget()
        box.addWidget(self.pages, 1)
        self.build_footer(box)
        self.build_settings()
        self.build_modules()
        self.build_help()
        self.build_licenses()
        self.load()
        self.choose_tab(0)

    def choose_tab(self, index):
        self.tab_buttons[index].setChecked(True)
        self.pages.setCurrentIndex(index)

    # ---------- низ окна: сохранение ----------
    def build_footer(self, box):
        foot = QVBoxLayout()
        foot.setContentsMargins(16, 6, 16, 14)
        self.state = label("", "note")
        self.state.setAlignment(Qt.AlignCenter)
        foot.addWidget(self.state)
        self.save_button = QPushButton("Сохранить изменения")
        self.save_button.setObjectName("save")
        self.save_button.setCursor(Qt.PointingHandCursor)
        self.save_button.clicked.connect(self.save)
        foot.addWidget(self.save_button)
        box.addLayout(foot)

    # ---------- вкладка «Настройки» ----------
    def build_settings(self):
        tab, layout = page()

        layout.addWidget(label("Размер", "head"))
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
        layout.addLayout(row)

        layout.addWidget(label("Поведение", "head"))
        hotkey = getattr(self.app, "hotkey_filter", None)
        if hotkey is not None and not hotkey.registered:
            hotkey_text = f"Alt + J недоступна: {hotkey.error}"
        else:
            hotkey_text = "Alt + J — открыть чат из любой программы."
        layout.addWidget(label(hotkey_text, "note"))
        self.checks = {}
        for key, title, _ in SWITCHES:
            switch = Switch(title)
            switch.clicked.connect(self.changed)
            layout.addWidget(switch)
            self.checks[key] = switch

        layout.addWidget(label("Голос", "head"))
        self.voice_button = QPushButton("Выбрать голос…")
        self.voice_button.setCursor(Qt.PointingHandCursor)
        self.voice_button.clicked.connect(self.app.open_voice_manager)
        layout.addWidget(self.voice_button)

        self.voice_rate = self.add_voice_slider(
            layout, "Скорость речи", 0, 4, 3,
            lambda value: f"{value + 1}/5 · {VOICE_RATE_LABELS[value]}")
        self.voice_pitch = self.add_voice_slider(
            layout, "Высота голоса", 0, 4, 4,
            lambda value: VOICE_PITCH_LABELS[value])
        self.voice_volume = self.add_voice_slider(
            layout, "Громкость", 0, 100, 100,
            lambda value: f"{value}%", step=5, tick=25)
        layout.addWidget(label(
            "Скорость и высота настраиваются для голоса Silero. "
            "Громкость также применяется к локальной озвучке.", "note"))

        layout.addWidget(label("О тебе", "head"))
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
            layout.addWidget(widget)

        layout.addWidget(label("Игры и программы", "head"))
        self.scan_button = QPushButton("Просканировать")
        self.scan_button.setCursor(Qt.PointingHandCursor)
        self.scan_button.clicked.connect(self.scan)
        layout.addWidget(self.scan_button)
        self.scan_bar = QProgressBar()
        self.scan_bar.setTextVisible(False)
        self.scan_bar.setFixedHeight(6)
        self.scan_bar.hide()
        layout.addWidget(self.scan_bar)
        self.scan_status = label("Запоминаю названия, чтобы открывать их по просьбе.", "note")
        layout.addWidget(self.scan_status)
        layout.addStretch()
        self.pages.addWidget(tab)

    def add_voice_slider(self, layout, title, minimum, maximum, initial, formatter,
                         step=1, tick=1):
        layout.addWidget(label(title))
        row = QHBoxLayout()
        slider = QSlider(Qt.Horizontal)
        slider.setRange(minimum, maximum)
        slider.setSingleStep(step)
        slider.setPageStep(step)
        slider.setTickPosition(QSlider.TicksBelow)
        slider.setTickInterval(tick)
        slider.setValue(initial)
        value_label = label(formatter(initial), "note")
        value_label.setMinimumWidth(126)
        slider.valueChanged.connect(
            lambda value, target=value_label, fmt=formatter: target.setText(fmt(value)))
        slider.valueChanged.connect(self.changed)
        row.addWidget(slider, 1)
        row.addWidget(value_label)
        layout.addLayout(row)
        return slider

    @staticmethod
    def _bounded_int(value, default, minimum, maximum):
        try:
            value = int(value)
        except (TypeError, ValueError):
            value = default
        return max(minimum, min(maximum, value))

    # ---------- черновик ----------
    def stored(self):
        """То, что сейчас действует (часть можно менять и фразами в чате)."""
        config = self.app.config
        size = config.get("size")
        result = {key: bool(config.get(key, default)) for key, _, default in SWITCHES}
        raw_pitch = self._bounded_int(config.get("voice_pitch", 4), 4, 0, 20)
        pitch = {8: 3, 20: 4}.get(raw_pitch, min(4, raw_pitch))
        result.update(size=size if size in SIZES else "standard", user_name=config.get("user_name", ""),
                      city=config.get("city", ""),
                      country=config.get("country", jenna_extra.DEFAULT_COUNTRY),
                      modules=copy.deepcopy(config.get("modules", [])),
                      voice_rate=self._bounded_int(config.get("voice_rate", 3), 3, 0, 4),
                      voice_pitch=pitch,
                      voice_volume=self._bounded_int(config.get("voice_volume", 100), 100, 0, 100))
        return result

    def draft(self):
        result = {key: switch.isChecked() for key, switch in self.checks.items()}
        result.update(size=next(key for key, b in self.sizes.items() if b.isChecked()),
                      user_name=self.name.text().strip(), city=self.city.text().strip(),
                      country=self.country.currentText(), modules=copy.deepcopy(self.modules),
                      voice_rate=self.voice_rate.value(), voice_pitch=self.voice_pitch.value(),
                      voice_volume=self.voice_volume.value())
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
        self.voice_rate.setValue(values["voice_rate"])
        self.voice_pitch.setValue(values["voice_pitch"])
        self.voice_volume.setValue(values["voice_volume"])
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
        self.state.setText("Есть несохранённые изменения" if dirty else "")

    def save(self):
        if self.link.text().strip() and not self.add_module():    # вписал ссылку и сразу «Сохранить»
            self.choose_tab(TABS["modules"])
            return
        values, app = self.draft(), self.app
        new = {key: value for key, value in values.items() if value != self.loaded[key]}
        autostart_changed = "autostart" in new
        old_autostart = bool(self.loaded.get("autostart", True))
        if autostart_changed:
            ok, error = jenna_startup.set_autostart(bool(values["autostart"]))
            if not ok:
                self.state.setText(f"Не удалось изменить автозапуск: {error}")
                self.save_button.setEnabled(True)
                return
        setters = {"size": app.set_size, "chat_only": app.set_chat_only, "animations": app.set_animations,
                   "dance": app.set_dance, "sounds": app.set_sounds, "allow_power": app.set_power,
                   "voice_rate": lambda value: setattr(app.speaker, "rate", value),
                   "voice_pitch": lambda value: setattr(app.speaker, "pitch", value),
                   "voice_volume": lambda value: setattr(app.speaker, "volume", value)}
        for key, value in new.items():
            if key in setters:
                setters[key](value)
            elif key == "city" and not value:
                app.config.pop("city", None)
            else:
                app.config[key] = value

        # Сохраняем голосовые значения и в конфиг, и в активный Speaker.
        # Раньше менялся только Speaker, поэтому self.load() тут же возвращал старые значения.
        voice_values = {
            "voice_rate": int(values["voice_rate"]),
            "voice_pitch": int(values["voice_pitch"]),
            "voice_volume": int(values["voice_volume"]),
        }
        app.config.update(voice_values)
        app.speaker.rate = voice_values["voice_rate"]
        app.speaker.pitch = voice_values["voice_pitch"]
        app.speaker.volume = voice_values["voice_volume"]

        if not save_json(CONFIG_PATH, app.config):
            if autostart_changed:
                jenna_startup.set_autostart(old_autostart)
                app.config["autostart"] = old_autostart
            self.state.setText("Не удалось записать config.json. Проверь права доступа к папке Jenna.")
            self.save_button.setEnabled(True)
            return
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
        layout.addWidget(label("Мои модули", "head"))
        self.module_rows = QVBoxLayout()
        layout.addLayout(self.module_rows)

        layout.addWidget(label("Добавить", "head"))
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
        layout.addWidget(self.link)
        row = QHBoxLayout()
        row.addWidget(self.title, 1)
        row.addWidget(self.kind)
        layout.addLayout(row)
        add = QPushButton("Добавить в список")
        add.setCursor(Qt.PointingHandCursor)
        add.clicked.connect(self.add_module)
        layout.addWidget(add)
        self.module_error = label("", "note")
        layout.addWidget(self.module_error)
        layout.addWidget(label("Ссылка из Яндекс Музыки, Спотифай, Ютуба, Кинопоиска или путь к папке.", "note"))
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
        while self.module_rows.count():
            widget = self.module_rows.takeAt(0).widget()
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
        for title, rows in TIPS:
            layout.addWidget(label(title, "head"))
            grid = QGridLayout()
            grid.setHorizontalSpacing(12)
            grid.setVerticalSpacing(8)
            grid.setColumnMinimumWidth(0, 150)
            grid.setColumnStretch(1, 1)
            for row, (what, result) in enumerate(rows):
                grid.addWidget(label(what), row, 0, Qt.AlignTop)
                grid.addWidget(label(result, "note"), row, 1, Qt.AlignTop)
            layout.addLayout(grid)
        layout.addStretch()
        self.pages.addWidget(tab)

    # ---------- вкладка «Лицензии» ----------
    def build_licenses(self):
        tab, layout = page()
        layout.addWidget(label(
            "Сведения относятся к компонентам, которые подключены в текущем исходном коде. "
            "Лицензии загружаемых моделей и стороннего содержимого действуют отдельно.", "note"))

        layout.addWidget(label("Сторонние библиотеки", "head"))
        entries = (
            ("PySide6 / Qt for Python и Shiboken6 — Community Edition под LGPLv3/GPLv3; также доступна коммерческая лицензия Qt.",
             "https://doc.qt.io/qtforpython-6/commercial/index.html", "Условия Qt for Python"),
            ("PyTorch — BSD-3-Clause для основного проекта; бинарные сборки включают компоненты со своими уведомлениями.",
             "https://github.com/pytorch/pytorch/blob/main/LICENSE", "Лицензия PyTorch"),
            ("Silero TTS V5 CIS Base и V5 CIS Base NoStress — MIT. По умолчанию используется NoStress.",
             "https://github.com/snakers4/silero-models/blob/master/LICENSE_CIS", "Лицензия моделей Silero CIS"),
            ("silero-stress — MIT; используется для расстановки ударений.",
             "https://pypi.org/project/silero-stress/", "Страница пакета и лицензия"),
            ("Vosk API и модель vosk-model-small-ru-0.22 — Apache-2.0; модель речи скачивается отдельно и не входит в исходный архив.",
             "https://github.com/alphacep/vosk-api", "Лицензия Vosk API"),
            ("faster-whisper и CTranslate2 — MIT. Модель small, загружаемая faster-whisper, также опубликована под MIT.",
             "https://github.com/SYSTRAN/faster-whisper/blob/master/LICENSE", "Лицензия faster-whisper"),
            ("sounddevice — MIT; NumPy — BSD-3-Clause. Используются для записи звука и обработки аудиоданных.",
             "https://github.com/spatialaudio/python-sounddevice/blob/master/LICENSE", "Лицензия sounddevice"),
            ("Python 3.10+ и стандартная библиотека Python — PSF License.",
             "https://docs.python.org/3/license.html", "Лицензия Python"),
            ("llama.cpp — MIT; используется как локальный сервер LLM в Windows.",
             "https://github.com/ggml-org/llama.cpp/blob/master/LICENSE", "Лицензия llama.cpp"),
            ("Ollama — MIT, если используется как внешний локальный сервер; в комплект Jenna не входит.",
             "https://github.com/ollama/ollama/blob/main/LICENSE", "Лицензия Ollama"),
            ("pypdf — BSD-3-Clause; необязательная зависимость для чтения PDF.",
             "https://github.com/py-pdf/pypdf/blob/main/LICENSE", "Лицензия pypdf"),
        )
        for description, url, title in entries:
            layout.addWidget(label(description, "note"))
            layout.addWidget(link_label(title, url))
        for title, url in (
            ("Лицензия русской модели Vosk", "https://alphacephei.com/vosk/models"),
            ("Лицензия CTranslate2", "https://github.com/OpenNMT/CTranslate2/blob/master/LICENSE"),
            ("Карточка модели Whisper small", "https://huggingface.co/Systran/faster-whisper-small"),
            ("Лицензия NumPy", "https://github.com/numpy/numpy/blob/main/LICENSE.txt"),
        ):
            layout.addWidget(link_label(title, url))

        layout.addWidget(label("Модели и данные", "head"))
        layout.addWidget(label(
            "Локальные GGUF-модели Gemma 4 скачиваются из отдельных репозиториев Hugging Face. "
            "Их условия не входят в лицензию llama.cpp; перед распространением проверь карточку каждой модели.", "note"))
        for title, url in (
            ("Gemma 4 E2B — карточка модели", "https://huggingface.co/igorls/gemma-4-E2B-it-heretic-GGUF"),
            ("Gemma 4 E4B — карточка модели", "https://huggingface.co/igorls/gemma-4-E4B-it-heretic-GGUF"),
            ("Gemma 4 12B — карточка модели", "https://huggingface.co/igorls/gemma-4-12B-it-heretic-GGUF"),
        ):
            layout.addWidget(link_label(title, url))
        layout.addWidget(label(
            "Погода: MET Norway — данные по CC BY 4.0 / NLOD 2.0, требуется указание источника. "
            "Новости: GDELT; при недоступности — RSS БелТА, Lenta.ru и ТАСС. "
            "Справки: Wikipedia API; тексты Wikipedia распространяются на условиях CC BY-SA 4.0. "
            "Права на публикации RSS принадлежат соответствующим издателям.", "note"))
        for title, url in (
            ("Условия и атрибуция MET Norway", "https://docs.api.met.no/doc/License.html"),
            ("Условия использования GDELT", "https://gdeltproject.org/about.html"),
            ("Условия Wikimedia", "https://foundation.wikimedia.org/wiki/Terms_of_Use"),
        ):
            layout.addWidget(link_label(title, url))

        layout.addWidget(label("Системные компоненты и внешние сервисы", "head"))
        layout.addWidget(label(
            "Резервная озвучка использует Windows SAPI / System.Speech; управление окнами, громкостью, "
            "медиа-клавишами, яркостью и питанием — встроенные Windows API. Эти компоненты не поставляются "
            "отдельными библиотеками в составе проекта.", "note"))
        layout.addWidget(link_label(
            "Документация Microsoft System.Speech", 
            "https://learn.microsoft.com/en-us/dotnet/api/system.speech.synthesis.speechsynthesizer"))
        layout.addWidget(label(
            "Облачные API Anthropic, OpenAI, DeepSeek и другие совместимые endpoint, "
            "используются по настройкам владельца. Тарифы, обработка запросов и правила сервиса определяются "
            "его собственными условиями. Hugging Face служит хостингом некоторых весов моделей; карточка "
            "репозитория не заменяет лицензию самой модели.", "note"))
        layout.addWidget(label(
            "У внешних провайдеров могут быть ограничения по возрасту, стране, тарифу и типу аккаунта. "
            "Используй только сервисы, условиям которых пользователь соответствует.", "note"))
        for title, url in (
            ("Условия Anthropic API", "https://www.anthropic.com/legal/commercial-terms"),
            ("Условия OpenAI API", "https://openai.com/policies/services-agreement/"),
            ("Условия DeepSeek", "https://cdn.deepseek.com/policies/en-US/deepseek-terms-of-use.html"),
            ("Условия Hugging Face", "https://huggingface.co/terms-of-service"),
        ):
            layout.addWidget(link_label(title, url))

        layout.addWidget(label("Лицензия Jenna Community License 1.0", "head"))
        read_button = QPushButton("Прочитать полный текст лицензии")
        read_button.clicked.connect(lambda: show_license(self))
        layout.addWidget(read_button)
        layout.addWidget(label(
            "Оригинальный автор: JDH. Исходный код можно изучать, изменять и распространять бесплатно. "
            "Платное распространение оригинальной или изменённой версии, продажа копий и платный доступ "
            "к сборке запрещены без предварительного письменного разрешения JDH. При распространении "
            "сохраняйте указание авторства и ссылки ниже; изменённые версии обозначайте как изменённые "
            "и не выдавайте за официальную сборку JDH. Полный текст условий находится в LICENSE в корне проекта.",
            "note"))
        layout.addWidget(label("Официальные страницы JDH", "head"))
        layout.addWidget(link_label("Telegram — @jdhjdh000", "https://t.me/jdhjdh000"))
        layout.addWidget(link_label("TikTok — @jdh334352", "https://www.tiktok.com/@jdh334352"))
        layout.addWidget(label(
            "Лицензия Jenna распространяется только на материалы, права на которые принадлежат JDH. "
            "Сторонние библиотеки, модели, голоса, графика и данные могут иметь отдельные условия. "
            "Перед распространением сборки необходимо соблюдать каждую применимую стороннюю лицензию.",
            "note"))
        layout.addWidget(label(
            "При выборе облачной LLM запросы отправляются выбранному провайдеру. Его условия, "
            "политика обработки данных и тарифы применяются отдельно. В локальном режиме запросы идут "
            "на указанный локальный сервер.", "note"))
        layout.addStretch()
        self.pages.addWidget(tab)

    # ---------- открыть и закрыть ----------
    def open_tab(self, tab):
        if not self.isVisible() or not self.dirty():
            self.load()
        self.choose_tab(TABS[tab])
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def closeEvent(self, event):
        if self.dirty() and not self.closing_asked:  # один раз переспросит прямо в окне
            self.closing_asked = True
            self.state.setText("Не сохранено! Закрой ещё раз, чтобы выйти без сохранения.")
            event.ignore()
            return
        super().closeEvent(event)
