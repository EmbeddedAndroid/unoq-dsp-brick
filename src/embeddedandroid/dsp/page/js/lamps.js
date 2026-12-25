// The print: light on black paper, or blue on white. Only bytes of the DSP become blue.
import {clamp, make, rect, root, S} from './page.js';
import {COLS, ROWS, LAMPS} from './link.js';

const SMALLER = 4;
let blues, dot, plate, faint, dark, sprites;

export function theme() {
	const style = getComputedStyle(root), css = (name) => style.getPropertyValue(name);
	blues = [1, 2, 3, 4, 5, 6, 7].map((i) => css('--b' + i));
	[dot, plate, faint, dark] = [css('--dot'), css('--plate'), css('--faint'), root.dataset.theme === 'dark'];
	sprites = {};
}
export const blue = (level) => blues[level - 1];

function disc(g, x, y, r) {
	g.beginPath();
	g.arc(x, y, r, 0, 7);
	g.fill();
}
function hole(g, x, y, r) {
	g.strokeStyle = faint;
	g.beginPath();
	g.arc(x, y, r, 0, 7);
	g.stroke();
}
function shade(g, r0, r1, stops) {
	const m = g.canvas.width / 2, shade = g.createRadialGradient(m, m, r0, m, m, r1);
	for (const [at, colour] of stops) shade.addColorStop(at, colour);
	return shade;
}
// kind 0: the light around a lamp, 1: the lamp
function sprite(size, level, kind) {
	const key = [size, level, kind].join();
	if (sprites[key]) return sprites[key];
	const wide = Math.ceil(size * (kind ? 1.2 : 3.6)), c = make('canvas', {width: wide, height: wide}), g = c.getContext('2d'), m = wide / 2, part = level / 7;
	if (kind) {
		const r = size * (0.17 + 0.25 * part);
		g.fillStyle = dark && level > 2 ? shade(g, 0, r, [[0, blues[Math.min(level, 6)]], [0.45, blue(level)], [1, blue(level - 1)]]) : blue(level);
		disc(g, m, m, r);
	} else {
		const base = blue(dark ? Math.min(level, 4) : 1);
		g.globalAlpha = dark ? 0.06 + 0.26 * part * part : 0.05 + 0.2 * part;
		g.fillStyle = shade(g, size * 0.2, m, [[0, base], [0.3, base + '70'], [0.6, base + '20'], [1, base + '00']]);
		g.fillRect(0, 0, wide, wide);
	}
	return sprites[key] = c;
}

