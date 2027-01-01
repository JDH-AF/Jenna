# -*- coding: utf-8 -*-
"""
Jenna 2D Desktop Companion — layered sprite animation with independent eyes and hair physics
Windows 11; PySide6 (Qt): кадры не хранятся, а собираются на лету из слоёв папки character.
Double-click this .pyw file to launch it without a console window.
"""
import atexit
import random
import subprocess
import sys
import threading
import time
import importlib.util
from pathlib import Path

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
import jenna_reminders
import jenna_ball
import jenna_fast
import jenna_looks
import jenna_reactions
from jenna_splash import Splash
from jenna_render import Character
from jenna_motion import Motion
from jenna_menu import Menu
from jenna_replies import Replies
from jenna_ui import Avatar, SIZES, later, make_application, messagebox, work_area
from jenna_config import CHARACTER_DIR, CONFIG_PATH, DEFAULT_CONFIG, DEFAULT_PERSONA, HISTORY_PATH, LOCAL_URL, MODEL_DIR, PERSONA_PATH, ROOT, read_json, timing_log
from jenna_chat import ChatWindow
from jenna_voice import LIP_STEP, SILERO_DIR, SILERO_INSTALL, Speaker, loudness
from jenna_listen import FOLLOW_SECONDS, Listener, STOP_WORDS, WAKE_SECONDS, split_wake
from jenna_model import http_json
from jenna_actions import known_folder


