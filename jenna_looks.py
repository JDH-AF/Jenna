# -*- coding: utf-8 -*-
"""Переодевание: просьбы словами, анимация смены одежды и короткие звуки."""
import math
import random
import re
import sys
import time

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath

CHANGE_SECONDS = 0.8

# вещь -> (раздел, надеть, снять, ответ при «надень», ответ при «сними»)
THINGS = [("шарф", "scarf", "orange", "none", "Замоталась.", "Сняла шарф."),
          ("шапк|колпак", "hat", "santa", "none", "Надела.", "Сняла шапку."),
          ("юбк", "skirt", "pleated", "none", "Надела юбку.", "Сняла юбку."),
          ("чулк|гольф|кед|кроссовк|обувь", "legs", "stockings", "bare", "Обулась.", "Хожу босиком."),
          ("колготк|сетк", "legs", "fishnet", "bare", "Вот так.", "Хожу босиком.")]


def command(text):
    """{"look": "standard"|"underwear", "say"} или {"items": {раздел: вещь}, "say"}; None — не про одежду."""
    s = " ".join(re.findall(r"[а-яa-z]+", str(text).lower().replace("ё", "е")))
    s = re.sub(r"^(?:(?:дженна|ну|а|пожалуйста) )+|(?: пожалуйста)$", "", s)
    if len(s) > 50:
        return None
    if re.fullmatch(r"разденься|сними (?:с себя )?(?:все|одежду)(?: лишнее)?", s):
        return {"look": "underwear", "say": "До белья и не дальше."}
    if re.fullmatch(r"оденься(?: обратно| нормально)?", s):
        return {"look": "standard", "say": "Оделась."}
    m = re.fullmatch(r"(надень|накинь|обуй|сними|убери|разуй) (?:свой |свою |свои )?([а-я]+)", s)
    if m:
        off = m.group(1) in ("сними", "убери", "разуй")
        for pattern, slot, on, without, said_on, said_off in THINGS:
            if re.match(rf"(?:{pattern})", m.group(2)):
                return {"items": {slot: without if off else on}, "say": said_off if off else said_on}
    if s in ("разуйся", "обуйся"):
        return {"items": {"legs": "bare" if s == "разуйся" else "stockings"},
                "say": "Хожу босиком." if s == "разуйся" else "Обулась."}
    return None


def paint_change(p, character, pose, before, progress, scale, pad):
    """Снизу вверх идёт светлая полоса: под ней новая одежда, над ней прежняя; следом искры."""
    progress = max(0.0, min(1.0, progress))
    eased = progress * progress * (3 - 2 * progress)
    width, height = character.size
    line = height + 40 - (height + 80) * eased
    p.save()
    p.setClipRect(QRectF(-pad.x(), line, width + 2 * pad.x(), height - line + 60), Qt.IntersectClip)
    character.paint(p, pose)
    p.restore()
    p.save()
    p.setClipRect(QRectF(-pad.x(), -pad.y() - 20, width + 2 * pad.x(), line + pad.y() + 20), Qt.IntersectClip)
    p.resetTransform()
    p.drawPixmap(0, 0, before)
    p.restore()
    p.save()
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(Qt.NoPen)
    fade = math.sin(math.pi * progress)
    middle = width / 2
    glow = QLinearGradient(middle - 150, 0, middle + 150, 0)
    for stop, alpha in ((0.0, 0), (0.5, int(230 * fade)), (1.0, 0)):
        glow.setColorAt(stop, QColor(255, 214, 160, alpha))
    p.setBrush(glow)
    p.drawRoundedRect(QRectF(middle - 150, line - 2, 300, 4), 2, 2)
    for i in range(22):                       # искры: места постоянные, чтобы не мельтешили
        x = middle + math.sin(i * 12.9) * 130
        y = line + math.sin(i * 7.3) * 26 + (i % 5) * 7
        size = (2.0 + (i % 4) * 1.4) * fade * (0.6 + 0.4 * math.sin(progress * 14 + i))
        if size <= 0.3:
            continue
        star = QPainterPath(QPointF(x, y - size * 2))
        for dx, dy in ((size * 2, 0), (0, size * 2), (-size * 2, 0), (0, -size * 2)):
            star.quadTo(QPointF(x, y), QPointF(x + dx, y + dy))
        p.fillPath(star, QColor(255, 240, 205, int(255 * fade)))
    p.restore()


class Sounds:
    """Короткие «ой» и «ах»: WAV из character/sounds. envelope даёт громкость по кусочкам для рта."""
    NAMES = ("ah", "oh")
    PAUSE = 1.2                                      # не чаще, чем раз в столько секунд

    def __init__(self, folder, envelope=None, step=0.05):
        self.folder, self.envelope, self.step = folder, envelope, step
        self.last, self.sound = -10.0, None          # что звучит: (начало, громкости)

    def choose(self):
        files = [self.folder / f"{name}.wav" for name in self.NAMES]
        files = [f for f in files if f.exists()]
        return random.choice(files) if files else None

    def play(self, now=None):
        """Любой из двух звуков: и когда гладят, и когда падает."""
        now = time.monotonic() if now is None else now
        path = self.choose()
        if path is None or now - self.last < self.PAUSE:
            return False
        self.last = now
        loud = self.envelope(path) if self.envelope else None
        self.start(path)
        self.sound = (now, loud) if loud else None
        return True

    def level(self, now=None):
        """Насколько открыт рот: 0..1; None — сейчас ничего не звучит."""
        if self.sound is None:
            return None
        start, loud = self.sound
        index = int(((time.monotonic() if now is None else now) - start) / self.step)
        if not 0 <= index < len(loud):
            self.sound = None
            return None
        return loud[index]

    def start(self, path):
        if sys.platform != "win32":
            return
        import winsound
        winsound.PlaySound(str(path), winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)
