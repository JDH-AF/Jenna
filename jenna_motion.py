"""Жизнь персонажа на экране: кадр анимации, руки, мышь, перенос и падение."""

import math
import random
import sys
import time

from PySide6.QtCore import Qt
from PySide6.QtGui import QCursor, QGuiApplication, QPainter, QPixmap

import jenna_anim
import jenna_ball
import jenna_looks
from jenna_render import POSES, REST
from jenna_listen import FOLLOW_SECONDS
from jenna_ui import GRAVITY, PAD, PAD_TOP, PAD_X, SIDE_MARGIN, work_area
from jenna_actions import TO_DELETE
from jenna_config import voice_log


# Зоны в пикселях спрайта (x1, y1, x2, y2). Если хватает не там, поправь числа.
HEAD_ZONE = (126, 12, 250, 105)
PET_STROKE = 20          # короче этого (в точках спрайта) взмах не считается
PET_STROKES = 4          # туда-сюда два раза
LIMB_ZONES = ((70, 130, 128, 300), (242, 130, 300, 300),   # руки
              (90, 330, 320, 635))                          # ноги


def button_held():
    """Нажата ли левая кнопка на самом деле: событие об отпускании иногда теряется."""
    if sys.platform == "win32":
        import ctypes
        user = ctypes.windll.user32
        key = 0x02 if user.GetSystemMetrics(23) else 0x01       # кнопки могут быть поменяны местами
        return bool(user.GetAsyncKeyState(key) & 0x8000)
    return bool(QGuiApplication.mouseButtons() & Qt.LeftButton)


