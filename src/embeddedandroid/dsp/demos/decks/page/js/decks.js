// The mixer: everything between the head and the foot of the page.
//   make(box, tools)  tools: send(message), say(large, small), post(url, file, progress)
//   message(m)        JSON from the board      frame(bytes)  25 a second      stop()
import { SAY, STEPS } from './words.js';
import { near } from './near.js';
import { colours, learnColours, sketch, meter, lamps } from './draw.js';
import { behind, feed } from './sound.js';

const RATE = 48000, SIDES = ['a', 'b'], HEAD = 32, DECK = 48;
const all = (s, at = document) => [...at.querySelectorAll(s)];
const el = (tag, cls = '', html = '') => { const e = document.createElement(tag); if (cls) e.className = cls; e.innerHTML = html; return e; };
const text = (tag, cls, words) => { const e = el(tag, cls); e.textContent = words; return e; };
const clamp = (v, a = 0, b = 1) => Math.min(b, Math.max(a, v));
const time = s => `${Math.floor(Math.max(0, s) / 60)}:${String(Math.floor(Math.max(0, s) % 60)).padStart(2, '0')}`;
const other = side => side === 'a' ? 'b' : 'a';
const bpm = v => (Math.round(v * 10) / 10).toFixed(1);

let box, tools, names = [], state = null, tracks = new Map(), waves = new Map(), paint, alive = false, more = 0;
// The browser of the board itself says that it runs on a PC, but its GPU tells. Half as many pictures leave the processor to others.
const SLOW = (() => { try { const g = document.createElement('canvas').getContext('webgl'); return /\bFD\d/.test(g.getParameter(g.getExtension('WEBGL_debug_renderer_info').UNMASKED_RENDERER_WEBGL)); } catch { return false; } })();
let decks, held, mine, quiet, job, show, bars, was;

function reset() {
  decks = { a: { track: null }, b: { track: null } }; // what is loaded
  held = new Map(); // controls that a finger moves now, or moved a moment ago: {value, until}
  mine = { a: { effect: null, much: .4 }, b: { effect: null, much: .4 } };
  quiet = 0; job = false; show = []; bars = new Map(); was = 0; state = null;
}

const REST = { gain: .5, high: .5, mid: .5, low: .5, filter: .5, fader: 1, speed: 1 }; // until the board says how it is
const value = name => { const h = held.get(name); return h && performance.now() < h.until ? h.value : state?.control[name] ?? REST[name.split('.')[1]] ?? 0; };
const pending = {};
let asked = false, mixed = false; // somebody has seen a whole mix
function set(values, keep = 350) {
  for (const [k, v] of Object.entries(values)) { held.set(k, { value: v, until: performance.now() + keep }); pending[k] = v; }
  if (asked) return;
  asked = true;
  requestAnimationFrame(() => { asked = false; tools.send({ do: 'decks_set', values: { ...pending } }); for (const k in pending) delete pending[k]; });
}
const act = (what, deck, value = 0) => tools.send({ do: 'decks_' + what, deck, value });

const say = (large, small = '', keep = 0) => { tools.say(large, small); quiet = performance.now() + keep; };
function hint(name, side = '') { const [large, small] = SAY[name]; say(large.replace('%', side.toUpperCase()), small.replace('%', side.toUpperCase()), 4500); }

// One finger moves one thing. The page must not scroll under it: touch-action is none on all of these.
function drag(e, axis, name, side, rest, get = () => value(name), put = v => set({ [name]: v })) {
  let from, start, last = 0;
  const word = name.split('.').pop();
  Object.assign(e, { tabIndex: 0 }); e.setAttribute('role', 'slider'); e.setAttribute('aria-label', (side ? side.toUpperCase() + ' ' : '') + word);
  e.setAttribute('aria-valuemin', 0); e.setAttribute('aria-valuemax', 100);
  e.addEventListener('pointerdown', p => {
    if (p.button) return;
    e.setPointerCapture(p.pointerId); from = axis === 'x' ? p.clientX : p.clientY; start = get(); hint(word, side); e.classList.add('held');
    if (performance.now() - last < 300 && rest !== undefined) { put(rest); start = rest; }
    last = performance.now();
  });
  e.addEventListener('pointermove', p => {
    if (!e.hasPointerCapture(p.pointerId)) return;
    const by = axis === 'x' ? (p.clientX - from) / e.clientWidth : (from - p.clientY) / (axis === 'knob' ? 170 : e.clientHeight - 26);
    if (Math.abs(axis === 'x' ? p.clientX - from : p.clientY - from) < 2 && start === get()) return;
    let v = clamp(start + by);
    if (rest === .5 && Math.abs(v - .5) < .02) v = .5;
    put(v);
  });
  for (const end of ['pointerup', 'pointercancel']) e.addEventListener(end, () => e.classList.remove('held'));
  e.addEventListener('keydown', k => {
    const by = { ArrowUp: .02, ArrowRight: .02, ArrowDown: -.02, ArrowLeft: -.02, PageUp: .1, PageDown: -.1 }[k.key];
    if (by === undefined || k.ctrlKey || k.metaKey) return;
    put(clamp(get() + by)); hint(word, side); k.preventDefault(); k.stopPropagation();
  });
  show.push(() => { const now = Math.round(get() * 100); if (now !== e.now) { e.now = now; e.setAttribute('aria-valuenow', now); } });
}

