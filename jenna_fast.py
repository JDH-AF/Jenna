# -*- coding: utf-8 -*-
"""Простые команды без модели и поиск игр, программ и файлов по неточному названию."""
import json
import os
import re
import sys
import threading
import time
from difflib import SequenceMatcher
from pathlib import Path

# расширения, которые не входят в название
HIDE_EXT = {".lnk", ".url", ".exe", ".bat", ".cmd", ".txt", ".doc", ".docx", ".pdf", ".xlsx", ".pptx",
            ".png", ".jpg", ".jpeg", ".mp3", ".mp4", ".mkv", ".zip", ".rar", ".py", ".pyw"}
SKIP_DIRS = {"node_modules", "__pycache__", "venv", "appdata", "$recycle.bin"}
CACHE_SECONDS = 60
_cache = {"time": 0.0, "items": []}
_lock = threading.Lock()

CYR = dict(zip("абвгдежзийклмнопрстуфхцчшщъыьэюя",
               ("a b v g d e zh z i i k l m n o p r s t u f h ts ch sh sh _ i _ e u ya").split()))
NUMBERS = {"один": "1", "два": "2", "две": "2", "три": "3", "четыре": "4", "пять": "5",
           "шесть": "6", "семь": "7", "восемь": "8", "девять": "9", "десять": "10",
           "ii": "2", "iii": "3", "iv": "4"}


def words_of(text):
    text = str(text).lower().replace("ё", "е")
    return [NUMBERS.get(w, w) for w in re.findall(r"[a-zа-я]+|\d+", text)]


def latin(text):
    """Общий вид для русского и английского написания: «стим» и Steam сближаются."""
    s = "".join("" if CYR.get(c) == "_" else CYR.get(c, c) for c in "".join(words_of(text)))
    for old, new in (("ck", "k"), ("ph", "f"), ("ee", "i"), ("ea", "i"), ("oo", "u"), ("c", "k"),
                     ("q", "k"), ("w", "v"), ("x", "ks"), ("y", "i")):
        s = s.replace(old, new)
    s = re.sub(r"(?<=[^aeiou\d]{1}[aiou][^aeiou\d])e$", "", s)          # немая e: rune -> run
    return re.sub(r"(\D)\1+", r"\1", s)


def score(query, name):
    """Учитывает падеж: «террарию» ищется и как «террария»."""
    base = re.sub(r"[ую]\b", lambda m: "а" if m.group() == "у" else "я", str(query).lower())
    return max(_score(query, name), _score(base, name))


def _score(query, name):
    """Насколько название похоже на то, что просили (0..1)."""
    q, n = words_of(query), words_of(name)
    if not q or not n:
        return 0.0
    if q == n:
        return 1.0
    if [w for w in q if w.isdigit()] != [w for w in n if w.isdigit()] and any(w.isdigit() for w in q):
        return 0.0                                    # «дота 2» и «дота 3» — разное
    a, b = latin(query), latin(name)
    if not a or not b:
        return 0.0
    if a == b:
        return 0.98
    best = SequenceMatcher(None, a, b).ratio()
    if len(a) >= 4 and a in b:                        # «ведьмак» внутри длинного названия
        best = max(best, 0.80 + 0.15 * len(a) / len(b))
    if all(any(SequenceMatcher(None, latin(x), latin(y)).ratio() >= 0.8 for y in n) for x in q):
        best = max(best, 0.78 + 0.1 * min(len(q) / len(n), 1))
    # сходство по согласным: гласные в английских названиях читаются по-разному
    ca, cb = (re.sub(r"[aeiou]", "", s) for s in (a, b))
    if len(ca) >= 3 and ca == cb:
        best = max(best, 0.88)
    if min(len(ca), len(cb)) >= 4 and ca[0] == cb[0]:          # «дельтора» и deltarune
        best = max(best, 0.86 * SequenceMatcher(None, ca, cb).ratio())
    return best


