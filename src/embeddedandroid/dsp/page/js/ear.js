// Runs where the browser makes sound: hands on what the microphone hears, 48000 numbers of 16 bits a second, in pieces of 20 ms.
registerProcessor('ear', class extends AudioWorkletProcessor {
	piece = new Int16Array(960);
	count = 0;
	part = 0; // how far the next number is behind the last one heard
	last = 0;

	process([[heard]]) {
		for (const v of heard || []) {
			for (; this.part < 1; this.part += sampleRate / 48000) {
				this.piece[this.count++] = 32767 * Math.min(Math.max(this.last + (v - this.last) * this.part, -1), 1);
				if (this.count < 960) continue;
				this.port.postMessage(this.piece);
				this.count = 0;
			}
			this.part--;
			this.last = v;
		}
		return true;
	}
});
