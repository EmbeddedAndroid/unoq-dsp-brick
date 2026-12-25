// The lamps: playing them, cutting them out, and the arrow keys.
import {$, clamp, isFinger, keys, labelled, looks, many, on, plain, S} from './page.js';
import {SIGNS} from './words.js';
import {COLS, drop, ROWS, LAMPS, often, say} from './link.js';
import {Print} from './lamps.js';
import {did, forget, isDone, noDsp, pointAt, tell} from './voice.js';
import {cutting} from './extras.js';
import {mistake} from './run.js';
import {ties, tie} from './ties.js';
import {closeSheet} from './choose.js';
import {noSinging} from './music.js';
import {like} from './seeds.js';
import {drawn, learns} from './learn.js';
import {touched} from './board.js';

export const print = new Print($('print'), true);
export let finger = null;
export let last = {x: 6, y: 3}; // where the last press started
export let tool = 'hit'; // or the scissors: 'cut'
const skin = $('skin');
let hand = null; // the finger that plays: a second one takes over
let at = {x: 6, y: 3}, picture = 0, keyed = false; // where the arrow keys are, and if they are in use
const WHISTLE = 7; // its column
let wipes = null;
export const cuts = {}; // of each program

export const mark = () => keyed ? at : null;
export const seedMark = () => keyed ? picture : null;

export function newWorld() {
	S.likes = [];
	S.me = {x: 6, y: S.world === 'flame' ? 5 : 3};
	take('hit');
	forget();
	pointAt(null);
	tie(null);
	closeSheet();
	noSinging();
	skin.ariaLabel = many() ? 'Nine pictures. Move with the arrow keys. Press Enter or Space to select a picture.' : '13 columns and 8 rows of LEDs. Move with the arrow keys. Press Enter or Space to play an LED.';
}
export function take(which) {
	tool = which;
	looks.toggle('cutting', print.holes = which === 'cut');
	print.renew();
}

// Above the lamps: that they are here to be played, not on the board
const played = new Set(); // since the page was opened
let signed = '';
export function sign() {
	const cuts = tool === 'cut', works = S.up && mistake?.kind !== 'ask' && !noDsp() && !S.begins, [do_, board] = SIGNS[S.world] || SIGNS[/\bfinger\./.test(S.src) ? 'drum' : 'none'];
	const text = !works ? '' : plain(cuts ? SIGNS.cut : `${do_} ${board || SIGNS.board}`);
	$('pulse').toggleAttribute('hidden', !works || cuts || played.has(S.world) || !/\bfinger\.|\bmany\b/.test(S.src));
	if (signed === text) return;
	signed = text;
	$('sign').replaceChildren(text, ...cuts ? [' ', labelled('play', () => cutting(false))] : []);
	$('sign').title = text;
}
function starts() {
	if (played.has(S.world)) return;
	played.add(S.world);
	sign();
}

function touch(where, down, send = say) {
	if (send === say) drop('touch');
	send('touch', {x: +where.x.toFixed(2), y: +where.y.toFixed(2), down});
}
const near = (where) => ({x: Math.round(where.x), y: Math.round(where.y)});

function press(where) {
	starts();
	finger = where;
	wipes = null;
	if (tool === 'cut') return cut(where);
	last = where;
	S.me = near(where);
	touch(where, true);
	if (S.up) touched();
	if (S.world === 'song') setTimeout(rubs, 600);
	if (/flame|song|learn/.test(S.world)) return;
	did('hit');
	// Time to look and to hear before the next step
	const {world} = S, soon = (what, ms) => isDone(what) || setTimeout(() => S.world === world && did(what), ms);
	if (isDone('knob')) soon('heard', 1200);
	if (S.pace < 0.02) soon('slow', 8000);
}
function rubs() {
	if (!finger || Math.round(finger.x) !== WHISTLE || !S.knobs.whistle?.[0]) return;
	did('rub');
	tell('The whistle is gone.', '{who} filters it out while you hold this column. Release it to hear the difference.');
}
function move(where) {
	finger = where;
	if (tool === 'cut') return cut(where);
	last = where;
	touch(where, true, often);
}
function lift() {
	if (finger) {
		if (tool === 'hit') touch(finger, false);
		if (S.world === 'flame') did('feed');
		if (S.world === 'learn') did('draw');
		if (learns()) drawn();
		if (S.world === 'song') forget();
	}
	finger = hand = null;
	ties();
}

// To compare two programs. The others play on by themselves.
export function tapAgain(where = last) {
	if (!/finger\.hit/.test(S.src) || learns()) return;
	touch(where, true);
	touch(where, false);
}

function cut(where) {
	const {x, y} = near(where), i = y * COLS + x;
	wipes ??= !S.off.has(i);
	if (S.off.has(i) === wipes) return;
	if (wipes) S.off.add(i); else S.off.delete(i);
	shape();
}
function shape() {
	print.renew();
	const lamps = cuts[S.world] = Array.from({length: LAMPS}, (_, i) => S.off.has(i) ? '0' : '1').join('');
	often('shape', {lamps});
}
export const cutOut = (lamps) => new Set([...lamps].flatMap((is, i) => is === '0' ? [i] : []));
export function cutAgain() {
	if (!cuts[S.world]?.includes('0')) return;
	S.off = cutOut(cuts[S.world]);
	shape();
}
export function setShape(lamps) {
	S.off = cutOut(lamps);
	shape();
	did('cut');
	setTimeout(tapAgain, 60, {x: 6, y: 3});
}

on(skin, 'pointerdown', (e) => {
	if (e.button) return;
	keyed = false;
	const where = print.at(e.clientX, e.clientY, !many());
	if (!where) return;
	if (many()) {
		picture = where.n;
		starts();
		return like(picture);
	}
	lift();
	hand = e.pointerId;
	skin.setPointerCapture(hand);
	press(where);
	tie(null);
});
on(skin, 'pointermove', (e) => {
	if (many() || !print.p || (finger && e.pointerId !== hand)) return;
	const where = print.at(e.clientX, e.clientY, true), me = near(where);
	if (finger) move(where);
	else if (!isFinger(e) && tool === 'hit' && (me.x !== S.me.x || me.y !== S.me.y)) S.me = me;
	else return;
	ties();
});
on(skin, 'pointerup pointercancel', (e) => e.pointerId === hand && lift());
on(skin, 'blur', () => {
	keyed = false;
	lift();
});
on(skin, 'focus', () => {
	keyed = skin.matches(':focus-visible');
	ties();
});
keys(skin, {ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1], Enter: null}, (way) => {
	keyed = true;
	if (many()) {
		if (!way) return like(picture);
		picture = (picture + way[0] + way[1] * 3 + 9) % 9;
	} else if (!way) press(at);
	else {
		at = S.me = {x: clamp(at.x + way[0], 0, COLS - 1), y: clamp(at.y + way[1], 0, ROWS - 1)};
		if (finger) move(at);
	}
	if (way) $('live').textContent = many() ? `Picture ${picture + 1}` : `Column ${at.x + 1}, row ${at.y + 1}`;
	ties();
});
on(skin, 'keyup', (e) => (e.key === 'Enter' || e.key === ' ') && lift());
