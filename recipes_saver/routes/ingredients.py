"""The Ingredients page, food database pages, and clear-and-rebuild."""

import shutil
import sqlite3
import time
import uuid
from html import escape
from pathlib import Path

from fastapi import APIRouter, Body, File, HTTPException, UploadFile

from ..config import DATA, FOOD_DBS
from ..db import db
from ..fooddb import FOOD_DB_INFO, food_db_meta, food_rows, food_url, import_food_file, search_foods
from ..labels import parse_label
from ..nutrition import GEMINI_SOURCE, LOOKUP_MODES, NUTRIENTS, from_mode, lookup_source, lookup_values, save_nutrition
from ..ui import page

router = APIRouter()


@router.get("/ingredients")
def ingredients_page():
    with db() as con:
        rows = con.execute("""SELECT i.*, (SELECT COUNT(DISTINCT recipe_id) FROM recipe_macro_line l
                              WHERE l.ingredient = i.name) AS used FROM ingredient_info i ORDER BY i.name""").fetchall()
    body = ""
    for r in rows:
        inputs = "".join(
            f'<td><input type="number" min="0" step="0.1" data-k="{k}" value="{(r[k] or 0):g}" '
            f'aria-label="{label} per 100 g"></td>'
            for k, label, _ in NUTRIENTS
        )
        if r["edited"]:
            src = '<span class="mine">Edited by you</span>'
        elif r["picked"]:
            src = (
                f'<a href="{escape(r["source_url"] or "")}" target="_blank" rel="noopener">{escape(r["source"] or "")}</a><br>'
                + (
                    '<span class="picked">Chosen by you</span>'
                    if r["picked"] == 1
                    else '<span class="auto">Matched automatically</span>'
                )
            )
        elif r["source_url"]:
            src = f'<a href="{escape(r["source_url"])}" target="_blank" rel="noopener">{escape(r["source"] or "Source")}</a>'
        else:
            src = escape(r["source"] or "Gemini estimate")
        delete = "" if r["used"] else ' <button type="button" class="danger" data-act="delete">Delete</button>'
        body += (
            f'<tr data-name="{escape(r["name"])}"><td><b>{escape(r["name"])}</b></td>{inputs}'
            f'<td class="src">{src}<br><span class="hint">{(r["updated"] or "")[:10]}</span></td>'
            f'<td class="used">{r["used"]}</td><td><button type="button" data-act="save">Save</button> '
            f'<button type="button" data-act="lookup" class="lock" style="background:transparent;color:var(--ink);'
            f'border:1px solid var(--line)">Look up again</button> '
            f'<button type="button" data-act="pick" class="lock" style="background:transparent;color:var(--ink);'
            f'border:1px solid var(--line)" title="Choose the food from Livsmedelsverket or USDA">Food databases</button> '
            f'<button type="button" data-act="google" class="lock" style="background:transparent;color:var(--ink);'
            f'border:1px solid var(--line)" title="Open a Google search in a new tab">Google</button> '
            f'<button type="button" data-act="paste" class="lock" style="background:transparent;color:var(--ink);'
            f'border:1px solid var(--line)" title="Paste a nutrition table copied from a web page">Paste values</button>'
            f'{delete}<br><span class="hint msg"></span></td></tr>'
        )
    sort_th = lambda key, label, unit="": (
        f'<th data-sort="{key}" aria-sort="none"><button type="button" class="sortbtn">'
        f'<span class="lbl">{label}<span class="arrow"></span></span><span class="hint unit">{unit or "&nbsp;"}</span>'
        f"</button></th>"
    )
    heads = "".join(sort_th(k, label, unit) for k, label, unit in NUTRIENTS)
    empty = (
        "<p>No ingredients saved yet. They are added when you press <b>Calculate macros</b> on a recipe.</p>"
        if not rows
        else ""
    )
    return page(
        "Ingredients",
        f"""<h1>Ingredients</h1>
<p>Nutrition per 100 g for every ingredient the app knows. These values are reused by all your recipes:
change one here and every recipe using it updates. Your own edits are never replaced automatically.
New ingredients get Gemini's estimate for the food as bought. Use <b>Food databases</b> to choose the exact food
from Livsmedelsverket or USDA instead (those are kept by Update all), or <b>Google</b> to check a value yourself.</p>
<p><input type="search" id="ingSearch" placeholder="Search {len(rows)} ingredients…" style="max-width:20rem">
<a href="/ingredients/rebuild" style="margin-left:1rem">Clear and rebuild all ingredients…</a></p>
{empty}<table class="ingr"{" hidden" if not rows else ""}><thead><tr>{sort_th("name", "Ingredient")}{heads}{sort_th("source", "Source")}{sort_th("used", "Recipes")}
<th><div class="split"><button type="button" id="updateAll" title="Update every ingredient that isn't from the selected source yet (your edits and foods you chose are skipped)">Update all</button><button type="button" id="updateMore" aria-label="More update options" aria-expanded="false" title="More options">▾</button>
<div class="splitmenu" id="updateMenu" hidden><button type="button" class="danger" id="forceAll">Force update all</button>
<p class="hint">Updates every ingredient from the selected source, also the ones already from it, the foods you chose and the values you edited yourself.</p></div></div>
<select id="updateSrc" aria-label="Where new ingredients, Update all and Look up again get values from"
 title="Where new ingredients, Update all and Look up again get values from">{"".join(f'<option value="{k}"{" selected" if k == lookup_source() else ""}>{v[0]}</option>' for k, v in LOOKUP_MODES.items())}</select>
<span class="hint" id="updateAllMsg"></span></th></tr></thead>
<tbody>{body}</tbody></table>
<dialog id="paste-dlg" aria-labelledby="psTitle">
<h2 id="psTitle" style="margin:0">Paste values</h2>
<p class="hint" style="margin:.3rem 0 .5rem">Copy the nutrition table from a web page or label (per 100 g) and paste it here.
Swedish and English both work.</p>
<textarea id="psText" aria-label="Nutrition text"></textarea>
<div id="psResult"></div>
<p style="margin:.6rem 0 0;text-align:right"><button type="button" id="psRead">Read values</button>
<button type="button" id="psSave" hidden>Save these values</button>
<button type="button" class="danger" id="psClose">Cancel</button></p>
</dialog>
<dialog id="picker-dlg" aria-labelledby="pkTitle">
<h2 id="pkTitle" style="margin:0">Choose a food</h2>
<p class="hint" style="margin:.3rem 0 0">Search in English for USDA, in Swedish for Livsmedelsverket (e.g. "lök gul",
"kyckling lår"). Values are per 100 g.</p>
<div class="bar"><input type="search" id="pkQ" aria-label="Search the food databases">
<select id="pkSrc" aria-label="Which database"><option value="">All databases</option>
<option value="livsmedelsverket">Livsmedelsverket</option><option value="usda">USDA</option></select></div>
<ul id="pkList"></ul><p class="hint" id="pkMsg"></p>
<p style="margin:.6rem 0 0;text-align:right"><button type="button" class="danger" id="pkClose">Cancel</button></p>
</dialog>
<script>
{{
const post = async (url, body) => {{
  const r = await fetch(url, {{method: 'POST', headers: {{'Content-Type': 'application/json'}}, body: JSON.stringify(body)}});
  const d = await r.json().catch(() => ({{}}));
  if (!r.ok) throw new Error(typeof d.detail === 'string' ? d.detail : 'Something went wrong.');
  return d;
}};
// Update all: asks Gemini in batches of 10. Normally rows you edited yourself and rows that already have a
// Gemini estimate are skipped;
// "Force update all" (behind the ▾ arrow) replaces those too.
// Sort by clicking a column heading (click again to reverse); remembered in this browser
{{
  const tbody = document.querySelector('table.ingr tbody');
  const coll = new Intl.Collator('sv', {{numeric: true, sensitivity: 'base'}});
  const value = (tr, key) => key === 'name' ? tr.dataset.name
    : key === 'source' ? tr.querySelector('.src').childNodes[0]?.textContent.trim() || ''
    : key === 'used' ? +tr.querySelector('td.used').textContent
    : +(tr.querySelector(`input[data-k="${{key}}"]`)?.value || 0);
  const sortBy = (key, dir) => {{
    const rows = [...tbody.rows];
    rows.sort((a, b) => {{
      const x = value(a, key), y = value(b, key);
      const c = typeof x === 'number' ? x - y : coll.compare(x, y);
      return (c || coll.compare(a.dataset.name, b.dataset.name) * (dir === 'asc' ? 1 : -1)) * (dir === 'asc' ? 1 : -1);
    }});
    tbody.append(...rows);
    document.querySelectorAll('table.ingr th[data-sort]').forEach(th => {{
      const on = th.dataset.sort === key;
      th.setAttribute('aria-sort', on ? (dir === 'asc' ? 'ascending' : 'descending') : 'none');
      th.querySelector('.arrow').textContent = on ? (dir === 'asc' ? ' ▲' : ' ▼') : '';
    }});
    try {{ localStorage.setItem('ingSort', JSON.stringify([key, dir])); }} catch (e) {{}}
  }};
  document.querySelectorAll('table.ingr th[data-sort]').forEach(th => th.querySelector('button').addEventListener('click', () => {{
    const key = th.dataset.sort, cur = th.getAttribute('aria-sort');
    // text starts A→Z, numbers start with the highest
    const dir = cur === 'none' ? (key === 'name' || key === 'source' ? 'asc' : 'desc') : cur === 'ascending' ? 'desc' : 'asc';
    sortBy(key, dir);
  }}));
  let saved = null;
  try {{ saved = JSON.parse(localStorage.getItem('ingSort') || 'null'); }} catch (e) {{}}
  if (saved && document.querySelector(`table.ingr th[data-sort="${{saved[0]}}"]`)) sortBy(saved[0], saved[1]);
  else sortBy('name', 'asc');
}}
// Where new ingredients, Update all and Look up again get values from (an app setting, also on the recipe page)
const srcSel = document.getElementById('updateSrc');
srcSel.addEventListener('change', () => post('/settings/lookup-source', {{source: srcSel.value}}).catch(() => {{}}));
// Coming from a recipe: show only its new ingredients ("?show=Oats|Eggs")
const show = new URLSearchParams(location.search).get('show');
if (show) {{
  const names = new Set(show.split('|'));
  const rowsAll = [...document.querySelectorAll('table.ingr tbody tr')];
  rowsAll.forEach(tr => {{ tr.hidden = !names.has(tr.dataset.name); }});
  const p = document.createElement('p'); p.id = 'showNote';
  p.innerHTML = `Showing the ${{names.size}} new ingredient(s) from your recipe. <a href="/ingredients">Show all</a>`;
  document.querySelector('table.ingr').before(p);
}}
const srcName = () => srcSel.options[srcSel.selectedIndex].text;
const DB_LABELS = {{livsmedelsverket: ['Livsmedelsverket ·'], usda: ['USDA Foundation Foods ·', 'USDA SR Legacy ·'],
                   all: ['Livsmedelsverket ·', 'USDA Foundation Foods ·', 'USDA SR Legacy ·']}};
const fromSource = tr => {{  // is this row's value already from the selected source?
  const t = tr.querySelector('.src').textContent.trim();
  return srcSel.value === 'gemini' ? t.startsWith('Gemini estimate')
    : !!tr.querySelector('.src .auto') && DB_LABELS[srcSel.value].some(l => t.startsWith(l));
}};
async function updateAll(force) {{
  const btn = document.getElementById('updateAll'), out = document.getElementById('updateAllMsg');
  const rows = [...document.querySelectorAll('table.ingr tbody tr')];
  const isMine = tr => !!tr.querySelector('.src .mine'), isPicked = tr => !!tr.querySelector('.src .picked');
  const mine = rows.filter(isMine), picked = rows.filter(isPicked);
  const done = rows.filter(tr => !isMine(tr) && !isPicked(tr) && fromSource(tr)).length;
  const todo = force ? rows : rows.filter(tr => !isMine(tr) && !isPicked(tr) && !fromSource(tr));
  const skipped = rows.length - todo.length, name = srcName();
  const kept = [mine.length ? `${{mine.length}} edited by you` : '', picked.length ? `${{picked.length}} chosen by you` : '',
                done ? `${{done}} already from ${{name}}` : ''].filter(Boolean).join(', ');
  if (!todo.length) {{ out.textContent = `Nothing to update: ${{kept}}. Use ▾ Force update all to redo them.`; return; }}
  const how = srcSel.value === 'gemini' ? 'ask Gemini again for' : `look up in ${{name}}:`;
  const question = force
    ? `FORCE UPDATE: ${{how}} all ${{todo.length}} ingredient(s) and replace their values.` +
      (mine.length + picked.length ? `\\n\\nThis also replaces the ${{mine.length + picked.length}} you edited or chose ` +
                                     `yourself: your own values will be lost.` : '') + '\\n\\nContinue?'
    : `${{how[0].toUpperCase() + how.slice(1)}} ${{todo.length}} ingredient(s) and replace their values?` +
      (srcSel.value === 'gemini' ? '' : ' Ingredients with no matching food keep their values.') +
      (skipped ? ` ${{kept}} will be kept as they are.` : '');
  if (!confirm(question)) return;
  btn.disabled = document.getElementById('forceAll').disabled = srcSel.disabled = true;
  let ok = 0, bad = 0;
  for (let i = 0; i < todo.length; i += 10) {{
    const batch = todo.slice(i, i + 10);
    out.textContent = `Working… ${{i}} of ${{todo.length}} done`;
    batch.forEach(tr => {{ tr.querySelector('.msg').textContent = srcSel.value === 'gemini' ? 'Asking Gemini…' : 'Searching…'; }});
    try {{
      const d = await post('/ingredients/lookup-many', {{force, source: srcSel.value,
                                                       items: batch.map(tr => ({{name: tr.dataset.name}}))}});
      batch.forEach(tr => {{
        const r = d.results[tr.dataset.name] || {{ok: false, reason: 'no answer'}};
        if (r.ok) {{ tr.updateRow(r); tr.querySelector('.msg').textContent = '✔ Updated'; ok++; }}
        else {{ tr.querySelector('.msg').textContent = '✖ ' + r.reason; bad++; }}
      }});
    }} catch (err) {{
      batch.forEach(tr => {{ tr.querySelector('.msg').textContent = '✖ ' + err.message; }});
      bad += batch.length;
    }}
  }}
  out.textContent = `Done: ${{ok}} updated, ${{bad}} ${{srcSel.value === 'gemini' ? 'failed' : 'not found (values kept)'}}` +
                    (skipped ? `, kept ${{kept}}` : '') + '.';
  btn.disabled = document.getElementById('forceAll').disabled = srcSel.disabled = false;
}}
document.getElementById('updateAll').addEventListener('click', () => updateAll(false));
const more = document.getElementById('updateMore'), menu = document.getElementById('updateMenu');
more.addEventListener('click', e => {{
  e.stopPropagation();
  menu.hidden = !menu.hidden;
  more.setAttribute('aria-expanded', String(!menu.hidden));
}});
document.addEventListener('click', e => {{ if (!menu.hidden && !menu.contains(e.target)) {{ menu.hidden = true; more.setAttribute('aria-expanded', 'false'); }} }});
document.getElementById('forceAll').addEventListener('click', () => {{ menu.hidden = true; updateAll(true); }});
document.getElementById('ingSearch').addEventListener('input', e => {{
  const q = e.target.value.trim().toLowerCase();
  document.getElementById('showNote')?.remove();  // searching ends "showing the new ingredients from your recipe"
  document.querySelectorAll('table.ingr tbody tr').forEach(tr => {{ tr.hidden = !!q && !tr.dataset.name.toLowerCase().includes(q); }});
}});
// "Food databases": search Livsmedelsverket and USDA and use the food you click
const dlg = document.getElementById('picker-dlg'), pkQ = document.getElementById('pkQ'),
      pkSrc = document.getElementById('pkSrc'), pkList = document.getElementById('pkList'), pkMsg = document.getElementById('pkMsg');
let pkRow = null, pkTimer = null, pkSeq = 0;
const fmt = v => (+v || 0).toLocaleString(undefined, {{maximumFractionDigits: 1}});
async function pkSearch() {{
  const seq = ++pkSeq, q = pkQ.value.trim();
  if (!q) {{ pkList.innerHTML = ''; pkMsg.textContent = ''; return; }}
  const r = await fetch(`/foods/search?q=${{encodeURIComponent(q)}}&source=${{pkSrc.value}}`).then(r => r.json()).catch(() => null);
  if (seq !== pkSeq) return;
  pkList.innerHTML = '';
  if (!r) {{ pkMsg.textContent = 'Search failed.'; return; }}
  if (!r.loaded) {{ pkMsg.innerHTML = 'No food databases added yet. Add them under <a href="/food-databases">Settings → Food databases</a>.'; return; }}
  pkMsg.textContent = r.results.length ? '' : 'Nothing found. Try fewer or other words.';
  for (const f of r.results) {{
    const li = document.createElement('li');
    const nm = document.createElement('div'); nm.className = 'nm';
    const a = document.createElement('a'); a.href = f.url; a.target = '_blank'; a.rel = 'noopener'; a.textContent = f.name;
    const nums = document.createElement('div'); nums.className = 'nums';
    nums.textContent = `${{fmt(f.kcal)}} kcal · protein ${{fmt(f.protein)}} · carbs ${{fmt(f.carbs)}} · fat ${{fmt(f.fat)}} · fiber ${{fmt(f.fiber)}}`;
    nm.append(a, nums);
    const db = document.createElement('span'); db.className = 'db'; db.textContent = f.db;
    const use = document.createElement('button'); use.type = 'button'; use.textContent = 'Use';
    use.addEventListener('click', async () => {{
      use.disabled = true;
      try {{
        const d = await post('/ingredients/pick', {{name: pkRow.dataset.name, source: f.source, ref_id: f.ref_id}});
        pkRow.updateRow(d); pkRow.querySelector('.msg').textContent = '✔ Values from ' + f.db;
        dlg.close();
      }} catch (err) {{ pkMsg.textContent = '✖ ' + err.message; use.disabled = false; }}
    }});
    li.append(nm, db, use);
    pkList.append(li);
  }}
}}
function openPicker(tr) {{
  pkRow = tr;
  document.getElementById('pkTitle').textContent = `Choose a food for ${{tr.dataset.name}}`;
  pkQ.value = tr.dataset.name;
  pkList.innerHTML = ''; pkMsg.textContent = '';
  dlg.showModal(); pkQ.select(); pkSearch();
}}
// "Paste values": read a pasted nutrition table, show what was found, save it as your own values
const psDlg = document.getElementById('paste-dlg'), psText = document.getElementById('psText'),
      psResult = document.getElementById('psResult'), psSave = document.getElementById('psSave');
let psRow = null, psVals = null;
const LABELS = {{kcal: 'Energy (kcal)', protein: 'Protein', carbs: 'Carbohydrates', sugar: 'of which sugars', fat: 'Fat', fiber: 'Fiber'}};
function openPaste(tr) {{
  psRow = tr; psVals = null;
  document.getElementById('psTitle').textContent = `Paste values for ${{tr.dataset.name}}`;
  psText.value = ''; psResult.innerHTML = ''; psSave.hidden = true;
  psDlg.showModal(); psText.focus();
}}
document.getElementById('psRead').addEventListener('click', async () => {{
  psResult.innerHTML = ''; psSave.hidden = true;
  try {{
    const d = await post('/ingredients/parse-label', {{text: psText.value}});
    const cur = Object.fromEntries([...psRow.querySelectorAll('input[data-k]')].map(i => [i.dataset.k, +i.value || 0]));
    psVals = Object.fromEntries(Object.keys(LABELS).map(k => [k, k in d.values ? d.values[k] : cur[k]]));
    const t = document.createElement('table');
    for (const [k, label] of Object.entries(LABELS)) {{
      const tr = t.insertRow();
      tr.insertCell().textContent = label;
      const v = tr.insertCell(); v.textContent = fmt(psVals[k]) + (k === 'kcal' ? ' kcal' : ' g');
      if (!(k in d.values)) {{ const h = tr.insertCell(); h.className = 'hint'; h.textContent = 'not in the text: current value kept'; }}
    }}
    psResult.append(t);
    for (const n of d.notes) {{ const p = document.createElement('p'); p.className = 'hint'; p.textContent = n; psResult.append(p); }}
    psSave.hidden = false;
  }} catch (err) {{ psResult.textContent = '✖ ' + err.message; }}
}});
psSave.addEventListener('click', async () => {{
  try {{
    const d = await post('/ingredients/save', {{name: psRow.dataset.name, values: psVals}});
    psRow.updateRow({{...d, values: psVals}}); psRow.querySelector('.msg').textContent = '✔ Pasted values saved';
    psDlg.close();
  }} catch (err) {{ psResult.textContent = '✖ ' + err.message; }}
}});
document.getElementById('psClose').addEventListener('click', () => psDlg.close());
pkQ.addEventListener('input', () => {{ clearTimeout(pkTimer); pkTimer = setTimeout(pkSearch, 200); }});
pkSrc.addEventListener('change', pkSearch);
document.getElementById('pkClose').addEventListener('click', () => dlg.close());
document.querySelectorAll('table.ingr tbody tr').forEach(tr => {{
  const msg = tr.querySelector('.msg'), inputs = [...tr.querySelectorAll('input[data-k]')];
  inputs.forEach(i => i.addEventListener('input', () => tr.classList.add('dirty')));
  const fill = v => inputs.forEach(i => {{ i.value = +(+v[i.dataset.k] || 0).toFixed(2); }});
  tr.updateRow = d => {{ fill(d.values); tr.classList.remove('dirty'); setSource(d); }};
  const setSource = d => {{ tr.querySelector('.src').innerHTML = ''; const s = tr.querySelector('.src');
    if (d.url) {{ const a = document.createElement('a'); a.href = d.url; a.target = '_blank'; a.rel = 'noopener'; a.textContent = d.source; s.append(a); }}
    else {{ const b = document.createElement('span'); b.className = d.edited ? 'mine' : ''; b.textContent = d.source; s.append(b); }}
    if (d.picked || d.auto) {{ const p = document.createElement('span'); p.className = d.picked ? 'picked' : 'auto';
      p.textContent = d.picked ? 'Chosen by you' : 'Matched automatically'; s.append(document.createElement('br'), p); }} }};
  tr.addEventListener('click', async e => {{
    const act = e.target.dataset.act;
    if (!act) return;
    const name = tr.dataset.name;
    if (act === 'pick') {{ openPicker(tr); return; }}
    if (act === 'paste') {{ openPaste(tr); return; }}
    if (act === 'google') {{  // opens a normal Google search in your own browser
      const q = `${{name}} nutrition per 100 g`;
      window.open('https://www.google.com/search?q=' + encodeURIComponent(q), '_blank', 'noopener');
      return;
    }}
    try {{
      if (act === 'save') {{
        const values = Object.fromEntries(inputs.map(i => [i.dataset.k, +i.value || 0]));
        const d = await post('/ingredients/save', {{name, values}});
        tr.classList.remove('dirty'); setSource(d); msg.textContent = '✔ Saved';
      }} else if (act === 'lookup') {{
        const gem = srcSel.value === 'gemini';
        if (!confirm(gem ? `Ask Gemini for ${{name}} again and replace its current values?`
                         : `Look up ${{name}} in ${{srcName()}} and replace its current values?`)) return;
        msg.textContent = gem ? 'Asking Gemini…' : 'Searching…';
        const d = await post('/ingredients/lookup', {{name, source: srcSel.value}});
        fill(d.values); tr.classList.remove('dirty'); setSource(d); msg.textContent = '✔ Updated';
      }} else if (act === 'delete') {{
        if (!confirm(`Delete ${{name}}? It isn't used by any recipe.`)) return;
        await post('/ingredients/delete', {{name}});
        tr.remove();
      }}
    }} catch (err) {{ msg.textContent = '✖ ' + err.message; }}
  }});
}});
}}
</script>""",
    )


