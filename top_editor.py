# -*- coding: utf-8 -*-
"""Отладка верхов: двигать и масштабировать спрайты. Настройки пишутся в top_settings.json.
Файлы персонажа не меняются."""
import json
import sys
from pathlib import Path

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QDoubleSpinBox, QFormLayout,
                               QHBoxLayout, QLabel, QListWidget, QMessageBox, QPushButton,
                               QSlider, QVBoxLayout, QWidget)

import jenna_render as R

ROOT = Path(__file__).resolve().parent
FOLDER = ROOT / "character"
SAVE = ROOT / "top_settings.json"
PARTS = ["torso", "breasts", "neck_base", "shoulder_l", "shoulder_r", "collar",
         "arm_l", "arm_r", "forearm_l", "forearm_r"]
FIT = ("dx", "dy", "sx", "sy", "cut", "keep", "top_w", "depth")
ZERO = {"dx": 0.0, "dy": 0.0, "sx": 1.0, "sy": 1.0, "cut": 0.0, "keep": 0.0, "top_w": 1.0, "depth": 0.4,
        "visible": None, "z": 0, "file": None}
POSE = dict(t=0, spring=(0, 0), chest=(0, 0), eye_l=1, eye_r=1, gaze=(0, 0), mouth=0)


class Editor:
    """Показывает настройки через ту же отрисовку, что и у самой Дженны."""

    def __init__(self):
        self.c = R.Character(FOLDER)
        self.tops = self.c.wardrobe["top"]["items"]
        self.base = {key: dict(item.get("layers", {})) for key, item in self.tops.items()}
        self.data = self.from_character()
        if SAVE.exists():                                  # свои настройки важнее встроенных
            saved = json.loads(SAVE.read_text(encoding="utf-8")).get("tops", {})
            self.data.update({k: v for k, v in saved.items() if k in self.tops})

    def from_character(self):
        """Что уже записано в character.json."""
        data = {}
        for top, layers in self.base.items():
            for name, entry in layers.items():
                values = dict((entry or {}).get("fit", {}))
                if entry and entry.get("z"):
                    values["z"] = entry["z"]
                if values:
                    data.setdefault(top, {})[name] = values
        return data

    def get(self, top, name):
        return dict(ZERO, **self.data.get(top, {}).get(name, {}))

    def set(self, top, name, **values):
        entry = dict(self.get(top, name), **values)
        entry = {k: v for k, v in entry.items() if v != ZERO[k]}
        if entry:
            self.data.setdefault(top, {})[name] = entry
        else:
            self.data.get(top, {}).pop(name, None)

    def layer(self, name):
        return next(l for l in self.c.order if l.name == name)

    def dress(self, top, skirt):
        layers = dict(self.base[top])
        for layer in self.c.order:
            if layer.name not in PARTS:
                continue
            s = self.get(top, layer.name)
            entry = layers.get(layer.name, {})
            hidden = entry is None
            if s["visible"] is False or (hidden and not s["visible"]):
                layers[layer.name] = None
                continue
            entry = {k: v for k, v in (entry or {}).items() if k not in ("fit", "z")}
            if s["file"]:
                entry["file"] = entry["tucked"] = s["file"]
            entry["fit"] = {k: s[k] for k in FIT if s[k] != ZERO[k]}
            entry["z"] = s["z"]
            layers[layer.name] = entry
        self.tops[top]["layers"] = layers
        self.c.wear({"top": top, "scarf": "none", "skirt": "pleated" if skirt else "none"})

    def save(self):
        SAVE.write_text(json.dumps({"version": 2, "tops": self.data}, ensure_ascii=False, indent=1),
                        encoding="utf-8")


