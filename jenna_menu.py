"""Меню по правой кнопке и всё, что оно переключает."""

import re
import subprocess
import time
import threading

from PySide6.QtCore import Qt
from PySide6.QtGui import QActionGroup
from PySide6.QtWidgets import QInputDialog, QLineEdit, QMenu

import jenna_download
import jenna_fast
import jenna_brains
import jenna_settings
import jenna_setup
import jenna_startup
from jenna_config import CONFIG_PATH, DEFAULT_CONFIG, MODEL_DIR, SECRETS_PATH, read_json, save_json
from jenna_ui import later, SIZES, messagebox, work_area
from jenna_model import server_models


MENU_STYLE = """
QMenu { background: #141115; color: #f6eee8; border: 1px solid #7a3d14; border-radius: 12px; padding: 6px;
        font: 10pt "Segoe UI"; }
QMenu::item { padding: 8px 28px 8px 14px; border-radius: 7px; margin: 1px 0; }
QMenu::item:selected { background: #ff7a1a;
                       color: #0f0d10; }
QMenu::separator { height: 1px; background: #33282f; margin: 5px 10px; }
QMenu::indicator { width: 0; }
"""


def style_menu(menu):
    """Тёмное меню со скруглёнными углами, вместе со всеми подменю."""
    menu.setWindowFlags(menu.windowFlags() | Qt.FramelessWindowHint | Qt.NoDropShadowWindowHint)
    menu.setAttribute(Qt.WA_TranslucentBackground)
    menu.setStyleSheet(MENU_STYLE)
    for action in menu.actions():
        if action.menu():
            style_menu(action.menu())


