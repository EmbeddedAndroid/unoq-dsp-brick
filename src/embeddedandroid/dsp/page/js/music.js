// For programs with music: a piano, a music file, the own voice.
import {$, act, clamp, keys, labelled, make, on, row, S, vars} from './page.js';
import {say, send} from './link.js';
import {duck, RATE} from './sound.js';
import {noteName} from './code.js';
import {extras} from './extras.js';
import {moveKnob, oneStop} from './hands.js';
import {remember} from './run.js';
import {did, forget, tell} from './voice.js';
import {LABELS} from './words.js';

const FIRST = 60, WHITE = [0, 2, 4, 5, 7, 9, 11], LETTERS = 'awsedftgyhujkolp';
let tones = [], down = null;

function press(key) {
	if (key === down) return;
	if (down) {
		say('key', {key: +down.dataset.k, down: false});
		down.classList.remove('down');
	}
	down = key;
	if (!key) return;
	say('key', {key: +key.dataset.k, down: true});
	key.classList.add('down');
	did('piano');
}
const lift = () => press(null);

export function piano() {
	lift();
	const box = make('div', {className: 'piano', role: 'group', ariaLabel: 'Piano'});
	let whites = 0;
	tones = Array.from({length: innerWidth > 899 ? 17 : 13}, (_, i) => {
		const key = FIRST + i, white = WHITE.includes(key % 12), b = make('button', {className: white ? 'white' : 'black', ariaLabel: `Play ${noteName(key)}`});
		b.dataset.k = key;
		vars(b, {i: white ? whites++ : whites});
		if (key % 12 === 0) b.append(noteName(key));
		keys(b, {Enter: 1}, () => press(b));
		on(b, 'keyup blur', lift);
		return b;
	});
	box.append(...tones);
	vars(box, {n: whites});
	oneStop(box, tones);

	const slide = (e) => {
		const key = tones.find((b) => b === document.elementFromPoint(e.clientX, e.clientY));
		if (key) press(key);
	};
	box.onpointerdown = (e) => {
		e.preventDefault();
		box.setPointerCapture(e.pointerId);
		slide(e);
		box.onpointermove = slide;
	};
	on(box, 'pointerup pointercancel', () => {
		box.onpointermove = null;
		lift();
	});
	return box;
}

on(window, 'keydown', (e) => {
	const key = tones[LETTERS.indexOf(e.key.toLowerCase())];
	if (key?.isConnected && !e.repeat && !e.ctrlKey && !e.metaKey && !e.altKey && !e.target.closest('input, .cm-editor')) press(key);
});
on(window, 'blur', lift);
on(window, 'keyup', (e) => down && down === tones[LETTERS.indexOf(e.key.toLowerCase())] && lift());

const SECONDS = 300, PIECE = 32768;
let recorder = null, sending = false;

// A music file: the board has it, or the connection broke before that
export function arrived(is) {
	if (sending && !is) tell('Your music did not reach the board.', 'Wait until the board is connected again, then select the file once more.');
	sending = false;
}
export const noSinging = () => recorder && Object.assign(recorder, {unwanted: true}).stop();

export function songButtons() {
	const file = make('input', {type: 'file', accept: 'audio/*', hidden: true, onchange: () => load(file.files[0])});
	if (S.song) return row(act(`Stop ${S.song.replace(/\.\w+$/, '')}`, () => say('song', {})), file);
	const buttons = row(labelled('file', () => file.click()), file);
	if (S.knobs.whistle) buttons.prepend(whistleButton());
	// The microphone works only at 127.0.0.1: with the board on USB.
	if (navigator.mediaDevices) buttons.append(labelled(recorder ? 'stop' : 'record', sing));
	return buttons;
}

// A steady tone, to filter it out. It ends by itself.
let silence;
const whistles = () => S.knobs.whistle?.[0] > 0;
function whistleButton() {
	const b = labelled('whistle', () => {
		const on = !whistles();
		clearTimeout(silence);
		if (on) silence = setTimeout(quiet, 40000); else forget();
		whistle(on ? 0.06 : 0);
		if (on) did('whistle');
	}, {id: 'whistle'});
	showWhistle(b);
	return b;
}
const quiet = () => whistles() && whistle(0);
function whistle(loud) {
	moveKnob('whistle', loud);
	remember('whistle');
	showWhistle();
}
export function showWhistle(b = $('whistle')) {
	Object.assign(b || {}, {textContent: LABELS[whistles() ? 'quiet' : 'whistle'], ariaPressed: whistles()});
}

async function load(file) {
	if (!file) return;
	tell('Loading your music.', `Your browser is decoding ${file.name}.`);
	let all;
	sending = true;
	try {
		all = await new OfflineAudioContext(1, 1, RATE).decodeAudioData(await file.arrayBuffer());
	} catch {
		sending = false;
		return tell('Your browser cannot decode this file.', 'Try an MP3, WAV, OGG or M4A file.');
	}
	if (!sending) return;
	const samples = new Int16Array(Math.min(all.length, SECONDS * RATE)), channels = all.numberOfChannels;
	for (let c = 0; c < channels; c++) {
		const from = all.getChannelData(c);
		for (let i = 0; i < samples.length; i++) samples[i] += clamp(from[i], -1, 1) * 32767 / channels;
	}
	say('song', {name: file.name, samples: samples.length});
	for (let i = 0; i < samples.length; i += PIECE) send(samples.subarray(i, i + PIECE));
}

async function sing() {
	if (recorder) return recorder.stop();
	let mic;
	try {
		mic = await navigator.mediaDevices.getUserMedia({audio: {echoCancellation: false, noiseSuppression: false}});
	} catch {
		return tell('The microphone is not available.', 'Allow your browser to use it, or select a file instead: _file_');
	}
	const parts = [], mine = recorder = new MediaRecorder(mic);
	mine.ondataavailable = (e) => parts.push(e.data);
	mine.onstop = () => {
		for (const track of mic.getTracks()) track.stop();
		recorder = null;
		duck(false);
		extras();
		if (!mine.unwanted) load(new File(parts, 'your recording'));
	};
	mine.start();
	duck(true);
	setTimeout(() => mine.state === 'recording' && mine.stop(), 10000);
	tell('Speak or sing now.', 'You can record up to 10 seconds. {who} then plays it through the same filter as the music. _stop_');
	extras();
}

on(window, 'dragover', (e) => e.preventDefault());
on(window, 'drop', (e) => {
	e.preventDefault();
	if (/song\./.test(S.src)) load(e.dataTransfer.files[0]);
});