class Motion:
    """Часть JennaApp: жизнь персонажа на экране: кадр анимации, руки, мышь, перенос и падение."""

    def position(self):
        return self.window.x() + round(PAD_X * self.scale), self.window.y() + round(PAD_TOP * self.scale)   # угол спрайта

    def move_window(self, x, y):
        self.window.move(int(round(x)) - round(PAD_X * self.scale), int(round(y)) - round(PAD_TOP * self.scale))

    def floor_y(self, x, y):
        """Самое низкое положение окна: подошвы на верхней кромке панели задач."""
        width, height = self.canvas_size
        return work_area(self.window, int(x), int(y), width, height)[3] - self.feet

    @staticmethod
    def clamp(v, lo, hi):
        return max(lo, min(hi, v))

    def update_mirror(self):
        """Наклоняет голову к середине экрана."""
        if self.dragging or self.falling or self.pulled:
            return                            # пока несут, не переворачивается
        x, y = self.position()
        left, _, right, _ = work_area(self.window, x, y, *self.canvas_size)
        share = (x + self.canvas_size[0] / 2 - left) / max(1, right - left)
        # у самой середины остаётся как была, чтобы не мигала
        mirrored = True if share < 0.45 else False if share > 0.55 else self.mirrored
        if mirrored != self.mirrored:
            self.mirrored, self.last_paint = mirrored, 0.0

    def make_pose(self, now):
        return {"t": now - getattr(self, "started_at", now), "spring": (0.0, 0.0), "chest": (0.0, 0.0),
                "eye_l": 1.0, "eye_r": 1.0, "gaze": (0.0, 0.0), "mouth": 0.0, "pull": {}, "right_eye": (0, 0),
                "mirror": getattr(self, "mirrored", False)}

    def update_gaze(self, dt):
        cursor = QCursor.pos()
        x, y = self.position()
        nx, ny = (v * self.scale for v in self.character.neck)
        goal = (self.clamp((cursor.x() - x - nx) / 150.0, -1.0, 1.0),
                self.clamp((cursor.y() - y - ny + 40 * self.scale) / 150.0, -1.0, 1.0))
        watch = self.ball.gaze()
        if watch:                               # следит за мячиком
            goal = (-watch[0] if self.mirrored else watch[0], watch[1])
        elif self.gaze_override:                # думает или поглядывает в сторону
            goal = ((self.gaze_override[0] - 3) / 3.0, (self.gaze_override[1] - 2) / 2.0)
        k = 1.0 - math.exp(-dt / 0.05)
        for i in (0, 1):
            self.gaze[i] += (goal[i] - self.gaze[i]) * k

    def animate(self):
        now = time.monotonic()
        self.step_physics()
        dt = self.frame_dt
        if not self.blinking and now >= self.next_blink_at:
            self.blinking = True
            self.blink_started = now
        squint = now < self.pet_until
        if squint:
            self.feel(chain=True)               # пока гладят, звуки идут друг за другом
        self.ring_timers(now)
        listening = self.animate_extras(now)
        wink = listening or now < self.wink_until       # слушает: один глаз прикрыт
        lids = 1.0
        if self.blinking:
            phase = (now - self.blink_started) / 0.17
            lids = abs(phase * 2 - 1)
            if phase >= 1:
                self.blinking, lids = False, 1.0
                if self.blinks_left > 0:
                    self.blinks_left, self.next_blink_at = self.blinks_left - 1, now + 0.12
                else:
                    self.next_blink_at = now + random.uniform(*self.blink_range)
        goals = [0.0, 0.0] if squint else [lids, 0.0 if wink else lids]
        for i in (0, 1):
            # моргание идёт по своей кривой, жмурки и подмигивание — плавно
            k = 1.0 if self.blinking else 1.0 - math.exp(-dt / 0.045)
            self.eye_open[i] += (goals[i] - self.eye_open[i]) * k
        mouth = 0.0
        if self.talking:
            # с озвучкой рот идёт за звуком, без неё — за печатающимся текстом
            level = self.speaker.level(now) if self.speaking else None
            if level is None:
                t = now - self.talk_started
                level = max(0.08, abs(math.sin(t * 11.0)) * (0.65 + 0.35 * math.sin(t * 4.3)))
            mouth = level
        felt = self.voice_of_feelings.level(now)
        if felt is not None:
            mouth = max(mouth, felt)          # ойкает: рот открывается по звуку
        self.mouth = mouth
        self.update_gaze(dt)
        self.update_pull(dt)
        self.update_mirror()
        self.ball.tick(now, dt)
        self.reactions.tick(now, dt)

        if not self.window.isVisible():
            return                              # спряталась: не рисуем
        busy = bool(self.talking or self.replying or self.speaking or listening or squint or self.dragging
                    or self.falling or self.pulled or self.change or now < self.arm_until)
        music = self.config.get("dance", True) and not self.speaking and felt is None
        self.animator.hear(self.sound_meter.level() if music else 0.0, dt)
        busy = busy or self.ball.playing or self.ball.sad or self.recognizing
        if now < self.dance_until and not busy:     # просили потанцевать
            self.dance_until = 0.0
            self.animator.play("dance", now)
        self.act, swap = self.animator.frame(now, busy, self.current_look().get("skirt", "none") != "none",
                                              self.config.get("animations", True))
        if swap:
            worn = self.current_look().get("glasses")
            self.set_look({"glasses": "none" if worn == "on" else "on"}, animate=False)
        gesturing = self.update_arms(now, dt) or bool(self.act)
        # голова, корпус и веки: при смене действия перетекают, а не прыгают
        target = {key: self.act.get(key, rest) for key, rest in jenna_anim.CALM.items()}
        if self.ball.sad:                       # повесила нос
            target.update(tilt=7.0, drop=5.0, lids=0.55)
        source = "sad" if self.ball.sad else self.animator.name if self.act else None
        woke = self.blend.source == "doze" and source != "doze"
        body = self.blend.step(source, target, now)
        if woke:                                # проснулась: пару раз моргает
            self.next_blink_at, self.blinks_left = now + jenna_anim.WAKE_SECONDS * 0.7, 1
        gesturing = gesturing or self.blend.active
        changing = self.change is not None
        if changing and now - self.change[1] >= jenna_looks.CHANGE_SECONDS:
            self.change = None                  # последний кадр смены ещё нарисуется
        moving = changing or self.ball.active or self.reactions.blush != self.painted_blush or felt is not None or gesturing or self.dragging or self.falling or self.blinking or self.talking or \
            max(map(abs, self.spring + self.chest_pos + self.skirt_pos)) > 0.02
        if not moving and now - self.last_paint < self.paint_every - 0.004:
            return
        self.last_paint, self.painted_blush = now, self.reactions.blush
        chest = tuple(self.chest_pos)
        if max(map(abs, self.chest_pos)) < 0.08 and max(map(abs, self.chest_speed)) < 0.8:
            chest = (0.0, 0.0)                  # в покое грудь неподвижна
        pose = self.make_pose(now)
        lids = body["lids"]
        pose.update({k: body[k] for k in ("tilt", "drop", "sway", "bob")})
        pose["zzz"] = self.act.get("zzz", 0.0)
        pose.update(spring=tuple(self.spring), chest=chest, skirt=tuple(self.skirt_pos),
                    eye_l=self.eye_open[0] * lids, eye_r=self.eye_open[1] * lids,
                    gaze=tuple(self.gaze), blush=self.reactions.blush, mouth=max(mouth, body["mouth"]),
                    arms={side: tuple(value) for side, value in self.arms.items()},
                    right_eye=(float(self.config.get("right_eye_dx", -2)),
                               float(self.config.get("right_eye_drop", 2))))
        if self.pulled and abs(self.pull_angle) > 0.3:
            pose["pull"] = {self.pulled: self.pull_angle}
        self.pose = pose
        self.window.update()

    def gesture(self, name, seconds=8.0):
        """Ставит руки в позу на несколько секунд. None — опустить."""
        self.arm_pose, self.arm_until = name, time.monotonic() + seconds

    def update_arms(self, now, dt):
        """Плавно ведёт руки к нужной позе. True, пока они движутся."""
        busy = self.replying or self.speaking
        if self.ball.active:
            self.next_fidget = max(self.next_fidget, now + 20.0)
        if now >= self.next_fidget:             # от скуки иногда меняет позу сама
            self.next_fidget = now + random.uniform(45, 110)
            if self.config.get("animations", True) and not busy and not self.animator.name and now >= self.arm_until:
                self.gesture(random.choice(("cross", "cross", "hips")), random.uniform(7, 14))
        name = self.arm_pose if now < self.arm_until else None
        if name is None and self.replying and not self.talking:
            name = "think"
        if self.dragging or self.falling or self.pulled:
            name = None
        goal = POSES.get(name, {}) if name else self.act.get("arms", {})
        if name is None and self.ball.playing:
            goal = self.ball.arms()
        else:
            goal = self.character.fit_arms(name or self.animator.name, goal)
        moving = name == "wave"
        for side, current in self.arms.items():
            shoulder, elbow, layer = goal.get(side, REST)
            if name == "wave" and side == "r":
                elbow += 18.0 * math.sin(now * 9.0)
            slow = 0.28 if self.blend.active else 0.14     # из прерванного действия руки идут мягче
            k = 1.0 - math.exp(-dt / (0.05 if name == "wave" or self.ball.playing else slow))
            current[0] += (shoulder - current[0]) * k
            current[1] += (elbow - current[1]) * k
            if layer:
                current[2] = layer
            elif abs(current[1]) < 30:          # уходит за туловище, только когда почти опустила
                current[2] = 0
            moving = moving or abs(shoulder - current[0]) > 0.3 or abs(elbow - current[1]) > 0.3
        return moving

    def set_talking(self, value):
        self.talking = bool(value)
        if value:
            self.talk_started = time.monotonic()

    @staticmethod
    def inside(zone, x, y):
        return zone[0] <= x <= zone[2] and zone[1] <= y <= zone[3]

    def pet(self, point):
        """Гладят только нарочно: мышь по голове туда-сюда хотя бы два раза без нажатия."""
        now = time.monotonic()
        x, y = point.x(), point.y()
        last_t, self.pet_last = self.pet_last[1], (x, now)
        if self.dragging or not self.inside(HEAD_ZONE, x, y) or now - last_t > 0.4:
            self.pet_anchor, self.pet_dir, self.pet_strokes = x, 0, 0
            return
        moved = x - self.pet_anchor
        if self.pet_dir and moved * self.pet_dir > 0:
            self.pet_anchor = x                          # тот же взмах продолжается
        elif abs(moved) >= PET_STROKE:                   # первый взмах или разворот
            quick = now - self.pet_turned < 1.0
            self.pet_strokes = self.pet_strokes + 1 if self.pet_dir and quick else 1
            self.pet_dir, self.pet_anchor, self.pet_turned = (1 if moved > 0 else -1), x, now
        if self.pet_strokes >= PET_STROKES and now - self.pet_turned < 1.0:
            self.pet_until = now + 0.9

    def start_drag(self, point, screen_point):
        zone = next((i for i, z in enumerate(LIMB_ZONES) if self.inside(z, point.x(), point.y())), None)
        self.led = zone is not None
        self.pulled, self.pull_angle = None, 0.0
        if zone is not None:
            side = "l" if point.x() < self.character.size[0] / 2 else "r"
            self.pulled = ("arm" if zone < 2 else "leg", side)
            self.grab_point = (point.x(), point.y())
        x, y = self.position()
        self.led_pos = [float(x), float(y)]
        px, py = int(screen_point.x()), int(screen_point.y())
        self.drag_offset = (px - x, py - y)
        self.last_pointer = (px, py)
        self.last_tick = time.monotonic()
        self.dragging = True
        self.falling = False                 # поймали на лету
        if zone is not None:
            self.reactions.react("limb", self.last_tick, gap=20.0)

    def update_pull(self, dt):
        """Рука или нога, за которую держат, тянется за мышью."""
        goal = 0.0
        if self.dragging and self.pulled:
            layer = next((l for l in self.character.layers
                          if l.kind == self.pulled[0] and l.side == self.pulled[1]), None)
            if layer is not None:
                cursor = QCursor.pos()
                x, y = self.position()
                px, py = layer.pivot
                held = math.atan2(self.grab_point[1] - py, self.grab_point[0] - px)
                across = (cursor.x() - x) / self.scale
                if self.mirrored:
                    across = self.character.size[0] - across
                now_at = math.atan2((cursor.y() - y) / self.scale - py, across - px)
                turn = math.degrees(math.atan2(math.sin(now_at - held), math.cos(now_at - held)))
                limit = 50 if self.pulled[0] == "arm" else 24
                goal = self.clamp(turn * 1.6, -limit, limit)
        self.pull_angle += (goal - self.pull_angle) * (1.0 - math.exp(-dt / 0.09))
        if not self.dragging and abs(self.pull_angle) < 0.3:
            self.pulled = None

    def step_physics(self):
        now = time.monotonic()
        dt = min(0.08, max(0.001, now - self.last_tick))
        self.last_tick = now
        self.frame_dt = dt
        raw = [0.0, 0.0]
        if self.dragging and not button_held():
            self.stop_drag()                  # кнопку отпустили, а мы не узнали: не липнем к курсору
        if self.dragging:
            cursor = QCursor.pos()
            px, py = cursor.x(), cursor.y()
            dx, dy = px - self.last_pointer[0], py - self.last_pointer[1]
            self.last_pointer = (px, py)
            goal = (px - self.drag_offset[0], py - self.drag_offset[1])
            goal = (goal[0], min(goal[1], self.floor_y(goal[0], goal[1])))
            if self.led:
                # идёт следом за рукой: с задержкой и не быстрее 900 px/с
                k = 1.0 - math.exp(-dt / 0.22)
                step = [self.clamp((goal[i] - self.led_pos[i]) * k, -900 * dt, 900 * dt) for i in (0, 1)]
                self.led_pos = [self.led_pos[i] + step[i] for i in (0, 1)]
                raw = [v / dt for v in step]
                if max(abs(v) for v in step) > 0.05:
                    self.move_window(*self.led_pos)
            else:
                raw = [dx / dt, dy / dt]
                if dx or dy:
                    self.move_window(*goal)
        elif self.falling:
            raw = self.fall(dt)
        # мышь присылает движение неравномерно, поэтому скорость сглаживаем
        blend = 1.0 - math.exp(-dt / 0.06)
        previous = list(self.win_vel)
        for i in (0, 1):
            self.win_vel[i] += (raw[i] - self.win_vel[i]) * blend
        # конечности и волосы отстают в сторону, противоположную движению
        target = [self.clamp(-v / 1300.0, -1, 1) for v in self.win_vel]
        # рывок, разворот или остановка окна дают груди толчок по инерции
        for i in (0, 1):
            kick = -(self.win_vel[i] - previous[i]) / 750.0 * 9.0
            self.chest_speed[i] += self.clamp(kick, -7.0, 7.0)
            self.skirt_speed[i] += self.clamp(kick * 0.7, -5.0, 5.0)
        left = dt
        while left > 0:
            s = min(0.005, left)
            for i in (0, 1):
                self.speed[i] += ((target[i] - self.spring[i]) * 110.0 - self.speed[i] * 10.0) * s
                self.spring[i] += self.speed[i] * s
                self.chest_speed[i] += (-self.chest_pos[i] * 170.0 - self.chest_speed[i] * 7.0) * s
                self.chest_pos[i] = self.clamp(self.chest_pos[i] + self.chest_speed[i] * s, -1.2, 1.2)
                self.skirt_speed[i] += ((target[i] - self.skirt_pos[i]) * 55.0 - self.skirt_speed[i] * 4.0) * s
                self.skirt_pos[i] = self.clamp(self.skirt_pos[i] + self.skirt_speed[i] * s, -1.2, 1.2)
            left -= s

    def stop_drag(self):
        if not self.dragging:
            return                            # уже отпустили
        self.dragging = False
        self.drag_offset = None
        x, y = self.position()
        if y != self.floor_y(x, y):
            self.falling, self.fall_speed, self.fall_pos = True, 0.0, [float(x), float(y)]

    def fall(self, dt):
        """Шаг падения. Возвращает скорость окна, чтобы волосы и шарф это почувствовали."""
        width, height = self.canvas_size
        x, y = self.fall_pos
        left, _, right, _ = work_area(self.window, int(x), int(y), width, height)
        x = self.clamp(x, left - SIDE_MARGIN * self.scale, right - width + SIDE_MARGIN * self.scale)
        floor = self.floor_y(x, y)
        self.fall_speed = min(self.fall_speed + GRAVITY * dt, 2400)
        speed = self.fall_speed
        y += speed * dt
        if y >= floor:
            y = floor
            if speed > 500:
                self.feel()
            if speed > 900:                  # шлёпнулась как следует: возмущается
                self.reactions.react("fall", time.monotonic(), gap=12.0)
            if speed > 600:                  # с высоты чуть подпрыгивает
                self.fall_speed = -speed * 0.22
            else:
                self.falling, self.fall_speed = False, 0.0
        self.fall_pos = [x, y]
        self.move_window(x, y)
        return [0.0, speed]

    def snapshot(self):
        """Картинка того, как она выглядит сейчас: из неё «уходит» прежняя одежда."""
        ratio = self.window.devicePixelRatioF()
        picture = QPixmap(round(self.window.width() * ratio), round(self.window.height() * ratio))
        picture.setDevicePixelRatio(ratio)
        picture.fill(Qt.transparent)
        p = QPainter(picture)
        p.scale(self.scale, self.scale)
        p.translate(PAD)
        self.character.paint(p, self.pose)
        p.end()
        return picture

    def change_state(self):
        picture, started = self.change
        return picture, (time.monotonic() - started) / jenna_looks.CHANGE_SECONDS, self.scale, PAD

    def feel(self, chain=False):
        """Ойкает, если звуки включены и она сейчас не говорит."""
        if self.config.get("sounds", True) and not self.speaking and not self.reactions.holding(time.monotonic()):
            if self.voice_of_feelings.play(chain=chain):
                self.quiet_until = max(self.quiet_until, time.monotonic() + 0.8)   # себя не слушает

    def show_label(self, text):
        if text != self.label_text:
            self.label_text = text
            self.last_paint = 0.0

    def celebrate(self):
        """Радуется выполненному делу: подмигивает и подпрыгивает."""
        now = time.monotonic()
        self.wink_until = now + 0.8
        if not self.dragging and not self.falling and self.hop_base is None:
            self.hop_base = self.position()
            self.hop_start = now

    def animate_extras(self, now):
        busy = self.replying or self.speaking
        if self.was_busy and not busy and self.voice_turn and self.listener is not None:
            self.voice_turn = False             # ответила на голос: ждёт продолжения
            self.listen_until = now + 0.7 + (20 if TO_DELETE["path"] else FOLLOW_SECONDS)
            self.listen_limit = now + 45
        self.was_busy = busy
        listening = not busy and not self.recognizing and now < max(self.listen_until, self.attentive_until)
        if 0 < self.listen_until <= now:
            voice_log("перестала ждать")
            self.listen_until = 0.0
        # полупрозрачная подпись у головы
        thinking = self.recognizing or (self.replying and not self.talking)
        loading = f"качаю {self.download['done']}%" if self.download is not None else ""
        self.show_label((jenna_ball.LINE if now < self.ball.cry_until else
                        self.alarm_label if now < self.alarm_until else
                        "слушаю…" if listening else "думаю…" if thinking else loading))
        # прыжок окна: два коротких подскока
        if self.hop_base is not None:
            t = (now - self.hop_start) / 0.7
            x, y = self.hop_base
            if self.dragging:
                self.hop_base = None
            elif t >= 1:
                self.move_window(x, y)
                self.hop_base, self.hop_height = None, 18
            else:
                self.move_window(x, y - round(abs(math.sin(t * 2 * math.pi)) * self.hop_height * (1 - t / 2)))
        # куда смотреть: вверх, когда думает; иногда по сторонам
        if thinking:
            self.gaze_override = (4, 0)
        else:
            if now >= self.next_glance:
                self.glance = (random.choice((0, 6)), 2)
                self.glance_until = now + random.uniform(0.8, 1.6)
                self.next_glance = now + random.uniform(9, 22)
            self.gaze_override = self.glance if now < self.glance_until and not listening else None
        return listening
