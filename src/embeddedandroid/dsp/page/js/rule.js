// The rule, drawn, and what is said about it.
import {$, $$, abs, act, captions, chosen, code, focus, full, keys, large, looks, make, many, on, pictures, S, vars} from './page.js';
import {knobLines, lineOf, lineStart, neat, render, scale, tokens} from './code.js';
import {aim, allNames, RULE} from './words.js';
import {canCompare, canUndo, comparing, fails, mistake, onWay, put, remember} from './run.js';
import {pointAt, pointed, voice} from './voice.js';
import {dragging, justDropped, knobSlider, numberMove, slider} from './hands.js';
import {tie, ties} from './ties.js';
import {fit} from './layout.js';
import {pattern, refillRow, showChosen, showList, startPatterns} from './choose.js';
import {pair} from './seeds.js';
import {edit, editor, open} from './write.js';

let skipped = false, late, lateNow = false, shown = null;

const ui = () => ({world: S.world, knobs: S.knobs, slider: movable, pick: showList, pattern, point, mistakeNote});

export function point(name, el) {
	if (name && justDropped()) return;
	const knob = S.knobs[name], about = name && (knob ? knobLines(S.src)[name]?.say : aim(S.world, name).say);
	tie(about ? name : null, el);
	pointAt(about ? [knob ? `${name} ${neat(knob[0])}` : name, full(about)] : null);
}

function movable(e, t, name, about) {
	if (S.knobs[t.text]) return knobSlider(e, t.text, about);
	const write = () => edit(abs(t.from), abs(t.to));
	let moved = false;
	slider(e, () => ({now: parseFloat(t.text), text: t.text}), numberMove(t, () => code().from, () => {
		moved = true;
		e.textContent = t.text;
		e.tell();
		ties();
	}, redraw), name);
	on(e, 'pointerdown', () => { moved = false; });
	on(e, 'click', () => moved || write());
	keys(e, {Enter: 1}, write);
}

export function draw() {
	if (editor) return;
	skipped = dragging;
	if (dragging) return;
	const box = $('rule'), {from, to} = code(), under = captions(), now = document.activeElement;
	if (now?.closest('#rule, #captions')) now.blur(); // Firefox does not say so when it takes it away
	looks.toggle('seeds', many());
	looks.toggle('captions', under);
	$('captions').textContent = box.textContent = '';
	startPatterns();
	if (!many()) render(box, S.src, from, to, {...ui(), mistake});
	else if (under) {
		$('captions').append(...pictures().map(drawPicture));
		for (const e of $$('#captions :is([tabindex], button)')) e.tabIndex = -1; // the chosen ones stand on the right too
	}
	else if (!large()) box.append(...(S.likes.length ? chosen() : pictures().filter((l) => l.n === (S.knobs.chosen?.[0] ?? 0))).map(drawPicture));
	if (mistake && !/refused|ask/.test(mistake.kind) && outside(mistake.line)) box.append(mistakeNote(mistake));
	pair();
	fit();
	refillRow();
	showWay();
}
export function drawAgain() { if (skipped) redraw(); }

export function drawPicture(l) {
	const cap = make('div', {className: 'cap'});
	render(cap, S.src, l.from, l.to, {...ui(), base: code().from, title: `picture ${l.n + 1}`});
	if (mistake?.line === lineOf(S.src, l.from)) cap.append(mistakeNote(mistake));
	return cap;
}

export function redraw() {
	if (editor) return;
	const all = () => $$(':is(#rule, #captions, #pair) :is([tabindex], button):not(.mistake *)');
	const i = all().indexOf(document.activeElement);
	draw();
	if (i >= 0) focus(all()[i]);
}

// The next thing to move, for the keyboard. at: a place in the file
export function focusNear(at) {
	const far = (e) => Math.abs(abs(+e.dataset.from) - at), stops = $$('#rule [data-from]').filter((e) => e.tabIndex === 0);
	focus(stops.sort((a, b) => far(a) - far(b))[0]);
}

export function beads() {
	for (const [name, knob] of Object.entries(S.knobs)) vars($('rule'), {['at-' + name]: scale(knob).to(knob[0])});
	for (const e of $$('[data-knob]')) if (S.knobs[e.dataset.knob]) e.tell();
}

