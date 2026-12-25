// The page around the mixer: head, foot, connection, keys
import { DECKS } from './decks.js';
import { NAMES, KEEP, KEYS, ASK, START, SAY } from './words.js';
import { listen, playing } from './sound.js';

const $ = id => document.getElementById(id), voice = document.createElement('div');
voice.id = 'voice'; voice.innerHTML = '<p id="say" aria-live="polite"></p><p id="note"></p>';
document.title = NAMES.app; $('app').textContent = NAMES.app;
let ws, wait = 500, last = 0, recording = 0, sound = false, linux = null, us = 0, count = 0, ready = false, dsp = 0, bye = '';

const tools = {
  voice,
  send(m) { if (ws?.readyState === 1) ws.send(JSON.stringify(m)); },
  say(large, small) { const [a, b] = voice.children; if (a.textContent !== large) a.textContent = large; if (b.textContent !== small) b.textContent = small; },
  post(url, file, progress) {
    return new Promise((done, fail) => {
      const x = new XMLHttpRequest(); x.open('POST', url); x.responseType = 'json';
      x.upload.onprogress = e => progress(e.loaded / e.total);
      x.onload = () => x.status === 200 ? done(x.response) : fail(new Error(x.response?.detail ?? 'The board did not take this file.'));
      x.onerror = () => fail(new Error('The connection to the board broke.'));
      x.send(file);
    });
  },
};

// The music stops when the last page is gone. A computer is there as long as this connection is open. A phone keeps it open in its sleep, so it says that it is there
// once a second, as an answer to a picture. In a pocket or behind another app it says nothing, unless it plays the sound itself.
const PHONE = matchMedia('(hover: none) and (pointer: coarse)').matches;
let sign = 0, me = '';
function here() { const now = performance.now(); if (PHONE && now - sign > 1000 && (!document.hidden || playing())) { sign = now; tools.send({ do: 'here' }); } }
addEventListener('pagehide', () => { if (me) navigator.sendBeacon(`/decks/bye/${me}`); tools.send({ do: 'bye' }); ws?.close(1000); });
addEventListener('beforeunload', () => {}); // WebKit closes a page without this at once, and its goodbye is lost
const looks = () => tools.send({ do: 'decks_look', on: !document.hidden }); // App Lab opens one more tab with each Run, and only one can be seen
document.addEventListener('visibilitychange', () => { looks(); if (!document.hidden) { last = performance.now(); sign = 0; if (ws?.readyState > 1) wait = 500; } });

function connect() {
  ws = new WebSocket(`${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}/decks?was=${me}${PHONE ? '&phone' : ''}`); ws.binaryType = 'arraybuffer';
  ws.onopen = () => { wait = 500; bye = ''; button(); looks(); };
  ws.onclose = () => { if (step) front(START.title, START.lost, { steps: true }); document.body.classList.add('away'); told = null; $('does').textContent = bye || 'The connection to the board is lost. Trying to reconnect.'; tools.say(...(bye ? [bye, 'To mix again, click Run in App Lab.'] : ['The connection to the board is lost.', 'Trying to reconnect.'])); setTimeout(connect, wait); wait = Math.min(wait * 1.6, 5000); };
  ws.onmessage = e => {
    if (typeof e.data !== 'string') { here(); document.body.classList.remove('away'); last = performance.now(); us += new DataView(e.data).getUint32(0, true); count++; return DECKS.frame(e.data); }
    const m = JSON.parse(e.data);
    if (m.type === 'decks_you') { me = m.name; return; }
    if (m.type === 'decks_ask') return ask(m.text);
    if (m.type === 'decks_begins') return begins(m.step);
    if (m.type === 'decks_hello') { if (step && !m.decks.a) { begins('music'); empty = setTimeout(there, 5000); } else there(); if (m.sound !== undefined) board(m.sound); ready = true; recording = m.recording ? recording || performance.now() : 0; rec(); if (m.saved) link(m.saved); keep(m.keep); }
    if (m.type === 'keep') keep(m.on);
    if (m.type === 'decks_loaded' && step) there();
    if (m.type === 'decks_bye') { there(); bye = m.text; told = null; $('does').textContent = bye; tools.say('The music has stopped.', bye); }
    if (m.type === 'decks_load') { linux = m; foot(); }
    if (m.type === 'decks_record') { recording = m.on ? performance.now() : 0; rec(); if (!m.on) saved(m); }
    DECKS.message(m);
    if (m.type === 'decks_hello') drawn();
  };
}

