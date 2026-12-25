// For a program that learns: what it remembers of A, B and C, how the lamps vote, and the microphone.
import {act, clamp, clock, labelled, make, row, S, vars} from './page.js';
import {LABELS} from './words.js';
import {closeSheet, openSheet} from './choose.js';
import {COLS, LAMPS, ROWS, say, send} from './link.js';
import {Print} from './lamps.js';
import {newest} from './board.js';
import {did, forget, isDone, tell} from './voice.js';

const LETTERS = ['A', 'B', 'C'], GAP = 22;
let print = null, cards = [], says = null, taught = 0, answered = 0, ear = null;
export const wrongs = new Float32Array(500); // the last 10 seconds
export let seen = 0;
const watched = (f, name) => f.probes.find((p) => p.name === name)?.values[31] || 0;
export const learns = () => !!S.knobs.teach && /\bmany\s*\(/.test(S.src);

export function lessons() {
	const canvas = make('canvas'), box = make('div', {className: 'lessons'}, canvas);
	print = new Print(canvas);
	cards = LETTERS.map((letter, i) => {
		const vote = make('i', {role: 'meter', ariaLabel: `How well it matches ${letter}`, ariaValueMin: 0, ariaValueMax: 1}), count = make('span');
		const card = make('div', {}, vote, labelled(letter.toLowerCase(), () => teach(i + 1)), count);
		box.append(card);
		return {card, vote, count};
	});
	new ResizeObserver(() => {
		const p = (box.clientWidth - 2 * GAP) / 3 / COLS;
		if (p <= 0) return;
		vars(box, {high: ROWS * p + 'px'});
		print.size(box.clientWidth, ROWS * p, p, LETTERS.map((_, i) => ({x: i * (COLS * p + GAP), y: 0})), GAP / 2);
	}).observe(box);
	const buttons = row(labelled('clear', () => {
		if (teach(5)) tell('The drawing is cleared.', 'Draw something new. Your examples are still there.');
	}), labelled('forget', sure));
	// The microphone works only at 127.0.0.1: with the board on USB.
	if (navigator.mediaDevices) buttons.prepend(labelled(S.song ? 'deaf' : 'listen', listen));
	return [make('p', {className: 'small'}, 'What the program has learned:'), box, buttons];
}
function sure() {
	if (!known()) return;
	openSheet({
		role: 'group', label: LABELS.forget, words: ['Forget all examples?', 'The program has to learn A, B and C again from the start.'], closed() {},
		kids: [make('div', {}, act('Forget them', () => {
			closeSheet();
			if (teach(4)) tell('All examples are gone.', 'Draw a shape, then assign it to A, B or C.');
		}), act('Keep them', () => closeSheet(true)))],
	});
}
export const repaint = () => print?.renew();
const known = () => cards.filter(({count}) => count.textContent).length;

export function drawn() {
	const free = LETTERS.find((_, i) => cards[i] && !cards[i].count.textContent);
	if (known() === 1) tell('Is this a new shape?', `When your drawing is finished, {tap} _${free.toLowerCase()}_.`);
}
function teach(what) {
	if (!S.up || S.held) return false; // the page says so already
	if (what < 4 && !newest?.led.some(Boolean)) return tell('Start with an example.', 'Draw something on this screen, then select its letter.');
	taught = clock();
	say('knob', {name: 'teach', value: what, press: true});
	if (what > 3) return true;
	const more = known() + !cards[what - 1].count.textContent;
	did(more > 1 ? 'other' : 'first');
	tell(`Added as an example of ${LETTERS[what - 1]}.`, more === 1 ? 'The small picture shows what the DSP has learned so far.'
		: isDone('ask') ? 'The bar above each letter shows how well your drawing matches it.'
			: 'The DSP is practicing. The falling line below the LEDs means that its mistakes are getting smaller.');
}

export function onLesson(f) {
	wrongs[seen++ % wrongs.length] = watched(f, 'wrong');
	if (!f.many || !print) return;
	print.show(f.many.subarray(0, 3 * LAMPS));
	const notes = f.many.subarray(3 * LAMPS), was = says;
	says = notes.subarray(3 * COLS, 3 * COLS + 4).findIndex(Boolean);
	const votes = LETTERS.map((_, i) => watched(f, `votes[${i}]`));
	cards.forEach(({card, vote, count}, i) => {
		const has = notes.subarray(i * COLS, (i + 1) * COLS).filter(Boolean).length;
		vote.ariaValueNow = clamp(votes[i], 0, 1).toFixed(2);
		vars(vote, {vote: vote.ariaValueNow});
		card.classList.toggle('says', says === i + 1);
		count.textContent = has ? has < 6 ? `${has} example${has > 1 ? 's' : ''}` : `last ${has} examples` : '';
	});
	if (answered && clock() - answered > 8000) { // time to read it
		answered = 0;
		forget();
	}
	if (says === was || was === null || (says >= 0 && clock() - taught < 600)) return; // it says what it was told
	answered = says < 0 ? 0 : clock();
	if (says < 0) return known() > 1 && !S.live ? tell('The DSP is watching you draw.', 'It takes a guess when you pause for a second.') : forget();
	if (known() > 1) did(S.live ? 'word' : 'ask', true);
	const [best, next] = votes.map((vote, i) => ({letter: LETTERS[i], vote})).sort((a, b) => b.vote - a.vote);
	if (says && next.vote > best.vote * 0.8) tell(`Is it ${best.letter} or ${next.letter}?`, 'Both match almost equally well. Select the right letter, and the DSP learns from it.');
	else if (says) tell(`The DSP thinks this is ${LETTERS[says - 1]}.`, 'Is that wrong? Select the right letter, and it learns from the mistake.');
	else tell('The DSP is not sure.', 'No letter matches closely enough. Select the right letter to teach the DSP.');
}

async function listen() {
	if (S.song) return say('song', {});
	deafen();
	const sound = new AudioContext(), mine = ear = {sound};
	try {
		const mic = mine.mic = await navigator.mediaDevices.getUserMedia({audio: true});
		if (ear !== mine) return hush(mine); // too late
		await sound.audioWorklet.addModule(new URL('ear.js', import.meta.url));
		const node = new AudioWorkletNode(sound, 'ear');
		node.port.onmessage = ({data}) => send(data);
		sound.createMediaStreamSource(mic).connect(node).connect(sound.destination);
		if (ear === mine) say('song', {name: 'the microphone', live: true});
	} catch {
		if (ear !== mine) return;
		deafen();
		tell('The microphone is not available.', 'Allow your browser to use it, then try again: _listen_');
	}
}
function hush({sound, mic}) {
	if (sound.state !== 'closed') sound.close();
	for (const track of mic?.getTracks() || []) track.stop();
}
export function deafen() {
	if (ear) hush(ear);
	ear = null;
}
