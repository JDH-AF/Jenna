# -*- coding: utf-8 -*-
"""Мячик: Дженна подбрасывает и чеканит его, пока он не лопнет.

Всё в точках спрайта, до отражения. Появляется и убирается через меню «Гардероб».
"""
import math
import random
import sys
import time

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QRadialGradient

R = 26.0                             # радиус мяча
LIFE = (25.0, 110.0)                 # через сколько секунд игры он лопнет
LINE = "БЛЯТЬ... Мой мячик..."
SAD_SECONDS = 6.0
SCRAPS_SECONDS = 7.0                 # сколько обрывки лежат на полу
SOUND = "pop.wav"

# позы рук (плечо, локоть, слой), как в jenna_render.POSES
HOLD = {"l": (2.0, -72.0, 1), "r": (6.0, -74.0, 1)}
THROW = {"l": (8.0, -92.0, 1), "r": (12.0, -94.0, 1)}
PUSH_UP = (52.0, -70.0, 1)           # правая рука, когда чеканит
PUSH_DOWN = (14.0, -10.0, 1)
REST = (0.0, 0.0, 0)
# ладонь: точка предплечья в точках спрайта, пока рука опущена
PALM = {"l": (89.0, 252.4), "r": (291.5, 254.2)}


def turned(point, pivot, degrees):
    a = math.radians(degrees)
    x, y = point[0] - pivot[0], point[1] - pivot[1]
    return (pivot[0] + x * math.cos(a) - y * math.sin(a), pivot[1] + x * math.sin(a) + y * math.cos(a))


