// The program: what stands on the page, what runs on the DSP, and the way back.
import {clamp, clock, code, full, S, splice, store} from './page.js';
import {say} from './link.js';
import {knobLines, neat} from './code.js';
import {endOffer, forget, praise, tell, voice} from './voice.js';
import {beads, redraw, showWay} from './rule.js';
import {close, editor, follows, show} from './write.js';
import {cutAgain, cuts, newWorld, tapAgain} from './stage.js';
import {closeList} from './choose.js';

export let mistake = null; // {kind, text, line} of the text on the page
let runs = null; // the source on the DSP
let asked = null; // the last source this page sent or took
export let waits = false; // no answer to it yet
let failed = null; // the source that did not work
let heard = null; // the last mistake anybody made
let own = false; // the text is of this page and not of another one
let typed = false, timer = null, guard, cheer;
let past = [], moved, movedAt = 0; // [{world, src}]
let offers = false; // the step before is what somebody wrote the last time
const pasts = {}; // those of the other programs
let leaving = null, leftAt; // {world, src, back}: asked for this world, perhaps with this text, to undo
export const loads = () => leaving && clock() - leftAt > 300; // longer than a blink
const texts = {}; // what the page last had of the other programs
let mine = null, compares = false; // the text that comes back after the one before

// The page writes the place of a knob into its line. The DSP gets that line as it was: it is no new program.
function program() {
	const was = knobLines(asked || '');
	return withKnobs(S.src, (name, k) => was[name] && S.knobs[name] && neat(S.knobs[name][0]) === neat(k.start) && was[name].text);
}
// next(name, line): another number for this KNOB line, or nothing
function withKnobs(src, next) {
	for (const [name, k] of Object.entries(knobLines(src)).reverse()) src = splice(src, k.from, k.to, next(name, k) || k.text);
	return src;
}
export const fails = () => program() === failed;
export const onWay = () => program() !== runs && !fails();

function plan(ms) {
	clearTimeout(timer);
	timer = ms === undefined ? null : setTimeout(run, ms);
}
function expect() {
	clearTimeout(guard);
	guard = setTimeout(() => { waits = false; leaving = null; goOn(); voice(); }, 20000);
}

// One at a time: ran() and wrong() send what is newer. `now` does not wait for them.
export function run(now) {
	plan();
	if ((waits && !now) || leaving || !S.up) return;
	const source = program();
	if (source.length > 65536) { // the board would close the connection
		failed = source;
		mistake = {kind: 'refused', line: null, text: 'The program is longer than 64 KB.'};
		forget();
	} else if (source !== runs || waits) {
		asked = source;
		waits = true;
		expect();
		say('run', {source, world: S.world});
	} else {
		mistake = null;
		if (compares) tapAgain();
		typed = compares = false;
	}
	showWay();
}
// Somebody lets the app have the DSP
export function agree() {
	if (!S.up) return;
	mistake = failed = null;
	asked = program();
	waits = true;
	expect();
	[S.begins, S.since] = ['dsp', clock()]; // at once, not only when the board has heard it
	say('agree', {});
	showWay();
}
export const hurry = () => { if (timer) run(); };
export function type(src) {
	S.src = src;
	own = true;
	typed = true;
	showWay();
	plan(550);
}

// With `wait` null the DSP knows it already.
export function put(from, to, text, wait = 150) {
	if (S.src.slice(from, to) === text) return;
	S.src = splice(S.src, from, to, text);
	own = true;
	follows(from, to, text);
	if (wait === null) return;
	plan(wait);
	showWay();
}

export function setKnob(name, value) {
	const knob = S.knobs[name], line = knobLines(S.src)[name];
	if (!knob) return;
	knob[0] = clamp(+neat(value), knob[2], knob[3]); // the DSP gets what stands in the text
	if (line && name !== 'chosen') {
		put(line.from, line.to, neat(knob[0]), null);
		if (line.from >= code().from && line.to <= code().to) redraw(); // the places behind it have moved
	}
	beads();
}

const here = (one) => one?.world === S.world && one.src === S.src;

// Steps of the same `what` right after each other are one step back.
export function remember(what) {
	if (what && what === moved && clock() - movedAt < 1500) past.pop();
	moved = what;
	movedAt = clock();
	if (what !== 'theirs' || offers) endOffer(); // the way back from here is not to the offer any more
	offers = false;
	if (!here(past.at(-1))) past.push({world: S.world, src: S.src});
	if (past.length > 200) past.shift();
	showWay();
}
export const canUndo = () => past.length > 1;
export function undo() {
	if (here(past.at(-1))) past.pop();
	moved = null;
	const to = past.at(-1);
	if (!to) return;
	if (to.world === S.world || !S.worlds.includes(to.world)) go(to.src); else goTo(to.world, to.src, true);
}
export function goTo(world, src = texts[world], back = false) {
	if (!S.up) return;
	plan();
	texts[S.world] = S.src === S.original || fails() ? '' : S.src;
	leaving = {world, src, back};
	leftAt = clock();
	setTimeout(voice, 350);
	expect();
	say('world', {name: world});
}
export function startAgain() {
	remember();
	mistake = null;
	delete cuts[S.world];
	delete store['draft.' + S.world];
	S.src = S.original;
	goTo(S.world, '');
	show();
}

