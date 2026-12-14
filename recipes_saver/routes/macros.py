"""The Macros panel on a recipe and Calculate macros."""

import json
import re
from html import escape

from fastapi import APIRouter, HTTPException

from ..ai import ask_gemini
from ..db import db
from ..nutrition import (
    GEMINI_SOURCE,
    LOOKUP_MODES,
    MACRO_SCHEMA,
    NUTRIENTS,
    lookup_source,
    lookup_values,
    macro_totals,
    save_nutrition,
)
from ..prefs import MACRO_VIEWS, macro_view
from ..prompts import NAMING_RULE
from ..tags import get_recipe, nice_tag, set_tags, tag_key

router = APIRouter()


def macros_panel(con, r):
    view, calc = macro_view(), macro_totals(con, r["id"])
    src = lookup_source()
    pick = (
        '<label class="hint" style="display:inline-flex;gap:.3rem;align-items:center;margin-left:.4rem">'
        'New ingredients from <select id="newSrc" style="width:auto;padding:.15rem .3rem;font-size:.85rem">'
        + "".join(
            f'<option value="{k}"{" selected" if k == src else ""}>{v[0]}</option>' for k, v in LOOKUP_MODES.items()
        )
        + "</select></label>"
    )
    button = (
        f'<p><button type="button" id="calcMacros" data-rid="{r["id"]}">'
        f"{'Recalculate macros' if calc else 'Calculate macros'}</button>{pick}</p>"
        f'<p id="macroStatus" class="hint"></p>'
    )
    if not calc:
        return (
            "<h2>Macros</h2><p>No macros yet. Gemini works out how many grams each ingredient line is, and "
            "the nutrition of each ingredient is saved and reused by your other recipes.</p>" + button
        )
    totals, grams, lines = calc
    switch = (
        '<div class="units" role="group" aria-label="Macros per">'
        + "".join(
            f'<button type="button" data-macro="{k}"{" class=on" if k == view else ""}>{label}</button>'
            for k, label in MACRO_VIEWS
        )
        + "</div>"
    )
    rows = "".join(
        f'<tr class="{"kcal" if k == "kcal" else "sub" if k == "sugar" else ""}"><td>{label}</td>'
        f'<td class="v" data-total="{totals[k]:.4f}" data-per100="{(totals[k] * 100 / grams if grams else 0):.4f}" '
        f'data-unit="{unit}"></td></tr>'
        for k, label, unit in NUTRIENTS
    )
    detail = "".join(
        f'<tr><td class="conv-text" data-counts="1">{escape(line)}</td><td data-g="{g:.2f}"></td>'
        + "".join(
            f'<td data-n="{p[k]:.4f}" data-unit="{u}"></td>'
            for k, u in (("kcal", "kcal"), ("protein", "g"), ("carbs", "g"), ("fat", "g"))
        )
        + "</tr>"
        for line, ing, g, p in lines
        if g
    )
    stale = (
        (
            '<p class="stale">The ingredient list has changed since these macros were calculated. '
            "Press Recalculate macros.</p>"
        )
        if (r["macros_for"] or "") != r["ingredients"]
        else ""
    )
    return (
        f'<h2>Macros</h2>{switch}<table class="macros">{rows}</table>'
        f'<p class="hint" id="macroNote"></p>{stale}'
        f'<details><summary>Per ingredient</summary><table class="lines"><tr><th>Ingredient line</th><th>Weight</th>'
        f"<th>kcal</th><th>Protein</th><th>Carbs</th><th>Fat</th></tr>{detail}</table>"
        f'<p><a href="/ingredients">Check or edit the values per ingredient</a></p></details>{button}'
        f"<script>const MACRO_INFO = {json.dumps({'grams': round(grams), 'view': view})};</script>"
    )


# Words that only make up basic seasonings (water, salt, pepper): such ingredients make no useful filters
SEASONING_WORDS = {"water", "salt", "pepper", "black", "white", "ground", "sea", "flaky", "kosher", "and", "&", "or"}


def one_food(name):
    """A line with several seasonings counts as its first one: "Salt and pepper" -> "Salt"."""
    parts = re.split(r"\s*(?:,|&|\band\b|\bor\b)\s*", name, flags=re.I)
    if len(parts) > 1 and parts[0] and set(name.lower().replace(",", " ").split()) <= SEASONING_WORDS:
        return nice_tag(parts[0])
    return name


