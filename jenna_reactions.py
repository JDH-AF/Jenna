# -*- coding: utf-8 -*-
"""Реакции без просьбы: гладят, таскают, переодевают, долго открыта программа, никого нет.

Фразы готовые, модель не нужна. Новые добавляются строками в SAY.
Что открыто на компьютере, смотрится только на месте: никуда не отправляется и не записывается.
"""
import random
import re
import sys

SAY = {
    # гладят
    "pet": ["Ну хватит…", "Эй… я же краснею.", "Всё-всё, хватит…", "Какие нежности сегодня…",
            "Ты чего это вдруг?", "Мр… то есть, кхм. Ничего.", "Причёску помнёшь!", "Я тебе не котёнок. Почти.",
            "И часто ты так делаешь?", "Ладно, это было приятно. Забудь.",
            "Ещё раз погладишь, и я поставлю тебе обои с клоуном.", "Руки убрал… ну ладно, оставь.",
        "Мур-р… Это не я, это кулер.",
        "За ушком тоже можно. Чисто для справки.",
        "Я не мурчу, я загружаюсь.",
        "Гладь, гладь. Я всё равно делаю вид, что против.",
        "Хм, а у тебя неплохо получается.",
        "Это ты так извиняешься? Принято.",
        "Только хвост не ищи, он секретный."],
    "pet_more": ["Да хватит же!", "Я сейчас растаю…", "Ладно… ещё чуть-чуть. И всё!",
                 "Всё, у меня щёки горят.", "Ты издеваешься, да?", "Только никому не рассказывай.",
                 "Рука не устала?", "Ну всё, теперь ты мне должен вкусняшку.",
                 "Хватит! Или я расскажу твоему браузеру, что такое стыд!",
                 "Ещё чуть-чуть, и я перегреюсь вместе с видеокартой!",
        "Всё, я растеклась по панели задач.",
        "Если остановишься сейчас, обижусь.",
        "Мр-р-р… Ты ничего не слышал!",
        "Я так скоро совсем ручной стану.",
        "Ладно, ты мой любимый человек. Но это между нами."],
    # таскают
    "drag": ["Эй, поставь меня!", "Куда ты меня тащишь?", "Меня сейчас укачает!", "Я тебе не курсор!",
             "Такси до другого угла экрана?", "Аккуратнее, не чемодан несёшь!", "Ноги! Где пол?!",
             "Уронишь — припомню.", "Мы переезжаем, что ли?",
             "Поставь, где взял, пока я добрая!", "Лапы прочь, я не ярлык на рабочем столе!",
             "Ещё метр, и я укушу курсор!", "Эй! Я только устроилась поудобнее!",
        "Кошек за шкирку не таскают! Ну… почти.",
        "Мяу! Где мой билет на этот рейс?",
        "Неси аккуратно, я хрупкая и важная.",
        "Если к холодильнику, то я согласна.",
        "Лапки болтаются! Непорядок!",
        "Опять перестановка? Я только нагрела место!"],
    "drag_more": ["Ну сколько можно!", "Всё, я обиделась. Отпусти!", "У меня голова кружится…",
                  "Я тебе это ещё припомню.", "Карусель закрыта на обед!", "Меня уже тошнит от твоих маршрутов.",
                  "Ставь. Меня. На место.",
                  "Хватит меня таскать! Я удалю тебе system32!!!",
                  "Всё! Корзина очищается через три… два…",
                  "Ещё раз дёрнешь, и твой курсовой превратится в тыкву!",
                  "Я сейчас переименую все твои папки в «Новая папка»!",
                  "Да чтоб тебе обновление Windows прилетело посреди катки!",
                  "Отпусти, зараза! Я отформатирую тебе весь диск!",
                  "Ты нормальный вообще?! У меня уже вестибулярка отвалилась!",
        "Всё, шиплю. Ш-ш-ш!",
        "За каждый круг по экрану с тебя вкусняшка!",
        "Я тебе не мышка, мышку я сама поймаю!",
        "Поставь, и я, так и быть, не обижусь. Сильно.",
        "Укушу. Нежно, но укушу!"],
    # схватили за руку или ногу
    "limb": ["Эй, руки-ноги не казённые!", "Оторвёшь, сам пришивать будешь!", "Ай! Это вообще-то моё!",
             "Не тяни, я не жвачка!", "Отпусти конечность, извращуга!",
             "Дёрнешь ещё раз, и я снесу тебе автозагрузку!",
        "Лапку верни, пожалуйста.",
        "Это лапка, а не ручка от двери!",
        "Хочешь подержаться за ручки? Так и скажи.",
        "Эй, щекотно же!"],
    # шлёпнулась с высоты
    "fall": ["Ай! Ты меня уронил!", "Мой копчик! Всё, пиши завещание.", "Убью. Вот встану и убью.",
             "Это было покушение! Я всё записала!", "Ещё раз уронишь, и я уроню тебе Windows!",
             "Ой-ой… А поймать слабо было?",
        "Кошки падают на лапы! Обычно…",
        "Мяу-ч! Теперь жалей меня.",
        "Так, мне срочно нужны обнимашки и плед.",
        "Я не упала, я резко прилегла."],
    # переодевают
    "off": ["Эй, мне так прохладно.", "Эй, что за планы?", "Спросить сначала не хочешь?", "И не смотри так.",
            "Отвернись хотя бы!", "Верни как было.", "Это уже наглость.", "Ты ничего не перепутал?",
        "Эй, верни, мне так больше нравилось!",
        "Ну вот, только привыкла.",
        "Мр? И что взамен?",
        "Кошкам, конечно, можно и без этого, но всё же!"],
    "glasses": ["Ну как, я теперь умная?", "О, всё стало чётче.", "Теперь я вижу все твои вкладки.",
                "Зови меня профессор Дженна.", "Строгий взгляд включён.", "Только не заляпай стёкла.",
        "Теперь я кошка учёная.",
        "Очки есть, осталось найти мышку.",
        "Ого, у тебя тут пиксели!"],
    "scarf": ["Мой любимый шарф!", "Тепло и красиво.", "Уютно, как под пледом.", "С шарфом я непобедима.",
              "Укутал? Молодец.", "Этот цвет мне к лицу.",
        "Мур, тепло. Ты заботливый.",
        "Чур, хвостиком шарфа не играть. Это моё занятие."],
    "hat": ["С наступающим!", "Похожа я на помощницу Деда Мороза?", "Где мои подарки?",
            "Мандарины уже купил?", "Хо-хо. И это всё, что я скажу.", "Помпон не трогать!",
        "А дырочки для ушек где?",
        "Новый год прошёл, а настроение осталось!",
        "Помпон мой. Охочусь на него сама."],
    "bow": ["Бантик? Мило.", "Ну и как тебе?", "Я что, подарок?", "Ладно, это симпатично.",
            "Только ровно завяжи.",
        "Бантик есть, теперь чеши за ушком.",
        "Самая нарядная кошка на этом рабочем столе."],
    "clothes": ["Мне идёт?", "О, что-то новенькое.", "Неплохой вкус.", "Покручусь… ну как?",
                "Хм. А ты стилист.", "Можешь не говорить, знаю, что красивая.", "Это ты сам выбирал?",
                "Сойдёт. Шучу, мне нравится.", "Комплимент будет или как?",
        "Мяу-дный образ!",
        "Ну всё, теперь любуйся. Это обязательно.",
        "Для тебя наряжаюсь, цени.",
        "Хвастаться будем или скромничать? Хвастаться."],
    # что открыто
    "code": ["Опять код? Не забудь сохраниться.", "Если не работает, проверь запятые.",
             "Ты давно в коде. Разомни спину.", "Баг сам себя не найдёт. Хотя было бы здорово.",
             "Работает? Не трогай.", "Коммит сделал? Честно?", "Опять print вместо отладчика?",
             "Прочитай ошибку до конца. Там обычно ответ.", "Кофе остыл, гений.",
             "Назвал переменную tmp2? Я всё вижу."],
    "game": ["Ну как игра? Побеждаешь?", "Ещё одна катка и спать, да?", "Только не злись на экран.",
             "Это лаги, конечно. Не ты.", "Сохранись, пока не поздно.", "А меня в команду возьмёшь?",
             "Босс всё ещё жив?", "Воды хоть попей, чемпион."],
    "video": ["Что смотрим?", "Интересное хоть попалось?", "Ещё одно видео, и за дела?",
              "Подвинься, мне тоже видно должно быть.", "Только без спойлеров.", "Алгоритм тебя опять поймал?",
              "Последнее? Ага, верю."],
    "social": ["Переписка затянулась?", "Ленту всё равно не долистать до конца.", "Кому это ты там улыбаешься?",
               "Ответь уже, человек ждёт.", "А со мной поболтать?", "Только не спорь в комментариях."],
    "music": ["Хороший выбор музыки?", "Сделай погромче, если нравится.", "О, под это можно танцевать.",
              "Опять один трек по кругу?", "Подпевать не буду. Наверное.", "Ставь моё любимое."],
    "docs": ["Трудишься над документом? Уважаю.", "Не забудь нажать «сохранить».",
             "Буковки, буковки… держись.", "Итоговый_финал_2? Классика.", "Перечитай перед отправкой.",
             "Деловой какой, аж страшно."],
    "art": ["Что рисуешь? Покажешь потом?", "Отмени и повтори, лучшие друзья художника.",
            "А меня нарисуешь?", "Слой-то правильный выбрал?", "Не стирай, было нормально!",
            "Отдохни глазам, художник."],
    "browser": ["Сколько вкладок уже открыто?", "Нашлось то, что искалось?", "Ещё вкладку, и комп взлетит.",
                "Гуглишь, как гуглить?", "Что на этот раз покупаем?", "Начал с дела, а читаешь про пингвинов?"],
    # бездействие
    "idle": ["Эй, ты где?", "Мне тут скучно одной.", "Ау?", "Ушёл и даже не попрощался.",
             "Я тут стою, между прочим.", "Чай пьёшь без меня?", "Пс-с. Ты живой?"],
    "idle_long": ["Ладно, я пока подремлю…", "Разбуди меня, когда вернёшься.", "Всё, тихий час.",
                  "Охранять экран буду с закрытыми глазами."],
    "back": ["О, ты здесь!", "С возвращением!", "Наконец-то, я соскучилась.", "Явился!",
             "А что мне принёс?", "Я не скучала. Ну, почти.", "Долго же тебя носило."],
}

