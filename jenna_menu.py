"""Меню по правой кнопке и всё, что оно переключает."""

import re
import subprocess
import threading
import time

from PySide6.QtGui import QActionGroup
from PySide6.QtWidgets import QInputDialog, QLineEdit, QMenu

import jenna_anim
import jenna_download
import jenna_fast
import jenna_brains
import jenna_system
import jenna_setup
from jenna_config import CONFIG_PATH, DEFAULT_CONFIG, MODEL_DIR, ROOT, SECRETS_PATH, read_json, save_json, voice_log
from jenna_ui import later, SIZES, messagebox
from jenna_model import server_models
from jenna_actions import known_folder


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
        sizes = self.menu.addMenu("Размер")
        self.size_actions, rulers = {}, QActionGroup(sizes)
        for key, (title, factor) in SIZES.items():
            action = sizes.addAction("", lambda k=key: self.set_size(k))
            self.mark(action, f"{title} ({round(factor * 100)}%)")
            rulers.addAction(action)
            self.size_actions[key] = action
        current = self.config.get("size")
        self.size_actions[current if current in SIZES else "standard"].setChecked(True)

        self.modules_menu = self.menu.addMenu("Модули")
        self.fill_modules()
        self.menu.addSeparator()
        # галочки
        think = self.menu.addAction("")
        self.mark(think, "Размышления (тщательные, но медленные ответы)")
        think.setChecked(bool(self.config.get("thinking", False)))
        think.toggled.connect(self.set_thinking)
        self.power_action = self.menu.addAction("")
        self.mark(self.power_action, "Выключать и перезагружать компьютер")
        self.power_action.setChecked(bool(self.config.get("allow_power")))
        self.power_action.toggled.connect(self.set_power)
        self.menu.addSeparator()
        self.menu.addAction("Просканировать игры и программы", self.scan_apps)
        self.menu.addAction("Настроить меня заново…", self.run_setup)
        self.menu.addSeparator()
        self.menu.addAction("Закрыть Дженну", self.quit)

    def first_start(self):
        if not self.config.get("onboarded"):
            self.gesture("wave", 4.0)
            self.speaker.speak(jenna_setup.HELLO, lambda: None, lambda: None)
            self.run_setup()
        self.start_listening()                     # слушать начинает после настройки

    def run_setup(self):
        answers = jenna_setup.ask(self.config)
        self.config["onboarded"] = True
        if answers:
            for key in ("user_name", "city", "country", "allow_power"):
                self.config[key] = answers[key]
            if not answers["city"]:
                self.config.pop("city")
            self.power_action.setChecked(answers["allow_power"])
        save_json(CONFIG_PATH, self.config)
        if answers and answers["scan"]:
            self.scan_apps()

    def scan_apps(self):
        def work():
            try:
                voice_log(f"сканирование: программ {jenna_fast.scan(known_folder, ROOT)}")
            except Exception as exc:
                voice_log(f"сканирование не удалось: {exc!r}")
        threading.Thread(target=work, daemon=True).start()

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

    def add_module(self):
        link, ok = QInputDialog.getText(None, "Дженна", jenna_system.LINK_HINT)
        link = link.strip().strip('"')
        if not ok or not link:
            return
        if not jenna_system.valid_link(link):
            messagebox.showinfo("Дженна", "Нужна ссылка https://…, spotify:… или путь к папке, песне или видео.")
            return
        guessed, kind = jenna_system.guess_service(link)
        name, ok = QInputDialog.getText(None, "Дженна", "Как это называть?", QLineEdit.Normal, guessed)
        if not ok or not name.strip():
            return
        kinds = ["Музыка", "Кино и видео"]
        chosen, ok = QInputDialog.getItem(None, "Дженна", "Что это?", kinds, 0 if kind == "music" else 1, False)
        if not ok:
            return
        modules = [m for m in self.config.get("modules", []) if m["name"].lower() != name.strip().lower()]
        modules.append({"name": name.strip(), "url": link, "kind": "music" if chosen == kinds[0] else "video"})
        self.config["modules"] = modules
        save_json(CONFIG_PATH, self.config)
        self.fill_modules()

    def remove_module(self, name):
        if messagebox.askyesno("Дженна", f"Убрать «{name}»?"):
            self.config["modules"] = [m for m in self.config.get("modules", []) if m["name"] != name]
            save_json(CONFIG_PATH, self.config)
            self.fill_modules()

    def fill_modules(self):
        self.modules_menu.clear()
        self.modules_menu.addAction("Добавить ссылку…", self.add_module)
        for module in self.config.get("modules", []):
            self.modules_menu.addAction(f"Убрать: {module['name']}", lambda n=module["name"]: self.remove_module(n))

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
                action = sub.addAction("", lambda s=slot, k=key: self.set_look({s: k}))
                self.mark(action, item["title"])
                group.addAction(action)
                self.item_actions[slot, key] = action
        menu.addSeparator()
        action = menu.addAction("")
        self.mark(action, "Звуки, когда гладят и когда падает")
        action.setChecked(bool(self.config.get("sounds", True)))
        action.toggled.connect(self.set_sounds)
        actions = menu.addMenu("Анимации")
        for key, title in jenna_anim.TITLES.items():
            actions.addAction(title).triggered.connect(
                lambda _=False, k=key: self.animator.play(k, time.monotonic()))
        dance = menu.addAction("")
        self.mark(dance, "Танцевать под музыку")
        dance.setChecked(bool(self.config.get("dance", True)))
        dance.toggled.connect(self.set_dance)
        look = self.config.get("look") or (
            {"top": "work"} if self.config.get("outfit") == "work" else {})
        if look and not self.config.get("skirt_by_default"):   # один раз: юбка в складку вместо «без юбки»
            look = dict(look, skirt="pleated")
        self.config["skirt_by_default"] = True
        self.set_look(look, animate=False)
        save_json(CONFIG_PATH, self.config)

    def set_dance(self, value):
        self.config["dance"] = bool(value)
        save_json(CONFIG_PATH, self.config)

    def set_sounds(self, value):
        self.config["sounds"] = bool(value)
        save_json(CONFIG_PATH, self.config)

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
        self.size_actions[key].setChecked(True)
        self.config["size"] = key
        save_json(CONFIG_PATH, self.config)
        self.last_paint = 0.0
        self.window.update()

    def set_thinking(self, value):
        self.config["thinking"] = bool(value)
        save_json(CONFIG_PATH, self.config)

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
