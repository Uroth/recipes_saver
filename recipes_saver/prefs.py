"""Your display choices: video quality, colour theme, recipe grid, units and macro view."""

import re

from .db import get_setting

QUALITIES = (480, 720, 1080)


def video_quality():
    try:
        q = int(get_setting("video_quality", "1080"))
    except ValueError:
        q = 1080
    return q if q in QUALITIES else 1080


DEFAULT_THEME = "#2f6b3c"

THEMES = (
    ("Green", "#2f6b3c"),
    ("Blue", "#1f5f9e"),
    ("Teal", "#1d7a72"),
    ("Purple", "#5b3d9e"),
    ("Berry", "#9e2f5a"),
    ("Orange", "#b5541b"),
    ("Brown", "#7a5230"),
    ("Slate", "#44505c"),
)

HEX_COLOR = re.compile(r"#[0-9a-fA-F]{6}")


def theme_color():
    c = get_setting("theme_color", DEFAULT_THEME)
    return c.lower() if HEX_COLOR.fullmatch(c or "") else DEFAULT_THEME


def theme_css(color):
    """CSS colour variables for light and dark mode, made from one colour and kept readable."""
    rgb = lambda c: tuple(int(c[i : i + 2], 16) for i in (1, 3, 5))
    hexs = lambda c: "#%02x%02x%02x" % tuple(round(min(max(v, 0), 255)) for v in c)
    mix = lambda a, b, t: tuple(x * t + y * (1 - t) for x, y in zip(a, b))  # t = share of a

    def lum(c):
        ch = [v / 255 for v in c]
        ch = [v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in ch]
        return 0.2126 * ch[0] + 0.7152 * ch[1] + 0.0722 * ch[2]

    def contrast(a, b):
        hi, lo = sorted((lum(a), lum(b)), reverse=True)
        return (hi + 0.05) / (lo + 0.05)

    def readable(base, bg, towards):  # move the colour towards black/white until text on bg is easy to read
        t, c = 1.0, base
        while contrast(c, bg) < 4.5 and t > 0:
            t = round(t - 0.05, 2)
            c = mix(base, towards, t)
        return c

    def on(c):  # text colour on a button of colour c
        white, dark = (255, 255, 255), (17, 17, 17)
        return white if contrast(white, c) >= contrast(dark, c) else dark

    base, white = rgb(color), (255, 255, 255)
    bg, card = mix(base, white, 0.08), white
    line, ink = mix(base, white, 0.25), mix(base, (17, 17, 17), 0.25)
    acc = readable(base, bg, (0, 0, 0))
    bg_d, card_d = mix(base, (15, 15, 15), 0.10), mix(base, (26, 26, 26), 0.14)
    line_d, ink_d = mix(base, (34, 34, 34), 0.35), mix(base, (236, 236, 236), 0.08)
    acc_d = readable(base, bg_d, white)
    vars_ = lambda b, c, i, a, ln: (
        f"--bg:{hexs(b)};--card:{hexs(c)};--ink:{hexs(i)};--green:{hexs(a)};--on:{hexs(on(a))};--line:{hexs(ln)}"
    )
    return (
        f":root{{{vars_(bg, card, ink, acc, line)}}}"
        f"@media(prefers-color-scheme:dark){{:root{{{vars_(bg_d, card_d, ink_d, acc_d, line_d)}}}}}"
    )


# Front page grid: cards per row ("auto" or 2-6) and how many to show (rows, or a count for "auto"; 0 = all)
PER_ROW = ("auto", "2", "3", "4", "5", "6")

SHOW_ROWS = (2, 3, 4, 6)

SHOW_AUTO = (12, 16, 24, 48)


def grid_settings():
    per_row = get_setting("home_per_row", "4")
    per_row = per_row if per_row in PER_ROW else "4"
    try:
        show = int(get_setting("home_show", "4"))
    except ValueError:
        show = 4
    allowed = SHOW_AUTO if per_row == "auto" else SHOW_ROWS
    if show and show not in allowed:
        show = 16 if per_row == "auto" else 4
    return per_row, show


UNIT_MODES = (("original", "Original"), ("metric", "Metric"), ("imperial", "Imperial"))


def unit_mode():
    m = get_setting("units", "original")
    return m if m in dict(UNIT_MODES) else "original"


MACRO_VIEWS = (("100g", "Per 100 g"), ("portion", "Per portion"), ("total", "Whole recipe"))


def macro_view():
    v = get_setting("macro_view", "100g")
    return v if v in dict(MACRO_VIEWS) else "100g"
