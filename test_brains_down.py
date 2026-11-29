"""Stub tests: when every brain is rate-limited/down, basic commands must still
work through the offline command handler instead of the 'brains are busy' line.
Run: python test_brains_down.py   (from the repo folder)"""

import sys
import types

brains = types.ModuleType("brains")


class AllBrainsDown(Exception):
    pass


class Offline(ConnectionError):
    pass


brains.AllBrainsDown = AllBrainsDown
brains.Offline = Offline


def _chat(messages, tools=None, tool_choice="auto", max_tokens=400):
    raise AllBrainsDown("all resting")


brains.chat = _chat
sys.modules["brains"] = brains

corrections = types.ModuleType("corrections")
corrections.parse_teach = lambda text: None
corrections.teach = lambda wrong, right: {"message": "learned"}
sys.modules["corrections"] = corrections

memory = types.ModuleType("memory")
memory.context = lambda: ""
sys.modules["memory"] = memory

tools = types.ModuleType("tools")
tools.TOOL_DEFINITIONS = []
tools.PENDING = {}
tools.cancel_pending = lambda: None
tools.confirm_pending = lambda: None
tools.run_tool = lambda name, args: {"ok": False, "message": "no tools in test"}
sys.modules["tools"] = tools

ui_bridge = types.ModuleType("ui_bridge")
ui_bridge.parse_command = lambda text: None
ui_bridge.get_ui = lambda: None
sys.modules["ui_bridge"] = ui_bridge

notifications = types.ModuleType("notifications")
notifications.context = lambda: ""
sys.modules["notifications"] = notifications

offline = types.ModuleType("offline")


def _handle(text):
    if "time" in text.lower():
        return "The time is 9:00 PM."
    return None


offline.handle = _handle
sys.modules["offline"] = offline

import fastbrain

passed = 0

# 1. A basic command still gets done while every brain is down.
reply = fastbrain.ask("what time is it")
assert "9:00 PM" in reply, reply
passed += 1

# 2. Real chat still gets the honest busy message.
reply = fastbrain.ask("tell me a short story about a lion")
assert "rate limited" in reply, reply
passed += 1

print(f"test_brains_down: {passed}/2 checks passed")
