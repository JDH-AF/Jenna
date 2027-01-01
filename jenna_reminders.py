# -*- coding: utf-8 -*-
"""Напоминания и будильник: разбор фразы, хранение в reminders.json, что пора назвать."""
import datetime as dt
import re

import jenna_extra
from jenna_config import ROOT, read_json, save_json

PATH = ROOT / "reminders.json"
LATE = 90                       # секунд: позже этого напоминание считается пропущенным

TRIGGER = re.compile(r"^(?:(?:дженна|женя|а|ну|так|пожалуйста|можешь|мне) )*"
                     r"(напомни(?:ть)?|разбуди(?:ть)?|(?:поставь|заведи|установи) (?:будильник|напоминание))\b")
LIST = re.compile(r"(?:(?:дженна|а|ну) )*(?:(?:какие|покажи|перечисли|список)(?: у (?:меня|тебя))?(?: есть)?(?: мои)? )?"
                  r"(?:напоминани[яей]|будильники)(?: (?:есть|стоят))?")
CANCEL = re.compile(r"(?:(?:дженна|а|ну) )*(?:отмени|удали|убери|выключи)(?P<all> все)?(?: мо[йеи])? "
                    r"(?:напоминани[еяй]|будильник[и]?)(?: (?:про|о|об|на) (?P<what>.+))?")
UNIT = r"(?:час(?:а|ов)?|мин(?:ут[аыу]?|уточк[уи])?|сек(?:унд[аыу]?)?|полчаса|полминуты)"
AFTER = re.compile(rf"\bчерез ((?:(?:\d+|пол(?:тора|торы)?|пару|и|с половиной|{UNIT})(?: |$))+)")
AT = re.compile(r"\b(?:в|на) (?P<h>\d{1,2}|час(?= (?:дня|ночи))|полдень|полночь)(?:(?::| )(?P<m>\d\d?))?"
                r"(?: час(?:а|ов)?)?(?: (?P<mm>\d{1,2}) минут\w*)?(?: (?P<part>утра|дня|вечера|ночи))?(?= |$)")
OTHER_DAY = re.compile(r"\b(?:понедельник|вторник|сред[уа]|четверг|пятниц[уа]|суббот[уа]|воскресенье|послезавтра|"
                       r"январ\w|феврал\w|марта|апрел\w|мая|июн\w|июл\w|августа|сентябр\w|октябр\w|ноябр\w|декабр\w|"
                       r"через (?:\d+ )?(?:день|дня|дней|недел\w+|месяц\w*))\b")


def clean(text):
    s = str(text).lower().replace("ё", "е")
    s = re.sub(r"(?<=\d)[.](?=\d\d)", ":", s)
    s = re.sub(r"[^a-zа-я0-9: -]|(?<!\d):|:(?!\d)", " ", s)
    return jenna_extra.digits(" ".join(s.split()))


def when_at(match, now, wake, tomorrow):
    """Ближайшее подходящее время или None."""
    word, part = match["h"], match["part"]
    hour = {"час": 1, "полдень": 12, "полночь": 0}.get(word)
    hour = int(word) if hour is None else hour
    minute = int(match["m"] or match["mm"] or 0)
    if hour > 23 or minute > 59:
        return None
    if part in ("дня", "вечера") and hour < 12:
        hour += 12
    elif part in ("ночи", "утра") and hour == 12:
        hour = 0
    day = now + dt.timedelta(days=1 if tomorrow else 0)
    base = day.replace(hour=hour, minute=minute, second=0, microsecond=0)
    options = [base]
    # «в семь» без уточнения: будильник утром, напоминание — что раньше наступит
    if not part and not wake and not tomorrow and 1 <= hour < 12 and match["m"] is None:
        options.append(base + dt.timedelta(hours=12))
    future = [o for o in options if o > now]
    return min(future) if future else base + dt.timedelta(days=1)