class View(QWidget):
    def __init__(self, window):
        super().__init__()
        self.window_, self.zoom, self.pan, self.last = window, 2.5, QPointF(0, 0), None
        self.setMinimumSize(620, 700)
        self.setFocusPolicy(Qt.StrongFocus)

    def origin(self):
        return QPointF(self.width() / 2 - 190 * self.zoom, 20 - 60 * self.zoom) + self.pan

    def paintEvent(self, event):
        w, e = self.window_, self.window_.editor
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(120, 160, 130))
        p.translate(self.origin())
        p.scale(self.zoom, self.zoom)
        e.dress(w.top(), w.skirt.isChecked())
        p.save()
        e.c.paint(p, POSE)
        p.restore()
        if w.ghost.value():                                # образец: обычная футболка
            e.dress("shirt", w.skirt.isChecked())
            picture = QPixmap(self.size() * self.devicePixelRatioF())
            picture.setDevicePixelRatio(self.devicePixelRatioF())
            picture.fill(Qt.transparent)
            q = QPainter(picture)
            q.translate(self.origin())
            q.scale(self.zoom, self.zoom)
            e.c.paint(q, POSE)
            q.end()
            p.save()
            p.resetTransform()
            p.setOpacity(w.ghost.value() / 100)
            p.drawPixmap(0, 0, picture)
            p.restore()
            e.dress(w.top(), w.skirt.isChecked())
        layer = e.layer(w.part())
        if layer.shown and w.frame.isChecked():
            p.setPen(QPen(QColor(255, 230, 0), 0, Qt.DashLine))
            p.drawRect(int(layer.x), int(layer.y), int(layer.w), int(layer.h))

    def mousePressEvent(self, event):
        self.last = event.position()
        self.setFocus()

    def mouseMoveEvent(self, event):
        if self.last is None:
            return
        step, self.last = event.position() - self.last, event.position()
        if event.buttons() & Qt.LeftButton:
            self.window_.nudge(step.x() / self.zoom, step.y() / self.zoom)
        else:                                              # правая или средняя: двигать вид
            self.pan += step
            self.update()

    def mouseReleaseEvent(self, event):
        self.last = None

    def wheelEvent(self, event):
        up = event.angleDelta().y() > 0
        if event.modifiers() & Qt.ControlModifier:
            self.window_.grow(1.01 if up else 1 / 1.01)
        else:
            self.zoom = max(1.0, min(10.0, self.zoom * (1.15 if up else 1 / 1.15)))
            self.update()

    def keyPressEvent(self, event):
        step = 5.0 if event.modifiers() & Qt.ShiftModifier else 0.5
        moves = {Qt.Key_Left: (-step, 0), Qt.Key_Right: (step, 0),
                 Qt.Key_Up: (0, -step), Qt.Key_Down: (0, step)}
        if event.key() in moves:
            self.window_.nudge(*moves[event.key()])


