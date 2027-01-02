# -*- coding: utf-8 -*-
"""
Jenna 2D Desktop Companion — layered sprite animation with independent eyes and hair physics
Windows 11; PySide6 (Qt): кадры не хранятся, а собираются на лету из слоёв папки character.
Double-click this .pyw file to launch it without a console window.
"""
import atexit
import random
import re
import subprocess
import sys
import threading
import time
import importlib.util
from pathlib import Path
from urllib.parse import urlparse

ROOT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT_DIR))
if sys.platform == "win32" and importlib.util.find_spec("torch") is not None:
    try:
        import torch      # noqa: F401  на Windows torch (голос Silero) надо загружать раньше Qt, иначе бывает ошибка DLL
    except Exception:
        pass
try:
    import PySide6.QtWidgets      # noqa: F401
except ImportError as error:
    message = ("Не установлена библиотека отрисовки. Открой командную строку и выполни:\n\n"
               "py -m pip install PySide6\n\n" + str(error))
    if sys.platform == "win32":
        import ctypes
        ctypes.windll.user32.MessageBoxW(0, message, "Jenna 2D", 0x10)
    else:
        print(message)
    sys.exit(1)
from PySide6.QtCore import QLockFile, Qt, QTimer
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QApplication
import jenna_anim
import jenna_ball
import jenna_fast
import jenna_looks
import jenna_reactions
import jenna_reminders
import jenna_startup
import jenna_hotkey
from jenna_splash import Splash
from jenna_render import Character
from jenna_motion import Motion
from jenna_menu import Menu
from jenna_replies import Replies
from jenna_ui import Avatar, SIZES, later, make_application, messagebox, work_area
from jenna_config import CHARACTER_DIR, CONFIG_PATH, DEFAULT_CONFIG, DEFAULT_PERSONA, HISTORY_PATH, LOCAL_URL, MODEL_DIR, PERSONA_PATH, ROOT, read_json, save_json, timing_log
from jenna_chat import ChatWindow
from jenna_voice import (COMMERCIAL_MODELS, DEFAULT_VOICE, LIP_STEP, RU_SPEAKERS,
                          SILERO_DIR, SILERO_INSTALL, Speaker, loudness)
from jenna_listen import Listener, STOP_WORDS, WAKE_SECONDS, split_wake
from jenna_model import http_json, pick_model, server_models
from jenna_actions import known_folder


