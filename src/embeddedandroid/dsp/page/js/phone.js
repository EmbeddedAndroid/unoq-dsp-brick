// Where the sound plays: on the board itself (its monitor, a USB or Bluetooth speaker), or on a phone.
import {$, act, looks, make, on, S} from './page.js';
import {muted} from './sound.js';
import {say} from './link.js';
import {qr} from './qr.js';
import {closeSheet, openSheet} from './choose.js';
import {KEEP, MONITOR} from './words.js';
import {tell} from './voice.js';

export function showMute() {
	Object.assign($('mute'), {ariaPressed: muted(), ariaLabel: S.here ? 'Select the audio output' : muted() ? 'Turn the sound on' : 'Turn the sound off'});
}

// Another computer can be at 127.0.0.1 too, over USB. Linux on an ARM processor is the board.
async function onBoard() {
	const about = await navigator.userAgentData?.getHighEntropyValues(['architecture']).catch(() => null);
	if (!about) return /^(localhost|127\.)/.test(location.hostname) && /Linux (aarch64|arm)/.test(navigator.userAgent); // Firefox
	return about.platform === 'Linux' && about.architecture === 'arm';
}
let known = false, open = false, lock = null, loud = 1;
// Until this is known the page plays nothing, or the board would play twice
onBoard().then((here) => {
	S.here = here;
	looks.toggle('here', here);
	if (known) settle();
	else showMute();
});
export function board(m) {
	known = true;
	loud = m.loud ?? loud;
	Object.assign(S, {khz: m.khz, address: m.address, outputs: m.outputs, output: m.output, monitor: m.monitor});
	settle();
	if (open) showSound();
}
export function output({name, lost, ...m}) {
	loud = m.loud ?? loud;
	S.output = name;
	settle();
	if (open) {
		if (!name) say('sounds');
		showSound();
	}
	if (lost && S.here) tell('The speaker was disconnected.', 'Select another audio output with the speaker icon at the top of this page.');
}
export function keeps({on}) {
	S.keep = on;
	if (open) showSound();
}
function settle() {
	S.silent = S.here && !S.output;
	if (S.here) say('pairs');
	showMute();
	awake();
}
// The sound of a monitor goes when its screen goes dark
async function awake() {
	const wants = S.here && S.output === 'display' && !document.hidden;
	if (wants && !lock) {
		lock = await navigator.wakeLock?.request('screen').catch(() => null);
		lock?.addEventListener('release', () => { lock = null; });
	} else if (!wants) lock?.release();
}
on(document, 'visibilitychange', awake);

function picture(rows) {
	const n = rows.length, path = rows.flatMap((row, y) => row.map((on, x) => on ? `M${x} ${y}h1v1h-1z` : '')).join('');
	return make('div', {className: 'qr', role: 'img', ariaLabel: 'The address of this page as a QR code', innerHTML: `<svg viewBox="-4 -4 ${n + 8} ${n + 8}"><path d="${path}"/></svg>`});
}
// On another computer or a phone the page plays the sound itself
export function showSound() {
	if (!known) return; // before Start nobody knows where it can play
	if (!open) say('sounds'); // a speaker may have come since
	const choose = (name, text) => act(text, () => say('output', {name}), {ariaPressed: S.output === name});
	const range = make('input', {type: 'range', min: 0, max: 1, step: 0.05, value: loud, ariaLabel: 'How loud', oninput: () => { loud = +range.value; }, onchange: () => S.output && say('output', {name: S.output, loud})});
	const code = S.address && qr(S.address), plays = S.outputs.map(([name, text]) => choose(name, text));
	openSheet({
		role: 'group', label: 'Select the audio output', closed: (back) => { open = false; if (back) $('mute').focus(); },
		words: ['Select an audio output', MONITOR[S.monitor]],
		kids: [
			...plays.length || S.output ? [make('div', {}, ...plays, choose(null, 'No sound from the board')), make('label', {}, 'Quiet ', range, ' loud')] : [],
			...S.output ? [make('div', {}, act('Play a test sound', () => say('test_sound')),
				act(KEEP, () => say('keep_playing', {on: !S.keep}), {ariaPressed: !!S.keep}))] : [],
			make('div', {className: 'phone'}, ...code ? [picture(code)] : [], make('p', {}, S.address ? `To listen on your phone, scan this code or open ${S.address}. Your phone and your board must be on the same network.`
				: 'To listen on your phone, connect the board to your Wi-Fi network and run the App again. Then open this page on your phone.')),
			make('div', {}, act('Close', () => closeSheet(true)))],
	});
	open = true;
}
