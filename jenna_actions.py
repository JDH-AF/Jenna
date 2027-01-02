"""Действия на компьютере: открыть, создать, перенести, прочитать, удалить."""

import os
import re
import shutil
import subprocess
import sys
import time
import webbrowser
from pathlib import Path
import urllib.parse

import jenna_fast
import jenna_system
from jenna_config import ROOT, SECRETS_PATH


AI_SITES = {
    "chatgpt": "https://chatgpt.com/?q={}",
    "claude": "https://claude.ai/new?q={}",
    "perplexity": "https://www.perplexity.ai/search?q={}",
    "gemini": "https://gemini.google.com/app",
}


# эти файлы при открытии что-то запускают, поэтому сначала спрашиваем
RUNNABLE = {".exe", ".bat", ".cmd", ".com", ".msi", ".ps1", ".vbs", ".vbe", ".js", ".jse", ".wsf",
            ".hta", ".scr", ".pif", ".cpl", ".msc", ".lnk", ".url", ".reg", ".jar", ".py", ".pyw"}


FOLDERS = (  # как называют, имя в реестре Windows, обычное имя
    (("рабочий стол", "desktop"), "Desktop", "Desktop"),
    (("документы", "мои документы", "documents"), "Personal", "Documents"),
    (("загрузки", "downloads"), "{374DE290-123F-4565-9164-39C4925E467B}", "Downloads"),
    (("изображения", "картинки", "pictures"), "My Pictures", "Pictures"),
)


def known_folder(registry_name, plain_name):
    """Настоящее место папки (учитывает перенос в OneDrive)."""
    if sys.platform == "win32":
        try:
            import winreg
            key = r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders"
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as handle:
                return Path(os.path.expandvars(winreg.QueryValueEx(handle, registry_name)[0]))
        except OSError:
            pass
    return Path.home() / plain_name


def expand_path(text, network_refusal):
    """Понимает «Документы/…», ~ и относительные пути (они считаются от рабочего стола)."""
    text = str(text).strip().strip('"').replace("\\", "/")
    if not text:
        raise ValueError("пустой путь")
    if text.startswith("//"):
        raise ValueError(network_refusal)
    first, _, rest = text.partition("/")
    for names, registry_name, plain_name in FOLDERS:
        if first.lower() in names:
            return known_folder(registry_name, plain_name) / rest
    path = Path(os.path.expanduser(text))
    return path if path.is_absolute() else known_folder("Desktop", "Desktop") / path


def resolve_path(text):
    return expand_path(text, "сетевые пути не открываю").resolve()


def resolve_delete_path(text):
    """Нормализует путь, не переходя по символической ссылке в самом конце."""
    return Path(os.path.abspath(expand_path(text, "сетевые пути не удаляю")))


def inside_home(path):
    home = Path.home().resolve()
    return path == home or home in path.parents


def open_in_system(path):
    if sys.platform == "win32":
        os.startfile(str(path))
    else:
        subprocess.Popen(["xdg-open", str(path)])


SHORTCUTS = {".lnk", ".url"}


def inside_apps(path):
    """Лежит на рабочем столе или в меню «Пуск»: там то, что пользователь установил сам."""
    roots = [root for root, _, rank in jenna_fast.places(known_folder) if rank < 2]
    return any(root.resolve() in path.parents for root in roots if root.exists())


def open_found(name, confirm, only=None):
    """Ищет по неточному названию и открывает. None, если ничего похожего нет."""
    name = jenna_fast.aliases(ROOT).get(" ".join(jenna_fast.words_of(name)), name)
    found = jenna_fast.find(name, known_folder, only)
    if not found:
        return None
    best, title, path = found[0]
    if only != "dir" and path.is_dir():          # папка игры и программа в ней: запускаем программу
        best, title, path = next((f for f in found[1:] if f[0] > 0.9 and path in f[2].parents and f[2].is_file()), found[0])
    others = [f[1] for f in found if f[2] != path and f[0] > best - 0.03 and f[1].lower() != title.lower()
              and f[2] not in path.parents]
    if best < 0.75 or (best < 0.95 and others):
        names = list(dict.fromkeys([title] + [f[1] for f in found[1:4]]))
        return "Не уверена, что открыть. Похожее: " + ", ".join(names) + ". Скажи точнее."
    open_in_system(path)
    return f"Открыто: {path}"


