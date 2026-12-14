"""The front page: recipe grid with category and ingredient filters."""

from html import escape
from urllib.parse import urlencode

from fastapi import APIRouter, Query, Request

from ..db import db
from ..prefs import PER_ROW, SHOW_AUTO, SHOW_ROWS, grid_settings
from ..tags import get_recipe
from ..ui import FACET_JS, layout_area, layout_tools, page

router = APIRouter()


# Each sidebar section has its own filter, so category "Chicken" and ingredient "Chicken" stay separate.
# URL: ?cat=Chicken&ing=Eggs&noing=Milk  (no... = excluded)
KINDS = {"category": "cat", "ingredient": "ing"}


def empty_filters():
    return {kind: (set(), set()) for kind in KINDS}


def filter_url(filters):
    params = []
    for kind, (inc, exc) in filters.items():
        params += [(KINDS[kind], t) for t in sorted(inc)] + [("no" + KINDS[kind], t) for t in sorted(exc)]
    return "/?" + urlencode(params)


def one_filter(kind, name):
    f = empty_filters()
    f[kind][0].add(name)
    return filter_url(f)


@router.get("/")
def index(request: Request, page_no: int = Query(1, alias="page")):
    q = request.query_params
    filters = {kind: (set(q.getlist(p)), set(q.getlist("no" + p)) - set(q.getlist(p))) for kind, p in KINDS.items()}
    with db() as con:
        groups = {
            kind: [
                r["name"]
                for r in con.execute(
                    "SELECT DISTINCT t.name FROM tag t LEFT JOIN category c ON c.name = t.name "
                    "WHERE t.kind=? ORDER BY c.position, t.name",
                    (kind,),
                )
            ]
            for kind in KINDS
        }
        recipes = [get_recipe(con, r["id"]) for r in con.execute("SELECT id FROM recipe ORDER BY id DESC")]

    # Which recipes pass the current filter, and how often each tag is used
    names_of = {r["id"]: dict(zip(KINDS, map(set, rest))) for r, *rest in recipes}
    matching = {
        rid
        for rid, names in names_of.items()
        if all(inc <= names[k] and not exc & names[k] for k, (inc, exc) in filters.items())
    }
    usage = {k: {} for k in KINDS}
    hits = {k: {} for k in KINDS}
    for rid, names in names_of.items():
        for k, ns in names.items():
            for n in ns:
                usage[k][n] = usage[k].get(n, 0) + 1
                if rid in matching:
                    hits[k][n] = hits[k].get(n, 0) + 1
    TOP = 20  # how many of the most used ingredients show before "Show all"

    def changed(kind, inc, exc):
        f = dict(filters)
        f[kind] = (inc, exc)
        return filter_url(f)

    def chip(kind, t, extra=False):
        # Click cycle: off -> include (green) -> exclude (red) -> off
        inc, exc = filters[kind]
        count = ""
        if t in inc:
            cls, href, tip = "on", changed(kind, inc - {t}, exc | {t}), "Click to exclude"
        elif t in exc:
            cls, href, tip = "off", changed(kind, inc, exc - {t}), "Click to clear"
        else:
            n = hits[kind].get(t, 0)
            cls, href = ("dead" if n == 0 else ""), changed(kind, inc | {t}, exc)
            tip = (
                f"{n} recipe{'' if n == 1 else 's'} in the current results have this"
                if n
                else "None of the current results have this"
            )
            count = f"<small>{n}</small>"
        cls += " extra" if extra else ""
        return (
            f'<a class="tag {cls}" title="{tip}" data-name="{escape(t.lower())}" '
            f'href="{escape(href)}">{escape(t)}{count}</a>'
        )

    facet_html = {}
    for kind, heading, clear_text in (
        ("category", 'Categories <a href="/categories">edit</a>', "Clear category filters"),
        ("ingredient", "Ingredients", "Clear ingredient filters"),
    ):
        names = groups[kind]
        inc, exc = filters[kind]
        if not names and not inc | exc:
            continue
        top = (
            set(sorted(names, key=lambda n: (-usage[kind].get(n, 0), n))[:TOP]) if kind == "ingredient" else set(names)
        )
        search = (
            f'<input class="facet-search" type="search" placeholder="Search {len(names)} ingredients…">'
            if kind == "ingredient"
            else ""
        )
        more = (
            (
                f'<a href="#" class="more" data-all="Show all ({len(names)})" data-few="Show most used">'
                f"Show all ({len(names)})</a>"
            )
            if len(names) > TOP and kind == "ingredient"
            else ""
        )
        n_active = len(inc | exc)
        clear = (
            (
                f'<p class="clear"><a href="{escape(changed(kind, set(), set()))}">{clear_text}</a>'
                f' <span class="hint">({n_active})</span></p>'
            )
            if n_active
            else ""
        )
        facet_html[kind] = (
            f'<div class="facet" data-key="{kind}"><h2><span class="arrow">▾</span>{heading}</h2>'
            f'{search}<div class="chips">{"".join(chip(kind, t, t not in top) for t in names)}</div>'
            f'{more}<p class="hint nomatch-note" hidden>No ingredients match.</p>{clear}</div>'
        )
    # Paging: per_row x rows per page (or a count when "auto"; 0 = all)
    per_row, show = grid_settings()
    shown_recipes = [x for x in recipes if x[0]["id"] in matching]
    per_page = (show if per_row == "auto" else show * int(per_row)) if show else 0
    pages = max(1, -(-len(shown_recipes) // per_page)) if per_page else 1
    page_no = min(max(page_no, 1), pages)
    if per_page:
        start = (page_no - 1) * per_page
        page_recipes = shown_recipes[start : start + per_page]
    else:
        start, page_recipes = 0, shown_recipes
    cards = ""
    for r, tags, ings in page_recipes:
        if r["video"]:  # video wins over picture; plays silently while you hover the card
            media = f'<video src="/videos/{r["video"]}#t=0.5" preload="metadata" muted loop playsinline disablepictureinpicture></video>'
        elif r["picture"]:
            media = f'<img src="/pictures/{r["picture"]}" alt="" loading="lazy">'
        else:
            media = '<span class="none"></span>'
        cards += (
            f'<article class="card"><a class="media" href="/recipe/{r["id"]}">{media}</a>'
            f'<a href="/recipe/{r["id"]}"><b>{escape(r["title"])}</b></a>'
            f"<div>{''.join(f'<span class=tag>{escape(t)}</span>' for t in tags)}</div></article>"
        )
    filtering = any(inc or exc for inc, exc in filters.values())
    empty = "No recipes match these filters." if filtering else "No recipes yet. Press New recipe to add one."

    # Page buttons (filters are kept; changing a filter starts again at page 1)
    base = filter_url(filters)
    page_url = lambda n: base + ("&" if base != "/?" else "") + f"page={n}"
    pager = ""
    if pages > 1:
        nums = sorted({1, pages, *range(max(1, page_no - 2), min(pages, page_no + 2) + 1)})
        links, last = [], 0
        for n in nums:
            if n - last > 1:
                links.append('<span class="gap">…</span>')
            links.append(
                f'<span class="cur">{n}</span>' if n == page_no else f'<a href="{escape(page_url(n))}">{n}</a>'
            )
            last = n
        prev = f'<a href="{escape(page_url(page_no - 1))}">« Previous</a>' if page_no > 1 else ""
        nxt = f'<a href="{escape(page_url(page_no + 1))}">Next »</a>' if page_no < pages else ""
        pager = (
            f'<nav class="pager">{prev}{"".join(links)}{nxt}'
            f'<a href="#" id="showAll" title="Show every recipe on one page">Show all</a></nav>'
            f'<p class="hint shown">Showing {start + 1}–{start + len(page_recipes)} of {len(shown_recipes)}</p>'
        )
    elif shown_recipes:
        pager = (
            f'<p class="hint shown">Showing all {len(shown_recipes)} recipe{"" if len(shown_recipes) == 1 else "s"}</p>'
        )

    grid_style = "" if per_row == "auto" else f' style="grid-template-columns:repeat({per_row},minmax(0,1fr))"'
    show_opts = (
        [(c, f"{c}") for c in SHOW_AUTO]
        if per_row == "auto"
        else [(r, f"{r} rows ({r * int(per_row)})") for r in SHOW_ROWS]
    )
    controls = (
        '<label class="gridopt">Per row <select id="perRow">'
        + "".join(
            f'<option value="{v}"{" selected" if v == per_row else ""}>{"Auto" if v == "auto" else v}</option>'
            for v in PER_ROW
        )
        + '</select></label><label class="gridopt">Show <select id="showN">'
        + "".join(f'<option value="{v}"{" selected" if v == show else ""}>{label}</option>' for v, label in show_opts)
        + f'<option value="0"{" selected" if show == 0 else ""}>All</option></select></label>'
    )

    with db() as con:
        area = layout_area(
            "home",
            con,
            (
                (
                    "category",
                    "Categories",
                    facet_html.get(
                        "category",
                        '<div class="facet" data-key="category"><h2>Categories '
                        '<a href="/categories">edit</a></h2></div>',
                    ),
                    False,
                ),
                (
                    "ingredient",
                    "Ingredients",
                    facet_html.get("ingredient", "No ingredient tags yet. This panel is hidden when locked."),
                    "ingredient" not in facet_html,
                ),
                (
                    "recipes",
                    "Recipes",
                    f'<div class="grid"{grid_style}>{cards}</div>{"" if cards else f"<p>{empty}</p>"}{pager}',
                    False,
                ),
            ),
        )
    return page("My recipes", layout_tools("home", controls) + area + FACET_JS)
