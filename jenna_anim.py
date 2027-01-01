# -*- coding: utf-8 -*-
"""Случайные анимации, танец под музыку и очки."""
import math
import random
import sys

# действие -> сколько секунд длится
LENGTH = {"stretch": 3.6, "yawn": 3.2, "doze": 14.0, "skirt": 2.4, "top": 2.4, "hair": 3.2, "glasses": 1.8}


def smooth(x):
    x = max(0.0, min(1.0, x))
    return x * x * (3 - 2 * x)

# спокойное положение головы, корпуса, век и рта
CALM = {"tilt": 0.0, "drop": 0.0, "sway": 0.0, "bob": 0.0, "lids": 1.0, "mouth": 0.0}
BLEND_SECONDS, WAKE_SECONDS = 0.6, 1.2


class Blend:
    """Переход между действиями: от того, что было на экране, к тому, что нужно сейчас."""

    def __init__(self):
        self.source, self.start, self.length, self.active = None, 0.0, 0.0, False
        self.before, self.shown = dict(CALM), dict(CALM)

    def step(self, source, target, now):
        if source != self.source:
            self.length = WAKE_SECONDS if self.source == "doze" else BLEND_SECONDS
            self.source, self.start, self.before, self.active = source, now, dict(self.shown), True
        if self.active:
            part = smooth((now - self.start) / self.length)
            self.active = part < 1.0
            target = {k: self.before[k] + (v - self.before[k]) * part for k, v in target.items()}
        self.shown = dict(target)
        return target


class Animator:
    def __init__(self, now):
        self.name, self.start, self.length = None, 0.0, 0.0
        self.next_at = now + random.uniform(20, 45)
        self.glasses_at = now + random.uniform(180, 420)
        self.loud, self.quiet, self.music = 0.0, 0.0, False
        self.muted = False                  # просили не танцевать под эту музыку

    def play(self, name, now):
        self.name, self.start = name, now
        self.length = 20.0 if name == "dance" else LENGTH[name]
        self.swapped = False

    def stop(self, now):
        self.name = None
        self.next_at = now + random.uniform(25, 70)

    def stop_dance(self, now):
        """Прекращает танец и не начинает заново, пока музыка не закончится."""
        self.muted, self.music = True, False
        if self.name == "dance":
            self.stop(now)

    def hear(self, level, dt):
        """Музыка: звук идёт дольше 4 секунд. Конец: тишина дольше 3 секунд."""
        if level > 0.01:
            self.loud, self.quiet = self.loud + dt, 0.0
        else:
            self.quiet += dt
            if self.quiet > 1.0:
                self.loud = 0.0
        if self.quiet > 3.0:
            self.music = self.muted = False
        elif self.loud > 4.0 and not self.muted:
            self.music = True

    def frame(self, now, busy, skirt, idle=True):
        """idle: можно ли начинать действия от скуки. Возвращает (кадр, пора_ли_сменить_очки). Кадр: arms, lids, mouth, tilt, drop, sway, bob, zzz."""
        if busy:
            if self.name:
                self.stop(now)
            return {}, False
        if self.music and self.name != "dance":
            self.play("dance", now)
        if not idle and self.name != "dance":
            if self.name:
                self.stop(now)
            return {}, False
        if self.name is None:
            if now >= self.glasses_at:
                self.glasses_at = now + random.uniform(240, 600)
                self.play("glasses", now)
            elif now >= self.next_at:
                choices = ["stretch", "yawn", "doze", "hair", "top"] + (["skirt"] if skirt else [])
                self.play(random.choice(choices), now)
            else:
                return {}, False
        t = now - self.start
        if self.name == "dance":
            if not self.music and t > self.length:
                self.stop(now)
                return {}, False
        elif t >= self.length:
            self.stop(now)
            return {}, False
        k = smooth(t / 0.5) * (1.0 if self.name == "dance" else smooth((self.length - t) / 0.5))
        wiggle = math.sin(t * 9.0)
        f, swap = {}, False
        if self.name == "stretch":
            up = (128 + 4 * wiggle, 32, 2)
            f = {"arms": {"l": up, "r": up}, "lids": 1 - 0.95 * k, "tilt": 5 * k, "bob": -5 * k, "mouth": 0.25 * k}
        elif self.name == "yawn":
            open_ = smooth((t - 0.4) / 0.8) * smooth((2.6 - t) / 0.6)
            f = {"arms": {"r": (-82, -138, 2)}, "lids": 1 - 0.9 * open_, "mouth": 1.3 * open_, "tilt": -5 * open_}
        elif self.name == "doze":
            sleep = smooth(t / 3.0) * smooth((self.length - t) / 0.6)
            nod = math.sin(t * 1.1)
            f = {"lids": 1 - sleep, "tilt": (9 + 2 * nod) * sleep, "drop": (4 + 1.5 * nod) * sleep,
                 "zzz": t if sleep > 0.8 else 0}
        elif self.name == "skirt":
            # ладони на поясе юбки по бокам, чуть подтягивают вниз
            f = {"arms": {"l": (18 - 2 * wiggle, -79 + 5 * wiggle, 1), "r": (21 - 2 * wiggle, -82 + 5 * wiggle, 1)},
                 "drop": 2 * k, "tilt": 3 * k}
        elif self.name == "top":
            # берётся за ткань на боках и одёргивает вниз
            f = {"arms": {"l": (26 - 3 * wiggle, -99 + 7 * wiggle, 1), "r": (28 - 3 * wiggle, -102 + 7 * wiggle, 1)},
                 "drop": 2 * k}
        elif self.name == "hair":
            f = {"arms": {"r": (100 + 6 * math.sin(t * 6), 110 + 14 * math.sin(t * 6), 2)},
                 "tilt": 6 * k, "lids": 1 - 0.5 * k}
        elif self.name == "glasses":
            f = {"arms": {"r": (-92, -155, 2)}, "tilt": 3 * k}
            if t > 0.8 and not self.swapped:
                self.swapped = swap = True
        elif self.name == "dance":
            beat = t * math.pi * 2.0                     # один удар в секунду
            a, b = math.sin(beat / 2), math.sin(beat)
            f = {"arms": {"l": (32 + 24 * a, -55 - 40 * b, 1), "r": (32 - 24 * a, -55 + 40 * b, 1)},
                 "sway": 3.2 * a * k, "bob": -7 * abs(b) * k, "tilt": -7 * a * k, "lids": 1 - 0.25 * k}
        return f, swap


