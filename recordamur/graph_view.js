/*
 * The Recordamur graph view. One file, no libraries, nothing loaded from the web.
 *
 *   recordamurGraph(element, { nodes, links }, { questions: [], full: false, intro: false })
 *
 * Used by `recordamur visualize` (full: the whole window) and by the home page.
 * Asking a question follows the same rules as session.query in Python: find the
 * facts that share words with it, then follow links outward for three steps.
 */
(() => {
'use strict';
const BG = '#fff', INK = '#101418', SOFT = '#2f373e', DIM = '#59626b', FAINT = '#7d868e', LINE = '#cdd3d8', MARK = '#ffd84a', PEN = '#a07800';
const DAY = 864e5, FONT = '"IBM Plex Sans", system-ui, sans-serif';
const KIND = { ENTITY: 'Person or thing', CONCEPT: 'Fact', EVENT: 'Event', PREFERENCE: 'Preference', BELIEF: 'Belief',
  PROCEDURE: 'How-to', SESSION: 'Conversation', SESSION_SUMMARY: 'Conversation summary', WORKING: 'Short-term note' };

const CSS = `
.cg{display:flex;flex-direction:column;color:${INK};font:16px/1.5 ${FONT}}
.cg,.cg *{box-sizing:border-box;min-width:0}
.cg button,.cg input,.cg select{font:inherit;color:inherit;background:none;border:0;border-radius:0;margin:0;padding:0}
.cg button{cursor:pointer;min-height:44px;text-align:left}
.cg button:hover{text-decoration:underline;text-underline-offset:5px;text-decoration-thickness:1px}
.cg :focus-visible{outline:2px solid ${INK};outline-offset:4px}
.cg small{display:block;font-size:14px;line-height:1.4;color:${DIM}}
.cg-ask{display:flex;gap:24px;align-items:end;border-bottom:1px solid ${FAINT}}
.cg-ask label{flex:1}
.cg-ask label span{display:block;font-size:14px;color:${DIM}}
.cg-ask input{width:100%;height:56px;font-size:clamp(20px,2vw,26px)}
.cg-ask input::placeholder{color:#6b747c;opacity:1}
.cg-ask:focus-within{border-color:${INK}}.cg-ask input:focus-visible{outline:0}
.cg-ask button{height:56px;font-size:17px;font-weight:600}
.cg-try{display:flex;flex-wrap:wrap;gap:0 30px;padding-top:8px;color:${DIM}}
.cg-try button:hover{color:${INK}}
.cg-body{display:grid;grid-template-columns:minmax(0,1fr) minmax(260px,340px);gap:0 40px;margin-top:20px}
.cg-map{position:relative;height:min(660px,78vh);min-height:460px}
.cg-map canvas{position:absolute;inset:0;width:100%;height:100%;touch-action:pan-y;cursor:grab}
.cg-map canvas.over{cursor:pointer}
.cg-zoom{position:absolute;right:0;bottom:0;display:flex;gap:4px;background:${BG}}
.cg-zoom button{width:44px;text-align:center;font-size:22px;color:${DIM}}.cg-zoom button:last-child{width:auto;padding-inline:8px;font-size:16px}
.cg-side{height:min(660px,78vh);min-height:460px;overflow:auto;scrollbar-width:thin;scrollbar-color:${LINE} transparent;padding:4px}
.cg-side h3{margin:0;font-size:20px;font-weight:600;line-height:1.3;overflow-wrap:anywhere}
.cg-side p{margin:10px 0 0}
.cg-side ul{list-style:none;margin:16px 0 0;padding:0}
.cg-side li{border-top:1px solid ${LINE}}
.cg-side li button{width:100%;padding-block:11px;line-height:1.35;overflow-wrap:anywhere}
.cg-side li small{margin-top:3px}
.cg-side s{color:${DIM}}
.cg-side ins{background:${MARK};text-decoration:none;padding:1px 4px}
.cg-side .cg-more{color:${DIM}}
.cg-time{display:flex;align-items:center;gap:20px;border-top:1px solid ${LINE};padding-top:8px;margin-top:12px}
.cg-time input{flex:1;height:44px;accent-color:${INK};cursor:pointer}
.cg-time output{min-width:9.5em;text-align:right;font-variant-numeric:tabular-nums}
.cg-time button{min-width:3.2em;color:${DIM}}
.cg-only{display:flex;align-items:center;gap:8px;color:${DIM}}.cg-only select{height:44px;background:${BG}}
.cg.full{height:100dvh;padding:14px 28px 12px}
.cg.full .cg-body{flex:1;min-height:0;grid-template-rows:minmax(0,1fr)}.cg.full .cg-map,.cg.full .cg-side{height:auto;min-height:0}
.cg.full .cg-map canvas{touch-action:none}
@media(max-width:900px){
.cg-body,.cg.full .cg-body{grid-template-columns:minmax(0,1fr);grid-template-rows:auto;gap:20px}
.cg-map,.cg.full .cg-map{height:min(500px,66vh);min-height:400px}
.cg-side,.cg.full .cg-side{height:auto;min-height:0;overflow:visible}
.cg-time{flex-wrap:wrap;gap:0 16px}.cg-time input{order:3;flex:1 0 100%}.cg-time output{margin-left:auto}
.cg-try{flex-direction:column}
.cg.full{height:auto;padding:12px 20px}
}`;

// ---------------------------------------------------------------- searching

const STOP = new Set(('a an the is are was were be been have has had do does did will would should may might can could to of in on at for with by from as and or but not this that it its also more than just very all any one two get use uses used using new add i my me you your we our what which who when where how first last after before about').split(' '));

// Close to the Porter stemmer that SQLite uses, for the endings that matter.
const stem = w => {
  if (w.length < 3) return w;
  w = w.replace(/sses$/, 'ss').replace(/ies$/, 'i').replace(/([^s])s$/, '$1');
  const m = /^(.*[aeiouy].*?)(ed|ing)$/.exec(w);
  if (m) {
    w = m[1];
    if (/(at|bl|iz)$/.test(w)) w += 'e';
    else if (/([^aeioulsz])\1$/.test(w)) w = w.slice(0, -1);
  }
  // "idempotency" and "idempotent" are one word to it, as long as enough is left without the ending.
  const e = /^(.+?)(e?ment|en(?:t|ce|cy)|an(?:t|ce|cy))$/.exec(w);
  if (e && (e[1].match(/[aeiouy]+[^aeiouy]+/g) || []).length > 1) return e[1];
  return w.replace(/([aeiouy].*)y$/, '$1i').replace(/^(.*[aeiouy].*[^aeiou])e$/, '$1');
};
const words = t => (t.toLowerCase().match(/[\p{L}\p{N}]+/gu) || []).map(stem);

function terms(question) {
  const out = new Map();
  for (const raw of question.match(/[\p{L}\p{N}_]+/gu) || []) {
    const w = raw.toLowerCase();
    if (STOP.has(w) || !(w.length >= 3 || /\d/.test(w) && w.length === 2 || raw.length === 2 && raw === raw.toUpperCase())) continue;
    out.set(stem(w), w.length >= 7 && /^\p{L}+$/u.test(w) ? stem(w.slice(0, Math.max(5, w.length - 3))) : null);
    if (out.size >= 10) break;
  }
  return out;
}

function search(question, nodes, isLive) {
  const want = terms(question), n = nodes.length, avg = nodes.reduce((a, d) => a + d.words.length, 0) / (n || 1);
  const score = new Map();
  // A long word is searched twice, whole and by its beginning, as the real search does.
  for (const same of [...want].flatMap(([word, prefix]) => [w => w === word, ...(prefix ? [w => w.startsWith(prefix)] : [])])) {
    const hits = [];
    for (const d of nodes) {
      const tf = d.words.filter(same).length;
      if (tf) hits.push([d, tf]);
    }
    const idf = Math.max(1e-6, Math.log((n - hits.length + .5) / (hits.length + .5)));
    for (const [d, tf] of hits) score.set(d, (score.get(d) || 0) + idf * tf * 2.2 / (tf + 1.2 * (.25 + .75 * d.words.length / avg)));
  }
  return [...score].filter(([d]) => isLive(d)).sort((a, b) => b[1] - a[1]).map(([d]) => d);
}

/** What changed between two versions, if it is one short run of words: "The launch is on", "June 12", "June 26", "". */
function correction(was, now) {
  const a = was.trim().split(/\s+/), b = now.trim().split(/\s+/), least = Math.min(a.length, b.length);
  let i = 0, j = 0;
  while (i < least && a[i] === b[i]) i++;
  while (j < least - i && a[a.length - 1 - j] === b[b.length - 1 - j]) j++;
  // Show a whole date: "June 12" to "June 26", not "12" to "26".
  if (i > 1 && /^\d/.test(a[i] || '') && /^(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?$/i.test(a[i - 1])) i--;
  const old = a.slice(i, a.length - j), next = b.slice(i, b.length - j);
  if (i + j < 2 || !old.length || !next.length || old.length > 4 || next.length > 4) return null;
  return { pre: b.slice(0, i).join(' '), was: old.join(' '), now: next.join(' '), post: j ? b.slice(-j).join(' ') : '' };
}

/** Turn plain data into facts that know their own links. */
function load(data) {
  const byId = new Map(), nodes = data.nodes.map(n => {
    const d = { ...n, from: Date.parse(n.created), until: n.replaced ? Date.parse(n.replaced) : Infinity,
      words: words(n.text), edges: [], near: new Set(), show: 0, lit: 0 };
    byId.set(d.id, d); return d;
  });
  const links = data.links.map(l => ({ ...l, a: byId.get(l.source), b: byId.get(l.target), replaces: l.type === 'SUPERSEDES' })).filter(e => e.a && e.b && e.a !== e.b);
  for (const e of links) { e.a.edges.push(e); e.b.edges.push(e); e.a.near.add(e.b); e.b.near.add(e.a); }
  for (const e of links) if (e.replaces) e.a.fix ||= correction(e.b.text, e.a.text);
  return { nodes, links };
}

/** Facts for a question, best first: [{ node, hop, via, score }]. hop 0 shares words with it; the rest came through a link. */
function ask(question, nodes, isLive, now) {
  const seeds = search(question, nodes, isLive), top = seeds.slice(0, 8);
  const level = new Map(top.map(d => [d, 1])), found = new Map(top.map(d => [d, { hop: 0, via: null }]));
  let front = new Map(level);
  for (let hop = 1; hop <= 3 && front.size; hop++) {
    const next = new Map();
    for (const [d, v] of front) for (const e of d.edges) {
      const o = e.a === d ? e.b : e.a, got = v * e.weight * .5;
      if (!isLive(o) || got < .05) continue;
      const was = level.get(o) || 0, sum = Math.min(1, was + got);
      if (sum <= was) continue;
      if (!found.has(o)) found.set(o, { hop, via: d });
      level.set(o, sum); next.set(o, sum);
    }
    front = next;
  }
  const score = new Map([...level].map(([d, v]) => [d, .6 * v]));
  top.forEach((d, i) => score.set(d, 1 - .03 * i));
  seeds.slice(8).forEach((d, i) => {
    score.set(d, Math.max(score.get(d) || 0, Math.max(.3, .75 - .02 * i)));
    found.set(d, { hop: 0, via: null });
  });
  for (const [d, v] of score) score.set(d, v + .08 * d.salience + .04 * .5 ** (Math.max(0, now - d.from) / DAY / 60));
  const list = [...score].sort((a, b) => b[1] - a[1]), best = list.length ? list[0][1] : 0;
  return list.filter(([, v], i) => i < 5 || v >= .3 * best).map(([node, v]) => ({ node, score: v, ...found.get(node) }));
}

// ---------------------------------------------------------------- layout

/** Pushes facts apart, pulls linked ones together. Sentences are wide, so sideways room counts for less. */
class Layout {
  constructor(nodes, links, aspect) { // links: one per pair
    this.nodes = nodes; this.links = links; this.heat = 1; this.aspect = aspect;
    const order = [...nodes].sort((a, b) => b.edges.length - a.edges.length);
    order.forEach((d, i) => { const r = 42 * Math.sqrt(i + .5), t = i * 2.39996; d.x = r * Math.cos(t) * 1.5; d.y = r * Math.sin(t); d.vx = d.vy = 0; });
  }
  step() {
    const { nodes, links, heat } = this, CELL = 330, grid = new Map(), SQUASH = .62;
    for (const d of nodes) {
      const k = Math.floor(d.x * SQUASH / CELL) + ',' + Math.floor(d.y / CELL);
      grid.has(k) ? grid.get(k).push(d) : grid.set(k, [d]);
    }
    for (const [k, list] of grid) {
      const [cx, cy] = k.split(',').map(Number);
      for (let i = -1; i < 2; i++) for (let j = -1; j < 2; j++) for (const b of grid.get((cx + i) + ',' + (cy + j)) || []) for (const a of list) {
        if (a === b) continue;
        const dx = (a.x - b.x) * SQUASH, dy = a.y - b.y, q = dx * dx + dy * dy + 40;
        if (q > CELL * CELL) continue;
        const f = 9500 * heat / q / Math.sqrt(q);
        a.vx += dx * f; a.vy += dy * f;
      }
    }
    for (const e of links) {
      const { a, b } = e, dx = b.x - a.x, dy = b.y - a.y, len = Math.hypot(dx, dy) || 1;
      // A fact with many links is held loosely by each, so busy ones don't collapse into a knot.
      const rest = e.replaces ? 64 : 150, pull = heat * (len - rest) / len * (e.replaces ? .35 : .3 * e.weight ** 2 / Math.sqrt(Math.max(a.near.size, b.near.size)));
      a.vx += dx * pull; a.vy += dy * pull; b.vx -= dx * pull; b.vy -= dy * pull;
    }
    const g = .02 * heat;
    for (const d of nodes) {
      d.vx -= d.x * g / Math.max(1, this.aspect); d.vy -= d.y * g * Math.max(1, this.aspect) * .8;
      if (d.held) { d.vx = d.vy = 0; continue; }
      d.x += d.vx *= .6; d.y += d.vy *= .6;
    }
    this.heat *= .985;
  }
  run(ms, min = .02) { const end = performance.now() + ms; while (this.heat > min && performance.now() < end) this.step(); return this.heat > min; }
}

// ---------------------------------------------------------------- the view

const el = (tag, attrs = {}, ...kids) => {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) k.startsWith('on') ? e.addEventListener(k.slice(2), v) : k in e && k !== 'list' ? e[k] = v : e.setAttribute(k, v);
  e.append(...kids.filter(k => k != null));
  return e;
};
const showDay = t => new Date(t).toLocaleDateString('en-US', { month: 'long', day: 'numeric', year: 'numeric', timeZone: 'UTC' });
const plural = (n, w) => `${n.toLocaleString('en-US')} ${w}${n === 1 ? '' : 's'}`;

function recordamurGraph(root, data, { questions = [], full = false, intro = false } = {}) {
  if (!document.getElementById('cg-css')) document.head.append(el('style', { id: 'cg-css', textContent: CSS }));
  const still = matchMedia('(prefers-reduced-motion:reduce)').matches;

  const { nodes, links } = load(data);
  // Two facts can be linked more than once. Draw one line, and prefer the one that says "replaced".
  const lines = [...links].sort((x, y) => y.replaces - x.replaces).filter((e, i, all) => {
    const k = [e.a.id, e.b.id].sort().join(); return !(all.seen ||= new Set()).has(k) && all.seen.add(k);
  });
  const rank = [...nodes].sort((a, b) => b.near.size + 4 * (b.kind === 'ENTITY') - a.near.size - 4 * (a.kind === 'ENTITY'));
  const start = nodes.length ? Math.min(...nodes.map(d => d.from)) : Date.now();
  const end = nodes.length ? Math.max(...nodes.map(d => Math.max(d.from, d.replaced ? d.until : 0))) : start;
  const days = Math.max(0, Math.ceil((end - start) / DAY));

  let at = end, kind = '', found = [], asked = '', chosen = null, hover = null, all = false, wave = 0, playing = 0, chosenDay = false;
  const born = d => d.from <= at, old = d => at >= d.until;
  const quiet = d => d.zone !== 'active' && !d.replaced && at >= end;
  const live = d => born(d) && !old(d) && !quiet(d);
  const seen = d => born(d) && (!kind || (kind === 'now' ? live(d) : d.kind === kind));

  // With no questions given, offer the names this memory knows best.
  if (full && !questions.length) questions = [...new Set(rank.filter(d => d.kind === 'ENTITY' && d.zone === 'active')
    .map(d => d.text.split(/\s*[,:(—–]|\s-\s/)[0].trim()).filter(t => t && t.split(/\s+/).length <= 4))].slice(0, 5);

  // ---- parts
  const input = el('input', { type: 'text', placeholder: 'Type a question', autocomplete: 'off', enterKeyHint: 'search' });
  const form = el('form', { className: 'cg-ask', onsubmit: e => { e.preventDefault(); submit(input.value); } },
    el('label', {}, el('span', { textContent: full ? 'Ask your memory' : 'Ask this memory' }), input), el('button', { textContent: 'Ask' }));
  const tries = questions.length ? el('div', { className: 'cg-try' }, ...questions.map(q => el('button', { type: 'button', textContent: q, onclick: () => { input.value = q; submit(q); } }))) : null;
  const canvas = el('canvas', { role: 'img', 'aria-label': 'A map of the facts in this memory, with lines between related ones. The same facts are listed beside it.' });
  const zoomBy = f => aim({ k: view.k * f, x: view.x, y: view.y });
  const map = el('div', { className: 'cg-map' }, canvas, el('div', { className: 'cg-zoom' },
    el('button', { type: 'button', textContent: '−', 'aria-label': 'Zoom out', onclick: () => zoomBy(1 / 1.4) }),
    el('button', { type: 'button', textContent: '+', 'aria-label': 'Zoom in', onclick: () => zoomBy(1.4) }),
    el('button', { type: 'button', textContent: 'Show all', onclick: () => { found = []; asked = input.value = ''; chosen = null; tell(); frame(nodes.filter(seen)); } })));
  const side = el('div', { className: 'cg-side', role: 'region', 'aria-label': 'Facts', 'aria-live': 'polite', tabIndex: 0 });
  const range = el('input', { type: 'range', min: 0, max: days, value: days, step: 1, 'aria-label': 'Go back in time', oninput: () => { stop(); chosenDay = true; when(+range.value); } });
  const date = el('output'), play = el('button', { type: 'button', textContent: 'Play', onclick: () => { if (playing) { stop(); chosenDay = true; } else replay(); } });
  const kinds = [...new Set(nodes.map(d => d.kind))];
  const filter = full && nodes.length ? el('label', { className: 'cg-only' }, 'Show',
    el('select', { onchange: e => { kind = e.target.value; tell(); wake(); } }, el('option', { value: '', textContent: 'everything' }), el('option', { value: 'now', textContent: 'only what is current' }), ...kinds.map(k => el('option', { value: k, textContent: (KIND[k] || k).toLowerCase() })))) : null;
  const time = days ? el('div', { className: 'cg-time' }, play, range, date, filter) : filter;
  root.classList.add('cg'); root.classList.toggle('full', full);
  root.replaceChildren(...[form, tries, el('div', { className: 'cg-body' }, map, side), time].filter(Boolean));

  // ---- the list beside the map
  const wording = d => old(d) ? el('s', { textContent: d.text })
    : d.fix ? el('span', {}, d.fix.pre, ' ', el('s', { textContent: d.fix.was }), ' ', el('ins', { textContent: d.fix.now }), d.fix.post && ' ' + d.fix.post) : d.text;
  const entry = (d, note) => {
    const b = el('button', { type: 'button', onclick: () => pick(d), onmouseenter: () => { hover = d; wake(); }, onmouseleave: () => { hover = null; wake(); } });
    b.append(wording(d), note ? el('small', { textContent: note }) : '');
    return el('li', {}, b);
  };
  const by = d => d.by ? ` by ${d.by}` : '';
  const cut = t => t.length > 46 ? t.slice(0, 44).trimEnd() + '…' : t;
  function tell() {
    const say = [];
    if (chosen) {
      const d = chosen, near = [...d.near].filter(born);
      const newer = d.edges.find(e => e.replaces && e.b === d && born(e.a)), older = d.edges.find(e => e.replaces && e.a === d);
      say.push(el('button', { type: 'button', className: 'cg-more', textContent: found.length ? 'Back to the answer' : 'Back', onclick: () => { chosen = null; tell(); wake(); } }));
      say.push(el('h3', {}, wording(d)));
      say.push(el('p', {}, el('small', { textContent: `${KIND[d.kind] || d.kind}. Saved ${showDay(d.from)}${by(d)}.${quiet(d) ? ' Gone quiet from lack of use.' : ''}` })));
      if (newer && old(d)) say.push(el('ul', {}, entry(newer.a, `Replaced this on ${showDay(d.until)}${by(newer.a)}`)));
      if (older) say.push(el('ul', {}, entry(older.b, `The old version, true until ${showDay(older.b.until === Infinity ? d.from : older.b.until)}${older.b.by ? `. Saved by ${older.b.by}` : ''}`)));
      const rest = near.filter(o => o !== newer?.a && o !== older?.b);
      if (rest.length) say.push(el('p', {}, el('small', { textContent: 'Linked to' })), el('ul', { style: 'margin-top:8px' }, ...rest.map(o => entry(o))));
    } else if (asked) {
      if (!found.length) say.push(el('h3', { textContent: 'Nothing about that yet.' }), el('p', {}, el('small', { textContent: at < end ? 'It may have learned it later. Try moving the date.' : 'Try a word that appears in the map.' })));
      else {
        const shown = all ? found : found.slice(0, 6);
        say.push(el('small', { textContent: 'What it finds, best first' }), el('ul', { style: 'margin-top:8px' }, ...shown.map(({ node, via }) => {
          const was = node.edges.find(e => e.replaces && e.a === node);
          return entry(node, [via ? `Found through “${cut(via.text)}”` : 'Matches your words', was && !node.fix && `Replaced “${cut(was.b.text)}”`, node.by && `${was ? 'Changed' : 'Saved'} by ${node.by}, ${showDay(node.from)}`].filter(Boolean).join('. '));
        })));
        if (found.length > shown.length) say.push(el('button', { type: 'button', className: 'cg-more', textContent: `Show ${found.length - shown.length} more, less related`, onclick: () => { all = true; tell(); wake(); } }));
      }
    } else {
      const here = nodes.filter(seen), fixed = here.filter(old).length;
      say.push(el('h3', { textContent: here.length ? plural(here.length, 'fact') + (fixed ? `, ${fixed} since corrected` : '') : 'Nothing saved yet.' }));
      if (here.length) say.push(el('p', {}, el('small', { textContent: 'Ask something, or pick a fact to see what it’s linked to.' })),
        el('ul', {}, ...rank.filter(seen).slice(0, full ? 300 : 7).map(d => entry(d))));
    }
    side.replaceChildren(...say); side.scrollTop = 0;
  }

  // ---- actions
  // A question asked while the dates are playing is about today, unless you chose a day yourself.
  function submit(q) { stop(); if (!chosenDay && +range.value < days) when(days); go(q); }
  function go(q) {
    asked = q.trim(); chosen = null; all = false;
    found = asked ? ask(asked, nodes.filter(born), live, at) : [];
    wave = still ? 0 : performance.now(); // 0: show the whole answer at once
    // Stacked on a phone, the map can be below the question: bring the answer into view.
    if (matchMedia('(max-width:900px)').matches) { input.blur(); map.scrollIntoView({ block: 'start', behavior: still ? 'auto' : 'smooth' }); }
    tell(); frame(found.length ? found.slice(0, 6).map(f => f.node) : nodes.filter(seen));
  }
  function pick(d) { stop(); chosen = d; tell(); frame([d, ...d.near].filter(born)); }
  function when(n) {
    at = n >= days ? end : start + n * DAY; range.value = n; date.textContent = showDay(at);
    range.setAttribute('aria-valuetext', date.textContent);
    if (chosen && !born(chosen)) chosen = null;
    if (asked) { found = ask(asked, nodes.filter(born), live, at); wave = 0; frame(found.length ? found.slice(0, 6).map(f => f.node) : nodes.filter(seen)); }
    tell(); wake();
  }
  function stop() { cancelAnimationFrame(playing); playing = 0; play.textContent = 'Play'; }
  function replay() {
    const from = +range.value >= days ? 0 : +range.value, t0 = performance.now(), took = (full ? 5000 : 9000) * (1 - from / days);
    play.textContent = 'Pause'; chosen = null;
    if (!asked) frame(nodes);
    const tick = t => {
      const p = Math.min(1, (t - t0) / took), n = Math.round(from + (days - from) * p);
      if (n !== +range.value || !p) when(n);
      if (p < 1) playing = requestAnimationFrame(tick); else stop();
    };
    playing = requestAnimationFrame(tick);
  }

  // ---- drawing
  const ctx = canvas.getContext('2d');
  let W = 0, H = 0, view = { k: 1, x: 0, y: 0 }, goal = null, boxes = [], raf = 0, layout = null;
  const sx = d => (d.x - view.x) * view.k + W / 2, sy = d => (d.y - view.y) * view.k + H / 2;
  const wake = () => { raf ||= requestAnimationFrame(draw); };
  function aim(v) { goal = { k: Math.max(.03, Math.min(4, v.k)), x: v.x, y: v.y }; if (still) { view = goal; goal = null; } wake(); }
  function frame(list) {
    if (!list.length || !W) return;
    const xs = list.map(d => d.x), ys = list.map(d => d.y), x0 = Math.min(...xs), x1 = Math.max(...xs), y0 = Math.min(...ys), y1 = Math.max(...ys);
    const pad = W < 600 ? 74 : 104;
    aim({ k: Math.min(W < 600 ? 1.15 : 1.6, (W - 2 * pad) / (x1 - x0 || 1), (H - 84) / (y1 - y0 || 1)), x: (x0 + x1) / 2, y: (y0 + y1) / 2 });
  }
  const wrapped = new Map();
  // A corrected fact keeps its old value in place, struck through, with the new one written above it.
  function wrapFix(fix, px, max) {
    const key = 'fix' + px + max + JSON.stringify(fix);
    if (wrapped.has(key)) return wrapped.get(key);
    const font = `${px}px ${FONT}`, pen = `600 ${px}px ${FONT}`, rows = [[]];
    ctx.font = pen; const nowW = ctx.measureText(fix.now).width;
    ctx.font = font; const gap = ctx.measureText(' ').width;
    let x = 0, w = 0;
    for (const p of [...fix.pre.split(' ').filter(Boolean).map(t => ({ t })), { t: fix.was, fix: true }, ...fix.post.split(' ').filter(Boolean).map(t => ({ t }))]) {
      p.w = ctx.measureText(p.t).width; const room = p.fix ? Math.max(p.w, nowW) : p.w;
      if (x && x + room > max) { rows.push([]); x = 0; }
      p.x = x; rows[rows.length - 1].push(p); w = Math.max(w, x + room); x += room + gap;
    }
    const lh = px * 1.16; let y = 0;
    for (const r of rows) { if (r.some(p => p.fix)) y += px * 1.16; r.y = y + lh / 2; y += lh; }
    const r = { rows, w, h: y, font, pen, px };
    wrapped.set(key, r); return r;
  }
  function wrap(text, font, max) {
    const key = font + max + text;
    if (wrapped.has(key)) return wrapped.get(key);
    ctx.font = font;
    const out = []; let line = '';
    for (const w of text.split(/\s+/)) {
      if (line && ctx.measureText(line + ' ' + w).width > max) { out.push(line); line = w; } else line = line ? line + ' ' + w : w;
    }
    out.push(line);
    if (out.length > 3) { out.length = 3; out[2] = out[2].replace(/\W*$/, '') + '…'; }
    const r = { out, w: Math.max(...out.map(l => ctx.measureText(l).width)) };
    wrapped.set(key, r); return r;
  }
  const hits = (a, b) => a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.h && b.y < a.y + a.h;

  function draw(now) {
    raf = 0; let busy = false;
    if (layout && (layout.heat > .02 || nodes.some(d => d.held))) { if (!layout.run(nodes.length > 400 ? 14 : 5) && nodes.some(d => d.held)) layout.heat = .1; busy = true; if (layout.first) { frame(nodes.filter(seen)); if (layout.heat <= .02) layout.first = false; } }
    if (goal) {
      for (const k of ['k', 'x', 'y']) view[k] += (goal[k] - view[k]) * .14;
      if (Math.abs(goal.k - view.k) < .002 * goal.k && Math.hypot(goal.x - view.x, goal.y - view.y) * view.k < .4) { view = goal; goal = null; } else busy = true;
    }
    const dpr = Math.min(2, devicePixelRatio || 1);
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0); ctx.clearRect(0, 0, W, H);

    const hop = wave ? (now - wave) / 520 : 1e9, answer = new Map(found.map((f, i) => [f.node, { ...f, i }]));
    if (asked && hop < 5) busy = true;
    const near = chosen || (!asked && hover);
    const focus = d => near ? d === near || near.near.has(d) : asked ? answer.has(d) && answer.get(d).hop <= hop && (all || answer.get(d).i < 6) : true;
    for (const d of nodes) {
      const show = seen(d) ? 1 : 0, lit = focus(d) ? 1 : 0, ease = still ? 1 : .16;
      if (Math.abs(show - d.show) > .01 || Math.abs(lit - d.lit) > .01) busy = true;
      d.show += (show - d.show) * ease; d.lit += (lit - d.lit) * ease;
    }
    const crowd = Math.min(1, 30 / Math.sqrt(lines.length || 1));

    // Lines
    for (const e of lines) {
      const show = Math.min(e.a.show, e.b.show); if (show < .02) continue;
      const x0 = sx(e.a), y0 = sy(e.a), x1 = sx(e.b), y1 = sy(e.b);
      if (Math.max(x0, x1) < 0 || Math.min(x0, x1) > W || Math.max(y0, y1) < 0 || Math.min(y0, y1) > H) continue;
      const both = Math.min(e.a.lit, e.b.lit);
      ctx.globalAlpha = show * (near || asked ? .18 + .4 * both : (.85 * crowd + .1) * (e.weight > .6 ? 1 : .72)); ctx.lineWidth = 1;
      ctx.strokeStyle = e.replaces ? PEN : LINE;
      if (e.replaces) ctx.globalAlpha = show * (near || asked ? .25 + .75 * both : .85);
      if (near && (e.a === near || e.b === near) && !e.replaces) { ctx.strokeStyle = DIM; ctx.globalAlpha = show; }
      ctx.beginPath(); ctx.moveTo(x0, y0); ctx.lineTo(x1, y1); ctx.stroke();
    }
    // The way the question reached each fact, drawn outward one step at a time
    if (asked && !near) for (const [d, f] of answer) {
      if (!f.via || !all && f.i >= 6) continue;
      const p = Math.max(0, Math.min(1, hop - f.hop + 1)); if (!p) continue;
      const x0 = sx(f.via), y0 = sy(f.via);
      ctx.globalAlpha = d.show; ctx.strokeStyle = INK; ctx.lineWidth = 1.8;
      ctx.beginPath(); ctx.moveTo(x0, y0); ctx.lineTo(x0 + (sx(d) - x0) * p, y0 + (sy(d) - y0) * p); ctx.stroke();
    }

    // Dots
    const size = d => (d.kind === 'ENTITY' ? 5.5 : 3.2) * Math.max(.55, Math.min(1.25, view.k)) + (d === near ? 2 : 0);
    const order = [], taken = [];
    for (const d of rank) {
      if (d.show < .02) continue;
      const x = sx(d), y = sy(d); if (x < -20 || x > W + 20 || y < -20 || y > H + 20) continue;
      const r = size(d); ctx.globalAlpha = d.show * (.3 + .7 * d.lit) * (quiet(d) ? .45 : 1);
      ctx.beginPath(); ctx.arc(x, y, r, 0, 7);
      if (old(d)) { ctx.fillStyle = BG; ctx.fill(); ctx.strokeStyle = PEN; ctx.lineWidth = 1.4; ctx.stroke(); }
      else { ctx.fillStyle = d.kind === 'ENTITY' || d.lit > .5 && (near || asked) ? INK : DIM; ctx.fill(); }
      if (d.lit > .3) taken.push({ x: x - r - 2, y: y - r - 2, w: 2 * r + 4, h: 2 * r + 4, d });
      order.push(d);
    }

    // Words, most important first. One that would cover another is left out until you zoom in.
    order.sort((a, b) => (b === hover) - (a === hover) || (b === near) - (a === near) || (answer.get(a)?.i ?? 99) - (answer.get(b)?.i ?? 99) || (b.kind === 'ENTITY') - (a.kind === 'ENTITY'));
    boxes = []; let tried = 0; const phone = W < 600;
    ctx.textBaseline = 'middle'; ctx.lineJoin = 'round';
    for (const d of order) {
      if (d.lit < .3 && d !== hover || (tried++ > 500)) continue;
      const big = d.kind === 'ENTITY' || d === near, px = phone ? (big ? 15 : 13) : big ? 17 : 14, font = `${d.kind === 'ENTITY' ? '600 ' : ''}${px}px ${FONT}`;
      const marked = d.fix && !old(d);
      // The struck-out value is already shown on the fact that replaced it.
      if (old(d) && d !== hover && d !== near && d.edges.some(e => e.replaces && e.b === d && e.a.fix && seen(e.a) && live(e.a))) continue;
      const max = phone ? 118 : big ? 210 : 172, t = marked ? wrapFix(d.fix, px, max + 10) : wrap(d.text, font, max), lh = px * 1.16, h = marked ? t.h : t.out.length * lh, x = sx(d), y = sy(d), r = size(d) + 6;
      const spots = [[x + r, y - h / 2, 'left'], [x - r - t.w, y - h / 2, 'right'], [x - t.w / 2, y + r - 1, 'center'], [x - t.w / 2, y - r - h + 1, 'center']];
      const fit = spots.map(([bx, by, align]) => ({ x: bx, y: by, w: t.w, h, align, d }))
        .find(b => b.x > 2 && b.x + b.w < W - 2 && b.y > 2 && b.y + b.h < H - 2 && !boxes.some(o => hits(b, o)) && !taken.some(o => o.d !== d && (d.kind !== 'ENTITY' || o.d.kind === 'ENTITY') && hits(b, o)));
      if (!fit) continue;
      boxes.push(fit);
      ctx.font = font; ctx.textAlign = marked ? 'left' : fit.align; ctx.globalAlpha = d.show * Math.max(d.lit, d === hover ? 1 : 0) * (quiet(d) ? .55 : 1);
      if (marked) {
        const put = (text, x, y, color) => { ctx.strokeStyle = BG; ctx.lineWidth = 6; ctx.strokeText(text, x, y); ctx.fillStyle = color; ctx.fillText(text, x, y); };
        for (const row of t.rows) for (const p of row) {
          const px0 = fit.x + p.x, y0 = fit.y + row.y;
          ctx.font = t.font; put(p.t, px0, y0, p.fix ? DIM : big || near || asked ? INK : SOFT);
          if (!p.fix) continue;
          ctx.font = t.pen; { const ny = y0 - t.px * 1.16; ctx.fillStyle = MARK; ctx.fillRect(px0 - 3, ny - t.px * .62, ctx.measureText(d.fix.now).width + 6, t.px * 1.2); ctx.fillStyle = INK; ctx.fillText(d.fix.now, px0, ny); }
          ctx.strokeStyle = DIM; ctx.lineWidth = 1.2; ctx.beginPath(); ctx.moveTo(px0 - 1, y0); ctx.lineTo(px0 + p.w + 1, y0); ctx.stroke();
        }
        continue;
      }
      const tx = fit.align === 'left' ? fit.x : fit.align === 'right' ? fit.x + fit.w : fit.x + fit.w / 2;
      t.out.forEach((line, i) => {
        const ty = fit.y + (i + .5) * lh;
        ctx.strokeStyle = BG; ctx.lineWidth = 6; ctx.strokeText(line, tx, ty);
        ctx.fillStyle = old(d) ? DIM : big || near || asked ? INK : SOFT; ctx.fillText(line, tx, ty);
        if (old(d)) {
          const lw = ctx.measureText(line).width, lx = fit.align === 'left' ? tx : fit.align === 'right' ? tx - lw : tx - lw / 2;
          ctx.strokeStyle = DIM; ctx.lineWidth = 1.2; ctx.beginPath(); ctx.moveTo(lx - 1, ty); ctx.lineTo(lx + lw + 1, ty); ctx.stroke();
        }
      });
    }
    ctx.globalAlpha = 1; if (busy) wake();
  }

  // ---- mouse and touch
  const spot = e => { const r = canvas.getBoundingClientRect(); return [e.clientX - r.left, e.clientY - r.top]; };
  const under = (x, y) => {
    const b = boxes.find(b => x >= b.x - 3 && x <= b.x + b.w + 3 && y >= b.y - 3 && y <= b.y + b.h + 3);
    let best = null, d0 = 18;
    for (const d of nodes) if (d.show > .5) { const q = Math.hypot(sx(d) - x, sy(d) - y); if (q < d0) { d0 = q; best = d; } }
    return d0 < 8 ? best : b ? b.d : best;
  };
  const down = new Map(); let grab = null, moved = 0, pinch = 0;
  canvas.addEventListener('pointerdown', e => {
    if (e.button) return;
    const p = spot(e); down.set(e.pointerId, p); moved = 0;
    grab = down.size === 1 && e.pointerType === 'mouse' ? under(...p) : null; pinch = 0;
    canvas.setPointerCapture(e.pointerId);
  });
  canvas.addEventListener('pointermove', e => {
    const p = spot(e), was = down.get(e.pointerId);
    if (!was) { const h = e.pointerType === 'mouse' ? under(...p) : null; if (h !== hover) { hover = h; canvas.classList.toggle('over', !!h); wake(); } return; }
    down.set(e.pointerId, p); moved += Math.hypot(p[0] - was[0], p[1] - was[1]);
    if (moved < 5) return;
    goal = null; if (layout) layout.first = false;
    if (down.size === 2) {
      const [a, b] = [...down.values()], gap = Math.hypot(a[0] - b[0], a[1] - b[1]);
      if (pinch) view.k = Math.max(.03, Math.min(4, view.k * gap / pinch));
      pinch = gap;
    } else if (grab) {
      grab.held = true; grab.x = (p[0] - W / 2) / view.k + view.x; grab.y = (p[1] - H / 2) / view.k + view.y;
      layout.heat = Math.max(layout.heat, .12);
    } else { view.x -= (p[0] - was[0]) / view.k; view.y -= (p[1] - was[1]) / view.k; }
    wake();
  });
  const up = e => {
    if (!down.delete(e.pointerId)) return;
    if (grab) grab.held = false; grab = null; pinch = 0;
    if (e.type === 'pointerup' && moved < 5 && !down.size) { const d = under(...spot(e)); if (d) pick(d); else if (chosen) { chosen = null; tell(); wake(); } }
  };
  canvas.addEventListener('pointerup', up); canvas.addEventListener('pointercancel', up);
  canvas.addEventListener('pointerleave', () => { if (hover && !down.size) { hover = null; wake(); } });
  canvas.addEventListener('wheel', e => {
    if (!full && !e.ctrlKey && !e.metaKey) return; // on a page, the wheel scrolls the page
    e.preventDefault(); goal = null; if (layout) layout.first = false;
    const [x, y] = spot(e), wx = (x - W / 2) / view.k + view.x, wy = (y - H / 2) / view.k + view.y;
    view.k = Math.max(.03, Math.min(4, view.k * Math.exp(-e.deltaY * (e.ctrlKey ? .01 : .0015))));
    view.x = wx - (x - W / 2) / view.k; view.y = wy - (y - H / 2) / view.k; wake();
  }, { passive: false });

  // ---- start
  const resize = () => {
    const w = map.clientWidth, h = map.clientHeight; if (!w || w === W && h === H) return;
    const dpr = Math.min(2, devicePixelRatio || 1), first = !W;
    W = w; H = h; canvas.width = W * dpr; canvas.height = H * dpr;
    if (first) { layout = new Layout(nodes, lines, W / H); layout.first = layout.run(250); }
    frame(asked && found.length ? found.slice(0, 6).map(f => f.node) : chosen ? [chosen, ...chosen.near].filter(born) : nodes);
    if (first && goal) { view = goal; goal = null; }
    wake();
  };
  new ResizeObserver(resize).observe(map); resize();
  document.fonts?.ready.then(() => { wrapped.clear(); wake(); });
  if (days) when(days); else tell();
  if (intro && days > 6 && !still && 'IntersectionObserver' in window) {
    const eye = new IntersectionObserver(([v]) => {
      if (!v.isIntersecting) return;
      eye.disconnect();
      if (!asked && !chosen && +range.value === days) replay();
    }, { threshold: .45 });
    eye.observe(map);
  }
  return { go, when, pick, days };
}

// In Node, for the tests: the ids a question finds, best first.
if (typeof module === 'object') module.exports = Object.assign((data, question, now) => ask(question, load(data).nodes, d => d.zone === 'active', now).map(f => f.node.id), { correction });
else window.recordamurGraph = recordamurGraph;
})();
