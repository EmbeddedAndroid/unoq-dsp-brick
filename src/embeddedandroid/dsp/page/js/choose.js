// The sheet with other lines or with steps, and the patterns in the code.
import {$, $$, abs, clamp, focus, full, isFinger, keys, looks, make, on, plain, S, splice} from './page.js';
import {say} from './link.js';
import {noteName, noteNumber, tokens} from './code.js';
import {aim, partner} from './words.js';
import {grab, once, oneStop} from './hands.js';
import {draw, redraw} from './rule.js';
import {canUndo, fails, onWay, put, remember, undo} from './run.js';
import {ties} from './ties.js';
import {did, pointAt} from './voice.js';
import {edit} from './write.js';

const slip = $('slip');
let closed = null; // called when it closes, true: give the focus back
let mark = null; // the item that stands in the program

export function openSheet(o) {
	closeSheet();
	closed = o.closed;
	looks.add('choosing');
	Object.assign(slip, {role: o.role, ariaLabel: o.label, hidden: false});
	slip.replaceChildren(make('p', {}, make('b', {className: o.role === 'menu' ? 'mono' : ''}, o.words[0]), ' ' + plain(o.words[1])), ...o.kids);
}
export function closeSheet(back) {
	if (!closed) return;
	const then = closed;
	closed = mark = null;
	slip.hidden = true;
	looks.remove('choosing');
	then(back);
}
export const closeList = () => slip.role === 'menu' && closeSheet();
keys(slip, {ArrowDown: 1, ArrowRight: 1, ArrowUp: -1, ArrowLeft: -1}, (way) => {
	const all = $$('#slip button');
	if (slip.role === 'menu') all[(all.indexOf(document.activeElement) + way + all.length) % all.length].focus();
});

export function showChosen() {
	if (mark) mark.querySelector('i').textContent = fails() ? 'does not run' : !onWay() ? 'is running now' : 'is loading';
}

// t: the word that was touched, with its line
export function showList(t, choices, el) {
	const nth = $$('.swap').indexOf(el), items = choices.map(item);
	function item(c) {
		const b = make('button', {role: 'menuitemradio', onclick: () => b === mark || take(c, b)},
			make('b', {}, c.title), make('i'), make('span', {}, c.code.replace(/ {2,}/g, ' ')));
		return b;
	}
	function set(b) {
		mark?.querySelector('i').replaceChildren();
		mark = b;
		for (const o of items) o.ariaChecked = o === b;
		showChosen();
	}
	function take(c, b) {
		const from = abs(t.lineFrom), other = c.line && partner(c.code, S.src), at = other && S.src.indexOf(other.now);
		if (other) put(at + other.now.search(/\S/), at + other.now.length, other.code, 0); // it stands below, so the place of this line stays
		if (c.line) put(from + t.line.search(/\S/), end(), c.code, 0);
		else {
			put(abs(t.from), abs(t.from) + t.text.length, c.word, 0);
			t.text = c.word;
		}
		set(b);
		remember();
		did('swap');
		draw();
	}
	const lineEnd = (from = abs(t.lineFrom)) => (S.src + '\n').indexOf('\n', from);
	const end = () => tokens(S.src, abs(t.lineFrom)).find((k) => k.text === ';')?.to ?? lineEnd(); // it can go on in the next line
	const more = make('div', {}, act('Edit this line', () => edit(lineEnd())));
	if (new RegExp(`^\\s*float ${t.text} *=`).test(t.line) && !S.src.includes(`watch(${t.text})`)) more.append(act('Show a graph of it', () => {
		const behind = lineEnd(end());
		closeSheet();
		put(behind, behind, `\n${/^\s*/.exec(t.line)[0]}watch(${t.text});`, 0);
		remember();
		redraw();
	}));
	more.append(act('Close', () => closeSheet(true)));

	openSheet({
		role: 'menu', label: 'Other code to try', kids: [...items, more], words: [t.text, full(aim(S.world, t.text).say) || 'Select another line. The board runs it as soon as it is compiled.'],
		closed: (back) => back && $$('.swap')[nth]?.focus(),
	});
	const now = items[choices.findIndex((c) => c.now)];
	if (now) set(now);
	focus(now || items[0]);
	ties();
}
const act = (text, onclick) => make('button', {role: 'menuitem', onclick}, text);

