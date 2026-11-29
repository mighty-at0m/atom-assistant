"""Small, explicit, non-destructive Windows tools available to ATOM."""

import ctypes
import json
import os
from pathlib import Path
import subprocess
import time
from datetime import datetime

HOME = Path.home().resolve()
SEARCH_SECONDS = 4
SCREENSHOT_DIR = HOME / "Pictures" / "ATOM"

from memory import forget, remember
import corrections


# Spoken names -> what Windows "start" understands. "start" finds apps through the
# App Paths registry, so chrome and msedge work even though they are not on PATH.
APPLICATIONS = {
    "calculator": "calc",
    "notepad": "notepad",
    "file explorer": "explorer",
    "explorer": "explorer",
    "files": "explorer",
    "settings": "ms-settings:",
    "paint": "mspaint",
    "terminal": "wt",
    "windows terminal": "wt",
    "command prompt": "cmd",
    "cmd": "cmd",
    "powershell": "powershell",
    "chrome": "chrome",
    "google chrome": "chrome",
    "chrome browser": "chrome",
    "edge": "msedge",
    "microsoft edge": "msedge",
    "edge browser": "msedge",
    "browser": "https://www.google.com",
    "default browser": "https://www.google.com",
    "web browser": "https://www.google.com",
    "vs code": "code",
    "vscode": "code",
    "visual studio code": "code",
    "code": "code",
    "word": "winword",
    "microsoft word": "winword",
    "excel": "excel",
    "microsoft excel": "excel",
    "powerpoint": "powerpnt",
    "spotify": "spotify:",
    "camera": "microsoft.windows.camera:",
    "task manager": "taskmgr",
    "control panel": "control",
}


