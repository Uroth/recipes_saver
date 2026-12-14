"""The page frame (header, settings menu) and the movable panel layouts."""

import json
from html import escape
from pathlib import Path

from fastapi.responses import HTMLResponse

from .keys import groq_mask, key_mask
from .prefs import QUALITIES, THEMES, theme_color, theme_css, video_quality

STATIC_DIR = Path(__file__).parent / "static"
_versions = {}


def asset(name):
    """URL of a file in static/, with a version number so browsers load the new one after an update."""
    if name not in _versions:
        try:
            _versions[name] = int((STATIC_DIR / name).stat().st_mtime)
        except OSError:
            _versions[name] = 0
    return f"/static/{name}?v={_versions[name]}"


def script(name):
    return f'<script src="{asset(name)}"></script>'


CSS = f'<link rel="stylesheet" href="{asset("style.css")}">'
SETTINGS_JS, FACET_JS, UNITS_JS, LAYOUT_JS = (
    script("settings.js"),
    script("facet.js"),
    script("units.js"),
    script("layout.js"),
)
PARSE_JS, DETECT_JS, MACROS_JS = script("parse.js"), script("detect.js"), script("macros.js")


def page(title, body):
    mask, quality, theme = key_mask(), video_quality(), theme_color()
    gmask = groq_mask()
    swatches = "".join(
        f'<button type="button" class="swatch{" sel" if c == theme else ""}" data-color="{c}" '
        f'title="{n}" aria-label="{n}" style="background:{c}"></button>'
        for n, c in THEMES
    )
    return HTMLResponse(
        f'<!doctype html><html lang="en"><meta charset="utf-8">'
        f'<meta name="viewport" content="width=device-width,initial-scale=1">'
        f'<title>{escape(title)}</title>{CSS}<style id="themeVars">{theme_css(theme)}</style>'
        f"<link rel='icon' href='data:image/svg+xml,<svg xmlns=%22http://www.w3.org/2000/svg%22 viewBox=%220 0 100 100%22><text y=%22.9em%22 font-size=%2290%22>🍳</text></svg>'>"
        f'<header><a class="brand" href="/">My recipes</a><nav><a class="button" href="/new">New recipe</a>'
        f'<details class="settings"><summary>Settings</summary><div>'
        f'<label class="set first">Video download quality<select id="quality">'
        + "".join(f'<option value="{q}"{" selected" if q == quality else ""}>{q}p</option>' for q in QUALITIES)
        + "</select></label>"
        f'<div class="set"><b>Gemini API key</b><p id="keyState" class="hint">'
        f"{escape(mask or '')}{' saved ✔' if mask else 'Not set yet'}</p>"
        f'<input type="password" id="keyInput" placeholder="Paste a new key" autocomplete="off">'
        f'<p style="margin:.4rem 0 0"><button type="button" id="keySave">Save key</button> '
        f'<button type="button" class="danger" id="keyRemove"{"" if mask else " hidden"}>Remove</button></p>'
        f'<p id="keyMsg" class="hint"></p><a href="https://aistudio.google.com/apikey" target="_blank" '
        f'rel="noopener">Get a free key from Google AI Studio</a></div>'
        f'<div class="set"><b>Groq API key</b> <span class="hint">(backup when Gemini is busy)</span>'
        f'<p id="gqState" class="hint">{escape(gmask or "")}{" saved ✔" if gmask else "Not set (optional)"}</p>'
        f'<input type="password" id="gqInput" placeholder="Paste a Groq key" autocomplete="off">'
        f'<p style="margin:.4rem 0 0"><button type="button" id="gqSave">Save key</button> '
        f'<button type="button" class="danger" id="gqRemove"{"" if gmask else " hidden"}>Remove</button></p>'
        f'<p id="gqMsg" class="hint"></p><a href="https://console.groq.com/keys" target="_blank" '
        f'rel="noopener">Get a free key from Groq</a></div>'
        f'<div class="set"><b>Colors</b><div class="swatches">{swatches}</div>'
        f'<button type="button" id="customBtn">Custom color…</button>'
        f'<div id="picker" hidden data-saved="{theme}"><div class="pk">'
        f'<canvas id="pkSV" width="170" height="150" aria-label="Saturation and brightness"></canvas>'
        f'<canvas id="pkHue" width="16" height="150" aria-label="Hue"></canvas>'
        f'<div class="pkf"><div class="prev" id="pkPrev"></div>'
        f'<span>H</span><input id="pkH" inputmode="numeric"><span>°</span>'
        f'<span>S</span><input id="pkS" inputmode="numeric"><span>%</span>'
        f'<span>B</span><input id="pkB" inputmode="numeric"><span>%</span>'
        f'<span>R</span><input id="pkR" inputmode="numeric"><span></span>'
        f'<span>G</span><input id="pkG" inputmode="numeric"><span></span>'
        f'<span>B</span><input id="pkBl" inputmode="numeric"><span></span>'
        f'<input class="hex" id="pkHex" maxlength="7"></div></div>'
        f'<p style="margin:.5rem 0 0"><button type="button" id="pkUse">Use this color</button> '
        f'<button type="button" class="danger" id="pkCancel">Cancel</button></p></div></div>'
        f'<p style="margin:.6rem 0 0"><a href="/categories">Edit meal categories</a><br>'
        f'<a href="/ingredients">Ingredients and their macros</a><br>'
        f'<a href="/food-databases">Food databases</a></p></div></details></nav></header>'
        f"<main>{body}</main>{SETTINGS_JS}</html>"
    )