function sentence() {
	const lines = S.src.slice(code().from, code().to), rows = lines.match(/;[ \t]*(\/\/.*)?$/gm)?.length || 0;
	if (S.song && !S.live && /\bsong\./.test(S.src) && !/\bsong\./.test(lines)) return 'Your own music plays in place of the music from these lines.';
	const some = rows === 1 ? 'this line' : `these ${['', '', 'two ', 'three ', 'four ', 'five ', 'six '][rows] ?? rows + ' '}lines`;
	const [, first, kind] = /^\/\/\s*((?:(\w+):)?.+)/.exec(S.src) || []; // a copy of Drum begins with "Drum:"
	const text = RULE[kind?.toLowerCase()] || first || 'This code makes what you see and hear.';
	return text.replace('these three lines', some).replace(/^These three lines( \w+)/, (_, does) => full(some).slice(0, -1) + does + (rows === 1 ? 's' : ''));
}
// 48,000 or 50 times a second, and less in slow motion
const often = (words) => words.replace(/48,000|50(?= times)/, (is) => {
	const n = (is === '50' || !/\bsound\s*\(/.test(S.src) ? 50 : 48000) * S.pace;
	return n < 1 ? n.toFixed(1) : Math.round(n).toLocaleString('en');
});
export function rate() {
	const box = $('rulesays');
	box.classList.toggle('word', !!pointed);
	if (pointed) return box.replaceChildren(make('b', {}, pointed[0]), ' ' + pointed[1]);
	box.textContent = !S.up ? S.bye ? 'This code is not running now.' : 'Waiting for the board.' : /refused|ask/.test(mistake?.kind) ? 'This code is not running yet.' : fails() ? 'The last working version is running, not this one.'
		: !lateNow ? often(sentence())
			: 'The board is compiling this code.';
}

// Quick changes are not worth a word.
export function showWay() {
	const way = onWay();
	$('code').classList.toggle('works', way);
	clearTimeout(late);
	if (!way) lateNow = false; else if (!lateNow) late = setTimeout(() => { lateNow = true; rate(); }, 300);
	rate();
	showChosen();
	if (mistake !== shown) {
		shown = mistake;
		if (editor) editor.wrong(mistake); else redraw();
		fit();
	}
	showButtons();
	voice();
}
function showButtons() {
	if (comparing()) return; // the button must stay under the finger
	const other = S.src !== S.original, whole = !!editor?.whole;
	$('undo').hidden = !canUndo();
	$('again').hidden = !other;
	$('keep').hidden = !other || fails();
	$('before').hidden = !canCompare();
	$('done').hidden = !editor || whole;
	Object.assign($('whole'), {textContent: whole ? 'Show main lines' : 'Show full code', ariaExpanded: whole});
}

const outside = (line) => line === null || line < lineOf(S.src, code().from) || line > lineOf(S.src, code().to);
// As people count the lines they see
export function lineName(line) {
	const picture = pictures().find((l) => lineOf(S.src, l.from) === line);
	if (editor?.whole) return `line ${line}`;
	if (outside(line)) return `line ${line} in the full code`;
	return many() && picture ? `the code of picture ${picture.n + 1}` : `line ${line - lineOf(S.src, code().from) + 1}`;
}

export function mistakeNote({text, line}) {
	const box = make('div', {}, make('b', {}, text.replace(/, or add the #include.*/, '.')),
		' ');
	const wrong = /(?<=')\w+(?=' is not known)|(?<=no function ')\w+/.exec(text)?.[0], right = wrong && nearest(wrong);
	if (right) box.append(act(`Replace it with ${right}`, () => {
		const from = lineStart(S.src, line), old = S.src.slice(from).split('\n')[0];
		put(from, from + old.length, old.replace(RegExp(`\\b${wrong}\\b`, 'g'), right), 0);
		remember();
		redraw();
		focusNear(from + old.indexOf(wrong));
	}));
	if (line && outside(line) && !editor?.whole) box.append(act(`Show line ${line}`, () => open(line)));
	return make('div', {className: 'mistake'}, box);
}

// What it is called in Arduino, and in C for float
const FLOAT = {max: 'fmaxf', min: 'fminf', abs: 'fabsf', constrain: 'clamp', ...Object.fromEntries(['sin', 'cos', 'tan', 'sqrt', 'pow', 'exp', 'log', 'floor', 'ceil', 'round'].map((f) => [f, f + 'f']))};
const letters = (word) => [...word].sort().join('');
function nearest(wrong) {
	if (Object.hasOwn(FLOAT, wrong)) return FLOAT[wrong];
	const words = tokens(S.src).filter((t) => t.k === 'id' || t.k === 'kw').map((t) => t.text);
	const [far, word] = [...words, ...allNames].filter((w) => w !== wrong).map((w) => [apart(w, wrong), w]).sort((a, b) => a[0] - b[0])[0];
	if (wrong.length < 3 && letters(wrong) !== letters(word)) return null; // any short name is near
	return far <= Math.max(1, wrong.length / 3) ? word : null;
}
// How many letters are wrong, missing, too many, or have changed places with the next one
function apart(a, b) {
	const d = [...a, ''].map((_, i) => [i]);
	for (let i = 0; i <= a.length; i++) for (let j = 1; j <= b.length; j++) {
		const swap = i > 1 && j > 1 && a[i - 1] === b[j - 2] && a[i - 2] === b[j - 1];
		d[i][j] = !i ? j : Math.min(d[i - 1][j] + 1, d[i][j - 1] + 1, d[i - 1][j - 1] + (a[i - 1] !== b[j - 1]), swap ? d[i - 2][j - 2] + 1 : 99);
	}
	return d[a.length][b.length];
}
