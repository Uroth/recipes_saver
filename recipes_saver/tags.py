"""Recipes' meal categories and ingredient tags ("Egg", "eggs" and "EGGS" are one tag)."""

from fastapi import HTTPException


def get_recipe(con, rid):
    r = con.execute("SELECT * FROM recipe WHERE id=?", (rid,)).fetchone()
    if not r:
        raise HTTPException(404, "Recipe not found")
    rows = con.execute(
        "SELECT t.name, t.kind FROM tag t LEFT JOIN category c ON c.name = t.name "
        "WHERE recipe_id=? ORDER BY c.position, t.name",
        (rid,),
    ).fetchall()
    pick = lambda kind: [t["name"] for t in rows if t["kind"] == kind]
    return r, pick("category"), pick("ingredient")  # (recipe, meal categories, ingredient tags)


def category_list(con):
    return [c["name"] for c in con.execute("SELECT name FROM category ORDER BY position, name")]


MAX_CATEGORIES = 2  # how many Gemini picks; you can tick as many as you like yourself


def nice_tag(name):
    """Tidies spaces and starts the tag with a capital letter: "soy sauce" -> "Soy sauce"."""
    name = " ".join(str(name).split()).strip(" ,.")
    return name[:1].upper() + name[1:] if name else ""


def tag_key(name):
    """What two tags must share to count as the same: lower case, last word made singular."""
    words = nice_tag(name).lower().replace("-", " ").split()
    if not words:
        return ""
    w = words[-1]
    if len(w) > 4 and w.endswith("ies"):
        w = w[:-3] + "y"  # berries -> berry
    elif len(w) > 4 and w.endswith(("oes", "ches", "shes", "sses", "xes")):
        w = w[:-2]  # tomatoes -> tomato, peaches -> peach
    elif len(w) > 3 and w.endswith("s") and not w.endswith(("ss", "us", "is")):
        w = w[:-1]  # eggs -> egg
    return " ".join(words[:-1] + [w])


def known_tags(con, kind="ingredient"):
    """Existing tags of one kind, most used first."""
    return [
        r["name"]
        for r in con.execute(
            "SELECT name FROM tag WHERE kind=? GROUP BY name ORDER BY COUNT(*) DESC, LENGTH(name) DESC, name", (kind,)
        )
    ]


def smart_tags(con, names, kind="ingredient"):
    """Capitalises tags and reuses the spelling you already have, so Egg/Eggs never both appear."""
    existing = {}
    for t in known_tags(con, kind):
        existing.setdefault(tag_key(t), nice_tag(t))
    out = {}
    for n in names:
        n = nice_tag(n)
        if n:
            out.setdefault(tag_key(n), existing.get(tag_key(n), n))
    return list(out.values())


def set_tags(con, rid, categories=None, ingredients=None):
    """Replaces a recipe's meal categories and/or ingredient tags. None leaves that kind as it is."""
    for kind, names in (
        ("category", categories),
        ("ingredient", None if ingredients is None else smart_tags(con, ingredients)),
    ):
        if names is not None:
            con.execute("DELETE FROM tag WHERE recipe_id=? AND kind=?", (rid, kind))
            con.executemany(
                "INSERT OR IGNORE INTO tag(recipe_id, name, kind) VALUES(?,?,?)", [(rid, n, kind) for n in names]
            )


def valid_categories(con, names, limit=None):
    known = set(category_list(con))
    out = []
    for n in names:
        if n in known and n not in out:
            out.append(n)
    return out[:limit]
