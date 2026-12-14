const field = n => document.querySelector(`[name=${n}]`);
const post = async (url, body) => {
  const resp = await fetch(url, {method: 'POST', headers: {'Content-Type': 'application/json'},
                                 body: JSON.stringify(body)});
  const data = await resp.json().catch(() => ({}));
  if (!resp.ok) {
    const err = new Error(typeof data.detail === 'string' ? data.detail : 'Something went wrong.');
    err.data = data;
    throw err;
  }
  return data;
};

async function detectText(link, description) {
  const status = document.getElementById('detected');
  status.textContent = /youtu\.?be/i.test(link)
    ? 'Gemini is watching the video… (can take up to a minute)'
    : 'Reading the post and asking Gemini… (10–30 seconds)';
  try {
    const data = await post('/detect', {link, description});
    const ingredients = field('ingredients'), instructions = field('instructions');
    if ((ingredients.value.trim() || instructions.value.trim()) &&
        !confirm('Replace the ingredients and instructions you already have?')) {
      status.textContent = 'Recipe text not changed.'; return;
    }
    if (!field('title').value.trim() && data.title) field('title').value = data.title;
    if (data.portions) field('portions').value = data.portions;
    ingredients.value = data.ingredients.join('\n');
    instructions.value = data.instructions.map((s, i) => `${i + 1}. ${s}`).join('\n');
    setCategories(data.categories || []);
    showSuggestion(data.suggested_category);
    mergeTags('ingredient_tags', data.ingredient_tags);
    status.textContent = `✔ Found ${data.ingredients.length} ingredients and ${data.instructions.length} steps. Check them below.`;
    if (data.image_url) fetchCoverPhoto(data.image_url);
  } catch (e) {
    status.textContent = '✖ ' + e.message;
  }
}

async function downloadVideo(link) {
  const status = document.getElementById('videoStatus'), save = document.getElementById('save');
  const preview = document.getElementById('preview');
  status.textContent = 'Downloading the video… (can take a minute)';
  save.disabled = true;
  try {
    const data = await post('/download', {link});
    document.getElementById('downloaded').value = data.file;
    preview.src = '/videos/' + data.file;
    preview.hidden = false;
    status.textContent = `✔ Video downloaded (${data.mb} MB). It is added when you save the recipe.`;
  } catch (e) {
    if (e.data && e.data.needs_cookies) { save.disabled = false; return waitForCookies(link, e.message); }
    status.textContent = '✖ ' + e.message;
  } finally {
    save.disabled = false;
  }
}

// YouTube wants a signed-in user: show what to click, watch Downloads for the export, then retry
async function waitForCookies(link, why) {
  const status = document.getElementById('videoStatus');
  status.innerHTML = '';
  const box = document.createElement('div');
  box.className = 'suggest';
  box.innerHTML = `<b>One click needed to download this video.</b> ${why}<ol style="margin:.4rem 0">
    <li><a href="https://www.youtube.com" target="_blank" rel="noopener">Open YouTube</a> in a new tab and check you're signed in.</li>
    <li>On that tab, click the <b>Get cookies.txt LOCALLY</b> extension and press <b>Export</b>.</li>
    <li>Come back here. The app spots the file in your Downloads folder and retries by itself.</li></ol>
    <span class="wait">Waiting for the cookies file…</span> `;
  const stop = Object.assign(document.createElement('button'), {type: 'button', textContent: 'Cancel'});
  box.append(stop);
  status.append(box);
  let cancelled = false;
  stop.onclick = () => { cancelled = true; status.textContent = 'Video download cancelled. You can upload the video yourself.'; };
  const until = Date.now() + 5 * 60 * 1000;
  while (!cancelled && Date.now() < until) {
    await new Promise(r => setTimeout(r, 3000));
    if (cancelled) return;
    try {
      const d = await post('/cookies/check', {});
      if (d.imported) { status.textContent = 'Got the cookies. Retrying the download…'; return downloadVideo(link); }
    } catch (e) {}
  }
  if (!cancelled) status.textContent = '✖ No cookies file showed up in Downloads. Press Auto-detect to try again, or upload the video yourself.';
}