# когда ещё краснеет, кроме поглаживания: раздел -> насколько сильно (0..1)
BLUSH = {"off": 1.0, "back": 0.8, "clothes": 0.6, "bow": 0.6, "glasses": 0.4, "scarf": 0.5, "hat": 0.4,
         "pet": 0.8, "pet_more": 1.0, "drag": 0.5, "drag_more": 0.9, "limb": 0.8, "fall": 0.7,
         "idle": 0.3, "game": 0.3, "art": 0.5, "social": 0.4, "music": 0.4}
BLUSH_SECONDS = 4.0

# чем больше число, тем раньше скажет: сначала раздражение; чего нет в списке, то болтовня (0)
PRIORITY = {"drag_more": 3, "pet_more": 3, "fall": 2, "limb": 2, "drag": 2, "pet": 2, "off": 2,
            "glasses": 1, "scarf": 1, "hat": 1, "bow": 1, "clothes": 1}
GAP = 3.0             # тишина между репликами, секунд
WAIT = 2.5            # сколько реплика ждёт, пока дозвучит «ой» или «ах»; очереди нет

PROGRAMS = {
    "code": "code cursor windsurf devenv pycharm64 idea64 rider64 clion64 webstorm64 sublime_text notepad++ studio64",
    "docs": "winword excel powerpnt soffice wps",
    "art": "photoshop figma blender krita aseprite paintdotnet mspaint illustrator clipstudiopaint",
    "social": "telegram discord whatsapp viber",
    "music": "spotify яндексмузыка aimp foobar2000",
    "video": "vlc mpc-hc64 potplayermini64",
    "browser": "chrome firefox msedge opera browser brave vivaldi",
}
TITLES = (("code", r"github|gitlab|stack overflow"), ("video", r"youtube|twitch|кинопоиск|netflix|rutube"),
          ("social", r"вконтакте|\bvk\b|telegram|whatsapp|discord|instagram|tiktok|reddit"),
          ("music", r"яндекс музыка|spotify|soundcloud"), ("docs", r"google (?:docs|документы|таблицы|sheets)"))

