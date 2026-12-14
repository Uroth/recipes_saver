"""Showing, adding, editing and deleting recipes."""

import json
import shutil
import uuid
from html import escape

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.responses import RedirectResponse

from ..config import PICTURES, VIDEOS
from ..db import db
from ..media import PENDING, PENDING_PIC, remove_picture_file, remove_video, store_picture
from ..prefs import UNIT_MODES, unit_mode
from ..routes.home import one_filter
from ..routes.macros import macros_panel
from ..tags import MAX_CATEGORIES, category_list, get_recipe, set_tags, tag_key, valid_categories
from ..ui import DETECT_JS, MACROS_JS, PARSE_JS, UNITS_JS, layout_area, layout_tools, page

router = APIRouter()


@router.get("/recipe/{rid}")
def show_recipe(rid: int):
    with db() as con:
        r, cats, ings = get_recipe(con, rid)
    video = (
        f'<video class="big" src="/videos/{r["video"]}" controls playsinline disablepictureinpicture controlslist="nopictureinpicture"></video>'
        if r["video"]
        else f'<img class="big" src="/pictures/{r["picture"]}" alt="">'
        if r["picture"]
        else ""
    )
    links = "".join(f'<a class="tag" href="{escape(one_filter("category", t))}">{escape(t)}</a>' for t in cats)
    ing_links = "".join(
        f'<a class="tag ing" href="{escape(one_filter("ingredient", t))}">{escape(t)}</a>' for t in ings
    )
    source = (
        f'<p><a href="{escape(r["link"])}" target="_blank" rel="noopener">Open original recipe</a></p>'
        if r["link"]
        else ""
    )
    units = unit_mode()
    with db() as con:
        area = layout_area(
            "recipe",
            con,
            (
                (
                    "video",
                    "🎬 Video",
                    video or "No video or picture on this recipe. This panel is hidden when locked.",
                    not video,
                ),
                (
                    "ingredients",
                    "🥕 Ingredients",
                    f'<h2>Ingredients</h2><div class="portions">Portions '
                    f'<button type="button" id="portMinus" aria-label="Fewer portions">−</button>'
                    f'<input id="portions" type="number" min="0.5" step="0.5" value="{r["portions"]}" aria-label="Portions">'
                    f'<button type="button" id="portPlus" aria-label="More portions">+</button>'
                    f'<span class="hint">Recipe is for {r["portions"]}<a href="#" id="portReset" hidden> · Reset</a></span></div>'
                    f"<p>{ing_links}</p>"
                    f'<div class="units" role="group" aria-label="Units">'
                    + "".join(
                        f'<button type="button" data-units="{k}"{" class=on" if k == units else ""}>{label}</button>'
                        for k, label in UNIT_MODES
                    )
                    + f'</div><div class="text conv-text" id="ingText" data-counts="1">{escape(r["ingredients"])}</div>',
                    False,
                ),
                (
                    "instructions",
                    "📝 Instructions",
                    f'<h2>Instructions</h2><div class="text conv-text" id="insText">{escape(r["instructions"])}</div>',
                    False,
                ),
                ("macros", "📊 Macros", macros_panel(con, r), False),
            ),
        )
    return page(
        r["title"],
        f"""<h1>{escape(r["title"])}</h1><p>{links}</p>{source}
{layout_tools("recipe")}{area}
<script>const UNIT_MODE = {json.dumps(units)}, BASE_PORTIONS = {json.dumps(r["portions"] or 1)};</script>{UNITS_JS}{MACROS_JS}
<p><a class="button" href="/recipe/{rid}/edit">Edit recipe</a></p>
<form method="post" action="/recipe/{rid}/delete" onsubmit="return confirm('Delete this recipe and its video and picture?')">
<button class="danger">Delete recipe</button></form>""",
    )


CONFIRM_REPLACE = """
<dialog id="replace" style="background:var(--card);color:var(--ink);border:1px solid var(--line);border-radius:10px">
<p>Saving with a new video will delete the old video. Are you sure?</p>
<form method="dialog"><button value="yes" class="danger">Yes</button> <button value="no" autofocus>No</button></form>
</dialog>
<script>
{ // own block so names here can't clash with other scripts on the page
const file = document.querySelector('input[name=video]'), box = document.getElementById('replace');
file.addEventListener('change', () => {
  if (!file.files.length) return;
  box.returnValue = '';
  box.showModal();
});
box.addEventListener('close', () => { if (box.returnValue !== 'yes') file.value = ''; });
}
</script>"""


def cat_box(name, checked=False):
    return (
        f'<label><input type="checkbox" name="categories" value="{escape(name)}"'
        f"{' checked' if checked else ''}>{escape(name)}</label>"
    )


