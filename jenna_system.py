# -*- coding: utf-8 -*-
"""Громкость, яркость, питание, музыка и кино по ссылкам, чтение файлов."""
import html
import re
import subprocess
import sys
import zipfile
from pathlib import Path

import jenna_extra
import jenna_fast

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
SHUTDOWN_DELAY = 15                          # секунд, чтобы успеть сказать «отмени выключение»
PC = r"(?:комп|компьютер|пк|ноутбук|ноут)"
READABLE = {".txt", ".md", ".log", ".csv", ".json", ".py", ".pyw", ".ini", ".html", ".xml", ".rpy", ".docx", ".pdf"}


def normalize(text):
    s = str(text).lower().replace("ё", "е")
    s = re.sub(r"[^a-zа-я0-9% -]", " ", s)
    s = re.sub(r"\b(?:дженна|женя|пожалуйста|плиз|мне|ну|а)\b", " ", s)
    return " ".join(s.split())


def command(text, modules):
    """Словарь с действием или None."""
    s = normalize(text)
    if not s or len(s) > 70:
        return None
    for do, pattern in (("shutdown", rf"(?:выключи|отключи|выруби) {PC}"),
                        ("reboot", rf"(?:перезагрузи|перезапусти|ребутни) {PC}"),
                        ("abort", r"(?:отмени|отмена) (?:выключени[ея]|перезагрузк[уи])|не (?:выключай|перезагружай)(?: комп\w*)?"),
                        ("mute", r"(?:выключи|включи|отключи|выруби) звук|без звука"),
                        ("playpause", r"пауза|(?:поставь )?на паузу|продолжи(?: музыку)?|(?:выключи|останови) музыку|стоп музыка"),
                        ("next", r"следующ(?:ий|ая) (?:трек|песн[яюи])|переключи (?:трек|песню)|дальше трек"),
                        ("previous", r"предыдущ(?:ий|ая|ую) (?:трек|песн[яюи])")):
        if re.fullmatch(pattern, s):
            return {"do": do}
    said, s = s, jenna_extra.digits(s)
    number = re.search(r"\b(\d{1,3}) ?(?:%|процент\w*)?$", s)
    for kind, word in (("volume", r"(?:громкост\w+|звук\w*)"), ("brightness", r"(?:яркост\w+|свет\w*)")):
        if number and re.fullmatch(rf"(?:(?:сделай|поставь|установи) )?{word}(?: экрана)?(?: (?:на|до))? {number.group()}", s):
            return {"do": kind, "value": min(int(number.group(1)), 100)}
        if number:                            # «прибавь на двадцать», «убавь до тридцати»
            change = re.fullmatch(rf"(прибавь|добавь|увеличь|подними|убавь|уменьши|опусти) {word}(?: экрана)? "
                                  rf"(на|до) {number.group()}", s)
            if change:
                amount = min(int(number.group(1)), 100)
                if change.group(2) == "до":
                    return {"do": kind, "value": amount}
                down = change.group(1) in ("убавь", "уменьши", "опусти")
                return {"do": kind, "step": -amount if down else amount}
        more = re.fullmatch(rf"(?:прибавь|добавь|увеличь|подними) {word}(?: экрана)?|{word} (?:по)?(?:больше|выше)", s)
        less = re.fullmatch(rf"(?:убавь|уменьши|опусти) {word}(?: экрана)?|{word} (?:по)?(?:меньше|ниже)", s)
        if more or less:
            return {"do": kind, "step": 10 if more else -10}
    if re.fullmatch(r"(?:сделай )?(?:по)?громче", s):
        return {"do": "volume", "step": 10}
    if re.fullmatch(r"(?:сделай )?(?:по)?тише", s):
        return {"do": "volume", "step": -10}
    s = said
    m = re.fullmatch(r"(?:сделай )?(?:экран )?(?:по)?(ярче|темнее)", s)
    if m:
        return {"do": "brightness", "step": 10 if m.group(1) == "ярче" else -10}
    m = re.fullmatch(r"(?:включи|запусти|поставь|вруби) (.+)", s)
    if m:
        module = pick_module(m.group(1), modules)
        if module:
            return {"do": "module", "module": module}
        if m.group(1) in ("музыку", "музон", "кино", "фильм", "сериал"):
            return {"do": "no_module"}
    return None


def pick_module(wanted, modules):
    kind = "music" if wanted in ("музыку", "музон") else "video" if wanted in ("кино", "фильм", "сериал") else None
    if kind:
        return next((m for m in modules if m.get("kind") == kind), None)
    scored = [(max(jenna_fast.score(wanted, name) for name in [m["name"]] + m.get("say", [])), i, m)
              for i, m in enumerate(modules)]
    best = max(scored, default=None, key=lambda item: item[0])
    return best[2] if best and best[0] >= 0.8 else None