def _ingredient_or_404(con, name):
    row = con.execute("SELECT * FROM ingredient_info WHERE name=?", (name,)).fetchone()
    if not row:
        raise HTTPException(404, "Unknown ingredient.")
    return row


@router.post("/ingredients/save")
def ingredient_save(name: str = Body(...), values: dict = Body(...)):
    try:
        clean = {k: min(max(float(values.get(k) or 0), 0), 1000 if k == "kcal" else 100) for k, *_ in NUTRIENTS}
    except (TypeError, ValueError):
        raise HTTPException(400, "Use numbers only.")
    with db() as con:
        row = _ingredient_or_404(con, name)
        if all(abs((row[k] or 0) - clean[k]) < 0.005 for k in clean):  # nothing changed
            return {
                "source": row["source"] or GEMINI_SOURCE,
                "edited": bool(row["edited"]),
                "url": row["source_url"] or "",
            }
        save_nutrition(con, name, clean, "Edited by you", "", edited=True, replace=True)
    return {"source": "Edited by you", "edited": True, "url": ""}


@router.post("/ingredients/lookup")
def ingredient_lookup(name: str = Body(...), source: str = Body("gemini")):
    with db() as con:
        _ingredient_or_404(con, name)
    found, failed = lookup_values([name], source)
    if name not in found:
        raise HTTPException(404, f"{failed.get(name, 'No answer')}. Your values were kept.")
    v = found[name]
    auto = 0 if source == "gemini" or source not in LOOKUP_MODES else 2
    with db() as con:
        save_nutrition(con, name, v, v["source"], v["url"], replace=True, picked=auto)
    return {
        "values": {k: v[k] for k, *_ in NUTRIENTS},
        "source": v["source"],
        "url": v["url"],
        "edited": False,
        "auto": bool(auto),
    }


