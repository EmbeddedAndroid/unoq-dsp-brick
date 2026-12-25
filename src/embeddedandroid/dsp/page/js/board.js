// What the board sends: words, and light and sound 50 times a second.
import {$, $$, clock, looks, make, many, on, root, S, store, vars} from './page.js';
import {BLOCK_US, COLS, here, inside, ME, say} from './link.js';
import {play, plays} from './sound.js';
import {liveAt, liveKey} from './words.js';
import {showStep} from './choose.js';
import {arrived, showWhistle} from './music.js';
import {beats, extras, showBusy} from './extras.js';
import {drawProbe, drawTrace, drawWrong, setPace, showHeld, toPlace} from './rail.js';
import {deafen, learns, onLesson} from './learn.js';
import {beads, redraw} from './rule.js';
import {follow, goTo, loads, ran, setKnob, wrong} from './run.js';
import {cutOut, cuts, print} from './stage.js';
import {board, keeps as goesOn, output} from './phone.js';
import {onLoad, showRunner} from './work.js';
import {ties} from './ties.js';
import {did, forget, tell, voice} from './voice.js';

let isNew = false; // the next state is the first of this connection
let again = false; // the app has started again
let keeps = null; // {name, source, world}: sent

export function keep(name) {
	if (keeps) return; // on its way
	keeps = {name, source: S.src, world: S.world};
	say('keep', keeps);
}

const hears = {
	board,
	output,
	keep: goesOn,
	load: onLoad,
	hello({app, name, version}) {
		S.bye = '';
		S.version = version;
		document.title = S.name = name;
		if (!$('demos')) $('app').textContent = name; // else it is a part, and has a name of its own
		isNew = true;
		again = !!S.app && S.app !== app;
		S.app = app;
		deafen(); // the board has forgotten this microphone
	},
	state(m) {
		const {world, worlds, original, song} = S, names = Object.keys(S.knobs).join(), kept = keeps && m.original === keeps.source, lost = keeps && !kept && isNew;
		if (m.begins && !S.begins) S.since = clock();
		for (const name of ['worlds', 'original', 'busy', 'held', 'song', 'live', 'knobs', 'runner', 'begins']) S[name] = m[name];
		goesOn({on: m.keep});
		setLamps(m.lamps);
		follow(m, isNew, original, again, kept && keeps.source);
		isNew = false;
		if (song !== m.song) extras();
		if (names !== Object.keys(S.knobs).join()) { redraw(); extras(); } // the program has only now said which numbers can be dragged
		if (kept || worlds.join() !== m.worlds.join() || m.world !== world) programs();
		if (lost) {
			keeps = null;
			tell('Your program was not saved.', 'The connection to the board was lost. Save it again once the board is back.');
		}
		if (kept) {
			keeps = null;
			delete store['draft.' + world];
			did('typed');
			did('kept');
			tell('Your program is saved.', `You can find it as ${m.file} in App Lab, and in the list at the top of this page.`);
		}
		setPace(toPlace(m.pace), true);
		showHeld();
		showBusy();
		showWhistle();
		showRunner();
		beads();
		requestAnimationFrame(() => { root.dataset.drawn = 1; }); // studio/frame.js takes the cover off
	},
	mistake(m) {
		if (!keeps || m.kind !== 'refused') return wrong(m); // about the program, not about its name
		keeps = null;
		tell('Your program was not saved.', m.text);
	},
	begins(m) {
		if (m.step && !S.begins) S.since = clock();
		S.begins = m.step;
		voice();
	},
	ran,
	bye(m) { S.bye = m.text; },
	knob(m) {
		setKnob(m.name, m.value);
		showWhistle();
		ties();
	},
	pace(m) { setPace(toPlace(m.value), true); },
	shape(m) {
		cuts[S.world] = m.lamps;
		setLamps(m.lamps);
		extras();
	},
	song(m) {
		S.song = m.name;
		S.live = m.live;
		if (!m.live) deafen();
		arrived(true);
		extras();
		redraw();
		if (!m.name || m.live) return forget();
		tell('Your music is playing.', `${/\bfinger\./.test(S.src) ? 'Press and hold a column of LEDs on this screen to reduce its frequencies. ' : ''}{DSP Linux streams the file to the DSP, so here the timing depends on Linux.}`);
	},
	held(m) {
		S.held = m.on;
		if (newest) later(); // the last one before the pause
		showHeld();
	},
	busy(m) {
		S.busy = m.on;
		showBusy();
		if (!m.on) forget();
	},
};
export const onMessage = (m) => m.from === ME || hears[m.type]?.(m);
export const BRICK = ['drum', 'flame', 'song', 'seeds', 'learn']; // the programs that come with it
function programs() {
	const place = (n) => (BRICK.indexOf(n) + 9) % 9;
	$('worlds').replaceChildren(...[...S.worlds].sort((a, b) => place(a) - place(b)).map((name) => {
		const b = make('button', {}, (name[0].toUpperCase() + name.slice(1)).replaceAll('-', ' '));
		if (name === S.world) b.ariaCurrent = 'true';
		b.onclick = () => name === S.world || goTo(name);
		return b;
	}));
}

