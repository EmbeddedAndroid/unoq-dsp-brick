// Plays the sound of the DSP in this browser. A page from a network address has no AudioWorklet, so short pieces are put one after the other.

const RATE = 48000, LEAD = .11;
let context, gate, next = 0, on = false, ahead = LEAD, silent = true;

export const playing = () => on && context?.state === 'running';
export const behind = () => playing() ? Math.max(0, ahead) + (context.outputLatency || context.baseLatency || 0) : .03; // seconds from the DSP to the ear

export async function listen(want) {
  on = want;
  if (want && !context) {
    context = new (window.AudioContext || window.webkitAudioContext)({ sampleRate: RATE, latencyHint: 'playback' });
    gate = context.createGain(); gate.gain.value = 0; gate.connect(context.destination);
  }
  if (!context) return;
  if (want) { try { await context.resume(); } catch {} next = 0; }
  // Never a jump in the loudness: somebody may wear headphones
  gate.gain.cancelScheduledValues(context.currentTime);
  gate.gain.setTargetAtTime(want ? 1 : 0, context.currentTime, want ? .15 : .02);
}

// Still asleep although somebody wants to hear it? Every touch may wake it.
listen.again = () => { if (on && context && context.state !== 'running') context.resume().then(() => { next = 0; }, () => {}); };

// blocks: Int16Array with left and right in turns
export function feed(blocks) {
  if (!playing() || !blocks.length) return;
  const n = blocks.length / 2, now = context.currentTime;
  let quiet = true;
  for (let i = 0; i < blocks.length; i += 97) if (blocks[i]) { quiet = false; break; }
  if (next < now + .005 || next > now + .4) { // the first piece, or the network was away: start again, softly
    next = now + LEAD; ahead = LEAD; silent = true;
  }
  const buffer = context.createBuffer(2, n, RATE), left = buffer.getChannelData(0), right = buffer.getChannelData(1);
  for (let i = 0; i < n; i++) { left[i] = blocks[2 * i] / 32768; right[i] = blocks[2 * i + 1] / 32768; }
  if (silent) for (let i = 0; i < Math.min(n, 480); i++) { left[i] *= i / 480; right[i] *= i / 480; }
  silent = quiet && silent;
  const source = context.createBufferSource();
  source.buffer = buffer; source.connect(gate);
  // The clocks of the board and of this computer differ a little: 0.1 % faster or slower, nobody hears that
  ahead += (next - now - ahead) * .02;
  const rate = ahead > LEAD + .03 ? 1.001 : ahead < LEAD - .03 ? .999 : 1;
  source.playbackRate.value = rate; source.start(next);
  next += n / RATE / rate;
}
