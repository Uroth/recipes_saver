"""Saving choices from the settings menu and page controls."""

import json
import urllib.error
import urllib.parse
import urllib.request

from fastapi import APIRouter, Body, HTTPException, Request
from fastapi.responses import PlainTextResponse

from ..ai import GROQ_HEADERS, GROQ_URL
from ..config import GEMINI_MODEL
from ..db import db, put_setting
from ..keys import groq_mask, key_mask, remove_secret, store_secret
from ..nutrition import LOOKUP_MODES
from ..prefs import (
    DEFAULT_THEME,
    HEX_COLOR,
    MACRO_VIEWS,
    PER_ROW,
    QUALITIES,
    SHOW_AUTO,
    SHOW_ROWS,
    UNIT_MODES,
    grid_settings,
    theme_css,
    video_quality,
)
from ..ui import LAYOUTS, clean_layout

router = APIRouter()


@router.post("/settings/grid")
def set_grid(per_row: str = Body("4"), show: int = Body(4)):
    per_row = per_row if per_row in PER_ROW else "4"
    old_per_row, _ = grid_settings()
    if show:
        if per_row == "auto" and show not in SHOW_AUTO:  # rows -> a similar count
            show = min(SHOW_AUTO, key=lambda c: abs(c - show * (4 if old_per_row == "auto" else int(old_per_row))))
        elif per_row != "auto" and show not in SHOW_ROWS:  # count -> a similar number of rows
            show = min(SHOW_ROWS, key=lambda r: abs(r * int(per_row) - show))
    put_setting("home_per_row", per_row)
    put_setting("home_show", str(show))
    return {"per_row": per_row, "show": show}


@router.post("/settings/units")
def set_units(units: str = Body(..., embed=True)):
    if units not in dict(UNIT_MODES):
        raise HTTPException(400, "Choose original, metric or imperial.")
    put_setting("units", units)
    return {"units": units}


@router.get("/theme.css")
def theme_preview(color: str = DEFAULT_THEME):
    if not HEX_COLOR.fullmatch(color):
        raise HTTPException(400, "Use a colour like #2f6b3c")
    return PlainTextResponse(theme_css(color.lower()), media_type="text/css")


@router.post("/settings/theme")
def set_theme(color: str = Body(..., embed=True)):
    if not HEX_COLOR.fullmatch(color):
        raise HTTPException(400, "Use a colour like #2f6b3c")
    put_setting("theme_color", color.lower())
    return {"color": color.lower()}


@router.get("/settings/state")
def settings_state():
    return {"quality": video_quality(), "key": key_mask()}


@router.post("/settings/video-quality")
def set_video_quality(quality: int = Body(..., embed=True)):
    if quality not in QUALITIES:
        raise HTTPException(400, "Choose 480, 720 or 1080.")
    put_setting("video_quality", str(quality))
    return {"quality": quality}


@router.post("/settings/api-key")
def set_api_key(key: str = Body(..., embed=True)):
    key = key.strip()
    if not key:
        raise HTTPException(400, "Paste the key first.")
    if len(key) < 20 or any(c.isspace() for c in key):
        raise HTTPException(400, "That doesn't look like an API key.")
    note = ""
    try:  # ask Google whether the key works with the chosen model
        req = urllib.request.Request(
            f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_MODEL}", headers={"x-goog-api-key": key}
        )
        urllib.request.urlopen(req, timeout=15).close()
    except urllib.error.HTTPError as e:
        if e.code in (400, 401, 403):
            raise HTTPException(400, "Google says this key doesn't work. Check that you copied all of it.")
        note = "Saved, but Google could not confirm the key right now."
    except urllib.error.URLError:
        note = "Saved, but there is no internet connection to check the key."
    try:
        store_secret("gemini_api_key", key)
    except OSError as e:
        raise HTTPException(500, str(e))
    return {"mask": key_mask(), "note": note}


@router.post("/settings/groq-key")
def set_groq_key(key: str = Body(..., embed=True)):
    key = key.strip()
    if not key:
        raise HTTPException(400, "Paste the key first.")
    if len(key) < 20 or any(c.isspace() for c in key):
        raise HTTPException(400, "That doesn't look like an API key.")
    note = ""
    try:  # ask Groq whether the key works
        req = urllib.request.Request(f"{GROQ_URL}/models", headers={"Authorization": f"Bearer {key}", **GROQ_HEADERS})
        urllib.request.urlopen(req, timeout=15).close()
    except urllib.error.HTTPError as e:
        if e.code in (400, 401, 403):
            raise HTTPException(400, "Groq says this key doesn't work. Check that you copied all of it.")
        note = "Saved, but Groq could not confirm the key right now."
    except (urllib.error.URLError, TimeoutError):
        note = "Saved, but Groq could not be reached to check the key."
    try:
        store_secret("groq_api_key", key)
    except OSError as e:
        raise HTTPException(500, str(e))
    return {"mask": groq_mask(), "note": note}


@router.post("/settings/groq-key/remove")
def remove_groq_key():
    remove_secret("groq_api_key")
    return {}


@router.post("/settings/api-key/remove")
def remove_api_key():
    remove_secret("gemini_api_key")
    return {}


@router.post("/settings/layout/{which}")
async def save_layout(which: str, request: Request):
    if which not in LAYOUTS:
        raise HTTPException(404, "Unknown page")
    layout = clean_layout(await request.json(), which)
    with db() as con:
        con.execute("INSERT OR REPLACE INTO setting VALUES(?, ?)", (which + "_layout", json.dumps(layout)))
    return layout


@router.post("/settings/lookup-source")
def set_lookup_source(source: str = Body(..., embed=True)):
    if source not in LOOKUP_MODES:
        raise HTTPException(400, "Unknown source.")
    put_setting("lookup_source", source)
    return {"ok": True}


@router.post("/settings/macro-view")
def set_macro_view(view: str = Body(..., embed=True)):
    if view not in dict(MACRO_VIEWS):
        raise HTTPException(400, "Choose 100g, portion or total.")
    put_setting("macro_view", view)
    return {"view": view}
