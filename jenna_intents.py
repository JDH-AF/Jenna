# -*- coding: utf-8 -*-
"""Свободные формулировки -> обычная команда, которую понимают быстрые разборщики. Без модели.

Правило осторожности: команда узнаётся, только если понятно каждое слово. «Сколько времени» и
«какое время, Дженна» это вопрос о часах, а «сколько времени варить яйцо» уходит модели.
Новое слово добавляется в нужный список ниже.
"""
import difflib
import re

import jenna_extra
import jenna_fast
from jenna_looks import THINGS

NAMES = {"дженна", "дженни", "джена", "женя"}
# слова вежливости и связки, которые смысл не меняют
FILLERS = set("""а ну эй так слушай скажи скажешь сказать подскажи подскажешь расскажи рассказать покажи назови
глянь посмотри пожалуйста плиз мне нам ка ка-ка же там сейчас щас можешь могла бы будь добра добренька привет
давай хочу хотел хотела узнать знать""".split())


def vocabulary(text):
    return set(text.split())


TIME_ASK = vocabulary("сколько какое какой который точное точный текущее")
TIME_WORDS = vocabulary("время времени час часов часах")
TIME_ALL = TIME_ASK | TIME_WORDS | vocabulary("на по у тебя нас")

WEATHER_MAIN = vocabulary("погода погоду погоды погоде погодой погодка прогноз прогнозу градусов градуса "
                          "температура холодно тепло жарко дождь снег зонт зонтик")
WEATHER_ALL = WEATHER_MAIN | vocabulary("какая какой какую что как сколько по на у нас будет ожидается с за окном "
                                        "улице улица городе идет нужен брать взять ли мне сегодня завтра")
# после «в» это не город
NOT_CITY = vocabulary("понедельник вторник среду четверг пятницу субботу воскресенье выходные неделю неделе "
                      "январе феврале марте апреле мае июне июле августе сентябре октябре ноябре декабре "
                      "доме комнате квартире игре фильме сериале книге космосе целом этом обед полдень полночь")

NEWS_MAIN = vocabulary("новости новостей новостях")
NEWS_ALL = NEWS_MAIN | vocabulary("какие что за свежие свежих последние последних главные сегодня сегодняшние на "
                                  "есть в во из по о про мире происходит нового день у нас интересного")

TIMER_VERBS = vocabulary("поставь постав поставить запусти запустить включи включить заведи завести установи "
                         "установить сделай сделать засеки засечь напомни разбуди")
CANCEL = vocabulary("отмени отменить выключи выключить убери убрать останови остановить сбрось сбросить удали")
LEFT_ALL = vocabulary("сколько времени осталось еще до на конца таймер таймера таймере таймером что с по")

UP = vocabulary("громче погромче прибавь добавь увеличь подними побольше повыше")
DOWN = vocabulary("тише потише убавь уменьши опусти поменьше пониже")
LIGHT_UP = vocabulary("ярче поярче посветлее светлее прибавь добавь увеличь подними побольше повыше")
LIGHT_DOWN = vocabulary("темнее потемнее убавь уменьши опусти поменьше пониже")
SOUND = vocabulary("звук звука громкость громкости музыку музыка")
SCREEN = vocabulary("яркость яркости экран экрана свет")
ADJUST = vocabulary("сделай сделать поставь установи чуть немного еще на процентов процента процент %")

TRACK = vocabulary("трек трека песню песня песенку композицию")
NEXT = vocabulary("следующий следующую следующая следующее дальше другой другую пропусти пропустить переключи")
PREVIOUS = vocabulary("предыдущий предыдущую предыдущая прошлый прошлую")

PLAY = {"включи", "включить", "включай", "вруби", "врубить", "врубай", "запусти", "запустить", "поставь",
        "поставить", "заведи", "открой", "открыть", "зайди", "зайти", "послушать", "посмотреть", "глянуть"}
MUSIC = vocabulary("музыку музыка музон музычку музончик песни песенки")
VIDEO = vocabulary("кино фильм фильмы фильмец сериал сериальчик киношку кино-нибудь")
ANY = vocabulary("что-нибудь что нибудь какую-нибудь какой-нибудь мою мой мои свою немного на")

PC = vocabulary("комп компьютер пк ноутбук ноут компик компухтер")
OFF = vocabulary("выключи выключить выключай выруби вырубить отключи отключить")
REBOOT = vocabulary("перезагрузи перезагрузить перезапусти перезапустить ребутни ребутнуть")