const drawn = () => { document.documentElement.dataset.drawn = 1; }; // studio/frame.js takes the cover off
// What stands in front of the mixer: the question, the start or what went wrong. One of them, never two
let step = '', since = 0, slow = 0; // step: what the board does now. slow: 0, 1 or 2
function front(title, text, { buttons = '', steps = false } = {}) {
  drawn(); clearTimeout(empty); $('ask').hidden = false;
  $('asktitle').textContent = title; $('asktext').textContent = text;
  $('yes').hidden = !buttons; $('always').hidden = buttons !== 'ask'; $('moves').hidden = $('steps').hidden = !steps;
  $('yes').textContent = buttons === 'again' ? START.again : ASK.yes; $('always').textContent = ASK.always;
}
function ask(trouble) { step = ''; if (trouble) front(START.wrong, /unplug/i.test(trouble) ? trouble : `${trouble} ${START.help}`, { buttons: 'again' }); else front(ASK.title, ASK.text, { buttons: 'ask' }); }
const WAITS = [START.usual, START.slow, START.stuck];
function begins(now) {
  if (!step) { since = performance.now(); slow = 0; }
  step = now;
  const names = Object.keys(START.steps), at = names.indexOf(now);
  if (!$('steps').children.length) for (const n of names) { const li = document.createElement('li'); li.textContent = START.steps[n]; $('steps').append(li); }
  [...$('steps').children].forEach((li, i) => { li.className = i < at ? 'done' : i === at ? 'now' : ''; });
  front(START.title, WAITS[slow], { steps: true });
}
let empty = 0; // the music may come late, or there is none
function there() { step = ''; $('ask').hidden = true; }
setInterval(() => { // it may take longer
  if (!step || ws?.readyState !== 1) return;
  const s = (performance.now() - since) / 1000, now = s > 60 ? 2 : s > 20 ? 1 : 0;
  if (now !== slow) { slow = now; $('asktext').textContent = WAITS[slow]; }
}, 500);
for (const id of ['yes', 'always']) $(id).onclick = () => {
  begins('dsp'); if (ws?.readyState !== 1) return front(START.title, START.lost, { steps: true });
  tools.send({ do: 'decks_agree', always: id === 'always' });
};

// ---- sound ----
// The board plays on its monitor if there is one. Then a second sound from this page would be an echo, so the page is silent until somebody wants it.
let onBoard = false;
function board(on) { onBoard = on; if (!on && sound === false && localStorage.sound !== 'off') sound = null; button(); }
function button() {
  tools.send({ do: 'decks_listen', on: !!sound }); $('mute').setAttribute('aria-pressed', !sound); $('mute').setAttribute('aria-label', sound ? 'Mute this device' : 'Listen on this device'); }
function wake() { if (sound === null) { sound = true; listen(true); button(); } } // a browser gives sound only after a touch
$('mute').onclick = () => { sound = !sound; localStorage.sound = sound ? 'on' : 'off'; listen(sound); button(); DECKS.say(sound ? 'This device is playing the mix.' : 'This device is muted.', onBoard ? `The monitor connected to the board is ${sound ? 'playing too' : 'still playing'}.` : ''); };