const point = v => { const a = (v * 270 - 225) * Math.PI / 180; return [24 + 20 * Math.cos(a), 24 + 20 * Math.sin(a)]; };
const arc = (a, b) => { const [x, y] = point(Math.min(a, b)), [u, v] = point(Math.max(a, b)); return `M${x} ${y}A20 20 0 ${Math.abs(a - b) > .667 ? 1 : 0} 1 ${u} ${v}`; };

const before = {}; // the value of a tone before it was cut
function knob(side, word, label) {
  const name = `${side}.${word}`, e = el('div', 'knob', `<svg viewBox="0 0 48 48" aria-hidden="true"><path class="lap" d="${arc(0, 1)}"/><path class="on"/><path class="hand"/></svg>`);
  const cuts = ['low', 'mid', 'high'].includes(word), tag = text(cuts ? 'button' : 'span', 'tag', label);
  const dial = el('div', 'dial'); dial.append(e.firstChild); e.append(dial, tag);
  drag(dial, 'knob', name, side, .5);
  if (cuts) tag.addEventListener('click', () => {
    if (value(name) > .001) { before[name] = value(name); set({ [name]: 0 }); } else set({ [name]: before[name] || .5 });
    hint('cut', side);
  });
  const [, on, hand] = dial.firstChild.children;
  show.push(() => {
    const v = value(name); if (v === e.was) return; e.was = v;
    const [x, y] = point(v);
    on.setAttribute('d', arc(.5, v)); hand.setAttribute('d', `M${24 + (x - 24) * .45} ${24 + (y - 24) * .45}L${x} ${y}`);
    e.classList.toggle('off', cuts && v < .001);
  });
  return e;
}

function pad(label, word, side, press, on, cls = '', name = label) {
  const b = el('button', 'pad ' + cls); b.append(...(label ? [text('span', '', label)] : [])); if (name) b.setAttribute('aria-label', side ? `${side.toUpperCase()} ${name}` : name);
  b.addEventListener('click', () => { hint(typeof word === 'function' ? word() : word, side); press(); });
  if (on) show.push(() => { const v = !!on(); if (v !== b.on) { b.on = v; b.setAttribute('aria-pressed', v); } });
  return b;
}
const row = (label, cls, ...kids) => { const r = el('div', 'row ' + cls); if (label) r.append(text('span', 'tag', label)); r.append(...kids); return r; };
function slide(name, side, rest, get, put) {
  const s = el('div', 'slide' + (rest === .5 ? ' mid' : ''), '<i></i>');
  drag(s, 'x', name, side, rest, get, put);
  show.push(() => { const v = clamp(get()); if (v !== s.was) { s.was = v; s.style.setProperty('--at', v); } });
  return s;
}

const EFFECTS = { echo: 'Echo', room: 'Room', gate: 'Gate' };
function effect(side, name) { // one at a time, and the strength goes with it
  const now = value(`${side}.${name}`) > 0;
  set(Object.fromEntries(Object.keys(EFFECTS).map(n => [`${side}.${n}`, n === name && !now ? mine[side].much : 0])));
}

function cue(side, i) {
  const c = decks[side].track?.cues[i];
  if (c === null || c === undefined) tools.send({ do: 'decks_cue', deck: side, number: i, place: 'here' }); else act('jump', side, c);
}

