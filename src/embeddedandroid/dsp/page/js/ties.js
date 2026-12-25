// The thin lines between a word and what it moves.
import {$, $$, code, large, many, rect, S} from './page.js';
import {COLS, inside, ROWS} from './link.js';
import {aim} from './words.js';
import {finger, last, mark, print, seedMark} from './stage.js';
import {editor} from './write.js';

const SVG = 'http://www.w3.org/2000/svg';
let tied = null; // {info, el, name}
let shapes = [];

export function tie(name, el) {
	tied = name && el ? {info: aim(S.world, name), el, name} : null;
	ties();
}

function add(tag, cls, props) {
	const e = document.createElementNS(SVG, tag);
	for (const [k, v] of Object.entries({class: cls, ...props})) e.setAttribute(k, v);
	shapes.push(e);
}
const path = (cls, d, props) => add('path', cls, {d, ...props});
const ring = ({x, y}, r, cls) => add('circle', cls, {cx: x, cy: y, r: print.p * r});

// The neighbours that this rule asks
const SIDES = {left: [-1, 0], right: [1, 0], up: [0, -1], down: [0, 1]};
const sides = () => Object.keys(SIDES).filter((n) => RegExp(`\\b${n}\\b`).test(S.src.slice(code().from, code().to))).map((n) => SIDES[n]);

export function ties() {
	if (!print.p) return;
	shapes = [];
	if (many()) seedShapes(); else lampShapes();
	// Paper under each line, to see it in front of light
	const under = shapes.map((e) => {
		const copy = e.cloneNode();
		copy.setAttribute('class', 'under');
		return copy;
	});
	$('ties').replaceChildren(...under, ...shapes);
}

function seedShapes() {
	const p = print.p, gap = 5, l = p * 2.2, at = seedMark();
	for (const n of S.likes) {
		const a = print.spot(-0.5, -0.5, n), w = 13 * p + 2 * gap, h = 8 * p + 2 * gap;
		path('corner', `M${a.x - gap} ${a.y - gap + l}v${-l}h${l}m${w - 2 * l} 0h${l}v${l}m0 ${h - 2 * l}v${l}h${-l}m${2 * l - w} 0h${-l}v${-l}`);
	}
	if (at === null) return;
	const c = print.spot(-1, -1, at);
	add('rect', 'ring', {x: c.x, y: c.y, width: p * 14, height: p * 9, rx: p * 0.5});
}

function lampShapes() {
	if (mark()) ring(print.spot(mark().x, mark().y), 0.62, 'mark');
	if (finger) ring(print.spot(finger.x, finger.y), 0.8, 'mark');
	if (editor?.whole) return;
	if (tied) return tiedShapes();
	// Nobody points at a word: from "me", best where it starts a line of code
	const left = rect($('rule')).left, all = $$('#rule .live[data-name=me]');
	const me = all.find((e) => rect(e).left - left < 4) || all[0], at = print.spot(S.me.x, S.me.y);
	if (!me || finger || S.stale) return;
	ring(at, 0.55, 'ring soft');
	wire(me, at, 'thread soft');
}

function tiedShapes() {
	const {info, el, name} = tied, bottom = ROWS - 0.35;
	if (info.at || info.sides) return neighbours(info.at || sides(), el);
	if (info.springs) return springs(el);
	if (info.cols || info.hz) {
		const column = info.hz && Math.log2(S.knobs[name][0] / 94) / 0.505 - 1, [a, b] = info.cols || [column, column];
		bracket(el, print.spot(a - 0.45, bottom), print.spot(b + 0.45, bottom), 6);
	} else if (info.axis === 'x') bracket(el, print.spot(0, bottom), print.spot(COLS - 1, bottom), 0);
	else if (info.axis === 'y') {
		const a = print.spot(-0.65, 0), b = print.spot(-0.65, ROWS - 1);
		path('ring', `M${a.x} ${a.y}V${b.y}`);
		thread(el, b, 0);
	} else if (info.finger) {
		const at = print.spot(last.x, last.y);
		ring(at, 0.8, 'mark');
		thread(el, at, print.p * 0.8);
	} else if (info.time || info.trace) {
		const b = rect($(info.time ? 'time' : 'trace')), y = b.top + b.height / 2;
		if (large()) thread(el, {x: b.left + b.width / 2, y}, info.time ? 8 : 4); else margin(el, y, innerWidth > innerHeight ? b.right : b.left);
	}
}
function bracket(el, a, b, high) {
	path('ring', `M${a.x} ${a.y - high}v${high}H${b.x}v${-high}`);
	thread(el, {x: (a.x + b.x) / 2, y: a.y}, 0);
}