PENDING = {"name": "", "until": 0.0}       # что не смогла найти: следующий ответ это уточнение


def answer_clarification(text, confirm):
    """Ответ одним названием («DELTARUNE») открывается сразу и запоминается как прозвище."""
    name = text.strip(" .!,")
    if not name or "?" in name or len(name.split()) > 4:
        return None
    waiting = time.monotonic() < PENDING["until"]
    found = jenna_fast.find(name, known_folder)
    if not found or found[0][0] < (0.75 if waiting else 0.95):
        return None
    if not waiting:             # просто слово в разговоре: запускаем только игры и программы
        apps = [f for f in found if f[0] >= 0.95 and f[2].is_file()
                and f[2].suffix.lower() in SHORTCUTS | {".exe"} and inside_apps(f[2].resolve())]
        if not apps or len({f[1].lower() for f in apps}) > 1:
            return None
        open_in_system(apps[0][2])
        return f"Открыто: {apps[0][2]}"
    result = open_found(name, confirm)
    if result and result.startswith("Открыто") and waiting and jenna_fast.score(PENDING["name"], found[0][1]) >= 0.4:
        jenna_fast.remember(ROOT, PENDING["name"], found[0][1])
        PENDING["until"] = 0.0
    return result


TO_DELETE = {"path": None, "until": 0.0}    # ждём «да» перед удалением


def move_to_trash(path):
    if sys.platform == "win32":
        jenna_fast.recycle(path)
    elif path.is_dir():
        shutil.rmtree(path)
    else:
        path.unlink()


def deletable(path):
    """Только то, что лежит в папке пользователя; не сами системные папки и не Дженна."""
    home = Path.home().resolve()
    real = path.parent.resolve() / path.name
    main = [known_folder(registry, plain).resolve() for _, registry, plain in FOLDERS]
    return (home in real.parents and not path.is_symlink() and real not in main
            and real != ROOT and real not in ROOT.parents and ROOT not in real.parents
            and not private(real))


def ask_delete(noun, name, where):
    if noun in ("игру", "программу", "приложение"):
        return "Не буду удалять программы: это в «Параметры → Приложения». Могу удалить ярлык: «удали ярлык …»."
    only = "dir" if noun == "папку" else "file" if noun else None
    exact = resolve_delete_path((where or "Рабочий стол") + "/" + name)
    if exact.exists() and not (only == "dir" and not exact.is_dir()):
        targets = [exact]
    else:                       # для удаления совпадение должно быть почти точным
        found = [f for f in jenna_fast.find(name, known_folder, only) if f[0] >= 0.86 and deletable(f[2])]
        if where:
            folder = resolve_delete_path(where)
            found = [f for f in found if folder in f[2].parents]
        targets = [f[2] for f in found if f[0] > found[0][0] - 0.02]
    if not targets:
        return f"Не нашла, что удалить: «{name}»."
    if len(targets) > 1:
        return "Не удалила: нашлось несколько. " + ", ".join(str(t) for t in targets[:4]) + ". Назови точнее."
    path = targets[0]
    if not deletable(path):
        return "Не буду это удалять: системная папка, моя папка или чужое место."
    TO_DELETE.update(path=path, until=time.monotonic() + 40)
    what = "папку со всем содержимым" if path.is_dir() else "файл"
    return f"Удалить в корзину {what} «{path.name}»? Скажи «да» или «нет»."


def answer_delete(text):
    """Ответ на вопрос об удалении. None, если это уже другой разговор."""
    path, waiting = TO_DELETE["path"], time.monotonic() < TO_DELETE["until"]
    TO_DELETE.update(path=None, until=0.0)     # вопрос действует только на следующую фразу
    if path is None or not waiting:
        return None
    words = jenna_fast.words_of(text)
    words = [w for w in words if w not in ("дженна", "пожалуйста")]
    if words and all(w in ("да", "ага", "угу", "давай", "удаляй", "удали", "подтверждаю", "конечно") for w in words):
        if not path.exists():
            return f"Не найдено: {path}"
        move_to_trash(path)
        return f"Удалено в корзину: {path}"
    if words and words[0] in ("нет", "не", "отмена", "отмени", "стой"):
        return "Не удаляю."
    return None


