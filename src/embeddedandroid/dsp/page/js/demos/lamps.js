// The LEDs of the board on the page, for all demos.
export const COLS = 13, ROWS = 8;
const root = document.documentElement;
let sprites = {};
export const css = (name) => getComputedStyle(root).getPropertyValue(name).trim();
export const forget = () => { sprites = {}; }; // after a change of the colours or the size

export function canvas(c) {
	const w = c.clientWidth, h = c.clientHeight, d = devicePixelRatio;
	if (c.width !== Math.round(w * d) || c.height !== Math.round(h * d)) [c.width, c.height] = [w * d, h * d].map(Math.round);
	const g = c.getContext('2d');
	g.setTransform(d, 0, 0, d, 0, 0);
	g.clearRect(0, 0, w, h);
	return [g, w, h];
}
const WIDE = [3.2, 1.2]; // from lamp to lamp
// The light of a lamp is slow to draw, so each of the brightnesses is drawn once. kind 0: the light around a lamp, 1: the lamp
function sprite(level, size, kind) {
	const key = [level, size, kind, devicePixelRatio, root.dataset.theme].join();
	if (sprites[key]) return sprites[key];
	const c = document.createElement('canvas'), wide = size * WIDE[kind], d = devicePixelRatio, m = wide / 2, dark = root.dataset.theme === 'dark', part = level / 7;
	c.width = c.height = Math.ceil(wide * d);
	const g = c.getContext('2d');
	g.scale(d, d);
	if (kind) {
		g.fillStyle = css('--b' + level);
		g.beginPath();
		g.arc(m, m, size * (0.17 + 0.25 * part), 0, 7);
		g.fill();
	} else {
		const base = css('--b' + (dark ? Math.min(level, 4) : 1)), halo = g.createRadialGradient(m, m, size * 0.2, m, m, m);
		for (const [at, more] of [[0, ''], [0.3, '70'], [0.6, '20'], [1, '00']]) halo.addColorStop(at, base + more);
		g.globalAlpha = dark ? 0.06 + 0.24 * part * part : 0.05 + 0.2 * part;
		g.fillStyle = halo;
		g.fillRect(0, 0, wide, wide);
	}
	return sprites[key] = c;
}
// The light fades out before the edge of the canvas, else it ends there in a line
function fade(g, w, h, s) {
	g.globalCompositeOperation = 'destination-out';
	const e = s / 2;
	for (const [line, ...strip] of [[[0, 0, e, 0], 0, 0, e, h], [[w, 0, w - e, 0], w - e, 0, e, h], [[0, 0, 0, e], 0, 0, w, e], [[0, h, 0, h - e], 0, h - e, w, e]]) {
		const edge = g.createLinearGradient(...line);
		edge.addColorStop(0, '#000');
		edge.addColorStop(1, '#0000');
		g.fillStyle = edge;
		g.fillRect(...strip);
	}
	g.globalCompositeOperation = 'source-over';
}
export function lamps(into, led) {
	const [g, w, h] = canvas(into), s = w / COLS;
	if (!w) return; // not laid out yet
	for (const kind of [0, 1]) {
		for (let i = 0; i < COLS * ROWS; i++) {
			const x = (i % COLS + 0.5) * s, y = (Math.floor(i / COLS) + 0.5) * s, v = Math.min(+led[i] || 0, 7);
			if (v) g.drawImage(sprite(v, s, kind), x - s * WIDE[kind] / 2, y - s * WIDE[kind] / 2, s * WIDE[kind], s * WIDE[kind]);
			else if (kind) { g.fillStyle = css('--dot'); g.beginPath(); g.arc(x, y, s * 0.055, 0, 7); g.fill(); }
		}
		if (!kind) fade(g, w, h, s);
	}
}
