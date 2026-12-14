"""Asking Gemini for JSON answers, with Groq as an automatic backup when Gemini is busy."""

import json
import re
import urllib.error
import urllib.parse
import urllib.request

from fastapi import HTTPException

from .config import GEMINI_MODEL, GROQ_MODEL
from .keys import gemini_key, groq_key

GROQ_URL = "https://api.groq.com/openai/v1"

GROQ_HEADERS = {"User-Agent": "RecipesSaver/1.0"}

# Gemini errors that mean "busy right now", not "your request is wrong": then Groq takes over
BUSY = re.compile(
    r"demand|overload|unavailable|try again|exhaust|quota|rate.?limit|429|500|502|503|504|internal|"
    r"deadline|timed? ?out|could not reach|didn't answer|empty or unreadable",
    re.I,
)


def json_schema(s):
    """Gemini's schema ("OBJECT", "STRING"...) as standard JSON Schema, for Groq."""
    if isinstance(s, dict):
        out = {}
        for k, v in s.items():
            if k == "type":
                out[k] = str(v).lower()
            elif k == "nullable":
                continue
            elif k == "properties":
                out[k] = {n: json_schema(x) for n, x in v.items()}
            else:
                out[k] = json_schema(v)
        if s.get("nullable") and "type" in out:
            out["type"] = [out["type"], "null"]
        return out
    if isinstance(s, list):
        return [json_schema(x) for x in s]
    return s


def ask_groq(prompt, schema):
    """The same question to Groq (free backup). Returns the JSON answer or raises HTTPException."""
    key = groq_key()
    body = {
        "model": GROQ_MODEL,
        "temperature": 0.1,
        "reasoning_effort": "low",
        "response_format": {"type": "json_object"},
        "messages": [
            {
                "role": "system",
                "content": "Answer with only one JSON object that follows this JSON "
                "schema exactly:\n" + json.dumps(json_schema(schema)),
            },
            {"role": "user", "content": prompt},
        ],
    }

    def call(b):
        req = urllib.request.Request(
            f"{GROQ_URL}/chat/completions",
            data=json.dumps(b).encode(),
            method="POST",
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {key}", **GROQ_HEADERS},
        )
        with urllib.request.urlopen(req, timeout=120) as resp:
            return json.load(resp)

    try:
        try:
            answer = call(body)
        except urllib.error.HTTPError as e:
            if e.code != 400:
                raise
            body.pop("reasoning_effort", None)  # a model that doesn't take that setting
            answer = call(body)
        text = answer["choices"][0]["message"]["content"] or ""
        return json.loads(text[text.index("{") : text.rindex("}") + 1])
    except urllib.error.HTTPError as e:
        raw = e.read().decode(errors="replace")
        try:
            raw = json.loads(raw)["error"]["message"]
        except Exception:
            pass
        raise HTTPException(502, f"Groq ({GROQ_MODEL}) said: {str(raw)[:300]}")
    except (urllib.error.URLError, TimeoutError) as e:
        raise HTTPException(502, f"Could not reach Groq: {getattr(e, 'reason', e)}")
    except (KeyError, IndexError, ValueError):
        raise HTTPException(502, "Groq gave an empty or unreadable answer. Try again.")


def ask_gemini(prompt, schema, video_url=None, search=False):
    """Asks Gemini for JSON; if Gemini is busy (or has no key) and a Groq key is saved, Groq answers instead.
    Watching a video and Google search only work with Gemini."""
    can_groq = not video_url and not search and bool(groq_key())
    if not gemini_key() and can_groq:
        print("[AI] no Gemini key: asking Groq")
        return ask_groq(prompt, schema)
    try:
        return ask_gemini_only(prompt, schema, video_url, search)
    except HTTPException as e:
        if not (can_groq and e.status_code >= 500 and BUSY.search(str(e.detail))):
            raise
        print(f"[AI] Gemini busy ({str(e.detail)[:120]}): asking Groq instead")
        try:
            return ask_groq(prompt, schema)
        except HTTPException as g:
            raise HTTPException(502, f"{e.detail} — and the backup failed too: {g.detail}")


def ask_gemini_only(prompt, schema, video_url=None, search=False):
    """Asks Gemini for JSON. With search=True Gemini may search Google first (then the JSON comes as text)."""
    key = gemini_key()
    if not key:
        raise HTTPException(400, "No Gemini API key yet. Add it under Settings (top right).")
    parts = [{"text": prompt}]
    config = (
        {"temperature": 0.2}
        if search
        else {"responseMimeType": "application/json", "responseSchema": schema, "temperature": 0.1}
    )
    if video_url:
        # Gemini fetches public YouTube videos itself; low resolution is plenty to read a recipe
        parts.insert(0, {"file_data": {"file_uri": video_url}})
        config["mediaResolution"] = "MEDIA_RESOLUTION_LOW"

    def call(cfg):
        body = {"contents": [{"role": "user", "parts": parts}], "generationConfig": cfg}
        if search:
            body["tools"] = [{"google_search": {}}]
        req = urllib.request.Request(
            f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_MODEL}:generateContent",
            data=json.dumps(body).encode(),
            method="POST",
            headers={"Content-Type": "application/json", "x-goog-api-key": key},
        )
        with urllib.request.urlopen(req, timeout=240 if video_url or search else 90) as resp:
            return json.load(resp)

    def message(e):
        raw = e.read().decode(errors="replace")
        try:
            return json.loads(raw)["error"]["message"]
        except Exception:
            return raw[:300] or str(e)

    try:
        try:
            answer = call(config)
        except urllib.error.HTTPError as e:
            msg = message(e)
            if not (video_url and e.code == 400 and "resolution" in msg.lower()):
                raise HTTPException(502, f"Gemini ({GEMINI_MODEL}) said: {msg}")
            config.pop("mediaResolution")  # model doesn't take the setting: use the default
            answer = call(config)
    except urllib.error.HTTPError as e:
        raise HTTPException(502, f"Gemini ({GEMINI_MODEL}) said: {message(e)}")
    except urllib.error.URLError as e:
        raise HTTPException(502, f"Could not reach Gemini: {e.reason}")
    except TimeoutError:
        raise HTTPException(504, "Gemini didn't answer in time.")
    try:
        text = "".join(p.get("text", "") for p in answer["candidates"][0]["content"]["parts"])
        if search:  # take the JSON object out of the text answer
            text = text[text.index("{") : text.rindex("}") + 1]
        return json.loads(text)
    except (KeyError, IndexError, ValueError):
        if search:  # show in the console window what came back, to see why
            print("[Gemini search] unreadable answer:", json.dumps(answer)[:400])
        raise HTTPException(502, "Gemini gave an empty or unreadable answer. Try again.")
