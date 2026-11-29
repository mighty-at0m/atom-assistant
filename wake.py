import json
import os
import threading
import time
import types
import urllib.request
import zipfile

import sounddevice as sd
import numpy as np
from openwakeword.model import Model
from openwakeword.utils import download_models

RATE = 16000
CHUNK = 1280      # 80 ms of audio per check
# Measured "Hey Jarvis" scores were 0.36 to 0.79 with background noise under 0.03.
# Override with ATOM_WAKE_THRESHOLD (lower = easier to trigger, more false wakes).
THRESHOLD = float(os.getenv("ATOM_WAKE_THRESHOLD", "0.35"))

# Stricter wake checks, added after live use showed ATOM waking on random noises:
# - Vosk wakes only on a FINAL result whose whole text is exactly a wake phrase,
#   said confidently, at speech volume, over a long-enough stretch of audio.
# - openWakeWord must score above THRESHOLD for CONFIRM_FRAMES frames in a row,
#   so one 80 ms noise spike no longer counts as a wake word.
# - After any wake, COOLDOWN seconds pass before another wake can fire.
MIN_RMS = float(os.getenv("ATOM_WAKE_MIN_RMS", "450"))  # speech-volume gate; same floor stt.py uses for speech
MIN_CONF = float(os.getenv("ATOM_WAKE_MIN_CONF", "0.5"))  # lowest average Vosk word confidence accepted
MIN_SEGMENT_SECONDS = float(os.getenv("ATOM_WAKE_MIN_SEGMENT", "0.4"))  # shorter bursts are knocks/clicks, not "hey atom"
CONFIRM_FRAMES = int(os.getenv("ATOM_WAKE_CONFIRM_FRAMES", "3"))  # 3 x 80 ms of sustained score
COOLDOWN = float(os.getenv("ATOM_WAKE_COOLDOWN", "2.0"))  # seconds after a wake before the next can fire


PAUSE = threading.Event()  # set while ATOM is in a conversation, so two listeners never share the model


HERE = os.path.dirname(os.path.abspath(__file__))
# "Hey Atom" is heard by a small offline speech model (Vosk) that only listens for these phrases,
# so it works with any accent. "Hey Jarvis" keeps working as a backup.
# ATOM_WAKE_ENGINE: both (default), vosk, or oww (old openWakeWord only).
ENGINE = os.getenv("ATOM_WAKE_ENGINE", "both").lower()
PHRASES = [p.strip() for p in os.getenv("ATOM_WAKE_PHRASES", "hey atom,hi atom,hey adam").split(",") if p.strip()]
VOSK_NAME = "vosk-model-small-en-us-0.15"
VOSK_URL = "https://alphacephei.com/vosk/models/" + VOSK_NAME + ".zip"


def _oww_model():
    download_models(model_names=["hey_jarvis"])  # first run downloads a few small files
    custom = os.path.join(HERE, "models", "hey_atom.onnx")
    if ENGINE == "oww" and os.path.exists(custom):  # old trained model, only in oww mode
        return Model(wakeword_models=[custom], inference_framework="onnx")
    return Model(wakeword_models=["hey_jarvis"], inference_framework="onnx")


def _vosk_recognizer():
    from vosk import KaldiRecognizer, Model as VoskModel, SetLogLevel
    SetLogLevel(-1)
    folder = os.path.join(HERE, "models", VOSK_NAME)
    if not os.path.isdir(folder):
        print("Downloading the Hey Atom speech model (about 40 MB, one time)...")
        os.makedirs(os.path.join(HERE, "models"), exist_ok=True)
        zip_path = folder + ".zip"
        urllib.request.urlretrieve(VOSK_URL, zip_path)
        with zipfile.ZipFile(zip_path) as z:
            z.extractall(os.path.join(HERE, "models"))
        os.remove(zip_path)
    grammar = json.dumps(PHRASES + ["[unk]"])
    rec = KaldiRecognizer(VoskModel(folder), RATE, grammar)
    rec.SetWords(True)  # per-word confidence, so forced decodes of noise can be rejected
    return rec


def _normalise(text):
    return " ".join(str(text).lower().split())


_PHRASE_SET = {_normalise(p) for p in PHRASES}


def match_wake_phrase(text):
    """True only when the recogniser's final text IS a wake phrase, word for word.

    The old check accepted a phrase appearing anywhere inside the text; with a
    grammar this small the decoder force-fits stray speech and noise onto the
    phrases, so anything looser than an exact match wakes ATOM by accident."""
    return _normalise(text) in _PHRASE_SET


def _word_confidence(result):
    """Average per-word confidence from a Vosk final result, or None if it carries none."""
    confs = [w["conf"] for w in result.get("result") or [] if isinstance(w.get("conf"), (int, float))]
    return sum(confs) / len(confs) if confs else None