// ---- recording ----
const time = s => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, '0')}`;
function rec() { $('rec').textContent = recording ? 'Stop' : 'Record'; $('rec').classList.toggle('on', !!recording); $('clock').textContent = recording ? time((performance.now() - recording) / 1000) : ''; }
$('rec').onclick = () => tools.send({ do: 'decks_record', on: !recording });
function saved(m) {
  link(m);
  DECKS.say('Your mix is recorded.', m.gaps ? `${(m.gaps * .02).toFixed(1)} seconds are missing, because Linux was too busy to record them.` : 'Download it at the top of the page.');
}
function link(m) {
  const a = $('take'); a.href = `/decks/recordings/${m.file}`; a.download = m.file; a.hidden = false; a.textContent = `Download recording, ${time(m.seconds)}`;
}

// ---- head and foot ----
const load = $('loud'), knob = DECKS.loudness();
$('busy').onclick = () => { tools.send({ do: 'decks_busy' }); DECKS.say(...SAY.busy); };
$('keep').lastElementChild.textContent = KEEP;
function keep(on) { $('keep').setAttribute('aria-pressed', !!on); }
$('keep').onclick = () => { const on = $('keep').getAttribute('aria-pressed') !== 'true'; keep(on); tools.send({ do: 'decks_keep', on }); DECKS.say(...(on ? SAY.keeps : SAY.stops)); };
$('theme').onclick = () => { const t = document.documentElement; t.dataset.theme = t.dataset.theme === 'dark' ? 'light' : 'dark'; localStorage.theme = t.dataset.theme; DECKS.repaint(); };
$('keys').onclick = () => { $('list').hidden = !$('list').hidden; };
for (const [key, what] of KEYS) { const dt = document.createElement('dt'), dd = document.createElement('dd'); dt.textContent = key; dd.textContent = what; $('list').firstElementChild.append(dt, dd); }
for (const kind of ['click', 'touchend', 'keydown']) addEventListener(kind, () => { wake(); if (sound) listen.again(); }, true); // Safari gives sound only after one of these
addEventListener('pointerdown', e => { if (!e.target.closest('#list, #keys')) $('list').hidden = true; });
addEventListener('keydown', e => {
  if (e.ctrlKey || e.metaKey || e.altKey || !ready) return;
  if (e.key === 'Escape') { $('list').hidden = true; return; }
  if (e.key === '?') { $('keys').click(); return; }
  if (e.code === 'Space' && e.target.matches?.('button, [role=slider]') && e.target.matches(':focus-visible') && e.target.id !== 'mix') return; // the button that has the focus
  if (e.code === 'KeyR') { if (!e.repeat) $('rec').click(); } else if (!DECKS.key(e)) return;
  e.preventDefault();
});

// Only the text of a node changes, never the node: each new one makes the browser work out the styles again
function put(e, words) { if (e.firstChild?.nodeType === 3 && !e.children.length) { if (e.firstChild.data !== words) e.firstChild.data = words; } else e.textContent = words; }
let told = null; // the sentence in the foot is about a Linux with much work
function foot() {
  if (!linux || bye) return;
  if (told !== !!linux.busy) {
    told = !!linux.busy; $('busy').disabled = told;
    $('does').innerHTML = told ? '<b>Linux is overloaded.</b> The DSP keeps mixing: up to 16 seconds are in its buffer.' : '<b>The DSP is mixing your music</b>: <span></span> % busy. Blue is the audio in its buffer.';
  }
  if (!told) put($('does').children[1], String(dsp));
  put($('linux'), linux.linux + ' %'); put($('dsp'), dsp + ' %'); put($('busy'), linux.busy ? `${linux.busy} seconds left` : 'Stress Linux');
}
setInterval(() => {
  if (count) { dsp = Math.round(us / count / 200); us = count = 0; foot(); }
  if (!document.hidden) document.body.classList.toggle('away', performance.now() - last > 1000);
  if (recording) rec();
}, 1000);

DECKS.make($('box'), tools);
knob.drag(load, 'x', 'loudness', '', undefined, knob.get, knob.put);
(function follow() { const v = knob.get(); if (v !== load.now2) { load.now2 = v; load.style.setProperty('--at', v); } setTimeout(follow, 60); })();
button(); connect();
