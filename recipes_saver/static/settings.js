{ // own block so names here can't clash with other scripts on the page
const sendJSON = async (url, body) => {
  const resp = await fetch(url, {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)});
  const data = await resp.json().catch(() => ({}));
  if (!resp.ok) throw new Error(typeof data.detail === 'string' ? data.detail : 'Something went wrong.');
  return data;
};
document.getElementById('quality').addEventListener('change', e =>
  sendJSON('/settings/video-quality', {quality: +e.target.value}).catch(() => {}));
const keyState = document.getElementById('keyState'), keyMsg = document.getElementById('keyMsg');
const keyInput = document.getElementById('keyInput'), keyRemove = document.getElementById('keyRemove');
function showKey(mask) {
  keyState.textContent = mask ? mask + ' saved ✔' : 'Not set yet';
  keyRemove.hidden = !mask;
}
// Used by the settings menu and by the "key needed" box on the recipe form
window.saveApiKey = async key => {
  const d = await sendJSON('/settings/api-key', {key});
  showKey(d.mask);
  return d;
};
document.getElementById('keySave').addEventListener('click', async () => {
  keyMsg.textContent = 'Checking the key with Google…';
  try {
    const d = await saveApiKey(keyInput.value);
    keyInput.value = '';
    keyMsg.textContent = d.note || '✔ Key saved.';
  } catch (e) { keyMsg.textContent = '✖ ' + e.message; }
});
keyInput.addEventListener('keydown', e => { if (e.key === 'Enter') document.getElementById('keySave').click(); });
keyRemove.addEventListener('click', async () => {
  if (!confirm('Remove the saved Gemini API key? Auto-detect stops working until you add one again.')) return;
  await sendJSON('/settings/api-key/remove', {}).catch(() => {});
  showKey(null);
  keyMsg.textContent = 'Key removed.';
});

// Groq key (backup for Gemini)
{
  const st = document.getElementById('gqState'), msg = document.getElementById('gqMsg');
  const inp = document.getElementById('gqInput'), rm = document.getElementById('gqRemove');
  const show = mask => { st.textContent = mask ? mask + ' saved ✔' : 'Not set (optional)'; rm.hidden = !mask; };
  document.getElementById('gqSave').addEventListener('click', async () => {
    msg.textContent = 'Checking the key with Groq…';
    try {
      const d = await sendJSON('/settings/groq-key', {key: inp.value});
      inp.value = ''; show(d.mask); msg.textContent = d.note || '✔ Key saved. Groq now steps in when Gemini is busy.';
    } catch (e) { msg.textContent = '✖ ' + e.message; }
  });
  inp.addEventListener('keydown', e => { if (e.key === 'Enter') document.getElementById('gqSave').click(); });
  rm.addEventListener('click', async () => {
    if (!confirm('Remove the saved Groq API key? The app then only uses Gemini.')) return;
    await sendJSON('/settings/groq-key/remove', {}).catch(() => {});
    show(null); msg.textContent = 'Key removed.';
  });
}

// ----- Colours: ready-made swatches and a custom picker (live preview while you choose) -----
const themeStyle = document.getElementById('themeVars'), picker = document.getElementById('picker');
let saved = picker.dataset.saved, busy = false, queued = null;
async function preview(color) {  // asks the app for the full set of colours made from this one
  if (busy) { queued = color; return; }
  busy = true;
  try {
    const r = await fetch('/theme.css?color=' + encodeURIComponent(color));
    if (r.ok) themeStyle.textContent = await r.text();
  } catch (e) {}
  busy = false;
  if (queued) { const q = queued; queued = null; preview(q); }
}
async function useColor(color) {
  await preview(color);
  await sendJSON('/settings/theme', {color}).catch(() => {});
  saved = color;
  document.querySelectorAll('.swatch').forEach(s => s.classList.toggle('sel', s.dataset.color === color));
}
document.querySelectorAll('.swatch').forEach(s => s.addEventListener('click', () => {
  picker.hidden = true;
  useColor(s.dataset.color);
}));

// HSB <-> RGB
const hsv2rgb = (h, s, v) => {
  const f = n => { const k = (n + h / 60) % 6; return v - v * s * Math.max(0, Math.min(k, 4 - k, 1)); };
  return [f(5), f(3), f(1)].map(x => Math.round(x * 255));
};
const rgb2hsv = (r, g, b) => {
  r /= 255; g /= 255; b /= 255;
  const mx = Math.max(r, g, b), d = mx - Math.min(r, g, b);
  let h = 0;
  if (d) h = mx === r ? ((g - b) / d) % 6 : mx === g ? (b - r) / d + 2 : (r - g) / d + 4;
  return [(h * 60 + 360) % 360, mx ? d / mx : 0, mx];
};
const toHex = rgb => '#' + rgb.map(x => x.toString(16).padStart(2, '0')).join('');
const fromHex = h => [1, 3, 5].map(i => parseInt(h.slice(i, i + 2), 16));