// Draws like Print.draw(), but the GPU does it all: one call for the light of all lamps and one for the lamps, not one for each
class Gpu {
	static start(canvas) {
		const probe = make('canvas').getContext('webgl'); // a canvas that has it can never be a normal one again
		const large = probe?.getParameter(probe.ALIASED_POINT_SIZE_RANGE)[1] >= 1024; // some computers cannot draw a point as large as the light of a lamp
		probe?.getExtension('WEBGL_lose_context')?.loseContext();
		const gl = large && canvas.getContext('webgl', {antialias: false, preserveDrawingBuffer: true, powerPreference: 'low-power'});
		return gl && new Gpu(gl);
	}
	constructor(gl) {
		this.gl = gl;
		const program = (vertex, fragment) => {
			const p = gl.createProgram();
			for (const [type, text] of [[gl.VERTEX_SHADER, vertex], [gl.FRAGMENT_SHADER, 'precision mediump float; uniform sampler2D from; ' + fragment]]) {
				const s = gl.createShader(type);
				gl.shaderSource(s, text);
				gl.compileShader(s);
				gl.attachShader(p, s);
			}
			gl.bindAttribLocation(p, 0, 'at');
			gl.bindAttribLocation(p, 1, 'level');
			gl.linkProgram(p);
			return p;
		};
		this.plain = program('attribute vec2 at; varying vec2 v; void main() { v = vec2(at.x + 1., 1. - at.y) / 2.; gl_Position = vec4(at, 0, 1); }', 'varying vec2 v; void main() { gl_FragColor = texture2D(from, v); }');
		// A dark lamp is outside of the picture
		this.lamps = program('attribute vec2 at; attribute float level; uniform float wide; varying float n; void main() { n = level; gl_Position = vec4(level > 0. ? at : vec2(9), 0, 1); gl_PointSize = wide; }',
			'varying float n; void main() { gl_FragColor = texture2D(from, vec2((n - 1. + gl_PointCoord.x) / 7., gl_PointCoord.y)); }');
		[this.corners, this.places, this.levels] = [0, 0, 0].map(() => gl.createBuffer());
		this.textures = [0, 0, 0].map(() => gl.createTexture());
		gl.bindBuffer(gl.ARRAY_BUFFER, this.corners);
		gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 1, -1, -1, 1, 1, 1]), gl.STATIC_DRAW);
		gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL, true);
		gl.enable(gl.BLEND);
		gl.enableVertexAttribArray(0);
	}
	texture(n, canvas) {
		const {gl} = this;
		gl.bindTexture(gl.TEXTURE_2D, this.textures[n]);
		gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, canvas);
		for (const [what, how] of [[gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE], [gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE], [gl.TEXTURE_MIN_FILTER, gl.LINEAR]]) gl.texParameteri(gl.TEXTURE_2D, what, how);
	}
	// After a change of the size or the colours. back: the paper, places: of all lamps in pixels, size: from lamp to lamp
	renew(back, places, size) {
		const {gl} = this, {width, height} = back;
		gl.viewport(0, 0, width, height);
		this.texture(0, back);
		this.wide = [0, 1].map((kind) => {
			const all = [1, 2, 3, 4, 5, 6, 7].map((level) => sprite(size, level, kind)), wide = all[0].width, atlas = make('canvas', {width: 7 * wide, height: wide}), g = atlas.getContext('2d');
			all.forEach((one, i) => g.drawImage(one, i * wide, 0));
			this.texture(kind + 1, atlas);
			return wide;
		});
		gl.bindBuffer(gl.ARRAY_BUFFER, this.places);
		gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(places.flatMap(([x, y]) => [x / width * 2 - 1, 1 - y / height * 2])), gl.STATIC_DRAW);
	}
	draw(picture) {
		const {gl} = this;
		gl.blendFunc(gl.ONE, gl.ZERO);
		gl.useProgram(this.plain);
		gl.bindTexture(gl.TEXTURE_2D, this.textures[0]);
		gl.bindBuffer(gl.ARRAY_BUFFER, this.corners);
		gl.vertexAttribPointer(0, 2, gl.FLOAT, false, 0, 0);
		gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
		if (!picture) return;
		gl.useProgram(this.lamps);
		gl.bindBuffer(gl.ARRAY_BUFFER, this.places);
		gl.vertexAttribPointer(0, 2, gl.FLOAT, false, 0, 0);
		gl.bindBuffer(gl.ARRAY_BUFFER, this.levels);
		gl.bufferData(gl.ARRAY_BUFFER, picture, gl.STREAM_DRAW);
		gl.enableVertexAttribArray(1);
		gl.vertexAttribPointer(1, 1, gl.UNSIGNED_BYTE, false, 0, 0);
		for (const kind of [0, 1]) {
			gl.blendFunc(gl.ONE, dark && !kind ? gl.ONE : gl.ONE_MINUS_SRC_ALPHA);
			gl.uniform1f(this.size ??= gl.getUniformLocation(this.lamps, 'wide'), this.wide[kind]);
			gl.bindTexture(gl.TEXTURE_2D, this.textures[kind + 1]);
			gl.drawArrays(gl.POINTS, 0, picture.length);
		}
		gl.disableVertexAttribArray(1);
	}
}

export class Print {
	holes = false; // show where lamps are cut out
	// large: many lamps that move. A browser has only a few of these contexts
	constructor(canvas, large) {
		const gpu = large && Gpu.start(canvas);
		Object.assign(this, {canvas, gpu, g: gpu ? null : canvas.getContext('2d'), plates: []});
		if (!gpu) return;
		canvas.addEventListener('webglcontextlost', (e) => { e.preventDefault(); this.gpu = null; });
		canvas.addEventListener('webglcontextrestored', () => { this.gpu = new Gpu(gpu.gl); this.renew(); });
	}

	// p: from lamp to lamp, room: what light may spill, in CSS pixels
	size(w, h, p, plates, room) {
		const s = Math.min(devicePixelRatio, 2), width = w + 2 * room, height = h + 2 * room;
		Object.assign(this, {s, p, plates, room, w, h});
		Object.assign(this.canvas, {width: Math.round(width * s), height: Math.round(height * s)});
		if (this.g) this.light = make('canvas', {width: Math.ceil(width * s / SMALLER), height: Math.ceil(height * s / SMALLER)}).getContext('2d', {willReadFrequently: true}); // drawn by the CPU, that is quicker for so few pixels
		this.canvas.style.cssText = `width: ${width}px; height: ${height}px; left: ${-room}px; top: ${-room}px`;
		this.renew();
	}

