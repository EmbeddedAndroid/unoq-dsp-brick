// What moves a number: a drag, the arrow keys, a screen reader.
import {clamp, clock, full, isFinger, keys, on, rect, S, vars} from './page.js';
import {often} from './link.js';
import {knobLines, neat, nudge, scale} from './code.js';
import {put, remember, setKnob} from './run.js';
import {did, pointAt} from './voice.js';
import {drawAgain} from './rule.js';
import {closeList} from './choose.js';
import {extrasAgain} from './extras.js';

export let dragging = false;
let dropped = -1e4;
export const justDropped = () => clock() - dropped < 300; // what lies under the mouse now is chance

// A press is a drag after 4 pixels, else a tap. move: {start(), by(pixels), end(), vertical}
export function grab(press, e, move, host = e, tap = () => e.focus()) {
	if (press.button) return;
	press.preventDefault();
	host.setPointerCapture(press.pointerId);
	const ends = new AbortController(), how = {signal: ends.signal};
	let moves = false, at = press;
	on(host, 'pointermove', (p) => {
		at = p;
		const way = move.vertical ? press.clientY - p.clientY : p.clientX - press.clientX;
		if (!moves) {
			if (Math.abs(way) < 4) return;
			moves = dragging = true;
			e.classList.add('held');
			closeList();
			move.start();
		}
		move.by(way);
	}, how);
	on(host, 'pointerup pointercancel lostpointercapture', () => {
		ends.abort();
		if (!moves) return tap(press);
		dragging = false;
		dropped = clock();
		e.classList.remove('held');
		move.end();
		drawAgain();
		extrasAgain();
		if (isFinger(press) || !e.contains(document.elementFromPoint(at.clientX, at.clientY))) setTimeout(pointAt, isFinger(press) ? 1500 : 0, null); // not every browser says that it left
	}, how);
}

// get() gives {now, text, shown, low, high, place}
export function slider(e, get, move, name, touch = move) {
	e.tell = () => {
		const v = get(), shown = e.querySelector('.value');
		Object.assign(e, {ariaValueNow: v.now, ariaValueText: v.text, ariaValueMin: v.low ?? null, ariaValueMax: v.high ?? null});
		vars(e, {at: v.place ?? 0.5});
		if (shown) shown.textContent = v.shown;
	};
	e.ariaLabel = name;
	e.tell();
	on(e, 'pointerdown', (p) => grab(p, e, touch, e, touch.tap));
	keys(e, {ArrowRight: 4, ArrowUp: 4, ArrowLeft: -4, ArrowDown: -4, PageUp: 40, PageDown: -40, Home: -1e4, End: 1e4}, (by) => {
		if (Math.abs(by) < 1e4 || get().low !== undefined) once(move, by);
	});
}
export function once(move, pixels) {
	closeList();
	move.start();
	move.by(pixels, true);
	move.end();
}

// base(): where the places of the token count from
export function numberMove(t, base, changed, done) {
	let start;
	return {
		start() { start = parseFloat(t.text); },
		by(way, key) {
			const text = nudge(t, start, way, key);
			put(base() + t.from, base() + t.from + t.text.length, text, 0);
			t.text = text;
			changed?.();
		},
		end() {
			remember('at' + t.from);
			did('num');
			done?.();
		},
	};
}

export function moveKnob(name, value) {
	setKnob(name, value);
	if (S.knobs[name]) often('knob', {name, value: S.knobs[name][0]});
}
// wide: how many pixels from the lowest to the highest value
export function knobMove(name, wide = 300) {
	let from;
	return {
		start() { from = scale(S.knobs[name]).to(S.knobs[name][0]); },
		by(way) {
			moveKnob(name, scale(S.knobs[name]).from(clamp(from + way / wide, 0, 1)));
			pointAt([`${name} ${neat(S.knobs[name][0])}`, full(knobLines(S.src)[name]?.say)]);
		},
		end() {
			remember(name);
			did(name === 'rain' ? 'rain' : 'knob');
		},
	};
}
export function knobSlider(e, name, says) {
	const line = e.querySelector('.way'), touch = line && {
		start() { Object.assign(this, knobMove(name, line.offsetWidth)).start(); },
		tap(p) {
			const b = rect(line), move = knobMove(name, b.width);
			e.focus();
			move.start();
			if (p.clientX > b.left - 12) move.by(p.clientX - b.left - scale(S.knobs[name]).to(S.knobs[name][0]) * b.width);
			move.end();
		},
	};
	e.dataset.knob = name;
	slider(e, () => {
		const knob = S.knobs[name], [now, , low, high] = knob;
		return {now, low, high, shown: neat(now), text: `${neat(now)}. ${full(says)}`, place: scale(knob).to(now)};
	}, knobMove(name), name, touch || undefined);
}

// One tab stop for a row of buttons, and arrow keys
export function oneStop(box, buttons) {
	const stop = (b) => { for (const other of buttons) other.tabIndex = other === b ? 0 : -1; };
	stop(buttons[0]);
	for (const b of buttons) on(b, 'focus', () => stop(b));
	keys(box, {ArrowRight: 1, ArrowLeft: -1, Home: -1e3, End: 1e3}, (by) => buttons[clamp(buttons.indexOf(document.activeElement) + by, 0, buttons.length - 1)].focus());
}