// ----- Meal categories -----
const catBox = document.getElementById('cats');
function setCategories(names) {
  catBox.querySelectorAll('input').forEach(b => { b.checked = names.includes(b.value); });
}
function catLabel(name, checked) {
  const label = document.createElement('label');
  const box = Object.assign(document.createElement('input'), {type: 'checkbox', name: 'categories', value: name, checked});
  label.append(box, name);
  return label;
}

// Add a new category straight from the form
async function addNewCategory() {
  const input = document.getElementById('newCat'), status = document.getElementById('newCatStatus');
  const name = input.value.trim();
  if (!name) { input.focus(); return; }
  try {
    const d = await post('/categories/add', {name});
    addCategoryBox(d.name);
    input.value = '';
    status.textContent = `✔ "${d.name}" added to your list and picked.`;
  } catch (e) { status.textContent = '✖ ' + e.message; }
}
document.getElementById('addCat').addEventListener('click', addNewCategory);
document.getElementById('newCat').addEventListener('keydown', e => {
  if (e.key === 'Enter') { e.preventDefault(); addNewCategory(); }  // Enter adds instead of saving the recipe
});

// When you come back from the "edit list" tab, show the updated list but keep your picks and typing
async function refreshCategories() {
  try {
    const resp = await fetch('/categories.json');
    if (!resp.ok) return;
    const names = await resp.json();
    const picked = new Set([...catBox.querySelectorAll('input:checked')].map(b => b.value));
    const now = [...catBox.querySelectorAll('input')].map(b => b.value);
    if (now.join('\n') === names.join('\n')) return;
    catBox.replaceChildren(...names.map(n => catLabel(n, picked.has(n))));
  } catch (e) {}
}
window.addEventListener('focus', refreshCategories);
document.addEventListener('visibilitychange', () => { if (!document.hidden) refreshCategories(); });

function addCategoryBox(name) {
  let box = [...catBox.querySelectorAll('input')].find(b => b.value === name);
  if (!box) {
    const label = catLabel(name, true);
    box = label.querySelector('input');
    catBox.append(label);
  }
  box.checked = true;
}
function showSuggestion(name) {
  const area = document.getElementById('suggestBox');
  area.innerHTML = '';
  if (!name) return;
  const box = document.createElement('div');
  box.className = 'suggest';
  box.append('Gemini suggests a new category: ', Object.assign(document.createElement('b'), {textContent: name}), ' ');
  const add = Object.assign(document.createElement('button'), {type: 'button', textContent: 'Add to my categories'});
  const skip = Object.assign(document.createElement('button'), {type: 'button', textContent: 'Ignore'});
  add.onclick = async () => {
    try {
      const d = await post('/categories/add', {name});
      addCategoryBox(d.name);
      box.textContent = `✔ Added "${d.name}" to your list and picked it for this recipe.`;
    } catch (e) { box.textContent = '✖ ' + e.message; }
  };
  skip.onclick = () => box.remove();
  box.append(add, ' ', skip);
  area.append(box);
}

// ----- Make sure a Gemini API key is saved before asking Gemini -----
async function ensureKey() {
  try {
    const s = await (await fetch('/settings/state')).json();
    if (s.key) return true;
  } catch (e) { return true; }  // can't tell: let the request itself report the problem
  const dlg = document.getElementById('keyDialog'), input = document.getElementById('dlgKey');
  const msg = document.getElementById('dlgMsg');
  input.value = ''; msg.textContent = '';
  dlg.showModal();
  input.focus();
  return new Promise(resolve => {
    const done = ok => {
      document.getElementById('dlgSave').onclick = document.getElementById('dlgCancel').onclick = null;
      input.onkeydown = dlg.oncancel = null;
      dlg.close();
      resolve(ok);
    };
    document.getElementById('dlgSave').onclick = async () => {
      msg.textContent = 'Checking the key with Google…';
      try { await window.saveApiKey(input.value); done(true); }
      catch (e) { msg.textContent = '✖ ' + e.message; }
    };
    input.onkeydown = e => { if (e.key === 'Enter') { e.preventDefault(); document.getElementById('dlgSave').click(); } };
    document.getElementById('dlgCancel').onclick = () => done(false);
    dlg.oncancel = e => { e.preventDefault(); done(false); };  // the Esc key
  });
}