def _walk(root, depth, rank, out, limit):
    try:
        entries = list(os.scandir(root))
    except OSError:
        return
    for entry in entries:
        if len(out) >= limit:
            return
        name = entry.name
        if name.startswith((".", "~$")) or name.lower() == "desktop.ini":
            continue
        try:
            is_dir = entry.is_dir(follow_symlinks=False)
        except OSError:
            continue
        stem, ext = os.path.splitext(name)
        title = name if is_dir or ext.lower() not in HIDE_EXT else stem
        title = re.sub(r"\s*[-—–]\s*(ярлык|shortcut)(\s*\(\d+\))?$", "", title, flags=re.I)
        if not re.search(r"uninstall|деинсталл|удалить|удаление", title, re.I):
            out.append((title, Path(entry.path), rank, is_dir))
        if is_dir and depth > 1 and name.lower() not in SKIP_DIRS:
            _walk(entry.path, depth - 1, rank, out, limit)


def places(known_folder):
    """(папка, глубина, важность: чем меньше, тем раньше)."""
    result = [(known_folder("Desktop", "Desktop"), 3, 0)]
    if sys.platform == "win32":
        public = Path(os.environ.get("PUBLIC", r"C:\Users\Public"))
        result.append((public / "Desktop", 2, 0))           # ярлыки игр часто лежат тут
        for variable in ("APPDATA", "PROGRAMDATA"):
            if os.environ.get(variable):
                result.append((Path(os.environ[variable]) / "Microsoft/Windows/Start Menu/Programs", 4, 1))
    for registry, plain in (("Personal", "Documents"), ("{374DE290-123F-4565-9164-39C4925E467B}", "Downloads"),
                            ("My Pictures", "Pictures")):
        result.append((known_folder(registry, plain), 3, 2))
    return result


def index(known_folder, fresh=False, progress=None):
    with _lock:
        if fresh or time.monotonic() - _cache["time"] > CACHE_SECONDS:
            items = []
            roots = places(known_folder)
            for number, (root, depth, rank) in enumerate(roots, 1):
                _walk(root, depth, rank, items, len(items) + 4000)
                if progress:
                    progress(number, len(roots))
            _cache.update(time=time.monotonic(), items=items)
        return _cache["items"]


def find(query, known_folder, only=None):
    """Список (оценка, название, путь), лучшие первыми. only: 'dir' или 'file'."""
    def search(items):
        found = []
        for title, path, rank, is_dir in items:
            if only and is_dir != (only == "dir"):
                continue
            value = score(query, title)
            app = rank < 2 and path.suffix.lower() in (".lnk", ".url", ".exe")
            if value >= (0.6 if app else 0.8) and path.exists():
                extra = 0.01 if path.suffix.lower() in (".lnk", ".url") else 0
                found.append((value - rank * 0.02 + extra, title, path))
        return sorted(found, key=lambda f: (-f[0], len(str(f[2]))))
    found = search(index(known_folder))
    if not found or found[0][0] < 0.95:          # вдруг только что появилось
        found = search(index(known_folder, fresh=True))
    return found


# ---------- Разбор команды ----------
MORE_SITES = """инстаграм=instagram.com;фейсбук=facebook.com;тикток=tiktok.com;тик ток=tiktok.com;
телеграм веб=web.telegram.org;ватсап=web.whatsapp.com;вотсап=web.whatsapp.com;дискорд веб=discord.com/app;
реддит=reddit.com;твиттер=x.com;пинтерест=pinterest.com;одноклассники=ok.ru;рутуб=rutube.ru;кинопоиск=kinopoisk.ru;
нетфликс=netflix.com;спотифай=open.spotify.com;яндекс музыку=music.yandex.ru;саундклауд=soundcloud.com;
переводчик=translate.google.com;гугл диск=drive.google.com;гугл карты=maps.google.com;карты=maps.google.com;
гугл переводчик=translate.google.com;гмейл=mail.google.com;яндекс почту=mail.yandex.ru;
алиэкспресс=aliexpress.com;озон=ozon.ru;вайлдберриз=wildberries.ru;авито=avito.ru;амазон=amazon.com;
стим сайт=store.steampowered.com;эпик геймс сайт=store.epicgames.com;роблокс сайт=roblox.com;
джемини=gemini.google.com;перплексити=perplexity.ai;дипсик=chat.deepseek.com;шедеврум=shedevrum.ai;
стаковерфлоу=stackoverflow.com;фигму=figma.com;канву=canva.com;ноушен=notion.so;гитлаб=gitlab.com;
википедия=ru.wikipedia.org;погоду=yandex.by/pogoda;новости=dzen.ru/news;дзен=dzen.ru"""
SITES = {"ютуб": "youtube.com", "ютюб": "youtube.com", "youtube": "youtube.com", "гугл": "google.com",
         "google": "google.com", "яндекс": "ya.ru", "вк": "vk.com", "вконтакте": "vk.com",
         "твич": "twitch.tv", "twitch": "twitch.tv", "гитхаб": "github.com", "почту": "mail.google.com",
         "википедию": "ru.wikipedia.org", "браузер": "google.com",
         "чатгпт": "chatgpt.com", "chatgpt": "chatgpt.com", "клод": "claude.ai", "claude": "claude.ai"}
