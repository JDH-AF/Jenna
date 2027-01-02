"""Голосовой ввод: имя, стоп-слова, Vosk и Whisper."""

import array
import json
import os
import queue
import re
import sys
import threading
import time
import urllib.request
import zipfile

from jenna_config import ROOT, voice_log


# ---------- Голос ----------
VOICE_DIR = ROOT / "voice_model"       # сюда автоматически загружается модель распознавания Vosk
VOSK_MODEL_URL = "https://alphacephei.com/vosk/models/vosk-model-small-ru-0.22.zip"
VOSK_MODEL_ARCHIVE = "vosk-model-small-ru-0.22.zip"


def ensure_vosk_model():
    """При первом запуске автоматически скачивает и распаковывает компактную модель Vosk."""
    VOICE_DIR.mkdir(parents=True, exist_ok=True)
    if any(p.is_dir() and (p / "final.mdl").is_file() for p in VOICE_DIR.rglob("am")):
        return

    archive = VOICE_DIR / VOSK_MODEL_ARCHIVE
    partial = archive.with_suffix(archive.suffix + ".part")
    request = urllib.request.Request(
        VOSK_MODEL_URL,
        headers={"User-Agent": "Jenna/1.0 (Vosk model setup)"},
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response, partial.open("wb") as out:
            while True:
                chunk = response.read(1024 * 1024)
                if not chunk:
                    break
                out.write(chunk)
        partial.replace(archive)
        root = VOICE_DIR.resolve()
        with zipfile.ZipFile(archive) as package:
            for member in package.infolist():
                destination = (VOICE_DIR / member.filename).resolve()
                if destination != root and root not in destination.parents:
                    raise RuntimeError("Архив Vosk содержит недопустимый путь.")
            package.extractall(VOICE_DIR)
        if not any(p.is_file() for p in VOICE_DIR.rglob("am")):
            raise RuntimeError("В архиве Vosk не найдена модель распознавания.")
    finally:
        partial.unlink(missing_ok=True)
        archive.unlink(missing_ok=True)


# Как распознаватель может услышать «Дженна»: джейн, джана, дженни и так далее.
# Если не отзывается, посмотри в voice.log, что она услышала, и допиши слово сюда.
WAKE_WORDS = re.compile(r"д?ж[еэаи]й?н{1,2}[аыуеоя]?|дж[еэаи]н{1,2}и|дженя|женя|жанна|женна|эн?на")


STOP_WORDS = {"стоп", "хватит", "замолчи", "тихо", "помолчи"}


WAKE_SECONDS = 7                       # столько ждёт команду после имени


FOLLOW_SECONDS = 3                     # после ответа слушает ещё столько, без имени


def wants_stop(text):
    """«Дженна, стоп»: нужно и имя, и слово остановки, чтобы не сработать на свой же голос."""
    words = text.lower().split()
    return any(w in STOP_WORDS for w in words) and any(WAKE_WORDS.fullmatch(w) for w in words)


BEFORE_NAME = {"а", "ну", "эй", "так", "привет", "слушай", "ой", "эм", "ок", "окей", "хей"}


def split_wake(text):
    """(позвали ли, что сказано кроме имени). Имя ищется в первых трёх словах или последним."""
    words = text.lower().split()
    for index, word in enumerate(words[:3]):
        if WAKE_WORDS.fullmatch(word.strip(".,!?")):
            after = words[index + 1:]
            before = [w.strip(".,!?") for w in words[:index]]
            if not after and any(w not in BEFORE_NAME for w in before):
                after = words[:index]                   # «сколько время, дженна»
            return True, " ".join(after)
    if words and WAKE_WORDS.fullmatch(words[-1].strip(".,!?")):
        return True, " ".join(words[:-1])               # «какие сегодня новости, дженна»
    return False, text


# ---------- Тихий микрофон ----------
TARGET_PEAK = 20000      # до какой громкости подтягивать речь (из 32767)
MAX_GAIN = 8.0           # сильнее не усиливаем, иначе вылезает шум
NOISE_PEAK = 250         # тише этого считаем тишиной и не подстраиваемся


def boost(chunk, level):
    """Усиливает тихий звук. level: недавняя громкость речи. Возвращает (звук, новый level)."""
    samples = array.array("h", chunk)
    peak = max(map(abs, samples), default=0)
    level = max(peak, level * 0.97)              # вверх сразу, вниз плавно
    if level < NOISE_PEAK:
        return chunk, level
    gain = min(MAX_GAIN, TARGET_PEAK / level)
    if gain <= 1.0:
        return chunk, level
    return array.array("h", (max(-32768, min(32767, int(x * gain))) for x in samples)).tobytes(), level


# ---------- Whisper: точно разбирает команду (Vosk только ловит имя и паузы) ----------
WHISPER_DIR = ROOT / "whisper_model"   # модель скачается сюда сама при первом запуске


# только слова, без готовых команд: на шуме Whisper любит повторять подсказку как услышанное
WHISPER_HINT = "Дженна, ютуб, гугл, браузер, Claude, ChatGPT."


def load_whisper(size):
    os.environ["HF_HUB_DISABLE_PROGRESS_BARS"] = "1"
    if sys.stderr is None:                      # у .pyw нет консоли, а библиотеки в неё пишут
        sys.stderr = open(os.devnull, "w")
    from faster_whisper import WhisperModel
    return WhisperModel(size, device="cpu", compute_type="int8", cpu_threads=max(2, min(4, (os.cpu_count() or 4) // 2)),
                        download_root=str(WHISPER_DIR))


def whisper_text(model, audio):
    """audio: байты с микрофона (16 кГц, 16 бит, моно)."""
    import numpy
    samples = numpy.frombuffer(bytes(audio), dtype=numpy.int16).astype(numpy.float32) / 32768.0
    segments, _ = model.transcribe(samples, language="ru", beam_size=3, initial_prompt=WHISPER_HINT,
                                   condition_on_previous_text=False, vad_filter=True)
    # куски, где речи скорее всего не было, пропускаем
    return " ".join(part.text.strip() for part in segments if part.no_speech_prob < 0.6).strip()


def best_text(rough, exact):
    """Берёт разбор Whisper, но не даёт потеряться имени, услышанному Vosk."""
    if not exact:
        return rough
    if split_wake(rough)[0] and not split_wake(exact)[0]:
        return rough if len(exact.split()) < 2 else "дженна " + exact
    return exact


class Listener:
    """Слушает микрофон и отдаёт распознанные фразы. Всё распознаётся на компьютере."""
    def __init__(self, is_busy, on_text, on_error, on_ready=lambda: None, on_partial=lambda text: None, on_stop=lambda: None, needs_exact=lambda text: False, size="small", on_thinking=lambda active: None):
        self.stopped = threading.Event()
        self.is_busy, self.on_text, self.on_error = is_busy, on_text, on_error
        self.on_ready, self.on_partial, self.on_stop = on_ready, on_partial, on_stop
        self.needs_exact, self.size, self.whisper = needs_exact, size, None
        self.on_thinking = on_thinking
        self.generation = 0                     # растёт, когда накопленные фразы устарели
        threading.Thread(target=self.run, daemon=True).start()

    def prepare_whisper(self):
        try:
            started = time.monotonic()
            model = load_whisper(self.size)
            try:                                # распознаём тишину, чтобы первая фраза не ждала
                import numpy
                segments, _ = model.transcribe(numpy.zeros(16000, numpy.float32), language="ru",
                                               beam_size=3, vad_filter=False)
                list(segments)
            except Exception as exc:
                voice_log(f"прогрев whisper не получился: {exc!r}")
            self.whisper = model
            voice_log(f"whisper готов за {time.monotonic() - started:.0f} с")
        except ImportError:
            voice_log("whisper не установлен: py -m pip install faster-whisper")
        except Exception as exc:
            voice_log(f"whisper не загрузился: {exc!r}")

    def cancel(self):
        """Забывает всё, что услышано раньше и ещё не разобрано."""
        self.generation += 1

    def refine(self, rough, audio):
        """Переслушивает фразу через Whisper, если она обращена к Дженне."""
        if self.whisper is None or not self.needs_exact(rough):
            return rough
        called, rest = split_wake(rough)
        if rest or not called:                  # есть команда, а не одно имя: пока разбираем, «думаю…»
            self.on_thinking(True)
        try:
            started = time.monotonic()
            exact = whisper_text(self.whisper, audio)
            voice_log(f"whisper за {time.monotonic() - started:.1f} с: {exact}")
        except Exception as exc:
            voice_log(f"whisper не справился: {exc!r}")
            return rough
        return best_text(rough, exact)

    def recognize(self, phrases):
        while not self.stopped.is_set():
            try:
                rough, audio, generation = phrases.get(timeout=0.3)
            except queue.Empty:
                continue
            if generation != self.generation:
                voice_log("пропускаю старую фразу: " + rough)
                continue
            try:
                text = self.refine(rough, audio)
                if len(text) >= 2 and generation == self.generation:
                    self.on_text(text)
            except Exception as exc:
                voice_log(f"не разобрала фразу: {exc!r}")
            finally:
                self.on_thinking(False)         # после on_text: очередь в потоке окна сохраняется

    def run(self):
        try:
            voice_log("запускаю микрофон", start=True)
            import sounddevice
            import vosk
            models = [p.parent for p in sorted(VOICE_DIR.rglob("am")) if p.is_dir() and (p / "final.mdl").is_file()]
            if not models:
                ensure_vosk_model()
                models = [p.parent for p in sorted(VOICE_DIR.rglob("am")) if p.is_dir() and (p / "final.mdl").is_file()]
            if not models:
                raise RuntimeError("Не удалось подготовить модель Vosk. Проверь подключение к интернету.")
            vosk.SetLogLevel(-1)
            recognizer = vosk.KaldiRecognizer(vosk.Model(str(models[0])), 16000)
            chunks = queue.Queue()
            threading.Thread(target=self.prepare_whisper, daemon=True).start()
            phrases = queue.Queue()
            threading.Thread(target=self.recognize, args=(phrases,), daemon=True).start()
            audio = bytearray()                 # звук текущей фразы
            with sounddevice.RawInputStream(samplerate=16000, blocksize=4000, dtype="int16", channels=1,
                                            callback=lambda data, *a: chunks.put(bytes(data))):
                try:
                    voice_log("слушаю, микрофон: " + sounddevice.query_devices(kind="input")["name"])
                except Exception:
                    voice_log("слушаю")
                self.on_ready()
                loudest, report = 0, time.monotonic() + 5
                was_busy = False
                level = 0.0
                while not self.stopped.is_set():
                    try:
                        chunk = chunks.get(timeout=0.3)
                    except queue.Empty:
                        continue
                    loudest = max(loudest, max(map(abs, array.array("h", chunk)), default=0))
                    if time.monotonic() >= report:
                        voice_log(f"громкость {loudest} из 32767" + (", занята ответом" if self.is_busy() else "")
                                  + (f", отстаю на {chunks.qsize() / 4:.0f} с" if chunks.qsize() > 4 else ""))
                        loudest, report = 0, time.monotonic() + 5
                    chunk, level = boost(chunk, level)
                    busy = self.is_busy()
                    if busy != was_busy:        # старый звук не переносим через ответ
                        recognizer.Reset()
                        was_busy = busy
                        audio.clear()
                    if busy:                    # пока занята, ловим только «Дженна, стоп»
                        done = recognizer.AcceptWaveform(chunk)
                        heard = json.loads(recognizer.Result() if done else recognizer.PartialResult())
                        if wants_stop(heard.get("text") or heard.get("partial", "")):
                            voice_log("остановили")
                            recognizer.Reset()
                            self.on_stop()
                        continue
                    audio += chunk
                    del audio[:-16000 * 2 * 20]          # не длиннее 20 секунд
                    if recognizer.AcceptWaveform(chunk):
                        text = json.loads(recognizer.Result()).get("text", "").strip()
                        if text:
                            voice_log("услышала: " + text)
                            phrases.put((text, bytes(audio), self.generation))
                        audio.clear()
                    else:
                        partial = json.loads(recognizer.PartialResult()).get("partial", "")
                        if partial:
                            self.on_partial(partial)
        except ImportError as exc:
            voice_log(f"ошибка импорта: {exc}")
            self.on_error(
                "Не найдены компоненты голосового ввода: " + str(exc) +
                "\n\nВ полной сборке Jenna эти компоненты должны быть уже включены."
            )
        except Exception as exc:
            voice_log(f"ошибка: {exc!r}")
            self.on_error(str(exc))
