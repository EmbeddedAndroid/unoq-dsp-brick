// The WebSocket to the board, and what is in a frame.
export const ME = Math.random().toString(36).slice(2, 8);
export const COLS = 13, ROWS = 8, LAMPS = 104, BLOCK_US = 20000;
export const inside = (x, y) => x >= 0 && x < COLS && y >= 0 && y < ROWS;

let ws, wait = 300;
const later = {};

function frame(buffer) {
	const d = new DataView(buffer), n = d.getUint8(26) * d.getUint16(24, true), end = 984 + 2 * n;
	if (d.getUint32(16, true) !== 0x31594c50) return null;
	return {
		us: d.getUint32(4, true), linux: d.getUint32(12, true), late: Math.abs(d.getInt32(36, true)), step: d.getUint32(28, true),
		led: new Uint8Array(buffer, 40, LAMPS),
		probes: Array.from({length: d.getUint8(27)}, (_, i) =>
			({name: String.fromCharCode(...new Uint8Array(buffer, 144 + 12 * i, 12)).replace(/\0.*/, ''), values: new Float32Array(buffer, 216 + 128 * i, 32)})),
		sound: n ? new Int16Array(buffer, 984, n) : null,
		many: buffer.byteLength >= end + LAMPS ? new Uint8Array(buffer, end) : null,
	};
}

// The sound of the board stops when the last page is gone. A computer is there as long as this connection is open. A phone keeps it open
// in its sleep, so it says that it is there: once a second, as an answer to a picture, and only while somebody sees or hears it.
const PHONE = matchMedia('(hover: none) and (pointer: coarse)').matches;
let signed = 0, me = '';
export function here(used) {
	if (!PHONE || !used || performance.now() - signed < 1000) return;
	signed = performance.now();
	say('here');
}
export function leave() {
	if (!ws) return;
	if (me) navigator.sendBeacon(`/dsp/bye/${me}`); // Safari throws away what a page that closes puts into its socket
	say('leave');
	ws.close(1000);
}
addEventListener('beforeunload', () => {}); // WebKit closes a page without this at once, and its goodbye is lost

export function connect(to) {
	ws = new WebSocket(`/dsp?was=${me}${PHONE ? '&phone' : ''}`);
	ws.binaryType = 'arraybuffer';
	ws.onopen = () => { wait = 300; to.line(true); };
	ws.onmessage = ({data}) => {
		if (typeof data === 'string') {
			const m = JSON.parse(data);
			me = m.you ?? me;
			return to.message(m);
		}
		const f = frame(data);
		if (f) to.frame(f);
	};
	ws.onclose = ({reason}) => {
		to.line(false, reason);
		setTimeout(connect, wait, to);
		wait = Math.min(wait * 1.6, 4000);
	};
}

export const send = (data) => { if (ws.readyState === 1) ws.send(data); };
export const say = (what, more) => send(JSON.stringify({do: what, from: ME, ...more}));

// The newest value, at most 40 times a second
export function often(what, more) {
	const key = what + (more.name || ''), idle = !(key in later);
	later[key] = more;
	if (!idle) return;
	say(what, more);
	setTimeout(() => {
		const newest = later[key];
		delete later[key];
		if (newest && newest !== more) often(what, newest);
	}, 25);
}
// What still waits is not sent: something newer goes out now
export const drop = (what) => { if (what in later) later[what] = null; };
