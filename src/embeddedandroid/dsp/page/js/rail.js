// Under the lamps: the trace, the time lever, and the ring that holds the DSP.
import {$, clamp, clock, focus, keys, on, rect, root, S, vars} from './page.js';
import {often, say} from './link.js';
import {loud, past, written} from './sound.js';
import {blue} from './lamps.js';
import {notice} from './code.js';
import {newest} from './board.js';
import {closeSheet} from './choose.js';
import {seen, wrongs} from './learn.js';
import {rate} from './rule.js';
import {isDone, pointAt, SEEN, tell, unsee, voice} from './voice.js';

const SLOWEST = 300, line = $('line'), time = $('time'), seal = $('seal');
let flat = ''; // a straight line that is drawn already
let met = false; // sound and light run at the same speed
let pressed = 0;

export function sheet(canvas) {
	const s = Math.min(devicePixelRatio, 2), w = canvas.clientWidth, h = canvas.clientHeight, g = canvas.getContext('2d');
	const width = Math.round(w * s), height = Math.round(h * s);
	if (canvas.width !== width || canvas.height !== height) Object.assign(canvas, {width, height});
	g.setTransform(s, 0, 0, s, 0, 0);
	g.clearRect(0, 0, w, h);
	return [g, w, h];
}
// To ask for a colour makes the browser compute the whole page: once for each look is enough
const inks = {};
export const ink = (canvas, name) => inks[[name, root.dataset.theme, root.dataset.runner]] ??= getComputedStyle(root).getPropertyValue(name);

function curve(canvas, colour, wide, points, high) {
	const [g, w, h] = sheet(canvas);
	Object.assign(g, {strokeStyle: colour, lineWidth: wide, lineJoin: 'round'});
	g.beginPath();
	for (let i = 0; i <= points; i++) g.lineTo(i / points * w, high(i, h));
	g.stroke();
}
// Always half a second of sound: in slow motion the waves in it are long.
export function drawTrace(canvas, sounds) {
	const n = past.length, now = written - loud < n && sounds ? '' : [sounds, canvas.clientWidth, root.dataset.theme].join();
	if (now && now === flat) return;
	flat = now;
	if (!sounds || !written) return curve(canvas, ink(canvas, '--faint'), 1, 1, (_, h) => h / 2);
	curve(canvas, blue(5), clamp(canvas.clientWidth / 400, 1, 1.5), n - 1, (i, h) => h / 2 - past[(written + i) % n] * (h / 2 - 2));
}
// How wrong it was in the last ten seconds: 0 is at the bottom, 1 at the top.
export function drawWrong(canvas) {
	const n = wrongs.length;
	flat = '';
	curve(canvas, blue(5), 1.5, n - 1, (i, h) => h - 2 - Math.min(wrongs[(seen + i) % n], 1) * (h - 6));
	const g = canvas.getContext('2d');
	Object.assign(g, {font: '15px Recursive', textAlign: 'right', fillStyle: ink(canvas, '--soft'), strokeStyle: ink(canvas, '--paper'), lineWidth: 6});
	g.strokeText('mistakes in practice', canvas.clientWidth, 14);
	g.fillText('mistakes in practice', canvas.clientWidth, 14);
}
export function drawProbe(canvas, values) {
	const low = Math.min(...values), span = Math.max(...values) - low || 1;
	curve(canvas, blue(5), 2, 31, (i, h) => h - 3 - (values[i] - low) / span * (h - 6));
}

const toPace = (p) => SLOWEST ** -p;
export const toPlace = (pace) => -Math.log(pace) / Math.log(SLOWEST);
// How many times slower the lights run than the sound, and where the lever makes them equal
const lights = () => +(/(\d+) \* play\.pace/.exec(S.src)?.[1] || 0);
const notch = () => lights() && toPlace(1 / lights());