SYSTEM = {"блокнот": "notepad.exe", "калькулятор": "calc.exe", "проводник": "explorer.exe",
          "пейнт": "mspaint.exe", "paint": "mspaint.exe", "диспетчер задач": "taskmgr.exe"}
FOLDER_NAMES = {"рабочий стол": "Рабочий стол", "документы": "Документы", "загрузки": "Загрузки",
                "изображения": "Изображения", "картинки": "Изображения"}
SITES.update(pair.strip().split("=") for pair in MORE_SITES.split(";"))
PLACE = r"(?:на рабочем столе|на рабочий стол|в документах|в загрузках|в изображениях|в картинках)"
PLACE_NAME = {"рабоч": "Рабочий стол", "докум": "Документы", "загру": "Загрузки",
              "изобр": "Изображения", "карти": "Изображения"}
OPEN = r"(?:открой|открыть|запусти|запустить|включи|відкрий)"
NOUN = r"(?:(игру|программу|приложение|файл|папку|ярлык|сайт)\s+)?"
MAKE = r"(?:создай|создать|сделай|зроби)"


def parse(text):
    """Команда целиком простая -> словарь, иначе None (тогда отвечает модель)."""
    s = re.sub(r"\s+", " ", str(text)).strip().strip(" .!")
    s = re.sub(r"^(?:(?:дженна|женя|ум|эм|ну|а|так|слушай|пожалуйста)\b[\s,]*)+", "", s, flags=re.I)
    s = re.sub(r"[\s,]*\b(?:пожалуйста|плиз|быстренько|мне)\b", "", s, flags=re.I).strip(" ,.!")
    if re.match(r"(?:можешь|давай)\s+(?:создать|сделать)", s, re.I):
        s = re.sub(r"^(?:можешь|давай)\s+", "", s, flags=re.I).rstrip("? ")
    if not s or "?" in s or len(s) > 80:
        return None
    place = re.search(PLACE, s, re.I)
    where = None
    if place:
        where = next(v for k, v in PLACE_NAME.items() if k in place.group().lower())
        s = re.sub(r"\s+", " ", s[:place.start()] + s[place.end():]).strip(" ,")
    # составные просьбы оставляем модели
    if re.search(r"[,;]|\b(?:и|потом|затем|напиши|найди|внутри|чтобы|не)\b", s, re.I):
        return None

    s = re.sub(r"\b(?:с твоим именем|со своим именем)\b", "Дженна", s, flags=re.I)
    s = re.sub(r"\bтекстовый (файл|документ)\b", "файл", s, flags=re.I)
    empty = re.fullmatch(MAKE + r"\s+(?:нов(?:ую|ый)\s+)?(папку|файл)", s, re.I)
    if empty:
        folder = empty.group(1).lower() == "папку"
        return {"do": "create", "kind": "folder" if folder else "file",
                "path": (where or "Рабочий стол") + "/" + ("Новая папка" if folder else "Новый файл.txt")}
    m = re.fullmatch(MAKE + r"\s+(?:новую\s+|новый\s+)?(папку|файл)\s+(?:(?:с названием|под названием|с именем)\s+)?(.+)", s, re.I)
    if m:
        name = m.group(2).strip().strip("\"'«»")
        if re.search(r'[<>:"/\\|?*]', name) or len(name.split()) > 4 or name.lower().startswith(("с ", "со ", "для ", "в ")):
            return None
        kind = "folder" if m.group(1).lower() == "папку" else "file"
        if kind == "file" and not Path(name).suffix:
            name += ".txt"
        return {"do": "create", "kind": kind, "path": (where or "Рабочий стол") + "/" + name}

    m = re.fullmatch(OPEN + r"\s+" + NOUN + r"(.+)", s, re.I)
    if m:
        noun, name = (m.group(1) or "").lower(), m.group(2).strip().strip("\"'«»")
        low = name.lower()
        if not noun and low in FOLDER_NAMES:
            return {"do": "path", "path": FOLDER_NAMES[low]}
        if noun in ("", "сайт") and low in SITES:
            return {"do": "url", "url": SITES[low]}
        if noun in ("", "сайт") and re.fullmatch(r"[\w-]+(\.[\w-]+)*\.(ru|com|org|net|tv|io|ai|ua)", low):
            return {"do": "url", "url": low}
        if len(name.split()) > 6:
            return None
        return {"do": "find", "name": name, "noun": noun, "where": where}
    return None