INFINITIVE = {"помахать": "помаши", "прыгнуть": "прыгни", "подпрыгнуть": "подпрыгни", "подмигнуть": "подмигни",
              "спрятаться": "спрячься", "вернуться": "вернись", "потанцевать": "потанцуй",
              "надеть": "надень", "накинуть": "накинь", "снять": "сними", "убрать": "убери"}
WEAR = vocabulary("надень накинь обуй сними убери")
OPEN_NOW = vocabulary("открой запусти включи вруби зайди")          # повелительные: можно ставить после названия
NOT_A_NAME = vocabulary("это этот эту его ее их я ты он она они как что почему зачем когда где кто не ли если")


def words(text):
    s = str(text).lower().replace("ё", "е")
    found = re.findall(r"[а-яa-z0-9]+(?:-[а-яa-z0-9]+)*|%", s)
    while found and found[0] in NAMES:
        found.pop(0)
    while found and found[-1] in NAMES:
        found.pop()
    return found


# плохо расслышанная команда: переспрашиваем сразу, а не отправляем модели
ASK_AGAIN = (
    (r"открой|открыть|запусти|запустить", "Что открыть?"),
    (r"включи|включить|вруби", "Что включить?"),
    (r"выключи|выруби|отключи", "Что выключить?"),
    (r"закрой|закрыть", "Что закрыть?"),
    (r"сверни", "Что свернуть?"),
    (r"поставь|поставить|установи", "Что поставить?"),
    (r"прибавь|убавь|увеличь|уменьши", "Что именно: громкость или яркость?"),
)
# тут человек явно просит что-то придумать или найти: это работа модели
FOR_MODEL = {"напиши", "придумай", "найди", "поиск", "расскажи", "объясни", "чтобы", "не"}
# «и открой», «потом создай»: несколько действий подряд, это тоже модели
SEVERAL = re.compile(r"\b(?:и|потом|затем) (?:открой|запусти|включи|выключи|закрой|поставь|создай|сделай)\b")
STRAY = re.compile(r"(?i)^(\W*(?:(?:дженна|женя)\W+)?(?:открой|открыть|запусти|запустить|включи|вруби|закрой|сверни)),?"
                   r"(?:\s+(?:и|а|э+|эм+|ну)\b,?)+(?=\s+\w)")
SORRY = "Извини, не расслышала. "


# вводные слова в начале фразы: «ну вот, а можешь…»
LEAD = re.compile(r"(?i)^(?:(?:дженна|женя|ну|вот|а|так|эй|слушай|ладно|короче|давай|можешь|пожалуйста|э+|эм+|м{2,}|хм+)"
                  r"\b[\s,.!]*)+(?=\w)")
# как ещё говорят -> как понимают быстрые команды. Новые варианты добавляются сюда.
SYNONYMS = (
    (r"открывай|открой-ка|откройте|открыть|отвори", "открой"),
    (r"запускай|запусти-ка|запустите|запустить", "запусти"),
    (r"включай|включите|включить", "включи"),
    (r"выключай|выключите|выключить", "выключи"),
    (r"закрывай|закройте|закрыть", "закрой"),
    (r"выставь|выстави|выставить|постав|поставить|настрой", "поставь"),
    (r"создайте|создать|осоздай|сазда[йи]|созда", "создай"),
    (r"свернуть|сверните|сверни-ка", "сверни"),
)


def unstutter(text):
    """Приводит команду к привычному виду: «Ну вот, открывай и телеграм» -> «открой телеграм»."""
    s = LEAD.sub("", str(text).strip())
    first = re.match(r"[\w-]+", s)
    if first:
        word = next((to for pattern, to in SYNONYMS if re.fullmatch(pattern, first.group().lower())), None)
        if word:
            s = word + s[first.end():]
    s = STRAY.sub(r"\1", s)
    if re.match(r"(?i)создай ", s):              # частая ослышка
        s = re.sub(r"(?i)\bна (?:столе|стиле|столы|стала)\b", "на рабочем столе", s)
    m = re.fullmatch(r"(?i)создай (?:новый )?файл (?:с расширением|формата|типа) \.?(\w+)(.*)", s.rstrip(" .!"))
    if m and m.group(1).lower() in EXTENSIONS:
        s = f"создай файл Новый файл.{EXTENSIONS[m.group(1).lower()]}{m.group(2)}"
    # одно лишнее или перевранное слово перед «яркость на 80» не мешает
    m = re.fullmatch(r"(?i)(?:([а-яё]+) )?(яркость|громкость|звук) (?:на )?(\d{1,3})(?: ?%| процент\w*)?[.!]?", s)
    if m and (m.group(1) or "").lower() not in STEP_WORDS:
        s = f"{m.group(2).lower().replace('звук', 'громкость')} {m.group(3)}"
    # команда из одного слова, расслышанная почти верно: «станцу» -> «станцуй»
    word = s.strip(" .!,?").lower()
    if word.isalpha():
        close = difflib.get_close_matches(word, OWN_WORDS, n=1, cutoff=0.8)
        if close:
            s = close[0]
    return re.sub(r"(?i)^(сними|надень|убери|накинь) (?:шаг|шар|шарв|шалф)\b", r"\1 шарф", s)


