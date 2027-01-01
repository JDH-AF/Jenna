# -*- coding: utf-8 -*-
"""Потоковая отрисовка персонажа из слоёв: каждый кадр собирается на лету.

Персонаж — это папка с PNG-слоями и character.json. Порядок слоёв в файле = порядок
отрисовки (первый — самый дальний). Движение зависит от поля "type" слоя.
"""
import json
import math
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPen, QPixmap, QTransform, QRadialGradient

SCALE = 0.5          # картинки слоёв вдвое крупнее экрана: чётко и на 150-200% масштабе
STRIP = 10           # высота полоски (в пикселях картинки) для гибких волос и шарфа
GAZE_X, GAZE_Y = 3.0, 2.2   # насколько далеко уходят зрачки, пикселей экрана
# Позы рук: для каждой руки (плечо, локоть, слой). Градусы: плюс — от тела наружу.
# Слой предплечья: 0 за туловищем, 1 перед туловищем, 2 поверх всего (рука у лица).
REST = (0.0, 0.0, 0)
POSES = {
    "cross": {"l": (-24.0, -94.0, 1), "r": (-24.0, -102.0, 1)},      # руки на груди
    "hips": {"l": (20.0, -92.0, 1), "r": (20.0, -92.0, 1)},           # руки в боки
    "wave": {"l": REST, "r": (52.0, 96.0, 1)},                        # машет
    "think": {"l": (24.0, -124.0, 1), "r": (-66.0, -147.0, 2)},      # рука у подбородка, вторая держит локоть
    "shrug": {"l": (6.0, 62.0, 0), "r": (6.0, 62.0, 0)},              # пожимает плечами
}
IN_HEAD = ("head", "mouth", "eye_white", "iris", "lash", "eye_clip")


