"""Food databases (Livsmedelsverket and USDA): reading the downloaded files and searching them."""

import json
import re
import threading
import time
from pathlib import Path

from .config import FOOD_DBS
from .db import db, get_setting
from .util import number

FOOD_DB_INFO = {  # source key: (name, file name in data/food_databases, where to download new versions)
    "livsmedelsverket": (
        "Livsmedelsverket",
        "livsmedelsverket.xlsx",
        "https://www.livsmedelsverket.se/livsmedel-och-innehall/naringsamne/livsmedelsdatabasen",
    ),
    "usda_foundation": ("USDA Foundation Foods", "usda_foundation.zip", "https://fdc.nal.usda.gov/download-datasets/"),
    "usda_sr_legacy": ("USDA SR Legacy", "usda_sr_legacy.zip", "https://fdc.nal.usda.gov/download-datasets/"),
}

USDA_TYPES = {"foundation_food": "usda_foundation", "sr_legacy_food": "usda_sr_legacy"}

_food_cache, _food_lock = None, threading.Lock()


def food_db_meta(source):
    try:
        return json.loads(get_setting(f"fooddb_{source}", "") or "{}")
    except ValueError:
        return {}


def food_url(source, ref_id):
    if source == "livsmedelsverket":
        return f"https://soknaringsinnehall.livsmedelsverket.se/Home/FoodDetails/{ref_id}?sprak=sv"
    return f"https://fdc.nal.usda.gov/food-details/{ref_id}/nutrients"


def _xlsx_rows(path):
    """Rows of the first sheet of an .xlsx file as lists of values (no extra packages needed)."""
    import xml.etree.ElementTree as ET
    import zipfile

    ns = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
    with zipfile.ZipFile(path) as z:
        shared = []
        if "xl/sharedStrings.xml" in z.namelist():
            for si in ET.parse(z.open("xl/sharedStrings.xml")).getroot().iter(f"{ns}si"):
                shared.append("".join(t.text or "" for t in si.iter(f"{ns}t")))
        sheet = sorted(n for n in z.namelist() if re.fullmatch(r"xl/worksheets/sheet\d+\.xml", n))[0]
        for _, row in ET.iterparse(z.open(sheet)):
            if row.tag != f"{ns}row":
                continue
            out = []
            for c in row.iter(f"{ns}c"):
                col = 0
                for ch in re.match(r"[A-Z]+", c.get("r", "A")).group():
                    col = col * 26 + ord(ch) - 64
                while len(out) < col - 1:
                    out.append(None)
                v, kind = c.find(f"{ns}v"), c.get("t")
                if kind == "s" and v is not None:
                    val = shared[int(v.text)]
                elif kind == "inlineStr":
                    val = "".join(t.text or "" for t in c.iter(f"{ns}t"))
                else:
                    val = v.text if v is not None else None
                out.append(val)
            row.clear()
            yield out


def read_livsmedelsverket(path):
    """({source: [rows]}, {source: version}) from Livsmedelsverket's Excel export."""
    want = {
        "name": "livsmedelsnamn",
        "id": "livsmedelsnummer",
        "group": "gruppering",
        "kcal": "energi (kcal)",
        "fat": "fett, totalt",
        "protein": "protein",
        "carbs": "kolhydrater, tillgängliga",
        "fiber": "fiber",
        "sugar": "sockerarter, totalt",
    }
    version, cols, foods = "", None, []
    for row in _xlsx_rows(path):
        cells = [str(c or "").strip() for c in row]
        if cols is None:
            m = re.search(r"version\s+([\d-]+)", " ".join(cells), re.I)
            version = version or (m.group(1) if m else "")
            low = [c.lower() for c in cells]
            if "livsmedelsnamn" in low:
                cols = {k: next((i for i, c in enumerate(low) if c.startswith(v)), None) for k, v in want.items()}
                if None in cols.values():
                    raise ValueError("This Excel file is missing some of Livsmedelsverket's usual columns.")
            continue
        get = lambda k: cells[cols[k]] if cols[k] < len(cells) else ""
        if not get("name") or not get("id"):
            continue
        vals = {k: number(get(k)) for k in ("kcal", "protein", "carbs", "sugar", "fat", "fiber")}
        if vals["kcal"] is None:
            continue
        foods.append(
            (
                str(int(float(get("id")))),
                get("name"),
                get("group"),
                *[vals[k] or 0.0 for k in ("kcal", "protein", "carbs", "sugar", "fat", "fiber")],
            )
        )
    if cols is None:
        raise ValueError("This doesn't look like Livsmedelsverket's food database (no 'Livsmedelsnamn' column).")
    return {"livsmedelsverket": foods}, {"livsmedelsverket": version}