function deck(side) {
  const e = el('div', 'deck'), d = () => state?.deck[side]; e.dataset.deck = side;
  const play = el('button', 'play', '<svg viewBox="0 0 24 24" aria-hidden="true"><path class="start" d="M6 3l16 9-16 9z"/><path class="pause" d="M5 4h5v16H5zM14 4h5v16h-5z"/></svg>');
  play.addEventListener('click', () => { hint('play', side); toggle(side); });
  show.push(() => { const v = !!d()?.plays; if (v !== play.on) { play.on = v; play.setAttribute('aria-pressed', v); play.setAttribute('aria-label', (v ? 'Stop ' : 'Play ') + side.toUpperCase()); } });
  const nudges = [pad('◂', 'nudge', side, () => act('push', side, -.02), null, 'nudge', 'nudge back'), pad('▸', 'nudge', side, () => act('push', side, .02), null, 'nudge', 'nudge on')];
  const go = row('', 'go', ...[play, pad('Cue', 'cue', side, () => back(side)), pad('Sync', 'sync', side, () => set({ [`${side}.sync`]: value(`${side}.sync`) ? 0 : 1 }), () => value(`${side}.sync`))]);
  if (side === 'a') go.append(...nudges); else go.prepend(...nudges), go.append(go.children[3], go.children[2]);
  const cues = [0, 1, 2, 3].map(i => {
    let timer = 0, gone = false;
    const b = pad('', () => gone ? 'cleared' : 'jump', side, () => { if (!gone) cue(side, i); gone = false; }, null, 'cue', 'mark ' + (i + 1));
    const clear = () => { gone = true; tools.send({ do: 'decks_cue', deck: side, number: i, place: 'clear' }); say(...SAY.cleared, 3000); };
    b.addEventListener('pointerdown', p => { gone = false; if (p.shiftKey) clear(); else timer = setTimeout(clear, 800); });
    for (const end of ['pointerup', 'pointercancel', 'pointerleave']) b.addEventListener(end, () => clearTimeout(timer));
    b.addEventListener('contextmenu', p => p.preventDefault());
    show.push(() => {
      const c = decks[side].track?.cues[i] ?? null; if (c === b.was) return; b.was = c;
      b.replaceChildren(...(c === null ? ['set'] : [String(i + 1), text('small', '', time(c / RATE))])); b.classList.toggle('empty', c === null); b.classList.toggle('set', c !== null);
    });
    return b;
  });
  const loops = [.5, 1, 2, 4, 8, 16].map(n => pad(n === .5 ? '½' : String(n), 'loop', side, () => loop(side, n), () => Math.abs((d()?.loops ?? 0) - n) < .02, '', `loop ${n} beats`));
  const effects = Object.entries(EFFECTS).map(([n, label]) => pad(label, n, side, () => effect(side, n), () => value(`${side}.${n}`) > 0));
  const active = () => Object.keys(EFFECTS).find(n => value(`${side}.${n}`) > 0);
  const much = slide('strength', side, undefined, () => active() ? value(`${side}.${active()}`) : mine[side].much, v => { v = Math.max(v, .02); mine[side].much = v; if (active()) set({ [`${side}.${active()}`]: v }); });
  const muchis = text('span', 'value', ''), speedis = text('span', 'value', '');
  show.push(() => { const v = Math.round((active() ? value(`${side}.${active()}`) : mine[side].much) * 100) + ' %'; if (v !== muchis.textContent) muchis.textContent = v; });
  const SPAN = .16, speed = slide('tempo', side, .5, () => (value(`${side}.speed`) - 1) / SPAN + .5, v => { set({ [`${side}.speed`]: 1 + (v - .5) * SPAN, ...(d()?.leads || !state?.deck[other(side)].plays ? {} : { [`${side}.sync`]: 0 }) }); });
  show.push(() => { const p = (value(`${side}.speed`) - 1) * 100, v = (p > -.05 ? '+' : '−') + Math.abs(p).toFixed(1) + ' %'; if (v !== speedis.textContent) speedis.textContent = v; });
  e.append(go, row('Jump', '', ...cues), row('Loop', 'loops', ...loops), row('Effect', '', ...effects), row('Strength', '', much, muchis), row('Tempo', 'tempo', speed, speedis,
    pad('Key lock', 'lock', side, () => set({ [`${side}.lock`]: value(`${side}.lock`) ? 0 : 1 }), () => value(`${side}.lock`), 'lock')));
  return e;
}
const toggle = side => act(state?.deck[side].plays ? 'stop' : 'play', side);
const loop = (side, n) => act('loop', side, Math.abs((state?.deck[side].loops ?? 0) - n) < .02 ? 0 : n);
function back(side) { act('stop', side); const c = decks[side].track?.cues.find(c => c !== null) ?? 0; act('jump', side, c); }