function go(src, now) {
	closeList();
	for (const [name, k] of Object.entries(knobLines(src))) {
		const knob = S.knobs[name];
		if (!knob || neat(knob[0]) === neat(k.start)) continue;
		knob[0] = k.start;
		say('knob', {name, value: k.start});
	}
	S.src = src;
	own = true;
	forget();
	run(now);
	show();
}

function before() {
	const one = past.at(here(past.at(-1)) ? -2 : -1);
	return one?.world === S.world ? one : null;
}
export const comparing = () => mine !== null;
export const canCompare = () => !fails() && !!before();

export function hearBefore() {
	const one = before();
	if (comparing() || !one || !S.up) return;
	mine = S.src;
	compares = true;
	if (editor && !editor.whole) close(true);
	go(one.src);
}
// Sent at once: the page may be gone before the DSP answers.
export function hearMine() {
	if (!comparing()) return;
	const src = mine;
	mine = null;
	compares = true;
	go(src, true);
}

export function ran({source, ms}) {
	const theirs = !ms && !waits && !timer && source !== asked;
	runs = source;
	if (source === asked) {
		waits = false;
		if (compares && !ms) tapAgain(); // with a new program the server does it
		compares = false;
	}
	if (theirs) take({source, world: S.world});
	if (source === program()) {
		mistake = failed = null;
		if (own && !comparing()) store['draft.' + S.world] = source;
		if (typed && !comparing()) {
			typed = false;
			remember();
			cheer = setTimeout(praise, 700); // an endless loop loads well
		}
	}
	goOn();
}
function goOn() {
	if (!waits && !timer && program() !== asked) run();
	showWay();
}

export function wrong(m) {
	clearTimeout(cheer);
	if (m.kind === 'missing') {
		leaving = null;
		tell('The board could not load this program.', m.text);
		return goOn();
	}
	if (waits || m.kind !== 'refused') { // else it was not about a program
		failed = waits ? asked : runs;
		if (m.kind !== 'compile') runs = null; // the old one had to go first
	}
	waits = false;
	mistake = heard = {...m, text: full(m.text)};
	forget();
	if (m.kind === 'gone') {
		mistake = null;
		tell('The DSP is restarting.', 'The board then loads the last working version of your program.');
	}
	goOn();
}

export function noAnswer() {
	waits = false;
	leaving = null;
	hearMine();
	showWay();
}

// first: the connection is new. original: what the page knew before it. saved: what this page has just saved
export function follow(m, first, original, again, saved) {
	const other = m.world !== S.world, new_ = other && !(m.world in texts), known = !other && (m.source === asked || (first && m.source === runs));
	const src = leaving?.world === m.world && leaving.src, back = leaving?.back, came = other && leaving?.world === m.world;
	if (src !== false) leaving = null;
	if (first) runs = m.mistake || m.source === failed ? null : m.source;
	if (src) {
		if (!back) turnTo(m.world);
		take(m, true);
		cutAgain();
		return go(src);
	}
	if (known) {
		if (first) asked = m.source;
		return first && go(S.src); // the board may have started again: it gets the knobs
	}
	if (!other && !first && (waits || timer)) return; // the answer to an older text
	const mineIsNew = first && S.world && (S.src !== original || other);
	if (mineIsNew) remember();
	else if (other && !came && own && !saved && S.src !== original) { // another page has chosen it: mine is there when I come back
		remember();
		texts[S.world] = fails() ? '' : S.src;
	}
	const newer = saved && S.src !== saved && S.src;
	take(m, mineIsNew);
	if (newer) return go(newer); // written since then
	if (came) cutAgain();
	if (!mineIsNew) return new_ && offer(m);
	remember();
	if (again && m.source === m.original) tell('The App was restarted.', 'The board is running the original program. Your changes are not lost. _restore_', true);
}

// What somebody wrote here before they left the page, and did not save
function offer(m) {
	const src = store['draft.' + m.world];
	texts[m.world] ??= '';
	if (!src || src === m.source || m.source !== m.original) return;
	past.splice(-1, 0, {world: m.world, src});
	offers = true;
	tell('You changed this program the last time.', 'Do you want your version back? _restore_', true);
}

function turnTo(world, from = S.world) {
	pasts[from] = past;
	past = pasts[world] || [];
}
function take(m, back) {
	const other = m.world !== S.world, src = withKnobs(m.source, (name, k) => {
		const knob = S.knobs[name];
		return knob && name !== 'chosen' && Math.abs(knob[0] - k.start) > Math.abs(k.start) * 1e-4 && neat(knob[0]);
	});
	plan();
	mine = null;
	typed = compares = own = false;
	asked = m.source;
	failed = asked === runs ? null : asked;
	mistake = failed && (m.mistake || heard);
	const was = S.world;
	S.world = m.world;
	if (src === S.src && !other) return;
	closeList();
	S.src = src;
	if (other) waits = false; // no answer comes to what was sent for the program before
	if (other) newWorld();
	if (other && !back) turnTo(m.world, was);
	if (!back) remember(other ? '' : 'theirs');
	show(other);
}
