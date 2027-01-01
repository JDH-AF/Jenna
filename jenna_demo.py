# -*- coding: utf-8 -*-
"""ВРЕМЕННО: меню «Анимации», чтобы посмотреть всё по очереди и найти огрехи.

Убрать потом: этот файл, две строки в jenna_menu.py и упоминания demo_label в jenna_motion.py.
"""
import time

from PySide6.QtCore import QTimer


def reset(app):
    now = time.monotonic()
    app.gesture(None, 0)
    app.animator.stop(now)
    if app.ball.active:
        app.ball.take()
    app.pet_until = app.wink_until = 0.0
    app.reactions.blush_until = 0.0
    app.next_fidget = now + 90.0             # сама позу не меняет, пока смотрим


def pose(name):
    return lambda app: app.gesture(name, 5.0)


def action(name):
    return lambda app: app.animator.play(name, time.monotonic())


def blush(app):
    app.reactions.blush_goal, app.reactions.blush_until = 1.0, time.monotonic() + 4.0


def petting(app):
    app.pet_until = time.monotonic() + 4.0


def drop(app):
    x, y = app.position()
    y = app.floor_y(x, y) - 300
    app.move_window(x, y)
    app.falling, app.fall_speed, app.fall_pos = True, 0.0, [float(x), float(y)]


def ball(trick, pop_after=1e9):
    def start(app):
        now = time.monotonic()
        app.ball.give(now)
        app.ball.trick, app.ball.next_trick, app.ball.pop_left = trick, now + 1e9, pop_after
    return start


# (раздел, [(название, что сделать, сколько секунд смотреть)])
SHOWS = [
    ("Позы", [("Руки на груди", pose("cross"), 5), ("Руки в боки", pose("hips"), 5), ("Машет", pose("wave"), 4),
              ("Думает", pose("think"), 5), ("Пожимает плечами", pose("shrug"), 4)]),
    ("От скуки", [("Потягивается", action("stretch"), 4.5), ("Зевает", action("yawn"), 4),
                  ("Дремлет", action("doze"), 14.5), ("Поправляет юбку", action("skirt"), 3.5),
                  ("Одёргивает верх", action("top"), 3.5), ("Поправляет волосы", action("hair"), 4),
                  ("Очки", action("glasses"), 3), ("Танцует", action("dance"), 8)]),
    ("Прочее", [("Подмигивает", lambda app: app.own_action("wink"), 2.5),
                ("Подпрыгивает", lambda app: app.own_action("jump"), 2.5),
                ("Гладят по голове", petting, 5), ("Румянец", blush, 5), ("Падает", drop, 4)]),
    ("Мячик", [("Подбрасывает", ball("toss"), 7), ("Чеканит", ball("dribble"), 7),
               ("Лопается", ball("toss", 2.0), 11)]),
]


class Show:
    def __init__(self, app):
        self.app, self.queue = app, []
        self.timer = QTimer()
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.next)

    def run(self, items):
        self.timer.stop()
        self.queue = list(items)
        self.next()

    def next(self):
        reset(self.app)
        if not self.queue:
            self.app.demo_label = ""
            return
        title, start, seconds = self.queue.pop(0)
        self.app.demo_label = title          # подпись над головой: что сейчас идёт
        start(self.app)
        self.timer.start(int(seconds * 1000))


def build(app, menu):
    app.demo_label = ""
    show = app.demo = Show(app)
    menu.addAction("Показать всё по очереди", lambda: show.run([i for _, items in SHOWS for i in items]))
    menu.addAction("Стоп", lambda: show.run([]))
    menu.addSeparator()
    for section, items in SHOWS:
        sub = menu.addMenu(section)
        for item in items:
            sub.addAction(item[0], lambda i=item: show.run([i]))