function mergeTags(name, extra) {
  const nice = t => { t = t.trim().replace(/\s+/g, ' '); return t.charAt(0).toUpperCase() + t.slice(1); };
  const key = t => {  // same rule as the server: "Egg" and "eggs" are one tag
    const w = nice(t).toLowerCase().replace(/-/g, ' ').split(' '), last = w.pop() || '';
    const one = last.length > 4 && last.endsWith('ies') ? last.slice(0, -3) + 'y'
      : last.length > 4 && /(oes|ches|shes|sses|xes)$/.test(last) ? last.slice(0, -2)
      : last.length > 3 && last.endsWith('s') && !/(ss|us|is)$/.test(last) ? last.slice(0, -1) : last;
    return [...w, one].join(' ');
  };
  const tags = new Map();
  [...field(name).value.split(','), ...(extra || [])].map(nice).filter(Boolean)
    .forEach(t => { if (!tags.has(key(t))) tags.set(key(t), t); });
  field(name).value = [...tags.values()].join(', ');
  field(name).dispatchEvent(new Event('input'));  // e.g. updates the new-tag highlighting
}

document.getElementById('ingTags').addEventListener('click', async () => {
  const btn = document.getElementById('ingTags'), status = document.getElementById('ingStatus');
  if (!await ensureKey()) { status.textContent = 'Cancelled.'; return; }
  btn.disabled = true;
  status.textContent = 'Asking Gemini…';
  try {
    const data = await post('/ingredient-tags', {ingredients: field('ingredients').value});
    mergeTags('ingredient_tags', data.ingredient_tags);
    status.textContent = `✔ ${data.ingredient_tags.length} ingredient tags. Remember to save.`;
  } catch (e) {
    status.textContent = '✖ ' + e.message;
  } finally {
    btn.disabled = false;
  }
});

// ----- Saving: make the ingredient tags automatically when the tag box is empty, or when the ingredient list
// changed and you didn't touch the tags. Tags are only added; if Gemini can't answer, the recipe is saved anyway.
{
  const form = document.getElementById('save').form;
  const startIngredients = field('ingredients').value.trim(), startTags = field('ingredient_tags').value;
  let tagsDone = false;
  form.addEventListener('submit', async e => {
    if (tagsDone) return;  // second round: save for real
    const ings = field('ingredients').value.trim(), tags = field('ingredient_tags').value;
    const needed = ings && (!tags.trim() || (ings !== startIngredients && tags === startTags));
    if (!needed) return;
    e.preventDefault();
    const btn = document.getElementById('save'), status = document.getElementById('ingStatus');
    btn.disabled = true;
    status.textContent = 'Making ingredient tags before saving…';
    try {
      const data = await post('/ingredient-tags', {ingredients: ings});
      mergeTags('ingredient_tags', data.ingredient_tags);
    } catch (err) {
      status.textContent = '';  // no key or Gemini busy: save without new tags
    }
    tagsDone = true;
    btn.disabled = false;
    form.requestSubmit(btn);
  });
}

