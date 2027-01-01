"""Озвучка: Silero, Vosk-TTS, голоса Windows и Microsoft."""

import array
import importlib.util
import math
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
import urllib.request

from jenna_config import NO_WINDOW, ROOT, timing_log, voice_log


# системный голос Windows: работает без интернета
SAPI_SCRIPT = (
    "[Console]::InputEncoding=[Text.Encoding]::UTF8;"
    "Add-Type -AssemblyName System.Speech;"
    "$s=New-Object System.Speech.Synthesis.SpeechSynthesizer;"
    "try{$s.SelectVoiceByHints('Female','Adult',0,[Globalization.CultureInfo]'ru-RU')}catch{};"
    "$t=[Console]::In.ReadToEnd();[Console]::Out.WriteLine('go');[Console]::Out.Flush();$s.Speak($t)")


def speech_text(text):
    """Убирает то, что не нужно читать вслух: код, ссылки, *действия*, смайлики."""
    text = re.sub(r"```.*?```", " ", text, flags=re.S)
    text = re.sub(r"https?://\S+", " ", text)
    text = re.sub(r"(?<!\*)\*[^*\n]+\*(?!\*)", " ", text)
    text = re.sub(r"[*_#`~|<>]", " ", text)
    text = re.sub("[\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0F]", "", text)
    return re.sub(r"\s+", " ", text).strip()[:1500]


# ---------- Голоса Silero: работают на компьютере, без интернета ----------
SILERO_DIR = ROOT / "silero"


SILERO_URL = "https://models.silero.ai/models/tts/ru/{}.pt"


SILERO_INSTALL = "py -m pip install torch silero-stress"


SILERO_PITCH = {8: "high", 20: "x-high"}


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


def split_speech(text, limit=300):
    """Делит ответ на куски по предложениям: так голос начинает говорить быстрее."""
    parts, current = [], ""
    for sentence in re.split(r"(?<=[.!?…])\s+", text):
        while len(sentence) > limit:
            cut = sentence.rfind(" ", 0, limit)
            cut = cut if cut > 0 else limit
            parts.append((current + " " + sentence[:cut]).strip())
            current, sentence = "", sentence[cut:].strip()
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
        """Скачивает модель один раз и загружает её. Ошибки летят наружу."""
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
                    part = path.with_suffix(".part")
                    with urllib.request.urlopen(SILERO_URL.format(name), timeout=60) as source, open(part, "wb") as target:
                        size = int(source.headers.get("Content-Length") or 0)
                        while True:
                            block = source.read(1 << 16)
                            if not block:
                                break
                            target.write(block)
                    if size and part.stat().st_size != size:
                        raise RuntimeError("Голос скачался не полностью, попробуй ещё раз.")
                    part.replace(path)
                model = torch.package.PackageImporter(str(path)).load_pickle("tts_models", "model")
                model.to(torch.device("cpu"))
                self.models[name] = model

    def synthesize(self, name, speaker, pitch, text, path):
        import torch
        if name.startswith("v5_cis"):
            text = self.accentor(text)
        options = {"speaker": speaker, "sample_rate": 48000}
        level = SILERO_PITCH.get(pitch)
        if level:
            safe = text.replace("&", " и ").replace("<", " ").replace(">", " ")
            options["ssml_text"] = f'<speak><prosody pitch="{level}">{safe}</prosody></speak>'
        else:
            options["text"] = text
        with self.lock:
            audio = self.models[name].apply_tts(**options)
        samples = (audio.clamp(-1, 1) * 32767).to(torch.int16)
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

    def synthesize(self, name, speaker, pitch, text, path):
        self.synth.synth(text, str(path), speaker_id=int(speaker))


class Speaker:
    def __init__(self, voice, pitch=8):
        self.voice = voice
        self.pitch = pitch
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
            engine.synthesize(name, speaker, self.pitch, "проверка голоса.", path)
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
                    voice = "ru-RU-SvetlanaNeural"      # пока голос не готов
                if not (importlib.util.find_spec("edge_tts") and self.neural(text, number, begin, voice)):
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
                    engine.synthesize(name, speaker, self.pitch, part, path)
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

    def neural(self, text, number, begin, voice):
        """Живой голос Microsoft (нужен интернет). False, если не получилось."""
        if sys.platform != "win32":
            return False
        path = Path(tempfile.gettempdir()) / f"jenna_voice_{os.getpid()}_{number}.mp3"
        try:
            self.process = subprocess.Popen(
                [sys.executable, "-m", "edge_tts", "--voice", voice, f"--pitch={self.pitch:+d}Hz",
                 "--text=" + text, "--write-media", str(path)],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=NO_WINDOW)
            try:
                code = self.process.wait(timeout=40)
            except subprocess.TimeoutExpired:
                self.process.kill()
                return False
            if code != 0 or number != self.generation:
                return number != self.generation
            return self.play(path, "mpegvideo", number, begin)
        finally:
            try:
                path.unlink()
            except OSError:
                pass

    def system_voice(self, text, number, begin):
        if sys.platform != "win32" or number != self.generation:
            return
        self.process = subprocess.Popen(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", SAPI_SCRIPT],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=NO_WINDOW)
        self.process.stdin.write(text.encode("utf-8"))
        self.process.stdin.close()
        self.process.stdout.readline()
        self.sound = (time.monotonic(), None)
        begin()
        self.process.wait()
        if number == self.generation:
            self.sound = None