@router.post("/ingredients/lookup-many")
def ingredient_lookup_many(items: list = Body(...), force: bool = Body(False), source: str = Body("gemini")):
    """Updates several ingredients at once from Gemini or a food database (used by Update all). Rows you edited
    or chose yourself and rows already from that source are skipped, unless force is set (Force update all)."""
    source = source if source in LOOKUP_MODES else "gemini"
    with db() as con:
        rows = {r["name"]: r for r in con.execute("SELECT * FROM ingredient_info")}
    names = [
        n
        for n in (str((it or {}).get("name") or "") for it in items[:25])
        if n in rows and (force or not (rows[n]["edited"] or rows[n]["picked"] == 1 or from_mode(rows[n], source)))
    ]
    found, failed = lookup_values(names, source)
    auto = 0 if source == "gemini" else 2
    results = {}
    with db() as con:
        for name in names:
            if name in found:
                v = found[name]
                save_nutrition(con, name, v, v["source"], v["url"], replace=True, picked=auto)
                results[name] = {
                    "ok": True,
                    "values": {k: v[k] for k, *_ in NUTRIENTS},
                    "source": v["source"],
                    "url": v["url"],
                    "edited": False,
                    "auto": bool(auto),
                }
            else:
                results[name] = {"ok": False, "reason": f"{failed.get(name, 'no answer')}. Values kept."}
    return {"results": results}