// ----- Picture: preview a chosen file; fetch a website's cover photo -----
const picFile = document.getElementById('picFile'), picPreview = document.getElementById('picPreview');
const downloadedPic = document.getElementById('downloadedPic'), picStatus = document.getElementById('picStatus');
const hadPicture = !picPreview.hidden;  // the recipe already has a picture
async function dropDownloadedPic() {
  if (downloadedPic.value) {
    const name = downloadedPic.value;
    downloadedPic.value = '';
    await fetch('/discard', {method: 'POST', body: name}).catch(() => {});
  }
}
picFile.addEventListener('change', () => {
  if (!picFile.files.length) return;
  dropDownloadedPic();
  picPreview.src = URL.createObjectURL(picFile.files[0]);
  picPreview.hidden = false;
  picStatus.textContent = 'This picture is saved with the recipe.';
});
async function fetchCoverPhoto(url) {
  if (picFile.value || downloadedPic.value || hadPicture) return;  // never replace your own picture
  picStatus.textContent = 'Getting the cover photo from the recipe page…';
  try {
    const d = await post('/fetch-picture', {url});
    if (picFile.value) { await fetch('/discard', {method: 'POST', body: d.file}); return; }  // you picked one meanwhile
    downloadedPic.value = d.file;
    picPreview.src = '/pictures/' + d.file;
    picPreview.hidden = false;
    picStatus.textContent = '✔ Cover photo from the recipe page. Choose a file above to use another one.';
  } catch (e) { picStatus.textContent = '✖ Could not get the cover photo: ' + e.message; }
}

// ----- Leaving without saving: delete the downloaded video and cover photo -----
let saving = false;
document.getElementById('save').form.addEventListener('submit', () => { saving = true; });
const pendingFile = () => document.getElementById('downloaded').value;
const pendingNames = () => [pendingFile(), downloadedPic.value].filter(Boolean);
document.getElementById('downloaded').value = '';  // never trust a value the browser restored
downloadedPic.value = '';
function releasePreview() {  // Windows can't delete a file the preview is still playing
  const v = document.getElementById('preview');
  v.pause(); v.removeAttribute('src'); v.load(); v.hidden = true;
}
function forgetDownloads() {
  document.getElementById('downloaded').value = '';
  downloadedPic.value = '';
  if (!hadPicture && !picFile.value) picPreview.hidden = true;
}
window.addEventListener('pagehide', () => {
  if (!saving) pendingNames().forEach(n => navigator.sendBeacon('/discard', new Blob([n], {type: 'text/plain'})));
});
window.addEventListener('pageshow', e => {
  // Came back with the browser's Forward button: the downloads were already deleted when you left
  if (e.persisted && pendingNames().length && !saving) {
    if (pendingFile()) {
      releasePreview();
      document.getElementById('videoStatus').textContent =
        'The downloaded video was removed when you left this page. Press Auto-detect to download it again.';
    }
    if (downloadedPic.value) picStatus.textContent = 'The cover photo was removed when you left this page.';
    forgetDownloads();
  }
  saving = false;
});
document.getElementById('cancel').addEventListener('click', async e => {
  e.preventDefault();
  const dirty = [...document.querySelectorAll('form input, form textarea')].some(f =>
    f.type === 'checkbox' ? f.checked !== f.defaultChecked
      : f.type === 'file' ? !!f.value : f.type !== 'hidden' && f.value !== f.defaultValue);
  if (dirty && !confirm('Leave without saving? Your changes will be lost.')) return;
  const target = e.currentTarget.href, names = pendingNames();
  if (names.length) {
    releasePreview();
    await Promise.all(names.map(n => fetch('/discard', {method: 'POST', body: n}).catch(() => {})));
    forgetDownloads();
  }
  location.href = target;
});

document.getElementById('detect').addEventListener('click', async () => {
  const btn = document.getElementById('detect');
  const link = field('link').value.trim(), description = document.getElementById('desc').value.trim();
  if (!link && !description) { document.getElementById('detected').textContent = 'Paste a link first.'; return; }
  btn.disabled = true;
  if (!await ensureKey()) {  // Cancel: nothing is read or downloaded
    document.getElementById('detected').textContent = 'Auto-detect cancelled.';
    btn.disabled = false;
    return;
  }
  const jobs = [detectText(link, description)];
  if (link && document.getElementById('getVideo').checked && !document.getElementById('downloaded').value)
    jobs.push(downloadVideo(link));
  await Promise.all(jobs);
  btn.disabled = false;
});
