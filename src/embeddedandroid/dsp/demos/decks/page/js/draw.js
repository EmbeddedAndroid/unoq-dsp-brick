// Small pictures: overviews, meters, lamps, and the colours for all of them

const css = getComputedStyle(document.documentElement);
export const colours = {};
export function learnColours() {
  colours.version = (colours.version ?? 0) + 1;
  const c = n => css.getPropertyValue('--' + n).trim(), parts = v => [1, 3, 5].map(i => parseInt(v.slice(i, i + 2), 16) / 255);
  colours.lamp = [1, 2, 3, 4, 5, 6, 7].map(i => c('b' + i));
  colours.flat = { ink: c('ink'), line: c('line'), amber: c('amber'), dot: c('dot'), paper: c('paper'), blue: c('b4'), grey: [c('n4'), c('n6')] };
  colours.blue = ['b2', 'b4', 'b7'].map(n => parts(c(n))); colours.grey = ['n2', 'n4', 'n6'].map(n => parts(c(n)));
  for (const n of ['ink', 'soft', 'amber', 'plate', 'paper']) colours[n] = parts(c(n));
}

export function fit(canvas) {
  const r = Math.min(devicePixelRatio, 2), w = Math.round(canvas.clientWidth * r), h = Math.round(canvas.clientHeight * r);
  if (canvas.width !== w || canvas.height !== h) { canvas.width = w; canvas.height = h; }
  return [canvas.getContext('2d'), w, h, r];
}

// The whole track. It is drawn once, only the line on it moves.
export function sketch(canvas, wave) {
  const [g, w, h, r] = fit(canvas), n = Math.floor(wave.length / 3), step = 2 * r;
  g.clearRect(0, 0, w, h);
  for (let k = 0; k < 2; k++) {
    g.beginPath();
    for (let x = 0; x < w; x += step) {
      const from = Math.floor(x / w * n), to = Math.min(n, Math.max(from + 1, Math.floor((x + step) / w * n)));
      let v = 0;
      for (let i = from; i < to; i++) v += wave[3 * i + k];
      const tall = Math.max(r, Math.min(1, v / (to - from) / 255 * 1.7) * h * (k ? .7 : 1));
      g.rect(x, h - tall, 1.5 * r, tall);
    }
    g.fillStyle = colours.flat.grey[k]; g.fill();
  }
}

export function meter(canvas, level, peak) {
  const n = 24, on = Math.round(Math.min(1, level) * n), top = Math.round(Math.min(1, peak) * n), now = on * 100 + top;
  if (canvas.was === now && canvas.width === Math.round(canvas.clientWidth * Math.min(devicePixelRatio, 2))) return;
  canvas.was = now;
  const [g, w, h, r] = fit(canvas), step = h / n;
  g.clearRect(0, 0, w, h);
  for (let i = 0; i < n; i++) {
    g.fillStyle = i < on ? colours.lamp[Math.min(6, 1 + Math.floor(i / n * 7))] : i === top && top ? colours.flat.ink : colours.flat.line;
    g.fillRect(0, h - (i + 1) * step + r, w, step - 2 * r);
  }
}

// The same 104 numbers that the LEDs of the board get
export function lamps(canvas, values) {
  const [g, w, h, r] = fit(canvas), pitch = Math.min(w / 13, h / 8), x0 = (w - pitch * 13) / 2, y0 = (h - pitch * 8) / 2, before = canvas.lit, key = w * 1e5 + h + colours.version / 100;
  const all = canvas.lamps !== key; // else only the lamps that have changed
  if (all) g.clearRect(0, 0, w, h);
  canvas.lamps = key; canvas.lit = values && values.slice();
  for (let i = 0; i < 104; i++) {
    const s = values ? values[i] : 0;
    if (!all && before && before[i] === s) continue;
    if (!all) g.clearRect(x0 + i % 13 * pitch, y0 + Math.floor(i / 13) * pitch, pitch, pitch);
    const x = x0 + (i % 13 + .5) * pitch, y = y0 + (Math.floor(i / 13) + .5) * pitch;
    if (s > 2) { g.globalAlpha = s / 26; g.fillStyle = colours.lamp[2]; g.beginPath(); g.arc(x, y, pitch * .5, 0, 7); g.fill(); g.globalAlpha = 1; }
    g.beginPath(); g.arc(x, y, s ? pitch * (.2 + .03 * s) : Math.max(1.2 * r, pitch * .055), 0, 7); g.fillStyle = s ? colours.lamp[s - 1] : colours.flat.dot; g.fill();
  }
}
