// The sound of the DSP: played, and kept to be drawn.
import {S, store} from './page.js';

const AHEAD = 0.07;

export const RATE = 48000;
// The lowest and the highest sample of each ms, for half a second
export const past = new Float32Array(1000);
export let written = 0, loud = 0; // values, and up to the last that was not silence
let ctx, out, at = 0, quiet = store.quiet === '1';

export function wake() {
	if (S.here !== false) return;
	if (!ctx) {
		ctx = new AudioContext({sampleRate: RATE});
		// No program gets past it.
		const limit = new DynamicsCompressorNode(ctx, {threshold: -8, knee: 4, ratio: 20, attack: 0.002, release: 0.12});
		out = new GainNode(ctx, {gain: quiet ? 0 : 0.8});
		out.connect(limit).connect(ctx.destination);
	}
	if (ctx.state !== 'running') ctx.resume();
}

export const plays = () => ctx?.state === 'running' && !quiet && S.here === false;
export const muted = () => S.here ? S.silent : quiet;
export function mute(on) {
	quiet = on;
	store.quiet = on ? '1' : '0';
	duck(false);
}
// Silent while the microphone listens
export function duck(on) { out?.gain.setTargetAtTime(on || quiet ? 0 : 0.8, ctx.currentTime, 0.01); }

// Returns in how many ms it is heard
export function play(samples) {
	const n = samples.length, data = Float32Array.from(samples, (v) => v / 32768);
	for (let ms = 0; ms < n; ms += 48) {
		let low = ms, high = ms;
		for (let i = ms; i < ms + 48; i++) {
			if (data[i] < data[low]) low = i;
			if (data[i] > data[high]) high = i;
		}
		for (const i of low < high ? [low, high] : [high, low]) {
			past[written++ % past.length] = data[i];
			if (data[i]) loud = written;
		}
	}
	if (!plays()) return 0; // the board plays it itself, or nobody wants it there
	const buffer = ctx.createBuffer(1, n, RATE);
	buffer.copyToChannel(data, 0);
	const now = ctx.currentTime;
	if (at < now + 0.004 || at > now + 0.3) at = now + AHEAD;
	const source = new AudioBufferSourceNode(ctx, {buffer});
	source.connect(out);
	source.start(at);
	at += n / RATE;
	return (at - now) * 1000;
}
