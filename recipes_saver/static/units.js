// Metric / imperial converter for recipe text. convertText(text, mode) -> [{t, from?}] pieces,
// where pieces with "from" were converted (from = the original wording).
const UNITS = (() => {
  const FR = {'½': .5, '¼': .25, '¾': .75, '⅓': 1 / 3, '⅔': 2 / 3, '⅛': .125, '⅜': .375, '⅝': .625, '⅞': .875};
  const FRC = '½¼¾⅓⅔⅛⅜⅝⅞';
  const N = '\\d+(?:[.,]\\d+)?';
  // one amount: "1-1/4", "1 1/2", "1/2", "1½", "½", "2.5", "2,5"
  const ONE = `(?:\\d+\\s*-\\s*\\d+\\/\\d+|\\d+\\s+\\d+\\/\\d+|\\d+\\/\\d+|\\d+\\s?[${FRC}]|[${FRC}]|${N})`;
  const QTY = `(${ONE})(?:\\s*(?:-|–|to)\\s*(${ONE}))?`;
  // [pattern, kind, factor to base unit (ml, g, mm), system, spoon name]
  const U = [
    ['fl\\.?\\s?oz|fluid\\s+ounces?', 'vol', 29.57, 'imp'],
    ['cups?', 'vol', 240, 'imp'],
    ['pints?', 'vol', 473, 'imp'],
    ['quarts?', 'vol', 946, 'imp'],
    ['gallons?', 'vol', 3785, 'imp'],
    ['tablespoons?|tbsps?|tbs', 'vol', 15, 'spoon', 'tbsp'],
    ['msk', 'vol', 15, 'spoon', 'tbsp'],
    ['teaspoons?|tsps?', 'vol', 5, 'spoon', 'tsp'],
    ['tsk', 'vol', 5, 'spoon', 'tsp'],
    ['krm', 'vol', 1, 'spoon', 'krm'],
    ['ml|milliliters?|millilitres?', 'vol', 1, 'met'],
    ['cl', 'vol', 10, 'met'],
    ['dl|deciliters?|decilitres?', 'vol', 100, 'met'],
    ['l|liters?|litres?', 'vol', 1000, 'met'],
    ['kg|kilos?|kilograms?', 'wt', 1000, 'met'],
    ['hg', 'wt', 100, 'met'],
    ['g|grams?|gram', 'wt', 1, 'met'],
    ['oz|ounces?', 'wt', 28.35, 'imp'],
    ['lbs?|pounds?', 'wt', 453.6, 'imp'],
    ['°\\s?F|º\\s?F|degrees?\\s+F(?:ahrenheit)?|F°', 'tempF', 1, 'imp'],
    ['°\\s?C|º\\s?C|degrees?\\s+C(?:elsius)?|C°|grader', 'tempC', 1, 'met'],
    ['inch(?:es)?|″|"', 'len', 25.4, 'imp'],
    ['cm|centimet(?:er|re)s?', 'len', 10, 'met'],
    ['mm', 'len', 1, 'met'],
  ];
  const UNIT_RE = U.map(u => `(${u[0]})`).join('|');
  const RE = new RegExp(`${QTY}\\s?(?:${UNIT_RE})(?![\\p{L}\\d])`, 'giu');

  function num(s) {
    s = s.trim();
    let m;
    if ((m = s.match(/^(\d+)\s*-\s*(\d+)\/(\d+)$/)) || (m = s.match(/^(\d+)\s+(\d+)\/(\d+)$/))) return +m[1] + m[2] / m[3];
    if ((m = s.match(/^(\d+)\/(\d+)$/))) return m[1] / m[2];
    if ((m = s.match(new RegExp(`^(\\d+)\\s?([${FRC}])$`)))) return +m[1] + FR[m[2]];
    if (FR[s] !== undefined) return FR[s];
    return parseFloat(s.replace(',', '.'));
  }
  function parse(m) {
    const ui = m.slice(3).findIndex(x => x !== undefined);
    const [, kind, factor, system, spoon] = U[ui];
    return {text: m[0], index: m.index, lo: num(m[1]), hi: m[2] ? num(m[2]) : null,
            kind, factor, system, spoon, unit: m[3 + ui]};
  }

  // ----- number formatting -----
  const NICE = [[0, ''], [.125, '⅛'], [.25, '¼'], [1 / 3, '⅓'], [.5, '½'], [2 / 3, '⅔'], [.75, '¾'], [1, '']];
  function frac(x, eighths = false) {  // 1.33 -> "1⅓"; eighths only for small spoon amounts
    const nice = eighths ? NICE : NICE.filter(n => n[1] !== '⅛');
    let w = Math.floor(x), f = x - w, best = nice[0];
    for (const n of nice) if (Math.abs(f - n[0]) < Math.abs(f - best[0])) best = n;
    if (best[0] === 1) { w += 1; best = nice[0]; }
    if (!w && !best[1]) return x > 0 ? (eighths ? '⅛' : '¼') : '0';
    return (w ? String(w) : '') + best[1];
  }
  const fracValue = t => {  // "1¾" -> 1.75
    const m = t.match(/^(\d*)([½¼¾⅓⅔⅛]?)$/u);
    return m ? (+m[1] || 0) + (FR[m[2]] || 0) : parseFloat(t);
  };
  function dec(x, step) {  // round to a step, trim trailing zeros
    const r = Math.round(x / step) * step;
    return (+r.toFixed(2)).toString();
  }
  const both = (m, f) => m.hi == null ? f(m.lo) : `${f(m.lo)}–${f(m.hi)}`;

  // ----- conversions: return the new text for one measure -----
  function toMetric(m) {
    if (m.kind === 'tempF') return both(m, v => dec((v - 32) * 5 / 9, 5)) + '°C';
    const base = v => v * m.factor;
    if (m.kind === 'wt') {
      const g = base(m.hi ?? m.lo);
      if (g >= 1000) return both(m, v => dec(base(v) / 1000, .1)) + ' kg';
      return both(m, v => dec(base(v), base(v) >= 50 ? 5 : 1)) + ' g';
    }
    if (m.kind === 'vol') {
      const ml = base(m.hi ?? m.lo);
      if (ml >= 1000) return both(m, v => dec(base(v) / 1000, .1)) + ' l';
      if (ml >= 100) return both(m, v => dec(base(v) / 100, .1)) + ' dl';
      return both(m, v => dec(base(v), 5)) + ' ml';
    }
    if (m.kind === 'len') return both(m, v => dec(base(v) / 10, .5)) + ' cm';
    return m.text;
  }
  function toImperial(m) {
    if (m.kind === 'tempC') return both(m, v => { const f = v * 9 / 5 + 32; return dec(f, f >= 250 ? 25 : 5); }) + '°F';
    const base = v => v * m.factor;
    if (m.kind === 'wt') {
      const g = base(m.hi ?? m.lo);
      if (g >= 453.6) return both(m, v => dec(base(v) / 453.6, .1)) + ' lb';
      return both(m, v => { const oz = base(v) / 28.35; return oz >= 10 ? dec(oz, 1) : oz >= 2 ? frac(Math.round(oz * 2) / 2) : frac(oz); }) + ' oz';
    }
    if (m.kind === 'vol') {
      if (m.system === 'spoon' && m.spoon !== 'krm') return both(m, frac) + ' ' + m.spoon;  // msk -> tbsp, tsk -> tsp
      const ml = base(m.hi ?? m.lo);
      if (ml >= 60) {
        const t = both(m, v => frac(base(v) / 240));
        return t + (m.hi == null && fracValue(t) <= 1 ? ' cup' : ' cups');
      }
      if (ml >= 15) return both(m, v => frac(base(v) / 15)) + ' tbsp';
      return both(m, v => frac(base(v) / 5, true)) + ' tsp';
    }
    if (m.kind === 'len') return both(m, v => frac(base(v) / 25.4)) + ' inch';
    return m.text;
  }

  // ----- scaling (portions) -----
  const SCALES = new Set(['vol', 'wt']);  // never scale temperatures, lengths or times
  function scaled(m, f) {
    if (f === 1 || !SCALES.has(m.kind)) return m;
    return {...m, lo: m.lo * f, hi: m.hi == null ? null : m.hi * f, scaledBy: f};
  }
  function sameUnit(m) {  // a scaled measure written in its own unit, e.g. "1 cup" x2 -> "2 cups"
    if (!m.scaledBy) return m.text;
    const spaced = /\s$/.test(m.text.slice(0, m.text.length - m.unit.length));
    let f;
    if (m.system === 'met') {
      f = m.factor === 1 ? (v => dec(v, v >= 50 ? 5 : 1))   // g, ml: whole numbers
        : (v => dec(v, v < 10 ? .05 : .5));                 // kg, l, dl, cl, hg: e.g. 0.75 kg, 1.25 dl
    } else f = v => frac(v, m.system === 'spoon');
    let unit = m.unit;
    if (/^cup$/i.test(unit) && (m.hi ?? m.lo) > 1.01) unit += 's';
    if (/^cups$/i.test(unit) && (m.hi ?? m.lo) <= 1.01) unit = unit.slice(0, -1);
    return both(m, f) + (spaced ? ' ' : '') + unit;
  }
  const COUNT = new RegExp(`^(\\s*)(${ONE})(?:\\s*(?:-|–|to)\\s*(${ONE}))?(?=\\s+\\D)`, 'u');

  // ----- one line -----
  // opts.scale multiplies amounts (portions); opts.counts also scales a plain number at the start ("2 eggs")
  function convertLine(line, mode, opts = {}) {
    const f = opts.scale || 1;
    const metricOrImp = mode === 'metric' || mode === 'imperial';
    if (!metricOrImp && f === 1) return [{t: line}];
    const want = mode === 'metric' ? 'met' : 'imp';
    const fits = m => !metricOrImp || m.system === want ||
      m.system === 'spoon' && (mode === 'imperial' ? m.spoon !== 'krm' && !/msk|tsk/i.test(m.unit) : true);
    const conv = m => !metricOrImp ? sameUnit(m) : (mode === 'metric' ? toMetric : toImperial)(m);
    const keep = m => sameUnit(m);  // stays in its own unit (only changes when scaled)
    const ms = [...line.matchAll(RE)].map(parse).map(m => scaled(m, f));
    const edits = [];  // {start, end, t, from}
    // a plain count at the start of an ingredient line: "2 eggs", "1-1/2 scoop"
    if (opts.counts && f !== 1) {
      const c = line.match(COUNT);
      if (c && !ms.some(m => m.index <= c[1].length)) {
        const lo = num(c[2]) * f, hi = c[3] ? num(c[3]) * f : null;
        const t = hi == null ? frac(lo) : `${frac(lo)}–${frac(hi)}`;
        edits.push({start: c[1].length, end: c[0].length, t, from: c[0].trim()});
      }
    }
    if (!ms.length && !edits.length) return [{t: line}];
    // measures written alone in brackets, e.g. "(80g)" or "(160°C)"
    const paren = m => {
      const before = line.slice(0, m.index).match(/\(\s*$/), after = line.slice(m.index + m.text.length).match(/^\s*\)/);
      return before && after ? {start: m.index - before[0].length, end: m.index + m.text.length + after[0].length} : null;
    };
    const change = (m, t) => { if (t !== m.text) edits.push({start: m.index, end: m.index + m.text.length, t, from: m.text}); };
    const outside = ms.filter(m => !paren(m)), inside = ms.filter(m => paren(m));
    const group = m => m.kind === 'vol' || m.kind === 'wt' ? 'amount' : m.kind.startsWith('temp') ? 'temp' : m.kind;
    if (metricOrImp && outside.length === 1 && inside.length === 1 && group(outside[0]) === group(inside[0])) {
      // The author gave both: show the one for the chosen system and drop the other
      const P = outside[0], Q = inside[0], q = paren(Q);
      if (fits(P)) {
        const s = q.start > 0 && /\s/.test(line[q.start - 1]) ? q.start - 1 : q.start;
        edits.push({start: s, end: q.end, t: '', from: line.slice(q.start, q.end).trim()});
        change(P, P.system === 'spoon' && mode === 'imperial' && P.spoon !== P.unit.toLowerCase() ? conv(P) : keep(P));
      } else if (fits(Q)) {
        edits.push({start: P.index, end: P.index + P.text.length,
                    t: keep(Q).replace(/(\d)(\p{L})/u, '$1 $2'), from: P.text});
        const s = /\s/.test(line[q.start - 1] || '') ? q.start - 1 : q.start;
        edits.push({start: s, end: q.end, t: '', from: ''});
      } else {
        for (const m of [P, Q]) change(m, conv(m));
      }
    } else {
      for (const m of ms) change(m, fits(m) ? keep(m) : conv(m));
    }
    edits.sort((a, b) => a.start - b.start);
    const out = [];
    let at = 0;
    for (const e of edits) {
      if (e.start < at) continue;
      if (e.start > at) out.push({t: line.slice(at, e.start)});
      if (e.t || e.from) out.push({t: e.t, from: e.from});
      at = e.end;
    }
    if (at < line.length) out.push({t: line.slice(at)});
    return out;
  }
  const convertText = (text, mode, opts) =>
    text.split('\n').flatMap((l, i) => (i ? [{t: '\n'}] : []).concat(convertLine(l, mode, opts)));
  return {convertLine, convertText};
})();
{
// Shared state for the recipe page: unit system and portions (scale = chosen portions / recipe portions)
window.RECIPE = {mode: UNIT_MODE, scale: 1, base: BASE_PORTIONS};
const blocks = [...document.querySelectorAll('.conv-text')];
blocks.forEach(b => { b.dataset.orig = b.textContent; });
function render() {
  const {mode, scale} = window.RECIPE;
  for (const b of blocks) {
    b.replaceChildren(...UNITS.convertText(b.dataset.orig, mode, {scale, counts: b.dataset.counts === '1'}).map(p => {
      if (p.from === undefined) return document.createTextNode(p.t);
      if (!p.t) return document.createTextNode('');
      const s = document.createElement('span');
      s.className = 'conv';
      s.textContent = p.t;
      s.title = 'Original recipe: ' + p.from;
      return s;
    }));
  }
  document.querySelectorAll('[data-units]').forEach(btn => btn.classList.toggle('on', btn.dataset.units === mode));
  document.dispatchEvent(new Event('recipe:update'));
}
document.querySelectorAll('[data-units]').forEach(btn => btn.addEventListener('click', () => {
  window.RECIPE.mode = btn.dataset.units;
  render();
  fetch('/settings/units', {method: 'POST', headers: {'Content-Type': 'application/json'},
                            body: JSON.stringify({units: btn.dataset.units})}).catch(() => {});
}));
// Portions: change how many, the recipe itself keeps its own number
const box = document.getElementById('portions'), reset = document.getElementById('portReset');
function setPortions(n) {
  n = Math.min(Math.max(Math.round(+n * 2) / 2 || window.RECIPE.base, 0.5), 999);
  box.value = n;
  window.RECIPE.scale = n / window.RECIPE.base;
  reset.hidden = n === window.RECIPE.base;
  box.classList.toggle('changed', n !== window.RECIPE.base);
  render();
}
if (box) {
  box.addEventListener('change', () => setPortions(box.value));
  document.getElementById('portMinus').addEventListener('click', () => setPortions(+box.value - 1 || 0.5));
  document.getElementById('portPlus').addEventListener('click', () => setPortions(Math.floor(+box.value) + 1));
  reset.addEventListener('click', e => { e.preventDefault(); setPortions(window.RECIPE.base); });
}
render();
}