const SPOKEN = {'.': 'a rest', '-': 'holds the note before', x: 'a beat'};
let patterns = []; // {text, from, line, steps, name, buttons, notes}
let row = null; // the large one
let playing = -1, pluck;

export function startPatterns() { patterns = []; }

export function pattern(p) {
	const box = make('span', {className: 'beats', role: 'toolbar', ariaLabel: p.name}), nth = patterns.push(p) - 1;
	let done = 0, finger = false;
	p.notes = p.steps.some((s) => noteNumber(s.text) !== null);
	p.buttons = p.steps.map((s, i) => {
		const b = stepButton(p, i);
		box.append(p.text.slice(done, s.from - p.from), b);
		done = s.to - p.from;
		return b;
	});
	box.append(p.text.slice(done));
	oneStop(box, p.buttons);
	on(box, 'pointerdown', (e) => { finger = isFinger(e); }, true);
	on(box, 'click', (e) => {
		if (!finger || !e.detail) return;
		e.stopPropagation();
		openRow(nth);
	});
	return box;
}

function stepButton(p, i, large) {
	const {text, from} = p.steps[i], pitch = noteNumber(text);
	const b = make('button', {className: 'beat', ariaLabel: `${p.name}, step ${i + 1}: ${SPOKEN[text] || text}`}, text);
	b.dataset.from = from;
	const flip = () => {
		const near = p.steps.slice(0, i).findLast((s) => noteNumber(s.text) !== null);
		change(p, i, text !== '.' && text !== '-' ? '.' : p.notes ? near?.text || 'C4' : 'x');
		did('beat');
	};
	let now = pitch;
	const drag = {
		vertical: true,
		start() {},
		by(way) {
			const n = clamp(pitch + Math.round(way / 9), 24, 96);
			if (pitch === null || n === now) return;
			now = n;
			b.textContent = noteName(n);
			pointAt([noteName(n), 'Drag up for a higher note and down for a lower one.']);
			hear(n);
		},
		end() {
			pointAt(null);
			if (now === pitch) return;
			change(p, i, noteName(now));
			did('pitch');
		},
	};
	on(b, 'pointerdown', (e) => { if (large || !isFinger(e)) grab(e, b, drag, b, flip); });
	on(b, 'click', (e) => e.detail || flip()); // Enter, Space, a screen reader
	if (pitch !== null) keys(b, {ArrowUp: 9, ArrowDown: -9}, (way) => once(drag, way));
	return b;
}

// If the line has the pattern twice, both change.
function change(p, i, text) {
	const s = p.steps[i], next = splice(p.text, s.from - p.from, s.to - p.from, text);
	put(abs(p.line.from), abs(p.line.to), p.line.line.replaceAll(p.text, next));
	remember();
	redraw();
}
function hear(key) {
	if (!/piano\./.test(S.src)) return;
	say('key', {key, down: true});
	clearTimeout(pluck);
	pluck = setTimeout(() => say('key', {key, down: false}), 160);
}

function openRow(nth) {
	const p = patterns[nth], box = make('div', {className: 'steps'}), back = make('button', {onclick: undo}, 'Undo');
	openSheet({
		role: 'group', label: p.name, kids: [box, make('div', {}, back, make('button', {onclick: () => closeSheet(true)}, 'Close'))],
		words: [full(p.name.replace(/,.*/, '')), p.notes ? '{Tap} a note to make it a rest, or a dot to add a note. Drag a note up or down to change its pitch.' : '{Tap} a step to change it. An x plays a beat. A dot is a rest.'],
		closed(back) {
			row = null;
			if (back) focus(patterns[nth]?.buttons[0]);
		},
	});
	row = {nth, box, back, buttons: []};
	refillRow();
	focus(row.buttons[0]);
}
export function refillRow() {
	const p = row && patterns[row.nth];
	if (row && !p) closeSheet();
	if (p) {
		const at = row.buttons.indexOf(document.activeElement);
		row.buttons = p.steps.map((_, i) => stepButton(p, i, true));
		row.box.replaceChildren(...row.buttons);
		row.back.hidden = !canUndo();
		oneStop(row.box, row.buttons);
		focus(row.buttons[at]);
	}
	showStep(playing, true);
}

export function showStep(now, again) {
	if (now === playing && !again) return;
	for (const {buttons} of row ? [...patterns, row] : patterns) {
		const n = buttons.length;
		buttons[(playing % n + n) % n].classList.remove('now');
		if (now >= 0) buttons[now % n].classList.add('now');
	}
	playing = now;
}
