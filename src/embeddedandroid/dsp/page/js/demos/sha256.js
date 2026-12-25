// SHA-256 of a short text (FIPS 180-4). The one of the browser is not there when the page comes from the address of a board.
const primes = [];
for (let n = 2; primes.length < 64; n++) if (primes.every((p) => n % p)) primes.push(n);
const part = (v) => (v - Math.floor(v)) * 2 ** 32 | 0, K = primes.map((p) => part(Math.cbrt(p))), START = primes.slice(0, 8).map((p) => part(Math.sqrt(p)));
const turn = (v, n) => v >>> n | v << (32 - n);

export function sha256(text) {
	const bytes = new TextEncoder().encode(text), all = new Uint8Array((bytes.length + 72) >> 6 << 6), view = new DataView(all.buffer), sum = [...START];
	all.set(bytes);
	all[bytes.length] = 0x80;
	view.setUint32(all.length - 4, bytes.length * 8);
	for (let at = 0; at < all.length; at += 64) {
		const w = Array.from({length: 16}, (_, i) => view.getInt32(at + 4 * i));
		let [a, b, c, d, e, f, g, h] = sum;
		for (let i = 0; i < 64; i++) {
			if (i > 15) w[i] = w[i - 16] + w[i - 7] + (turn(w[i - 15], 7) ^ turn(w[i - 15], 18) ^ w[i - 15] >>> 3) + (turn(w[i - 2], 17) ^ turn(w[i - 2], 19) ^ w[i - 2] >>> 10) | 0;
			const one = h + (turn(e, 6) ^ turn(e, 11) ^ turn(e, 25)) + (e & f ^ ~e & g) + K[i] + w[i] | 0, two = (turn(a, 2) ^ turn(a, 13) ^ turn(a, 22)) + (a & b ^ a & c ^ b & c) | 0;
			[a, b, c, d, e, f, g, h] = [one + two | 0, a, b, c, d + one | 0, e, f, g];
		}
		[a, b, c, d, e, f, g, h].forEach((v, i) => { sum[i] = sum[i] + v | 0; });
	}
	return sum.map((v) => (v >>> 0).toString(16).padStart(8, '0')).join('');
}