@router.get("/food-databases")
def food_databases_page():
    rows = ""
    for source, (name, _, link) in FOOD_DB_INFO.items():
        m = food_db_meta(source)
        rows += (
            f"<tr><td><b>{name}</b></td><td>{escape(m.get('version') or '–')}</td>"
            f"<td>{m.get('count') or 'Not added'}</td><td>{escape(m.get('imported') or '')}</td>"
            f'<td><a href="{link}" target="_blank" rel="noopener">Download page</a></td></tr>'
        )
    return page(
        "Food databases",
        f"""<h1>Food databases</h1>
<p>Used by the <b>Food databases</b> button on the <a href="/ingredients">Ingredients</a> page, where you choose the
exact food for an ingredient. Values are per 100 g; carbs are counted without fiber, like on Swedish labels.</p>
<table class="ingr" style="max-width:48rem"><thead><tr><th>Database</th><th>Version</th><th>Foods</th><th>Added</th><th></th></tr></thead>
<tbody>{rows}</tbody></table>
<h2>Add a new version</h2>
<p>Download the file and upload it here. It replaces that database's foods; ingredients you already chose keep their values.</p>
<ul class="hint" style="margin-top:0"><li><b>Livsmedelsverket:</b> the Excel file (.xlsx) from "Ladda ner hela databasen".</li>
<li><b>USDA:</b> the <b>CSV</b> zip of Foundation Foods or SR Legacy. SR Legacy hasn't changed since 2018; Foundation Foods
gets a new version a couple of times a year.</li></ul>
<p><input type="file" id="dbFile" accept=".xlsx,.zip" aria-label="Database file"> <button type="button" id="dbUpload">Upload</button></p>
<p id="dbMsg" class="hint"></p>
<script>
{{
document.getElementById('dbUpload').addEventListener('click', async () => {{
  const file = document.getElementById('dbFile').files[0], msg = document.getElementById('dbMsg');
  if (!file) {{ msg.textContent = 'Choose a file first.'; return; }}
  const btn = document.getElementById('dbUpload'); btn.disabled = true;
  msg.textContent = 'Uploading and reading the file… (can take a minute)';
  const fd = new FormData(); fd.append('file', file);
  try {{
    const r = await fetch('/food-databases/upload', {{method: 'POST', body: fd}});
    const d = await r.json().catch(() => ({{}}));
    if (!r.ok) throw new Error(typeof d.detail === 'string' ? d.detail : 'Something went wrong.');
    msg.textContent = '✔ ' + d.message; setTimeout(() => location.reload(), 1500);
  }} catch (err) {{ msg.textContent = '✖ ' + err.message; btn.disabled = false; }}
}});
}}
</script>""",
    )