class Layer:
    def __init__(self, folder, data):
        self.folder = folder
        self.__dict__.update(data)
        self.kind = data["type"]
        self.base = dict(data)               # как слой выглядит без переодевания
        self.shown = False
        self.load()

    def load(self, change=False, detail=1.0):
        """change: что заменить ({"file", "x", "y", "pivot"}); None — слой убрать; False — как обычно.
        detail < 1: картинка заранее уменьшается с усреднением, иначе мелкая Дженна рябит."""
        data = dict(self.base, **(change or {}))
        self.__dict__.update(data)
        file = None if change is None else data["file"]
        self.shown = bool(file)
        if not file:
            self.cap = None
            self.pix, self.w, self.h, self.sx, self.sy = QPixmap(), 0, 0, 1, 1
            return
        self.pix = QPixmap(str(self.folder / file))
        joint = data.get("joint")            # накладка на локоть
        self.cap = (QPixmap(str(self.folder / joint["file"])), joint,
                    QPixmap(str(self.folder / joint["under"]))) if joint else None
        if self.pix.isNull():
            raise FileNotFoundError(f"Не открывается слой {file}")
        self.w, self.h = self.pix.width() * SCALE, self.pix.height() * SCALE
        if detail < 1.0:
            self.pix = self.pix.scaled(max(1, round(self.pix.width() * detail)),
                                       max(1, round(self.pix.height() * detail)),
                                       Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
        fit = data.get("fit")
        if fit:
            self.fit_to(fit)
        self.sx, self.sy = self.w / self.pix.width(), self.h / self.pix.height()   # точка картинки -> спрайт

    def fit_to(self, fit):
        """Посадка вещи: cut — срезать сверху, top_w и depth — ширина верхней части,
        dx, dy, sx, sy — сдвиг и размер всего слоя (от центра)."""
        cut, top_w, depth = fit.get("cut", 0.0), fit.get("top_w", 1.0), fit.get("depth", 0.4)
        keep = fit.get("keep", 0.0)                        # доля середины, которую обрезка не трогает
        if cut > 0 or top_w != 1.0:
            pw, ph = self.pix.width(), self.pix.height()
            unit = ph / self.h                                  # точек картинки в точке экрана
            wide = int(math.ceil(pw * max(1.0, top_w)))
            out = QPixmap(wide, ph)
            out.fill(Qt.transparent)
            q = QPainter(out)
            q.setRenderHint(QPainter.SmoothPixmapTransform)
            edge = min(ph, int(round(cut * unit)))
            if keep > 0:
                q.drawPixmap(QRectF((wide - pw * keep) / 2, 0, pw * keep, edge), self.pix,
                             QRectF(pw * (1 - keep) / 2, 0, pw * keep, edge))
            for row in range(edge, ph):
                near = min(1.0, row / max(1.0, ph * depth))     # 0 у верха, 1 ниже глубины
                width = pw * (top_w + (1.0 - top_w) * near * near * (3 - 2 * near))
                radius = 14.0 * unit                            # скруглить углы среза
                if cut > 0 and row < edge + radius:
                    up = 1.0 - (row - edge) / radius
                    width -= 2 * radius * (1.0 - math.sqrt(max(0.0, 1.0 - up * up)))
                q.drawPixmap(QRectF((wide - width) / 2, row, width, 1), self.pix, QRectF(0, row, pw, 1))
            q.end()
            extra = self.w * (wide / pw - 1.0)
            self.pix, self.x, self.w = out, self.x - extra / 2, self.w + extra
        sx, sy, dx, dy = fit.get("sx", 1.0), fit.get("sy", 1.0), fit.get("dx", 0.0), fit.get("dy", 0.0)
        cx, cy = self.x + self.w / 2, self.y + self.h / 2

        def move(x, y):
            return cx + (x - cx) * sx + dx, cy + (y - cy) * sy + dy

        self.x, self.y = move(self.x, self.y)
        self.w, self.h = self.w * sx, self.h * sy
        if "pivot" in self.__dict__:
            self.pivot = list(move(*self.pivot))
        if self.kind == "forearm" and self.cap:                 # накладка на локоть едет вместе
            patch, place, under = self.cap
            x, y = move(place["x"], place["y"])
            size = max(1, round(patch.width() * sx)), max(1, round(patch.height() * sy))
            scaled = lambda pix: pix.scaled(*size, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
            place = dict(place, x=x, y=y, radius=place["radius"] * (sx + sy) / 2)
            self.cap = (scaled(patch), place, scaled(under))

    def draw(self, p):
        p.drawPixmap(QRectF(self.x, self.y, self.w, self.h), self.pix, QRectF(self.pix.rect()))


CHEEKS = ((159.0, 81.0), (192.0, 72.5))     # щёки в точках спрайта


class Character:
    def __init__(self, folder):
        folder = Path(folder)
        path = folder / "character.json"
        if not path.exists():
            raise FileNotFoundError("Не найден character/character.json. Распакуйте весь архив заново.")
        data = json.loads(path.read_text(encoding="utf-8"))
        self.size = tuple(data["size"])
        self.neck = data.get("neck", [self.size[0] / 2, self.size[1] * 0.2])
        self.folder = folder
        self.detail, self.look, self.flags = 1.0, {}, set()
        self.arm_fix = {}                    # свои углы рук для надетой вещи
        self.wardrobe, self.looks = data.get("wardrobe", {}), data.get("looks", {})
        for section in self.wardrobe.values():       # вещи без картинок в меню не показываются
            section["items"] = {key: item for key, item in section["items"].items()
                                if all((folder / change["file"]).exists()
                                       for change in item.get("layers", {}).values() if change and "file" in change)}
        self.layers = [Layer(folder, item) for item in data["layers"]]
        self.order = list(self.layers)       # порядок из файла; вещи могут его менять полем "z"
        legs = [l for l in self.layers if l.kind == "leg"] or self.layers
        self.feet = int(round(max(self.visible_bottom(l) for l in legs)))
        self.closed = data.get("closed_eyes", {})
        self.eyes = self.prepare_eyes()
        self.shade = self.prepare_shade()

    def wear(self, look):
        """Переодевает. look: {раздел гардероба: вещь}; чего нет, то остаётся обычным."""
        before = self.look
        self.look = dict(look)
        try:
            self.reload()
        except FileNotFoundError:
            self.look = before
            self.reload()
            raise

    def set_detail(self, size, pixel_ratio):
        """Подгоняет чёткость слоёв под размер на экране."""
        detail = 1.0 if size >= 1 else min(1.0, size * pixel_ratio / 2 * 1.25)
        if abs(detail - self.detail) > 0.001:
            self.detail = detail
            self.reload()

    def reload(self):
        swap, self.flags, self.arm_fix = {}, set(), {}
        for slot, key in self.look.items():
            item = self.wardrobe.get(slot, {}).get("items", {}).get(key, {})
            swap.update(item.get("layers", {}))
            self.flags.update(item.get("flags", ()))
            self.arm_fix.update(item.get("arms", {}))
        skirt = swap.get("skirt")            # под юбку верх заправляется
        depth = {}
        for index, layer in enumerate(self.order):
            change = swap.get(layer.name, False)
            depth[layer] = index + (change or {}).get("z", 0) * 1.01
            if skirt and layer.kind == "torso" and change is not None:
                tucked = dict(layer.base, **(change or {})).get("tucked")
                if tucked:
                    change = dict(change or {}, file=tucked)
            layer.load(change, self.detail)
        self.layers = sorted(self.order, key=depth.get)
        self.eyes = self.prepare_eyes()
        self.shade = self.prepare_shade()

    def fit_arms(self, name, goal):
        """Поправки к позе или действию под надетую вещь: {сторона: [плечо, локоть]}, прибавляются к углам."""
        fix = self.arm_fix.get(name)
        if not fix:
            return goal
        out = dict(goal)
        for side, (shoulder, elbow) in fix.items():
            if side in out:
                out[side] = (out[side][0] + shoulder, out[side][1] + elbow, out[side][2])
        return out

    def prepare_shade(self):
        """Тени на туловище: от груди вниз и от пояса юбки вверх. Собираются при переодевании."""
        parts = {l.kind: l for l in self.layers if l.kind in ("torso", "breasts", "skirt") and l.shown}
        torso = parts.get("torso")
        if torso is None or "shade" not in self.flags:     # тени только у вещей с этим флагом
            return None
        size = torso.pix.size()

        def cast(layer, dy, strength):
            """Мягкий силуэт слоя в координатах картинки туловища, сдвинутый на dy."""
            image = QImage(size, QImage.Format_ARGB32_Premultiplied)
            image.fill(Qt.transparent)
            q = QPainter(image)
            q.setRenderHint(QPainter.SmoothPixmapTransform)
            q.drawPixmap(QRectF((layer.x - torso.x) / torso.sx, (layer.y + dy - torso.y) / torso.sy,
                                layer.w / torso.sx, layer.h / torso.sy), layer.pix, QRectF(layer.pix.rect()))
            q.setCompositionMode(QPainter.CompositionMode_SourceIn)
            q.fillRect(image.rect(), QColor(45, 10, 30, strength))
            q.end()
            small = image.scaled(max(1, size.width() // 5), max(1, size.height() // 5),       # размытие
                                 Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
            return small.scaled(size, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)

        shade = QImage(size, QImage.Format_ARGB32_Premultiplied)
        shade.fill(Qt.transparent)
        q = QPainter(shade)
        if "breasts" in parts:
            q.drawImage(0, 0, cast(parts["breasts"], 6.0, 85))
        if "skirt" in parts:
            q.drawImage(0, 0, cast(parts["skirt"], -4.0, 80))
        q.setCompositionMode(QPainter.CompositionMode_DestinationIn)     # тень только на теле и ткани
        q.drawPixmap(0, 0, torso.pix)
        q.end()
        return QPixmap.fromImage(shade)

    @staticmethod
    def visible_bottom(layer):
        image = layer.pix.toImage()
        for y in range(image.height() - 1, -1, -1):
            if any(image.pixelColor(x, y).alpha() > 40 for x in range(0, image.width(), 2)):
                return layer.y + (y + 1) * layer.sy
        return layer.y + layer.h

    def prepare_eyes(self):
        eyes = {}
        for side in "lr":
            parts = {l.kind: l for l in self.layers if getattr(l, "side", None) == side
                     and l.kind in ("eye_white", "iris", "lash", "eye_clip")}
            clip = parts.get("eye_clip") or parts.get("eye_white")
            if clip is None:
                continue
            # уголки глаза: по ним рисуется закрытое веко
            image = clip.pix.toImage()
            columns = {}
            for x in range(image.width()):
                ys = [y for y in range(image.height()) if image.pixelColor(x, y).alpha() > 120]
                if ys:
                    columns[x] = ys
            if not columns:
                continue
            left, right = min(columns), max(columns)
            point = lambda x: QPointF(clip.x + x * clip.sx, clip.y + (sum(columns[x]) / len(columns[x])) * clip.sy)
            if side in self.closed:                  # точки века можно задать в character.json
                parts["corners"] = tuple(QPointF(*xy) for xy in self.closed[side])
            else:
                parts["corners"] = (point(left), point(right))
            parts["bottom"] = clip.y + max(max(v) for v in columns.values()) * clip.sy
            white = parts.get("eye_white")
            if white is not None:
                parts["lid"] = (QRectF(white.x, white.y, white.w, white.h), self.dark_only(white.pix))
            eyes[side] = parts
        return eyes

    @staticmethod
    def dark_only(pix):
        """Только тёмные пиксели глаза (ресницы): из них получается веко."""
        image = pix.toImage().convertToFormat(QImage.Format_ARGB32)
        for y in range(image.height()):
            for x in range(image.width()):
                c = image.pixelColor(x, y)
                keep = max(0.0, min(1.0, (150 - c.lightness()) / 50.0))
                c.setAlpha(int(c.alpha() * keep))
                image.setPixelColor(x, y, c)
        return QPixmap.fromImage(image)

    @staticmethod
    def squash(p, corners, factor):
        """Сжимает по высоте к линии уголков глаза с учётом её наклона (минус — переворот)."""
        a, b = corners
        angle = math.degrees(math.atan2(b.y() - a.y(), b.x() - a.x()))
        mx, my = (a.x() + b.x()) / 2, (a.y() + b.y()) / 2 + 1.5
        p.translate(mx, my)
        p.rotate(angle)
        p.scale(1.0, factor if abs(factor) > 0.02 else 0.02)
        p.rotate(-angle)
        p.translate(-mx, -my)

    # ---------- отрисовка одного кадра ----------
    def paint(self, p, s):
        """s: t, spring (h, v), chest (x, y), eye_l, eye_r (0 закрыт .. 1 открыт),
        gaze (-1..1, -1..1), mouth (0..1), pull {("arm"|"leg", "l"|"r"): градусы}."""
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.save()
        if s.get("mirror"):                   # отражается целиком; то, что задано в экранных осях, тоже
            p.translate(self.size[0], 0)
            p.scale(-1.0, 1.0)
            flip = lambda pair: (-pair[0], pair[1])
            s = dict(s, spring=flip(s["spring"]), chest=flip(s["chest"]), gaze=flip(s["gaze"]),
                     skirt=flip(s.get("skirt", (0.0, 0.0))))
        t = s["t"]
        h, v = (max(-1.0, min(1.0, value)) for value in s["spring"])
        breath = math.sin(t * 1.6)
        head_dy = -0.8 * breath + s.get("drop", 0.0)
        tilt = s.get("tilt", 0.0)
        p.save()                              # танец и потягивание: всё тело вокруг ступней
        p.translate(self.size[0] / 2, self.feet + s.get("bob", 0.0))
        p.rotate(s.get("sway", 0.0))
        p.translate(-self.size[0] / 2, -self.feet)
        head_turn = h * 3.0 + 0.45 * math.sin(t * 0.7) + tilt
        pull = s.get("pull", {})
        arms = s.get("arms", {})
        waiting = {0: [], 1: [], 2: []}      # предплечья впереди; 0: сразу поверх юбки, но под грудью
        last_body = max((i for i, l in enumerate(self.layers) if l.kind in ("torso", "breasts")), default=-1)

        def arm_turn(side_name):
            """Углы плеча и локтя на экране (по часовой стрелке)."""
            side = 1 if side_name == "l" else -1
            shoulder, elbow = arms.get(side_name, (0.0, 0.0))[:2]
            swing = -h * 9.0 + side * (max(0.0, -v) * 18.0 - max(0.0, v) * 3.0) + side * 0.5 * breath
            pulled = pull.get(("arm", side_name))
            if pulled is not None:
                return pulled, pulled * 1.5                 # тянут: локоть сгибается следом
            calm = max(0.0, 1.0 - abs(elbow) / 60.0)        # скрещённые руки не болтаются
            return swing * calm + side * shoulder, (-h * 8.0 + side * max(0.0, -v) * 14.0) * calm + side * elbow

        def inward(side_name):
            """На сколько градусов плечо ушло поперёк тела."""
            return -(1 if side_name == "l" else -1) * arm_turn(side_name)[0]

        # насколько плечо прижимает грудь с каждой стороны: 0..1
        press = tuple(max(0.0, min(1.0, (inward(name) - 25.0) / 40.0)) for name in "lr")
        front_arms = []                       # плечи поперёк тела: рисуются поверх груди
        def outward(side_name):
            """На сколько градусов рука отведена от тела."""
            return max(0.0, -inward(side_name))

        # насколько отведена рука: 0..1, у каждой стороны своё. На коже под майкой
        # «плечи» видны и когда рука идёт к телу, на футболке только когда от тела
        amount = lambda degrees: max(0.0, min(1.0, (degrees - 8.0) / 22.0))
        lifted = {name: amount(outward(name)) for name in "lr"}
        bare = lifted
        if not any(l.name == "collar" and l.shown for l in self.layers):
            bare = {name: amount(abs(inward(name))) for name in "lr"}

        skirt = any(l.kind == "skirt" and l.shown for l in self.layers)
        panties = None                        # с открытым животом бельё рисуется поверх него

        def forearm(layer):
            shoulder, elbow = arm_turn(layer.side)
            upper = next(l for l in self.layers if l.kind == "arm" and l.side == layer.side)
            p.save()
            p.translate(0, head_dy * 0.7)
            self.turn(p, upper.pivot, shoulder)
            if layer.cap:
                patch, place, under = layer.cap
                area = QRectF(place["x"], place["y"], patch.width() * SCALE, patch.height() * SCALE)
                # сустав: подложка цвета обводки, поверх неё снова конец плеча
                circle = QPainterPath()
                circle.addEllipse(QPointF(*layer.pivot), place["radius"], place["radius"])
                p.drawPixmap(area, under, QRectF(under.rect()))
                p.save()
                p.setClipPath(circle, Qt.IntersectClip)
                upper.draw(p)
                p.restore()
            p.save()
            self.turn(p, layer.pivot, elbow)
            layer.draw(p)
            p.restore()
            if layer.cap:                      # накладка без линий, повёрнута на половину сгиба
                self.turn(p, layer.pivot, elbow / 2)
                p.drawPixmap(area, patch, QRectF(patch.rect()))
            p.restore()

        for index, layer in enumerate(self.layers):
            kind = layer.kind
            if kind == "body" and "hips_over" in self.flags:
                panties = layer
                continue
            if kind == "skirt" and panties is not None:
                panties.draw(p)
                panties = None
            p.save()
            if not layer.shown and kind != "forearm":
                pass
            elif kind == "hair":
                p.translate(0, head_dy)
                self.bend(p, layer, t, h * 26, v, 1.9, head_turn)
            elif kind == "scarf":
                p.translate(0, head_dy * 0.6)
                self.bend(p, layer, t, h * 40, v, 3.6)
            elif kind == "leg":
                angle = pull.get(("leg", layer.side), -h * 6.0)
                self.turn(p, layer.pivot, angle)
                layer.draw(p)
            elif kind == "shoulder":
                if layer.name in ("collar", "neck_base"):
                    self.trim_shoulders(p, bare)
                p.translate(0, head_dy * 0.7)        # дышит вместе с руками
                side_name = getattr(layer, "side", None)
                if side_name:                        # плечо поворачивается вместе с рукавом
                    upper = next(l for l in self.layers if l.kind == "arm" and l.side == side_name)
                    angle = arm_turn(side_name)[0]
                    if 0.0 < inward(side_name) <= 35:
                        angle = 0.0                  # чуть к телу: всё и так прикрыто
                    self.turn(p, upper.pivot, max(-60.0, min(60.0, angle)))
                layer.draw(p)
            elif kind == "arm":
                p.translate(0, head_dy * 0.7)
                angle = arm_turn(layer.side)[0]
                if inward(layer.side) > 35:  # рука поперёк тела: плечо ляжет поверх груди
                    front_arms.append(layer)
                else:
                    self.turn(p, layer.pivot, angle)
                    layer.draw(p)
            elif kind == "skirt":
                self.sway_skirt(p, layer, t, s.get("skirt", (0.0, 0.0)), pull)
            elif kind == "forearm":
                front = arms.get(layer.side, REST)[2]
                if front or skirt:                      # опущенные кисти поверх юбки
                    waiting[front].append(layer)
                else:
                    forearm(layer)
            elif kind == "torso":
                self.trim_shoulders(p, lifted)
                pivot = QPointF(*layer.pivot)
                p.translate(pivot)
                p.scale(1.0 + 0.004 * breath, 1.0 + 0.006 * breath)
                p.translate(-pivot)
                layer.draw(p)
                if self.shade is not None:
                    p.drawPixmap(QRectF(layer.x, layer.y, layer.w, layer.h), self.shade,
                                 QRectF(self.shade.rect()))
            elif kind == "breasts":
                self.draw_breasts(p, layer, s["chest"], breath, press)
            elif kind == "neckwear":
                p.translate(0, head_dy * 0.6)
                self.turn(p, self.neck, head_turn * 0.35)
                layer.draw(p)
            elif kind in IN_HEAD:
                p.translate(0, head_dy)
                self.turn(p, self.neck, head_turn)
                self.draw_head_layer(p, layer, s)
                if layer.name == "face" and s.get("blush", 0.0) > 0.01:
                    self.draw_blush(p, s["blush"])      # поверх лица, но под глазами и чёлкой
            else:
                layer.draw(p)
            p.restore()
            if kind == "skirt":
                for waiting_layer in waiting[0]:
                    forearm(waiting_layer)
            if index == last_body:
                for arm in front_arms:
                    p.save()
                    p.translate(0, head_dy * 0.7)
                    self.turn(p, arm.pivot, arm_turn(arm.side)[0])
                    arm.draw(p)
                    p.restore()
                for waiting_layer in waiting[1]:
                    forearm(waiting_layer)
        for waiting_layer in waiting[2]:
            forearm(waiting_layer)
        p.restore()
        p.restore()                           # конец отражения: буквы не переворачиваются
        if s.get("zzz"):                      # дрёма: над головой всплывают буквы
            font = p.font()
            for i in range(3):
                rise = (s["zzz"] * 0.45 + i / 3.0) % 1.0
                font.setPixelSize(int(12 + 12 * rise))
                font.setBold(True)
                p.setFont(font)
                p.setPen(QColor(90, 110, 190, int(255 * (1.0 - rise))))
                p.drawText(QPointF(235 + 35 * rise, 55 - 45 * rise), "z")

    def trim_shoulders(self, p, lifted):
        """Когда рука отведена, у туловища и ворота срезаются нарисованные на них «плечи» (и у кожи под майкой):
        иначе видно сразу две пары, неподвижную и ту, что едет с рукавом."""
        keep = QPainterPath()
        keep.addRect(QRectF(0, 0, *self.size))
        for layer in self.layers:
            if layer.kind != "arm" or lifted[layer.side] <= 0.0:
                continue
            side = 1 if layer.side == "l" else -1         # наружу: влево у левой, вправо у правой
            x, y = layer.pivot
            out = side * 16.0 * (1.0 - lifted[layer.side])  # срез выезжает снаружи плавно
            corner = QPainterPath()
            corner.moveTo(x + side * 8 - out, y - 24)
            corner.quadTo(x - side * 7 - out, y - 13, x - side * 8 - out, y + 16)
            corner.lineTo(x - side * 60, y + 16)
            corner.lineTo(x - side * 60, y - 40)
            corner.lineTo(x + side * 8 - out, y - 40)
            corner.closeSubpath()
            keep = keep.subtracted(corner)
        p.setClipPath(keep, Qt.IntersectClip)

    @staticmethod
    def turn(p, pivot, degrees):
        p.translate(pivot[0], pivot[1])
        p.rotate(degrees)
        p.translate(-pivot[0], -pivot[1])

    def draw_blush(self, p, strength):
        """Румянец под глазами: мягкие пятна вдоль наклона лица."""
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        for x, y in CHEEKS:
            glow = QRadialGradient(0, 0, 10)
            glow.setColorAt(0.0, QColor(235, 60, 80, int(150 * strength)))
            glow.setColorAt(1.0, QColor(235, 60, 80, 0))
            p.save()
            p.translate(x, y)
            p.rotate(-12)
            p.scale(1.0, 0.55)
            p.setBrush(glow)
            p.drawEllipse(QPointF(0, 0), 10, 10)
            p.restore()

    def draw_breasts(self, p, layer, chest, breath, press=(0.0, 0.0)):
        """Отдельный слой со своей пружиной: держится за верхний край и качается от движения."""
        x, y = max(-1.0, min(1.0, chest[0])), max(-1.0, min(1.0, chest[1]))
        top = QPointF(layer.x + layer.w / 2, layer.y)
        p.translate(0, -0.35 * breath)              # дышит вместе с туловищем, не раздуваясь
        p.translate(top.x() + x * 3.5, top.y() + y * 3.0)
        p.shear(-x * 0.04, 0)
        p.scale(1.0 - y * 0.02, 1.0 + y * 0.07)
        p.translate(-top)
        if max(press) < 0.01:
            layer.draw(p)
        else:
            self.squeeze(p, layer, press)

    @staticmethod
    def squeeze(p, layer, press):
        """Как юбка, по клеткам: край, на который легло плечо, уходит чуть внутрь."""
        pw, ph = layer.pix.width(), layer.pix.height()
        rows, cols = int(math.ceil(ph / STRIP)), 14
        base = p.worldTransform()
        left, right = press

        def point(u, v):
            bell = math.sin(math.pi * min(1.0, v * 0.85 + 0.08))        # сверху и снизу почти не двигается
            push = left * (1.0 - u) ** 2 - right * u ** 2
            return layer.x + u * layer.w + push * bell * 13.0, layer.y + v * layer.h + (left * (1.0 - u) ** 2
                                                                  + right * u ** 2) * bell * 3.0

        for row in range(rows):
            top = row * STRIP
            tall = min(STRIP, ph - top)
            for col in range(cols):
                sx0, sx1 = pw * col / cols, pw * (col + 1) / cols
                x0, y0 = point(sx0 / pw, top / ph)
                x1, y1 = point(sx1 / pw, top / ph)
                x2, y2 = point(sx0 / pw, (top + tall) / ph)
                wide, high = (sx1 - sx0) * layer.sx, tall * layer.sy
                p.setWorldTransform(QTransform((x1 - x0) / wide, (y1 - y0) / wide,
                                               (x2 - x0) / high, (y2 - y0) / high, x0, y0) * base)
                p.drawPixmap(QRectF(0, 0, wide + 0.3, high + 0.35), layer.pix,
                             QRectF(sx0, top, sx1 - sx0 + 0.3 / layer.sx, tall))
        p.setWorldTransform(base)

    def sway_skirt(self, p, layer, t, swing, pull):
        """Пояс неподвижен, к подолу юбка качается всё сильнее. Если ногу отводят,
        край юбки с этой стороны тянется за ней: чуть вверх и в сторону."""
        x, y = (max(-1.2, min(1.2, value)) for value in swing)
        out_l = max(0.0, min(1.0, pull.get(("leg", "l"), 0.0) / 24.0))     # насколько отведена нога
        out_r = max(0.0, min(1.0, -pull.get(("leg", "r"), 0.0) / 24.0))
        pw, ph = layer.pix.width(), layer.pix.height()
        rows, cols = int(math.ceil(ph / STRIP)), 16
        base = p.worldTransform()

        def point(u, v):
            """Где на спрайте окажется точка картинки (u, v — доли ширины и высоты)."""
            bell = v ** 1.6
            wave = math.sin(t * 1.9 - v * 2.2) * 0.8 + math.sin(t * 3.1 - v * 4.0) * 0.3
            wide = 1.0 + bell * (max(0.0, -y) * 0.16 - max(0.0, y) * 0.05 + abs(x) * 0.04)
            side = u * 2.0 - 1.0                                # -1 левый край, 1 правый
            left, right = out_l * max(0.0, -side), out_r * max(0.0, side)
            px = layer.x + layer.w / 2 + (u - 0.5) * layer.w * wide + bell * (x * 15.0 + wave) \
                + (min(1.0, v * 3.5) * 14.0 + v * 8.0) * (right - left)
            py = layer.y + v * layer.h * (1.0 - bell * max(0.0, -y) * 0.10 + bell * max(0.0, y) * 0.04) \
                - v * (left + right) * 17.0
            return px, py

        for row in range(rows):
            top = row * STRIP
            tall = min(STRIP, ph - top)
            for col in range(cols):
                sx0, sx1 = pw * col / cols, pw * (col + 1) / cols
                x0, y0 = point(sx0 / pw, top / ph)
                x1, y1 = point(sx1 / pw, top / ph)
                x2, y2 = point(sx0 / pw, (top + tall) / ph)
                wide, high = (sx1 - sx0) * layer.sx, tall * layer.sy
                matrix = QTransform((x1 - x0) / wide, (y1 - y0) / wide,
                                    (x2 - x0) / high, (y2 - y0) / high, x0, y0)
                p.setWorldTransform(matrix * base)
                p.drawPixmap(QRectF(0, 0, wide + 0.3, high + 0.35), layer.pix,      # нахлёст от щелей
                             QRectF(sx0, top, sx1 - sx0 + 0.3 / layer.sx, tall))
        p.setWorldTransform(base)

    def bend(self, p, layer, t, drag, v, amplitude, turn=0.0):
        """Гнёт слой полосками: у корня неподвижен, к кончикам качается всё сильнее."""
        anchor = layer.anchor
        length = max(60.0, layer.y + layer.h - anchor)
        stretch = 1.0 + v * 0.06

        def shift(y):
            depth = max(0.0, y - anchor) / length
            wave = math.sin(t * 1.35 - depth * 2.8 + layer.phase) + 0.35 * math.sin(t * 2.3 - depth * 5.0 + layer.phase * 2)
            return depth * depth * (drag + wave * amplitude)

        def height(y):
            return anchor + (y - anchor) * stretch if y > anchor else y

        cos, sin = math.cos(math.radians(turn)), math.sin(math.radians(turn))
        nx, ny = self.neck

        def point(x, y):
            """Точка волос: у головы поворачивается вместе с ней, к кончикам всё меньше."""
            px, py = x + shift(y), height(y)
            fade = max(0.0, min(1.0, (y - ny) / 260.0))
            weight = 1.0 - fade * fade * (3 - 2 * fade)
            dx, dy = px - nx, py - ny
            return (px + weight * (dx * cos - dy * sin - dx),
                    py + weight * (dx * sin + dy * cos - dy))

        step = STRIP * layer.sy
        rows = int(math.ceil(layer.h / step))
        base = p.worldTransform()
        for row in range(rows):
            source_top = row * STRIP
            source_height = min(STRIP, layer.pix.height() - source_top)
            top = layer.y + source_top * layer.sy
            tall = source_height * layer.sy
            x0, y0 = point(layer.x, top)
            x1, y1 = point(layer.x + layer.w, top)
            x2, y2 = point(layer.x, top + tall)
            # полоска скашивается так, чтобы её края совпали с соседними
            matrix = QTransform((x1 - x0) / layer.w, (y1 - y0) / layer.w,
                                (x2 - x0) / tall, (y2 - y0) / tall, x0, y0)
            p.setWorldTransform(matrix * base)
            extra = min(4, layer.pix.height() - source_top - source_height)     # нахлёст от щелей
            p.drawPixmap(QRectF(0, 0, layer.w, tall + extra * layer.sy), layer.pix,
                         QRectF(0, source_top, layer.pix.width(), source_height + extra))
        p.setWorldTransform(base)

    def draw_head_layer(self, p, layer, s):
        if layer.kind == "mouth":
            opening = s["mouth"]
            if opening <= 0.05:
                layer.draw(p)
                return
            cx, cy = layer.x + layer.w / 2, layer.y + layer.h / 2
            p.setRenderHint(QPainter.Antialiasing)
            p.setPen(QPen(QColor(70, 20, 22), 0.9))
            p.setBrush(QColor(128, 40, 46))
            p.translate(cx, cy)
            p.rotate(-14)
            p.drawEllipse(QPointF(0, opening * 1.3), 4.4, 0.7 + opening * 2.4)
            return
        if layer.kind == "eye_clip":
            self.draw_eye(p, layer.side, s)
            return
        if layer.kind in ("eye_white", "iris", "lash"):
            return                                  # глаз рисуется целиком вместе с ресницами
        layer.draw(p)

    def draw_eye(self, p, side, s):
        parts = self.eyes.get(side)
        if not parts:
            return
        opened = s["eye_" + side]
        dx, dy = s.get("right_eye", (0, 0)) if side == "r" else (0, 0)
        p.translate(dx, dy)
        lash = parts.get("lid")
        if opened < 0.99:
            # Моргание из самих спрайтов: ресницы опускаются к линии закрытого глаза и
            # выгибаются дугой вниз, белок и зрачок сжимаются под ними и пропадают.
            if lash is not None:
                p.save()
                self.squash(p, parts["corners"], opened * 1.45 - 0.45)
            white = max(0.0, opened)
            if white <= 0.08:
                if lash is not None:
                    p.drawPixmap(lash[0], lash[1], QRectF(lash[1].rect()))
                    p.restore()
                return
            if lash is not None:
                p.restore()
                p.save()
            self.squash(p, parts["corners"], white)
            p.setOpacity(min(1.0, (white - 0.08) * 3.0))
        if "eye_white" in parts:
            parts["eye_white"].draw(p)
        iris, clip = parts.get("iris"), parts.get("eye_clip")
        if iris is not None:
            gx, gy = s["gaze"]
            if clip is None:
                p.translate(gx * GAZE_X, gy * GAZE_Y)
                iris.draw(p)
                p.translate(-gx * GAZE_X, -gy * GAZE_Y)
            else:
                buffer = QImage(clip.pix.size(), QImage.Format_ARGB32_Premultiplied)
                buffer.fill(Qt.transparent)
                q = QPainter(buffer)
                q.setRenderHint(QPainter.SmoothPixmapTransform)
                q.drawPixmap(QPointF((iris.x + gx * GAZE_X - clip.x) / clip.sx, (iris.y + gy * GAZE_Y - clip.y) / clip.sy), iris.pix)
                q.setCompositionMode(QPainter.CompositionMode_DestinationIn)
                q.drawPixmap(0, 0, clip.pix)
                q.end()
                p.drawImage(QRectF(clip.x, clip.y, clip.w, clip.h), buffer)
        if "lash" in parts:
            parts["lash"].draw(p)
        if opened < 0.99 and lash is not None:
            p.restore()
            p.save()
            self.squash(p, parts["corners"], opened * 1.45 - 0.45)
            p.drawPixmap(lash[0], lash[1], QRectF(lash[1].rect()))
            p.restore()