def recipe_form(action, all_cats, r=None, cats=(), ings=()):
    v = lambda key: escape(str(r[key])) if r else ""
    with db() as con:  # ingredient tags used by other recipes (for the "new tag" highlighting)
        known_keys = sorted(
            {
                tag_key(t["name"])
                for t in con.execute(
                    "SELECT DISTINCT name FROM tag WHERE kind='ingredient' AND recipe_id<>?", (r["id"] if r else -1,)
                )
            }
        )
    note = " (leave empty to keep the current one)" if r and r["video"] else ""
    has_video = bool(r and r["video"])
    getvideo = "" if has_video else " checked"
    replace_note = " (replaces the current video when you save)" if has_video else ""
    cancel_url = f"/recipe/{r['id']}" if r else "/"
    return (
        f"""<form method="post" action="{action}" enctype="multipart/form-data">
<label>Name<input name="title" required value="{v("title")}"></label>
<label>Portions<input name="portions" type="number" min="1" value="{v("portions") or 4}"></label>
<label>Facebook, YouTube or recipe page link<input name="link" value="{v("link")}"></label>
<p><button type="button" id="detect">Auto-detect recipe from link</button>
<label style="display:inline;margin-left:1rem"><input type="checkbox" id="getVideo" style="display:inline;width:auto"{getvideo}>
 Also download the video{replace_note}</label></p>
<p id="detected"></p><p id="videoStatus"></p>
<input type="hidden" name="downloaded_video" id="downloaded" autocomplete="off">
<video id="preview" class="big" controls playsinline hidden disablepictureinpicture controlslist="nopictureinpicture"></video>
<label>Paste the video description here (helps when the link can't be read)<textarea id="desc" rows="4"></textarea></label>
<p><button type="button" id="parse">Add ingredients from description</button> <span id="parsed"></span></p>
<label>Ingredients, one per line<textarea name="ingredients" rows="8">\n{v("ingredients")}</textarea></label>
<label>Instructions<textarea name="instructions" rows="10">\n{v("instructions")}</textarea></label>
<p style="margin-bottom:0">Meal categories (Auto-detect picks up to {MAX_CATEGORIES}, click to add more) ·
<a href="/categories" target="_blank">edit list (opens in a new tab)</a></p>
<div class="cats" id="cats">{"".join(cat_box(c, c in cats) for c in all_cats)}</div>
<p class="newcat"><input id="newCat" placeholder="New category" maxlength="60"
 style="display:inline;width:14rem"> <button type="button" id="addCat">Add category</button>
 <span id="newCatStatus" class="hint"></span></p>
<div id="suggestBox"></div>
<label>Ingredient tags for filtering, separated by commas<input name="ingredient_tags" placeholder="eggs, chicken, pasta" value="{escape(", ".join(ings))}"></label>
<div class="tagprev" id="tagPreview" aria-live="polite"></div>
<p><button type="button" id="ingTags">Make ingredient tags from the ingredient list</button> <span id="ingStatus"></span></p>
<script>
{{  // chips under the tag box: amber = a new tag that no other recipe has yet
  const KNOWN = new Set({json.dumps(known_keys)});
  const box = document.querySelector('input[name="ingredient_tags"]'), out = document.getElementById('tagPreview');
  const key = t => {{
    const w = t.trim().replace(/\\s+/g, ' ').toLowerCase().replace(/-/g, ' ').split(' '), last = w.pop() || '';
    const one = last.length > 4 && last.endsWith('ies') ? last.slice(0, -3) + 'y'
      : last.length > 4 && /(oes|ches|shes|sses|xes)$/.test(last) ? last.slice(0, -2)
      : last.length > 3 && last.endsWith('s') && !/(ss|us|is)$/.test(last) ? last.slice(0, -1) : last;
    return [...w, one].join(' ');
  }};
  const draw = () => {{
    out.innerHTML = '';
    const tags = box.value.split(',').map(t => t.trim()).filter(Boolean);
    let fresh = 0;
    for (const t of tags) {{
      const s = document.createElement('span'), isNew = !KNOWN.has(key(t));
      s.className = 'tagchip' + (isNew ? ' new' : ''); s.textContent = t;
      if (isNew) {{ s.title = 'New tag: no other recipe has it yet'; fresh++; }}
      out.append(s);
    }}
    if (fresh) {{ const h = document.createElement('span'); h.className = 'hint';
      h.textContent = `${{fresh}} new tag${{fresh === 1 ? '' : 's'}} (no other recipe has ${{fresh === 1 ? 'it' : 'them'}} yet)`; out.append(h); }}
  }};
  box.addEventListener('input', draw);
  draw();
}}
</script>
<label>MP4 video{note}<input type="file" name="video" accept="video/mp4,.mp4"></label>
<div class="picbox"><img id="picPreview" alt=""{"" if r and r["picture"] else " hidden"}{f' src="/pictures/{r["picture"]}"' if r and r["picture"] else ""}>
<div style="flex:1"><label style="margin-bottom:.4rem">Picture (shown when the recipe has no video) · JPG, PNG or WebP
<input type="file" name="picture" id="picFile" accept="image/jpeg,image/png,image/webp,.jpg,.jpeg,.png,.webp"></label>
{'<label style="margin:0"><input type="checkbox" name="remove_picture" value="1" style="display:inline;width:auto"> Remove the current picture</label>' if r and r["picture"] else ""}
<span id="picStatus" class="hint"></span></div></div>
<input type="hidden" name="downloaded_picture" id="downloadedPic" autocomplete="off">
<dialog id="keyDialog" style="background:var(--card);color:var(--ink);border:1px solid var(--line);border-radius:10px;max-width:30rem">
<h2 style="margin-top:0">Gemini API key needed</h2>
<p>Auto-detect uses Google's Gemini to read the recipe, so it needs your API key first.
It is stored encrypted on this PC, and only its beginning is ever shown.</p>
<p><a href="https://aistudio.google.com/apikey" target="_blank" rel="noopener">Get a free key from Google AI Studio</a></p>
<input type="password" id="dlgKey" placeholder="Paste your API key" autocomplete="off">
<p id="dlgMsg" class="hint"></p>
<p><button type="button" id="dlgSave">Save key and continue</button>
<button type="button" class="danger" id="dlgCancel">Cancel</button></p>
</dialog>
<button id="save">Save recipe</button>
<a class="button" id="cancel" href="{cancel_url}" style="background:var(--red)">Cancel</a>
</form>"""
        + PARSE_JS
        + DETECT_JS
        + (CONFIRM_REPLACE if r and r["video"] else "")
    )


