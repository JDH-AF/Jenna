"""Озвучка: Silero CIS Base (MIT), Vosk-TTS и системный голос Windows."""

import array
import math
from html import escape as xml_escape
import os
import queue
import re
import subprocess
import sys
import tempfile
import threading
import time
import wave
from pathlib import Path

from jenna_config import NO_WINDOW, ROOT, timing_log, voice_log
from jenna_download import download


# системный голос Windows: работает без интернета
SAPI_SCRIPT = (
    "[Console]::InputEncoding=[Text.Encoding]::UTF8;"
    "Add-Type -AssemblyName System.Speech;"
    "$s=New-Object System.Speech.Synthesis.SpeechSynthesizer;"
    "try{$s.SelectVoiceByHints('Female','Adult',0,[Globalization.CultureInfo]'ru-RU')}catch{};"
    "$s.Rate=$env:JENNA_SAPI_RATE;$s.Volume=$env:JENNA_SAPI_VOLUME;"
    "$t=[Console]::In.ReadToEnd();[Console]::Out.WriteLine('go');[Console]::Out.Flush();$s.Speak($t)")


def speech_text(text):
    """Готовит читаемый вслух текст, сохраняя смысловые границы фраз."""
    text = re.sub(r"```.*?```", " ", str(text), flags=re.S)
    text = re.sub(r"https?://\S+", " ", text)
    text = re.sub(r"(?<!\*)\*[^*\n]+\*(?!\*)", " ", text)
    # Маркеры списков и Markdown-заголовков не должны произноситься.
    text = re.sub(r"(?m)^\s*(?:[-*•]|\d+[.)])\s+", "", text)
    text = re.sub(r"(?m)^\s*#{1,6}\s*", "", text)
    text = re.sub(r"[*_#`~|<>]", " ", text)
    text = re.sub(r"[\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0F]", "", text)
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    # Перенос строки разделяет произносимые пункты; после двоеточия
    # оставляем обычную паузу, не создавая нелепую комбинацию ": .".
    text = re.sub(r"([:;])[ \t]*\n[ \t]*", r"\1 ", text)
    text = re.sub(r"[ \t]*\n[ \t]*\n[ \t]*", ". ", text)
    text = re.sub(r"[ \t]*\n[ \t]*", ". ", text)
    text = re.sub(r"\.{3,}", "…", text)
    # Не дублируем точку, если исходная строка уже заканчивалась знаком.
    text = re.sub(r"([.!?…])\s*\.\s*", r"\1 ", text)
    text = re.sub(r"([:;])\s*\.\s*", r"\1 ", text)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\s+([,.;:!?…])", r"\1", text)
    return text.strip()[:1500]


def _with_ssml_pauses(text):
    """Экранирует текст и добавляет короткие паузы после знаков препинания."""
    text = str(text).replace("&", " и ").replace("<", " ").replace(">", " ")
    markers = re.compile(r"([,;:]|[.!?…]+|[—–])(?=\s|$)")
    chunks, cursor = [], 0
    for match in markers.finditer(text):
        chunks.append(xml_escape(text[cursor:match.start()], quote=False))
        punctuation = match.group(1)
        chunks.append(xml_escape(punctuation, quote=False))
        if punctuation == ",":
            pause = 140
        elif punctuation in (";", ":"):
            pause = 230
        elif punctuation in ("—", "–"):
            pause = 170
        elif "…" in punctuation:
            pause = 520
        elif "?" in punctuation:
            pause = 430
        elif "!" in punctuation:
            pause = 380
        else:
            pause = 340
        chunks.append(f'<break time="{pause}ms"/>')
        cursor = match.end()
    chunks.append(xml_escape(text[cursor:], quote=False))
    return "".join(chunks)


# ---------- Голоса Silero: работают на компьютере, без интернета ----------
SILERO_DIR = ROOT / "silero"
SILERO_URL = "https://models.silero.ai/models/tts/ru/{}.pt"
SILERO_INSTALL = "py -m pip install torch silero-stress"

# Обе модели CIS Base опубликованы под MIT. Остальные семейства Silero
# (в частности v5_5_ru с голосом baya) для коммерческого продукта не подходят.
COMMERCIAL_MODELS = frozenset({"v5_cis_base", "v5_cis_base_nostress"})
COMMERCIAL_MODEL = "v5_cis_base_nostress"
DEFAULT_VOICE = f"silero:{COMMERCIAL_MODEL}:ru_zhazira"