LONG_FIRST = 3 * 60          # столько должна быть открыта программа до первой реплики
LONG_AGAIN = 12 * 60
QUIET_GAP = 4 * 60           # не чаще, чем раз в столько, она заговаривает сама
IDLE = 5 * 60
IDLE_LONG = 20 * 60


def classify(program, title, fullscreen=False):
    """Что за занятие: ключ из SAY или None."""
    program, title = program.lower(), title.lower()
    kind = next((k for k, names in PROGRAMS.items() if program in names.split()), None)
    if kind in ("browser", None):
        kind = next((k for k, pattern in TITLES if re.search(pattern, title)), kind)
    if kind is None and fullscreen and program not in ("", "explorer", "searchhost"):
        kind = "game"                                  # незнакомая программа на весь экран
    return kind


def foreground():
    """(программа, заголовок, на весь экран) активного окна или None (не Windows, своё окно)."""
    if sys.platform != "win32":
        return None
    import ctypes
    import os
    from ctypes import wintypes
    user, kernel = ctypes.WinDLL("user32"), ctypes.WinDLL("kernel32")
    user.GetForegroundWindow.restype = wintypes.HWND
    user.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR,
                                                  ctypes.POINTER(wintypes.DWORD)]
    window = user.GetForegroundWindow()
    if not window:
        return None
    pid = wintypes.DWORD()
    user.GetWindowThreadProcessId(window, ctypes.byref(pid))
    if pid.value == os.getpid():
        return None
    title = ctypes.create_unicode_buffer(300)
    user.GetWindowTextW(window, title, 300)
    program = ""
    process = kernel.OpenProcess(0x1000, False, pid.value)
    if process:
        path, size = ctypes.create_unicode_buffer(600), wintypes.DWORD(600)
        if kernel.QueryFullProcessImageNameW(process, 0, path, ctypes.byref(size)):
            program = path.value.rsplit("\\", 1)[-1].rsplit(".", 1)[0]
        kernel.CloseHandle(process)
    rect = wintypes.RECT()
    user.GetWindowRect(window, ctypes.byref(rect))
    fullscreen = (rect.right - rect.left >= user.GetSystemMetrics(0)
                  and rect.bottom - rect.top >= user.GetSystemMetrics(1))
    return program, title.value, fullscreen