	// Coated by hand with a wide brush, so the edge is not straight
	coat() {
		const {width, height} = this.canvas, {s, p, room} = this, pad = Math.min(p * 0.35, room * 0.7);
		this.back = make('canvas', {width, height});
		const g = this.back.getContext('2d'), high = ROWS * p + pad * 1.2, bands = Math.ceil(high / Math.max(p * 0.2, 3)), band = high / bands;
		let seed = 7;
		const chance = () => (seed = seed * 16807 % 2147483647) / 2147483647 * pad * 0.5;
		g.scale(s, s);
		g.translate(room, room);
		g.fillStyle = plate;
		for (const {x, y} of this.plates) {
			let a = 0, b = 0;
			for (let i = 0; i < bands; i++) {
				a = a * 0.6 + chance();
				b = b * 0.6 + chance();
				g.beginPath();
				g.roundRect(x - a - pad * 0.3, y - pad * 0.6 + i * band, COLS * p + a + b + pad * 0.6, band + 0.8, band * 0.5);
				g.fill();
			}
		}
		g.fillStyle = dot;
		for (const {x, y} of this.plates) for (let i = 0; i < LAMPS; i++) {
			const at = [x + (i % COLS + 0.5) * p, y + ((i / COLS | 0) + 0.5) * p];
			if (!S.off.has(i)) disc(g, ...at, Math.max(p * 0.055, 0.8)); else if (this.holes) hole(g, ...at, p * 0.26);
		}
	}

	renew() { this.back = null; this.draw(); }
	show(bytes) {
		const old = this.picture;
		this.picture = bytes;
		if (old?.length !== bytes.length || bytes.some((v, i) => v !== old[i])) this.draw();
	}

	draw() {
		if (!this.p) return;
		const {g, gpu, s, p, room, plates, picture} = this, fresh = !this.back;
		if (fresh) this.coat();
		if (!g) {
			if (!gpu) return; // the GPU has forgotten everything and starts again
			const place = ({x, y}) => Array.from({length: LAMPS}, (_, i) => [(room + x + (i % COLS + 0.5) * p) * s, (room + y + ((i / COLS | 0) + 0.5) * p) * s]);
			if (fresh) gpu.renew(this.back, plates.flatMap(place), p * s);
			return gpu.draw(picture?.length === plates.length * LAMPS && Uint8Array.from(picture, (v) => Math.min(v, 7)));
		}
		g.globalCompositeOperation = 'copy';
		g.drawImage(this.back, 0, 0);
		if (!picture) return;
		const paint = (g, s, kind) => plates.forEach(({x, y}, n) => {
			for (let i = 0; i < LAMPS; i++) {
				const level = Math.min(picture[n * LAMPS + i], 7), image = level && sprite(p * s, level, kind);
				if (level) g.drawImage(image, (room + x + (i % COLS + 0.5) * p) * s - image.width / 2, (room + y + ((i / COLS | 0) + 0.5) * p) * s - image.width / 2);
			}
		});
		const {canvas} = this.light, mixed = dark ? 'lighter' : 'multiply'; // it has no edges, so a small picture is enough: that is much less work for the GPU
		this.light.clearRect(0, 0, canvas.width, canvas.height);
		this.light.globalCompositeOperation = g.globalCompositeOperation = mixed;
		paint(this.light, s / SMALLER, 0);
		g.drawImage(canvas, 0, 0, canvas.width * SMALLER, canvas.height * SMALLER);
		g.globalCompositeOperation = 'source-over';
		paint(g, s, 1);
	}

	at(clientX, clientY, near) {
		const box = rect(this.canvas), x = clientX - box.left - this.room, y = clientY - box.top - this.room;
		for (const [n, plate] of this.plates.entries()) {
			const c = (x - plate.x) / this.p - 0.5, r = (y - plate.y) / this.p - 0.5;
			if (near || (c > -1 && c < COLS && r > -1 && r < ROWS)) return {n, x: clamp(c, 0, COLS - 1), y: clamp(r, 0, ROWS - 1)};
		}
		return null;
	}

	spot(x, y, n = 0) {
		const box = rect(this.canvas), at = this.plates[n] || {x: 0, y: 0};
		return {x: box.left + this.room + at.x + (x + 0.5) * this.p, y: box.top + this.room + at.y + (y + 0.5) * this.p};
	}
}