function strip(side) {
  const e = el('div', 'strip'), knobs = el('div', 'knobs'), fader = el('div', 'fader', '<div class="way"></div><canvas></canvas><i></i><span class="tag">Volume</span>'); e.dataset.deck = side;
  knobs.append(knob(side, 'gain', 'Gain'), knob(side, 'high', 'High'), knob(side, 'mid', 'Mid'), knob(side, 'low', 'Low'), knob(side, 'filter', 'Filter'));
  drag(fader, 'y', `${side}.fader`, side);
  const canvas = fader.children[1];
  show.push(() => { const v = value(`${side}.fader`); if (v !== fader.was) { fader.was = v; fader.style.setProperty('--at', v); } const d = state?.deck[side]; if (canvas.clientWidth) meter(canvas, d?.level ?? 0, d?.peak ?? 0); });
  e.append(knobs, fader);
  return e;
}

function title(side) {
  const e = el('div', 'title', `<b>${side.toUpperCase()}</b><span class="song"></span><span class="by"></span><span class="num bpm"></span><span class="num key"></span><span class="num left"></span>`); e.dataset.deck = side;
  const [, song, by, tempo, key, left] = e.children, put = (n, v) => { if (n.textContent !== v) n.textContent = v; };
  const unit = text('i', 'unit', 'BPM'), rest = text('i', '', 'left'), num = document.createTextNode(''), sec = document.createTextNode('');
  tempo.append(num, unit); left.append(sec, rest);
  show.push(() => {
    const t = decks[side].track, d = state?.deck[side];
    put(song, t?.name ?? 'Choose a track below'); put(by, t?.by ?? ''); put(key, t?.key ?? '');
    const b = t?.bpm ? bpm(t.bpm * (d?.speed || 1)) : '', s = t ? time((t.samples - (d?.at ?? 0)) / RATE / (d?.speed || 1)) : '';
    if (num.data !== b) num.data = b; if (sec.data !== s) sec.data = s;
    unit.hidden = !b; rest.hidden = !s;
  });
  return e;
}

function whole(side) {
  const e = el('div', 'whole', '<canvas></canvas><u></u><i></i>'); e.dataset.deck = side; e.setAttribute('aria-hidden', 'true');
  const [canvas, ready, line] = e.children;
  let wide = 0;
  new ResizeObserver(() => { wide = e.clientWidth; }).observe(e);
  const at = p => { const t = decks[side].track; if (!t) return; const q = clamp((p.clientX - e.getBoundingClientRect().left) / e.clientWidth) * t.samples; act('jump', side, t.beat ? Math.max(0, t.first + Math.round((q - t.first) / t.beat / 4) * 4 * t.beat) : q); hint('whole', side); };
  e.addEventListener('click', at);
  show.push(() => {
    const t = decks[side].track, wave = t && waves.get(t.id), d = state?.deck[side];
    if (wave !== e.wave || wide !== e.wide) { e.wave = wave; e.wide = wide; sketch(canvas, wave ?? new Uint8Array(3)); }
    e.classList.toggle('none', !t);
    if (!t || !d) return;
    const x = Math.round(d.at / t.samples * wide), from = Math.round(d.held[0] / t.samples * wide), long = Math.round((d.held[1] - d.held[0]) / t.samples * wide);
    // While it plays all of them move 10 pixels a second, and each step costs as much as a picture of the waveform
    const moves = (now, was) => now !== was && (!d.plays || t.id !== e.track || !(Math.abs(now - was) < 3));
    if (moves(x, e.x)) { e.x = x; line.style.transform = `translateX(${x}px)`; }
    if (moves(from, e.from) || moves(long, e.long)) { e.from = from; e.long = long; ready.style.transform = `translateX(${from}px) scaleX(${Math.max(0, long) / wide})`; }
    const key = t.cues.join(); if (key !== e.key || t.id !== e.track) { e.key = key; e.track = t.id; all('b', e).forEach(b => b.remove()); for (const c of t.cues) if (c !== null) { const b = el('b'); b.style.left = c / t.samples * 100 + '%'; e.append(b); } }
  });
  return e;
}

// ---- the waveforms at the play line ----

const smooth = { a: null, b: null };
function place(side, now) { // 50 numbers a second make a line that moves evenly
  const d = state?.deck[side], t = decks[side].track;
  if (!d || !t) return null;
  const aim = d.at / RATE + (d.plays ? ((now - state.when) / 1000 - behind()) * d.speed : 0);
  let s = smooth[side];
  if (!s || s.track !== t.id || Math.abs(s.at - aim) > .08 || !d.plays) s = smooth[side] = { track: t.id, at: aim, when: now };
  else { s.at += (now - s.when) / 1000 * d.speed; s.at += (aim - s.at) * .06; s.when = now; }
  return s.at;
}