class Menu:
    """Часть JennaApp: меню по правой кнопке и всё, что оно переключает."""

    def build_menu(self):
        self.menu = QMenu()
        # кнопки
        self.menu.addAction("Открыть чат", self.open_chat)
        self.menu.addSeparator()
        # выбор из списка
        models = self.menu.addMenu("Модель")
        self.tier_actions, group = {}, QActionGroup(models)
        for tier, title in jenna_fast.TIERS.items():
            action = models.addAction("", lambda t=tier: self.set_tier(t))
            self.mark(action, f"{title} ({jenna_fast.REQUIREMENTS[tier]})")
            group.addAction(action)
            self.tier_actions[tier] = action
        self.tier_actions.get(self.config.get("tier"), self.tier_actions["standard"]).setChecked(True)
        self.cloud_action = models.addAction("", self.setup_cloud)
        self.mark(self.cloud_action, "Облачная, по API-ключу… (нужен интернет)")
        group.addAction(self.cloud_action)
        if self.config.get("cloud"):
            self.cloud_action.setChecked(True)
        if self.character.wardrobe:
            self.build_wardrobe(self.menu.addMenu("Гардероб"))
        self.menu.addSeparator()
        self.menu.addAction("Настройки…", lambda: self.open_settings("settings"))
        self.menu.addSeparator()
        self.menu.addAction("Закрыть Дженну", self.quit)
        style_menu(self.menu)

    def open_voice_manager(self):
        """Открывает проверку, установку и выбор локальных голосов из настроек."""
        import jenna_voice_manager
        if getattr(self, "voice_manager", None) is None:
            self.voice_manager = jenna_voice_manager.VoiceManager(self)
        self.voice_manager.refresh()
        self.voice_manager.showNormal()
        self.voice_manager.raise_()
        self.voice_manager.activateWindow()

    def first_start(self):
        fresh = not self.config.get("onboarded")
        needs_license = not self.config.get("license_accepted", False)
        if fresh or needs_license:
            answers = jenna_setup.ask(self.config)
            if answers is None or not answers.get("license_accepted"):
                # Без явного согласия условиям приложение не переходит в рабочий режим.
                self.quit()
                return
            should_scan = True
            if answers is not None:
                should_scan = bool(answers.get("scan", True))
                self.config.update({
                    "user_name": answers.get("user_name", ""),
                    "city": answers.get("city", ""),
                    "country": answers.get("country", self.config.get("country", "")),
                    "allow_power": bool(answers.get("allow_power", False)),
                    "license_accepted": True,
                })
                requested_autostart = bool(answers.get("autostart", True))
                ok, error = jenna_startup.set_autostart(requested_autostart)
                if ok:
                    self.config["autostart"] = requested_autostart
                else:
                    messagebox.showwarning("Автозапуск Дженны", error)
            self.config["onboarded"] = True
            self.config["license_accepted"] = True
            save_json(CONFIG_PATH, self.config)
            self.gesture("wave", 4.0)
            self.say(jenna_setup.HELLO, lambda: self.set_talking(True))
            self.open_settings("settings")
            if should_scan:
                self.scan_apps()
        if not self.config.get("chat_only"):
            self.start_listening()

    def open_settings(self, tab="settings"):
        if self.settings is None:
            self.settings = jenna_settings.SettingsWindow(self)
        x, y = self.position()
        left, top, right, bottom = work_area(self.window, x, y, *self.canvas_size)
        width, height = self.settings.width(), min(self.settings.height(), bottom - top - 50)
        self.settings.resize(width, height)
        beside = x - width - 10 if x - left > width + 20 else min(right - width - 10, x + self.canvas_size[0] + 10)
        if not self.settings.isVisible():
            self.settings.move(max(left + 5, beside), max(top + 10, min(y + 30, bottom - height - 40)))
        self.settings.open_tab(tab)

    def scan_apps(self):
        """Открывает настройки, чтобы было видно полосу сканирования."""
        self.open_settings("settings")
        self.settings.scan()

    def show_menu(self, point):
        self.window.activateWindow()             # чтобы меню закрывалось щелчком мимо
        self.menu.popup(point.toPoint())

    def setup_cloud(self):
        """Окна: провайдер, модель, ключ."""
        current = self.config.get("cloud")

        def cancel():
            tier = self.config.get("tier", "standard")
            chosen = self.cloud_action if current else self.tier_actions.get(tier, self.tier_actions["standard"])
            chosen.setChecked(True)
        if self.replying:
            messagebox.showinfo("Дженна", "Подожди, пока я договорю.")
            return cancel()
        providers = jenna_brains.PROVIDERS
        titles = [value[0] for value in providers.values()]
        title, ok = QInputDialog.getItem(None, "Дженна", "Чьи мозги подключить?\n\nТвои сообщения и то, что я читаю "
                                         "по твоей просьбе, будут уходить на сервер провайдера. Запросы платные.",
                                         titles, 0, False)
        if not ok:
            return cancel()
        provider = list(providers)[titles.index(title)]
        base = ""
        if provider == "custom":
            base, ok = QInputDialog.getText(None, "Дженна", "Адрес API (например https://…/v1):")
            base = base.strip()
            if not ok or not re.match(r"https://|http://(localhost|127\.0\.0\.1)[:/]", base):
                return cancel()
        models = providers[provider][2]
        if models:
            model, ok = QInputDialog.getItem(None, "Дженна", "Модель:", models, 0, True)
        else:
            model, ok = QInputDialog.getText(None, "Дженна", "Название модели, как у провайдера:")
        model = model.strip()
        if not ok or not model:
            return cancel()
        secrets = read_json(SECRETS_PATH, {})
        key, ok = QInputDialog.getText(None, "Дженна", "API-ключ" + (" (пусто: оставить прежний)" if secrets.get(provider) else "") + ":",
                                       QLineEdit.Password)
        key = key.strip() or secrets.get(provider, "")
        if not ok or not key:
            return cancel()
        secrets[provider] = key
        save_json(SECRETS_PATH, secrets)
        self.config["cloud"] = {"provider": provider, "model": model, "base": base}
        save_json(CONFIG_PATH, self.config)
        self.stop_local_model()
        self.server = None
        self.cloud_action.setChecked(True)

    def set_power(self, value):
        self.config["allow_power"] = bool(value)
        save_json(CONFIG_PATH, self.config)

    def mark(self, action, title):
        """Пункт с крестиком в квадратике, когда он включён."""
        action.setCheckable(True)
        show = lambda on: action.setText(("☒  " if on else "☐  ") + title)
        action.toggled.connect(show)
        show(action.isChecked())

    def build_wardrobe(self, menu):
        """Вещи по разделам."""
        self.item_actions = {}
        for slot, section in self.character.wardrobe.items():
            sub = menu.addMenu(section["title"])
            group = QActionGroup(sub)
            for key, item in section["items"].items():
                action = sub.addAction("", lambda s=slot, k=key: self.wear_from_menu(s, k))
                self.mark(action, item["title"])
                group.addAction(action)
                self.item_actions[slot, key] = action
        menu.addSeparator()
        self.ball_action = menu.addAction("", self.toggle_ball)
        self.mark(self.ball_action, "Мячик")
        menu.aboutToShow.connect(lambda: self.ball_action.setChecked(self.ball.state == "play"))
        look = self.config.get("look") or (
            {"top": "work"} if self.config.get("outfit") == "work" else {})
        if look and not self.config.get("skirt_by_default"):   # один раз: юбка в складку вместо «без юбки»
            look = dict(look, skirt="pleated")
        self.config["skirt_by_default"] = True
        self.set_look(look, animate=False)
        save_json(CONFIG_PATH, self.config)

    def toggle_ball(self):
        if self.ball.state == "play":
            self.ball.take()
        else:
            self.gesture(None, 0)
            self.animator.stop(time.monotonic())
            self.ball.give(time.monotonic())

    def set_dance(self, value):
        self.config["dance"] = bool(value)
        save_json(CONFIG_PATH, self.config)

    def set_sounds(self, value):
        self.config["sounds"] = bool(value)
        save_json(CONFIG_PATH, self.config)

    def set_animations(self, value):
        self.config["animations"] = bool(value)
        if not value:
            self.gesture(None, 0)
        save_json(CONFIG_PATH, self.config)

    def set_chat_only(self, value):
        """Только переписка: не говорит и не слушает микрофон."""
        self.config["chat_only"] = self.speaker.muted = bool(value)
        if not value:
            self.load_current_voice()
        save_json(CONFIG_PATH, self.config)
        if value:
            self.speaker.stop()
            if self.listener is not None:
                self.listener.stopped.set()
                self.listener = None
            self.listen_until = self.attentive_until = 0.0
            self.voice_turn = False
        elif self.listener is None:
            self.start_listening()

    def wear_from_menu(self, slot, key):
        old = self.current_look().get(slot)
        self.set_look({slot: key})
        new = self.current_look().get(slot)
        if new != old:
            self.reactions.clothes(slot, new, time.monotonic())

    def current_look(self):
        """Что надето: по одной вещи на раздел, неизвестные заменяются обычными."""
        standard = self.character.looks["standard"]["items"]
        worn = dict(standard, **self.character.look)
        return {slot: key if key in self.character.wardrobe[slot]["items"] else standard[slot]
                for slot, key in worn.items() if slot in self.character.wardrobe}

    def set_look(self, items, animate=True):
        """Переодевает (часть вещей или все), показывает смену и запоминает."""
        old = self.current_look()
        new = dict(old, **{k: v for k, v in items.items() if k in old})
        new = {slot: key if key in self.character.wardrobe[slot]["items"] else old[slot] for slot, key in new.items()}
        animate = animate and new != old and self.window.isVisible()
        before = self.snapshot() if animate else None
        try:
            self.character.wear(new)
        except FileNotFoundError as exc:
            messagebox.showerror("Не получилось переодеться", str(exc))
            new, before = self.current_look(), None
        if before is not None:
            self.change = (before, time.monotonic())
        for (slot, key), action in self.item_actions.items():
            action.setChecked(new.get(slot) == key)
        if self.config.get("look") != new:
            self.config["look"] = new
            save_json(CONFIG_PATH, self.config)
        self.last_paint = 0.0
        self.window.update()

    def set_size(self, key):
        """Меняет размер: ноги и середина остаются на месте."""
        x, y = self.position()
        centre, ground = x + self.canvas_size[0] / 2, y + self.feet
        self.scale = SIZES[key][1]
        self.canvas_size = tuple(round(v * self.scale) for v in self.character.size)
        self.feet = round(self.character.feet * self.scale)
        self.change = None
        self.window.resize_to(self.scale)
        self.character.set_detail(self.scale, self.window.devicePixelRatioF())
        self.hop_base, self.falling = None, False
        x = centre - self.canvas_size[0] / 2
        self.move_window(x, min(ground - self.feet, self.floor_y(x, ground - self.feet)))
        self.stop_drag()                             # если стояла не на полу, упадёт
        self.config["size"] = key
        save_json(CONFIG_PATH, self.config)
        self.last_paint = 0.0
        self.window.update()

    def offer_download(self, tier):
        """Спрашивает и качает модель для уровня, которого нет в комплекте."""
        model = jenna_download.MODELS[tier]
        if self.download is not None:
            busy = jenna_download.MODELS[self.download["tier"]]["title"]
            if messagebox.askyesno("Дженна", f"Сейчас качается {busy}: {self.download['done']}%.\n\n"
                                   "Остановить загрузку? Потом её можно продолжить."):
                if self.download is not None:
                    self.download["cancel"].set()
            return
        folder = MODEL_DIR / tier
        folder.mkdir(parents=True, exist_ok=True)
        part = folder / (model["file"] + ".part")
        need = model["size"] - (part.stat().st_size / 1e9 if part.exists() else 0) + 1
        if jenna_download.free_gb(folder) < need:
            messagebox.showinfo("Дженна", f"Не хватает места на диске: нужно около {need:.0f} ГБ.")
            return
        if not messagebox.askyesno("Дженна", f"Модели «{model['title']}» ещё нет. Скачать её?\n\n"
                                   f"Размер около {model['size']} ГБ, с huggingface.co. Нужно {jenna_fast.REQUIREMENTS[tier]}."):
            return
        state = self.download = {"tier": tier, "done": 0, "cancel": threading.Event()}

        def work():
            error = ""
            try:
                jenna_download.download(model["url"], folder / model["file"], state["cancel"],
                                        lambda done: state.update(done=int(done * 100)))
            except jenna_download.Cancelled:
                error = "cancelled"
            except Exception as exc:
                error = str(exc)
            later(0, self.download_finished, tier, error)
        threading.Thread(target=work, daemon=True).start()

    def download_finished(self, tier, error):
        self.download = None
        title = jenna_download.MODELS[tier]["title"]
        if error == "cancelled":
            return
        if error:
            messagebox.showerror("Дженна", f"Не получилось скачать {title}:\n{error}")
            return
        if messagebox.askyesno("Дженна", f"{title} скачана. Переключиться на неё сейчас?"):
            self.set_tier(tier)

    def set_tier(self, tier):
        """Переключает модель из меню."""
        previous = self.config.get("tier", "standard")
        was_cloud = bool(self.config.get("cloud"))
        current = self.cloud_action if was_cloud else self.tier_actions.get(previous, self.tier_actions["standard"])
        if self.replying:
            current.setChecked(True)
            messagebox.showinfo("Дженна", "Подожди, пока я договорю.")
            return
        title = jenna_fast.TIERS[tier]
        problem = ""
        engine = MODEL_DIR.is_dir() and any(MODEL_DIR.rglob("llama-server*"))
        if engine and tier in jenna_download.MODELS and jenna_fast.tier_file(MODEL_DIR, tier) is None:
            current.setChecked(True)                 # переключим, когда скачается
            self.offer_download(tier)
            return
        if self.server is not None or engine:
            if jenna_fast.tier_file(MODEL_DIR, tier) is None:
                problem = f"Положи любой файл .gguf в папку model/{tier}."
        else:
            base = self.config.get("api_base", DEFAULT_CONFIG["api_base"]).rstrip("/")
            try:
                names = server_models(base, self.config.get("mode"), timeout=5)
                name = self.config.get("tier_models", {}).get(tier) or jenna_fast.tier_name(names, tier)
                if name:
                    self.config["model"] = name
                else:
                    problem = f"На сервере нет подходящей модели для уровня «{title}». Скачай её в LM Studio."
            except Exception as exc:
                problem = f"Сервер модели не отвечает: {exc}"
        if problem:
            current.setChecked(True)
            messagebox.showinfo("Дженна", problem)
            return
        self.config["cloud"] = None
        self.config["tier"] = tier
        self.tier_actions[tier].setChecked(True)
        save_json(CONFIG_PATH, self.config)
        if self.server is not None:
            self.stop_local_model()
            try:
                self.server.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self.server.kill()
            self.server = None
        self.start_local_model()