OWN_WORDS = ["станцуй", "потанцуй", "прыгни", "подпрыгни", "подмигни", "помаши", "спрячься", "вернись"]
EXTENSIONS = {"python": "py", "питон": "py", "пайтон": "py", "py": "py", "txt": "txt", "текст": "txt",
              "md": "md", "json": "json", "csv": "csv", "html": "html"}
STEP_WORDS = {"не", "прибавь", "добавь", "увеличь", "подними", "убавь", "уменьши", "опусти"}


def follow_up(text, last):
    """«Давай на 80» сразу после команды про яркость или звук -> «яркость 80»."""
    m = re.fullmatch(r"(?i)(?:(?:поставь|сделай|лучше|теперь) )?на (\d{1,3})(?: ?%| процент\w*)?[.!]?", text)
    return f"{last} {m.group(1)}" if m and last else text


def misheard(text, voice=True):
    """Переспрос для непонятой команды или None: тогда пусть отвечает модель.
    Напечатанное переспрашивается, только если просили что-то открыть."""
    said = words(unstutter(text))
    core = [w for w in said if w not in FILLERS]
    if not core or len(core) > 12 or "?" in str(text) or set(said) & FOR_MODEL or SEVERAL.search(" ".join(said)):
        return None
    question = next((q for verbs, q in ASK_AGAIN if re.fullmatch(verbs, core[0])), None)
    if not voice:
        return "Не нашла такое. Что открыть?" if question == "Что открыть?" else None
    if question is None and core[0] != "сделай":
        return None
    have = set(core)
    if "таймер" in have:
        question = "На сколько поставить таймер?"
    elif have & {"звук", "звука", "громкость", "громкости"}:
        question = "Что сделать со звуком?"
    elif have & {"яркость", "яркости"}:
        question = "Что сделать с яркостью?"
    return SORRY + question if question else None


def canonical(text, modules=()):
    """Обычная команда или None: тогда фраза разбирается как есть."""
    if len(str(text)) > 90:
        return None
    said = words(text)
    if not said or "не" in said:                      # с отрицанием не угадываем
        return None
    core = [w for w in said if w not in FILLERS]
    for check in (_timer, _time, _weather, _news, _sound, _track, _power, _clothes):
        result = check(said, core)
        if result:
            return result
    return _open(said, core, modules)


def _timer(said, core):
    have = set(core)
    if "осталось" in have and have <= LEFT_ALL:
        return "сколько осталось на таймере" if any(w.startswith("таймер") for w in core) else "сколько осталось"
    if have & {"таймер", "таймеры"} and have & CANCEL and have <= CANCEL | {"таймер", "таймеры", "все"}:
        return "отмени таймер"
    if not (have & {"таймер", "засеки", "засечь"} or (have & {"напомни", "разбуди"} and "через" in have)):
        return None
    rest = " ".join(w for w in core if w not in TIMER_VERBS | {"таймер", "на", "через"})
    return f"поставь таймер на {rest}" if rest and jenna_extra.parse_duration(rest) else None


def _time(said, core):
    have = set(core)
    if not have & TIME_WORDS or not have <= TIME_ALL:
        return None
    if have & TIME_ASK or "часах" in have or have <= {"время", "час"}:
        return "который час"
    return None


def _weather(said, core):
    if not set(said) & WEATHER_MAIN:
        return None
    city, rest, i = [], [], 0
    while i < len(said):                              # «в гомеле», «в нижнем новгороде»
        if said[i] in ("в", "во"):
            i += 1
            while i < len(said) and said[i] not in WEATHER_ALL | FILLERS and len(city) < 2:
                city.append(said[i])
                i += 1
            continue
        rest.append(said[i])
        i += 1
    if set(city) & NOT_CITY or any(w.isdigit() for w in city):
        return None
    if not set(rest) <= WEATHER_ALL | FILLERS:
        return None
    result = "какая погода" + (" завтра" if "завтра" in rest else "")
    return result + (" в " + " ".join(city) if city else "")


