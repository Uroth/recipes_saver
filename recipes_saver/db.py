"""The SQLite database: schema, upgrades from older versions, and the app's own settings table."""

import re
import sqlite3
from contextlib import contextmanager

from .config import DATA


@contextmanager
def db():
    con = sqlite3.connect(DATA / "recipes.db")
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    try:
        with con:
            yield con
    finally:
        con.close()


SCHEMA_VERSION = 3

SCHEMA = """
CREATE TABLE IF NOT EXISTS recipe(
    id INTEGER PRIMARY KEY,
    title TEXT NOT NULL,
    portions INTEGER NOT NULL DEFAULT 4,
    ingredients TEXT NOT NULL DEFAULT '',
    instructions TEXT NOT NULL DEFAULT '',
    link TEXT NOT NULL DEFAULT '',
    video TEXT,                 -- file name in data/videos
    picture TEXT,               -- file name in data/pictures (shown when there is no video)
    macros_for TEXT);           -- the ingredient list the saved macros were calculated from
-- kind: 'category' (meal category) or 'ingredient' (ingredient tag for filtering)
CREATE TABLE IF NOT EXISTS tag(
    recipe_id INTEGER NOT NULL REFERENCES recipe(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    kind TEXT NOT NULL,
    PRIMARY KEY(recipe_id, name, kind));
-- the editable list of meal categories, in display order
CREATE TABLE IF NOT EXISTS category(name TEXT PRIMARY KEY, position INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS setting(key TEXT PRIMARY KEY, value TEXT NOT NULL);
-- nutrition per 100 g for each ingredient, shared by every recipe
CREATE TABLE IF NOT EXISTS ingredient_info(
    name TEXT PRIMARY KEY,
    kcal REAL, protein REAL, carbs REAL, sugar REAL, fat REAL, fiber REAL,
    source TEXT,                -- e.g. "Gemini estimate", "USDA SR Legacy · Onions, raw", "Edited by you"
    source_url TEXT,
    edited INTEGER NOT NULL DEFAULT 0,   -- 1 = values typed or pasted by you
    picked INTEGER NOT NULL DEFAULT 0,   -- 1 = food database entry chosen by you, 2 = matched automatically
    updated TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
-- how many grams of which ingredient each line of a recipe's ingredient list is
CREATE TABLE IF NOT EXISTS recipe_macro_line(
    recipe_id INTEGER NOT NULL REFERENCES recipe(id) ON DELETE CASCADE,
    pos INTEGER NOT NULL,
    line TEXT NOT NULL,
    ingredient TEXT,
    grams REAL NOT NULL DEFAULT 0,
    PRIMARY KEY(recipe_id, pos));
-- foods from Livsmedelsverket and USDA (values per 100 g), read from the files in data/food_databases
CREATE TABLE IF NOT EXISTS food_ref(
    source TEXT NOT NULL, ref_id TEXT NOT NULL, name TEXT NOT NULL, grp TEXT,
    kcal REAL, protein REAL, carbs REAL, sugar REAL, fat REAL, fiber REAL,
    PRIMARY KEY(source, ref_id));
"""

STARTER_CATEGORIES = (
    "Chicken",
    "Beef",
    "Minced meat",
    "Pork",
    "Fish",
    "Seafood",
    "Vegetarian",
    "Pasta & Bolognese",
    "Mac & Cheese",
    "Rice",
    "Curry",
    "Stew",
    "Soups",
    "Salads",
    "Tacos & Wraps",
    "Burgers",
    "Sandwiches",
    "Pizza",
    "Pancakes & Waffles",
    "Breakfast",
    "Bread",
    "Desserts",
    "Baking",
    "Snacks",
    "Smoothies",
)


def init_db():
    """Creates the database, or brings one made by an older version up to the current schema."""
    with db() as con:
        is_new = not con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='recipe'").fetchone()
        version = con.execute("PRAGMA user_version").fetchone()[0]
    if not is_new and version < SCHEMA_VERSION:
        con = sqlite3.connect(DATA / "recipes.db", isolation_level=None)  # transactions handled by hand here
        con.row_factory = sqlite3.Row
        try:
            con.execute("PRAGMA foreign_keys = OFF")  # only works outside a transaction
            con.execute("BEGIN")
            upgrade_db(con, version)
            con.execute("COMMIT")
        except Exception:
            con.execute("ROLLBACK")
            raise
        finally:
            con.close()
    with db() as con:
        con.executescript(SCHEMA)
        if not con.execute("SELECT 1 FROM category").fetchone() and (is_new or version < 2):
            con.executemany("INSERT INTO category VALUES(?,?)", [(n, i) for i, n in enumerate(STARTER_CATEGORIES)])
        con.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")


def upgrade_db(con, version):
    """Rebuilds tables from older versions into the current layout, keeping all recipes and their data."""

    def columns(table):
        return [c["name"] for c in con.execute(f"PRAGMA table_info({table})")]

    def rebuild(table, defaults):
        """Recreates a table in the current layout and copies the rows over; new columns get defaults.
        (SQLite's safe way: build <table>_new, copy, drop the old one, rename, so links from other tables stay.)"""
        old = columns(table)
        if not old:
            return
        con.execute(f"DROP TABLE IF EXISTS {table}_new")
        con.execute(f"CREATE TABLE {table}_new{tables[table]}")
        new = columns(f"{table}_new")
        picks = [c if c in old else defaults.get(c, "NULL") for c in new]
        con.execute(f"INSERT OR IGNORE INTO {table}_new({', '.join(new)}) SELECT {', '.join(picks)} FROM {table}")
        con.execute(f"DROP TABLE {table}")
        con.execute(f"ALTER TABLE {table}_new RENAME TO {table}")

    tables = dict(re.findall(r"CREATE TABLE IF NOT EXISTS (\w+)(\(.*?\));", SCHEMA, re.S))
    rebuild("recipe", {"link": "''", "portions": "4", "ingredients": "''", "instructions": "''"})
    # tags: free-form tags from before meal categories are no longer used; the key must include kind
    if "kind" in columns("tag"):
        con.execute("DELETE FROM tag WHERE kind NOT IN ('category', 'ingredient')")
        rebuild("tag", {})
    else:
        con.execute("DROP TABLE IF EXISTS tag")
    rebuild("ingredient_info", {"edited": "0", "picked": "0", "updated": "CURRENT_TIMESTAMP"})
    if columns("ingredient_info"):
        con.execute("UPDATE ingredient_info SET source='Gemini estimate' WHERE source LIKE 'Gemini estimate%'")
    # leftovers from the old automatic Swedish lookups
    con.execute("DROP TABLE IF EXISTS lmv_food")
    if columns("setting"):
        con.execute("DELETE FROM setting WHERE key='lmv_fetched'")
    problems = con.execute("PRAGMA foreign_key_check").fetchall()
    if problems:
        raise RuntimeError(f"Database upgrade left broken links: {[tuple(p) for p in problems[:3]]}")
    print(f"[Database] upgraded from version {version} to {SCHEMA_VERSION}")


def get_setting(key, default=None):
    with db() as con:
        row = con.execute("SELECT value FROM setting WHERE key=?", (key,)).fetchone()
    return row["value"] if row else default


def put_setting(key, value):
    with db() as con:
        if value is None:
            con.execute("DELETE FROM setting WHERE key=?", (key,))
        else:
            con.execute("INSERT OR REPLACE INTO setting VALUES(?,?)", (key, value))