function neighbours(places, el) {
	const {x, y} = S.me, me = print.spot(x, y), p = print.p;
	if (places.length > 1 || places[0]?.some(Boolean)) ring(me, 0.55, 'ring soft');
	for (const [dx, dy] of places) {
		if (!inside(x + dx, y + dy)) continue;
		const at = print.spot(x + dx, y + dy);
		ring(at, 0.5, 'ring');
		link(el, at);
		if (tied.info.sides) path('thread', `M${me.x + dx * p * 0.5} ${me.y + dy * p * 0.5}L${at.x - dx * p * 0.5} ${at.y - dy * p * 0.5}`);
	}
}

function springs(el) {
	const {x, y} = S.me, me = print.spot(x, y), long = print.p * 0.05, wide = print.p * 0.09;
	ring(me, 0.5, 'ring');
	link(el, me);
	for (const [dx, dy] of sides()) {
		for (let i = 0; i < 3 && inside(x + dx * (i + 1), y + dy * (i + 1)); i++) {
			const a = print.spot(x + dx * (i + 0.3), y + dy * (i + 0.3));
			const turns = [0, wide, -wide, wide, -wide, wide, -wide, wide, 0].map((side, k) => `${a.x + dx * long * k + dy * side} ${a.y + dy * long * k + dx * side}`);
			path('thread', 'M' + turns.join('L'), {opacity: 1 - i * 0.3});
		}
	}
}

const link = (el, at) => large() ? thread(el, at, print.p * 0.5) : wire(el, at, 'thread');

function thread(el, to, away, cls = 'thread') {
	const b = rect(el);
	if (!b.width || b.top > innerHeight) return;
	if (!large() && cls === 'thread') return wire(el, to, cls); // not through the text
	const x = b.left + b.width / 2, below = b.top > to.y, y = below ? b.top + b.height * 0.2 : b.bottom - b.height * 0.2, end = to.y + (below ? away : -away);
	path(cls, `M${x} ${y}C${x} ${(y * 2 + end) / 3} ${to.x} ${(y + end * 2) / 3} ${to.x} ${end}`);
}

// Up beside the text, to something over or beside it
function margin(el, y, end) {
	const b = rect(el), x = rect($('rule')).left - (innerWidth > innerHeight ? 12 : 9), r = 7, s = end > x ? r : -r;
	path('thread', `M${b.left + b.width / 2} ${b.top + 5}V${b.top + 1}q0 -4 -4 -4H${x + r}q${-r} 0 ${-r} ${-r}V${y + r}q0 ${-r} ${s} ${-r}H${end}`);
}

// Around the text: along the gap over the line, up the margin, between the lamps
function wire(el, to, cls) {
	const p = print.p, small = !large(), flat = small && innerWidth > innerHeight;
	const b = rect(el), left = rect($('rule')).left, first = b.left - left < 4;
	if (!first && !small) return thread(el, to, p * 0.55, cls);
	const y = first ? b.top + b.height / 2 : b.top - 3, x = left - (small ? flat ? 12 : 9 : 16), corner = small ? 7 : 12;
	const start = first ? `M${left - 4} ${y}` : `M${b.left + b.width / 2} ${b.top + 5}V${y + 4}q0 -4 -4 -4`;
	if (flat) {
		const row = to.y + p / 2, r = Math.min(corner, Math.abs(row - y) / 2), s = row < y ? -r : r;
		path(cls, `${start}H${x + r}q${-r} 0 ${-r} ${s}V${row - s}q0 ${s} ${-r} ${s}H${to.x + p * 0.2}`);
	} else {
		const row = print.spot(0, ROWS - 0.5).y + (small ? 6 : 11), column = to.x - p / 2, r = Math.min(corner, (column - x) / 2);
		if (y < row + 2 * r) return; // the word is behind the lamps
		path(cls, `${start}H${x + r}q${-r} 0 ${-r} ${-r}V${row + r}q0 ${-r} ${r} ${-r}H${column - r}q${r} 0 ${r} ${-r}V${to.y + p * 0.2}`);
	}
}
