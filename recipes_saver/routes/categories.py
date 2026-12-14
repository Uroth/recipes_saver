"""The editable list of meal categories."""

import json
from html import escape

from fastapi import APIRouter, Body, HTTPException, Request
from fastapi.responses import RedirectResponse

from ..db import db
from ..tags import MAX_CATEGORIES, category_list, get_recipe, set_tags
from ..ui import page

router = APIRouter()


@router.post("/categories/add")
def add_category(name: str = Body(..., embed=True), recipe: int | None = Body(None)):
    """Adds a category (e.g. one Gemini suggested) to the end of the list; can also put it on a recipe."""
    name = " ".join(name.split())[:60]
    if not name:
        raise HTTPException(400, "Empty name.")
    with db() as con:
        existing = {c.lower(): c for c in category_list(con)}
        if name.lower() in existing:
            name = existing[name.lower()]
        else:
            last = con.execute("SELECT COALESCE(MAX(position), -1) FROM category").fetchone()[0]
            con.execute("INSERT INTO category VALUES(?,?)", (name, last + 1))
        if recipe is not None:
            cats = [c for c in get_recipe(con, recipe)[1] if c != name] + [name]
            set_tags(con, recipe, categories=cats)
    return {"name": name}


@router.get("/categories.json")
def categories_json():
    with db() as con:
        return category_list(con)


@router.get("/categories")
def categories_page():
    with db() as con:
        cats = category_list(con)
        counts = dict(con.execute("SELECT name, COUNT(*) FROM tag WHERE kind='category' GROUP BY name").fetchall())
        recipe_ids = [r["id"] for r in con.execute("SELECT id FROM recipe ORDER BY id")]
    rows = "".join(
        f'<tr><td><input type="hidden" name="old" value="{escape(c)}">'
        f'<input type="text" name="name" value="{escape(c)}"></td>'
        f'<td><button type="button" class="up" title="Move up">↑</button> '
        f'<button type="button" class="down" title="Move down">↓</button></td>'
        f'<td class="hint">{counts.get(c, 0)} recipe{"" if counts.get(c, 0) == 1 else "s"}</td>'
        f'<td><button type="button" class="danger del" data-name="{escape(c)}" data-count="{counts.get(c, 0)}">'
        "Delete</button></td></tr>"
        for c in cats
    )
    return page(
        "Meal categories",
        f"""<h1>Meal categories</h1>
<p>Gemini picks up to {MAX_CATEGORIES} of these for each recipe, and you can add more on the recipe form. Renaming a category updates every recipe that uses it.</p>
<form method="post" action="/categories">
<table class="catlist"><tbody id="rows">{rows}</tbody></table>
<label style="margin-top:1rem">Add new categories (one per line)<textarea name="new" rows="3"></textarea></label>
<button>Save categories</button></form>

<h2>Re-tag all recipes</h2>
<p>Asks Gemini to give each of your {len(recipe_ids)} recipes new categories from this list and new ingredient tags.
Save any changes to the list above first.</p>
<p><button type="button" id="retagAll">Re-tag all recipes</button></p>
<div id="retagLog"></div>
<script>
const rows = document.getElementById('rows');
rows.addEventListener('click', e => {{
  const tr = e.target.closest('tr');
  if (e.target.classList.contains('up') && tr.previousElementSibling) rows.insertBefore(tr, tr.previousElementSibling);
  if (e.target.classList.contains('down') && tr.nextElementSibling) rows.insertBefore(tr.nextElementSibling, tr);
}});
// Delete one category right away (other unsaved changes in the list stay as they are)
rows.addEventListener('click', async e => {{
  const btn = e.target.closest('button.del');
  if (!btn) return;
  const name = btn.dataset.name, n = +btn.dataset.count;
  if (!confirm(`Delete the category "${{name}}"?` + (n ? ` It is removed from ${{n}} recipe${{n === 1 ? '' : 's'}}.` : ''))) return;
  btn.disabled = true;
  const resp = await fetch('/categories/delete', {{method: 'POST', headers: {{'Content-Type': 'application/json'}},
                                                  body: JSON.stringify({{name}})}});
  if (resp.ok) btn.closest('tr').remove();
  else {{ btn.disabled = false; alert('Could not delete it. Try again.'); }}
}});
const ids = {json.dumps(recipe_ids)};
const esc = t => t.replace(/[&<>"]/g, c => ({{'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;'}})[c]);
document.getElementById('retagAll').addEventListener('click', async () => {{
  if (!confirm('Re-tag all ' + ids.length + ' recipes? This replaces their categories and ingredient tags.')) return;
  const btn = document.getElementById('retagAll'), log = document.getElementById('retagLog');
  btn.disabled = true; log.innerHTML = '';
  for (const [i, id] of ids.entries()) {{
    const line = document.createElement('p');
    line.textContent = `(${{i + 1}}/${{ids.length}}) Working…`;
    log.append(line);
    try {{
      const resp = await fetch(`/recipe/${{id}}/retag`, {{method: 'POST'}});
      const d = await resp.json();
      if (!resp.ok) throw new Error(d.detail || 'Failed');
      line.innerHTML = `✔ <a href="/recipe/${{id}}">${{esc(d.title)}}</a>: <b>${{esc(d.categories.join(', ') || 'no category')}}</b>`;
      if (d.suggested_category) line.append(suggestion(d.suggested_category, id));
    }} catch (err) {{
      line.textContent = `✖ Recipe ${{id}}: ${{err.message}}`;
    }}
  }}
  log.append(Object.assign(document.createElement('p'), {{textContent: 'Done.'}}));
  btn.disabled = false;
}});
function suggestion(name, id) {{
  const box = document.createElement('div');
  box.className = 'suggest';
  box.innerHTML = `Gemini suggests a new category: <b>${{esc(name)}}</b> `;
  const add = Object.assign(document.createElement('button'), {{type: 'button', textContent: 'Add and use it'}});
  const skip = Object.assign(document.createElement('button'), {{type: 'button', textContent: 'Ignore'}});
  add.onclick = async () => {{
    const resp = await fetch('/categories/add', {{method: 'POST', headers: {{'Content-Type': 'application/json'}},
                                                 body: JSON.stringify({{name, recipe: id}})}});
    box.textContent = resp.ok ? `✔ Added "${{name}}" and put it on this recipe. Reload to see it in the list.`
                              : '✖ Could not add it.';
  }};
  skip.onclick = () => box.remove();
  box.append(add, ' ', skip);
  return box;
}}
</script>""",
    )