@router.post("/food-databases/upload")
def food_databases_upload(file: UploadFile = File(...)):
    ext = Path(file.filename or "").suffix.lower()
    if ext not in (".xlsx", ".zip"):
        raise HTTPException(400, "Upload Livsmedelsverket's .xlsx file or a USDA CSV .zip file.")
    FOOD_DBS.mkdir(parents=True, exist_ok=True)
    tmp = FOOD_DBS / f"upload-{uuid.uuid4().hex}{ext}"
    try:
        with open(tmp, "wb") as out:
            shutil.copyfileobj(file.file, out, 1024 * 1024)
        try:
            counts = import_food_file(tmp)
        except Exception as e:
            raise HTTPException(400, f"Couldn't read that file: {e}")
        # keep the file, so the database can be read in again if it's ever lost
        target = FOOD_DB_INFO[next(iter(counts))][1] if len(counts) == 1 else "usda_all.zip"
        tmp.replace(FOOD_DBS / target)
    finally:
        tmp.unlink(missing_ok=True)
    return {"ok": True, "message": ", ".join(f"{FOOD_DB_INFO[s][0]}: {n} foods" for s, n in counts.items())}


@router.get("/foods/search")
def foods_search(q: str = "", source: str = ""):
    sources = (
        {source} if source in FOOD_DB_INFO else ({"usda_foundation", "usda_sr_legacy"} if source == "usda" else None)
    )
    return {"results": search_foods(q, sources), "loaded": bool(food_rows())}