# ---------- слышен ли звук на компьютере (Windows, без лишних библиотек) ----------
class SoundMeter:
    def __init__(self):
        self.meter = None
        if sys.platform == "win32":
            try:
                self.open()
            except (OSError, ValueError):
                self.meter = None

    def open(self):
        import ctypes
        import uuid
        ole = ctypes.windll.ole32
        ole.CoInitialize(None)
        guid = lambda s: (ctypes.c_byte * 16).from_buffer_copy(uuid.UUID(s).bytes_le)

        def call(obj, index, types, *args):
            table = ctypes.cast(obj, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
            method = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, *types)(table[index])
            if method(obj, *args) < 0:
                raise OSError("звук недоступен")

        out = ctypes.POINTER(ctypes.c_void_p)
        enum, device, meter = ctypes.c_void_p(), ctypes.c_void_p(), ctypes.c_void_p()
        if ole.CoCreateInstance(guid("BCDE0395-E52F-467C-8E3D-C4579291692E"), None, 23,
                                guid("A95664D2-9614-4F35-A746-DE8DB63617E6"), ctypes.byref(enum)) < 0:
            raise OSError("звук недоступен")
        call(enum, 4, (ctypes.c_int, ctypes.c_int, out), 0, 1, ctypes.byref(device))
        call(device, 3, (ctypes.c_void_p, ctypes.c_uint, ctypes.c_void_p, out),
             guid("C02216F6-8C67-4B5B-9D00-D008E73E0064"), 23, None, ctypes.byref(meter))
        self.meter, self.call, self.ctypes = meter, call, ctypes

    def level(self):
        if self.meter is None:
            return 0.0
        peak = self.ctypes.c_float()
        try:
            self.call(self.meter, 3, (self.ctypes.POINTER(self.ctypes.c_float),), self.ctypes.byref(peak))
        except OSError:
            self.meter = None
            return 0.0
        return peak.value