def minimize_app(noun, name):
    if sys.platform != "win32":
        return "Не умею сворачивать окна на этой системе."
    name = jenna_fast.aliases(ROOT).get(" ".join(jenna_fast.words_of(name)), name)
    windows = jenna_fast.open_windows()
    if name.lower() in ("все окна", "всё"):
        found = windows
    else:
        found, _ = jenna_fast.pick_windows(windows, name, noun)
    if not found:
        return f"Не вижу открытого окна «{name}»."
    for window in found:
        jenna_fast.minimize_window(window[0])
    return f"Свернуто: {name}"


def close_app(noun, name):
    if sys.platform != "win32":
        return "Не умею закрывать окна на этой системе."
    name = jenna_fast.aliases(ROOT).get(" ".join(jenna_fast.words_of(name)), name) # type: ignore
    found, tab = jenna_fast.pick_windows(jenna_fast.open_windows(), name, noun)
    if tab:
        return "Не закрываю: это вкладка в браузере. Скажи «закрой браузер», чтобы закрыть его целиком."
    if not found:
        return f"Не вижу открытого окна «{name}»."
    closed = [jenna_fast.close_window(w[0]) for w in found]
    if all(closed):
        return f"Закрыто: {name}"
    return "Не закрылось до конца: возможно, программа ждёт ответа, например про сохранение."

# «спроси у гемини …» выполняется сразу, без модели
ASK_AI = re.compile(r"^\s*(?:(?:дженна|женя)[,\s]+)?(?:спроси(?:ть)?|узнай)\s+(?:у\s+)?"
                    r"(?:(?P<gemini>гемини|джемини|gemini)|(?P<chatgpt>чат\s?(?:гпт|джипити)[а-я]*|chat\s?gpt)|"
                    r"(?P<claude>клод[а-я]*|claude)|(?P<perplexity>перплексити|perplexity))(?![a-zа-яё])"
                    r"[\s,:]+(?P<text>.+)$", re.I | re.S)


def fast_command(text, confirm, copy_text):
    asked = ASK_AI.match(text)
    if asked:
        service = next(name for name in AI_SITES if asked[name])
        return run_action("ask_ai", {"service": service, "text": asked["text"].strip()}, confirm, copy_text)
    """Простая команда без модели. None — пусть разбирается модель."""
    answer = answer_delete(text)
    if answer is not None:
        return answer
    action = jenna_fast.action_command(text)
    if action:
        do, noun, name, where = action
        if do == "minimize":
            return minimize_app(noun, name)
        return close_app(noun, name) if do == "close" else ask_delete(noun, name, where)
    command = jenna_fast.parse(text)
    if command is None:
        return answer_clarification(text, confirm)
    do = command["do"]
    if do == "url":
        return run_action("open_url", {"url": command["url"]}, confirm, copy_text)
    if do == "path":
        return run_action("open_path", {"path": command["path"]}, confirm, copy_text)
    if do == "create":
        return run_action("create_" + command["kind"], {"path": command["path"], "content": ""}, confirm, copy_text)
    name, noun = command["name"], command["noun"]
    if name.lower() in jenna_fast.SYSTEM and sys.platform == "win32":
        os.startfile(jenna_fast.SYSTEM[name.lower()])
        return f"Открыто: {name}"
    if command["where"]:                        # точное имя в названной папке
        exact = resolve_path(command["where"] + "/" + name)
        if exact.exists():
            return run_action("open_path", {"path": str(exact)}, confirm, copy_text)
    only = "dir" if noun == "папку" else "file" if noun in ("файл", "игру", "ярлык") else None
    result = open_found(name, confirm, only)
    if result is None and noun == "игру":       # игра может быть только папкой
        result = open_found(name, confirm)
    if result is None and (noun or (len(name.split()) <= 2 and not name.lower().startswith(("сво", "тво")))):
        result = f"Не нашла «{name}» ни на рабочем столе, ни в меню «Пуск», ни в документах и загрузках."
    if result and result.startswith("Не "):
        PENDING.update(name=name, until=time.monotonic() + 120)
    return result