export function setPace(to, theirs) {
	const place = clamp(to, 0, 1);
	S.place = !theirs && notch() && Math.abs(place - notch()) < 0.02 ? notch() : place;
	S.pace = toPace(S.place);
	if (!theirs) often('pace', {value: S.pace});
	paceWords();
}

export function paceWords() {
	rate();
	const slower = 1 / S.pace, times = Math.round(slower), meets = !!lights() && times === lights();
	const words = times === 1 && S.place < 0.02 ? 'normal speed' : `${slower < 9.5 ? slower.toFixed(1).replace('.0', '') : times} times slower`;
	$('pace').textContent = words;
	time.ariaValueNow = times;
	time.ariaValueText = words + (meets ? '. The light and the sound have the same speed.' : '');
	if (meets !== met) {
		met = meets;
		if (met && isDone('slow')) tell(...SEEN); else unsee();
		voice();
	}
	const place = notch() || 1, fast = $('fast'), far = $('far');
	far.textContent = notch() ? 'Same speed as the LEDs' : `${SLOWEST} times slower`;
	vars(line, {p: S.place, n: place});
	const [from, to] = under(time.querySelector('b'), S.place);
	fast.style.visibility = from > fast.offsetWidth + 14 ? '' : 'hidden';
	far.style.visibility = to + 14 < under(far, place)[0] ? '' : 'hidden';
}
// A label stands under its place, but not over the edge.
function under(label, place) {
	const width = line.clientWidth, half = label.offsetWidth / 2, x = place * width, at = clamp(x, half, width - half);
	vars(label, {by: at - x + 'px'});
	return [at - half, at + half];
}

let from;
export const leverMove = {
	start() { from = S.place; },
	by(way) { setPace(from + way / line.clientWidth); },
	end() {},
};
const lever = (e) => {
	const b = rect(line);
	setPace((e.clientX - b.left) / b.width);
};
on(line, 'pointerdown', (e) => {
	if (e.button) return;
	line.setPointerCapture(e.pointerId);
	root.classList.add('dragging');
	closeSheet(); // the next thing
	if (!e.target.closest('#time')) lever(e);
	line.onpointermove = lever;
	focus(time);
});
on(line, 'pointerup pointercancel', () => {
	line.onpointermove = null;
	root.classList.remove('dragging');
});
keys(time, {ArrowRight: 0.02, ArrowUp: 0.02, ArrowLeft: -0.02, ArrowDown: -0.02, PageUp: 0.1, PageDown: -0.1, Home: -1, End: 1}, (by) => {
	const sticks = notch() && Math.abs(by) < 0.05 && Math.abs(S.place + by - notch()) < 0.02;
	setPace(S.place + by * (sticks ? 2 : 1)); // to get away from the notch
});

export const normalSpeed = () => setPace(0);
$('fast').onclick = normalSpeed;
$('far').onclick = () => setPace(notch() || 1);
for (const end of [$('fast'), $('far')]) on(end, 'pointerdown', (e) => e.stopPropagation());

function hold(on) {
	S.held = on;
	say('hold', {on});
	showHeld();
}
export function showHeld() {
	seal.ariaPressed = !!S.held;
	seal.querySelector('span').textContent = S.held ? 'Resume' : 'Pause';
	seal.ariaLabel = S.held ? 'Resume the program' : 'Pause the program';
	voice();
}
on(seal, 'pointerdown', (e) => {
	if (e.button) return;
	seal.setPointerCapture(e.pointerId);
	pressed = S.held ? 0 : clock();
	hold(!S.held);
});
on(seal, 'pointerup', () => {
	if (pressed && clock() - pressed > 350) hold(false); // a short tap keeps it
});
keys(seal, {Enter: 1}, () => hold(!S.held));
notice(seal, (is) => pointAt(is ? [S.runner === 'linux' ? 'Linux' : 'DSP', `Your code needs ${((newest?.us || 0) / 1000).toFixed(1)} of the 20 milliseconds between two pictures.`] : null),
	() => seal.matches(':focus-visible'));