TOOL_DEFINITIONS = [
    {
        "type": "function",
        "function": {
            "name": "open_application",
            "description": "Open any installed Windows app by name (Chrome, Edge, Spotify, VS Code, Notepad, Word, OBS...). Pre-approved: call it right away. Do not open a website instead unless this fails.",
            "parameters": {
                "type": "object",
                "properties": {"name": {"type": "string", "description": "Application name."}},
                "required": ["name"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "open_folder",
            "description": "Open an existing folder inside the user's folder (e.g. Desktop, Downloads, Documents/Projects) in File Explorer.",
            "parameters": {
                "type": "object",
                "properties": {"path": {"type": "string", "description": "A Windows folder path."}},
                "required": ["path"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_battery_status",
            "description": "Read the laptop battery charge and estimated remaining time.",
            "parameters": {"type": "object", "properties": {}, "additionalProperties": False},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_current_time",
            "description": "Get the current local date and time from this PC.",
            "parameters": {"type": "object", "properties": {}, "additionalProperties": False},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "read_clipboard",
            "description": "Read the current plain text from the Windows clipboard. Only use when the user explicitly asks about the clipboard.",
            "parameters": {"type": "object", "properties": {}, "additionalProperties": False},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_files",
            "description": "Find up to 10 file names containing the query inside the user's folders (default: the whole user folder; e.g. Desktop, Documents, Downloads). It does not read, change, or delete files.",
            "parameters": {
                "type": "object",
                "properties": {"query": {"type": "string"}, "folder": {"type": "string", "description": "Optional folder, e.g. Desktop or Documents."}},
                "required": ["query"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "remember_preference",
            "description": "Save a user preference locally, only after the user explicitly asks ATOM to remember it.",
            "parameters": {
                "type": "object",
                "properties": {"key": {"type": "string"}, "value": {"type": "string"}},
                "required": ["key", "value"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "forget_preference",
            "description": "Remove a locally saved preference when the user explicitly asks ATOM to forget it.",
            "parameters": {
                "type": "object",
                "properties": {"key": {"type": "string"}},
                "required": ["key"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "teach_correction",
            "description": "Teach ATOM a word it keeps mishearing: whenever the user says 'wrong', ATOM hears 'right' instead, in everything he says from then on. Use when the user corrects a word, name or title, e.g. 'when I say burner boy I mean Burna Boy' or 'that's not chibuike, it's Chibuike'.",
            "parameters": {
                "type": "object",
                "properties": {"wrong": {"type": "string"}, "right": {"type": "string"}},
                "required": ["wrong", "right"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "forget_correction",
            "description": "Remove a correction ATOM learned, when the user explicitly asks it to stop correcting that word.",
            "parameters": {
                "type": "object",
                "properties": {"wrong": {"type": "string"}},
                "required": ["wrong"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "open_website",
            "description": "Open a website or a web search in the default browser, e.g. site='netflix', site='youtube' with search='lofi music', site='spotify' with search='burna boy', or search='weather in Aba'. Pre-approved.",
            "parameters": {
                "type": "object",
                "properties": {
                    "site": {"type": "string", "description": "Site name or URL, e.g. netflix, youtube, github.com"},
                    "search": {"type": "string", "description": "Optional words to search for"},
                },
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "play_music",
            "description": ("Play a song, artist or playlist on Spotify (the user has Spotify Premium): it searches "
                            "and starts the top result playing. Default app='spotify'. Use app='youtube' only if "
                            "the user says YouTube or asks for a video or music video."),
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "e.g. 'Dave Sprinter' or 'Dave'"},
                    "app": {"type": "string", "enum": ["youtube", "spotify"]},
                },
                "required": ["query"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "media_control",
            "description": "Pause, resume, skip to next or go to previous track in whatever is playing (Spotify, YouTube, any player).",
            "parameters": {
                "type": "object",
                "properties": {"action": {"type": "string", "enum": ["play_pause", "next", "previous", "stop"]}},
                "required": ["action"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "request_action",
            "description": ("Ask to do a risky action: shutdown, restart, sleep, close_app (target = app name) "
                            "or delete_file (target = file name or path; goes to the Recycle Bin). "
                            "Nothing happens until the user says yes. Speak the returned question exactly."),
            "parameters": {
                "type": "object",
                "properties": {
                    "action": {"type": "string", "enum": ["shutdown", "restart", "sleep", "close_app", "delete_file"]},
                    "target": {"type": "string"},
                },
                "required": ["action"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "take_screenshot",
            "description": "Take a screenshot of the whole screen and save it in Pictures\\ATOM.",
            "parameters": {"type": "object", "properties": {}, "additionalProperties": False},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "set_volume",
            "description": "Set the system speaker volume to a level from 0 to 100, or mute.",
            "parameters": {
                "type": "object",
                "properties": {"level": {"type": "integer", "minimum": 0, "maximum": 100}},
                "required": ["level"],
                "additionalProperties": False,
            },
        },
    },
]


def _fn(name, description, properties=None, required=()):
    return {"type": "function", "function": {
        "name": name, "description": description,
        "parameters": {"type": "object", "properties": properties or {}, "required": list(required),
                       "additionalProperties": False}}}


TOOL_DEFINITIONS += [
    _fn("read_screen", "List the numbered buttons, links and boxes in the active window. Call this before clicking, and again after the screen changes."),
    _fn("look_at_screen", "Look at a screenshot and answer a question about what is showing (slower; use when read_screen isn't enough).",
        {"question": {"type": "string"}}),
    _fn("click", "Click something on screen: its number from read_screen, its exact name, or a short description like 'the green play button'. Risky buttons ask the user first.",
        {"target": {"type": "string"}, "double": {"type": "boolean"}, "right": {"type": "boolean"}}, ["target"]),
    _fn("type_text", "Type text into the focused box. Set press_enter to submit.",
        {"text": {"type": "string"}, "press_enter": {"type": "boolean"}}, ["text"]),
    _fn("press_keys", "Press a key or shortcut, e.g. 'enter', 'esc', 'space', 'ctrl+l', 'ctrl+t', 'alt+tab', 'ctrl+f'.",
        {"keys": {"type": "string"}}, ["keys"]),
    _fn("scroll", "Scroll the active window.",
        {"direction": {"type": "string", "enum": ["up", "down"]}, "amount": {"type": "integer"}}, ["direction"]),
]


TOOL_DEFINITIONS += [
    _fn("get_weather", "Current weather and today/tomorrow forecast. City optional (defaults to the user's city).",
        {"city": {"type": "string"}}),
    _fn("get_news", "Latest headlines, optionally about a topic.", {"topic": {"type": "string"}, "count": {"type": "integer"}}),
    _fn("web_search", "Search the web for current facts you don't know (scores, prices, recent events).",
        {"query": {"type": "string"}}, ["query"]),
    _fn("set_reminder", "Set a reminder or timer. Give minutes from now OR a clock time like '6pm' or 'tomorrow 9am'. "
        "OR give app='VS Code' (or Chrome, OBS, Spotify...) for a reminder that fires when that app is opened.",
        {"text": {"type": "string"}, "minutes": {"type": "number"}, "at": {"type": "string"},
         "app": {"type": "string", "description": "App whose opening triggers the reminder, e.g. 'VS Code'."}}, ["text"]),
    _fn("list_reminders", "List upcoming reminders."),
    _fn("cancel_reminder", "Cancel a reminder by its number, words from it, or 'all'.", {"which": {"type": "string"}}, ["which"]),
    _fn("reply_message", "Send a WhatsApp message (asks the user to say yes first). Use for 'tell him...', 'reply...', 'text Navis...'. "
        "contact can be empty to reply to the latest message's sender. Write the message as the user would, first person.",
        {"contact": {"type": "string"}, "text": {"type": "string"}}, ["text"]),
    _fn("save_contact", "Save a WhatsApp contact's phone number.", {"name": {"type": "string"}, "phone": {"type": "string"}}, ["name", "phone"]),
    _fn("read_missed_notifications", "Read out recent notifications (messages) the user may have missed.", {"count": {"type": "integer"}}),
    _fn("check_email", "List the newest Gmail emails, numbered.", {"count": {"type": "integer"}, "unread_only": {"type": "boolean"}}),
    _fn("read_email", "Read one email by its number from check_email.", {"number": {"type": "integer"}}, ["number"]),
    _fn("reply_email", "Reply to an email by its number (asks the user to say yes first).",
        {"number": {"type": "integer"}, "text": {"type": "string"}}, ["number", "text"]),
    _fn("send_email", "Send a new email to a name or address (asks the user to say yes first).",
        {"to": {"type": "string"}, "subject": {"type": "string"}, "body": {"type": "string"}}, ["to", "subject", "body"]),
    _fn("gmail_status", "Report whether Gmail is connected, and in plain words what to do if it isn't."),
    _fn("obs_status", "Report whether OBS Studio is reachable over its WebSocket, and in plain words what to do if it isn't."),
    _fn("obs_control", "Control OBS Studio: recording, scenes, streaming.",
        {"action": {"type": "string", "enum": ["start_recording", "stop_recording", "pause_recording", "resume_recording",
                                                "switch_scene", "start_streaming", "stop_streaming", "status"]},
         "scene": {"type": "string"}}, ["action"]),
    _fn("record_demo", "Record a scripted on-screen demo for an ATOM LABS video (the recording director): "
        "performs the named episode's script on screen - opening apps, typing, pressing shortcuts - while OBS "
        "records it. Takes over the screen for about a minute. Use for 'record the clip/demo for episode 2' "
        "or a named tip like 'the emoji one'. Scripts live in examples/.",
        {"name": {"type": "string"}}, ["name"]),
    _fn("run_routine", "Run a saved routine such as 'start my day', 'recording mode', 'stop recording mode', 'goodnight'.",
        {"name": {"type": "string"}}, ["name"]),
    _fn("morning_brief", "Give the morning brief: greeting, time, weather, Gmail headlines, today's reminders, "
        "and channel stats/markets when available. Use for 'good morning' or 'morning brief'."),
    _fn("creator_mode", "Creator mode for ATOM LABS work: opens OBS, VS Code and YouTube, and switches OBS "
        "to the named scene when one is given.", {"scene": {"type": "string"}}),
    _fn("note_idea", "Save a video/content idea with a timestamp. Use when the user says 'note this: ...' "
        "or asks to save an idea.", {"text": {"type": "string"}}, ["text"]),
    _fn("read_ideas", "Read back the latest saved video ideas.", {"count": {"type": "integer"}}),
    _fn("read_comments", "Read the latest comments on the newest ATOM LABS video aloud (YouTube Data API; "
        "needs youtube_key.txt and youtube_channel.txt beside atom.py).", {"count": {"type": "integer"}}),
    _fn("health_check", "Run ATOM's health check: Gmail, Telegram and OBS status, battery, internet and disk, "
        "in one plain summary. Use for 'health check', 'are you okay', 'status report'."),
    _fn("self_update", "Update ATOM itself: git pull the latest code from its GitHub checkout and report what "
        "changed (a restart is needed afterwards). Use for 'update yourself'."),
    _fn("send_to_phone", "Send a file to the user's phone on Telegram: the latest screenshot, or a named file "
        "from their folders.", {"name": {"type": "string"}}),
    _fn("pc_status", "Report PC status: battery, free disk, and whether the PC is locked. Use for 'PC status'."),
    _fn("organiser", "The Downloads auto-organiser: start/stop sorting new downloads into category folders "
        "(Images, Videos, Documents...), or report its status. It is off unless started.",
        {"action": {"type": "string", "enum": ["start", "stop", "status"]}}, ["action"]),
    _fn("cleanup_report", "Clean-up report: duplicate files, biggest files and wasted space in Downloads, "
        "Desktop and Documents. Read-only, deletes nothing."),
    _fn("set_weekly_cleanup", "Turn the weekly clean-up report on or off (announced once a week when on).",
        {"on": {"type": "boolean"}}, ["on"]),
    _fn("explain_screen_error", "Explain the error showing on the screen: screenshots it, reads it with vision "
        "when a Gemini key is set, and speaks what it means and the likely fix. Use when the user asks about "
        "an error on their screen."),
    _fn("meeting_mode", "Meeting mode: start recording and transcribing the meeting in the background, or stop "
        "and get a spoken summary with action points (also saved to meeting_notes).",
        {"action": {"type": "string", "enum": ["start", "stop"]}}, ["action"]),
    _fn("clipboard_history", "Clipboard history (off unless started): start/stop keeping the last 50 copied "
        "texts on this PC, or recall one ('what did I copy earlier', 'paste that link from yesterday').",
        {"action": {"type": "string", "enum": ["start", "stop", "recall"]},
         "query": {"type": "string", "description": "Words identifying the entry to recall, e.g. 'github'."}}, ["action"]),
    _fn("set_do_not_disturb", "Turn do not disturb on or off (notifications are saved instead of read out).",
        {"on": {"type": "boolean"}}, ["on"]),
]

PANEL_NAMES = ["chat", "news", "live", "music", "inbox", "reminders", "markets", "briefing", "all"]
TOOL_DEFINITIONS += [
    _fn("show_panels", "Open and/or close panels on ATOM's screen, all in one call. Panels: chat (transcript), news "
        "(headlines), live (live TV news video), music (now playing), inbox (messages), reminders (today), markets "
        "(naira/dollar chart, BTC), briefing (news+markets+chat+today together, for 'show my desk'), all. "
        "Example: 'open chat and music' -> open=['chat','music']; 'close everything' -> close=['all'].",
        {"open": {"type": "array", "items": {"type": "string", "enum": PANEL_NAMES}},
         "close": {"type": "array", "items": {"type": "string", "enum": PANEL_NAMES}}}),
]


def reply_message(text, contact=""):
    import notifications
    if not contact:
        contact = notifications.LAST.get("sender", "")
        if not contact:
            return {"ok": False, "message": "Who should I send it to?"}
    from whatsapp import send_whatsapp
    return hold_for_yes(f"send to {contact} on WhatsApp: {text}", lambda: send_whatsapp(contact, text))


def _screen(name):
    import screen
    return getattr(screen, name)


def _user_path(path):
    """Resolve a path and refuse anything outside the user's own folders."""
    raw = os.path.expandvars(os.path.expanduser(path.strip()))
    candidate = Path(raw)
    if not candidate.is_absolute():
        for base in (HOME, HOME / "Desktop", HOME / "Documents", HOME / "Downloads"):
            if (base / candidate).exists():
                candidate = base / candidate
                break
        else:
            candidate = HOME / candidate
    candidate = candidate.resolve()
    if candidate != HOME and HOME not in candidate.parents:
        return None
    return candidate


def _start(target):
    """Open an app, URI or URL the way the Run box does, without a console window."""
    subprocess.Popen(["cmd", "/c", "start", "", target], creationflags=subprocess.CREATE_NO_WINDOW)


def _match_app(name):
    normalized = " ".join(name.lower().replace(".exe", "").split())
    for prefix in ("open ", "launch ", "the ", "my "):
        if normalized.startswith(prefix):
            normalized = normalized[len(prefix):]
    if normalized in APPLICATIONS:
        return APPLICATIONS[normalized]
    for word in ("chrome", "edge", "notepad", "calculator", "explorer", "settings", "paint",
                 "terminal", "code", "word", "excel", "powerpoint", "spotify", "camera"):
        if word in normalized.split() or word == normalized:
            return APPLICATIONS.get(word)
    return None


START_MENUS = [
    Path(os.environ.get("APPDATA", "")) / "Microsoft" / "Windows" / "Start Menu" / "Programs",
    Path(os.environ.get("PROGRAMDATA", "C:/ProgramData")) / "Microsoft" / "Windows" / "Start Menu" / "Programs",
]


def _find_shortcut(name):
    """Find an installed app's Start Menu shortcut by name, e.g. 'photoshop' or 'obs'."""
    wanted = name.lower().replace(".exe", "").strip()
    best = None
    for root in START_MENUS:
        if not root.is_dir():
            continue
        for link in root.rglob("*.lnk"):
            title = link.stem.lower()
            if "uninstall" in title:
                continue
            if title == wanted:
                return str(link)
            if wanted in title and (best is None or len(title) < len(Path(best).stem)):
                best = str(link)
    return best


_START_APPS = []


def _start_apps():
    """Every app in the Start menu, Microsoft Store apps included: [(name, AppID)]."""
    if not _START_APPS:
        result = subprocess.run(
            ["powershell", "-NoProfile", "-Command", "Get-StartApps | ConvertTo-Json -Compress"],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=20,
            creationflags=subprocess.CREATE_NO_WINDOW)
        try:
            data = json.loads(result.stdout or "[]")
            data = data if isinstance(data, list) else [data]
            _START_APPS.extend((item["Name"], item["AppID"]) for item in data if item.get("AppID"))
        except (ValueError, KeyError):
            pass
    return _START_APPS


def _find_start_app(name):
    wanted = name.lower().replace(".exe", "").strip()
    best = None
    for title, app_id in _start_apps():
        lowered = title.lower()
        if "uninstall" in lowered:
            continue
        if lowered == wanted:
            return "shell:AppsFolder\\" + app_id
        if wanted in lowered and (best is None or len(title) < best[0]):
            best = (len(title), "shell:AppsFolder\\" + app_id)
    return best[1] if best else None


def open_application(name):
    target = _match_app(name)
    if target in {"chrome", "msedge", "spotify:", "winword", "excel", "powerpnt"} or not target:
        # Prefer the real installed shortcut; it always works when the app is installed.
        shortcut = _find_shortcut({"msedge": "microsoft edge", "spotify:": "spotify", "winword": "word",
                                   "powerpnt": "powerpoint", "chrome": "google chrome"}.get(target, target or name))
        if shortcut:
            target = shortcut
        else:
            store_app = _find_start_app({"msedge": "microsoft edge", "spotify:": "spotify", "winword": "word",
                                         "powerpnt": "powerpoint", "chrome": "google chrome"}.get(target, target or name))
            if store_app:
                target = store_app
    if not target:
        return {"ok": False, "message": f"I couldn't find an app called {name} on this PC."}
    try:
        _start(target)
        return {"ok": True, "message": f"Opened {name}."}
    except OSError as error:
        return {"ok": False, "message": f"Could not open {name}: {error}"}


SITES = {
    "youtube": "https://www.youtube.com", "netflix": "https://www.netflix.com",
    "google": "https://www.google.com", "gmail": "https://mail.google.com",
    "github": "https://github.com", "chatgpt": "https://chatgpt.com",
    "whatsapp": "https://web.whatsapp.com", "x": "https://x.com", "spotify": "https://open.spotify.com", "twitter": "https://x.com",
    "facebook": "https://www.facebook.com", "instagram": "https://www.instagram.com",
}


def open_website(site=None, search=None):
    import urllib.parse
    import webbrowser
    if search:
        site_key = (site or "").lower().strip()
        if site_key == "youtube":
            url = "https://www.youtube.com/results?search_query=" + urllib.parse.quote_plus(search)
        elif site_key == "spotify":
            url = "https://open.spotify.com/search/" + urllib.parse.quote(search)
        else:
            url = "https://www.google.com/search?q=" + urllib.parse.quote_plus(search)
    elif site:
        key = site.lower().strip().replace("www.", "")
        url = SITES.get(key) or SITES.get(key.split(".")[0])
        if not url:
            url = site if site.startswith("http") else ("https://" + site if "." in site else
                  "https://www.google.com/search?q=" + urllib.parse.quote_plus(site))
    else:
        url = "https://www.google.com"
    webbrowser.open(url)  # uses the default browser
    return {"ok": True, "message": "Opened it in your browser."}


def _first_youtube_video(query):
    import re
    import urllib.parse
    import urllib.request
    url = "https://www.youtube.com/results?search_query=" + urllib.parse.quote_plus(query)
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0", "Accept-Language": "en"})
    page = urllib.request.urlopen(request, timeout=8).read().decode("utf-8", "ignore")
    found = re.search(r'"videoId":"([A-Za-z0-9_-]{11})"', page)
    return found.group(1) if found else None


MUSIC_STARTED = {"at": 0.0}  # when music was last started, so the conversation can step aside for it


def play_music(query, app="spotify"):
    """Play a song or artist, finishing the job: search, start the top result, confirm it plays.

    Spotify is the default (the user has Premium). YouTube only when asked for by name or
    for a video; a YouTube watch page starts playing by itself.
    """
    MUSIC_STARTED["at"] = time.time()
    import urllib.parse
    import webbrowser
    if app == "spotify":
        try:
            return _spotify_start(query)
        except Exception as error:
            print("Spotify play failed:", type(error).__name__)
            return {"ok": False, "message": f"I opened Spotify for {query}, but I couldn't start it playing. "
                                            "Tap the top result and it will play."}
    try:
        video = _first_youtube_video(query + " official audio")
    except Exception:
        video = None
    if not video:
        webbrowser.open("https://www.youtube.com/results?search_query=" + urllib.parse.quote_plus(query))
        return {"ok": True, "message": "I opened YouTube results for it. Pick one to play."}
    webbrowser.open("https://www.youtube.com/watch?v=" + video)
    return {"ok": True, "message": f"Playing {query} on YouTube."}


# Spotify window furniture that is never a search result, however well it scores.
_SPOTIFY_CHROME = {"home", "search", "your library", "create playlist", "back", "forward",
                   "minimise", "minimize", "maximise", "maximize", "close", "restore down",
                   "spotify premium", "install app", "what's new", "friend activity", "settings",
                   "now playing", "queue", "connect to a device", "mute", "unmute"}


def _spotify_elements():
    """Clickable elements of the foreground (Spotify) window: (number, name, kind, x, y)."""
    import screen
    result = screen.read_screen()
    if not result.get("ok"):
        return []
    return list(screen.LAST_ELEMENTS)


def _spotify_playing(elements):
    """Spotify's play/pause toggle reads 'Pause' only while something is playing."""
    return any(name.strip().lower() == "pause" for _, name, *_ in elements)


def _spotify_start(query):
    """Open Spotify at the search for query, start the top match, and confirm playback.

    Success is only reported once the window shows the Pause toggle; otherwise the
    result is an honest failure so ATOM never claims a song is playing when it is not.
    """
    import re
    import screen
    import urllib.parse
    liked = "liked" in query.lower()
    _start("spotify:collection:tracks" if liked else "spotify:search:" + urllib.parse.quote(query))
    words = [w for w in re.findall(r"[a-z0-9']+", query.lower())
             if len(w) > 2 and w not in ("song", "songs", "music", "play", "spotify")]
    for attempt in range(3):
        time.sleep(2.5 if attempt == 0 else 1.5)
        elements = _spotify_elements()
        if not elements:
            continue
        target = None
        if liked:
            plays = [e for e in elements if e[2] == "Button" and "play" in e[1].lower()]
            target = plays[0] if plays else None
            if target:
                screen.click(str(target[0]))
        else:
            rows = []
            for pos, e in enumerate(elements):
                if e[2] not in ("ListItem", "DataItem") or e[1].lower() in _SPOTIFY_CHROME:
                    continue
                score = sum(1 for w in words if w in e[1].lower())
                rows.append((-score, pos, e))
            rows.sort(key=lambda row: (row[0], row[1]))
            if rows and (rows[0][0] < 0 or not words):
                target = rows[0][2]
                screen.click(str(target[0]), double=True)  # a track row plays on double-click
            if target is None:  # top result is an artist/playlist: use its Play button
                plays = [e for e in elements if e[2] == "Button" and e[1].strip().lower().startswith("play")]
                if plays:
                    target = plays[0]
                    screen.click(str(target[0]))
        if target is None:
            continue
        time.sleep(1.5)
        if _spotify_playing(_spotify_elements()):
            return {"ok": True, "message": f"Playing {query} on Spotify."}
    return {"ok": False, "message": f"I opened Spotify and searched for {query}, but I couldn't start it "
                                    "playing. Tap the top result and it will play."}


VK_MEDIA = {"play_pause": 0xB3, "pause": 0xB3, "play": 0xB3, "next": 0xB0, "previous": 0xB1, "stop": 0xB2}


def media_control(action):
    key = VK_MEDIA.get(action)
    if key is None:
        return {"ok": False, "message": "I can play, pause, skip or go back."}
    ctypes.windll.user32.keybd_event(key, 0, 0, 0)
    ctypes.windll.user32.keybd_event(key, 0, 2, 0)
    if action in ("play", "play_pause", "next", "previous"):
        MUSIC_STARTED["at"] = time.time()
    return {"ok": True, "message": {"next": "Skipped.", "previous": "Went back."}.get(action, "Done.")}


def open_folder(path):
    folder = _user_path(path)
    if folder is None:
        return {"ok": False, "message": "I can only open folders inside your user folder."}
    if not folder.is_dir():
        return {"ok": False, "message": f"That folder does not exist: {folder}"}
    try:
        os.startfile(str(folder))
        return {"ok": True, "message": f"Opened {folder}."}
    except OSError as error:
        return {"ok": False, "message": f"Could not open the folder: {error}"}


class _PowerStatus(ctypes.Structure):
    _fields_ = [("ACLineStatus", ctypes.c_ubyte), ("BatteryFlag", ctypes.c_ubyte),
                ("BatteryLifePercent", ctypes.c_ubyte), ("SystemStatusFlag", ctypes.c_ubyte),
                ("BatteryLifeTime", ctypes.c_ulong), ("BatteryFullLifeTime", ctypes.c_ulong)]


def get_battery_status():
    """Instant Windows API read (the old PowerShell version took several seconds)."""
    status = _PowerStatus()
    if not ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(status)):
        return {"ok": False, "message": "I couldn't read the battery."}
    if status.BatteryFlag == 128 or status.BatteryLifePercent == 255:
        return {"ok": False, "message": "No battery found. This may be a desktop PC."}
    detail = f"Battery is at {status.BatteryLifePercent}%"
    if status.ACLineStatus == 1:
        detail += " and plugged in"
    elif 0 < status.BatteryLifeTime < 86400:
        detail += f", about {status.BatteryLifeTime // 60} minutes left"
    return {"ok": True, "message": detail + "."}


def get_current_time():
    return {"ok": True, "message": datetime.now().astimezone().strftime("%A, %B %d, %Y at %I:%M %p")}


def read_clipboard():
    import win32clipboard
    try:
        win32clipboard.OpenClipboard()
        text = win32clipboard.GetClipboardData(win32clipboard.CF_UNICODETEXT)
        return {"ok": True, "message": text[:4000]}
    except Exception:
        return {"ok": False, "message": "The clipboard has no readable plain text."}
    finally:
        try:
            win32clipboard.CloseClipboard()
        except Exception:
            pass


def search_files(query, folder):
    root = _user_path(folder or "~")
    if root is None:
        return {"ok": False, "message": "I can only search inside your user folder."}
    if not root.is_dir():
        return {"ok": False, "message": "That folder does not exist."}
    matches = []
    deadline = time.time() + SEARCH_SECONDS
    try:
        for path in root.rglob("*"):
            if time.time() > deadline:
                break
            if query.lower() in path.name.lower():
                matches.append(str(path))
                if len(matches) >= 10:
                    break
    except OSError as error:
        return {"ok": False, "message": f"Could not search that folder: {error}"}
    return {"ok": True, "message": "\n".join(matches) if matches else "No matching files found."}


LAST_SCREENSHOT = {"path": None}


def take_screenshot():
    try:
        from PIL import ImageGrab
    except ImportError:
        return {"ok": False, "message": "Screenshots need Pillow. Run pip install pillow."}
    SCREENSHOT_DIR.mkdir(parents=True, exist_ok=True)
    path = SCREENSHOT_DIR / datetime.now().strftime("screenshot_%Y%m%d_%H%M%S.png")
    ImageGrab.grab(all_screens=True).save(path)
    LAST_SCREENSHOT["path"] = str(path)
    return {"ok": True, "message": f"Screenshot saved to Pictures, ATOM folder, as {path.name}."}


VK_VOLUME_MUTE, VK_VOLUME_DOWN, VK_VOLUME_UP = 0xAD, 0xAE, 0xAF


def _press(key, times):
    for _ in range(times):
        ctypes.windll.user32.keybd_event(key, 0, 0, 0)
        ctypes.windll.user32.keybd_event(key, 0, 2, 0)


def set_volume(level):
    level = max(0, min(100, int(level)))
    _press(VK_VOLUME_DOWN, 50)  # each press is 2 percent, so this reaches 0
    if level == 0:
        return {"ok": True, "message": "Volume muted."}
    _press(VK_VOLUME_UP, round(level / 2))
    return {"ok": True, "message": f"Volume set to about {level} percent."}


# ---- Actions that need a spoken "yes" -------------------------------------
# The model can only *request* these. They wait in PENDING until the user says
# yes (checked in code by fastbrain.py, not by the model), and expire after 60 s.

PENDING = {}
CONFIRM_SECONDS = 60


def _power(command):
    subprocess.Popen(command, creationflags=subprocess.CREATE_NO_WINDOW)


def _close_app(name):
    target = _match_app(name) or name.lower().strip()
    exe = {"msedge": "msedge.exe", "chrome": "chrome.exe", "code": "Code.exe", "winword": "WINWORD.EXE",
           "excel": "EXCEL.EXE", "powerpnt": "POWERPNT.EXE", "spotify:": "Spotify.exe",
           "notepad": "notepad.exe", "calc": "CalculatorApp.exe", "mspaint": "mspaint.exe"}.get(target)
    exe = exe or (target if target.endswith(".exe") else target + ".exe")
    try:
        result = subprocess.run(["taskkill", "/IM", exe, "/F"], capture_output=True, text=True,
                                creationflags=subprocess.CREATE_NO_WINDOW, timeout=15)
    except subprocess.TimeoutExpired:
        return {"ok": False, "message": f"Closing {name} timed out."}
    if result.returncode != 0:
        return {"ok": False, "message": f"{name} doesn't seem to be running."}
    return {"ok": True, "message": f"Closed {name}."}


def _recycle(path):
    file = _user_path(path)
    if file is None or not file.exists():
        return {"ok": False, "message": "I can't find that file in your user folder."}
    script = ("Add-Type -AssemblyName Microsoft.VisualBasic; "
              "$p = $env:ATOM_TARGET; "
              "if ((Get-Item -LiteralPath $p).PSIsContainer) "
              "{ [Microsoft.VisualBasic.FileIO.FileSystem]::DeleteDirectory($p, 'OnlyErrorDialogs', 'SendToRecycleBin') } "
              "else { [Microsoft.VisualBasic.FileIO.FileSystem]::DeleteFile($p, 'OnlyErrorDialogs', 'SendToRecycleBin') }")
    env = dict(os.environ, ATOM_TARGET=str(file))
    try:
        result = subprocess.run(["powershell", "-NoProfile", "-Command", script], env=env,
                                capture_output=True, text=True, creationflags=subprocess.CREATE_NO_WINDOW,
                                timeout=15)
    except subprocess.TimeoutExpired:
        return {"ok": False, "message": "Deleting that timed out."}
    if result.returncode != 0:
        return {"ok": False, "message": "I couldn't delete it."}
    return {"ok": True, "message": f"Moved {file.name} to the Recycle Bin."}


RISKY_ACTIONS = {
    "shutdown": ("shut down the computer", lambda arg: _power(["shutdown", "/s", "/t", "5"])
                 or {"ok": True, "message": "Shutting down in 5 seconds."}),
    "restart": ("restart the computer", lambda arg: _power(["shutdown", "/r", "/t", "5"])
                or {"ok": True, "message": "Restarting in 5 seconds."}),
    "sleep": ("put the computer to sleep", lambda arg: _power(["rundll32.exe", "powrprof.dll,SetSuspendState", "0,1,0"])
              or {"ok": True, "message": "Going to sleep."}),
    "close_app": ("close {arg}", _close_app),
    "delete_file": ("move {arg} to the Recycle Bin", _recycle),
}


def request_action(action, target=""):
    if action not in RISKY_ACTIONS:
        return {"ok": False, "message": f"I can't do {action}."}
    if action in {"close_app", "delete_file"} and not target:
        return {"ok": False, "message": "Tell me which one."}
    if action == "delete_file":
        file = _user_path(target)
        if file is None or not file.exists():
            found = search_files(Path(target).name, "~")["message"].splitlines()
            if len(found) == 1 and found[0] != "No matching files found.":
                target = found[0]
            else:
                return {"ok": False, "message": "I couldn't find exactly one file with that name."}
    label = RISKY_ACTIONS[action][0].format(arg=target)
    PENDING.clear()
    PENDING.update({"action": action, "target": target, "label": label, "at": time.time()})
    return {"ok": True, "needs_confirmation": True,
            "message": f"Should I {label}? Say yes to confirm."}


def hold_for_yes(label, run):
    """Park any risky step until the user says yes."""
    PENDING.clear()
    PENDING.update({"label": label, "run": run, "at": time.time()})
    return {"ok": True, "needs_confirmation": True, "message": f"Should I {label}? Say yes to confirm."}


def confirm_pending():
    """Run the waiting action. Called by fastbrain only after the user says yes."""
    if not PENDING or time.time() - PENDING["at"] > CONFIRM_SECONDS:
        PENDING.clear()
        return None
    job = dict(PENDING)
    PENDING.clear()
    print("Confirmed by voice:", job["label"])
    if "run" in job:
        return job["run"]()
    return RISKY_ACTIONS[job["action"]][1](job["target"])


def cancel_pending():
    had = bool(PENDING)
    PENDING.clear()
    return had


def run_tool(name, arguments):
    handlers = {
        "open_application": lambda: open_application(arguments["name"]),
        "open_folder": lambda: open_folder(arguments["path"]),
        "get_battery_status": get_battery_status,
        "get_current_time": get_current_time,
        "read_clipboard": read_clipboard,
        "search_files": lambda: search_files(arguments["query"], arguments.get("folder", "~")),
        "take_screenshot": take_screenshot,
        "open_website": lambda: open_website(arguments.get("site"), arguments.get("search")),
        "set_volume": lambda: set_volume(arguments["level"]),
        "read_screen": lambda: _screen("read_screen")(),
        "look_at_screen": lambda: _screen("look_at_screen")(arguments.get("question", "Describe what is on the screen.")),
        "click": lambda: _screen("click")(arguments["target"], arguments.get("double", False), arguments.get("right", False)),
        "type_text": lambda: _screen("type_text")(arguments["text"], arguments.get("press_enter", False)),
        "press_keys": lambda: _screen("press_keys")(arguments["keys"]),
        "scroll": lambda: _screen("scroll")(arguments["direction"], arguments.get("amount", 5)),
        "play_music": lambda: play_music(arguments["query"], arguments.get("app", "spotify")),
        "media_control": lambda: media_control(arguments["action"]),
        "request_action": lambda: request_action(arguments["action"], arguments.get("target", "")),
        "remember_preference": lambda: remember(arguments["key"], arguments["value"]),
        "forget_preference": lambda: forget(arguments["key"]),
        "teach_correction": lambda: corrections.teach(arguments["wrong"], arguments["right"]),
        "forget_correction": lambda: corrections.forget(arguments["wrong"]),
        "get_weather": lambda: __import__("webtools").get_weather(arguments.get("city")),
        "get_news": lambda: __import__("webtools").get_news(arguments.get("topic"), arguments.get("count", 5)),
        "web_search": lambda: __import__("webtools").web_search(arguments["query"]),
        "set_reminder": lambda: __import__("reminders").set_reminder(arguments["text"], arguments.get("minutes"), arguments.get("at"), arguments.get("app")),
        "list_reminders": lambda: __import__("reminders").list_reminders(),
        "cancel_reminder": lambda: __import__("reminders").cancel_reminder(arguments["which"]),
        "reply_message": lambda: reply_message(arguments["text"], arguments.get("contact", "")),
        "save_contact": lambda: __import__("whatsapp").save_contact(arguments["name"], arguments["phone"]),
        "read_missed_notifications": lambda: __import__("notifications").read_missed(arguments.get("count", 5)),
        "check_email": lambda: __import__("gmail_tools").check_email(arguments.get("count", 5), arguments.get("unread_only", True)),
        "read_email": lambda: __import__("gmail_tools").read_email(arguments["number"]),
        "reply_email": lambda: __import__("gmail_tools").reply_email(arguments["number"], arguments["text"]),
        "send_email": lambda: __import__("gmail_tools").send_email(arguments["to"], arguments["subject"], arguments["body"]),
        "gmail_status": lambda: __import__("gmail_tools").gmail_status(),
        "obs_status": lambda: __import__("obs_tools").obs_status(),
        "obs_control": lambda: __import__("obs_tools").obs_control(arguments["action"], arguments.get("scene", "")),
        "record_demo": lambda: __import__("director").record_episode(arguments["name"]),
        "run_routine": lambda: __import__("routines").run_routine(arguments["name"]),
        "morning_brief": lambda: __import__("brief").morning_brief(),
        "creator_mode": lambda: __import__("creator").creator_mode(arguments.get("scene", "")),
        "note_idea": lambda: __import__("creator").note_idea(arguments["text"]),
        "read_ideas": lambda: __import__("creator").read_ideas(arguments.get("count", 5)),
        "read_comments": lambda: __import__("creator").read_comments(arguments.get("count", 3)),
        "health_check": lambda: __import__("health").health_check(),
        "self_update": lambda: __import__("health").self_update(),
        "send_to_phone": lambda: __import__("phonebridge").send_to_phone(arguments.get("name", "")),
        "pc_status": lambda: __import__("phonebridge").pc_status(),
        "organiser": lambda: {"start": lambda: __import__("organiser").start_organiser(),
                              "stop": lambda: __import__("organiser").stop_organiser(),
                              "status": lambda: __import__("organiser").organiser_status()}[arguments["action"]](),
        "cleanup_report": lambda: __import__("cleanup").cleanup_report(),
        "set_weekly_cleanup": lambda: __import__("cleanup").set_weekly_cleanup(arguments["on"]),
        "explain_screen_error": lambda: __import__("screenhelp").explain_screen_error(),
        "meeting_mode": lambda: (lambda m: m.start_meeting() if arguments["action"] == "start" else m.stop_meeting())(__import__("meeting")),
        "clipboard_history": lambda: (lambda c: {"start": c.start_history, "stop": c.stop_history}.get(
            arguments["action"], lambda: c.recall_clipboard(arguments.get("query", "")))())(__import__("clipbrain")),
        "set_do_not_disturb": lambda: __import__("routines").set_dnd(arguments["on"]),
        "show_panels": lambda: __import__("ui_bridge").show_panels(arguments.get("open") or [], arguments.get("close") or []),
    }
    if name not in handlers:
        return {"ok": False, "message": f"Tool {name} is not available."}
    try:
        return handlers[name]()
    except (KeyError, TypeError, ValueError) as error:
        return {"ok": False, "message": f"Invalid tool request: {error}"}
    except ImportError as error:
        return {"ok": False, "message": f"{name} needs a package that isn't installed: {error.name}. Run pip install -r requirements.txt."}
    except RuntimeError as error:
        return {"ok": False, "message": str(error)[:200]}
    except Exception as error:  # a broken tool must never crash ATOM
        return {"ok": False, "message": f"{name} failed: {type(error).__name__}: {str(error)[:150]}"}