def clock(when, now):
    days = (when.date() - now.date()).days
    day = "" if days == 0 else "завтра " if days == 1 else when.strftime("%d.%m ")
    return f"{day}в {when:%H:%M}"


class Reminders:
    def __init__(self, path=PATH):
        self.path = path
        saved = read_json(path, [])
        self.items = [i for i in saved if isinstance(i, dict) and "at" in i] if isinstance(saved, list) else []

    def save(self):
        save_json(self.path, self.items)

    def command(self, text, now=None):
        """Ответ, если фраза про напоминания, иначе None."""
        now = now or dt.datetime.now()
        s = clean(text)
        if LIST.fullmatch(s):
            return self.listing(now)
        found = CANCEL.fullmatch(s)
        if found:
            return self.cancel(found["what"], bool(found["all"]), now)
        trigger = TRIGGER.match(s)
        if not trigger:
            return None
        wake = trigger[1].startswith("разбуди") or "будильник" in trigger[1]
        rest = s[trigger.end():].strip()
        if OTHER_DAY.search(rest):
            return "Пока умею только на сегодня, на завтра или «через …» минут и часов. Не поставила."
        after, at = AFTER.search(rest), AT.search(rest)
        when, used = None, None
        if after:
            seconds = jenna_extra.parse_duration(after[1].strip())
            if seconds:
                when, used = now + dt.timedelta(seconds=seconds), after
        elif at:
            when, used = when_at(at, now, wake, bool(re.search(r"\bзавтра\b", rest))), at
        if when is None:
            # «напомни, как меня зовут» — обычный вопрос; будильник без времени переспрашивает
            if wake or "напоминание" in trigger[1]:
                return "Не поняла время. Скажи, например: «разбуди в 7:30» или «напомни через 10 минут чай»."
            return None
        what = rest[:used.start()] + " " + rest[used.end():]
        what = re.sub(r"\b(?:сегодня|завтра|пожалуйста|мне|меня)\b", " ", what)
        what = re.sub(r"^(?:что |чтобы |о том что )", "", " ".join(what.split()))
        self.items.append({"at": when.timestamp(), "text": what, "wake": wake})
        self.save()
        if wake:
            return f"Разбужу {clock(when, now)}."
        return f"Напомню {clock(when, now)}" + (f": {what}." if what else ".")

    def describe(self, item, now):
        name = item.get("text") or ("будильник" if item.get("wake") else "без текста")
        return f"{clock(dt.datetime.fromtimestamp(item['at']), now)} — {name}"

    def listing(self, now):
        if not self.items:
            return "Напоминаний нет."
        return "Напоминания: " + "; ".join(self.describe(i, now) for i in sorted(self.items, key=lambda i: i["at"])) + "."

    def cancel(self, what, everything, now):
        if not self.items:
            return "Напоминаний и так нет."
        chosen = self.items
        if what and not everything:
            stems = [w[:4] for w in what.split()]
            chosen = [i for i in self.items if all(s in self.describe(i, now) for s in stems)]
            if not chosen:
                return "Такого напоминания не нашла. " + self.listing(now)
        elif len(self.items) > 1 and not everything:
            return self.listing(now) + " Скажи «отмени напоминание про …» или «отмени все напоминания»."
        self.items = [i for i in self.items if i not in chosen]
        self.save()
        return "Отменила."

    def due(self, now=None):
        """Что пора сказать (и убрать из списка): текст или None."""
        now = now or dt.datetime.now()
        ready = sorted((i for i in self.items if i["at"] <= now.timestamp()), key=lambda i: i["at"])
        if not ready:
            return None
        self.items = [i for i in self.items if i not in ready]
        self.save()
        if now.timestamp() - ready[0]["at"] > LATE:
            return "Пока меня не было, пропущены напоминания: " + "; ".join(self.describe(i, now) for i in ready) + "."
        parts = [i.get("text") or ("пора вставать" if i.get("wake") else "ты просила напомнить") for i in ready]
        return "Напоминаю: " + "; ".join(parts) + "!"
