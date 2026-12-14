"""Small helpers used in several places."""


def number(v):
    try:
        return max(float(str(v).replace(",", ".").replace("\xa0", "").strip()), 0)
    except (TypeError, ValueError):
        return None
