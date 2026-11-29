"""Stub tests for the stricter wake-word checks in wake.py. No microphone, no models.
Run: python test_wake_strict.py   (from the repo folder)
Covers: exact phrase matching, Vosk word confidence, the volume/duration gates in
predict(), openWakeWord's sustained-score rule, and the post-wake cooldown."""

import json
import sys
import types

# wake.py imports the audio/wake libraries at module level; stub them out.
sd = types.ModuleType("sounddevice")
sd.PortAudioError = type("PortAudioError", (Exception,), {})
sd.InputStream = object
sys.modules.setdefault("sounddevice", sd)
oww = types.ModuleType("openwakeword")
oww_model_mod = types.ModuleType("openwakeword.model")
oww_model_mod.Model = object
oww_utils_mod = types.ModuleType("openwakeword.utils")
oww_utils_mod.download_models = lambda **kwargs: None
sys.modules.setdefault("openwakeword", oww)
sys.modules.setdefault("openwakeword.model", oww_model_mod)
sys.modules.setdefault("openwakeword.utils", oww_utils_mod)

import numpy as np

import wake
from wake import CHUNK, _WakeGate, _word_confidence, match_wake_phrase

passed = []


def check(name, condition):
    assert condition, f"FAILED: {name}"
    passed.append(name)
    print("ok -", name)


# ---- Exact phrase matching ---------------------------------------------------
check("exact phrase matches", match_wake_phrase("hey atom"))
check("case and spacing are normalised", match_wake_phrase("  Hey   Atom "))
check("configured fallback phrases match", match_wake_phrase("hi atom") and match_wake_phrase("hey adam"))
check("phrase inside longer text does not match", not match_wake_phrase("say hey atom please"))
check("doubled phrase does not match", not match_wake_phrase("hey atom hey atom"))
check("near-miss does not match", not match_wake_phrase("hey atoms"))
check("unknown token does not match", not match_wake_phrase("[unk]"))
check("empty text does not match", not match_wake_phrase(""))

# ---- Word confidence ----------------------------------------------------------
good = {"result": [{"word": "hey", "conf": 0.9}, {"word": "atom", "conf": 0.8}]}
check("confidence averages the words", abs(_word_confidence(good) - 0.85) < 1e-9)
check("confidence is None without word data", _word_confidence({"text": "hey atom"}) is None)

# ---- The gate: sustained scores, instant Vosk hits, cooldown ------------------
wake._LAST_WAKE_AT = 0.0
gate = _WakeGate()
check("one noise spike does not wake", gate.check({"hey_jarvis": 0.95}) == 0.0)
check("two frames are still not enough", gate.check({"hey_jarvis": 0.95}) == 0.0)
check("third sustained frame wakes", gate.check({"hey_jarvis": 0.95}) > wake.THRESHOLD)
check("cooldown blocks an instant re-wake", gate.check({"hey_atom": 1.0}) == 0.0)

wake._LAST_WAKE_AT = 0.0
gate = _WakeGate()
gate.check({"hey_jarvis": 0.95})
gate.check({"hey_jarvis": 0.1})  # a dip breaks the streak
gate.check({"hey_jarvis": 0.95})
check("a broken streak does not wake", gate.check({"hey_jarvis": 0.95}) == 0.0)
check("vosk hit wakes at once", gate.check({"hey_atom": 1.0}) == 1.0)


# ---- predict(): the Vosk checks working together -------------------------------
class FakeRec:
    """Finalises (AcceptWaveform -> True) on the `final_on`th frame fed to it."""

    def __init__(self, result, final_on=6):
        self.result = result
        self.final_on = final_on
        self.frames = 0

    def AcceptWaveform(self, data):
        self.frames += 1
        return self.frames >= self.final_on

    def Result(self):
        return json.dumps(self.result)

    def Reset(self):
        self.frames = 0


class FakeOww:
    models = {"hey_jarvis": None}

    def predict(self, frame):
        return {"hey_jarvis": 0.95}

    def reset(self):
        pass


LOUD = np.full(CHUNK, 3000, dtype=np.int16)   # RMS 3000: clear speech volume
QUIET = np.full(CHUNK, 100, dtype=np.int16)   # RMS 100: room noise


def run_predict(result, frame=LOUD, final_on=6, frames=6):
    wake._vosk_recognizer = lambda: FakeRec(result, final_on)
    wake._oww_model = lambda: FakeOww()
    model = wake.load_model()
    scores = {}
    for _ in range(frames):
        scores = model.predict(frame)
    return scores


confident = {"text": "hey atom",
             "result": [{"word": "hey", "conf": 0.95}, {"word": "atom", "conf": 0.9}]}
check("clear hey atom wakes", run_predict(confident)["hey_atom"] == 1.0)
check("forced decode of longer text does not wake",
      run_predict({**confident, "text": "hey atom hey atom"})["hey_atom"] == 0.0)
check("low-confidence decode does not wake",
      run_predict({"text": "hey atom",
                   "result": [{"word": "hey", "conf": 0.2}, {"word": "atom", "conf": 0.2}]})["hey_atom"] == 0.0)
check("quiet audio does not wake", run_predict(confident, frame=QUIET)["hey_atom"] == 0.0)
check("a short burst does not wake", run_predict(confident, final_on=2, frames=2)["hey_atom"] == 0.0)
check("jarvis score is zeroed on quiet frames", run_predict(confident, frame=QUIET)["hey_jarvis"] == 0.0)
check("jarvis score passes on loud frames", run_predict(confident)["hey_jarvis"] == 0.95)

print(f"\nAll {len(passed)} wake strictness checks passed.")