function flags(canvas, scale, places) {
  const mid = canvas.clientWidth / 2;
  SIDES.forEach((side, k) => (decks[side].track?.cues ?? [null, null, null, null]).forEach((c, i) => {
    const f = canvas.flags[k][i], x = c === null || places[k] === null ? -99 : mid + (c / RATE - places[k]) * scale[k], out = x < -20 || x > 2 * mid + 20;
    if (out !== f.out) { f.out = out; f.style.visibility = out ? 'hidden' : ''; }
    if (!out) f.style.transform = `translateX(${x}px)`;
  }));
}

function grab(e, canvas) { // pull the waveform: a jump, or by a little while it plays
  let from, side, start;
  e.addEventListener('pointerdown', p => { const b = canvas.getBoundingClientRect(); side = p.clientY - b.top < b.height / 2 ? 'a' : 'b'; if (!decks[side].track) return; from = p.clientX; start = state?.deck[side].at ?? 0; e.setPointerCapture(p.pointerId); hint('wave', side); });
  e.addEventListener('pointerup', p => {
    if (!e.hasPointerCapture(p.pointerId) || Math.abs(p.clientX - from) < 6) return;
    const by = (from - p.clientX) / 118 * RATE, t = decks[side].track;
    if (state?.deck[side].plays) act('push', side, clamp(by / (t.beat || 24000), -.5, .5)); else act('jump', side, Math.max(0, start + by));
  });
}

// ---- the library ----

const loading = new Map(); // files on their way: name: part
function room() { const n = el('span'); n.id = 'room'; return n; }
function card(t) {
  let e = bars.get(t.id);
  if (!e) {
    e = el('div', 'track', '<button class="pick"><b></b><canvas></canvas><span></span></button><div class="to"></div>'); e.dataset.id = t.id; e.draggable = true;
    for (const side of SIDES) { const b = text('button', '', side.toUpperCase()); b.setAttribute('aria-label', 'To deck ' + side.toUpperCase()); b.onclick = () => load(side, t.id); e.lastChild.append(b); }
    const gone = text('button', 'gone', 'Remove'); gone.onclick = () => { if (gone.sure) tools.send({ do: 'decks_remove', track: t.id }); else { gone.sure = true; gone.textContent = 'Sure?'; setTimeout(() => { gone.sure = false; gone.textContent = 'Remove'; }, 3000); } };
    e.lastChild.append(gone);
    e.firstChild.onclick = () => { const free = SIDES.find(s => !state?.deck[s].plays); if (free) load(free, t.id); else say(...SAY.both, 4000); };
    e.addEventListener('dragstart', p => { p.dataTransfer.setData('text/x-track', t.id); hint('drop'); });
    bars.set(t.id, e); box.querySelector('#music').append(e);
  }
  const [name, canvas, facts] = e.firstChild.children; name.textContent = t.name;
  facts.textContent = t.wrong || (t.bpm === undefined || t.bpm === null ? 'finding the beat' : `${t.bpm ? bpm(t.bpm) : 'no beat'}  ${t.key || ''}  ${time(t.seconds)}`);
  e.classList.toggle('wrong', !!t.wrong); e.classList.toggle('busy', !t.wrong && !t.samples);
  if (t.samples && !waves.has(t.id)) fetchWave(t.id); else if (waves.get(t.id) && e.drawn !== canvas.clientWidth) { e.drawn = canvas.clientWidth; sketch(canvas, waves.get(t.id)); }
  marks();
}
async function fetchWave(id) {
  if (waves.has(id)) return;
  waves.set(id, null);
  try { const r = await fetch(`/decks/wave/${id}`); if (!r.ok) throw 0; waves.set(id, new Uint8Array(await r.arrayBuffer())); } catch { waves.delete(id); return; }
  if (tracks.has(id)) card(tracks.get(id));
}
function marks() { for (const [id, e] of bars) { const on = SIDES.filter(s => decks[s].track?.id === id); e.dataset.on = on.join(' ').toUpperCase(); e.classList.toggle('on', !!on.length); } }
function load(side, id) {
  const t = tracks.get(id);
  if (!t?.samples) return say(...(t?.wrong ? [t.wrong] : SAY.wait), 4000);
  tools.send({ do: 'decks_load', deck: side, track: id }); hint('load', side);
}
async function add(files) {
  for (const file of files) {
    loading.set(file.name, 0); note();
    try { const got = await tools.post(`/decks/upload?name=${encodeURIComponent(file.name)}`, file, part => { loading.set(file.name, part); note(); }); more = got.more; }
    catch (e) { say(e.message, '', 8000); }
    loading.delete(file.name); note();
  }
}
function note() {
  const e = box.querySelector('#room'); if (!e) return;
  const [now] = loading;
  e.textContent = now ? `${now[0]}: ${Math.round(now[1] * 100)} %` : `MP3, WAV, FLAC, OGG, M4A. Your files stay on this board. Room for ${more} more.`;
}