def locate(text, only=None):
    """Точный путь или почти точное название. Возвращает (путь, объяснение если не вышло)."""
    exact = resolve_path(text)
    if exact.exists():
        return exact, ""
    name = str(text).replace("\\", "/").rstrip("/").split("/")[-1]
    found = [f for f in jenna_fast.find(Path(name).stem or name, known_folder, only) if f[0] >= 0.8]
    best = [f[2] for f in found if f[0] > found[0][0] - 0.02]
    if len(best) == 1:
        return best[0], ""
    if best:
        return None, "Не выбрала: нашлось несколько. " + ", ".join(map(str, best[:4]))
    return None, f"Не нашла «{name}»."


def private(path):
    """Служебные места и ключи: не читаем и не переносим туда или оттуда."""
    real = path.resolve()
    hidden = any(part.startswith(".") or part.lower() == "appdata" for part in real.parts)
    return hidden or real.name.lower() == SECRETS_PATH.name


def read_file(text, confirm, cloud=False):
    path, problem = locate(text, "file")
    if path is None:
        return problem
    if private(path) or not inside_home(path):
        return "Не буду это читать: служебный файл или не твоя папка."
    if cloud and not confirm(f"Отправить содержимое файла облачной модели?\n\n{path}"):
        return "Пользователь отказался отправлять файл."
    return f"Файл {path.name}:\n{jenna_system.read_text(path)}"


def move_path(source_text, folder_text):
    source, problem = locate(source_text)
    if source is None:
        return problem
    folder, problem = locate(folder_text, "dir")
    if folder is None:
        return problem
    if not folder.is_dir():
        return f"Не папка: {folder}"
    if not deletable(source) or private(source) or private(folder) or not inside_home(folder):
        return "Не буду это переносить: системная папка, моя папка или чужое место."
    target = folder / source.name
    if target.exists():
        return f"Уже существует, не трогаю: {target}"
    if source.is_dir() and source.resolve() in (folder.resolve(), *folder.resolve().parents):
        return "Не могу перенести папку саму в себя."
    shutil.move(str(source), str(target))
    return f"Перенесено: {source.name} → {folder}"


MOVE = (r"(?i)(?:перенеси|перемести|переложи|скинь)\s+(?:(?:файл|папку|ярлык)\s+)?(.+?)"
        r"(?:\s+(?:с рабочего стола|из документов|из загрузок))?\s+(?:в|во|на)\s+(?:папку\s+)?(.+)")


READ = r"(?i)(?:прочитай|прочти|почитай)\s+(?:(?:мне\s+)?(?:файл|документ)\s+)?(.+)"


def file_command(text, confirm, cloud):
    """«прочитай …» и «перенеси … в …» без модели."""
    s = re.sub(r"^(?:(?:дженна|женя|ну|а)\b[\s,]*)+", "", str(text).strip(" .!"), flags=re.I)
    s = re.sub(r"[\s,]*\b(?:пожалуйста|мне)\b", "", s, flags=re.I)
    if "?" in s or len(s) > 90 or re.search(r"(?i)\b(?:и|потом|затем)\b", s):
        return None
    m = re.fullmatch(MOVE, s)
    if m:
        places = {"рабоч": "Рабочий стол", "докум": "Документы", "загруз": "Загрузки", "картин": "Изображения"}
        folder = next((full for start, full in places.items() if m.group(2).lower().startswith(start)), m.group(2))
        return move_path(m.group(1), folder)
    m = re.fullmatch(READ, s)
    if m and len(m.group(1).split()) <= 5:
        return read_file(m.group(1), confirm, cloud)
    return None