def read_usda(path):
    """({source: [rows]}, {source: version}) from a FoodData Central CSV zip (Foundation, SR Legacy or the full one).
    Carbs are stored without fiber ("available carbohydrates"), like Swedish labels and Livsmedelsverket."""
    import csv
    import io
    import zipfile

    with zipfile.ZipFile(path) as z:
        files = {n.rsplit("/", 1)[-1]: n for n in z.namelist()}
        if "food.csv" not in files or "food_nutrient.csv" not in files:
            raise ValueError("This zip isn't a FoodData Central CSV download (food.csv is missing).")
        read = lambda f: csv.DictReader(io.TextIOWrapper(z.open(files[f]), encoding="utf-8-sig", newline=""))
        cats = {r["id"]: r["description"] for r in read("food_category.csv")} if "food_category.csv" in files else {}
        foods = {}
        for r in read("food.csv"):
            source = USDA_TYPES.get(r.get("data_type"))
            if source:
                foods[r["fdc_id"]] = (source, r["description"], cats.get(r.get("food_category_id"), ""))
        if not foods:
            raise ValueError("No Foundation or SR Legacy foods in this zip (only those two USDA sets are used).")
        ids = {
            "1008": "kcal",
            "2048": "kcal_s",
            "2047": "kcal_g",
            "1062": "kj",
            "1003": "protein",
            "1004": "fat",
            "1005": "carbs_diff",
            "1050": "carbs_sum",
            "1079": "fiber",
            "2000": "sugar",
            "1063": "sugar_nlea",
        }
        vals = {}
        for r in read("food_nutrient.csv"):
            key = ids.get(r["nutrient_id"])
            if key and r["fdc_id"] in foods:
                v = number(r["amount"])
                if v is not None:
                    vals.setdefault(r["fdc_id"], {})[key] = v
    m = re.search(r"(\d{4}-\d{2}(?:-\d{2})?)", " ".join(list(files.values())[:3]) + " " + Path(path).name)
    version = m.group(1) if m else time.strftime("%Y-%m-%d")
    out = {}
    for fid, (source, name, cat) in foods.items():
        v = vals.get(fid, {})
        kcal = next((v[k] for k in ("kcal", "kcal_s", "kcal_g") if k in v), None)
        if kcal is None and "kj" in v:
            kcal = v["kj"] / 4.184
        if kcal is None or not any(k in v for k in ("protein", "fat", "carbs_diff", "carbs_sum")):
            continue
        fiber = v.get("fiber", 0.0)
        carbs = max(v["carbs_diff"] - fiber, 0.0) if "carbs_diff" in v else v.get("carbs_sum", 0.0)
        sugar = v.get("sugar", v.get("sugar_nlea", 0.0))
        out.setdefault(source, []).append(
            (
                fid,
                name,
                cat,
                round(kcal, 1),
                *[round(x, 2) for x in (v.get("protein", 0.0), carbs, sugar, v.get("fat", 0.0), fiber)],
            )
        )
    return out, {s: version for s in out}