def aliases(root):
    """aliases.json: {"ведьмак": "The Witcher 3"} — свои прозвища для игр и программ."""
    try:
        data = json.loads((root / "aliases.json").read_text(encoding="utf-8"))
        return {" ".join(words_of(k)): str(v) for k, v in data.items()}
    except Exception:
        return {}


# ---------- Первое сканирование: ключи для голоса ----------
# как обычно произносят: слово в названии -> варианты
SPOKEN = {"deltarune": "дельтарун,дельта рун", "undertale": "андертейл", "minecraft": "майнкрафт",
          "tlauncher": "тлаунчер,тэ лаунчер,майнкрафт", "chess": "шахматы,чесс", "steam": "стим",
          "discord": "дискорд", "telegram": "телеграм,тг", "firefox": "фаерфокс,файрфокс",
          "chrome": "хром", "edge": "эдж", "visual studio code": "вс код,вэ эс код,визуал студио",
          "dota": "дота", "counter strike": "кс,контра,контр страйк", "genshin": "геншин",
          "roblox": "роблокс", "fortnite": "фортнайт", "witcher": "ведьмак", "cyberpunk": "киберпанк",
          "terraria": "террария", "valorant": "валорант", "obs": "обс", "word": "ворд", "excel": "эксель"}


def scan(known_folder, root, progress=None):
    """Ярлыки и программы с рабочего стола и из «Пуска» -> ключи в aliases.json. Возвращает их число."""
    path = root / "aliases.json"
    data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    apps = 0
    for title, item, rank, is_dir in index(known_folder, fresh=True, progress=progress):
        if rank >= 2 or is_dir or item.suffix.lower() not in (".lnk", ".url", ".exe"):
            continue
        apps += 1
        plain = " ".join(words_of(title))
        keys = [plain]
        for word, spoken in SPOKEN.items():
            if re.search(rf"\b{word}\b", plain):
                keys += spoken.split(",")
        for key in keys:
            if key:
                data.setdefault(key, title)        # свои прозвища не затираются
    data["_scan"] = "да"
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return apps


def remember(root, key, value):
    path = root / "aliases.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        data[" ".join(words_of(key))] = value
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    except (OSError, ValueError):
        pass                                       # испорченный файл не перезаписываем


# ---------- Собственные команды Дженны (фраза должна совпасть целиком) ----------
OWN = {"cross": r"скрести руки(?: на груди)?|сложи руки(?: на груди)?",
       "hips": r"(?:поставь )?руки в боки|руки на пояс",
       "wave": r"помаши(?: мне)?(?: рукой| ручкой)?",
       "think": r"задумайся|подумай|сделай задумчивый вид",
       "shrug": r"пожми плечами|разведи руками",
       "down": r"опусти руки|встань (?:ровно|нормально|смирно)","jump": r"(?:под|по)?прыгни|прыгай|подпрыгни",
       "wink": r"подмигни",
       "dance": r"(?:(?:а |ну )?(?:давай )?(?:можешь )?(?:(?:по|с)?танцуй|потанцуем|(?:по|с)танцевать))"
                r"(?: (?:мне|нам|для меня|со мной|немного|чуть чуть|еще))*",
       "nodance": r"(?:(?:хватит|перестань|прекрати|кончай) танцевать|не танцуй|(?:стоп|хватит) (?:танец|танцы|танцев))",
       "quit": r"(?:ну )?(?:все )?пока(?: пока)?(?: дженна)?|до свидания|закройся|выключись|отключись|закрой себя",
       "hide": r"спрячься|скройся|исчезни",
       "show": r"вернись|покажись|появись|выходи",
       "left": r"(?:отойди|иди|подвинься|встань)? ?(?:влево|налево)",
       "right": r"(?:отойди|иди|подвинься|встань)? ?(?:вправо|направо)",
       "center": r"(?:отойди|иди|подвинься|встань) (?:в центр|по центру|на середину|посередине)",
       "chat": r"открой (?:чат|переписку)",
       "nochat": r"(?:закрой|убери|сверни) (?:чат|переписку)"}


