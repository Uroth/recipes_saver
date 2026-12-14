"""Macros: nutrients, Gemini estimates and matching ingredients against the food databases."""

from fastapi import HTTPException

from .ai import ask_gemini
from .db import get_setting
from .fooddb import FOOD_DB_INFO, food_db_meta, search_foods
from .tags import tag_key
from .util import number

NUTRIENTS = (
    ("kcal", "Energy", "kcal"),
    ("protein", "Protein", "g"),
    ("carbs", "Carbohydrates", "g"),
    ("sugar", "of which sugars", "g"),
    ("fat", "Fat", "g"),
    ("fiber", "Fiber", "g"),
)


def macro_totals(con, rid):
    """(totals per nutrient, total grams, rows per line); None if never calculated."""
    rows = con.execute(
        """SELECT l.line, l.ingredient, l.grams, i.kcal, i.protein, i.carbs, i.sugar, i.fat, i.fiber
                          FROM recipe_macro_line l LEFT JOIN ingredient_info i ON i.name = l.ingredient
                          WHERE l.recipe_id=? ORDER BY l.pos""",
        (rid,),
    ).fetchall()
    if not rows:
        return None
    totals = {k: 0.0 for k, *_ in NUTRIENTS}
    lines = []
    for r in rows:
        part = {k: (r[k] or 0) * r["grams"] / 100 for k, *_ in NUTRIENTS}
        for k in totals:
            totals[k] += part[k]
        lines.append((r["line"], r["ingredient"], r["grams"], part))
    return totals, sum(r["grams"] for r in rows), lines


MACRO_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "items": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "line": {"type": "STRING"},
                    "ingredient": {"type": "STRING"},
                    "grams": {"type": "NUMBER"},
                    "per100g": {
                        "type": "OBJECT",
                        "nullable": True,
                        "properties": {k: {"type": "NUMBER"} for k, *_ in NUTRIENTS},
                        "required": [k for k, *_ in NUTRIENTS],
                    },
                },
                "required": ["line", "ingredient", "grams"],
            },
        }
    },
    "required": ["items"],
}

ESTIMATE_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "items": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {"name": {"type": "STRING"}, **{k: {"type": "NUMBER"} for k, *_ in NUTRIENTS}},
                "required": ["name"] + [k for k, *_ in NUTRIENTS],
            },
        }
    },
    "required": ["items"],
}

GEMINI_SOURCE = "Gemini estimate"


def gemini_estimates(names):
    """Typical values per 100 g from Gemini for each ingredient. Returns ({name: values}, {name: reason})."""
    if not names:
        return {}, {}
    try:
        items = (
            ask_gemini(
                "Give typical nutrition values per 100 g for each food, as bought (raw / uncooked / dry unless the name "
                "says otherwise): kcal, and protein, carbs, sugar, fat and fiber in grams. Use standard food-database "
                "values (like USDA or the Swedish Food Agency). Water, salt and baking soda are 0. "
                "Copy each name exactly.\n\n" + "\n".join(names),
                ESTIMATE_SCHEMA,
            ).get("items")
            or []
        )
    except HTTPException as e:
        return {}, {n: str(e.detail) for n in names}
    wanted, out = {tag_key(n): n for n in names}, {}
    for it in items:
        n = wanted.get(tag_key(str(it.get("name") or "")))
        if n:
            out[n] = {
                **{k: max(number(it.get(k)) or 0.0, 0.0) for k, *_ in NUTRIENTS},
                "source": GEMINI_SOURCE,
                "url": "",
            }
    return out, {n: "Gemini didn't return a value" for n in names if n not in out}


LOOKUP_MODES = {  # what Update all / Look up again use: the sources searched (None = Gemini's own estimate)
    "gemini": ("Gemini estimate", None),
    "all": ("All food databases", ("livsmedelsverket", "usda_foundation", "usda_sr_legacy")),
    "livsmedelsverket": ("Livsmedelsverket", ("livsmedelsverket",)),
    "usda": ("USDA", ("usda_foundation", "usda_sr_legacy")),
}

TERMS_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "items": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "name": {"type": "STRING"},
                    "english": {"type": "STRING"},
                    "swedish": {"type": "STRING"},
                },
                "required": ["name", "english", "swedish"],
            },
        }
    },
    "required": ["items"],
}

MATCH_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "items": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {"name": {"type": "STRING"}, "pick": {"type": "STRING"}},
                "required": ["name", "pick"],
            },
        }
    },
    "required": ["items"],
}


def lookup_source():
    """Where new ingredients, Update all and Look up again get values from (one app setting)."""
    v = get_setting("lookup_source", "all")
    return v if v in LOOKUP_MODES else "all"