def import_food_file(path):
    """Reads a Livsmedelsverket .xlsx or a USDA .zip into food_ref. Returns {source: number of foods}."""
    global _food_cache
    path = Path(path)
    data, versions = read_livsmedelsverket(path) if path.suffix.lower() == ".xlsx" else read_usda(path)
    with _food_lock, db() as con:
        for source, rows in data.items():
            con.execute("DELETE FROM food_ref WHERE source=?", (source,))
            con.executemany("INSERT OR REPLACE INTO food_ref VALUES(?,?,?,?,?,?,?,?,?,?)", [(source, *r) for r in rows])
            con.execute(
                "INSERT OR REPLACE INTO setting VALUES(?,?)",
                (
                    f"fooddb_{source}",
                    json.dumps(
                        {
                            "version": versions.get(source, ""),
                            "count": len(rows),
                            "imported": time.strftime("%Y-%m-%d %H:%M"),
                        }
                    ),
                ),
            )
        _food_cache = None
    for source, rows in data.items():
        print(f"[Food databases] {FOOD_DB_INFO[source][0]} {versions.get(source)}: {len(rows)} foods")
    return {s: len(r) for s, r in data.items()}


def import_missing_food_dbs():
    """At startup: read any database file in data/food_databases that isn't in the app yet."""
    for source, (_, fname, _) in FOOD_DB_INFO.items():
        f = FOOD_DBS / fname
        if f.exists() and not food_db_meta(source).get("count"):
            try:
                import_food_file(f)
            except Exception as e:
                print(f"[Food databases] could not read {f.name}: {e}")


def food_rows():
    global _food_cache
    with _food_lock:
        if _food_cache is None:
            with db() as con:
                _food_cache = [
                    tuple(r) + (r["name"].lower(),)
                    for r in con.execute(
                        "SELECT source, ref_id, name, grp, kcal, protein, carbs, sugar, fat, fiber FROM food_ref"
                    )
                ]
        return _food_cache


def _search_word(w):
    """Singular, so "thighs" also finds "thigh" and "tomatoes" finds "tomato"."""
    if len(w) > 4 and w.endswith("ies"):
        return w[:-3] + "y"
    if len(w) > 4 and w.endswith("oes"):
        return w[:-2]
    if len(w) > 3 and w.endswith("s") and not w.endswith(("ss", "us", "is")):
        return w[:-1]
    return w


def search_foods(q, sources=None, limit=40):
    words = [_search_word(w) for w in re.findall(r"\w{2,}", q.lower()) if not w.isdigit()]
    if not words:
        return []
    scored = []
    for r in food_rows():
        if sources and r[0] not in sources:
            continue
        low = r[10]
        score = 0.0
        for w in words:
            if re.search(rf"(?<!\w){re.escape(w)}(?:e?s)?(?!\w)", low):
                score += 3  # the whole word (also its plural: egg -> eggs)
            elif re.search(rf"(?<!\w){re.escape(w)}", low):
                score += 1.5  # start of a word ("black" in "blackberries")
            elif w in low:
                score += 1  # inside a Swedish compound ("lök" in "rödlök")
        if not score:
            continue
        if low.startswith(words[0]):
            score += 1.5
        if re.search(r"(?<!\w)(raw|rå)(?!\w)", low):
            score += 0.5  # the recipe usually means the ingredient as bought
        if r[0] == "usda_foundation":
            score += 0.3  # newest, carefully measured values
        scored.append((score - len(low) / 120, r))
    scored.sort(key=lambda x: -x[0])
    return [
        {
            "source": r[0],
            "ref_id": r[1],
            "name": r[2],
            "group": r[3],
            "db": FOOD_DB_INFO[r[0]][0],
            "url": food_url(r[0], r[1]),
            **{k: r[i] for i, k in enumerate(("kcal", "protein", "carbs", "sugar", "fat", "fiber"), start=4)},
        }
        for _, r in scored[:limit]
    ]