@router.post("/categories/delete")
def delete_category(name: str = Body(..., embed=True)):
    """Removes a meal category from the list and from every recipe."""
    with db() as con:
        if not con.execute("SELECT 1 FROM category WHERE name=?", (name,)).fetchone():
            raise HTTPException(404, "That category doesn't exist (any more).")
        con.execute("DELETE FROM category WHERE name=?", (name,))
        con.execute("DELETE FROM tag WHERE kind='category' AND name=?", (name,))
    return {"ok": True}


@router.post("/categories")
async def save_categories(request: Request):
    data = await request.form()
    old, names = data.getlist("old"), data.getlist("name")
    new = [" ".join(n.split())[:60] for n in str(data.get("new") or "").splitlines()]
    if len(old) != len(names) or not (old or any(new)):
        return RedirectResponse("/categories", status_code=303)  # empty or broken form: change nothing
    with db() as con:
        final = []
        for o, n in zip(old, names):
            n = " ".join(str(n).split())[:60]
            if not n:  # name emptied: remove the category
                con.execute("DELETE FROM category WHERE name=?", (o,))
                con.execute("DELETE FROM tag WHERE kind='category' AND name=?", (o,))
                continue
            if n.lower() in {f.lower() for f in final}:  # renamed onto another one: merge them
                n = next(f for f in final if f.lower() == n.lower())
            if n != o:
                con.execute("UPDATE OR IGNORE tag SET name=? WHERE kind='category' AND name=?", (n, o))
                con.execute("DELETE FROM tag WHERE kind='category' AND name=?", (o,))
                con.execute("DELETE FROM category WHERE name=?", (o,))
            final.append(n)
        for n in new:
            if n and n.lower() not in {f.lower() for f in final}:
                final.append(n)
        con.execute("DELETE FROM category")
        con.executemany("INSERT INTO category VALUES(?,?)", [(n, i) for i, n in enumerate(final)])
    return RedirectResponse("/categories", status_code=303)
