{
const cells = [...document.querySelectorAll('table.macros td.v')], note = document.getElementById('macroNote');
const fmt = (v, unit) => unit === 'kcal' || v >= 100 ? Math.round(v).toString() : v.toFixed(1);
let view = typeof MACRO_INFO !== 'undefined' ? MACRO_INFO.view : '100g';
function weight(g) {  // the breakdown's weight column follows the unit switch
  if (window.RECIPE && window.RECIPE.mode === 'imperial') {
    const oz = g / 28.35;
    return oz >= 16 ? (g / 453.6).toFixed(1) + ' lb' : (oz >= 10 ? Math.round(oz) : +oz.toFixed(1)) + ' oz';
  }
  return g >= 1000 ? +(g / 1000).toFixed(2) + ' kg' : g > 0 && g < 10 ? +g.toFixed(1) + ' g' : Math.round(g) + ' g';
}
function showMacros() {
  const scale = window.RECIPE ? window.RECIPE.scale : 1;
  const base = window.RECIPE && +window.RECIPE.base > 0 ? +window.RECIPE.base : 0;
  const per = view === 'portion' && !base ? 'total' : view;  // no portion count: show the whole recipe
  cells.forEach(td => {
    // per portion doesn't change with the portions stepper: the whole recipe grows, a portion stays the same
    const v = per === 'total' ? +td.dataset.total * scale : per === 'portion' ? +td.dataset.total / base : +td.dataset.per100;
    td.textContent = fmt(v, td.dataset.unit) + ' ' + td.dataset.unit;
  });
  // per-ingredient table follows the view: share of 100 g of the mix, of one portion, or the whole recipe
  const exact = [...document.querySelectorAll('table.lines td[data-g]')].reduce((a, td) => a + +td.dataset.g, 0);
  const f = per === 'total' ? scale : per === 'portion' ? 1 / base : (exact ? 100 / exact : 0);
  document.querySelectorAll('table.lines td[data-g]').forEach(td => { td.textContent = weight(+td.dataset.g * f); });
  document.querySelectorAll('table.lines td[data-n]').forEach(td => { td.textContent = fmt(+td.dataset.n * f, td.dataset.unit); });
  document.querySelectorAll('[data-macro]').forEach(b => b.classList.toggle('on', b.dataset.macro === view));
  if (note && typeof MACRO_INFO !== 'undefined') {
    const p = window.RECIPE ? +(window.RECIPE.base * scale).toFixed(1) : null;
    note.textContent = view === 'portion'
      ? (base ? `Per portion: ${weight(MACRO_INFO.grams / base)} of ingredients (the recipe makes ${+base.toFixed(1)}).`
              : `This recipe has no number of portions, so the whole recipe is shown.`)
      : view === 'total'
      ? `Whole recipe${p ? ` (${p} portion${p === 1 ? '' : 's'})` : ''}: ${weight(MACRO_INFO.grams * scale)} of ingredients.`
      : `Per 100 g of the raw ingredients (${weight(MACRO_INFO.grams * scale)} in total).`;
  }
}
document.querySelectorAll('[data-macro]').forEach(b => b.addEventListener('click', () => {
  view = b.dataset.macro;
  showMacros();
  fetch('/settings/macro-view', {method: 'POST', headers: {'Content-Type': 'application/json'},
                                 body: JSON.stringify({view})}).catch(() => {});
}));
document.addEventListener('recipe:update', showMacros);
showMacros();
const calc = document.getElementById('calcMacros');
const newSrc = document.getElementById('newSrc');
if (newSrc) newSrc.addEventListener('change', () => fetch('/settings/lookup-source', {method: 'POST',
  headers: {'Content-Type': 'application/json'}, body: JSON.stringify({source: newSrc.value})}).catch(() => {}));
if (calc) {  // after a calculation: say where the new ingredients' values came from
  let d = null;
  try { d = JSON.parse(sessionStorage.getItem('macroAdded' + calc.dataset.rid) || 'null');
        sessionStorage.removeItem('macroAdded' + calc.dataset.rid); } catch (e) {}
  if (d) {
    const status = document.getElementById('macroStatus');
    const ok = d.added.filter(a => a.matched), est = d.added.filter(a => !a.matched);
    const b = document.createElement('b'); b.textContent = `${d.added.length} new ingredient(s): `;
    status.append(b, ok.length ? `${ok.length} found in ${d.mode}` : '', ok.length && est.length ? ', ' : '',
                  est.length ? `${est.length} Gemini estimate (${est.map(a => a.name).join(', ')})` : '', '. ');
    const a = document.createElement('a');
    a.href = '/ingredients?show=' + encodeURIComponent(d.added.map(x => x.name).join('|'));
    a.textContent = 'Check them';
    status.append(a);
  }
}
if (calc) calc.addEventListener('click', async () => {
  const status = document.getElementById('macroStatus');
  calc.disabled = true;
  status.textContent = 'Asking Gemini… (can take up to a minute)';
  try {
    const resp = await fetch(`/recipe/${calc.dataset.rid}/macros`, {method: 'POST'});
    const d = await resp.json().catch(() => ({}));
    if (!resp.ok) throw new Error(typeof d.detail === 'string' ? d.detail : 'Something went wrong.');
    try { if ((d.added || []).length) sessionStorage.setItem('macroAdded' + calc.dataset.rid, JSON.stringify(d)); } catch (e) {}
    location.reload();
  } catch (e) {
    status.textContent = '✖ ' + e.message;
    calc.disabled = false;
  }
});
}