def own_command(text):
    s = " ".join(words_of(text))
    s = re.sub(r"^(?:(?:дженна|женя|ум|эм|ну|а|так)\s+)+|\s*\b(?:пожалуйста|плиз)\b", "", s).strip()
    return next((key for key, pattern in OWN.items() if re.fullmatch(pattern, s)), None)


# ---------- Выбор модели ----------
TIERS = {"standard": "Standard", "high": "High", "smart": "Smart"}
REQUIREMENTS = {"standard": "от 8 ГБ памяти", "high": "от 12 ГБ памяти", "smart": "от 16 ГБ памяти"}
# модели из комплекта и докачки: свой файл в той же папке важнее них
BUNDLED = {"ultragemma4-e2b-heretic-uncensored.Q3_K_S.gguf", "gemma-4-E4B-it-heretic-Q4_K_M.gguf",
           "gemma-4-12B-it-heretic-Q4_K_M.gguf"}
SIZES = {"standard": r"3|4(?:\.\d)?", "high": r"[7-9]", "smart": r"1\d|[2-9]\d"}


def tier_file(model_dir, tier):
    """Файл .gguf из model/<уровень>/. Стандартная может лежать и прямо в model."""
    def real(files):
        return sorted((p for p in files if "mmproj" not in p.name.lower()), key=lambda p: (p.name in BUNDLED, -p.stat().st_size))
    found = real((model_dir / tier).rglob("*.gguf"))
    if not found and tier == "standard":
        found = real(p for p in model_dir.rglob("*.gguf") if p.relative_to(model_dir).parts[0] not in (*TIERS, "fast"))   # fast: убранный уровень
    return found[0] if found else None


def tier_name(names, tier):
    """Модель нужного размера из списка сервера (LM Studio, Ollama)."""
    fit = [n for n in names if "embed" not in n.lower()
           and re.search(rf"(?<![\d.])e?(?:{SIZES[tier]})b(?![a-z])", n.lower())]
    return fit[0] if fit else None


# ---------- Закрытие окон и удаление в корзину ----------
BROWSERS = ("firefox", "chrome", "msedge", "opera", "browser", "brave", "vivaldi")
ALSO = {"блокнот": ["notepad"], "калькулятор": ["calc", "calculator"], "телеграм": ["telegram"],
        "фаерфокс": ["firefox"], "файрфокс": ["firefox"], "хром": ["chrome"], "эдж": ["msedge"],
        "диспетчер задач": ["taskmgr"], "вс код": ["code", "visual studio code"],
        "студио код": ["code"], "вижуал студио код": ["code"], "вижуалстудиокод": ["code"],
        "жалстудиокод": ["code"]}
CLOSE = r"(?:закрой|закрыть|выруби)\s+(?:(игру|программу|приложение|окно|папку)\s+)?(.+)"
MINIMIZE = r"сверни\s+(?:(игру|программу|приложение|окно|папку)\s+)?(.+)"
DELETE = r"(?:удали|удалить|сотри|снеси)\s+(?:(папку|файл|ярлык|игру|программу|приложение)\s+)?(.+)"


def action_command(text):
    """«закрой …» и «удали …» -> (действие, что это, название, где) или None."""
    s = re.sub(r"\s+", " ", str(text)).strip(" .!?")
    s = re.sub(r"^(?:(?:дженна|женя|ум|эм|ну|а|так|давай|можешь|пожалуйста)\b[\s,]*)+", "", s, flags=re.I)
    s = re.sub(r"[\s,]*\b(?:пожалуйста|плиз|мне)\b", "", s, flags=re.I).strip(" ,")
    where = None
    place = re.search(PLACE + r"|с рабочего стола|из документов|из загрузок", s, re.I)
    if place:
        where = next(v for k, v in PLACE_NAME.items() if k in place.group().lower())
        s = (s[:place.start()] + s[place.end():]).strip(" ,")
    for do, pattern in (("close", CLOSE), ("minimize", MINIMIZE), ("delete", DELETE)):
        m = re.fullmatch(pattern, s, re.I)
        if m:
            name = m.group(2).strip().strip("\"'«»")
            if len(name.split()) > 5 or name.lower() in ("это", "его", "ее", "её", "их", "все", "всё"):
                return None
            return do, (m.group(1) or "").lower(), name, where
    return None