@router.get("/new")
def new_recipe():
    with db() as con:
        cats = category_list(con)
    return page("New recipe", "<h1>New recipe</h1>" + recipe_form("/save", cats))


@router.get("/recipe/{rid}/edit")
def edit_recipe(rid: int):
    with db() as con:
        r, cats, ings = get_recipe(con, rid)
        all_cats = category_list(con)
    return page("Edit recipe", "<h1>Edit recipe</h1>" + recipe_form(f"/save?rid={rid}", all_cats, r, cats, ings))


@router.post("/save")
def save_recipe(
    rid: int | None = None,
    title: str = Form(...),
    portions: int = Form(4),
    ingredients: str = Form(""),
    instructions: str = Form(""),
    ingredient_tags: str = Form(""),
    categories: list[str] = Form([]),
    video: UploadFile | None = File(None),
    link: str = Form(""),
    downloaded_video: str = Form(""),
    picture: UploadFile | None = File(None),
    downloaded_picture: str = Form(""),
    remove_picture: bool = Form(False),
):
    link = link.strip()
    if link and not link.lower().startswith(("http://", "https://")):
        link = "https://" + link
    has_video = bool(video and video.filename)
    if has_video and not video.filename.lower().endswith(".mp4"):
        raise HTTPException(400, "Only .mp4 files can be uploaded")
    pic_data = picture.file.read(30_000_000) if picture and picture.filename else b""
    old = name = old_pic = pic = None
    with db() as con:
        if rid is None:
            rid = con.execute("INSERT INTO recipe(title) VALUES(?)", (title,)).lastrowid
        else:
            current = get_recipe(con, rid)[0]
            old = name = current["video"]
            old_pic = pic = current["picture"]
        if pic_data:
            pic = store_picture(pic_data, f"{rid}-{uuid.uuid4().hex[:8]}.jpg")
        elif PENDING_PIC.fullmatch(downloaded_picture) and (PICTURES / downloaded_picture).exists():
            pic = f"{rid}-{uuid.uuid4().hex[:8]}.jpg"
            (PICTURES / downloaded_picture).rename(PICTURES / pic)
        elif remove_picture:
            pic = None
        if has_video:
            name = f"{rid}-{uuid.uuid4().hex[:8]}.mp4"
            with open(VIDEOS / name, "wb") as out:
                shutil.copyfileobj(video.file, out)
        elif PENDING.fullmatch(downloaded_video) and (VIDEOS / downloaded_video).exists():
            name = f"{rid}-{uuid.uuid4().hex[:8]}.mp4"
            (VIDEOS / downloaded_video).rename(VIDEOS / name)
        con.execute(
            "UPDATE recipe SET title=?, portions=?, ingredients=?, instructions=?, video=?, link=?, "
            "picture=? WHERE id=?",
            (title, portions, ingredients, instructions, name, link, pic, rid),
        )
        set_tags(
            con,
            rid,
            categories=valid_categories(con, categories),
            ingredients=[t for t in ingredient_tags.split(",") if t.strip()],
        )
    if old != name:
        remove_video(old)
    if old_pic != pic:
        remove_picture_file(old_pic)
    return RedirectResponse(f"/recipe/{rid}", status_code=303)


@router.post("/recipe/{rid}/delete")
def delete_recipe(rid: int):
    with db() as con:
        r = get_recipe(con, rid)[0]
        con.execute("DELETE FROM recipe WHERE id=?", (rid,))
    remove_video(r["video"])
    remove_picture_file(r["picture"])
    return RedirectResponse("/", status_code=303)
