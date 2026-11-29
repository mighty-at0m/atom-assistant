"""Stub tests for the voicelock no-profile guard. No torch, no models, no mic.
Run: python test_voicelock_guard.py   (from the repo folder)
Covers: check() with no voice profile returns (True, 1.0) instead of raising,
and never tries to load the encoder in that state."""

import sys
import types
from pathlib import Path

# voicelock.py imports torch/speechbrain at module level; stub them out.
torch = types.ModuleType("torch")
sys.modules.setdefault("torch", torch)
sb = types.ModuleType("speechbrain")
sb_inf = types.ModuleType("speechbrain.inference")
sb_speaker = types.ModuleType("speechbrain.inference.speaker")
sb_speaker.EncoderClassifier = object
sb_utils = types.ModuleType("speechbrain.utils")
sb_fetch = types.ModuleType("speechbrain.utils.fetching")
sb_fetch.LocalStrategy = types.SimpleNamespace(COPY="copy")
sys.modules.setdefault("speechbrain", sb)
sys.modules.setdefault("speechbrain.inference", sb_inf)
sys.modules.setdefault("speechbrain.inference.speaker", sb_speaker)
sys.modules.setdefault("speechbrain.utils", sb_utils)
sys.modules.setdefault("speechbrain.utils.fetching", sb_fetch)

import voicelock

passed = 0

# Point the profile at a file that does not exist (the not-enrolled-yet state).
voicelock.VOICE_FILE = str(Path(__file__).parent / "no_such_voice_profile.npy")
voicelock.ENC = None

ok, score = voicelock.check(b"fake-audio")
assert ok is True and score == 1.0, (ok, score)
passed += 1

# The guard must return before any encoder load is attempted.
assert voicelock.ENC is None
passed += 1

# The disable switch still short-circuits the same way.
import os
os.environ["ATOM_DISABLE_VOICELOCK"] = "1"
ok, score = voicelock.check(b"fake-audio")
assert ok is True and score == 1.0
passed += 1
del os.environ["ATOM_DISABLE_VOICELOCK"]

print(f"test_voicelock_guard: {passed}/3 checks passed")