// ---- the big button ----

const left = side => (decks[side].track.samples - state.deck[side].at) / RATE / (state.deck[side].speed || 1);

const late = { a: 0, b: 0 }; // since when a deck that plays has its music
function big() {
  if (!state) return;
  const plays = SIDES.filter(s => state.deck[s].plays), side = plays.length ? other(plays.find(s => state.deck[s].leads) ?? plays[0]) : value('cross') < .5 ? 'a' : 'b';
  const now = performance.now(), waits = SIDES.map(s => { const d = state.deck[s]; if (!d.plays || !d.waits) late[s] = now; return now - late[s] > 400; });
  const rests = SIDES.some(s => state.deck[s].rests);
  const words = rests ? 'Play' : state.mix ? 'Mixing' : plays.length ? `Mix into ${side.toUpperCase()}` : 'Play', b = box.querySelector('#mix');
  if (b.firstChild.textContent !== words) b.firstChild.textContent = words;
  if (rests) { b.classList.remove('on'); b.style.setProperty('--done', 0); job = false; if (performance.now() > quiet) tools.say(...SAY.rests); return; }
  b.classList.toggle('on', !!state.mix); b.style.setProperty('--done', state.mix);
  if (state.mix) {
    const into = value('cross') === undefined ? 'B' : plays.length > 1 ? other(SIDES.find(s => state.deck[s].leads) ?? 'a').toUpperCase() : 'B', step = STEPS.find(s => state.mix < s[0]);
    job = true; tools.say(step[1].replace('%', into).replace('&', into === 'A' ? 'B' : 'A'), step[2]);
  } else if (waits.some(Boolean)) { const s = waits[0] ? 'a' : 'b', trouble = decks[s].track?.wrong; say(...(trouble ? [trouble, SAY.again] : [SAY.coming[0].replace('%', s.toUpperCase()), SAY.coming[1]])); }
  else if (job) { job = false; mixed = true; say(...(plays.length > 1 ? SAY.yours : SAY.done), 7000); }
  else if (performance.now() > quiet && plays.length === 1 && decks[plays[0]].track && decks[other(plays[0])].track && !state.deck[plays[0]].loops && left(plays[0]) < 30) tools.say(SAY.ending[0].replace('%', plays[0].toUpperCase()), SAY.ending[1]);
  else if (performance.now() > quiet) tools.say(...(!decks.a.track || !decks.b.track ? SAY.empty : plays.length > 1 ? SAY.two : plays.length ? mixed ? SAY.more : SAY.next : SAY.ready));
}

// ---- in and out ----

