"""Paste values: reading a nutrition table copied from a web page or a package label."""

import re

LABEL_KEYS = (  # (words at the start of a label line, value key); the first that fits wins
    (
        (
            "varav mättat",
            "mättat",
            "varav enkelomättat",
            "varav fleromättat",
            "saturated",
            "of which saturated",
            "trans",
            "monounsaturated",
            "polyunsaturated",
            "salt",
            "natrium",
            "sodium",
            "kolesterol",
            "cholesterol",
            "varav stärkelse",
            "stärkelse",
            "starch",
            "polyoler",
            "polyols",
            "added sugar",
            "includes",
        ),
        None,
    ),
    (
        (
            "varav sockerarter",
            "varav socker",
            "sockerarter",
            "socker",
            "of which sugars",
            "total sugars",
            "sugars",
            "sugar",
        ),
        "sugar",
    ),
    (("kolhydrat", "carbohydrate", "total carbohydrate", "carbs"), "carbs"),
    (("fett", "total fat", "fat"), "fat"),
    (("protein",), "protein"),
    (("kostfiber", "fiber", "fibre", "dietary fiber", "dietary fibre"), "fiber"),
    (("energi", "energy", "kalorier", "calories", "energivärde"), "energy"),
)

_NUM = r"(\d+(?:[.,]\d+)?)"


def parse_label(text):
    """Values per 100 g from pasted label text (Swedish or English). Returns (values, notes)."""
    lines = [" ".join(x.replace("\xa0", " ").split()) for x in str(text).splitlines()]
    lines = [x for x in lines if x]
    low_all = " ".join(lines).lower()
    vals, notes = {}, []

    def amounts(s):
        """[(number, unit)] in a piece of text: '651 Kilojoule', '0,3 g', '<0.5 g', '263 kcal'."""
        out = []
        for m in re.finditer(
            _NUM
            + r"\s*(kj|kilojoule\w*|kcal|kilokalori\w*|kalorier|cal\w*|mg|milligram\w*|g|gram\w*)?(?![a-zåäöé])(?!\s*%)",
            s,
            re.I,
        ):
            n = float(m.group(1).replace(",", "."))
            u = (m.group(2) or "").lower()
            u = (
                "kj"
                if u.startswith(("kj", "kilojoule"))
                else "kcal"
                if u.startswith(("kcal", "kilokalori", "kalori", "cal"))
                else "mg"
                if u.startswith(("mg", "milligram"))
                else "g"
                if u.startswith(("g", "gram"))
                else ""
            )
            out.append((n, u))
        return out

    for i, line in enumerate(lines):
        line = re.sub(r"^[\s•·*▪◦●○‣⁃>–—-]+", "", line)  # bullets and dashes in front ("• Calories: ~282 kcal")
        low = line.lower()
        key, label = None, ""
        for words, k in LABEL_KEYS:
            w = next((w for w in words if low.startswith(w)), None)
            if w:
                key, label = k, w
                break
        if not key:
            continue
        rest = line[len(label) :]
        found = amounts(rest)
        if not found and i + 1 < len(lines):  # value on the next line ("Protein" / "1.1 g")
            found = amounts(lines[i + 1])
        found = [(n, u) for n, u in found if not (u == "" and n == 100 and "100" in rest and "g" in rest.lower())]
        if not found:
            continue
        if key == "energy":
            for n, u in found:
                if u == "kj":
                    vals.setdefault("kj", n)
                elif u == "kcal" or (u == "" and low.startswith(("calories", "kalorier"))):
                    vals.setdefault("kcal", n)
            continue
        n, u = found[0]
        vals.setdefault(key, n / 1000 if u == "mg" else n)
    if "kcal" not in vals and "kj" in vals:
        vals["kcal"] = round(vals["kj"] / 4.184)
        notes.append("kcal worked out from kJ.")
    vals.pop("kj", None)
    if ("total carbohydrate" in low_all or "dietary fiber" in low_all) and "carbs" in vals and vals.get("fiber"):
        vals["carbs"] = round(max(vals["carbs"] - vals["fiber"], 0), 2)
        notes.append("US label: fiber taken out of carbs, like on Swedish labels.")
    if not re.search(r"100\s*(g|gram|ml)", low_all):
        notes.append('I couldn\'t see "per 100 g" in the text: make sure these values are per 100 g, not per portion.')
    return vals, notes
