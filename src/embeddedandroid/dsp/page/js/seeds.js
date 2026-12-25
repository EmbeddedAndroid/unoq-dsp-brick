// Seeds: two lines of C have children. Numbers change, parts swap places.
import {$, captions, chosen, clamp, make, pictures, S, splice} from './page.js';
import {tokens} from './code.js';
import {extras} from './extras.js';
import {moveKnob} from './hands.js';
import {draw, drawPicture, redraw} from './rule.js';
import {remember, run} from './run.js';
import {ties} from './ties.js';
import {did, tell} from './voice.js';

const chance = Math.random, any = (list) => list[chance() * list.length | 0];
const WHOLE = '<<|>>|[%^&|]'; // beside these, C wants whole numbers

const KNOWN = {
	TAU: 2 * Math.PI, wave: (v) => 0.5 + 0.5 * Math.sin(v * 2 * Math.PI), glow: (x, y, a, b, s) => Math.max(0, 1 - ((x - a) ** 2 + (y - b) ** 2) / (s * s)),
	hypotf: Math.hypot, sinf: Math.sin, cosf: Math.cos, fabsf: Math.abs, atan2f: Math.atan2, fmaxf: Math.max, fminf: Math.min, sqrtf: Math.sqrt,
	clamp, mix: (a, b, p) => a + (b - a) * p,
	speckle(x, y) {
		let h = Math.imul(x, 374761393) + Math.imul(y, 668265263);
		h = Math.imul(h ^ h >>> 13, 1274126177);
		return ((h ^ h >>> 16) & 0xffff) / 65536;
	},
};
// About how a line looks at five times, to throw away dull children.
// The browser runs this text: only these names, numbers and signs may be in it.
function taste(line) {
	const fits = {ws: /./, num: /./, op: /[-+*/%(),<>=!&|^?:]/, kw: /^(int|float)$/, id: RegExp(`^(${Object.keys(KNOWN).join('|')}|[xytn])$`)};
	for (const {k, text} of tokens(line)) if (!fits[k]?.test(text)) throw Error(text);
	const js = line.replace(/\(int\)/g, '~~').replace(/\(float\)/g, '+').replace(/\b([\d.]+)f\b/g, '$1'), look = [];
	const light = new Function('x', 'y', 't', 'n', ...Object.keys(KNOWN), `return ${js}`);
	for (const t of [1.3, 2.1, 3.7, 40.9, 301.3]) for (let i = 0; i < 104; i++) look.push(clamp(light(i % 13, i / 13 | 0, t, 0, ...Object.values(KNOWN)), 0, 1) || 0);
	return look;
}
const apart = (a, b) => a.reduce((sum, v, i) => sum + Math.abs(v - b[i]), 0) / a.length;
const dull = (look) => [0, 1, 2, 3, 4].some((i) => {
	const one = look.slice(i * 104, i * 104 + 104), middle = one.reduce((sum, v) => sum + v, 0) / 104;
	return middle < 0.07 || middle > 0.8 || apart(one, one.map(() => middle)) < 0.08;
});

// What stays one thing wherever it goes: a name, a call, brackets
function parts(line) {
	const list = tokens(line).filter((t) => t.k !== 'ws'), open = [], found = [];
	list.forEach((t, i) => {
		if (t.k === 'id' && list[i + 1]?.text !== '(') found.push(t);
		if (t.text === '(') open.push(list[i - 1]?.k === 'id' ? list[i - 1] : t);
		if (t.text === ')' && list[i - 1].k === 'kw') open.pop(); // (int)
		else if (t.text === ')') found.push({from: open.pop().from, to: t.to});
	});
	return found.filter((p) => !RegExp(`(${WHOLE})\\s*$`).test(line.slice(0, p.from)) && !RegExp(`^\\s*(${WHOLE})`).test(line.slice(p.to)));
}
function bracket(line) {
	let flat = line;
	while (/\(/.test(flat)) flat = flat.replace(/\([^()]*\)/g, '');
	return /[^\w\s.*]/.test(flat) ? `(${line})` : line;
}
function newNumber(line) {
	const t = any(tokens(line).filter((t) => t.k === 'num')), whole = RegExp(WHOLE).test(line);
	if (!t) return line;
	const v = whole && !t.text.includes('.') ? 2 + (chance() * 5 | 0) : +(parseFloat(t.text) * any([0.4, 0.6, 1.5, 1.8, 2.5])).toPrecision(2);
	return splice(line, t.from, t.to, String(v));
}
function child(a, b) {
	const way = chance();
	let line = a;
	if (b && way < 0.35) line = any([`${bracket(a)} * ${bracket(b)}`, `fmaxf(${a}, ${b})`, `fabsf(${bracket(a)} - ${bracket(b)})`]);
	else if (b && way < 0.8) {
		const to = any(parts(a)), from = any(parts(b));
		if (to && from) line = splice(a, to.from, to.to, b.slice(from.from, from.to));
	}
	return b && way < 0.55 ? line : newNumber(newNumber(line));
}

function sow(parents, count) {
	const known = parents.map(taste), found = [];
	for (let tries = 0; found.length < count && tries < 4000; tries++) {
		const line = child(...chance() < 0.5 ? parents : [...parents].reverse());
		if (line.length > 66) continue;
		const look = taste(line), lively = apart(look.slice(0, 104), look.slice(208, 312));
		if (dull(look) || (lively < 0.05 && tries < 2000) || known.some((k) => apart(k, look) < 0.09)) continue;
		known.push(look);
		found.push(line);
	}
	return found;
}

let sown = false; // the next tap begins a new choice

export function like(n) {
	if (sown) S.likes = [];
	sown = false;
	S.likes = S.likes.includes(n) ? S.likes.filter((m) => m !== n) : [...S.likes, n].slice(-2);
	if (S.likes.length) moveKnob('chosen', S.likes.at(-1));
	if (S.likes.length === 2) did('like');
	if (captions()) ties(); else draw();
	extras();
}

export function grow() {
	const all = pictures(), wanted = S.likes.length ? 1 : 2;
	while (S.likes.length < wanted) S.likes = [...new Set([...S.likes, chance() * 9 | 0])];
	let children;
	try {
		children = sow(chosen().map((l) => l.code), all.length - S.likes.length);
	} catch {
		return tell('This code cannot be mixed.', 'Select other pictures, or change the numbers in the code yourself.');
	}
	for (const l of all.reverse()) {
		if (!S.likes.includes(l.n) && children.length) S.src = splice(S.src, l.from, l.to, children.pop());
	}
	sown = true;
	remember();
	did('like');
	did('sow');
	redraw();
	run();
}

// The chosen lines, if there is room for them
export function pair() {
	$('pair')?.replaceChildren(...chosen().flatMap((l, i) => i ? [make('p', {}, 'and'), drawPicture(l)] : drawPicture(l)));
}
