"""Recording director for ATOM LABS videos: performs a scripted demo on screen
while OBS records it, so faceless videos get real screen action (cursor moving,
typing, windows opening) without anyone filming or driving by hand.

Write a plain-text script, one step per line (# starts a comment):

    # Win+V clipboard tip
    open notepad
    wait 1
    type The clipboard remembers everything you copy.
    keys ctrl+a
    keys ctrl+c
    say Now open the clipboard history panel
    keys win+v
    click Paste
    wait 2

Steps: open <app> | wait <seconds> | type <text> | keys <combo, e.g. ctrl+c> |
click <on-screen name> | doubleclick <name> | rightclick <name> |
scroll up|down | scene <OBS scene name> | say <note> (a narration marker:
nothing is performed, but the moment is timestamped in the markers file so
the voiceover and captions can be lined up with the action while editing).

Run:  python director.py script.txt [--dry-run]
Needs OBS open with its WebSocket server enabled (Tools > WebSocket Server
Settings in OBS). Typing is deliberately slower than screen.type_text so it
reads as real typing on camera; tune with ATOM_DIRECTOR_TYPE_INTERVAL.
"""

import json
import os
import sys
import time
from pathlib import Path

STEP_PAUSE = float(os.getenv("ATOM_DIRECTOR_PAUSE", "0.6"))
TYPE_INTERVAL = float(os.getenv("ATOM_DIRECTOR_TYPE_INTERVAL", "0.055"))

VERBS = {"open", "wait", "type", "keys", "click", "doubleclick", "rightclick",
         "scroll", "scene", "say"}


def parse_script(text):
    """Script text -> list of {'verb': ..., 'arg': ...} steps. Raises ValueError
    naming the line when a step is not understood."""
    steps = []
    for number, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        verb, _, arg = line.partition(" ")
        verb = verb.lower()
        arg = arg.strip()
        if verb not in VERBS:
            raise ValueError(f"Line {number}: unknown step '{verb}' in: {raw.strip()!r}")
        if verb == "wait":
            try:
                seconds = float(arg)
            except ValueError:
                raise ValueError(f"Line {number}: wait needs a number of seconds, got {arg!r}")
            if not 0 <= seconds <= 300:
                raise ValueError(f"Line {number}: wait must be between 0 and 300 seconds, got {seconds}")
            steps.append({"verb": verb, "arg": seconds})
        elif verb == "scroll":
            direction = arg.lower() or "down"
            if direction not in ("up", "down"):
                raise ValueError(f"Line {number}: scroll is 'scroll up' or 'scroll down'")
            steps.append({"verb": verb, "arg": direction})
        else:
            if not arg:
                raise ValueError(f"Line {number}: '{verb}' needs something after it")
            steps.append({"verb": verb, "arg": arg})
    return steps


def _real_actions():
    import screen
    import tools
    from obs_tools import obs_control, obs_status

    def type_slowly(text):
        if any(ord(ch) > 127 for ch in text):
            return screen.type_text(text)  # non-ASCII goes through the clipboard
        import pyautogui
        pyautogui.write(text, interval=TYPE_INTERVAL)
        return {"ok": True, "message": "Typed it."}

    return {
        "obs_status": obs_status,
        "obs": obs_control,
        "open": lambda name: tools.open_application(name),
        "type": type_slowly,
        "keys": screen.press_keys,
        "click": lambda target: screen.click(target),
        "doubleclick": lambda target: screen.click(target, double=True),
        "rightclick": lambda target: screen.click(target, right=True),
        "scroll": lambda direction: screen.scroll(direction),
    }


