{
const root = document.getElementById('rlayout'), lockBtn = document.getElementById('lockBtn');
const panels = {};
document.querySelectorAll('#panelStore .rpanel').forEach(p => { panels[p.dataset.key] = p; });
let L = LAYOUT_CFG.saved;
const PRESETS = LAYOUT_CFG.presets;
const isEmpty = k => panels[k].classList.contains('empty');

function save() {
  fetch(LAYOUT_CFG.url, {method: 'POST', headers: {'Content-Type': 'application/json'},
                                    body: JSON.stringify(L)}).catch(() => {});
}

function render() {
  L.columns = L.columns.filter(c => c.panels.length);
  const unlocked = !L.locked;
  // When locked, columns holding only an empty video panel take no space
  const shown = L.columns.map((c, i) => ({c, i})).filter(({c}) => unlocked || c.panels.some(k => !isEmpty(k)));
  root.replaceChildren();
  const template = [];
  shown.forEach(({c, i}, n) => {
    const col = document.createElement('div');
    col.className = 'rcol';
    col.dataset.i = i;
    const visible = c.panels.filter(k => unlocked || !isEmpty(k));
    c.panels.forEach(k => {
      panels[k].classList.toggle('solo', visible.length === 1 && visible[0] === k && shown.length > 1);
      col.append(panels[k]);
    });
    root.append(col);
    template.push(c.width + 'fr');
    if (n < shown.length - 1) {
      const d = document.createElement('div');
      d.className = 'rdiv';
      d.dataset.left = i;
      d.dataset.right = shown[n + 1].i;
      root.append(d);
      template.push(unlocked ? '1.2rem' : '1.5rem');
    }
  });
  if (unlocked && L.columns.length < 3) {
    for (const side of ['left', 'right']) {
      const z = document.createElement('div');
      z.className = 'newcol ' + side;
      z.dataset.side = side;
      z.textContent = 'Drop here for a new column';
      root.append(z);
    }
  }
  root.style.gridTemplateColumns = template.join(' ');
  root.classList.toggle('multi', shown.length > 1);
  root.classList.toggle('unlocked', unlocked);
  document.getElementById('rtools').classList.toggle('unlocked', unlocked);
  lockBtn.textContent = unlocked ? '🔓 Layout unlocked' : '🔒 Layout locked';
}

lockBtn.addEventListener('click', () => { L.locked = !L.locked; render(); save(); });
document.querySelectorAll('[data-preset]').forEach(b => b.addEventListener('click', () => {
  L.columns = JSON.parse(JSON.stringify(PRESETS[b.dataset.preset]));
  render(); save();
}));

// ----- Drag a panel by its bar -----
root.addEventListener('pointerdown', e => {
  const head = e.target.closest('.rhead');
  if (!head || L.locked) return;
  e.preventDefault();
  const panel = head.closest('.rpanel'), key = panel.dataset.key;
  const ph = document.createElement('div');
  ph.className = 'rph';
  ph.style.height = Math.min(panel.offsetHeight, 160) + 'px';
  panel.after(ph);
  panel.classList.add('lifted');
  root.classList.add('dragging');
  head.setPointerCapture(e.pointerId);
  let zone = null;
  const move = ev => {
    const el = document.elementFromPoint(ev.clientX, ev.clientY);
    zone = el && el.closest('.newcol');
    root.querySelectorAll('.newcol').forEach(z => z.classList.toggle('over', z === zone));
    if (zone) return;
    const col = el && el.closest('.rcol');
    if (!col) return;
    const others = [...col.querySelectorAll('.rpanel')].filter(p => p !== panel);
    const before = others.find(p => { const r = p.getBoundingClientRect(); return ev.clientY < r.top + r.height / 2; });
    before ? col.insertBefore(ph, before) : col.append(ph);
  };
  const up = () => {
    head.removeEventListener('pointermove', move);
    head.removeEventListener('pointerup', up);
    head.removeEventListener('pointercancel', up);
    root.classList.remove('dragging');
    panel.classList.remove('lifted');
    L.columns.forEach(c => { c.panels = c.panels.filter(k => k !== key); });
    if (zone) {
      const col = {width: 1, panels: [key]};
      zone.dataset.side === 'left' ? L.columns.unshift(col) : L.columns.push(col);
    } else {
      const colEl = ph.parentElement, i = +colEl.dataset.i;
      const order = [...colEl.children].filter(x => x === ph || (x.classList.contains('rpanel') && x !== panel));
      L.columns[i].panels.splice(order.indexOf(ph), 0, key);
    }
    ph.remove();
    render(); save();
  };
  head.addEventListener('pointermove', move);
  head.addEventListener('pointerup', up);
  head.addEventListener('pointercancel', up);
});

// ----- Drag the line between two columns to resize them -----
root.addEventListener('pointerdown', e => {
  const d = e.target.closest('.rdiv');
  if (!d || L.locked) return;
  e.preventDefault();
  const a = L.columns[+d.dataset.left], b = L.columns[+d.dataset.right];
  const ra = d.previousElementSibling.getBoundingClientRect(), rb = d.nextElementSibling.getBoundingClientRect();
  const startX = e.clientX, px = ra.width + rb.width, fr = a.width + b.width;
  d.classList.add('active');
  d.setPointerCapture(e.pointerId);
  const move = ev => {
    const left = Math.min(Math.max(ra.width + ev.clientX - startX, 150), px - 150);
    a.width = +(fr * left / px).toFixed(3);
    b.width = +(fr - a.width).toFixed(3);
    const parts = root.style.gridTemplateColumns.split(' ');
    const cols = [...root.children].filter(x => x.classList.contains('rcol') || x.classList.contains('rdiv'));
    parts[cols.indexOf(d.previousElementSibling)] = a.width + 'fr';
    parts[cols.indexOf(d.nextElementSibling)] = b.width + 'fr';
    root.style.gridTemplateColumns = parts.join(' ');
  };
  const up = () => {
    d.classList.remove('active');
    d.removeEventListener('pointermove', move);
    d.removeEventListener('pointerup', up);
    save();
  };
  d.addEventListener('pointermove', move);
  d.addEventListener('pointerup', up);
});

render();
}