def minimize_window(handle):
    import ctypes
    from ctypes import wintypes
    ctypes.windll.user32.ShowWindow(wintypes.HWND(handle), 6)     # SW_MINIMIZE


def pick_windows(windows, name, noun=""):
    """windows: (номер, заголовок, программа, класс окна). Возвращает (подходящие, это_вкладка)."""
    low = name.lower()
    if noun == "папку" or low in ("проводник", "папку"):
        return [w for w in windows if w[3] == "CabinetWClass"
                and (low in ("проводник", "папку") or score(name, w[1]) >= 0.8)], False
    if low == "браузер":
        return [w for w in windows if w[2].lower() in BROWSERS], False
    wanted = [name] + ALSO.get(low, [])
    by_program = [w for w in windows if max(score(q, w[2]) for q in wanted) >= 0.8]
    if by_program:
        return by_program, False
    def title_score(title):
        parts = [title] + re.split(r"\s+[-—–|]\s+", title)
        return max(score(q, p) for q in wanted for p in parts)
    found = [w for w in windows if title_score(w[1]) >= 0.8]
    apps = [w for w in found if w[2].lower() not in BROWSERS]
    return apps, bool(found) and not apps


def open_windows():
    import ctypes
    from ctypes import wintypes
    user, kernel = ctypes.WinDLL("user32"), ctypes.WinDLL("kernel32")
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR,
                                                  ctypes.POINTER(wintypes.DWORD)]
    result = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def visit(window, _):
        title, kind = ctypes.create_unicode_buffer(300), ctypes.create_unicode_buffer(100)
        user.GetWindowTextW(window, title, 300)
        user.GetClassNameW(window, kind, 100)
        pid = wintypes.DWORD()
        user.GetWindowThreadProcessId(window, ctypes.byref(pid))
        if (not user.IsWindowVisible(window) or not title.value or pid.value == os.getpid()
                or kind.value in ("Progman", "Shell_TrayWnd", "WorkerW")):
            return True
        program = ""
        process = kernel.OpenProcess(0x1000, False, pid.value)
        if process:
            path, size = ctypes.create_unicode_buffer(600), wintypes.DWORD(600)
            if kernel.QueryFullProcessImageNameW(process, 0, path, ctypes.byref(size)):
                program = path.value.rsplit("\\", 1)[-1].rsplit(".", 1)[0]
            kernel.CloseHandle(process)
        result.append((window, title.value, program, kind.value))
        return True
    user.EnumWindows(visit, 0)
    return result


def close_window(window):
    """Обычное закрытие, как крестиком: программа сама предложит сохранить. True, если окно исчезло."""
    import ctypes
    from ctypes import wintypes
    user = ctypes.WinDLL("user32")
    user.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    user.PostMessageW(window, 0x0010, 0, 0)          # WM_CLOSE
    for _ in range(10):
        time.sleep(0.1)
        if not user.IsWindow(wintypes.HWND(window)) or not user.IsWindowVisible(wintypes.HWND(window)):
            return True
    return False


def recycle(path):
    """Удаляет в корзину Windows."""
    import ctypes
    from ctypes import wintypes

    class Operation(ctypes.Structure):
        _fields_ = [("hwnd", wintypes.HWND), ("func", wintypes.UINT), ("source", ctypes.c_void_p),
                    ("target", ctypes.c_void_p), ("flags", ctypes.c_ushort), ("aborted", wintypes.BOOL),
                    ("mappings", ctypes.c_void_p), ("title", wintypes.LPCWSTR)]
    source = ctypes.create_unicode_buffer(str(path) + "\0")      # нужен двойной ноль в конце
    # в корзину, без лишних окон; если в корзину не помещается, Windows предупредит
    operation = Operation(None, 3, ctypes.addressof(source), None, 0x40 | 0x10 | 0x4 | 0x400 | 0x4000, False, None, None)
    code = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(operation))
    if code or operation.aborted:
        raise OSError(f"не удалось переместить в корзину (код {code})")