def from_mode(row, mode):
    """Is this ingredient's value already from what this lookup mode uses? (Values from the old automatic
    Swedish lookup don't count, so they get matched again.)"""
    source = row["source"] or ""
    if mode == "gemini":
        return source.startswith(GEMINI_SOURCE)
    return row["picked"] == 2 and any(source.startswith(FOOD_DB_INFO[s][0] + " ·") for s in LOOKUP_MODES[mode][1])


def lookup_values(names, mode="gemini"):
    """Values per 100 g for ingredients from Gemini or a food database. Returns ({name: values}, {name: reason}).
    For a database, Gemini only chooses among the real search results (or none), so nothing is made up."""
    if mode not in LOOKUP_MODES or mode == "gemini":
        return gemini_estimates(names)
    if not names:
        return {}, {}
    sources = LOOKUP_MODES[mode][1]
    if not any(food_db_meta(s).get("count") for s in sources):
        return {}, {n: f"{LOOKUP_MODES[mode][0]} isn't added yet (Settings → Food databases)" for n in names}
    try:
        terms = (
            ask_gemini(
                "For each ingredient give search words for two food databases (2-4 words, the food as bought):\n"
                "english: USDA style, the basic food first, e.g. 'Boneless skinless chicken thighs' -> 'chicken thigh "
                "skinless raw', 'Black pepper' -> 'spices pepper black', 'Yellow onion' -> 'onions yellow raw'.\n"
                "swedish: Livsmedelsverket style, e.g. 'kyckling lår rå u. skinn', 'lök gul', 'vetemjöl', 'ägg rått'.\n"
                "Copy each name exactly.\n\n" + "\n".join(names),
                TERMS_SCHEMA,
            ).get("items")
            or []
        )
    except HTTPException as e:
        return {}, {n: str(e.detail) for n in names}
    wanted = {tag_key(n): n for n in names}
    words = {wanted[tag_key(t.get("name", ""))]: t for t in terms if tag_key(t.get("name", "")) in wanted}
    cands, prompt = (
        {},
        (
            "For each ingredient pick the food from its list that IS that ingredient, as bought "
            '(raw / uncooked / dry unless the name says otherwise). Answer with its key, or "" if '
            "none of them is really that food. Similar names are not enough: 'Svartrot' is not black "
            "pepper, 'Blackberries' are not black pepper, a sauce or a dish is not the ingredient. "
            "If several fit equally well, prefer USDA Foundation.\n\n"
        ),
    )
    for n in names:
        t, found = words.get(n, {}), {}
        for src in sources:
            q = t.get("swedish") if src == "livsmedelsverket" else t.get("english")
            for f in search_foods(q or n, {src}, 8) + search_foods(n, {src}, 4):
                found.setdefault(f"{src[0].upper() if src != 'usda_sr_legacy' else 'R'}{f['ref_id']}", f)
        cands[n] = found
        prompt += (
            f"INGREDIENT: {n}\n"
            + (
                "\n".join(f"  {k}: [{f['db']}] {f['name']} ({f['kcal']:g} kcal)" for k, f in found.items())
                or "  (none)"
            )
            + "\n"
        )
    try:
        picks = {
            wanted.get(tag_key(str(it.get("name") or ""))): str(it.get("pick") or "").strip()
            for it in ask_gemini(prompt, MATCH_SCHEMA).get("items") or []
        }
    except HTTPException as e:
        return {}, {n: str(e.detail) for n in names}
    out, failed = {}, {}
    for n in names:
        f = cands[n].get(picks.get(n) or "")
        if f:
            out[n] = {**{k: f[k] for k, *_ in NUTRIENTS}, "source": f"{f['db']} · {f['name']}"[:160], "url": f["url"]}
            print(f"[Update] {n}: {out[n]['source']}")
        else:
            failed[n] = f"no matching food in {LOOKUP_MODES[mode][0]}"
            print(f"[Update] {n}: {failed[n]}")
    return out, failed


def save_nutrition(con, name, values, source, url="", edited=False, replace=False, picked=False):
    """Saves values per 100 g. replace=False keeps an existing row as it is.
    picked: you chose this food yourself from a food database (Update all leaves it alone)."""
    vals = [round(float(values.get(k) or 0), 2) for k, *_ in NUTRIENTS]
    update = (
        "DO UPDATE SET kcal=excluded.kcal, protein=excluded.protein, carbs=excluded.carbs, sugar=excluded.sugar, "
        "fat=excluded.fat, fiber=excluded.fiber, source=excluded.source, source_url=excluded.source_url, "
        "edited=excluded.edited, picked=excluded.picked, updated=excluded.updated"
        if replace
        else "DO NOTHING"
    )
    con.execute(
        "INSERT INTO ingredient_info(name, kcal, protein, carbs, sugar, fat, fiber, source, source_url, "
        f"edited, picked) VALUES(?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(name) {update}",
        (name, *vals, source, url, int(edited), int(picked)),
    )