@router.post("/ingredients/pick")
def ingredient_pick(name: str = Body(...), source: str = Body(...), ref_id: str = Body(...)):
    """Uses one food from Livsmedelsverket or USDA for this ingredient."""
    with db() as con:
        _ingredient_or_404(con, name)
        f = con.execute("SELECT * FROM food_ref WHERE source=? AND ref_id=?", (source, ref_id)).fetchone()
        if not f:
            raise HTTPException(404, "That food isn't in the food databases any more.")
        label = f"{FOOD_DB_INFO[source][0]} · {f['name']}"[:160]
        url = food_url(source, ref_id)
        save_nutrition(con, name, dict(f), label, url, replace=True, picked=True)
    return {"values": {k: f[k] for k, *_ in NUTRIENTS}, "source": label, "url": url, "edited": False, "picked": True}


@router.post("/ingredients/reset")
def ingredients_reset(keep_own: bool = Body(True, embed=True)):
    """Clears ingredients, ingredient tags and macros (recipes, videos, links, pictures and categories stay).
    A copy of the database is saved first in data/backups."""
    backups = DATA / "backups"
    backups.mkdir(exist_ok=True)
    backup = backups / f"recipes-before-reset-{time.strftime('%Y-%m-%d-%H%M%S')}.db"
    with db() as con:
        dest = sqlite3.connect(backup)
        con.backup(dest)
        dest.close()
        con.execute("DELETE FROM recipe_macro_line")
        con.execute("UPDATE recipe SET macros_for=NULL")
        con.execute("DELETE FROM tag WHERE kind='ingredient'")
        kept = 0
        if keep_own:
            kept = con.execute("SELECT COUNT(*) FROM ingredient_info WHERE edited=1 OR picked=1").fetchone()[0]
            con.execute("DELETE FROM ingredient_info WHERE NOT (edited=1 OR picked=1)")
        else:
            con.execute("DELETE FROM ingredient_info")
        recipes = [
            dict(id=r["id"], title=r["title"])
            for r in con.execute("SELECT id, title FROM recipe WHERE TRIM(ingredients)<>'' ORDER BY id")
        ]
    print(f"[Rebuild] cleared ingredients (kept {kept} of your own); backup: {backup}")
    return {"backup": str(backup), "kept": kept, "recipes": recipes}