# Русские speaker ID из официального каталога CIS Base (у всех префикс ru_).
RU_SPEAKERS = (
    ("ru_gamat", "Гамат"), ("ru_zara", "Зара"),
    ("ru_aigul", "Айгуль"), ("ru_alfia", "Альфия"),
    ("ru_alfia2", "Альфия 2"), ("ru_miyau", "Мияу"),
    ("ru_ramilia", "Рамиля"), ("ru_anatoliy", "Анатолий"),
    ("ru_dmitriy", "Дмитрий"), ("ru_larisa", "Лариса"),
    ("ru_vika", "Вика"), ("ru_eduard", "Эдуард"),
    ("ru_zhadyra", "Жадыра"), ("ru_zhazira", "Жазира"),
    ("ru_kejilgan", "Кейжилган"), ("ru_kermen", "Кермен"),
    ("ru_nurgul", "Нургуль"), ("ru_oksana", "Оксана"),
    ("ru_onaoy", "Онаой"), ("ru_safarhuja", "Сафархуджа"),
    ("ru_albina", "Альбина"), ("ru_marat", "Марат"),
    ("ru_bogdan", "Богдан"), ("ru_saida", "Саида"),
    ("ru_igor", "Игорь"), ("ru_roman", "Роман"),
    ("ru_karina", "Карина"), ("ru_ekaterina", "Екатерина"),
    ("ru_alexandr", "Александр"), ("ru_sibday", "Сибдай"),
    ("ru_zinaida", "Зинаида"),
)

SILERO_PITCH = {0: "x-low", 1: "low", 2: "medium", 3: "high", 4: "x-high",
                8: "high", 20: "x-high"}  # 8 и 20 — старые значения из config.json
SILERO_RATE = {0: "x-slow", 1: "slow", 2: "medium", 3: "fast", 4: "x-fast"}


UNITS = ("", "один", "два", "три", "четыре", "пять", "шесть", "семь", "восемь", "девять", "десять",
         "одиннадцать", "двенадцать", "тринадцать", "четырнадцать", "пятнадцать", "шестнадцать",
         "семнадцать", "восемнадцать", "девятнадцать")


TENS = ("", "", "двадцать", "тридцать", "сорок", "пятьдесят", "шестьдесят", "семьдесят", "восемьдесят", "девяносто")


HUNDREDS = ("", "сто", "двести", "триста", "четыреста", "пятьсот", "шестьсот", "семьсот", "восемьсот", "девятьсот")


