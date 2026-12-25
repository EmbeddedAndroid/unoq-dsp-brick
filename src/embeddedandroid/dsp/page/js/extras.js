// Under the words of the page: what only some programs have.
import {$, act, code, labelled, large, looks, make, many, row, S} from './page.js';
import {LABELS, NOUN, WORK} from './words.js';
import {BLOCK_US, say} from './link.js';
import {blue} from './lamps.js';
import {knobLines, notice} from './code.js';
import {did, tell, voice} from './voice.js';
import {dragging, knobSlider} from './hands.js';
import {point} from './rule.js';
import {setShape, take, tool} from './stage.js';
import {size} from './layout.js';
import {grow, pair} from './seeds.js';
import {ink, sheet} from './rail.js';
import {piano, songButtons} from './music.js';
import {learns, lessons} from './learn.js';

const SCISSORS = '<svg viewBox="0 0 24 24"><circle cx="6" cy="17.5" r="2.8"/><circle cx="18" cy="17.5" r="2.8"/><path d="M7.6 15.2L16.5 3.5M16.4 15.2L7.5 3.5"/></svg>';
const SHAPES = {
	Heart: '00111000111000111110111110011111111111000111111111000001111111000000011111000000000111000000000001000000',
	Guitar: '0000000000000' + '0111100011110' + '1111111111111'.repeat(4) + '0111100011110' + '0000000000000',
	'Restore all lamps': '1'.repeat(104),
};
export let beats = null;
let skipped = false;

export const extrasAgain = () => skipped && extras();
export function extras() {
	skipped = dragging; // it may be one of these
	if (dragging) return;
	const box = $('extras'), src = S.src, seeds = many();
	box.textContent = '';
	beats = null;
	if (!seeds && /finger\.hit/.test(src) && /\blamp\(/.test(src)) box.append(scissors());
	const inside = src.slice(code().from, code().to), said = knobLines(src);
	const rest = Object.keys(S.knobs).filter((k) => !/^(chosen|teach|whistle)$/.test(k) && !RegExp(`\\b${k}\\b`).test(inside));
	if (rest.length) box.append(make('div', {className: 'knobs'}, ...rest.map((name) => knob(name, said[name]?.say || ''))));
	if (S.world === 'flame') box.append(...race());
	looks.toggle('learns', learns());
	if (learns()) box.append(...lessons()); else if (/song\./.test(src)) box.append(songButtons());
	$('keys').textContent = '';
	if (/piano\./.test(src)) (large() ? box : $('keys')).append(piano()); // where the code comes before the rest, the words ask for keys that nobody sees
	if (seeds) {
		if (large()) box.append(make('div', {id: 'pair'}));
		box.append(labelled('mix', grow, {className: S.likes.length > 1 ? 'act big' : 'act'}, LABELS[['any', 'vary', 'mix'][S.likes.length]]));
		pair();
	}
	if (S.world !== 'flame' && S.runner === 'linux') box.append(...race());
	showBusy();
	size();
}

function knob(name, says) {
	const e = make('span', {className: 'move knob', tabIndex: 0, role: 'slider'}, make('u', {}, name), make('i', {className: 'way'}), make('i', {className: 'value'}));
	knobSlider(e, name, says);
	notice(e, (is) => point(is ? name : null, e));
	return e;
}

export function cutting(is) {
	if (tool === 'cut' && !is) did('cut'); // after the whole shape, not after the first line
	take(is ? 'cut' : 'hit');
	extras();
	voice();
}
function scissors() {
	const cuts = tool === 'cut', b = labelled(cuts ? 'play' : 'cut', () => cutting(!cuts), {className: 'act tool', innerHTML: cuts ? '' : SCISSORS}, '');
	b.append(LABELS[cuts ? 'play' : 'cut']);
	if (!cuts && !S.off.size) return row(b);
	return row(b, ...Object.entries(SHAPES).map(([name, lamps]) => act(name, () => {
		setShape(lamps);
		extras();
	})));
}

// The beats of the DSP and of Linux
function race() {
	beats = new Beats();
	const lane = (name, k) => make('div', {className: 'lane'}, make('b', {}, name), beats.words[k]);
	const b = labelled('busy', () => {
		if (!S.up) return;
		S.busy = !S.busy;
		showBusy();
		say('busy', {on: S.busy});
		did('busy');
		if (S.busy && S.runner === 'linux') tell(...WORK.late(NOUN[S.world] || 'program')); else if (S.busy) tell('All four CPU cores are overloaded.', 'The test runs for 20 seconds. Compare the two rows: the more a mark leans, the later that frame was. Which row stays straight?');
	}, {id: 'busy'});
	const linux = S.runner === 'linux', what = NOUN[S.world] || 'program';
	return [make('div', {className: 'ruler'}, lane(`${linux ? 'Linux' : 'DSP'} with your ${what}`, 0), lane('Linux with a simple clock', 1), beats.canvas), make('p', {}, 'Both have to draw a frame every 20 milliseconds. Each mark stands for the latest of five frames. A straight mark was on time.'), b];
}
export function showBusy() {
	Object.assign($('busy') || {}, {textContent: LABELS[S.busy ? 'idle' : 'busy'], ariaPressed: !!S.busy});
}

// A stroke is the worst of 5 beats: the foot is where it should be, the head where it was, 20 ms from foot to foot.
class Beats {
	canvas = make('canvas', {id: 'beats', role: 'img', ariaLabel: 'The last timing errors of the DSP and of Linux'});
	words = [make('span'), make('span')];
	marks = [];
	count = 0;
	late = [0, 0];

	add({late, linux}) {
		this.late = [Math.max(this.late[0], late), Math.max(this.late[1], linux)];
		if (++this.count % 5) return;
		this.marks.push(this.late);
		this.late = [0, 0];
		if (this.count % 10 === 0) this.draw();
	}

	draw() {
		const {canvas, words} = this, [g, w, h] = sheet(canvas), max = w / 24 | 0 || 1, step = w / max, marks = this.marks = this.marks.slice(-max);
		Object.assign(g, {lineWidth: 3, lineCap: 'round'});
		for (const k of [0, 1]) {
			for (const real of [0, 1]) { // first where it should be
				g.strokeStyle = !real ? ink(canvas, '--line') : k ? ink(canvas, '--ink') : blue(5);
				g.beginPath();
				marks.forEach((mark, i) => {
					const x = (i + max - marks.length + 0.25) * step;
					g.moveTo(x, (k + 1) * h / 2 - 12);
					g.lineTo(x + Math.min(mark[k] / BLOCK_US, 1) * step * real, k * h / 2 + 28);
				});
				g.stroke();
			}
			const worst = Math.max(0, ...marks.map((mark) => mark[k])) / 1000;
			const says = `wrong by up to ${worst.toFixed(worst < 10 ? 1 : 0)} ms`;
			if (words[k].textContent !== says) words[k].textContent = says;
		}
	}
}
