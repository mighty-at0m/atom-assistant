"""Stub tests for the recording director: script parsing and the run loop with
fake actions (no OBS, no screen control, no real sleeping).
Run: python test_director.py   (from the repo folder)"""

import director

passed = 0

SCRIPT = """# Win+V clipboard tip

open notepad
wait 1
type The clipboard remembers everything.
keys ctrl+c
say Now open the clipboard history panel
keys win+v
click Paste
scroll down
scene Demo Scene
"""

steps = director.parse_script(SCRIPT)
assert [s["verb"] for s in steps] == ["open", "wait", "type", "keys", "say",
                                      "keys", "click", "scroll", "scene"], steps
assert steps[1]["arg"] == 1.0 and steps[7]["arg"] == "down"
passed += 1

for bad in ("dance a jig", "wait soon", "open", "scroll sideways",
            "wait -5", "wait 9999"):
    try:
        director.parse_script(bad)
    except ValueError:
        passed += 1
    else:
        raise AssertionError(f"expected ValueError for {bad!r}")

calls = []


def fake_actions(fail_at=None):
    def act(name):
        def go(arg=None):
            calls.append((name, arg))
            if name == fail_at:
                return {"ok": False, "message": "boom"}
            return {"ok": True, "message": "fine"}
        return go

    return {
        "obs_status": lambda: {"connected": True, "message": "ok"},
        "obs": lambda action, scene="": (calls.append(("obs", action)),
                                         {"ok": True, "message": "Recording stopped. Saved as demo.mp4"})[1],
        "open": act("open"), "type": act("type"), "keys": act("keys"),
        "click": act("click"), "doubleclick": act("doubleclick"),
        "rightclick": act("rightclick"), "scroll": act("scroll"),
    }


ticks = iter(range(0, 1000))
report = director.run_script(steps, actions=fake_actions(),
                             sleep=lambda s: None, now=lambda: next(ticks))
assert report["ok"], report
verbs_done = [name for name, _ in calls]
assert verbs_done[0] == "obs" and calls[0][1] == "start_recording"
assert calls[-1] == ("obs", "stop_recording")
assert "type" in verbs_done and "click" in verbs_done
say_markers = [label for _, label in report["markers"] if label.startswith("SAY:")]
assert say_markers == ["SAY: Now open the clipboard history panel"], say_markers
passed += 1

# OBS unreachable: nothing is performed, recording never starts.
calls.clear()
dead = fake_actions()
dead["obs_status"] = lambda: {"connected": False, "message": "OBS is not open."}
report = director.run_script(steps, actions=dead, sleep=lambda s: None, now=lambda: 0)
assert not report["ok"] and report["message"] == "OBS is not open." and not calls
passed += 1

# A failing step stops the run, but the recording is still stopped cleanly.
calls.clear()
report = director.run_script(steps, actions=fake_actions(fail_at="click"),
                             sleep=lambda s: None, now=lambda: 0)
assert not report["ok"] and "click Paste" in report["message"], report
assert calls[-1] == ("obs", "stop_recording")
passed += 1

# A step that CRASHES (raises) is reported plainly, not as a traceback,
# and the recording is still stopped.
calls.clear()
crashing = fake_actions()


def _boom(arg):
    calls.append(("type", arg))
    raise RuntimeError("mic exploded")


crashing["type"] = _boom
report = director.run_script(steps, actions=crashing, sleep=lambda s: None, now=lambda: 0)
assert not report["ok"] and "crashed" in report["message"] and "type" in report["message"], report
assert calls[-1] == ("obs", "stop_recording")
passed += 1

# main() refuses a missing file and an empty script with a clean exit code.
assert director.main(["no_such_script_file.txt"]) == 2
passed += 1

# Spoken names resolve to the right episode scripts.
import tempfile
from pathlib import Path

real = Path(director.__file__).parent / "examples"
assert director.find_script("episode 2", real).stem == "ep2-emoji-panel"
assert director.find_script("the emoji one", real).stem == "ep2-emoji-panel"
assert director.find_script("episode 1", real).stem == "win-v-clipboard"
assert director.find_script("clipboard", real).stem == "win-v-clipboard"
assert director.find_script("episode 99", real) is None
passed += 1

# record_episode end to end with fake actions, in a temp folder: the demo
# "records", and the markers file lands beside the script.
with tempfile.TemporaryDirectory() as tmp:
    script = Path(tmp) / "ep9-test-demo.txt"
    script.write_text("open notepad\nsay The hook line\ntype hello\n", encoding="utf-8")
    calls.clear()
    result = director.record_episode("episode 9", actions=fake_actions(),
                                     sleep=lambda s: None, folder=tmp)
    assert result["ok"] and "ep9-test-demo" in result["message"], result
    markers_file = Path(tmp) / "ep9-test-demo.markers.json"
    assert markers_file.exists() and "The hook line" in markers_file.read_text(encoding="utf-8")
    passed += 1

    # Unknown episode: honest refusal listing what exists.
    result = director.record_episode("episode 42", actions=fake_actions(),
                                     sleep=lambda s: None, folder=tmp)
    assert not result["ok"] and "ep9-test-demo" in result["message"]
    passed += 1

    # OBS asleep: it opens OBS once and carries on when OBS wakes up.
    calls.clear()
    state = {"checks": 0}
    warming = fake_actions()

    def warming_status():
        state["checks"] += 1
        return {"connected": state["checks"] > 1, "message": "warming up"}

    warming["obs_status"] = warming_status
    result = director.record_episode("episode 9", actions=warming,
                                     sleep=lambda s: None, folder=tmp)
    assert result["ok"], result
    assert ("open", "OBS Studio") in calls
    passed += 1

print(f"test_director: {passed} checks passed")
