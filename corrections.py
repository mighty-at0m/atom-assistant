"""Words ATOM has learned from the user's corrections.

When the user teaches ATOM a word ("when I say X I mean Y", "that's not X, it's Y"),
the pair is saved here. Every transcript then has X swapped for Y before the brain
sees it, and the right words are fed to Whisper as a hint prompt so it hears them
first time more often. Local only, like memory.py; corrections.json is personal
data and is git-ignored.
"""

import json
import re
from pathlib import Path

CORRECTIONS_FILE = Path(__file__).with_name("corrections.json")
CONTACTS_FILE = Path(__file__).with_name("contacts.json")
MAX_HINT_TERMS = 25  # Whisper only reads a short prompt; keep the list tight


def _load():
    try:
        data = json.loads(CORRECTIONS_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def _save(data):
    CORRECTIONS_FILE.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def teach(wrong, right):
    wrong, right = wrong.strip(), right.strip()
    if not wrong or not right or wrong == right:
        return {"ok": False, "message": "Tell me the word I heard and the word you meant."}
    data = _load()
    data[wrong.lower()] = right
    _save(data)
    return {"ok": True, "message": f"Learned it: when you say {wrong}, I'll hear {right}."}


def forget(wrong):
    data = _load()
    if data.pop(wrong.strip().lower(), None) is None:
        return {"ok": False, "message": f"I haven't learned a correction for {wrong}."}
    _save(data)
    return {"ok": True, "message": f"Forgot the correction for {wrong}."}


def apply(text):
    """Swap every learned wrong word or phrase in a transcript for the right one.

    Whole phrases only, matched without case; the correction keeps the casing the
    user taught. Longest phrases first, so "burner boy" wins over "burner".
    """
    if not text:
        return text
    for wrong, right in sorted(_load().items(), key=lambda pair: -len(pair[0])):
        pattern = re.compile(r"(?<!\w)" + re.escape(wrong) + r"(?!\w)", re.IGNORECASE)
        text = pattern.sub(lambda _match: right, text)
    return text


def _contact_names():
    try:
        data = json.loads(CONTACTS_FILE.read_text(encoding="utf-8"))
        return list(data) if isinstance(data, dict) else []
    except (FileNotFoundError, json.JSONDecodeError):
        return []


def hint_prompt():
    """A short Whisper prompt naming the words ATOM should listen for.

    Whisper treats the prompt as nearby text, so listing the user's own words —
    correction targets first, then contact names — makes it far more likely to
    spell them right. Capped, because Whisper only reads a short prompt.
    """
    seen, terms = set(), []
    for term in list(_load().values()) + _contact_names():
        term = str(term).strip()
        if term and term.lower() not in seen:
            seen.add(term.lower())
            terms.append(term)
    terms = terms[:MAX_HINT_TERMS]
    return "Words I say often: " + ", ".join(terms) + "." if terms else ""


_TEACH_PATTERNS = [
    re.compile(r"^(?:please\s+)?when(?:ever)?\s+i\s+say\s+(.+?)\s*,?\s+i\s+mean\s+(.+?)\s*[.!?]*$",
               re.IGNORECASE),
    re.compile(r"^(?:no,?\s+)?(?:that'?s|that\s+is)\s+not\s+(.+?)\s*,?\s+(?:it'?s|it\s+is)\s+(.+?)\s*[.!?]*$",
               re.IGNORECASE),
]


def parse_teach(text):
    """Hear a spoken correction. Returns (wrong, right), or None if it isn't one."""
    said = " ".join((text or "").split())
    for pattern in _TEACH_PATTERNS:
        match = pattern.match(said)
        if match:
            wrong, right = (group.strip(" \"'") for group in match.groups())
            if wrong and right and wrong != right \
                    and len(wrong) <= 60 and len(right) <= 60:
                return wrong, right
    return None