const sv = document.getElementById('pkSV'), hue = document.getElementById('pkHue');
const svx = sv.getContext('2d'), hx = hue.getContext('2d');
const F = id => document.getElementById(id);
let H = 0, S = 0, V = 0;

function draw() {
  svx.fillStyle = toHex(hsv2rgb(H, 1, 1));
  svx.fillRect(0, 0, sv.width, sv.height);
  let g = svx.createLinearGradient(0, 0, sv.width, 0);
  g.addColorStop(0, '#fff'); g.addColorStop(1, 'rgba(255,255,255,0)');
  svx.fillStyle = g; svx.fillRect(0, 0, sv.width, sv.height);
  g = svx.createLinearGradient(0, 0, 0, sv.height);
  g.addColorStop(0, 'rgba(0,0,0,0)'); g.addColorStop(1, '#000');
  svx.fillStyle = g; svx.fillRect(0, 0, sv.width, sv.height);
  const x = S * sv.width, y = (1 - V) * sv.height;  // marker
  svx.lineWidth = 2; svx.strokeStyle = V > 0.5 ? '#000' : '#fff';
  svx.beginPath(); svx.arc(x, y, 5, 0, 7); svx.stroke();
  const hg = hx.createLinearGradient(0, 0, 0, hue.height);
  [0, 60, 120, 180, 240, 300, 360].forEach(d => hg.addColorStop(d / 360, toHex(hsv2rgb(d % 360, 1, 1))));
  hx.fillStyle = hg; hx.fillRect(0, 0, hue.width, hue.height);
  const hy = H / 360 * hue.height;
  hx.fillStyle = '#fff'; hx.fillRect(0, hy - 2, hue.width, 4);
  hx.strokeStyle = '#000'; hx.lineWidth = 1; hx.strokeRect(0.5, hy - 2.5, hue.width - 1, 5);
}
function current() { return toHex(hsv2rgb(H, S, V)); }
function fill(skip) {  // write all fields from H, S, V (except the one being typed in)
  const rgb = hsv2rgb(H, S, V), vals = {pkH: Math.round(H), pkS: Math.round(S * 100), pkB: Math.round(V * 100),
    pkR: rgb[0], pkG: rgb[1], pkBl: rgb[2], pkHex: toHex(rgb)};
  for (const [id, v] of Object.entries(vals)) if (id !== skip) F(id).value = v;
  F('pkPrev').style.background = toHex(rgb);
  draw();
  preview(toHex(rgb));
}
function setHex(h) { [H, S, V] = rgb2hsv(...fromHex(h)); }
function drag(canvas, onMove) {
  canvas.addEventListener('pointerdown', e => {
    canvas.setPointerCapture(e.pointerId);
    const move = ev => { const r = canvas.getBoundingClientRect();
      onMove(Math.min(Math.max((ev.clientX - r.left) / r.width, 0), 1), Math.min(Math.max((ev.clientY - r.top) / r.height, 0), 1)); fill(); };
    move(e);
    canvas.onpointermove = move;
    canvas.onpointerup = () => { canvas.onpointermove = null; };
  });
}
drag(sv, (x, y) => { S = x; V = 1 - y; });
drag(hue, (x, y) => { H = Math.min(y * 360, 359.9); });
const clampNum = (v, max) => Math.min(Math.max(+v || 0, 0), max);
['pkH', 'pkS', 'pkB'].forEach(id => F(id).addEventListener('input', () => {
  H = clampNum(F('pkH').value, 359.9); S = clampNum(F('pkS').value, 100) / 100; V = clampNum(F('pkB').value, 100) / 100;
  fill(id);
}));
['pkR', 'pkG', 'pkBl'].forEach(id => F(id).addEventListener('input', () => {
  setHex(toHex(['pkR', 'pkG', 'pkBl'].map(i => Math.round(clampNum(F(i).value, 255)))));
  fill(id);
}));
F('pkHex').addEventListener('input', () => {
  let v = F('pkHex').value.trim();
  if (!v.startsWith('#')) v = '#' + v;
  if (/^#[0-9a-fA-F]{6}$/.test(v)) { setHex(v.toLowerCase()); fill('pkHex'); }
});
F('customBtn').addEventListener('click', () => {
  picker.hidden = !picker.hidden;
  if (!picker.hidden) { setHex(saved); fill(); }
});
F('pkUse').addEventListener('click', async () => { await useColor(current()); picker.hidden = true; });
F('pkCancel').addEventListener('click', () => { picker.hidden = true; preview(saved); });
}