class Ball:
    def __init__(self, app):
        self.app = app
        self.state = None                # None, "play", "popped"
        self.paused = False
        self.x = self.y = 0.0
        self.spin = 0.0
        self.cry_until = 0.0
        self.scraps = []

    # ---------- что о нём знает остальная программа ----------
    @property
    def active(self):
        return self.state is not None

    @property
    def playing(self):
        return self.state == "play" and not self.paused

    @property
    def sad(self):
        return self.state == "popped" and time.monotonic() - self.popped_at < SAD_SECONDS

    def give(self, now):
        self.state, self.paused = "play", False
        self.pop_left = random.uniform(*LIFE)
        self.trick, self.trick_at, self.next_trick = "toss", now, now + random.uniform(7, 11)
        self.x, self.y = 330.0, -20.0    # прилетает сверху
        self.blend_from, self.blend_at = (self.x, self.y), now
        self.phase, self.cry_until, self.scraps = 0.0, 0.0, []

    def take(self):
        self.state = None
        self.cry_until = 0.0
        self.app.last_paint = 0.0

    # ---------- руки и глаза ----------
    def arms(self):
        """Поза на этот кадр или None: руками она сейчас занята другим."""
        if not self.playing:
            return None
        if self.trick == "toss":
            up = self.phase < 0.35                      # замах и бросок
            k = math.sin(math.pi * self.phase / 0.35) if up else 0.0
            return {s: tuple(a + (b - a) * k for a, b in zip(HOLD[s], THROW[s])) for s in "lr"}
        k = math.sin(math.pi * self.phase)              # 0 наверху, 1 когда мяч у пола
        hand = tuple(a + (b - a) * min(1.0, k * 2.2) for a, b in zip(PUSH_UP, PUSH_DOWN))
        return {"l": REST, "r": hand}

    def gaze(self):
        """Куда смотреть: -1..1 по обеим осям (в координатах спрайта) или None."""
        if self.state is None or self.paused or (self.state == "popped" and not self.sad):
            return None
        nx, ny = self.app.character.neck
        if self.state == "popped":
            return (0.2, 1.0)
        return (max(-1.0, min(1.0, (self.x - nx) / 110.0)), max(-1.0, min(1.0, (self.y - ny) / 150.0)))

    def palm(self, side):
        """Где сейчас ладонь: по тем же углам, какими рисуется рука."""
        layers = {(l.kind, l.side): l for l in self.app.character.layers if l.kind in ("arm", "forearm")}
        sign = 1 if side == "l" else -1
        shoulder, elbow = self.app.arms[side][:2]
        point = turned(PALM[side], layers["forearm", side].pivot, sign * elbow)
        return turned(point, layers["arm", side].pivot, sign * shoulder)

    # ---------- каждый кадр ----------
    def tick(self, now, dt):
        if self.state is None:
            return
        app = self.app
        if self.state == "popped":
            self.fall_scraps(dt)
            if self.cry_at and now >= self.cry_at:
                self.cry(now)
            if now - self.popped_at > SCRAPS_SECONDS:
                self.take()
            return
        paused = bool(app.dragging or app.falling or app.pulled or app.replying or app.talking or app.speaking
                      or now < app.pet_until or now < app.arm_until or now < app.alarm_until)
        if paused != self.paused:
            self.paused = paused
            self.blend_from, self.blend_at = (self.x, self.y), now
            self.trick_at, self.phase = now, 0.0
        floor = app.character.feet - R
        hit = False
        if paused:                                   # пока занята, лежит рядом на полу
            x, y = 320.0, floor
        else:
            self.pop_left -= dt
            if now >= self.next_trick:
                self.trick = "dribble" if self.trick == "toss" else "toss"
                self.next_trick = now + random.uniform(7, 11)
                self.blend_from, self.blend_at = (self.x, self.y), now
                self.trick_at = now
            period = 1.25 if self.trick == "toss" else 0.75
            phase = ((now - self.trick_at) % period) / period
            hit = phase < self.phase and now - self.blend_at > 0.5       # мяч вернулся в руки
            self.phase = phase
            if self.trick == "toss":
                (lx, ly), (rx, ry) = self.palm("l"), self.palm("r")
                x, y = (lx + rx) / 2, (ly + ry) / 2 - 8.0
                if phase >= 0.25:                    # летит вверх и обратно
                    t = (phase - 0.25) / 0.75
                    y -= 4.0 * t * (1.0 - t) * 115.0
                    self.spin += dt * 260.0
            else:
                px, py = self.palm("r")
                x = px + 14.0
                top = py + R * 0.7
                y = top + (floor - top) * math.sin(math.pi * phase)
                self.spin += dt * 380.0
        k = min(1.0, (now - self.blend_at) / 0.35)
        k = k * k * (3 - 2 * k)
        self.x = self.blend_from[0] + (x - self.blend_from[0]) * k
        self.y = self.blend_from[1] + (y - self.blend_from[1]) * k
        if hit and self.pop_left <= 0:
            self.pop(now)

    def pop(self, now):
        self.state, self.popped_at, self.cry_at = "popped", now, now + 0.7
        self.scraps = []
        for i in range(11):
            angle = i / 11 * math.tau + random.uniform(-0.2, 0.2)
            speed = random.uniform(120, 330)
            self.scraps.append([self.x, self.y, math.cos(angle) * speed, math.sin(angle) * speed - 90,
                                random.uniform(0, 360), random.uniform(-500, 500), i % 3])
        if self.app.config.get("sounds", True):
            self.play_pop()

    def play_pop(self):
        path = self.app.voice_of_feelings.folder / SOUND
        if sys.platform == "win32" and path.exists():
            import winsound
            winsound.PlaySound(str(path), winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)

    def cry(self, now):
        app = self.app
        if app.replying or app.speaking:             # договорит и скажет
            return
        self.cry_at = 0.0
        self.cry_until = now + 4.0                   # надпись видна и без голоса
        app.reactions.free_at = now + 5.0
        if not app.config.get("chat_only"):
            app.say(LINE.capitalize(), lambda: app.set_talking(True))

    def fall_scraps(self, dt):
        floor = self.app.character.feet - 4.0
        for s in self.scraps:
            if s[1] >= floor and s[3] >= 0:
                s[1], s[2], s[3], s[5] = floor, 0.0, 0.0, 0.0
                continue
            s[3] += 900.0 * dt
            s[2] *= max(0.0, 1.0 - 1.6 * dt)
            s[0] = max(-60.0, min(440.0, s[0] + s[2] * dt))
            s[1] += s[3] * dt
            s[4] += s[5] * dt

    # ---------- рисование ----------
    def paint(self, p, mirrored):
        if self.state is None:
            return
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        if mirrored:
            p.translate(self.app.character.size[0], 0)
            p.scale(-1.0, 1.0)
        if self.state == "play":
            self.paint_ball(p)
        else:
            self.paint_scraps(p)
        p.restore()

    def paint_ball(self, p):
        p.translate(self.x, self.y)
        circle = QRectF(-R, -R, 2 * R, 2 * R)
        p.save()
        p.rotate(self.spin)
        p.setPen(Qt.NoPen)
        for i, color in enumerate(("#ff7a1a", "#fff1e6", "#2b2026", "#ff7a1a", "#fff1e6", "#2b2026")):
            p.setBrush(QColor(color))
            p.drawPie(circle, i * 60 * 16, 60 * 16)
        p.setBrush(QColor("#fff1e6"))
        p.drawEllipse(QPointF(0, 0), R * 0.22, R * 0.22)
        p.restore()
        light = QRadialGradient(-R * 0.35, -R * 0.4, R * 1.5)        # объём: блик и тень
        light.setColorAt(0.0, QColor(255, 255, 255, 120))
        light.setColorAt(0.35, QColor(255, 255, 255, 0))
        light.setColorAt(1.0, QColor(40, 5, 20, 120))
        p.setBrush(light)
        p.setPen(QPen(QColor("#1d1216"), 2.0))
        p.drawEllipse(circle)

    def paint_scraps(self, p):
        age = time.monotonic() - self.popped_at
        p.setOpacity(max(0.0, min(1.0, SCRAPS_SECONDS - age)))
        colors = ("#ff7a1a", "#fff1e6", "#2b2026")
        for x, y, _, _, angle, _, color in self.scraps:
            p.save()
            p.translate(x, y)
            p.rotate(angle)
            scrap = QPainterPath(QPointF(-11, 3))
            scrap.quadTo(QPointF(-2, -11), QPointF(12, -2))
            scrap.quadTo(QPointF(3, 0), QPointF(5, 7))
            scrap.closeSubpath()
            p.setPen(QPen(QColor("#1d1216"), 1.4))
            p.setBrush(QColor(colors[color]))
            p.drawPath(scrap)
            p.restore()
