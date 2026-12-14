{ // Grid menus: cards per row and how many to show; saved, then the page reloads at page 1
const perRow = document.getElementById('perRow'), showN = document.getElementById('showN');
async function saveGrid(show) {
  await fetch('/settings/grid', {method: 'POST', headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({per_row: perRow.value, show: +show})}).catch(() => {});
  const u = new URL(location.href);
  u.searchParams.delete('page');
  location.href = u.toString();
}
if (perRow) {
  perRow.addEventListener('change', () => saveGrid(showN.value));
  showN.addEventListener('change', () => saveGrid(showN.value));
}
const all = document.getElementById('showAll');
if (all) all.addEventListener('click', e => { e.preventDefault(); saveGrid(0); });
}
{ // Hovering a recipe card plays its video without sound; leaving stops and rewinds it
document.querySelectorAll('.card').forEach(card => {
  const v = card.querySelector('video');
  if (!v) return;
  card.addEventListener('mouseenter', () => { v.muted = true; v.play().catch(() => {}); });
  card.addEventListener('mouseleave', () => { v.pause(); try { v.currentTime = 0.5; } catch (e) {} });
});
}
{ // Sidebar sections: fold open/closed, search, show all; choices are remembered in this browser
const remember = (k, v) => { try { v === undefined ? localStorage.removeItem(k) : localStorage.setItem(k, v); } catch (e) {} };
const recall = k => { try { return localStorage.getItem(k); } catch (e) { return null; } };
document.querySelectorAll('.facet').forEach(facet => {
  const key = facet.dataset.key;
  facet.classList.toggle('closed', recall('facet-closed-' + key) === '1');
  facet.classList.toggle('all', recall('facet-all-' + key) === '1');
  facet.querySelector('h2').addEventListener('click', e => {
    if (e.target.closest('a')) return;  // the "edit" link
    remember('facet-closed-' + key, facet.classList.toggle('closed') ? '1' : undefined);
  });
  const more = facet.querySelector('.more');
  const label = () => { if (more) more.textContent = facet.classList.contains('all') ? more.dataset.few : more.dataset.all; };
  label();
  if (more) more.addEventListener('click', e => {
    e.preventDefault();
    remember('facet-all-' + key, facet.classList.toggle('all') ? '1' : undefined);
    label();
  });
  const search = facet.querySelector('.facet-search'), note = facet.querySelector('.nomatch-note');
  if (search) search.addEventListener('input', () => {
    const q = search.value.trim().toLowerCase();
    facet.classList.toggle('searching', !!q);
    let shown = 0;
    facet.querySelectorAll('.chips .tag').forEach(t => {
      const miss = !!q && !t.dataset.name.includes(q);
      t.classList.toggle('nomatch', miss);
      if (!miss) shown++;
    });
    note.hidden = shown > 0;
  });
});
}
