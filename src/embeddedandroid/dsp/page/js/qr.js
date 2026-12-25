// The address of this page for the camera of a phone: a QR code, up to 106 letters, that can lose 7 % of its squares.
const DATA = [19, 34, 55, 80, 108], CHECK = [7, 10, 15, 20, 26]; // bytes in versions 1 to 5
const FORMAT = 0x77c4; // correction level L, mask 0

const EXP = [], LOG = [];
for (let i = 0, v = 1; i < 255; i++, v = v << 1 ^ (v > 127 ? 0x11d : 0)) {
	EXP[i] = v;
	LOG[v] = i;
}
const times = (a, b) => a && b ? EXP[(LOG[a] + LOG[b]) % 255] : 0;

// The rest of a division, so that lost bytes can be found again (Reed and Solomon)
function check(data, count) {
	let by = [1];
	for (let i = 0; i < count; i++) by = [...by, 0].map((v, k) => v ^ times(by[k - 1] || 0, EXP[i]));
	const rest = [...data, ...Array(count).fill(0)];
	for (let i = 0; i < data.length; i++) {
		const first = rest[i];
		by.forEach((v, k) => { rest[i + k] ^= times(v, first); });
	}
	return rest.slice(data.length);
}

// Rows of 0 and 1, or null if the text is too long
export function qr(text) {
	const bytes = [...new TextEncoder().encode(text)], v = DATA.findIndex((n) => n >= bytes.length + 2);
	if (v < 0) return null;
	const bits = [0x40 | bytes.length >> 4, ...bytes.map((b, i) => (i ? bytes[i - 1] : bytes.length) << 4 & 255 | b >> 4), bytes.at(-1) << 4 & 255];
	for (let i = 0; bits.length < DATA[v]; i++) bits.push(i % 2 ? 0x11 : 0xec);
	const all = [...bits, ...check(bits, CHECK[v])], size = 21 + 4 * v, rows = Array.from({length: size}, () => Array(size).fill(null));
	const set = (x, y, on) => { if (rows[y]?.[x] !== undefined) rows[y][x] = +on; };
	const square = (cx, cy, wide) => {
		for (let y = -wide; y <= wide; y++) for (let x = -wide; x <= wide; x++) set(cx + x, cy + y, ![2 - (wide === 2), 4].includes(Math.max(Math.abs(x), Math.abs(y))));
	};
	for (let i = 8; i < size - 8; i++) {
		set(6, i, i % 2 === 0);
		set(i, 6, i % 2 === 0);
	}
	for (const [x, y] of [[3, 3], [size - 4, 3], [3, size - 4]]) square(x, y, 4);
	if (v) square(size - 7, size - 7, 2);
	for (let i = 0; i < 15; i++) {
		const on = FORMAT >> i & 1;
		if (i < 8) set(8, i + (i > 5), on); else set(i === 8 ? 7 : 14 - i, 8, on);
		if (i < 8) set(size - 1 - i, 8, on); else set(8, size - 15 + i, on);
	}
	set(8, size - 8, 1);
	// The free places, two columns at a time, up and down
	let i = 0;
	for (let right = size - 1; right > 0; right -= 2) {
		if (right === 6) right--;
		for (let n = 0; n < size; n++) for (const x of [right, right - 1]) {
			const y = (right + 1 & 2) === 0 ? size - 1 - n : n;
			if (rows[y][x] === null) rows[y][x] = (all[i >> 3] >> 7 - i++ % 8 & 1) ^ (x + y) % 2 === 0;
		}
	}
	return rows;
}
