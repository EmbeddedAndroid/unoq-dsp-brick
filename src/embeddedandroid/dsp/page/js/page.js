// What all parts of the page share.
import {region} from './code.js';
import {LABELS} from './words.js';

export const S = {
	worlds: [], world: '', original: '', knobs: {}, busy: false, held: false, song: null, // as the server says
	src: '', // the program on the page
	off: new Set(), // lamps that are cut out
	me: {x: 6, y: 3}, // the lamp that the rule is about
	likes: [], // chosen pictures of Seeds
	pace: 1, place: 0, // how fast, and where the lever stands
	up: false, stale: '', // the connection, and why no frames come
	live: false, // the song is a microphone
	runner: '', khz: 0, // who runs the program: 'dsp' or 'linux', and the clock of the DSP
	here: null, silent: false, outputs: [], output: null, monitor: null, address: '', // the board shows this page itself and cannot be heard, where it can play, where it plays, if its monitor accepts sound, and where a phone finds it
	begins: null, since: 0, // what the board does between "Allow" and the first program, and when that began
	name: 'This app', version: '', app: '', bye: '', shut: '', // its name, the version of the brick, which start of it this is, what it said when it stopped, and why it wants no page
};

// A browser that keeps nothing for this page throws, and one that is full too. Then it is forgotten with the page.
export const store = (() => {
	const quiet = (go) => (...a) => { try { go(...a); } catch { /* full */ } return true; };
	try { return new Proxy(localStorage, {get: (all, k) => all.getItem(k) ?? undefined, set: quiet((all, k, v) => all.setItem(k, v)), deleteProperty: quiet((all, k) => all.removeItem(k))}); } catch { return {}; }
})();
export const $ = (id) => document.getElementById(id), $$ = (what) => [...document.querySelectorAll(what)], root = document.documentElement, looks = document.body.classList;
export const on = (e, events, go, how) => { for (const name of events.split(' ')) e.addEventListener(name, go, how); };
export function make(tag, props, ...kids) {
	const e = Object.assign(document.createElement(tag), props);
	e.append(...kids);
	return e;
}
export const act = (textContent, onclick, more) => make('button', {className: 'act', textContent, onclick, ...more});
// A button of LABELS, that a text can press too
export function labelled(id, onclick, more, text = LABELS[id]) {
	const b = act(text, onclick, more);
	b.dataset.act = id;
	return b;
}
// A line to type in, with a button. go(what was typed)
export function question(props, label, go) {
	const input = make('input', props), form = make('form', {className: 'name'}, input, act(label));
	form.onsubmit = (e) => {
		e.preventDefault();
		go(input.value || input.placeholder);
	};
	return form;
}
// {p: 1} sets --p for CSS
export const vars = (e, all) => { for (const name in all) e.style.setProperty('--' + name, all[name]); };
export const row = (...kids) => make('div', {className: 'row'}, ...kids);

// by: {ArrowUp: 1, Enter: 2} calls go(1) or go(2). Space is like Enter.
export function keys(e, by, go) {
	on(e, 'keydown', (k) => {
		const key = k.key === ' ' ? 'Enter' : k.key;
		if (!(key in by)) return;
		k.preventDefault();
		if (key !== 'Enter' || !k.repeat) go(by[key]);
	});
}
// What cannot say what it is counts as a mouse
export const isFinger = (e) => /touch|pen/.test(e.pointerType);
// {Tap} in a text is what this hand does, {who} runs the program, {DSP words} are there only while the DSP does, and {mouse words} only for a mouse
const HANDS = {Tap: ['Click', 'Tap'], tap: ['click', 'tap'], hand: ['the mouse', 'your finger']};
const linux = () => S.runner === 'linux';
let finger = +matchMedia('(pointer: coarse)').matches;
export const plain = (text) => text.replace(/( ?)\{(DSP|mouse) ([^}]*)\}/g, (_, gap, when, words) => (when === 'DSP' ? linux() : finger) ? '' : gap + words)
	.replace(/\{(Tap|tap|hand|who)\}/g, (_, word) => word === 'who' ? linux() ? 'Linux' : 'The DSP' : HANDS[word][finger]);
export function newHand(e) {
	if (+isFinger(e) === finger) return false;
	finger = +isFinger(e);
	return true;
}
export const rect = (e) => e.getBoundingClientRect(), clock = () => performance.now();
export const focus = (e) => e?.focus({preventScroll: true});
export const clamp = (v, low, high) => Math.min(Math.max(v, low), high);
export const splice = (text, from, to, more) => text.slice(0, from) + more + text.slice(to);
export const full = (says) => says ? says[0].toUpperCase() + says.slice(1) + (/[.?!]$/.test(says) ? '' : '.') : '';

// The part of the program that is large on the page. What is drawn counts from its start.
export const code = () => region(S.src) || {from: 0, to: S.src.length};
export const abs = (at) => at + code().from;
// The lines "case 3: return ...;"
export const pictures = () => [...S.src.slice(code().from, code().to).matchAll(/^([ \t]*case (\d+): return )(.*);[ \t]*$/gm)].map((m) => {
	const from = abs(m.index + m[1].length);
	return {n: +m[2], from, to: from + m[3].length, code: m[3]};
});
export const chosen = () => S.likes.flatMap((n) => pictures().filter((l) => l.n === n));
export const many = () => /\bmany\s*\(/.test(S.src) && pictures().length > 1;

export const large = () => innerWidth > 899 && innerHeight > 819;
export const captions = () => many() && large();