export const DECKS = {
  title: 'Decks',

  make(where, given) {
    box = where; tools = given; reset(); learnColours();
    box.classList.add('mixer');
    const view = el('section'); view.id = 'waves'; view.setAttribute('aria-label', 'The two tracks');
    const nearby = el('div'); nearby.id = 'near'; const canvas = el('canvas'); nearby.append(canvas, el('i', 'line'));
    canvas.flags = SIDES.map((s, k) => [1, 2, 3, 4].map(i => { const f = text('span', 'flag ' + s, String(i)); nearby.append(f); return f; }));
    view.append(title('a'), whole('a'), nearby, whole('b'), title('b'));
    const desk = el('section'); desk.id = 'desk';
    const centre = el('div'); centre.id = 'centre';
    const lampsHere = el('canvas'); lampsHere.id = 'lamps'; lampsHere.setAttribute('aria-label', 'The LED matrix of your board');
    const mix = el('button', '', '<span></span>'); mix.id = 'mix'; mix.onclick = () => { quiet = 0; tools.send({ do: 'decks_mix' }); };
    const cross = el('div'); cross.id = 'cross'; cross.append(text('b', '', 'A'), slide('cross', '', undefined, () => value('cross'), v => set({ cross: v })), text('b', '', 'B'));
    centre.append(lampsHere, tools.voice, mix, cross);
    const pick = el('div'); pick.id = 'pick';
    for (const side of SIDES) pick.append(pad('Deck ' + side.toUpperCase(), 'deck', side, () => { box.dataset.pick = side; }, () => (box.dataset.pick || 'a') === side, '', ''));
    desk.append(deck('a'), strip('a'), centre, pick, strip('b'), deck('b'));
    const music = el('section'); music.id = 'music'; music.setAttribute('aria-label', 'Your music');
    const adding = el('label', 'track add', '<b>Add your music</b><input type="file" multiple accept="audio/*,.mp3,.wav,.flac,.ogg,.opus,.m4a,.aac">'); adding.append(room());
    adding.children[1].onchange = e => { add([...e.target.files]); e.target.value = ''; };
    music.append(adding);
    box.append(view, desk, music);
    paint = near(canvas); grab(nearby, canvas); alive = true;
    // Drop files anywhere, and tracks on a deck
    box.addEventListener('dragover', this.over = e => { e.preventDefault(); const s = sideOf(e); box.dataset.drop = e.dataTransfer.types.includes('Files') ? 'all' : s; });
    box.addEventListener('dragleave', this.leave = e => { if (!box.contains(e.relatedTarget)) delete box.dataset.drop; });
    box.addEventListener('drop', this.drop = e => { e.preventDefault(); delete box.dataset.drop; const id = e.dataTransfer.getData('text/x-track'); if (id) load(sideOf(e), id); else add([...e.dataTransfer.files]); });
    let drawn = '', painted = 0, lit = '';
    const tick = now => {
      if (!alive) return;
      // Asking for each picture of the monitor costs as much as drawing every second one
      if (SLOW && !document.hidden) setTimeout(() => requestAnimationFrame(tick), 10); else requestAnimationFrame(tick);
      if (document.hidden || (SLOW && now - painted < 30)) return;
      painted = now;
      const places = SIDES.map(s => place(s, now)), scale = SIDES.map(s => 118 / (state?.deck[s].speed || 1));
      const look = SIDES.map((s, k) => {
        const t = decks[s].track, d = state?.deck[s], wave = t && waves.get(t.id); if (!wave || !d) return null;
        const tone = ['low', 'mid', 'high'].map(n => { const v = value(`${s}.${n}`); return v < .001 ? .06 : .3 + 1.4 * v; });
        return { wave, at: places[k], scale: scale[k], held: d.held.map(v => v / RATE), loop: d.loop.map(v => v / RATE), beat: t.beat / RATE, first: t.first / RATE, tone };
      });
      // When nothing moves, nothing is drawn
      const key = look.map((l, k) => l && [decks[SIDES[k]].track.id, l.at.toFixed(3), l.scale.toFixed(2), l.held, l.loop, l.tone.map(v => v.toFixed(2)), decks[SIDES[k]].track.cues].join()).join('|') + canvas.clientWidth + canvas.clientHeight + colours.version;
      if (key !== drawn) { drawn = key; paint?.(look, colours); flags(canvas, scale, places); }
      if (now - was < (SLOW ? 60 : 30)) return; // the rest 30 times a second
      was = now; show.forEach(f => f()); big();
      const lamp = String(state?.lamp) + lampsHere.clientWidth + colours.version;
      if (lampsHere.clientWidth && lamp !== lit) { lit = lamp; lamps(lampsHere, state?.lamp); }
    };
    requestAnimationFrame(tick);
  },

  message(m) {
    if (m.type === 'decks_hello') {
      names = m.controls; more = m.more; tracks = new Map(m.tracks.map(t => [t.id, t]));
      for (const [id, e] of bars) if (!tracks.has(id)) { e.remove(); bars.delete(id); waves.delete(id); }
      for (const s of SIDES) decks[s].track = tracks.get(m.decks[s]) ?? null;
      m.tracks.forEach(card); note(); marks();
    } else if (m.type === 'decks_track') { tracks.set(m.track.id, m.track); for (const s of SIDES) if (decks[s].track?.id === m.track.id) decks[s].track = m.track; card(m.track); }
    else if (m.type === 'decks_loaded') { decks[m.deck].track = tracks.get(m.track) ?? null; smooth[m.deck] = null; if (tracks.has(m.track)) fetchWave(m.track); marks(); }
    else if (m.type === 'decks_gone') { tracks.delete(m.track); bars.get(m.track)?.remove(); bars.delete(m.track); waves.delete(m.track); more = m.more; note(); }
    else if (m.type === 'decks_note') say(m.text, '', 6000);
  },

  frame(bytes) {
    const v = new DataView(bytes), n = names.length;
    if (!n) return;
    const at = HEAD + 8 + 2 * DECK, end = at + 4 * n, beatOf = s => decks[s].track?.beat || 24000;
    state = { when: performance.now(), us: v.getUint32(0, true), lost: v.getUint32(4, true), mix: v.getFloat32(end, true), limit: v.getFloat32(end + 8, true),
      control: Object.fromEntries(names.map((name, i) => [name, v.getFloat32(at + 4 * i, true)])),
      lamp: new Uint8Array(bytes, end + 48, 104),
      deck: Object.fromEntries(SIDES.map((s, i) => {
        const p = HEAD + 8 + i * DECK, flags = v.getUint32(p + 12, true), from = v.getFloat32(p + 28, true), long = v.getFloat32(p + 32, true), place = v.getInt32(p + 4, true);
        return [s, { at: place, plays: flags & 1 && !(flags & 16), waits: flags & 4, rests: flags & 16, leads: flags & 8, speed: v.getFloat32(p + 16, true), level: v.getFloat32(p + 20, true), peak: v.getFloat32(p + 24, true),
          loops: long / beatOf(s), loop: [from, from + long], held: [v.getUint32(16 + 8 * i, true), v.getUint32(20 + 8 * i, true)] }];
      })) };
    const sound = end + 48 + 104 + 128;
    if (sound < bytes.byteLength) feed(new Int16Array(bytes, sound, (bytes.byteLength - sound) / 2));
  },

  // The keys of the computer. True: it was one of ours
  key(e) {
    const deck = { KeyQ: 'a', KeyW: 'a', KeyE: 'a', KeyA: 'a', KeyS: 'a', KeyZ: 'a', KeyX: 'a', KeyC: 'a', KeyP: 'b', KeyO: 'b', KeyI: 'b', KeyK: 'b', KeyL: 'b', KeyB: 'b', KeyN: 'b', KeyM: 'b' }[e.code];
    const jump = /^Digit([1-4])$/.exec(e.code) ? ['a', e.code.slice(5) - 1] : /^Digit([7890])$/.exec(e.code) ? ['b', '7890'.indexOf(e.code.slice(5))] : null;
    if (e.code === 'Space') { if (!e.repeat) { quiet = 0; tools.send({ do: 'decks_mix' }); } } // the big button
    else if (jump) { if (!e.repeat) cue(...jump); }
    else if (e.code === 'ArrowLeft' || e.code === 'ArrowRight') { set({ cross: clamp(value('cross') + (e.code === 'ArrowRight' ? .05 : -.05)) }); hint('cross'); }
    else if (e.code === 'ArrowUp' || e.code === 'ArrowDown') { set({ master: clamp(value('master') + (e.code === 'ArrowUp' ? .03 : -.03)) }); hint('loudness'); }
    else if (!deck) return false;
    else if ('KeyA KeyK'.includes(e.code)) act('push', deck, -.02); else if ('KeyS KeyL'.includes(e.code)) act('push', deck, .02);
    else if (e.repeat) return true;
    else if ('KeyQ KeyP'.includes(e.code)) toggle(deck); else if ('KeyW KeyO'.includes(e.code)) back(deck);
    else if ('KeyE KeyI'.includes(e.code)) set({ [`${deck}.sync`]: value(`${deck}.sync`) ? 0 : 1 });
    else loop(deck, { KeyZ: 1, KeyX: 4, KeyC: 16, KeyB: 1, KeyN: 4, KeyM: 16 }[e.code]);
    return true;
  },

  say: (large, small) => say(large, small, 5000), // not at once replaced by what the mixer says
  loudness: () => ({ get: () => value('master'), put: v => set({ master: v }), drag, show }),
  repaint() { learnColours(); for (const [id, e] of bars) { e.drawn = 0; if (tracks.has(id)) card(tracks.get(id)); } for (const w of all('.whole', box)) w.wide = 0; for (const c of all('.fader canvas', box)) c.was = -1; },
  stop() { alive = false; box.replaceChildren(); box.classList.remove('mixer'); box.removeEventListener('dragover', this.over); box.removeEventListener('dragleave', this.leave); box.removeEventListener('drop', this.drop); },
};
const sideOf = e => { const own = e.target.closest?.('[data-deck]')?.dataset.deck; if (own) return own; const w = box.querySelector('#near').getBoundingClientRect(); return e.clientY >= w.top && e.clientY <= w.bottom ? (e.clientY < w.top + w.height / 2 ? 'a' : 'b') : e.clientX < innerWidth / 2 ? 'a' : 'b'; };