function setLamps(lamps) {
	const off = cutOut(lamps);
	if (off.size === S.off.size && [...off].every((i) => S.off.has(i))) return;
	S.off = off;
	print.renew();
}

// Who asks for less motion gets lamps that follow slowly: nothing flashes
const calm = matchMedia('(prefers-reduced-motion: reduce)');
let soft = [], shown = [], traced = 0;
function soften(led) {
	soft = Array.from(led, (v, i) => (soft[i] ?? v) + (v - (soft[i] ?? v)) * 0.04);
	shown = soft.map((v, i) => Math.abs(v - (shown[i] ?? 9)) > 0.8 ? Math.round(v) : shown[i]);
	return shown;
}

export let newest = null;
let cameAt = 0, asked = false, full = 0, came = 0, painted = 0, spent = 0;
const steps = [], lit = {}, used = $('seal').querySelector('.used');
const own = /^(localhost|127\.)/.test(location.hostname); // the browser runs on the board, that has a small CPU
let busyAt = 0;
on(window, 'pointerdown pointermove keydown', () => { busyAt = clock(); }, true);
// There 25 pictures a second are enough, and half of them while nobody does anything
const rests = () => own && clock() - busyAt > 4000;

export function onFrame(f) {
	cameAt = clock();
	here(!document.hidden || plays());
	if (document.hidden) { // for the ears only. The last picture is there when somebody looks again
		if (f.sound) play(f.sound);
		newest = f;
		return later();
	}
	steps.push([cameAt + (f.sound ? play(f.sound) : 0), f.step]); // marked when its sound is heard
	if (steps.length > 50) steps.shift(); // nobody looks
	beats?.add(f);
	if (learns()) onLesson(f);
	if (calm.matches) f.led = soften(f.led);
	newest = f;
	if (/tight/.test(S.src)) runaway(f.led);
	spent += (f.us - spent) / 10;
	if (own && ++came % (rests() ? 4 : 2)) return;
	later();
}
function later() {
	if (!asked) requestAnimationFrame(paint);
	asked = true;
}

function paint() {
	asked = false;
	const f = newest;
	if (S.stale) isStale('');
	if (!many()) print.show(f.led); else if (f.many) print.show(f.many);
	if (cameAt - traced > (calm.matches ? 500 : rests() ? 300 : own ? 110 : 60)) {
		traced = cameAt;
		trace();
	}
	painted++;
	if (painted % 12 === 1) used.style.strokeDasharray = `${Math.round(Math.min(spent / BLOCK_US, 1) * 100)} 100`;
	if (painted % (own && !rests() ? 6 : 4) === 1) glow(f.led); // letters are more work than lamps
	markStep();
	for (const c of $$('#rule .probe')) {
		const probe = f.probes.filter((p) => p.name === c.dataset.watch)[c.dataset.nth];
		if (probe) drawProbe(c, probe.values);
	}
}
export const trace = () => learns() ? drawWrong($('trace')) : drawTrace($('trace'), !!newest?.sound);

function glow(led) {
	for (const at of liveAt(S.world)) {
		const x = S.me.x + at[0], y = S.me.y + at[1], v = inside(x, y) ? Math.min(led[y * COLS + x], 7) : 0, key = liveKey(at);
		if (lit[key] === v) continue;
		lit[key] = v;
		vars($('rule'), {['c' + key]: v ? `var(--b${Math.max(v, 5)})` : 'inherit', ['w' + key]: 450 + Math.round(v * 64)});
	}
}
function markStep() {
	let now = null;
	while (steps.length && steps[0][0] <= clock()) now = steps.shift()[1];
	if (now !== null) showStep(now);
}

// Numbers that grow without end: every lamp stays bright. Or they are lost, and a tap lights nothing.
let dark = NaN;
export const touched = () => { dark = S.off.size ? NaN : 0; };
function runaway(led) {
	dark = led.some(Boolean) ? NaN : dark + 1;
	if (dark === 40) tell('The drum has stopped responding.', 'With this code it no longer moves when you {tap} it. _undo_');
	full = led.every((v, i) => v === 7 || S.off.has(i)) ? full + 1 : 0;
	if (full === 60) tell('The drum is out of control.', 'With these numbers it swings wider and wider. Move the last number back, or: _undo_');
}

setInterval(() => {
	if (!newest || clock() - cameAt < 300) return;
	const why = S.held ? 'held' : S.up ? 'Waiting for the next frame from the board.' : 'lost';
	if (why !== S.stale) isStale(why);
}, 100);
setInterval(() => { if (S.begins) voice(); }, 1000); // it may take longer, and then the page says so
function isStale(why) {
	S.stale = why;
	looks.toggle('stale', !!why);
	looks.toggle('gone', why === 'lost');
	$('why').textContent = S.up && !S.held && !loads() ? why : '';
	ties();
	voice();
}