@router.post("/recipe/{rid}/macros")
def calculate_macros(rid: int):
    # The recipe's own ingredient tags are the names to use, so the filters and the Ingredients page match.
    # (The full list of known ingredients is not offered: Gemini tends to reuse a "close" one, like Cheddar
    # for Colby Jack. The app itself reuses a known ingredient only when the name is the same.)
    with db() as con:
        r, _, recipe_tags = get_recipe(con, rid)
    tags = [t for t in recipe_tags if one_food(t) == t]
    lines = [x.strip() for x in r["ingredients"].splitlines() if x.strip()]
    if not lines:
        raise HTTPException(400, "This recipe has no ingredients yet.")
    tag_list = ", ".join(tags) or "(none)"
    prompt = f"""For each line of this ingredient list, work out the weight in grams and which ingredient it is.
Rules:
- line: copy the ingredient line exactly.
- grams: the weight of the amount on that line, as used (e.g. 1 cup oats = 80 g, 1 egg = 50 g, 1 tbsp oil = 14 g,
  a pinch of salt = 0.5 g, 1 scoop protein powder = 30 g). If the line itself gives grams, use them.
  Use 0 for lines that are not ingredients (headings, "to serve", optional garnish without amount).
- ingredient: {NAMING_RULE}. Always ONE food: when a line names several seasonings without separate amounts
  (e.g. "salt and pepper to taste", "salt, pepper and paprika"), use only the first one ("Salt"), never a
  combined name like "Salt and pepper".
  This recipe's ingredient tags: {tag_list}
  When a line is one of these foods, copy that tag exactly. Otherwise make a new name by the rule above.
  Never swap in a similar food: "Colby jack cheese" is not "Cheddar cheese", "Spaghetti sauce" is not
  "Tomato sauce", "Italian seasoning" is not "Italian herbs".
- per100g: typical nutrition per 100 g of that food as bought (kcal, protein, carbs, sugar, fat, fiber in grams).

INGREDIENT LIST:
""" + "\n".join(lines)
    result = ask_gemini(prompt, MACRO_SCHEMA)
    items = result.get("items") or []
    if not items:
        raise HTTPException(502, "Gemini didn't return any ingredients. Try again.")
    with db() as con:
        known = {tag_key(n): n for n in (x["name"] for x in con.execute("SELECT name FROM ingredient_info"))}
    # New ingredients: match them in the food databases first (setting), Gemini's own estimate if nothing matches
    new = {}
    for it in items:
        name = one_food(nice_tag(it.get("ingredient") or ""))
        if name and tag_key(name) not in known:
            new.setdefault(tag_key(name), name)
    mode = lookup_source()
    matched, why = lookup_values(list(new.values()), mode) if new and mode != "gemini" else ({}, {})
    added = []
    with db() as con:
        known = {tag_key(n): n for n in (x["name"] for x in con.execute("SELECT name FROM ingredient_info"))}
        con.execute("DELETE FROM recipe_macro_line WHERE recipe_id=?", (rid,))
        for pos, it in enumerate(items):
            name = one_food(nice_tag(it.get("ingredient") or ""))
            grams = max(float(it.get("grams") or 0), 0)
            if name:
                key = tag_key(name)
                if key in known:  # reuse what we already know about this ingredient
                    name = known[key]
                elif name in matched:  # new ingredient found in a food database
                    v = matched[name]
                    save_nutrition(con, name, v, v["source"], v["url"], picked=2)
                    known[key] = name
                    added.append({"name": name, "source": v["source"], "matched": True})
                elif it.get("per100g"):  # new ingredient, no database match: Gemini's values per 100 g
                    save_nutrition(con, name, it["per100g"], GEMINI_SOURCE)
                    known[key] = name
                    added.append({"name": name, "source": GEMINI_SOURCE, "matched": False, "why": why.get(name, "")})
            con.execute(
                "INSERT INTO recipe_macro_line VALUES(?,?,?,?,?)",
                (rid, pos, str(it.get("line") or "")[:300], name or None, grams),
            )
        con.execute("UPDATE recipe SET macros_for=? WHERE id=?", (r["ingredients"], rid))
        # The same names become the recipe's ingredient tags (only added: tags you typed yourself stay)
        used = [
            x["ingredient"]
            for x in con.execute(
                "SELECT DISTINCT ingredient FROM recipe_macro_line WHERE recipe_id=? AND ingredient IS NOT NULL AND grams>0",
                (rid,),
            )
        ]
        # water, salt and pepper are in almost every recipe, so they make no useful filters
        tags = get_recipe(con, rid)[2] + [n for n in used if not set(n.lower().split()) <= SEASONING_WORDS]
        set_tags(con, rid, ingredients=tags)
        missing = [
            x["ingredient"]
            for x in con.execute(
                "SELECT DISTINCT l.ingredient FROM recipe_macro_line l LEFT JOIN ingredient_info i ON i.name=l.ingredient "
                "WHERE l.recipe_id=? AND l.ingredient IS NOT NULL AND i.name IS NULL",
                (rid,),
            )
        ]
    return {"ok": True, "missing": missing, "added": added, "mode": LOOKUP_MODES[mode][0]}