def run_script(steps, actions=None, sleep=time.sleep, now=time.monotonic):
    """Perform the steps while OBS records. Returns a report dict:
    {'ok', 'message', 'markers': [(seconds_in, label), ...]}.
    Markers timestamp every step so editing can sync voiceover to action."""
    actions = actions or _real_actions()
    status = actions["obs_status"]()
    if not status.get("connected"):
        return {"ok": False, "message": status.get("message", "OBS is not reachable."), "markers": []}
    started = actions["obs"]("start_recording")
    if not started.get("ok"):
        return {"ok": False, "message": started.get("message", "OBS would not start recording."), "markers": []}

    markers = []
    t0 = now()
    try:
        sleep(1.0)  # a clean second of still screen before the action starts
        for step in steps:
            verb, arg = step["verb"], step["arg"]
            markers.append((round(now() - t0, 1), f"{verb} {arg}" if verb != 'say' else f"SAY: {arg}"))
            if verb == "say":
                continue  # marker only; the voiceover is recorded in editing
            try:
                if verb == "wait":
                    sleep(arg)
                    result = {"ok": True, "message": ""}
                elif verb == "open":
                    result = actions["open"](arg)
                elif verb == "type":
                    result = actions["type"](arg)
                elif verb == "keys":
                    result = actions["keys"](arg)
                elif verb == "click":
                    result = actions["click"](arg)
                elif verb == "doubleclick":
                    result = actions["doubleclick"](arg)
                elif verb == "rightclick":
                    result = actions["rightclick"](arg)
                elif verb == "scroll":
                    result = actions["scroll"](arg)
                elif verb == "scene":
                    result = actions["obs"]("switch_scene", arg)
                else:  # parse_script already rejects unknown verbs
                    result = {"ok": True, "message": ""}
            except Exception as error:
                # A crashing step must not kill the director with a traceback:
                # report it plainly; the finally below still stops the recording.
                return {"ok": False,
                        "message": f"Stopped at '{verb} {arg}': it crashed ({type(error).__name__}: {error})",
                        "markers": markers}
            if not result or not result.get("ok", True):
                return {"ok": False,
                        "message": f"Stopped at '{verb} {arg}': {(result or {}).get('message', 'it did not work.')}",
                        "markers": markers}
            sleep(STEP_PAUSE)
    finally:
        try:
            stopped = actions["obs"]("stop_recording")
        except Exception:
            stopped = {"ok": False, "message": "Recording stopped (OBS did not confirm)."}
    return {"ok": True, "message": stopped.get("message", "Recording stopped."), "markers": markers}


def find_script(query, folder=None):
    """Resolve a spoken name ('episode 2', 'ep2', 'emoji', 'clipboard') to a
    script file in the examples folder. Returns a Path or None."""
    folder = Path(folder) if folder else Path(__file__).parent / "examples"
    files = sorted(folder.glob("*.txt")) if folder.exists() else []
    q = (query or "").lower().strip()
    digits = "".join(ch for ch in q if ch.isdigit())
    words = [w for w in q.replace("-", " ").split() if len(w) >= 3]
    for path in files:
        stem = path.stem.lower()
        if q and (q == stem or q in stem or stem in q):
            return path
        if any(w in stem for w in words):  # 'the emoji one' -> ep2-emoji-panel
            return path
        if digits and stem.startswith(f"ep{digits}-"):
            return path
        if digits == "1" and "clipboard" in stem:  # episode 1 predates the epN- names
            return path
    return None


def record_episode(query, actions=None, sleep=time.sleep, folder=None):
    """Voice-tool entry point: record the named episode end to end.
    Returns the standard {'ok', 'message'} tool result."""
    folder = Path(folder) if folder else Path(__file__).parent / "examples"
    path = find_script(query, folder)
    if path is None:
        names = ", ".join(p.stem for p in sorted(folder.glob("*.txt"))) or "none yet"
        return {"ok": False, "message": f"I don't have a recording script matching '{query}'. My scripts are: {names}."}
    try:
        steps = parse_script(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        return {"ok": False, "message": f"That script has a problem: {error}"}
    actions = actions or _real_actions()
    if not actions["obs_status"]().get("connected"):
        actions["open"]("OBS Studio")  # give OBS one chance to start, then run_script re-checks
        sleep(8)
    report = run_script(steps, actions=actions, sleep=sleep)
    if not report["ok"]:
        return {"ok": False, "message": report["message"]}
    markers_path = path.with_suffix(".markers.json")
    markers_path.write_text(json.dumps(
        {"recording_message": report["message"], "markers": report["markers"]},
        indent=1), encoding="utf-8")
    return {"ok": True,
            "message": f"Recorded the {path.stem} demo. {report['message']} "
                       "Timing markers for the voiceover are saved beside the script."}


def main(argv):
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return 2
    path = Path(argv[0])
    try:
        steps = parse_script(path.read_text(encoding="utf-8"))
    except OSError:
        print(f"I can't read that script file: {path}")
        return 2
    except ValueError as error:
        print(f"That script has a problem: {error}")
        return 2
    if not steps:
        print("That script has no steps in it (only comments or blank lines).")
        return 2
    if "--dry-run" in argv:
        for i, step in enumerate(steps, 1):
            print(f"{i:2}. {step['verb']} {step['arg']}")
        print(f"{len(steps)} steps, dry run only.")
        return 0
    report = run_script(steps)
    print(report["message"])
    markers_path = path.with_suffix(".markers.json")
    markers_path.write_text(json.dumps(
        {"recording_message": report["message"], "markers": report["markers"]},
        indent=1), encoding="utf-8")
    print(f"Markers saved to {markers_path.name} (timestamps line up with the recording).")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
