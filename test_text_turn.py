"""Stub tests for typed prompts (engine.start_text / run_text_turn): a typed
exchange must behave like a spoken one - same add/think/say order, sleep words
drop a pending confirmation, busy ATOM refuses without eating the text, and a
failure can never leave ATOM stuck busy. No window, mic or network: the window
methods are recorders, _think/_say are fakes, and tools/offline are stubbed.
Run: .venv\\Scripts\\python.exe test_text_turn.py
"""

import sys
import threading
import types

# Stub the modules run_text_turn imports lazily, before engine loads.
tools_stub = types.ModuleType("tools")
tools_stub.cancelled = []
tools_stub.cancel_pending = lambda: tools_stub.cancelled.append(True)
tools_stub.MUSIC_STARTED = {"at": 0.0}
sys.modules["tools"] = tools_stub

offline_stub = types.ModuleType("offline")
offline_stub.handle = lambda text: f"offline did: {text}"
sys.modules["offline"] = offline_stub

# engine.py imports the mic/brain/voice modules at module level; stub them
# (sounddevice and friends only exist on the user's PC).
stt_stub = types.ModuleType("stt")
stt_stub.listen_for_barge_in = lambda *a, **k: None
stt_stub.record_until_silence = lambda *a, **k: None
stt_stub.to_wav_bytes = lambda audio: b""
stt_stub.transcribe = lambda wav: ""
sys.modules["stt"] = stt_stub

fastbrain_stub = types.ModuleType("fastbrain")
fastbrain_stub.ask = lambda text, should_stop=None: "stub answer"
sys.modules["fastbrain"] = fastbrain_stub

tts_stub = types.ModuleType("tts")
tts_stub.speak_async = lambda text: None
tts_stub.stop_speaking = lambda: None
sys.modules["tts"] = tts_stub

voicelock_stub = types.ModuleType("voicelock")
voicelock_stub.check = lambda audio: (True, 1.0)
sys.modules["voicelock"] = voicelock_stub

import engine

passed = 0


class FakeWindow(engine.Engine):
    """Engine with the window surface replaced by recorders."""

    def __init__(self):
        self.busy = False
        self.cancel_event = threading.Event()
        self.wake_model = None
        self.offline = False
        self.log = []
        self.statuses = []
        self.said = []
        self.replies = []

    def set_status(self, text):
        self.statuses.append(text)

    def set_level(self, level):
        pass

    def after(self, ms, fn):
        fn()

    def add(self, who, text):
        self.log.append((who, text))

    def _think(self, heard):
        self.replies.append(heard)
        return f"answer to: {heard}"

    def _say(self, reply):
        self.said.append(reply)
        return False

    def _release(self):
        self.busy = False


# 1. A typed exchange: shown as You, answered by the brain, spoken, released.
w = FakeWindow()
assert w.start_text("what time is it") is True
deadline = threading.Event()
for _ in range(100):
    if not w.busy:
        break
    deadline.wait(0.05)
assert w.log == [("You", "what time is it"), ("ATOM", "answer to: what time is it")], w.log
assert w.said == ["answer to: what time is it"]
assert w.busy is False and w.statuses[-1] == "Standing by"
passed += 1

# 2. Empty text does nothing.
w = FakeWindow()
assert w.start_text("   ") is False and w.log == [] and w.busy is False
passed += 1

# 3. Busy ATOM refuses and runs nothing (the window keeps the typed text).
w = FakeWindow()
w.busy = True
assert w.start_text("hello") is False and w.log == []
passed += 1

# 4. Typing a sleep word drops a pending confirmation and says nothing.
w = FakeWindow()
w.busy = True  # run_text_turn assumes start_text already claimed the turn
w.run_text_turn("stop")
assert tools_stub.cancelled == [True]
assert w.log == [] and w.said == [] and w.busy is False
passed += 1

# 5. Offline mode: typed text goes to the offline handler, not the brain.
w = FakeWindow()
w.busy = True
w.offline = True
w.run_text_turn("open notepad")
assert w.log == [("You", "open notepad"), ("ATOM", "offline did: open notepad")], w.log
assert w.replies == [] and w.busy is False
passed += 1

# 6. A brain failure still releases the turn and reports plainly.
class BoomWindow(FakeWindow):
    def _think(self, heard):
        raise RuntimeError("boom")


w = BoomWindow()
w.busy = True
w.run_text_turn("anything")
assert w.busy is False
assert any(who == "Error" for who, _ in w.log), w.log
passed += 1

print(f"test_text_turn: {passed} checks passed")
