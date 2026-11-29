"""ATOM's brain chain: if one AI is rate-limited or down, the next one answers.

Order: Gemini -> Groq -> Cerebras -> OpenRouter (Gemini first, per the user's choice on 2026-11-29). A provider is used only when its key exists
(environment variable or a key file beside atom.py). All key files are git-ignored.
Change a model with ATOM_<NAME>_MODEL, e.g. ATOM_GEMINI_MODEL.
Groq's main model is openai/gpt-oss-120b. (llama-3.3-70b-versatile was retired by
Groq on 2026-08-16 and answers 404; gpt-oss-120b is Groq's named replacement.)
If it errors or is rate-limited, Groq is retried once with ATOM_GROQ_FALLBACK_MODEL
(default openai/gpt-oss-20b) before the chain moves on, so one bad model never
ends the chat.
"""

import json
import os
import time
import urllib.error
import urllib.request
from pathlib import Path
from types import SimpleNamespace

HERE = Path(__file__).parent

PROVIDERS = [
    {"name": "gemini", "env": "GEMINI_API_KEY", "file": "gemini_key.txt",
     "url": "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions",
     "model": os.getenv("ATOM_GEMINI_MODEL", "gemini-2.5-flash"),
     "fallback_model": os.getenv("ATOM_GEMINI_FALLBACK_MODEL", "gemini-flash-lite-latest"), "extra": {}},
    {"name": "groq", "env": "GROQ_API_KEY", "file": "groq_key.txt",
     "url": "https://api.groq.com/openai/v1/chat/completions",
     "model": os.getenv("ATOM_GROQ_MODEL", "openai/gpt-oss-120b"),
     "fallback_model": os.getenv("ATOM_GROQ_FALLBACK_MODEL", "openai/gpt-oss-20b"),
     "extra": {"reasoning_effort": "low", "parallel_tool_calls": False}},
    {"name": "cerebras", "env": "CEREBRAS_API_KEY", "file": "cerebras_key.txt",
     "url": "https://api.cerebras.ai/v1/chat/completions",
     "model": os.getenv("ATOM_CEREBRAS_MODEL", "gpt-oss-120b"), "extra": {}},
    {"name": "openrouter", "env": "OPENROUTER_API_KEY", "file": "openrouter_key.txt",
     "url": "https://openrouter.ai/api/v1/chat/completions",
     "model": os.getenv("ATOM_OPENROUTER_MODEL", "openai/gpt-oss-20b:free"),
     "fallback_model": os.getenv("ATOM_OPENROUTER_FALLBACK_MODEL", "openai/gpt-oss-20b"), "extra": {}},
]
_resting = {}          # provider name -> time it may be tried again
LAST = {"name": ""}    # which brain answered last (shown on the HUD)


class AllBrainsDown(Exception):
    pass


class Offline(ConnectionError):
    pass


def _key(provider):
    key = os.environ.get(provider["env"])
    path = HERE / provider["file"]
    if not key and path.exists():
        key = path.read_text(encoding="utf-8").strip()
    return key


def available():
    return [p["name"] for p in PROVIDERS if _key(p)]


def _wrap(message):
    calls = []
    for call in message.get("tool_calls") or []:
        function = call.get("function", {})
        arguments = function.get("arguments") or "{}"
        if not isinstance(arguments, str):
            arguments = json.dumps(arguments)
        calls.append(SimpleNamespace(id=call.get("id") or ("call_%d" % len(calls)),
                                     function=SimpleNamespace(name=function.get("name", ""), arguments=arguments)))
    return SimpleNamespace(content=message.get("content") or "", tool_calls=calls or None)


def _models(provider):
    """Models to try for one provider: its main model, then its fallback if it has one."""
    models = [provider["model"]]
    fallback = provider.get("fallback_model")
    if fallback and fallback not in models:
        models.append(fallback)
    return models


def _extra_for(provider, model):
    """Request extras that fit this model; reasoning_effort is a gpt-oss-only knob."""
    extra = dict(provider.get("extra") or {})
    if not model.startswith("openai/gpt-oss"):
        extra.pop("reasoning_effort", None)
    return extra


def chat(messages, tools=None, tool_choice="auto", max_tokens=400):
    """Return the first answer from the chain, as an object with .content and .tool_calls."""
    offline_count = 0
    tried = 0
    for provider in PROVIDERS:
        key = _key(provider)
        if not key or _resting.get(provider["name"], 0) > time.time():
            continue
        tried += 1
        models = _models(provider)
        for index, model in enumerate(models):
            last_model = index == len(models) - 1
            extra = _extra_for(provider, model)
            body = {"model": model, "messages": messages, "max_tokens": max_tokens}
            if tools:
                body["tools"] = tools
                body["tool_choice"] = tool_choice
                body.update(extra)
            elif "reasoning_effort" in extra:
                body["reasoning_effort"] = extra["reasoning_effort"]
            request = urllib.request.Request(provider["url"], data=json.dumps(body).encode("utf-8"), headers={
                "Authorization": "Bearer " + key, "Content-Type": "application/json", "User-Agent": "ATOM"})
            try:
                with urllib.request.urlopen(request, timeout=25) as response:
                    data = json.loads(response.read().decode("utf-8"))
                LAST["name"] = provider["name"]
                return _wrap(data["choices"][0]["message"])
            except urllib.error.HTTPError as error:
                detail = error.read().decode("utf-8", "ignore")[:200]
                print(f"Brain {provider['name']} ({model}) HTTP {error.code}: {detail}")
                if error.code in (401, 403):
                    _resting[provider["name"]] = time.time() + 3600  # bad key: stop trying for an hour
                    break  # the fallback model shares this key, so it would fail too
                if not last_model:
                    continue  # try this provider's fallback model before moving on
                if error.code == 429:
                    _resting[provider["name"]] = time.time() + 60
            except (urllib.error.URLError, TimeoutError, OSError) as error:
                print(f"Brain {provider['name']} unreachable: {type(error).__name__}")
                offline_count += 1
                break  # same host: the fallback model would not get through either
            except (KeyError, IndexError, ValueError) as error:
                print(f"Brain {provider['name']} ({model}) odd reply: {type(error).__name__}")
                if not last_model:
                    continue
    if tried and offline_count == tried:
        raise Offline("No internet")
    if not tried:
        raise AllBrainsDown("No brain keys, or all are resting after rate limits.")
    raise AllBrainsDown("Every brain failed.")
