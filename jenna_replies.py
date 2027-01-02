"""Ответы на просьбы: быстрые команды без модели и запрос к модели."""

import json
import random
import re
import sys
import threading
import time
import webbrowser
from pathlib import Path

from PySide6.QtGui import QGuiApplication

import jenna_fast
import jenna_extra
import jenna_looks
import jenna_brains
import jenna_intents
import jenna_math
import jenna_system
from jenna_render import POSES
from jenna_model import http_json, server_models, ACTIONS_PROMPT, TOOLS, clean_history, pick_model, stream_chat, strip_thinking, wants_actions, written_call
from jenna_config import timing_log, voice_log, CONFIG_PATH, DEFAULT_CONFIG, LOCAL_URL, ROOT, SECRETS_PATH, read_json, save_json
from jenna_chat import ChatWindow
from jenna_actions import PENDING, QUICK_DONE, fast_command, file_command, known_folder, open_in_system, run_action
from jenna_ui import later, messagebox, work_area


class Replies:
    """Часть JennaApp: ответы на просьбы: быстрые команды без модели и запрос к модели."""

    def own_action(self, key):
        """Команда самой Дженне. Возвращает ответ."""
        if key == "down":
            self.gesture(None, 0)
            return "Опустила."
        if key in POSES:
            self.gesture(key, 3.0 if key in ("wave", "shrug") else 15.0)
            return {"cross": "Вот так.", "hips": "Ну?", "wave": "Приветик!",
                    "think": "Хм…", "shrug": "Кто знает."}[key]
        if key == "dance":
            self.gesture(None, 0)
            self.dance_until = time.monotonic() + 30    # начнёт, как только договорит
            self.voice_turn = False                     # не ждёт продолжения, иначе не затанцует
            return "Смотри!"
        if key == "nodance":
            self.dance_until = 0.0
            self.animator.stop_dance(time.monotonic())
            return "Ладно, отдыхаю."
        if key in ("jump", "wink"):
            self.wink_until = time.monotonic() + 0.8
            if key == "jump" and not (self.dragging or self.falling) and self.hop_base is None:
                self.hop_height = 70
                self.hop_base, self.hop_start = self.position(), time.monotonic()
            return "Оп!" if key == "jump" else "Только для тебя."
        if key in ("left", "right", "center"):
            x, y = self.position()
            width = self.canvas_size[0]
            left, _, right, _ = work_area(self.window, x, y, *self.canvas_size)
            x = {"left": left + 10, "right": right - width - 10, "center": (left + right - width) // 2}[key]
            self.hop_base, self.falling = None, False
            self.move_window(x, self.floor_y(x, y))
            return "Уже тут."
        if key == "hide":
            self.window.hide()
            call = "Напиши «вернись»" if self.config.get("chat_only") else "Позови: «Дженна, вернись»"
            return f"Прячусь. {call}."
        if key == "show":
            self.window.show()
            return "Я тут!"
        if key == "chat":
            self.open_chat()
            return "Открыла."
        if key == "nochat":
            if self.chat is not None:
                self.chat.hide()
            return "Закрыла."
        self.gesture("wave", 3.0)
        later(2500, self.quit)
        return "Пока-пока!"

    def change_clothes(self, wish):
        """Переодевание по просьбе. Возвращает ответ."""
        if not self.character.wardrobe:
            return "Переодеться не во что."
        if "look" in wish:                       # «разденься» или «оденься»
            self.set_look(self.character.looks[wish["look"]]["items"])
        else:
            self.set_look(wish["items"])
        return wish["say"]

    def on_main(self, function):
        """Выполняет function в потоке интерфейса и ждёт результат."""
        if threading.current_thread() is threading.main_thread():
            return function()
        done, box = threading.Event(), []
        def call():
            try:
                box.append((function(), None))
            except Exception as exc:
                box.append((None, exc))
            finally:
                done.set()
        later(0, call)
        done.wait()
        result, error = box[0]
        if error:
            raise error
        return result

    def confirm(self, text):
        parent = self.chat if self.chat is not None and self.chat.isVisible() else None
        return bool(self.on_main(lambda: messagebox.askyesno(
            "Дженна просит разрешения", text, parent=parent)))

    def copy_text(self, text):
        def copy():
            QGuiApplication.clipboard().setText(text)
        self.on_main(copy)

    def do_tool_call(self, call):
        function = call.get("function", {})
        try:
            args = function.get("arguments") or {}
            if isinstance(args, str):
                args = json.loads(args)
            result = run_action(function.get("name", ""), args, self.confirm, self.copy_text, bool(self.config.get("cloud")))
        except Exception as exc:
            result = f"Ошибка: {exc}"
        self.action_log.append(result)
        if result.startswith(("Создан", "Открыт", "Удал")):
            self.pending_joy = True
        self.recent_actions = (self.recent_actions + [result[:200]])[-8:]
        return result

    def with_name(self, answer):
        """Иногда, не каждый раз, обращается по имени."""
        name = self.config.get("user_name")
        if name and not answer.startswith("Не ") and random.random() < 0.25:
            return f"{name}, слушай. {answer}"
        return answer

    def extra_action(self, extra):
        """Фразы, время, погода, таймер. Возвращает ответ."""
        do = extra["do"]
        if do == "say":
            return extra["text"]
        if do == "lookup":
            try:
                found = jenna_extra.lookup(extra["query"])
            except (OSError, ValueError):
                return "Не получилось поискать. Проверь интернет." if extra["asked"] else None
            if found or not extra["asked"]:
                return found
            return f"Не нашла в Википедии ничего про «{extra['query']}»."
        if do == "time":
            return self.with_name(jenna_extra.time_text())
        if do == "weather":
            city = extra["city"] or self.config.get("city") or jenna_extra.DEFAULT_CITY
            return self.with_name(jenna_extra.weather_text(city, extra["day"]))
        if do == "news":
            country = extra["country"] or self.config.get("country") or jenna_extra.DEFAULT_COUNTRY
            text, sites = jenna_extra.news(country, feeds=self.config.get("news_feeds"))
            if sites:
                self.action_log.append("Источники: " + ", ".join(sites))
            return self.with_name(text)
        if do == "country":
            found = jenna_extra.find_country(extra["country"])
            if not found:
                return f"Пока не знаю такую страну: «{extra['country']}»."
            self.config["country"] = found[0]
            save_json(CONFIG_PATH, self.config)
            return f"Запомнила: {found[0]}."
        if do == "name":
            self.config["user_name"] = extra["name"]
            save_json(CONFIG_PATH, self.config)
            return f"Приятно познакомиться, {extra['name']}!" if extra["name"] else "Хорошо, забыла."
        if do == "name_ask":
            name = self.config.get("user_name")
            return f"Тебя зовут {name}." if name else "Пока не знаю твоего имени. Скажи «меня зовут …»."
        if do == "city":
            try:
                place = jenna_extra.find_city(extra["city"])
            except (OSError, ValueError):
                return "Не получилось проверить город. Проверь интернет."
            if not place:
                return f"Не нашла город «{extra['city']}»."
            self.config["city"] = place["name"]
            save_json(CONFIG_PATH, self.config)
            return f"Запомнила: {place['name']}."
        if do == "timer":
            seconds = extra["seconds"]
            self.timers.append((time.monotonic() + seconds, seconds))
            return f"Поставила таймер на {jenna_extra.duration(seconds, accusative=True)}."
        if do == "timer_cancel":
            count = len(self.timers)
            self.timers.clear()
            return "Отменила." if count else "Таймер и так не стоит."
        if not self.timers:
            return "Таймер не стоит." if extra["named"] else None
        left = sorted(end - time.monotonic() for end, _ in self.timers)
        return "Осталось " + ", ещё на одном ".join(jenna_extra.duration(max(1, x)) for x in left) + "."

    def say(self, text, on_start):
        """Озвучивает ответ; пока он звучит, микрофон не слушает."""
        if self.config.get("chat_only"):
            on_start()                               # без голоса: сразу печатаем
            return
        self.speaking = True
        self.reply_number += 1
        reply = self.reply_number

        def end():
            if reply == self.reply_number:           # не перебили новым ответом
                voice_log("договорила")
                self.speaking = False
                self.quiet_until = time.monotonic() + 0.7
                self.set_talking(False)
        self.speaker.speak(text, lambda: later(0, on_start), lambda: later(0, end))

    def ring_timers(self, now):
        """Когда время вышло: говорит, пишет в чат и подпрыгивает."""
        if self.replying or self.speaking or self.recognizing:     # не перебивает саму себя
            return
        due = [t for t in self.timers if t[0] <= now]
        if not due:
            if now >= self.reminders_from:       # после запуска даёт голосу загрузиться
                text = self.reminders.due()
                if text:
                    self.announce(text, now, show=text.startswith("Пока меня не было"))
            return
        timer = min(due)
        self.timers.remove(timer)
        name = self.config.get("user_name")
        text = (f"{name}, время" if name else "Время") + \
            f" вышло! Таймер на {jenna_extra.duration(timer[1], accusative=True)}."
        self.announce(text, now)

    def announce(self, text, now, show=False):
        """Говорит сама: таймер или напоминание."""
        self.window.show()
        if self.chat is None:
            self.chat = ChatWindow(self)
        self.chat.write("Дженна:\n", "jenna")
        self.chat.write(text + "\n\n")
        self.alarm_until = now + 6
        self.alarm_label = "напоминаю!" if text.startswith(("Напоминаю", "Пока меня")) else "время вышло!"
        if sys.platform == "win32":
            import winsound
            winsound.MessageBeep(winsound.MB_ICONASTERISK)
        if self.config.get("chat_only") or show:
            self.open_chat()                         # вслух не скажет или это пропущенное: показывает
        self.celebrate()
        self.say(text, lambda: self.set_talking(True))

    def system_action(self, action):
        """Громкость, яркость, питание, модули."""
        do = action["do"]
        if do in ("volume", "brightness"):           # чтобы понять следующее «давай на 80»
            self.last_adjust = ("громкость" if do == "volume" else "яркость", time.monotonic() + 60)
        try:
            if do in ("shutdown", "reboot", "abort"):
                if do != "abort" and not self.config.get("allow_power"):
                    return "У меня нет на это разрешения. Включи в настройках: «Выключать и перезагружать компьютер»."
                jenna_system.power(do)
                if do == "abort":
                    return "Отменила."
                word = "Перезагружаю" if do == "reboot" else "Выключаю"
                return f"{word} через {jenna_system.SHUTDOWN_DELAY} секунд. Передумаешь: «отмени выключение»."
            if do == "volume":
                jenna_system.volume(action.get("value"), action.get("step", 0))
            elif do == "brightness":
                jenna_system.brightness(action.get("value"), action.get("step", 0))
            elif do == "module":
                link = action["module"]["url"]
                if re.match(r"(?i)https?://", link):
                    webbrowser.open_new_tab(link)
                else:
                    open_in_system(link if link.startswith("spotify:") else Path(link))
                return f"Открываю: {action['module']['name']}."
            elif do == "no_module":
                return "Сначала добавь ссылку: настройки, вкладка «Модули»."
            else:
                jenna_system.media(do)
        except Exception as exc:
            return f"Не получилось: {exc}"
        return "Готово."

    def file_reply(self, result):
        if result.startswith("Файл "):
            title, body = result.split("\n", 1)
            if len(body) <= 400:
                return body or "Файл пустой."
            self.action_log.append(result)
            return f"Открыла, весь текст выше. Начинается так: {body[:250]}…"
        if result.startswith("Перенесено"):
            self.pending_joy = True
            self.action_log.append(result)
            return "Перенесла."
        return result

    def fast_reply(self, result):
        """Короткий ответ на выполненную команду, без обращения к модели."""
        self.recent_actions = (self.recent_actions + [result[:200]])[-8:]
        if result.startswith(("Удалить ", "Не ")):
            return result
        if result.startswith(("Создан", "Открыт", "Закрыт", "Свернут", "Удален")):
            self.pending_joy = True
            self.action_log.append(result)
            return random.choice(("Готово!", "Сделано.", "Есть!", "Уже."))
        self.action_log.append(result)
        if result.startswith("Уже существует"):
            return "Такое уже есть, не трогаю."
        return "Не вышло, подробности выше."

    def build_request(self, mode, base, model, messages, tools):
        """(адрес, тело) запроса к Ollama или OpenAI-совместимому серверу."""
        temperature = float(self.config.get("temperature", 0.8))
        limit = int(self.config.get("max_tokens", 500))
        if tools:
            temperature, limit = min(temperature, 0.5), max(limit, 1500)   # точнее и без обрыва файлов
        if mode == "ollama":
            payload = {"model": model, "messages": messages, "stream": False,
                       "options": {"temperature": temperature, "num_predict": limit, "num_ctx": 8192}}
            url = base + "/api/chat"
        else:
            payload = {"model": model or "local-model", "messages": messages,
                       "temperature": temperature, "max_tokens": limit, "stream": False}
            url = base + "/chat/completions"
        if tools:
            payload["tools"] = tools
        if mode == "ollama":
            payload["think"] = False
        elif "127.0.0.1" in base or "localhost" in base:
            payload["chat_template_kwargs"] = {"enable_thinking": False}
        return url, payload

    def request_message(self, mode, base, model, messages, tools):
        """Один запрос к модели, возвращает сообщение ассистента."""
        url, payload = self.build_request(mode, base, model, messages, tools)
        data = http_json(url, payload, timeout=300)
        if mode == "ollama":
            return data.get("message", {})
        try:
            return data["choices"][0]["message"]
        except Exception:
            raise RuntimeError("Сервер ответил, но формат ответа не похож на OpenAI Chat Completions.")

    def system_prompt(self, tools):
        system = self.persona
        system += (
            "\n\nДля устной речи: формулируй ответы так, чтобы их было приятно слушать. "
            "Делай фразы естественной длины, отделяй разные мысли точками, "
            "ставь запятые в местах коротких пауз, а вопросительные и восклицательные "
            "знаки используй только по смыслу. Не превращай обычный разговор в список "
            "и не злоупотребляй многоточиями или тире."
        )
        if self.config.get("user_name"):
            system += (f"\nСобеседника зовут {self.config['user_name']}. Иногда, но не в каждом ответе, "
                       "обращайся по имени.")
        if tools:
            system += ACTIONS_PROMPT
            recent = self.recent_actions
            if recent:
                system += "\nНедавние действия: " + " | ".join(recent)
        return system

    def ask_model(self, history, on_sentence=None):
        mode = self.config.get("mode", "openai")
        base = self.config.get("api_base", DEFAULT_CONFIG["api_base"]).rstrip("/")
        model = self.config.get("model", "").strip()
        cloud = self.config.get("cloud")
        if cloud:
            mode, model = "cloud", cloud["model"]
        elif self.server is not None:
            self.wait_local_model()
            mode, base, model = "openai", LOCAL_URL + "/v1", "local"
        history = clean_history(history)
        self.action_log = []
        said = history[-1]["content"] if history and history[-1]["role"] == "user" else ""
        if said:                                 # раньше таймера: «напомни через 20 минут …» с текстом
            answer = self.on_main(lambda: self.reminders.command(said))
            if answer is not None:
                return answer
        counted = jenna_math.answer(said) if said else None
        if counted:
            return counted
        said = jenna_intents.unstutter(said)
        last, until = getattr(self, "last_adjust", ("", 0.0))
        said = jenna_intents.follow_up(said, last if time.monotonic() < until else "")
        said = jenna_intents.canonical(said, self.config.get("modules", [])) or said
        if said:
            if re.match(r"(?i)\s*(?:привет|здравствуй|доброе утро|добрый (?:день|вечер))", history[-1]["content"]):
                self.gesture("wave", 2.5)
            key = jenna_fast.own_command(said)
            if key:
                return self.on_main(lambda: self.own_action(key))
            action = jenna_system.command(said, self.config.get("modules", []))
            if action:
                return self.system_action(action)
            clothes = jenna_looks.command(said)
            if clothes:
                return self.on_main(lambda: self.change_clothes(clothes))
            extra = jenna_extra.command(said)
            if extra:
                answer = self.extra_action(extra)
                if answer is not None:
                    return answer
        if self.config.get("actions", True) and history and history[-1]["role"] == "user":
            if re.search(r"(?i)просканируй (комп|компьютер)", history[-1]["content"]):
                count = jenna_fast.scan(known_folder, ROOT)
                return f"Готово, запомнила программ и игр: {count}."
            try:
                result = file_command(history[-1]["content"], self.confirm, bool(cloud))
                if result is not None:
                    return self.file_reply(result)
                result = fast_command(said, self.confirm, self.copy_text)
            except Exception as exc:
                result = f"Ошибка: {exc}"
            if result is not None:
                if self.voice_turn and result.startswith("Не нашла"):
                    return f"Не нашла «{PENDING['name']}». Что открыть?"
                return self.fast_reply(result)
        if history and history[-1]["role"] == "user" and (self.voice_turn or self.config.get("actions", True)):
            again = jenna_intents.misheard(history[-1]["content"], self.voice_turn)
            if again:
                if again.endswith("открыть?"):          # следующим ответом можно назвать только программу
                    PENDING.update(name="", until=time.monotonic() + 30)
                return again
        tools = TOOLS if self.config.get("actions", True) and wants_actions(history) else None
        messages = [{"role": "system", "content": self.system_prompt(tools)}] + history

        if not model:
            try:
                model = pick_model(server_models(base, mode, timeout=8))
            except Exception:
                model = ""
            if mode == "ollama" and not model:
                raise RuntimeError("Ollama доступен, но список моделей пуст. Укажи имя модели в настройках.")

        message, started = {}, time.monotonic()
        for step in range(5):                    # несколько шагов: создать папку, потом файл
            try:
                if mode == "cloud":
                    key = read_json(SECRETS_PATH, {}).get(cloud["provider"], "")
                    message = jenna_brains.chat(cloud, key, messages, tools)
                elif on_sentence and not tools and mode != "ollama":
                    url, payload = self.build_request(mode, base, model, messages, None)
                    message = {"content": stream_chat(url, payload, on_sentence)}
                else:
                    message = self.request_message(mode, base, model, messages, tools)
            except RuntimeError as exc:
                if mode == "cloud" or not str(exc).startswith("HTTP 400") or not history:
                    raise
                if tools:                        # модель или сервер не умеют инструменты
                    tools = None
                    self.action_log.append("Эта модель не приняла инструменты: сейчас только разговор.")
                    messages[0] = {"role": "system", "content": self.system_prompt(None)}
                    continue
                # некоторые шаблоны моделей не принимают роль system
                first = {"role": "user", "content": self.system_prompt(None) + "\n\n" + history[0]["content"]}
                messages = [first] + history[1:]
                message = self.request_message(mode, base, model, messages, None)
            calls = message.get("tool_calls") or []
            if tools and not calls and step == 0:
                call = written_call(strip_thinking(message.get("content") or ""))
                if call:                         # вызов написан текстом: выполняем его
                    calls = [call]
                    message = {"role": "assistant", "content": "", "tool_calls": calls}
            if not calls or not tools:
                break
            messages.append(message)
            results = []
            for call in calls[:5]:
                result = self.do_tool_call(call)
                results.append(result)
                messages.append({"role": "tool", "tool_call_id": call.get("id", ""), "content": result})
            for call in calls[5:]:
                messages.append({"role": "tool", "tool_call_id": call.get("id", ""), # type: ignore
                                 "content": "Пропущено: слишком много действий сразу."})
            if len(calls) <= 5 and all(r.startswith(QUICK_DONE) for r in results):
                message = {"content": message.get("content") or "Готово!"}   # без второго запроса к модели
                break

        timing_log(f"ответ модели: {time.monotonic() - started:.1f} с")
        answer = strip_thinking(message.get("content") or "")
        if not answer and self.action_log:
            answer = "Смотри, что получилось, выше."
        if not answer:
            raise RuntimeError("Модель вернула пустой ответ.")
        return answer
