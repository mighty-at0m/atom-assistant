"""Stub tests for corrections learning (corrections.py + stt/fastbrain wiring).
No microphone, no network, no Groq key: the Groq client is faked and the store
lives in a temp folder. Run: python test_corrections.py   (from the repo folder)
Covers: corrections applied to transcripts, teaching by the spoken patterns,
the Whisper hint prompt (built and capped), and a missing/corrupt store."""

import json
import sys
import tempfile
import types
from pathlib import Path
from types import SimpleNamespace

# stt.py imports the audio library and the shared Groq client at module level; stub both.
sd = types.ModuleType("sounddevice")
sd.PortAudioError = type("PortAudioError", (Exception,), {})
sd.InputStream = object
sys.modules.setdefault("sounddevice", sd)


class FakeTranscriptions:
    """Records every create() call and answers with a fixed mishearing."""

    def __init__(self):
        self.calls = []
        self.text = "play burner boy"

    def create(self, **kwargs):
        self.calls.append(kwargs)
        return SimpleNamespace(text=self.text)


fake_client = SimpleNamespace(audio=SimpleNamespace(transcriptions=FakeTranscriptions()))
groqclient = types.ModuleType("groqclient")
groqclient.get_client = lambda: fake_client
sys.modules.setdefault("groqclient", groqclient)

import corrections
import stt

tmp = Path(tempfile.mkdtemp())
corrections.CORRECTIONS_FILE = tmp / "corrections.json"
corrections.CONTACTS_FILE = tmp / "contacts.json"

passed = []


def check(name, condition):
    assert condition, f"FAILED: {name}"
    passed.append(name)
    print("ok -", name)


# ---- Missing or corrupt store: nothing crashes, nothing changes ---------------
check("missing store leaves text unchanged", corrections.apply("play burner boy") == "play burner boy")
check("missing store gives no hints", corrections.hint_prompt() == "")
corrections.CORRECTIONS_FILE.write_text("this is not json {{{", encoding="utf-8")
check("corrupt store leaves text unchanged", corrections.apply("hello there") == "hello there")
check("corrupt store gives no hints", corrections.hint_prompt() == "")
corrections.CORRECTIONS_FILE.write_text('["a", "list"]', encoding="utf-8")
check("non-dict store is ignored", corrections.apply("hello there") == "hello there")
check("forgetting an unknown word is a clean no", corrections.forget("nope")["ok"] is False)

# ---- Teaching and applying ------------------------------------------------------
check("teach reports ok", corrections.teach("burner boy", "Burna Boy")["ok"])
check("correction is applied", corrections.apply("play burner boy") == "play Burna Boy")
check("matching ignores case, keeps taught casing",
      corrections.apply("Play BURNER BOY please") == "Play Burna Boy please")
check("correction applies twice in one line",
      corrections.apply("burner boy met burner boy") == "Burna Boy met Burna Boy")
corrections.teach("burner", "Burner")
check("the longest phrase wins", corrections.apply("play burner boy") == "play Burna Boy")
check("the short one still works alone", corrections.apply("a burner") == "a Burner")
corrections.teach("ash", "Ash")
check("whole words only, no substring swaps", corrections.apply("ashes to ashes") == "ashes to ashes")
check("empty text is fine", corrections.apply("") == "")
check("teaching the identical word is refused", corrections.teach("same", "same")["ok"] is False)
check("forget removes a correction",
      corrections.forget("ash")["ok"] and corrections.apply("ash") == "ash")
check("store file is plain readable JSON",
      json.loads(corrections.CORRECTIONS_FILE.read_text(encoding="utf-8"))["burner boy"] == "Burna Boy")

# ---- Teaching by voice: the spoken patterns --------------------------------------
check("parses 'when I say X I mean Y'",
      corrections.parse_teach("when I say asha I mean Asake") == ("asha", "Asake"))
check("parses 'whenever I say' with a comma",
      corrections.parse_teach("whenever I say my lord, I mean Milo") == ("my lord", "Milo"))
check("parses 'that's not X, it's Y'",
      corrections.parse_teach("That's not burner, it's Burna.") == ("burner", "Burna"))
check("parses 'that is not X it is Y'",
      corrections.parse_teach("that is not adam it is Atom") == ("adam", "Atom"))
check("a normal request is not a lesson", corrections.parse_teach("play me a song") is None)
check("a question is not a lesson", corrections.parse_teach("what do I mean by that") is None)
check("same word both sides is not a lesson",
      corrections.parse_teach("when I say hello I mean hello") is None)

# The fastbrain intercept learns it in code, before the model is ever called.
import fastbrain

fastbrain.history.clear()
reply = fastbrain.ask("when I say asha I mean Asake")
check("fastbrain learns the pair", corrections._load().get("asha") == "Asake")
check("fastbrain confirms out loud", "Asake" in reply)
check("the lesson now fixes transcripts", corrections.apply("play asha") == "play Asake")

# The model-facing tools teach and forget the same way.
import tools

check("teach_correction tool teaches",
      tools.run_tool("teach_correction", {"wrong": "wiz kid", "right": "Wizkid"})["ok"]
      and corrections.apply("play wiz kid") == "play Wizkid")
check("forget_correction tool forgets",
      tools.run_tool("forget_correction", {"wrong": "wiz kid"})["ok"]
      and corrections.apply("play wiz kid") == "play wiz kid")

# ---- Whisper hints: built from the learned words, capped -------------------------
prompt = corrections.hint_prompt()
check("hints name the learned words", "Burna Boy" in prompt and "Asake" in prompt)
corrections.CONTACTS_FILE.write_text(json.dumps({"chibuike": "2348000000000"}), encoding="utf-8")
check("hints include contact names", "chibuike" in corrections.hint_prompt())
for i in range(40):
    corrections.teach(f"wrong{i}", f"Right{i}")
prompt = corrections.hint_prompt()
terms = prompt.removeprefix("Words I say often: ").removesuffix(".").split(", ")
check("hints are capped", len(terms) == corrections.MAX_HINT_TERMS)

# ---- stt.transcribe: hints go out, corrections come back --------------------------
corrections.CORRECTIONS_FILE.write_text(json.dumps({"burner boy": "Burna Boy"}), encoding="utf-8")
corrections.CONTACTS_FILE.unlink(missing_ok=True)
fake_client.audio.transcriptions.calls.clear()
check("transcribe returns the corrected text", stt.transcribe(b"wav") == "play Burna Boy")
sent = fake_client.audio.transcriptions.calls[-1]
check("transcribe sends the hint prompt", "Burna Boy" in sent.get("prompt", ""))
corrections.CORRECTIONS_FILE.write_text("{}", encoding="utf-8")
fake_client.audio.transcriptions.text = "just some words"
check("no corrections, no change", stt.transcribe(b"wav") == "just some words")
check("no hints, no prompt sent", "prompt" not in fake_client.audio.transcriptions.calls[-1])

print(f"\nAll {len(passed)} corrections checks passed.")