def run_action(name, args, confirm, copy_text, cloud=False):
    """Выполняет одно действие. Возвращает, что получилось, словами."""
    def arg(key):
        value = str(args.get(key, "")).strip()
        if not value:
            raise ValueError("не указано: " + key)
        return value

    def browse(url):
        if not webbrowser.open_new_tab(url):
            raise OSError("браузер не открылся")

    if name in ("create_folder", "create_file"):
        path = resolve_path(arg("path"))
        if not inside_home(path) or private(path):
            return "Отказ: создаю только внутри твоей папки пользователя и не в служебных папках."
        if path.exists():
            return f"Уже существует, не трогаю: {path}"
        if name == "create_folder":
            path.mkdir(parents=True)
            return f"Создана папка: {path}"
        content = str(args.get("content", ""))
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "x", encoding="utf-8") as handle:
            handle.write(content)
        return f"Создан файл: {path}"
    if name == "read_file":
        return read_file(arg("path"), confirm, cloud)
    if name == "move_path":
        return move_path(arg("path"), arg("folder"))
    if name == "delete_path":
        candidate = resolve_delete_path(arg("path"))
        if candidate.is_symlink():
            return "Отказ: символические ссылки не удаляю."
        # Разрешаем удаление только внутри домашней папки; родитель нормализуется
        # отдельно, чтобы ссылка в промежуточной части пути не вывела наружу.
        try:
            parent = candidate.parent.resolve()
        except OSError:
            return f"Не удалось проверить путь: {candidate}"
        path = parent / candidate.name
        home = Path.home().resolve()
        if path == home or home not in path.parents:
            return "Отказ: удаляю только файлы и папки внутри твоей папки пользователя."
        if not path.exists():
            return f"Не найдено: {path}"
        if path.is_symlink():
            return "Отказ: символические ссылки не удаляю."
        if not path.is_file() and not path.is_dir():
            return "Отказ: можно удалять только обычные файлы и папки."
        if path.is_dir():
            prompt = ("Удалить папку ВМЕСТЕ СО ВСЕМ содержимым?\n"
                      "Перемещу в корзину.\n\n" + str(path))
        else:
            prompt = "Удалить этот файл? Перемещу в корзину.\n\n" + str(path)
        if not confirm(prompt):
            return "Пользователь отменил удаление."
        if not deletable(path):
            return "Отказ: это системная или служебная папка, ключи или папка самой Дженны."
        folder = path.is_dir()
        move_to_trash(path)
        return f"Удалена папка в корзину: {path}" if folder else f"Удалён файл в корзину: {path}"
    if name in ("open_path", "list_folder"):
        path = resolve_path(arg("path"))
        if not path.exists():
            if name == "open_path":
                wanted = str(args.get("path", "")).replace("\\", "/").rstrip("/").split("/")[-1]
                result = open_found(Path(wanted).stem or wanted, confirm)
                if result:
                    return result
            return f"Не найдено: {path}"
        if name == "list_folder":
            if not path.is_dir():
                return f"Это не папка: {path}"
            items = sorted(p.name + ("/" if p.is_dir() else "") for p in path.iterdir())
            return f"Содержимое {path}: " + (", ".join(items[:60]) or "пусто")
        open_in_system(path)
        return f"Открыто: {path}"
    if name == "open_url":
        url = arg("url")
        if "://" not in url:
            url = "https://" + url
        if not url.lower().startswith(("http://", "https://")):
            return "Отказ: открываю только сайты http и https."
        browse(url)
        return f"Открыт сайт: {url}"
    if name == "web_search":
        query = arg("query")
        browse("https://www.google.com/search?q=" + urllib.parse.quote(query))
        return f"Открыт поиск: {query}"
    if name == "ask_ai":
        service, text = arg("service").lower(), arg("text")
        if service not in AI_SITES:
            return "Не знаю такую нейросеть."
        copy_text(text)
        browse(AI_SITES[service].format(urllib.parse.quote(text[:1500])))
        return f"Открыт {service}, вопрос скопирован в буфер обмена (если поле пустое: Ctrl+V и Enter)."
    return "Такого действия нет."


QUICK_DONE = ("Открыто:", "Открыт сайт:", "Открыт поиск:")