def number_words(number):
    """Целое число словами: Silero сам цифры не читает."""
    if number == 0:
        return "ноль"
    if number >= 10 ** 9:
        return " ".join(number_words(int(d)) for d in str(number)[:20])
    words = []
    for size, forms in ((10 ** 6, ("миллион", "миллиона", "миллионов")),
                        (1000, ("тысяча", "тысячи", "тысяч")), (1, None)):
        part, number = divmod(number, size)
        if not part:
            continue
        hundreds, rest = divmod(part, 100)
        piece = [HUNDREDS[hundreds]]
        piece += [UNITS[rest]] if rest < 20 else [TENS[rest // 10], UNITS[rest % 10]]
        if forms:
            last, two = part % 10, part % 100
            form = forms[0] if last == 1 and two != 11 else forms[1] if 2 <= last <= 4 and not 12 <= two <= 14 else forms[2]
            if size == 1000:
                piece = [{"один": "одна", "два": "две"}.get(w, w) for w in piece]
            piece.append(form)
        words += [w for w in piece if w]
    return " ".join(words)


LATIN = (("shch", "щ"), ("sh", "ш"), ("ch", "ч"), ("th", "т"), ("ph", "ф"), ("oo", "у"), ("ee", "и"),
         ("zh", "ж"), ("ya", "я"), ("yu", "ю"), ("a", "а"), ("b", "б"), ("c", "к"), ("d", "д"), ("e", "е"),
         ("f", "ф"), ("g", "г"), ("h", "х"), ("i", "и"), ("j", "дж"), ("k", "к"), ("l", "л"), ("m", "м"),
         ("n", "н"), ("o", "о"), ("p", "п"), ("q", "к"), ("r", "р"), ("s", "с"), ("t", "т"), ("u", "у"),
         ("v", "в"), ("w", "в"), ("x", "кс"), ("y", "и"), ("z", "з"))


def russify(text):
    """Цифры и латиницу переписывает по-русски, иначе модель их пропускает."""
    text = re.sub(r"(?<=\d)[.,](?=\d)", " точка ", text)
    text = re.sub(r"\d+", lambda m: " " + number_words(int(m.group())) + " ", text)

    def translit(match):
        word = match.group().lower()
        for latin, cyrillic in LATIN:
            word = word.replace(latin, cyrillic)
        return word
    text = re.sub(r"[A-Za-z]+", translit, text).replace("%", " процентов")
    return re.sub(r"\s+", " ", text).strip()


def split_speech(text, limit=400):
    """Делит речь по предложениям; длинную фразу режет у паузы или с коротким разделителем."""
    parts, current = [], ""
    for sentence in re.split(r"(?<=[.!?…])\s+", text):
        while len(sentence) > limit:
            window = sentence[:limit + 1]
            clauses = list(re.finditer(r"[,;:—–](?=\s)", window))
            if clauses and clauses[-1].start() >= int(limit * 0.55):
                cut = clauses[-1].end()
            else:
                cut = sentence.rfind(" ", 0, limit)
                cut = cut if cut > 0 else limit
            fragment = sentence[:cut].strip()
            if fragment and fragment[-1] not in ",;:—–.!?…":
                fragment += ","
            if current:
                fragment = (current + " " + fragment).strip()
                current = ""
            parts.append(fragment)
            sentence = sentence[cut:].strip()
        if current and len(current) + len(sentence) >= limit:
            parts.append(current)
            current = ""
        current = (current + " " + sentence).strip()
    if current:
        parts.append(current)
    return [p for p in parts if re.search("[а-яёА-ЯЁ]", p)]


class Silero:
    def __init__(self):
        self.models = {}
        self.accentor = None
        self.lock = threading.Lock()

    def ready(self, name):
        return name in self.models and (not name.startswith("v5_cis") or self.accentor is not None)

    def prepare(self, name):
        """Скачивает и загружает только модели Silero с коммерческой лицензией MIT."""
        if name not in COMMERCIAL_MODELS:
            raise ValueError(f"Модель Silero {name!r} не разрешена в коммерческой сборке.")
        with self.lock:
            import torch
            torch.set_num_threads(4)
            if name.startswith("v5_cis") and self.accentor is None:
                from silero_stress import load_accentor
                self.accentor = load_accentor()
            if name not in self.models:
                path = SILERO_DIR / f"{name}.pt"
                if not path.exists():
                    SILERO_DIR.mkdir(parents=True, exist_ok=True)
                    download(SILERO_URL.format(name), path, threading.Event(), lambda _: None, magic=None)
                model = torch.package.PackageImporter(str(path)).load_pickle("tts_models", "model")
                model.to(torch.device("cpu"))
                self.models[name] = model

    def synthesize(self, name, speaker, pitch, text, path, rate=3, volume=100):
        import torch
        # CIS Base не расставляет русские ударения самостоятельно: добавляем их
        # через Silero Stress до построения SSML, сохраняя контекст предложения.
        if name.startswith("v5_cis") and self.accentor is not None:
            try:
                text = self.accentor(text)
            except Exception as exc:
                voice_log(f"автоматическая расстановка ударений не сработала: {exc!r}")
        options = {"speaker": speaker, "sample_rate": 48000}
        pitch_level = SILERO_PITCH.get(int(pitch), "medium")
        rate_level = SILERO_RATE.get(int(rate), "medium")
        marked_text = _with_ssml_pauses(text)
        options["ssml_text"] = (
            f'<speak><prosody pitch="{pitch_level}" rate="{rate_level}">'
            f'{marked_text}</prosody></speak>'
        )
        with self.lock:
            audio = self.models[name].apply_tts(**options)
        gain = max(0, min(100, int(volume))) / 100.0
        samples = (audio.mul(gain).clamp(-1, 1) * 32767).to(torch.int16)
        with wave.open(str(path), "wb") as out:
            out.setnchannels(1)
            out.setsampwidth(2)
            out.setframerate(48000)
            out.writeframes(array.array("h", samples.tolist()).tobytes())     # без numpy


LIP_STEP = 0.04                        # шаг огибающей громкости, секунды


def loudness(path):
    """Громкость WAV по кусочкам, 0..1. None, если файл не разобрать."""
    try:
        with wave.open(str(path), "rb") as sound:
            if sound.getsampwidth() != 2:
                return None
            size = max(1, int(sound.getframerate() * LIP_STEP))
            values = []
            while True:
                frames = sound.readframes(size)
                if not frames:
                    break
                samples = array.array("h", frames[: len(frames) // 2 * 2])
                values.append(math.sqrt(sum(x * x for x in samples[::4]) / max(1, len(samples[::4]))))
    except (OSError, EOFError, wave.Error):
        return None
    if not values or max(values) <= 0:
        return None
    top = sorted(values)[int(len(values) * 0.9)] or max(values)
    return [0.0 if v < top * 0.12 else min(1.0, 0.15 + 0.85 * v / top) for v in values]


def scale_wave_volume(path, volume):
    """Уменьшает громкость WAV в процентах, не меняя высоту и скорость."""
    volume = max(0, min(100, int(volume)))
    if volume >= 100:
        return
    try:
        with wave.open(str(path), "rb") as source:
            params = source.getparams()
            raw = source.readframes(source.getnframes())
        if params.sampwidth != 2:
            return
        samples = array.array("h")
        samples.frombytes(raw)
        gain = volume / 100.0
        for index, sample in enumerate(samples):
            samples[index] = int(sample * gain)
        with wave.open(str(path), "wb") as target:
            target.setparams(params)
            target.writeframes(samples.tobytes())
    except (OSError, EOFError, wave.Error):
        voice_log("не удалось применить громкость к WAV")


class VoskVoice:
    """Голос Vosk-TTS: модель должна быть уже скачана (py voices.py)."""
    MODEL = "vosk-model-tts-ru-0.9-multi"

    def __init__(self):
        self.synth, self.loading = None, False

    def folder(self):
        for base in (".cache/vosk", "AppData/Local/vosk"):
            path = Path.home() / base / self.MODEL
            if (path / "model.onnx").exists():
                return path
        return None

    def load(self, then=lambda: None):
        """Грузит модель в фоне: пока не загрузилась, говорит прежний голос."""
        if self.synth is not None or self.loading:
            return
        self.loading = True

        def work():
            try:
                from vosk_tts import Model, Synth
                self.synth = Synth(Model(model_path=self.folder()))
                then()
            except Exception as exc:
                voice_log(f"голос Vosk не загрузился: {exc}")
            self.loading = False
        threading.Thread(target=work, daemon=True).start()

    def ready(self, name):
        return self.synth is not None

    def synthesize(self, name, speaker, pitch, text, path, rate=3, volume=100):
        self.synth.synth(text, str(path), speaker_id=int(speaker))
        scale_wave_volume(path, volume)


class Speaker:
    def __init__(self, voice, pitch=4, rate=3, volume=100):
        self.voice = voice
        self.pitch = int(pitch)
        self.rate = max(0, min(4, int(rate)))
        self.volume = max(0, min(100, int(volume)))
        self.generation = 0
        self.process = None
        self.silero = Silero()
        self.warmed = set()                 # голоса, которые уже прогреты
        self.vosk = VoskVoice()
        self.muted = False                  # режим «только чат»
        self.sound = None                   # что звучит сейчас: (начало, громкости) или (начало, None)

    def warm(self):
        """Пробный синтез без звука: первый настоящий ответ не тратит на это время."""
        if not self.voice.startswith(("silero:", "vosk:")) or self.voice in self.warmed:
            return
        _, name, speaker = self.voice.split(":")
        engine = self.engine(self.voice)
        if not engine.ready(name):
            return
        path = Path(tempfile.gettempdir()) / f"jenna_warm_{os.getpid()}.wav"
        try:
            started = time.monotonic()
            engine.synthesize(name, speaker, self.pitch, "проверка голоса.", path,
                              self.rate, self.volume)
            self.warmed.add(self.voice)
            timing_log(f"прогрев голоса: {time.monotonic() - started:.1f} с")
        except Exception as exc:
            voice_log(f"прогрев голоса не получился: {exc!r}")
        finally:
            path.unlink(missing_ok=True)

    def level(self, now=None):
        """Насколько открыт рот: 0..1 по громкости; None — звук есть, но громкость неизвестна."""
        sound = self.sound
        if sound is None:
            return 0.0
        start, loud = sound
        if loud is None:
            return None
        index = int(((time.monotonic() if now is None else now) - start) / LIP_STEP)
        return loud[index] if 0 <= index < len(loud) else 0.0

    def stop(self):
        self.generation += 1
        self.sound = None
        if self.process is not None and self.process.poll() is None:
            self.process.kill()

    def speak(self, text, on_start, on_end):
        self.stop()
        if self.muted:
            on_start()
            on_end()
            return
        number = self.generation

        def work():
            started = []
            def begin():
                if not started:
                    started.append(True)
                    on_start()
            nonlocal text
            try:
                voice = self.voice
                if not isinstance(text, str) and not (voice.startswith(("silero:", "vosk:")) and sys.platform == "win32"
                                                      and self.engine(voice).ready(voice.split(":")[1])):
                    pieces = []                 # запасным голосам нужен весь текст сразу
                    while number == self.generation:
                        try:
                            piece = text.get(timeout=0.2)
                        except queue.Empty:
                            continue
                        if piece is None:
                            break
                        pieces.append(piece)
                    text = " ".join(pieces)
                if voice.startswith(("silero:", "vosk:")):
                    if self.local(voice, text, number, begin):
                        return
                self.system_voice(text, number, begin)
            except Exception as exc:
                voice_log(f"озвучка не получилась: {exc!r}")
            finally:
                begin()              # даже если звука нет, текст должен напечататься
                on_end()
        threading.Thread(target=work, daemon=True).start()

    def engine(self, voice):
        return self.vosk if voice.startswith("vosk:") else self.silero

    def local(self, voice, text, number, begin):
        """Голос Silero или Vosk. False, если он ещё не скачан или не загрузился."""
        _, name, speaker = voice.split(":")
        engine = self.engine(voice)
        if sys.platform != "win32" or not engine.ready(name):
            return False
        def parts():
            if isinstance(text, str):
                ready_parts = split_speech(russify(text))
                if ready_parts:                 # первое предложение отдельно: раньше зазвучит
                    head = re.split(r"(?<=[.!?…])\s+", ready_parts[0], maxsplit=1)
                    if len(head) == 2 and len(head[0]) >= 8:
                        ready_parts[0:1] = head
                yield from ready_parts
                return
            while number == self.generation:    # предложения приходят, пока модель пишет
                try:
                    piece = text.get(timeout=0.2)
                except queue.Empty:
                    continue
                if piece is None:
                    return
                yield from split_speech(russify(piece))

        ready = queue.Queue()
        room = threading.Semaphore(2)

        def produce():
            try:
                for index, part in enumerate(parts()):
                    while not room.acquire(timeout=0.2):
                        if number != self.generation:
                            return
                    if number != self.generation:
                        return
                    path = Path(tempfile.gettempdir()) / f"jenna_voice_{os.getpid()}_{number}_{index}.wav"
                    engine.synthesize(name, speaker, self.pitch, part, path,
                                      self.rate, self.volume)
                    ready.put(path)
            except Exception as exc:
                voice_log(f"голос не синтезировал: {exc!r}")
            finally:
                ready.put(None)
        threading.Thread(target=produce, daemon=True).start()

        spoken = False
        while True:
            path = ready.get()
            if path is None:
                break
            try:
                if number == self.generation and self.play(path, "waveaudio", number, begin):
                    spoken = True
            finally:
                room.release()
                try:
                    path.unlink()
                except OSError:
                    pass
        return spoken or number != self.generation or not isinstance(text, str)

    def play(self, path, kind, number, begin):
        import ctypes
        mci = ctypes.windll.winmm.mciSendStringW
        alias = f"jenna{number}"
        if mci(f'open "{path}" type {kind} alias {alias}', None, 0, None) != 0:
            return False
        loud = loudness(path) if kind == "waveaudio" else None
        mci(f"play {alias}", None, 0, None)
        self.sound = (time.monotonic(), loud)
        begin()
        status = ctypes.create_unicode_buffer(64)
        while number == self.generation:
            time.sleep(0.1)
            mci(f"status {alias} mode", status, 64, None)
            if status.value != "playing":
                break
        if number == self.generation:
            self.sound = None                # пауза между предложениями: рот закрыт
        mci(f"close {alias}", None, 0, None)
        return True

    def system_voice(self, text, number, begin):
        if sys.platform != "win32" or number != self.generation:
            return
        env = os.environ.copy()
        env["JENNA_SAPI_RATE"] = str((self.rate - 2) * 4)
        env["JENNA_SAPI_VOLUME"] = str(self.volume)
        self.process = subprocess.Popen(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", SAPI_SCRIPT],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            creationflags=NO_WINDOW, env=env)
        self.process.stdin.write(text.encode("utf-8"))
        self.process.stdin.close()
        self.process.stdout.readline()
        self.sound = (time.monotonic(), None)
        begin()
        self.process.wait()
        if number == self.generation:
            self.sound = None