@router.get("/ingredients/rebuild")
def ingredients_rebuild_page():
    with db() as con:
        n = con.execute("SELECT COUNT(*) FROM recipe WHERE TRIM(ingredients)<>''").fetchone()[0]
        own = con.execute("SELECT COUNT(*) FROM ingredient_info WHERE edited=1 OR picked=1").fetchone()[0]
    return page(
        "Clear and rebuild ingredients",
        f"""<h1>Clear and rebuild ingredients</h1>
<p>Starts the ingredients over with one naming rule, so the front-page ingredient filters and the
<a href="/ingredients">Ingredients</a> page use the same names (e.g. <b>Chicken breast</b>, not "Chicken" in one place
and "Raw cubed chicken breast" in the other).</p>
<p><b>Cleared:</b> all ingredients and their values, all ingredient tags, and all macros.<br>
<b>Kept:</b> your {n} recipes with their videos, links, pictures, ingredient lists, instructions, portions and meal categories.<br>
A copy of the whole database is saved in <code>data\\backups</code> first.</p>
<p>Then <b>Calculate macros</b> runs on every recipe, one at a time: it names each ingredient, finds its values
(from the source below) and sets the recipe's ingredient tags. That takes 1–3 Gemini requests per recipe, so a few minutes.</p>
<label style="display:flex;gap:.5rem;align-items:center"><input type="checkbox" id="keepOwn" checked style="width:auto">
Keep the {own} ingredient(s) you edited, pasted or chose yourself (reused when a recipe has the same name)</label>
<label class="hint" style="display:block;margin-top:.5rem">New ingredients get values from
<select id="rbSrc" style="width:auto;display:inline-block">{"".join(f'<option value="{k}"{" selected" if k == lookup_source() else ""}>{v[0]}</option>' for k, v in LOOKUP_MODES.items())}</select></label>
<p><button type="button" class="danger" id="rbGo">Clear and rebuild</button> <a href="/ingredients">Cancel</a></p>
<p id="rbMsg"></p><ol id="rbList" class="hint"></ol>
<script>
{{
const go = document.getElementById('rbGo'), msg = document.getElementById('rbMsg'), list = document.getElementById('rbList');
const post = async (url, body) => {{
  const r = await fetch(url, {{method: 'POST', headers: {{'Content-Type': 'application/json'}}, body: JSON.stringify(body)}});
  const d = await r.json().catch(() => ({{}}));
  if (!r.ok) throw new Error(typeof d.detail === 'string' ? d.detail : 'Something went wrong.');
  return d;
}};
const wait = ms => new Promise(r => setTimeout(r, ms));
go.addEventListener('click', async () => {{
  const keep = document.getElementById('keepOwn').checked;
  if (!confirm('Clear all ingredients, ingredient tags and macros, and rebuild them from your recipes?' +
               (keep ? '' : '\\n\\nThis also removes the values you edited, pasted or chose yourself.') +
               '\\n\\nA backup of the database is saved first.')) return;
  go.disabled = true;
  window.onbeforeunload = () => 'The rebuild is still running.';
  try {{
    await post('/settings/lookup-source', {{source: document.getElementById('rbSrc').value}});
    const d = await post('/ingredients/reset', {{keep_own: keep}});
    msg.textContent = `Cleared. Backup saved as ${{d.backup}}. Rebuilding ${{d.recipes.length}} recipes…`;
    await runAll(d.recipes);
  }} catch (e) {{ msg.textContent = '✖ ' + e.message; }}
}});
// Calculates the recipes one by one; waits and tries again when Gemini is busy or at its limit
async function runAll(recipes) {{
  window.onbeforeunload = () => 'The rebuild is still running.';
  list.innerHTML = '';
  msg.textContent = `Working… 0 of ${{recipes.length}} done`;
  let ok = 0;
  const failed = [];
  for (const [i, r] of recipes.entries()) {{
    const li = document.createElement('li'); li.textContent = `${{r.title}}: working…`; list.append(li);
    for (let attempt = 1; ; attempt++) {{
      try {{
        const res = await post(`/recipe/${{r.id}}/macros`, {{}});
        const added = (res.added || []).length;
        li.textContent = `${{r.title}}: ✔` + (added ? ` (${{added}} new ingredient${{added === 1 ? '' : 's'}})` : '');
        ok++; break;
      }} catch (e) {{
        const busy = /quota|exhausted|rate|429|too many|demand|overloaded|unavailable|503|try again/i.test(e.message);
        if (busy && attempt <= 3) {{
          li.textContent = `${{r.title}}: Gemini is busy, waiting a minute… (try ${{attempt + 1}} of 4)`;
          await wait(65000); continue;
        }}
        li.textContent = `${{r.title}}: ✖ ${{e.message}}`; failed.push(r); break;
      }}
    }}
    msg.textContent = `Working… ${{i + 1}} of ${{recipes.length}} done`;
  }}
  window.onbeforeunload = null;
  msg.innerHTML = `<b>Done:</b> ${{ok}} recipe(s) rebuilt` + (failed.length ? `, ${{failed.length}} failed. ` : '. ') +
                  '<a href="/ingredients">Check the ingredients</a> ';
  if (failed.length) {{
    const again = document.createElement('button'); again.type = 'button'; again.textContent = `Retry the ${{failed.length}} failed`;
    again.addEventListener('click', () => runAll(failed));
    msg.append(again);
  }}
}}
}}
</script>""",
    )


@router.post("/ingredients/parse-label")
def ingredient_parse_label(text: str = Body(..., embed=True)):
    vals, notes = parse_label(text[:20000])
    if not vals:
        raise HTTPException(
            400,
            "I couldn't find any nutrition values in that text. Each value needs its own line "
            'starting with its name, like "Protein 3.6 g" or "fett 0,3 g".',
        )
    missing = [label for k, label, _ in NUTRIENTS if k not in vals]
    return {"values": vals, "notes": notes, "missing": missing}


@router.post("/ingredients/delete")
def ingredient_delete(name: str = Body(..., embed=True)):
    with db() as con:
        _ingredient_or_404(con, name)
        if con.execute("SELECT 1 FROM recipe_macro_line WHERE ingredient=? LIMIT 1", (name,)).fetchone():
            raise HTTPException(400, "This ingredient is used by a recipe.")
        con.execute("DELETE FROM ingredient_info WHERE name=?", (name,))
    return {"ok": True}