class JennaApp(Motion, Menu, Replies):
    def __init__(self):
        if not PERSONA_PATH.exists():
            PERSONA_PATH.write_text(DEFAULT_PERSONA, encoding="utf-8")
        self.persona = PERSONA_PATH.read_text(encoding="utf-8")
        self.config = read_json(CONFIG_PATH, DEFAULT_CONFIG)
        for k, v in DEFAULT_CONFIG.items():
            self.config.setdefault(k, v)
        before = self.config.pop("voice_before", None)      # был пункт меню «Мужской голос»
        if before and self.config.get("voice", "").startswith("vosk:"):
            self.config["voice"] = before
        if self.config.get("max_tokens") == 220:      # прежнее значение обрывало ответы на полуслове
            self.config["max_tokens"] = 500
        if self.config.get("tier") not in jenna_fast.TIERS:
            self.config["tier"] = "standard"
        self.config.pop("thinking", None)            # режим размышлений убран
        self.history = read_json(HISTORY_PATH, [])
        if not isinstance(self.history, list):
            self.history = []

        self.chat = self.settings = None
        self.speaker = Speaker(self.config.get("voice", "ru-RU-SvetlanaNeural"),
                               int(self.config.get("voice_pitch", 8)))
        self.speaker.muted = bool(self.config.get("chat_only"))
        self.listener = None
        self.action_log, self.recent_actions, self.reply_number = [], [], 0
        self.loading_voices = set()
        self.speaking = False
        self.replying = False
        self.quiet_until = 0.0
        self.talking = False
        self.drag_offset = None
        self.led = False                  # ведут за руку или ногу
        self.led_pos = [0.0, 0.0]
        self.pet_until = 0.0
        self.listen_until = self.attentive_until = self.wink_until = 0.0
        self.listen_limit, self.name_partial = 0.0, False
        self.recognizing = False            # фраза договорена, идёт точный разбор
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
        # руки: какая поза, до какого времени, текущие углы [плечо, локоть, слой]
        self.arm_pose, self.arm_until = None, 0.0
        self.arms = {side: [0.0, 0.0, 0] for side in "lr"}
        self.next_fidget = time.monotonic() + random.uniform(30, 70)
        self.animator = jenna_anim.Animator(time.monotonic())
        self.blend, self.blinks_left = jenna_anim.Blend(), 0
        self.dance_until = 0.0
        self.reminders = jenna_reminders.Reminders()
        self.reminders_from, self.alarm_label = time.monotonic() + 15, ""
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
        if not self.config.get("chat_only"):
            later(0, self.load_current_voice)   # голос грузится сразу, не дожидаясь микрофона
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
        """Что ещё греется; пустая строка, если всё готово."""
        if self.model_warming:
            return "Загружаю модель…"
        voice = self.speaker.voice
        if not self.config.get("chat_only"):
            if voice.startswith("vosk:") and self.speaker.vosk.loading:
                return "Загружаю голос…"
            if voice.startswith("silero:"):
                name = voice.split(":")[1]
                # первое скачивание идёт минутами: его не ждём, пока говорит запасной голос
                if name in self.loading_voices and (SILERO_DIR / f"{name}.pt").exists():
                    return "Загружаю голос…"
        return ""

    def check_warming(self):
        stage = self.warming_stage()
        if stage:
            self.splash.set_stage(stage)
            return
        self.splash_timer.stop()
        self.splash.finish()
        self.splash = None
        self.appear()

    def appear(self):
        """Дженна выходит на экран и начинает жить."""
        now = time.monotonic()
        self.last_tick = self.started_at = now
        self.reminders_from = now + 15
        self.next_blink_at = now + random.uniform(*self.blink_range)
        self.window.show()
        later(800, self.first_start)
        self.timer.start(15)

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
            with open(MODEL_DIR / "llama.log", "wb") as log:
                self.server = subprocess.Popen(command, cwd=str(engines[0].parent), stdout=log,
                                               stderr=subprocess.STDOUT,
                                               # чуть ниже приоритет: анимация и голос не дёргаются
                                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)
                                               | getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0))
        except OSError as exc:
            messagebox.showerror("Локальная модель не запустилась", str(exc))
            return
        if self.config.get("warmup", True):
            self.model_warming = True
            threading.Thread(target=self.warm_model, daemon=True).start()

    def warm_model(self):
        """Холостой запрос: веса и промпт попадают в память до первого вопроса."""
        server = self.server
        try:
            started = time.monotonic()
            self.wait_local_model()
            # один короткий запрос: с инструментами прогрев задерживал первый настоящий ответ
            messages = [{"role": "system", "content": self.system_prompt(None)},
                        {"role": "user", "content": "привет"}]
            url, payload = self.build_request("openai", LOCAL_URL + "/v1", "local", messages, None)
            http_json(url, dict(payload, max_tokens=1), timeout=300)
            timing_log(f"прогрев модели: {time.monotonic() - started:.1f} с")
        except Exception as exc:
            if server is self.server:           # не из-за того, что модель сменили на ходу
                timing_log(f"прогрев модели не получился: {exc}")
        finally:
            if server is self.server:
                self.model_warming = False      # и при ошибке: иначе Дженна не появится совсем

    def wait_local_model(self, limit=150):
        deadline = time.monotonic() + limit
        while time.monotonic() < deadline:
            try:
                http_json(LOCAL_URL + "/health", timeout=3)
                return
            except Exception:
                if self.server.poll() is not None: # type: ignore
                    log = (MODEL_DIR / "llama.log").read_text(encoding="utf-8", errors="replace")
                    raise RuntimeError("llama-server закрылся:\n" + log[-700:])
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
        if not (SILERO_DIR / f"{name}.pt").exists():
            messagebox.showinfo("Дженна", "Скачиваю голос. Это нужно один раз и займёт несколько минут. "
                                "Пока качаю, отвечаю запасным голосом.")

        def done(error):
            self.loading_voices.discard(name)
            if error:
                messagebox.showerror("Дженна: голос не загрузился", error)

        def work():
            error = ""
            try:
                self.speaker.silero.prepare(name)
                self.speaker.warm()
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
            self.config.get("whisper_model", "small"),
            lambda active: later(0, self.set_recognizing, active))

    def chime(self):
        """Тихий сигнал «услышала имя». Микрофон не отключается, чтобы не обрезать команду."""
        path = ROOT / "character" / "sounds" / "hear.wav"
        if self.config.get("sounds", True) and path.exists():
            self.voice_of_feelings.start(path)

    def set_recognizing(self, active):
        now = time.monotonic()
        if active:
            if now >= self.listen_until:        # имя не поймалось на лету
                self.chime()
            else:                               # окно не должно истечь, пока разбираем
                self.listen_until = max(self.listen_until, now + 30)
        elif self.recognizing:
            self.listen_until = min(self.listen_until, now + WAKE_SECONDS)
        self.recognizing = active

    def load_current_voice(self):
        if self.speaker.voice.startswith("vosk:"):
            self.speaker.vosk.load(self.speaker.warm)
        elif self.speaker.voice.startswith("silero:"):
            self.load_voice(self.speaker.voice)

    def heard(self, text):
        if self.listener is None or self.replying:
            return
        now = time.monotonic()
        called, rest = split_wake(text)
        by_partial, self.name_partial = self.name_partial, False
        if by_partial and not called and len(text.split()) == 1 and now < self.listen_until:
            return                              # это было имя, расслышанное иначе: ждём дальше
        if called and not rest:                 # только имя: ждём команду
            if now >= self.listen_until:
                self.chime()
            self.listen_until = now + WAKE_SECONDS
            self.listen_limit = now + 45
            return
        if not called and now >= self.listen_until:
            return                              # разговор не с ней
        text = rest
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
            self.listen_until = max(self.listen_until, min(now + FOLLOW_SECONDS, self.listen_limit))
        elif split_wake(text)[0]:               # услышала имя: сразу начинает ждать
            self.listen_until = now + WAKE_SECONDS
            self.listen_limit = now + 45
            self.name_partial = True
            self.chime()

    def listen_failed(self, error):
        self.listener = None
        messagebox.showerror("Голосовой режим не включился", error)
        self.load_current_voice()

    def quit(self):
        self.timer.stop()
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