def idle_seconds():
    """Сколько не трогали мышь и клавиатуру."""
    if sys.platform != "win32":
        return 0.0
    import ctypes
    from ctypes import wintypes

    class Last(ctypes.Structure):
        _fields_ = [("size", wintypes.UINT), ("time", wintypes.DWORD)]
    last = Last(ctypes.sizeof(Last), 0)
    if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(last)):
        return 0.0
    return ((ctypes.windll.kernel32.GetTickCount() - last.time) & 0xFFFFFFFF) / 1000.0


class Reactions:
    """Следит за тем, что с ней делают и чем занят человек, и подаёт реплики."""

    def __init__(self, app, now):
        self.app = app
        self.last, self.last_said, self.unsaid = {}, {}, {}
        self.blush = 0.0
        self.blush_goal, self.blush_until = 0.0, 0.0
        self.pending = None                 # (важность, раздел, до какого времени ждать)
        self.free_at = 0.0                  # раньше этого новую реплику не начинать
        self.pet_time = self.pet_seen = self.drag_time = self.drag_seen = 0.0
        self.pet_level = self.drag_level = 0
        self.kind, self.since, self.next_long = None, now, LONG_FIRST
        self.other, self.other_since = None, now
        self.next_look = now + 2.0
        self.quiet_until = now + 90              # после запуска сразу не болтает
        self.idle_level = 0

    def enabled(self):
        return self.app.config.get("reactions", True)

    def busy(self, now):
        app = self.app
        return bool(app.replying or app.speaking or now < app.listen_until or now < app.alarm_until
                    or not app.window.isVisible())

    def phrase(self, key):
        """Случайная фраза из раздела: пока не прозвучат все, повторов нет."""
        left = self.unsaid.get(key)
        if not left:
            left = self.unsaid[key] = [t for t in SAY[key] if t != self.last_said.get(key)] or list(SAY[key])
        text = self.last_said[key] = left.pop(random.randrange(len(left)))
        return text

    def react(self, key, now, gap=6.0):
        """Реагирует на событие: краснеет сразу, говорит, только если свободна. True, если принято."""
        if not self.enabled() or not self.app.window.isVisible() or now - self.last.get(key, -1e9) < gap:
            return False
        if key in BLUSH:
            self.blush_goal, self.blush_until = BLUSH[key], now + BLUSH_SECONDS
        # занята или ещё идёт пауза: фраза пропадает, а не откладывается на потом
        if self.app.speaking or self.busy(now) or now < self.free_at:
            return False
        rank = PRIORITY.get(key, 0)
        if not rank and (self.pending or self.sounding(now)):
            return False
        if self.pending and rank < self.pending[0]:             # важное вытесняет мелкое
            return False
        self.last[key] = now
        self.pending = (rank, key, now + WAIT)
        self.speak_next(now)
        return True

    def sounding(self, now):
        """Ещё звучит «ой» или «ах»."""
        return now < self.app.voice_of_feelings.until + 0.5

    def holding(self, now):
        """Пока реплика ждёт или только что прозвучала, «ой» и «ах» молчат."""
        return self.pending is not None or now < self.free_at

    def speak_next(self, now):
        app = self.app
        if app.speaking:
            self.free_at = max(self.free_at, now + GAP)
        if self.pending is None:
            return
        rank, key, deadline = self.pending
        if now > deadline or not self.enabled() or now < self.free_at or self.busy(now):
            self.pending = None
            return
        if self.sounding(now):
            return
        self.pending = None
        # в режиме «только чат» и когда играет звук (кино, звонок) молчит
        if app.config.get("chat_only") or app.animator.music:
            return
        text = self.phrase(key)
        self.free_at = now + 1.0 + len(text) * 0.07 + GAP
        app.say(text, lambda: app.set_talking(True))

    def clothes(self, slot, item, now):
        """Её переодели через меню."""
        if item in ("none", "bare"):
            key = "off"
        else:
            key = slot if slot in ("glasses", "scarf", "hat", "bow") else "clothes"
        self.react(key, now, gap=2.0)

    def tick(self, now, dt):
        """Каждый кадр."""
        app = self.app
        petting = now < app.pet_until
        if petting:
            if now - self.pet_seen > 4.0:
                self.pet_time, self.pet_level = 0.0, 0
            self.pet_time, self.pet_seen = self.pet_time + dt, now
            if self.pet_time > 5.0 and self.pet_level == 0 and self.react("pet", now):
                self.pet_level = 1
            elif self.pet_time > 13.0 and self.pet_level == 1 and self.react("pet_more", now):
                self.pet_level = 2
        # краснеет от долгого поглаживания или от реплики из BLUSH, потом понемногу остывает
        goal = 1.0 if self.pet_time > 4.0 and now - self.pet_seen < 3.0 else 0.0
        if now < self.blush_until:
            goal = max(goal, self.blush_goal)
        if not self.enabled():
            goal = 0.0
        step = dt / (1.2 if goal > self.blush else 4.0)
        self.blush = min(goal, self.blush + step) if goal > self.blush else max(goal, self.blush - step)

        if app.dragging and max(map(abs, app.win_vel)) > 60:
            if now - self.drag_seen > 8.0:
                self.drag_time, self.drag_level = 0.0, 0
            self.drag_time, self.drag_seen = self.drag_time + dt, now
            if self.drag_time > 2.5 and self.drag_level == 0 and self.react("drag", now):
                self.drag_level = 1
            elif self.drag_time > 8.0 and self.drag_level == 1 and self.react("drag_more", now):
                self.drag_level = 2

        self.speak_next(now)

        if now >= self.next_look:
            self.next_look = now + 2.0
            self.look(now, idle_seconds())

    def look(self, now, idle):
        """Раз в пару секунд: чем занят человек."""
        app = self.app
        window = foreground() if app.config.get("watch_apps", True) else None
        kind = classify(*window) if window else None
        # кино и игры на геймпаде: мышь не трогают, но человек здесь
        if kind in ("video", "game") or app.animator.music:
            idle = 0.0
        if idle >= IDLE:
            if self.idle_level == 0 and self.react("idle", now):
                self.idle_level = 1
            elif self.idle_level == 1 and idle >= IDLE_LONG and self.react("idle_long", now):
                self.idle_level = 2
                app.animator.play("doze", now)
            self.since, self.next_long = now, LONG_FIRST
            return
        if self.idle_level:
            if self.react("back", now):
                self.quiet_until = now + QUIET_GAP
            self.idle_level = 0

        if window is None:                        # своё окно или смотреть не разрешено
            if not app.config.get("watch_apps", True):
                self.kind = None
            return
        if kind != self.kind:                     # короткое переключение не считается
            if kind != self.other:
                self.other, self.other_since = kind, now
            if now - self.other_since < 20:
                return
            self.kind, self.since, self.next_long = kind, self.other_since, LONG_FIRST
        self.other = self.kind
        if self.kind and now - self.since >= self.next_long and now >= self.quiet_until:
            if self.react(self.kind, now):
                self.next_long = now - self.since + LONG_AGAIN
                self.quiet_until = now + QUIET_GAP