def load_model():
    """Returns an object with predict(frame) -> {name: score} and reset(), whatever engine is used."""
    oww = _oww_model() if ENGINE in ("both", "oww") else None
    rec = None
    if ENGINE in ("both", "vosk"):
        try:
            rec = _vosk_recognizer()
        except Exception as error:  # vosk missing or download failed: fall back to Hey Jarvis
            print("Hey Atom (Vosk) unavailable, using Hey Jarvis only:", error)
            if oww is None:
                oww = _oww_model()

    # Audio seen since the recogniser last finished a segment: a real "hey atom"
    # is spoken at speech volume over most of a second; knocks and clicks are not.
    segment = {"frames": 0, "peak_rms": 0.0}

    def predict(frame):
        scores = {}
        frame = np.asarray(frame)
        rms = float(np.sqrt(np.mean(frame.astype(np.float32) ** 2))) if frame.size else 0.0
        if oww is not None:
            heard = oww.predict(frame)
            # Below the volume gate the frame is room noise, not speech: report
            # silence for it (the model still hears the frame, keeping it in sync).
            scores.update(heard if rms >= MIN_RMS else {name: 0.0 for name in heard})
        if rec is not None:
            hit = 0.0
            segment["frames"] += 1
            segment["peak_rms"] = max(segment["peak_rms"], rms)
            # Only FINAL results can wake ATOM; partial results are never read.
            if rec.AcceptWaveform(frame.tobytes()):
                result = json.loads(rec.Result())
                conf = _word_confidence(result)
                loud_enough = segment["peak_rms"] >= MIN_RMS
                long_enough = segment["frames"] * CHUNK / RATE >= MIN_SEGMENT_SECONDS
                if (match_wake_phrase(result.get("text", "")) and loud_enough and long_enough
                        and (conf is None or conf >= MIN_CONF)):
                    hit = 1.0
                segment["frames"] = 0
                segment["peak_rms"] = 0.0
            scores["hey_atom"] = hit
        return scores

    def reset():
        if oww is not None:
            oww.reset()
        if rec is not None:
            rec.Reset()
        segment["frames"] = 0
        segment["peak_rms"] = 0.0

    names = ([] if oww is None else list(oww.models.keys())) + ([] if rec is None else ["hey_atom (vosk)"])
    print("Using wake words:", ", ".join(names))
    return types.SimpleNamespace(predict=predict, reset=reset, models=dict.fromkeys(names))


_LAST_WAKE_AT = 0.0  # time.monotonic() of the last accepted wake, shared by both listeners


class _WakeGate:
    """Turns per-frame scores into a wake decision.

    A Vosk "hey_atom" hit is already a finished, checked phrase, so it fires at
    once. openWakeWord scores must stay above THRESHOLD for CONFIRM_FRAMES
    frames in a row: a real wake word sustains its score, a random noise spike
    does not. After any wake, COOLDOWN seconds pass before the next one can
    fire, so ATOM's own voice or the tail of a noise cannot re-trigger it."""

    def __init__(self):
        self.streaks = {}

    def reset_streaks(self):
        self.streaks.clear()

    def check(self, scores):
        global _LAST_WAKE_AT
        if time.monotonic() - _LAST_WAKE_AT < COOLDOWN:
            return 0.0
        best = 0.0
        for name, score in scores.items():
            score = float(score)
            if score <= THRESHOLD:
                self.streaks[name] = 0
            elif name == "hey_atom":
                best = max(best, score)
            else:
                self.streaks[name] = self.streaks.get(name, 0) + 1
                if self.streaks[name] >= CONFIRM_FRAMES:
                    best = max(best, score)
        if best > THRESHOLD:
            _LAST_WAKE_AT = time.monotonic()
            self.streaks.clear()
        return best


def wait_for_wake(model):
    """Blocks until Hey Atom or Hey Jarvis is heard, then returns the score."""
    gate = _WakeGate()
    while True:
        try:
            paused = False
            with sd.InputStream(samplerate=RATE, channels=1, dtype="int16", blocksize=CHUNK) as stream:
                while True:
                    frame, _ = stream.read(CHUNK)
                    if PAUSE.is_set():
                        paused = True
                        continue
                    if paused:  # drop half-heard audio from before the conversation
                        model.reset()
                        gate.reset_streaks()
                        paused = False
                    score = gate.check(model.predict(frame.flatten()))
                    if score > THRESHOLD:
                        model.reset()
                        return score
        except sd.PortAudioError as error:
            # Reopen the microphone after another audio stream releases it.
            # This prevents a one-off handoff failure from killing ATOM's wake loop.
            print("Wake microphone reset:", error)
            model.reset()
            gate.reset_streaks()
            time.sleep(0.25)


def wake_during(model, stop_event):
    """Listen for the wake word until stop_event is set. True if it was heard (used to interrupt speech)."""
    model.reset()
    gate = _WakeGate()
    try:
        with sd.InputStream(samplerate=RATE, channels=1, dtype="int16", blocksize=CHUNK) as stream:
            while not stop_event.is_set():
                frame, _ = stream.read(CHUNK)
                if gate.check(model.predict(frame.flatten())) > THRESHOLD:
                    model.reset()
                    return True
    except sd.PortAudioError:
        pass
    return False