SERVICES = (("music.yandex", "Яндекс Музыка", "music"), ("spotify", "Спотифай", "music"),
            ("music.youtube", "Ютуб Музыка", "music"), ("soundcloud", "Саундклауд", "music"),
            ("kinopoisk", "Кинопоиск", "video"), ("netflix", "Нетфликс", "video"), ("youtube", "Ютуб", "video"))


def guess_service(link):
    return next(((name, kind) for part, name, kind in SERVICES if part in link.lower()), ("Моя музыка", "music"))


def valid_link(link):
    """Сайт, ссылка Spotify или своя папка либо песня. Программы модулем добавить нельзя."""
    if re.match(r"(?i)(https?://|spotify:)\S+$", link):
        return True
    path = Path(link)
    return path.is_dir() or (path.is_file() and path.suffix.lower() in {".mp3", ".flac", ".wav", ".m4a", ".m3u", ".m3u8", ".mp4", ".mkv"})


# ---------- Windows ----------
def press(key, times=1):
    if sys.platform != "win32":
        raise OSError("это работает только в Windows")
    import ctypes
    for _ in range(times):
        ctypes.windll.user32.keybd_event(key, 0, 1, 0)
        ctypes.windll.user32.keybd_event(key, 0, 3, 0)


def volume(value=None, step=0):
    """Клавиши громкости: одно нажатие это 2%."""
    if value is None:
        press(0xAF if step > 0 else 0xAE, abs(step) // 2)
    else:
        press(0xAE, 50)
        press(0xAF, value // 2)


def media(action):
    press({"mute": 0xAD, "playpause": 0xB3, "next": 0xB0, "previous": 0xB1}[action])


def brightness(value=None, step=0):
    """Яркость встроенного экрана. Внешние мониторы обычно так не управляются."""
    target = str(int(value)) if value is not None else f"[math]::Max(0,[math]::Min(100,$now+({int(step)})))"
    script = ("$ErrorActionPreference='Stop';"
              "$now=(Get-CimInstance -Namespace root/WMI -ClassName WmiMonitorBrightness|Select -First 1).CurrentBrightness;"
              f"$new={target};"
              "Get-CimInstance -Namespace root/WMI -ClassName WmiMonitorBrightnessMethods|"
              "Invoke-CimMethod -MethodName WmiSetBrightness -Arguments @{Timeout=1;Brightness=[byte]$new}|Out-Null;$new")
    done = subprocess.run(["powershell", "-NoProfile", "-Command", script], capture_output=True,
                          text=True, timeout=20, creationflags=NO_WINDOW)
    if done.returncode:
        raise OSError("этот экран не даёт менять яркость из программы")
    return done.stdout.strip()


def power(action):
    if sys.platform != "win32":
        raise OSError("это работает только в Windows")
    flags = ["/a"] if action == "abort" else ["/r" if action == "reboot" else "/s", "/t", str(SHUTDOWN_DELAY)]
    if subprocess.run(["shutdown", *flags], creationflags=NO_WINDOW).returncode:
        raise OSError("отменять нечего" if action == "abort" else "Windows отклонила команду")


# ---------- Чтение файлов ----------
def read_text(path, limit=6000):
    suffix = path.suffix.lower()
    if suffix not in READABLE:
        raise ValueError(f"не умею читать {suffix or 'такие файлы'}")
    if path.stat().st_size > 10_000_000:
        raise ValueError("файл слишком большой")
    if suffix == ".docx":
        with zipfile.ZipFile(path) as archive:
            xml = archive.read("word/document.xml").decode("utf-8")
        text = re.sub(r"<[^>]+>", "", xml.replace("</w:p>", "\n"))
        text = html.unescape(text)
    elif suffix == ".pdf":
        try:
            from pypdf import PdfReader
        except ImportError:
            raise ValueError("для PDF нужна библиотека: py -m pip install pypdf")
        text = "\n".join(page.extract_text() or "" for page in PdfReader(path).pages[:20])
    else:
        raw = path.read_bytes()
        for encoding in ("utf-8-sig", "cp1251"):     # старые русские файлы бывают в cp1251
            try:
                text = raw.decode(encoding)
                break
            except UnicodeDecodeError:
                text = raw.decode("utf-8", errors="replace")
    text = text.strip()
    return text[:limit] + ("\n…(дальше обрезано)" if len(text) > limit else "")