LAYOUTS = {
    "recipe": {
        "keys": ("video", "ingredients", "instructions", "macros"),
        "default": [{"width": 1, "panels": ["video", "ingredients", "instructions", "macros"]}],
        "presets": {
            "video-left": (
                "Video | Ingredients + Instructions",
                [
                    {"width": 1, "panels": ["video", "macros"]},
                    {"width": 1.4, "panels": ["ingredients", "instructions"]},
                ],
            ),
            "video-middle": (
                "Ingredients | Video | Instructions",
                [
                    {"width": 1, "panels": ["ingredients", "macros"]},
                    {"width": 1.2, "panels": ["video"]},
                    {"width": 1.2, "panels": ["instructions"]},
                ],
            ),
            "video-right": (
                "Ingredients + Instructions | Video",
                [
                    {"width": 1.4, "panels": ["ingredients", "instructions"]},
                    {"width": 1, "panels": ["video", "macros"]},
                ],
            ),
            "stacked": ("Stacked", [{"width": 1, "panels": ["video", "ingredients", "instructions", "macros"]}]),
        },
    },
    "home": {
        "keys": ("category", "ingredient", "recipes"),
        "default": [{"width": 1, "panels": ["category", "ingredient"]}, {"width": 4.5, "panels": ["recipes"]}],
        "presets": {
            "filters-left": (
                "Filters | Recipes",
                [{"width": 1, "panels": ["category", "ingredient"]}, {"width": 4.5, "panels": ["recipes"]}],
            ),
            "filters-right": (
                "Recipes | Filters",
                [{"width": 4.5, "panels": ["recipes"]}, {"width": 1, "panels": ["category", "ingredient"]}],
            ),
            "split": (
                "Categories | Recipes | Ingredients",
                [
                    {"width": 1, "panels": ["category"]},
                    {"width": 4, "panels": ["recipes"]},
                    {"width": 1, "panels": ["ingredient"]},
                ],
            ),
            "stacked": ("Stacked", [{"width": 1, "panels": ["category", "ingredient", "recipes"]}]),
        },
    },
}


def clean_layout(data, which):
    """Keeps a layout sensible: 1-3 columns, every panel exactly once, widths in range."""
    keys = LAYOUTS[which]["keys"]
    cols, seen = [], set()
    for col in (data.get("columns") or [])[:3]:
        panels = [k for k in col.get("panels") or [] if k in keys and k not in seen]
        seen.update(panels)
        if panels:
            try:
                width = min(max(float(col.get("width", 1)), 0.2), 8)
            except (TypeError, ValueError):
                width = 1
            cols.append({"width": round(width, 3), "panels": panels})
    if not cols:
        cols = json.loads(json.dumps(LAYOUTS[which]["default"]))
        seen = set(keys)
    cols[-1]["panels"] += [k for k in keys if k not in seen]  # never lose a panel
    return {"locked": bool(data.get("locked", True)), "columns": cols}


def get_layout(con, which):
    row = con.execute("SELECT value FROM setting WHERE key=?", (which + "_layout",)).fetchone()
    try:
        return clean_layout(json.loads(row["value"]) if row else {}, which)
    except ValueError:
        return clean_layout({}, which)


def layout_tools(which, right=""):
    """The lock button and quick layouts above a page's panels."""
    presets = "".join(
        f'<button type="button" data-preset="{k}">{escape(label)}</button>'
        for k, (label, _) in LAYOUTS[which]["presets"].items()
    )
    return (
        f'<div class="rtools" id="rtools"><button type="button" class="lock" id="lockBtn"></button>'
        f'<span class="rtools-right">{right}</span>'
        f'<span class="presets"><span class="hint">Quick layouts:</span>{presets}'
        f'<span class="hint">· Drag panels by their ⠿ bar, drag the lines between columns to resize.</span></span></div>'
    )


def layout_area(which, con, panels):
    """panels: (key, title, html, empty) for each panel. The page script arranges them."""
    store = "".join(
        f'<section class="rpanel{" empty" if empty else ""}" data-key="{key}">'
        f'<div class="rhead" title="Drag to move"><span>⠿</span><b>{title}</b></div><div class="rbody">{body}</div></section>'
        for key, title, body, empty in panels
    )
    cfg = {
        "saved": get_layout(con, which),
        "url": f"/settings/layout/{which}",
        "presets": {k: cols for k, (_, cols) in LAYOUTS[which]["presets"].items()},
    }
    return (
        f'<div class="rlayout {which}" id="rlayout"></div><div id="panelStore" hidden>{store}</div>'
        f"<script>const LAYOUT_CFG = {json.dumps(cfg)};</script>{LAYOUT_JS}"
    )