class Window(QWidget):
    def __init__(self):
        super().__init__()
        self.editor, self.dirty, self.loading = Editor(), False, False
        self.setWindowTitle("Дженна: отладка верхов")
        self.tops = QComboBox()
        for key, item in self.editor.tops.items():
            self.tops.addItem(item["title"], key)
        self.parts = QListWidget()
        self.parts.addItems(PARTS)
        self.parts.setCurrentRow(0)
        self.visible = QCheckBox("слой виден")
        self.sprite = QComboBox()
        self.sprite.addItem("как обычно", None)
        for path in sorted(FOLDER.rglob("*.png")):
            name = path.relative_to(FOLDER).as_posix()
            self.sprite.addItem(name, name)
        self.spins = {}
        form = QFormLayout()
        for key, title, low, high, step in (("dx", "сдвиг X", -300, 300, 0.5), ("dy", "сдвиг Y", -300, 300, 0.5),
                                            ("sx", "ширина", 0.2, 3, 0.01), ("sy", "высота", 0.2, 3, 0.01),
                                            ("cut", "обрезать сверху", 0, 200, 1),
                                            ("keep", "оставить середину", 0, 1, 0.05),
                                            ("top_w", "ширина верха", 0.2, 2, 0.01),
                                            ("depth", "глубина сужения", 0.05, 1, 0.05),
                                            ("z", "порядок (+ ближе)", -30, 30, 1)):
            spin = QDoubleSpinBox()
            spin.setRange(low, high)
            spin.setSingleStep(step)
            spin.setDecimals(0 if key == "z" else 3)
            spin.valueChanged.connect(self.edited)
            self.spins[key] = spin
            form.addRow(title, spin)
        self.lock = QCheckBox("ширина и высота вместе")
        self.lock.setChecked(True)
        self.skirt = QCheckBox("с юбкой (заправленный вариант)")
        self.frame = QCheckBox("рамка выбранного слоя")
        self.frame.setChecked(True)
        self.ghost = QSlider(Qt.Horizontal)
        self.ghost.setRange(0, 100)
        self.view = View(self)

        side = QVBoxLayout()
        for widget in (QLabel("Верх"), self.tops, QLabel("Слой"), self.parts, self.visible,
                       QLabel("Спрайт"), self.sprite):
            side.addWidget(widget)
        side.addLayout(form)
        side.addWidget(self.lock)
        for title, action in (("Сбросить слой", self.reset_part), ("Сбросить весь верх", self.reset_top),
                              ("Сохранить (Ctrl+S)", self.save)):
            button = QPushButton(title)
            button.clicked.connect(action)
            if title.startswith("Сохранить"):
                button.setShortcut("Ctrl+S")
            side.addWidget(button)
        for widget in (self.skirt, self.frame, QLabel("Призрак футболки для сравнения"), self.ghost,
                       QLabel("ЛКМ: двигать слой. Стрелки: 0.5 (с Shift 5).\n"
                              "Колесо: приблизить. Ctrl+колесо: размер слоя.\nПКМ: двигать вид.")):
            side.addWidget(widget)
        panel = QWidget()
        panel.setLayout(side)
        panel.setFixedWidth(300)
        layout = QHBoxLayout(self)
        layout.addWidget(panel)
        layout.addWidget(self.view, 1)

        self.tops.currentIndexChanged.connect(self.show_values)
        self.parts.currentRowChanged.connect(self.show_values)
        self.visible.clicked.connect(lambda on: self.change(visible=on))
        self.sprite.activated.connect(lambda i: self.change(file=self.sprite.itemData(i)))
        for box in (self.skirt, self.frame):
            box.toggled.connect(self.view.update)
        self.ghost.valueChanged.connect(self.view.update)
        self.show_values()

    def top(self):
        return self.tops.currentData()

    def part(self):
        return self.parts.currentItem().text()

    def show_values(self):
        self.loading = True
        s = self.editor.get(self.top(), self.part())
        for key, spin in self.spins.items():
            spin.setValue(s[key])
        self.editor.dress(self.top(), self.skirt.isChecked())
        self.visible.setChecked(self.editor.layer(self.part()).shown)
        self.sprite.setCurrentIndex(max(0, self.sprite.findData(s["file"])))
        self.loading = False
        self.view.update()

    def change(self, **values):
        self.editor.set(self.top(), self.part(), **values)
        self.dirty = True
        self.show_values()

    def edited(self):
        if self.loading:
            return
        values = {k: round(spin.value(), 3) for k, spin in self.spins.items()}
        values["z"] = int(values["z"])
        old = self.editor.get(self.top(), self.part())
        if self.lock.isChecked():
            for a, b in (("sx", "sy"), ("sy", "sx")):
                if values[a] != old[a]:
                    values[b] = round(old[b] * values[a] / old[a], 3)
                    break
        self.change(**values)

    def nudge(self, dx, dy):
        s = self.editor.get(self.top(), self.part())
        self.change(dx=round(s["dx"] + dx, 2), dy=round(s["dy"] + dy, 2))

    def grow(self, factor):
        s = self.editor.get(self.top(), self.part())
        self.change(sx=round(s["sx"] * factor, 3), sy=round(s["sy"] * factor, 3))

    def reset_part(self):
        self.editor.data.get(self.top(), {}).pop(self.part(), None)
        self.dirty = True
        self.show_values()

    def reset_top(self):
        self.editor.data.pop(self.top(), None)
        self.dirty = True
        self.show_values()

    def save(self):
        self.editor.save()
        self.dirty = False
        self.setWindowTitle("Дженна: отладка верхов (сохранено в top_settings.json)")

    def closeEvent(self, event):
        if self.dirty:
            answer = QMessageBox.question(self, "Выход", "Сохранить изменения?",
                                          QMessageBox.Yes | QMessageBox.No | QMessageBox.Cancel)
            if answer == QMessageBox.Cancel:
                event.ignore()
                return
            if answer == QMessageBox.Yes:
                self.save()


if __name__ == "__main__":
    app = QApplication(sys.argv)
    window = Window()
    window.resize(980, 920)
    window.show()
    sys.exit(app.exec())