class JennaApp(Motion, Menu, Replies):
    def __init__(self):
        if not PERSONA_PATH.exists():
            PERSONA_PATH.write_text(DEFAULT_PERSONA, encoding="utf-8")
        self.persona = PERSONA_PATH.read_text(encoding="utf-8")
        self.config = read_json(CONFIG_PATH, DEFAULT_CONFIG)
        autostart_missing = "autostart" not in self.config
        for k, v in DEFAULT_CONFIG.items():
            self.config.setdefault(k, v)

        # Голосовые значения по умолчанию: быстро, очень высокий тон, 100%.
        # Переносим старую шкалу высоты 0..20 в новую шкалу Silero 0..4.
        def voice_setting(key, default, minimum, maximum, legacy=None):
            try:
                value = int(self.config.get(key, default))
            except (TypeError, ValueError):
                value = default
            if legacy and value in legacy:
                value = legacy[value]
            return max(minimum, min(maximum, value))

        voice_defaults = {
            "voice_rate": voice_setting("voice_rate", 3, 0, 4),
            "voice_pitch": voice_setting("voice_pitch", 4, 0, 4, {8: 3, 20: 4}),
            "voice_volume": voice_setting("voice_volume", 100, 0, 100),
        }
        voice_config_changed = any(self.config.get(key) != value
                                   for key, value in voice_defaults.items())
        self.config.update(voice_defaults)

        before = self.config.pop("voice_before", None)      # был пункт меню «Мужской голос»
        if before and self.config.get("voice", "").startswith("vosk:"):
            self.config["voice"] = before
        # Не используем Silero-модели с NC-лицензией в коммерческой сборке.
        # Старые v5_5_ru (в т.ч. baya) переводим на голос из CIS Base MIT.
        previous_voice = self.config.get("voice")
        voice = previous_voice or DEFAULT_VOICE
        speakers = {speaker for speaker, _ in RU_SPEAKERS}
        parts = str(voice).split(":")
        if parts[0] == "silero" and (
                len(parts) != 3 or parts[1] not in COMMERCIAL_MODELS or parts[2] not in speakers):
            voice = DEFAULT_VOICE
        self.config["voice"] = voice
        if voice != previous_voice or before is not None or voice_config_changed or autostart_missing:
            save_json(CONFIG_PATH, self.config)
        autostart_ok, autostart_error = jenna_startup.set_autostart(bool(self.config.get("autostart", True)))
        if not autostart_ok:
            timing_log(f"автозапуск не настроен: {autostart_error}")
        if self.config.get("max_tokens") == 220:      # прежнее значение обрывало ответы на полуслове
            self.config["max_tokens"] = 500
        if self.config.get("tier") not in jenna_fast.TIERS:
            self.config["tier"] = "standard"
        self.config.pop("thinking", None)            # режим размышлений убран
        self.history = []                       # каждый запуск с чистой историей, даже после сбоя
        save_json(HISTORY_PATH, self.history)

        self.chat = self.settings = None
        self.speaker = Speaker(
            self.config.get("voice", DEFAULT_VOICE),
            self.config["voice_pitch"],
            self.config["voice_rate"],
            self.config["voice_volume"])
        self.speaker.muted = bool(self.config.get("chat_only"))
        self.listener = None
        self.action_log, self.recent_actions, self.reply_number = [], [], 0
        self.loading_voices = set()
        self.voice_load_errors = set()
        self.speaking = False
        self.replying = False
        self.recognizing = False             # состояние распознавания для анимации и таймеров
        self.quiet_until = 0.0
        self.talking = False
        self.drag_offset = None
        self.led = False                  # ведут за руку или ногу
        self.led_pos = [0.0, 0.0]
        self.pet_until = 0.0
        self.listen_until = self.attentive_until = self.wink_until = 0.0
        self.listen_limit, self.name_partial = 0.0, False
        self.voice_turn = self.was_busy = False
        self.hop_base, self.hop_start, self.hop_height = None, 0.0, 18
        self.gaze_override, self.glance, self.glance_until = None, (3, 2), 0.0
        self.next_glance = time.monotonic() + 12
        self.pending_joy = False
        self.pet_last = (0, 0.0)
        self.pet_anchor, self.pet_dir, self.pet_strokes, self.pet_turned = 0.0, 0, 0, 0.0
        self.dragging = False
        self.spring = [0.0, 0.0]
        # отдельная мягкая пружина для груди
        self.chest_pos = [0.0, 0.0]
        self.chest_speed = [0.0, 0.0]
        self.skirt_pos = [0.0, 0.0]          # у юбки своя пружина: мягче груди и дольше качается
        self.skirt_speed = [0.0, 0.0]
        self.win_vel = [0.0, 0.0]
        self.speed = [0.0, 0.0]
        self.last_tick = time.monotonic()
        self.last_pointer = (0, 0)
        self.blinking = False
        blink_range = self.config.get("blink_interval_seconds", [2.8, 5.8])
        self.blink_range = (float(blink_range[0]), float(blink_range[1])) if isinstance(blink_range, (list, tuple)) and len(blink_range) == 2 else (2.8, 5.8)
        self.next_blink_at = time.monotonic() + random.uniform(*self.blink_range)
        fps = float(self.config.get("animation_fps", 30.0))
        if fps == 18:
            fps = 30.0                    # старое значение было для готовых кадров
        # как часто перерисовывать в покое; физика и окно обновляются ~60 раз/с
        self.paint_every = 1.0 / max(10.0, min(60.0, fps))
        self.last_paint = 0.0
        self.painted_blush = 0.0
        self.mirrored = False
        self.ball = jenna_ball.Ball(self)
        self.blink_started = 0.0
        self.talk_started = 0.0
        self.started_at = time.monotonic()
        self.frame_dt = 0.015
        self.label_text = ""
        self.gaze = [0.0, 0.0]
        self.mouth = 0.0
        self.eye_open = [1.0, 1.0]
        self.pulled = None                # рука или нога, за которую тянут
        self.timers, self.alarm_until = [], 0.0
        # Напоминания и задержка их проверки создаются до запуска анимационного таймера.
        self.reminders = jenna_reminders.Reminders()
        self.reminders_from = time.monotonic() + 5.0
        # руки: какая поза, до какого времени, текущие углы [плечо, локоть, слой]
        self.arm_pose, self.arm_until = None, 0.0
        self.arms = {side: [0.0, 0.0, 0] for side in "lr"}
        self.next_fidget = time.monotonic() + random.uniform(30, 70)
        self.animator = jenna_anim.Animator(time.monotonic())
        self.blend, self.blinks_left = jenna_anim.Blend(), 0
        self.dance_until = 0.0
        self.sound_meter = jenna_anim.SoundMeter()
        self.act = {}                     # кадр текущей анимации
        self.download = None              # идущая загрузка модели
        self.change = None                # идущее переодевание: (прежний вид, начало)
        self.voice_of_feelings = jenna_looks.Sounds(ROOT / "character" / "sounds", loudness, LIP_STEP)
        self.pull_angle = 0.0

        # список игр и программ собирается заранее, чтобы первая команда не ждала
        threading.Thread(target=jenna_fast.index, args=(known_folder,), daemon=True).start()

        self.server = None
        self.model_warming = False
        self.start_local_model()
        # Если выбран отдельный локальный API (например LM Studio), прогреваем и его.
        if self.server is None and not self.config.get("cloud") and self.local_model_endpoint():
            self.model_warming = True
            threading.Thread(target=self.warm_model, daemon=True).start()
        if not self.config.get("chat_only"):
            later(0, self.load_current_voice)   # голос загружается до появления Дженны
        atexit.register(self.stop_local_model)

        self.character = Character(CHARACTER_DIR)
        self.scale = SIZES.get(self.config.get("size"), SIZES["standard"])[1] #type: ignore
        self.canvas_size = tuple(round(v * self.scale) for v in self.character.size)    # на экране
        width, height = self.canvas_size
        self.feet = round(self.character.feet * self.scale)
        self.falling, self.fall_speed, self.fall_pos = False, 0.0, [0.0, 0.0]
        self.pose = self.make_pose(time.monotonic())
        self.window = Avatar(self, bool(self.config.get("always_on_top", True)))
        area = QGuiApplication.primaryScreen().availableGeometry()
        left, right, bottom = area.x(), area.x() + area.width(), area.y() + area.height()
        x = max(left + 10, right - width - 28)
        self.window.resize_to(self.scale)
        self.character.set_detail(self.scale, self.window.devicePixelRatioF())
        self.move_window(x, self.floor_y(x, bottom - height))

        self.reactions = jenna_reactions.Reactions(self, time.monotonic())
        self.build_menu()
        self.hotkey_filter = jenna_hotkey.GlobalHotkey(self.hotkey_open)
        QApplication.instance().installNativeEventFilter(self.hotkey_filter)
        if sys.platform == "win32" and not self.hotkey_filter.registered:
            timing_log(f"горячая клавиша Alt+J не зарегистрирована: {self.hotkey_filter.error}")
        self.timer = QTimer()
        self.timer.setTimerType(Qt.PreciseTimer)#type: ignore
        self.timer.timeout.connect(self.animate)
        self.splash = None
        if self.warming_stage():
            self.splash = Splash(self.quit)
            self.splash.set_stage(self.warming_stage())
            self.splash.show()
            self.splash_timer = QTimer()
            self.splash_timer.timeout.connect(self.check_warming)
            self.splash_timer.start(100)
        else:
            self.appear()

    def warming_stage(self):
        """Текст для окна запуска; оно закрывается только после готовности модели и голоса."""
        if self.model_warming:
            return "Разогреваю языковую модель…"
        if self.config.get("chat_only"):
            return ""

        voice = self.speaker.voice
        if voice.startswith("silero:"):
            name = voice.split(":", 2)[1]
            if name in self.voice_load_errors:
                return ""
            if name in self.loading_voices or not self.speaker.silero.ready(name):
                return "Загружаю и подготавливаю голос…"
            if voice not in self.speaker.warmed:
                return "Разогреваю голос…"
        elif voice.startswith("vosk:"):
            if self.speaker.vosk.loading:
                return "Загружаю голос…"
            if self.speaker.vosk.synth is not None and voice not in self.speaker.warmed:
                return "Разогреваю голос…"
        return ""

    def check_warming(self):
        """Показывает Дженну только после завершения фонового прогрева."""
        stage = self.warming_stage()
        if stage:
            if self.splash is not None:
                self.splash.set_stage(stage)
            return
        self.splash_timer.stop()
        if self.splash is not None:
            self.splash.finish()
            self.splash = None
        self.appear()

    def appear(self):
        """Дженна выходит на экран и начинает отвечать после прогрева."""
        now = time.monotonic()
        self.last_tick = self.started_at = now
        self.reminders_from = now + 5.0
        self.next_blink_at = now + random.uniform(*self.blink_range)
        self.window.show()
        later(800, self.first_start)
        self.timer.start(15)

    def hotkey_open(self):
        """Alt+J показывает Дженну и открывает окно чата."""
        if not self.window.isVisible():
            self.window.showNormal()
        self.window.raise_()
        self.open_chat()

    def open_chat(self):
        if self.chat is None:
            self.chat = ChatWindow(self)
        x, y = self.position()
        width = self.canvas_size[0]
        left, top, right, bottom = work_area(self.window, x, y, *self.canvas_size)
        chat_x = x - 450 if x - left > 470 else min(right - 450, x + width + 10)
        self.chat.move(max(left + 5, chat_x), max(top + 10, min(y + 55, bottom - 620)))
        self.chat.showNormal()
        self.chat.raise_()
        self.chat.activateWindow()
        self.chat.entry.setFocus()

    def start_local_model(self):
        """Если в папке model лежат llama-server и .gguf, запускаем модель сами."""
        if self.config.get("cloud"):
            return                              # облачная модель: локальную в память не грузим
        if not MODEL_DIR.is_dir():
            return
        engines = sorted(MODEL_DIR.rglob("llama-server.exe")) or sorted(MODEL_DIR.rglob("llama-server"))
        if not engines:
            return
        for tier in jenna_fast.TIERS:
            (MODEL_DIR / tier).mkdir(exist_ok=True)
        chosen = (jenna_fast.tier_file(MODEL_DIR, self.config.get("tier", "standard"))
                  or jenna_fast.tier_file(MODEL_DIR, "standard"))
        if chosen is None:
            return
        command = [str(engines[0]), "-m", str(chosen), "--host", "127.0.0.1",
                   "--port", LOCAL_URL.rsplit(":", 1)[1], "-c", "8192", "--jinja",
                   "--chat-template-kwargs", '{"enable_thinking":false}']
        try:
            self.server = subprocess.Popen(
                command, cwd=str(engines[0].parent),
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                # чуть ниже приоритет: анимация и голос не дёргаются
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)
                | getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0))
        except OSError as exc:
            messagebox.showerror("Локальная модель не запустилась", str(exc))
            return
        if self.config.get("warmup", True):
            self.model_warming = True
            threading.Thread(target=self.warm_model, daemon=True).start()

    def local_model_endpoint(self):
        """Возвращает только локальный endpoint; удалённые API прогревать не нужно."""
        mode = self.config.get("mode", "openai")
        base = str(self.config.get("api_base", "")).strip().rstrip("/")
        host = (urlparse(base).hostname or "").lower()
        if mode not in ("openai", "ollama") or host not in ("localhost", "127.0.0.1", "::1"):
            return None
        if mode == "ollama" and base.endswith("/v1"):
            base = base[:-3]
        return mode, base

    def warm_model(self):
        """Короткий запрос загружает веса локальной модели до первого вопроса."""
        server = self.server
        try:
            started = time.monotonic()
            if server is not None:
                self.wait_local_model()
                mode, base, model = "openai", LOCAL_URL + "/v1", "local"
            else:
                endpoint = self.local_model_endpoint()
                if endpoint is None:
                    return
                mode, base = endpoint
                # Ждём локальный сервер, если он ещё поднимает модель.
                deadline = time.monotonic() + 45
                names = []
                last_error = None
                while time.monotonic() < deadline:
                    try:
                        names = server_models(base, mode, timeout=3)
                        if names:
                            break
                        last_error = "сервер пока не сообщил загруженную модель"
                    except Exception as exc:
                        last_error = exc
                    time.sleep(1)
                if not names:
                    raise RuntimeError(f"Локальная модель не появилась за 45 секунд: {last_error}")
                model = str(self.config.get("model", "")).strip() or pick_model(names)
                if not model:
                    timing_log("прогрев модели пропущен: локальный сервер не вернул имя модели")
                    return

            messages = [
                {"role": "system", "content": self.system_prompt(None)},
                {"role": "user", "content": "привет"},
            ]
            url, payload = self.build_request(mode, base, model, messages, None)
            if mode == "ollama":
                payload.setdefault("options", {})["num_predict"] = 1
            else:
                payload["max_tokens"] = 1
            http_json(url, payload, timeout=300)
            timing_log(f"прогрев модели: {time.monotonic() - started:.1f} с")
        except Exception as exc:
            if server is self.server:
                timing_log(f"прогрев модели не получился: {exc}")
        finally:
            if server is self.server:
                self.model_warming = False

    def wait_local_model(self, limit=150):
        deadline = time.monotonic() + limit
        while time.monotonic() < deadline:
            try:
                http_json(LOCAL_URL + "/health", timeout=3)
                return
            except Exception:
                if self.server.poll() is not None: # type: ignore
                    raise RuntimeError("llama-server завершился. Проверь наличие совместимой модели и llama-server.exe в папке model.")
                time.sleep(1)
        raise RuntimeError("Модель слишком долго загружается. Смотри model/llama.log")

    def stop_local_model(self):
        if self.server is not None and self.server.poll() is None:
            self.server.terminate()

    def load_voice(self, voice):
        """Готовит голос Silero в фоне, чтобы Дженна не зависала."""
        name = voice.split(":")[1]
        if name in self.loading_voices:
            return
        self.loading_voices.add(name)
        self.voice_load_errors.discard(name)
        if not (SILERO_DIR / f"{name}.pt").exists():
            messagebox.showinfo("Дженна", "Скачиваю голос. Это нужно один раз и займёт несколько минут. "
                                "Пока загружается, Дженна появится после подготовки голоса.")

        def done(error):
            self.loading_voices.discard(name)
            if error:
                self.voice_load_errors.add(name)
                messagebox.showerror("Дженна: голос не загрузился", error)

        def work():
            error = ""
            try:
                self.speaker.silero.prepare(name)
                # Греем именно выбранный в данный момент голос, не старый голос,
                # который пользователь мог поменять во время загрузки.
                if self.speaker.voice == voice:
                    self.speaker.warm()
                    if voice not in self.speaker.warmed:
                        raise RuntimeError("Модель загрузилась, но пробная озвучка не удалась. Проверь настройки голоса и доступность модели Silero.")
            except ImportError:
                error = "Не установлены библиотеки. В командной строке выполни:\n\n" + SILERO_INSTALL
            except Exception as exc:
                error = str(exc)
            later(0, done, error)
        threading.Thread(target=work, daemon=True).start()

    def start_listening(self):
        if self.listener is not None:
            self.listener.stopped.set()
            self.listener = None
        self.listener = Listener(
            lambda: self.replying or self.speaking or time.monotonic() < self.quiet_until,
            lambda text: later(0, self.heard, text),
            lambda error: later(0, self.listen_failed, error),
            lambda: later(0, self.load_current_voice),
            lambda text: later(0, self.heard_partial, text),
            lambda: later(0, self.stop_talking),
            lambda text: split_wake(text)[0] or time.monotonic() < self.listen_until,
            self.config.get("whisper_model", "small"))

    def load_current_voice(self):
        if self.speaker.voice.startswith("silero:"):
            self.load_voice(self.speaker.voice)
        elif self.speaker.voice.startswith("vosk:"):
            self.speaker.vosk.load(self.speaker.warm)

    def heard(self, text):
        if self.listener is None or self.replying:
            return
        now = time.monotonic()
        called, rest = split_wake(text)
        by_partial, self.name_partial = self.name_partial, False
        if by_partial and not called and len(text.split()) == 1 and now < self.listen_until:
            return                              # это было имя, расслышанное иначе: ждём дальше
        if called and not rest:                 # только имя: ждём команду
            self.listen_until = now + WAKE_SECONDS
            self.listen_limit = now + 45
            return
        if not called and now >= self.listen_until:
            return                              # разговор не с ней
        text = rest
        if re.fullmatch(r"(?i)[\s,.!]*(?:(?:м+|э+|а+|х?м+|эм+)[\s,.!]*)+", text):
            return                              # «ммм»: это не просьба, ждём дальше
        if len(text.split()) > 1 and not re.search(r"(?i)[а-яё]", text):
            return                              # целая фраза латиницей: Whisper выдумал её из шума
        self.listen_until = self.attentive_until = 0.0
        if text.lower().strip(" .!,") in STOP_WORDS:
            self.voice_turn = False             # «хватит», «стоп»: просто перестаёт слушать
            return
        if self.chat is None:
            self.chat = ChatWindow(self)        # нужен для переписки, но остаётся скрытым
        self.chat.send(text)

    def stop_talking(self):
        """Замолкает по просьбе. Текст в чате допечатывается как обычно."""
        if self.speaking:
            self.speaker.stop()

    def heard_partial(self, text):
        """Реагирует сразу, пока фраза ещё не договорена."""
        now = time.monotonic()
        if self.replying:
            return
        if now < self.listen_until:             # говорит команду: не обрываем на полуслове
            self.listen_until = max(self.listen_until, min(now + 6, self.listen_limit))
        elif split_wake(text)[0]:               # услышала имя: сразу начинает ждать
            self.listen_until = now + WAKE_SECONDS
            self.listen_limit = now + 45
            self.name_partial = True

    def listen_failed(self, error):
        self.listener = None
        messagebox.showerror("Голосовой режим не включился", error)
        self.load_current_voice()

    def quit(self):
        self.timer.stop()
        self.history = []
        save_json(HISTORY_PATH, self.history)
        if getattr(self, "hotkey_filter", None) is not None:
            self.hotkey_filter.unregister()
        if self.settings is not None:
            self.settings.hide()                 # несохранённые настройки не должны мешать выходу
        if self.listener is not None:
            self.listener.stopped.set()
        self.speaker.stop()
        self.stop_local_model()
        QApplication.instance().quit()#type: ignore

    def run(self):
        QApplication.instance().exec()#type: ignore


if __name__ == "__main__":
    qt = make_application()
    lock = QLockFile(str(ROOT / "jenna.lock"))
    lock.setStaleLockTime(0)
    if not lock.tryLock(100) and lock.error() == QLockFile.LockFailedError: # type: ignore
        messagebox.showinfo("Дженна", "Я уже запущена.")
        sys.exit()
    try:
        app = JennaApp()
        app.run()
    except Exception as exc:
        try:
            messagebox.showerror("Jenna 2D — ошибка запуска", str(exc))
        except Exception:
            pass
