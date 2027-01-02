# -*- coding: utf-8 -*-
"""Приветствие при самом первом запуске: имя, город, страна, разрешения и главное о Дженне."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QCheckBox, QComboBox, QLabel, QLineEdit, QPushButton,
                               QVBoxLayout, QWizard, QWizardPage)

from jenna_license import show_license

import jenna_extra

HELLO = "Привет, я Дженна! Давай помогу тебе меня настроить."
TIPS = ("<b>Как звать:</b> скажи «Дженна» и команду, например «Дженна, открой ютуб».<br>"
        "<b>Чтобы замолчала:</b> «стоп».<br>"
        "<b>Мышь:</b> двойной щелчок открывает чат, правый щелчок открывает меню.<br>"
        "<b>Клавиатура:</b> Alt + J открывает чат из любой программы.<br>"
        "<b>Что умею:</b> открывать и закрывать программы, работать с файлами, менять громкость и яркость, "
        "говорить погоду и новости, ставить таймер.<br>"
        "<b>Музыка и кино:</b> добавь ссылку в меню → Модули.<br><br>"
        "Распознавание голоса и локальная модель работают на твоём компьютере. Интернет нужен для погоды, "
        "новостей, Википедии, первых загрузок и облачной модели, если ты её подключишь.")


def page(title, *widgets):
    result = QWizardPage()
    result.setTitle(title)
    layout = QVBoxLayout(result)
    for widget in widgets:
        if isinstance(widget, str):
            widget = QLabel(widget)
            widget.setWordWrap(True)
        layout.addWidget(widget)
    return result


def ask(config):
    """Показывает мастер. Возвращает ответы или None, если окно закрыли."""
    wizard = QWizard()
    wizard.setWindowTitle("Дженна: первая настройка")
    wizard.setWizardStyle(QWizard.ModernStyle)
    wizard.setWindowFlag(Qt.WindowStaysOnTopHint)
    wizard.setOption(QWizard.NoBackButtonOnStartPage)
    for button, text in ((QWizard.NextButton, "Дальше"), (QWizard.BackButton, "Назад"),
                         (QWizard.FinishButton, "Готово"), (QWizard.CancelButton, "Пропустить")):
        wizard.setButtonText(button, text)

    name = QLineEdit(config.get("user_name", ""))
    city = QLineEdit(config.get("city", jenna_extra.DEFAULT_CITY))
    country = QComboBox()
    country.addItems([entry[1] for entry in jenna_extra.COUNTRIES])
    country.setCurrentText(config.get("country", jenna_extra.DEFAULT_COUNTRY))
    scan = QCheckBox("Посмотреть, какие игры и программы установлены, чтобы лучше понимать их названия")
    scan.setChecked(True)
    power = QCheckBox("Выключать и перезагружать компьютер по моей просьбе (15 секунд на отмену)")
    power.setChecked(bool(config.get("allow_power")))
    autostart = QCheckBox("Запускать Дженну автоматически при включении компьютера")
    autostart.setChecked(bool(config.get("autostart", True)))

    wizard.addPage(page(HELLO, "Как тебя зовут?", name, "Твой город (для погоды):", city,
                        "Твоя страна (для новостей):", country))
    wizard.addPage(page("Что мне можно", scan, power, autostart,
                        "Автозапуск можно отключить позже в настройках. "
                        "Список программ хранится в файле aliases.json."))
    terms = QCheckBox("Я прочитал(а) и принимаю условия Jenna Community License 1.0")
    terms.setChecked(False)
    read_license = QPushButton("Прочитать лицензию")
    read_license.clicked.connect(lambda: show_license(wizard))
    final_page = page("Условия использования", TIPS, read_license, terms,
                      "Для продолжения необходимо принять лицензию. Если вы не согласны, закройте это окно.")
    wizard.addPage(final_page)
    finish_button = wizard.button(QWizard.FinishButton)
    finish_button.setEnabled(False)
    terms.toggled.connect(finish_button.setEnabled)
    wizard.resize(560, 480)
    if not wizard.exec() or not terms.isChecked():
        return None
    return {"user_name": name.text().strip()[:30], "city": city.text().strip()[:40],
            "country": country.currentText(), "scan": scan.isChecked(), "allow_power": power.isChecked(),
            "autostart": autostart.isChecked(), "license_accepted": True}