def _news(said, core):
    have = set(said)
    asked_about_world = "нового" in have and have & {"мире", "стране"}
    if not (have & NEWS_MAIN or asked_about_world):
        return None
    country = ""
    for word in core:
        if word in NEWS_ALL or word == "стране":
            continue
        found = jenna_extra.find_country(word)
        if not found or country:
            return None
        country = word
    return f"новости {country}".strip()


def _sound(said, core):
    core = jenna_extra.digits(" ".join(core)).split()
    have = set(core)
    if not have:
        return None
    numbers = [w for w in core if w.isdigit()]
    plain = have - set(numbers)
    if have & {"звук"} and have & (OFF | {"включи", "включить"}) and have <= OFF | {"включи", "включить", "звук"}:
        return "выключи звук"                         # это клавиша «без звука», она же включает обратно
    for nouns, up, down, name, more, less in (
            (SOUND, UP, DOWN, "громкость", "громче", "тише"),
            (SCREEN, LIGHT_UP, LIGHT_DOWN, "яркость", "ярче", "темнее")):
        clear = vocabulary("громче погромче тише потише") if name == "громкость" else \
            vocabulary("ярче поярче посветлее светлее темнее потемнее")
        if not (have & (nouns | clear)) or not plain <= nouns | up | down | ADJUST | clear:
            continue
        if numbers and "на" in have and have & (up | down):
            return None                              # «убавь на 20» это шаг, а не уровень
        if len(numbers) == 1 and have & nouns:
            return f"{name} {numbers[0]}"
        if numbers:
            return None
        if have & up and not have & down:
            return more
        if have & down and not have & up:
            return less
    return None


def _track(said, core):
    have = set(core)
    if have & {"пауза", "паузу"} and have <= {"пауза", "паузу", "на", "поставь", "поставить"} | TRACK | MUSIC | VIDEO | {"видео"}:
        return "пауза"
    stop = {"останови", "остановить", "приостанови", "выключи", "выключить", "выруби"}
    if have & stop and have & (MUSIC | TRACK | {"видео"}) and have <= stop | MUSIC | TRACK | {"видео"}:
        return "пауза"
    allowed = NEXT | PREVIOUS | TRACK | {"включи", "поставь", "на", "эту"}
    if not have & (TRACK | {"пропусти", "переключи"}) or not have <= allowed:
        return None
    if have & PREVIOUS:
        return "предыдущий трек"
    return "следующий трек" if have & NEXT else None


def _power(said, core):
    have = set(core)
    for verbs, command in ((OFF, "выключи компьютер"), (REBOOT, "перезагрузи компьютер")):
        if have & verbs and have & PC and have <= verbs | PC:
            return command
    return None


def _clothes(said, core):
    fixed = [INFINITIVE.get(w, w) for w in core]
    verbs = [w for w in fixed if w in WEAR]
    things = [w for w in fixed if w not in WEAR | {"свой", "свою", "свои"}]
    if len(verbs) == 1 and len(things) == 1 and any(re.match(rf"(?:{t[0]})", things[0]) for t in THINGS):
        return f"{verbs[0]} {things[0]}"
    return None


def _open(said, core, modules):
    """Модули (музыка и кино), сайты и программы: любой порядок слов."""
    fixed = [INFINITIVE.get(w, w) for w in core]
    if fixed != core and len(fixed) <= 2:             # «можешь помахать», «можешь подмигнуть»
        return " ".join(fixed)
    have = set(core)
    asked = bool(have & PLAY) or bool(set(said) & {"давай", "хочу"})
    target = [w for w in core if w not in PLAY]
    if asked and target:
        name = " ".join(w for w in target if w not in ANY)
        for module in modules:
            if name and max(jenna_fast.score(name, n) for n in [module["name"], *module.get("say", [])]) >= 0.8:
                return f"включи {module['name']}"
        for kind, command in ((MUSIC, "включи музыку"), (VIDEO, "включи кино")):
            if set(target) & kind and set(target) <= kind | ANY:
                return command
        if set(said) & {"послушать"} and set(target) <= ANY:
            return "включи музыку"
    verbs = [w for w in core if w in PLAY]
    if len(verbs) != 1 or not target or len(target) > 3 or set(target) & NOT_A_NAME:
        return None
    name = " ".join(w for w in target if w not in ("на", "в"))
    known = name in jenna_fast.SITES or name in jenna_fast.SYSTEM
    if known or (core[-1] == verbs[0] and verbs[0] in OPEN_NOW):      # «ютуб открой», «террарию запусти»
        return f"открой {name}"
    if core[0] == verbs[0] and core != said:          # «открой мне террарию» без лишних слов
        return f"{'открой' if verbs[0] in ('зайди', 'зайти') else verbs[0]} {' '.join(target)}"
    return None
