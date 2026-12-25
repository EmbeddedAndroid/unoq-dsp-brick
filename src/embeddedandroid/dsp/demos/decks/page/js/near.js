// The two waveforms around the play line, drawn by the GPU: one rectangle for each deck.
// Blue: the DSP holds this sound already. Grey: only Linux has it.

const VERTEX = `attribute vec2 p; void main() { gl_Position = vec4(p, 0, 1); }`;
const ROW = 2048;
const FRAGMENT = `precision highp float;
uniform sampler2D wave; uniform vec2 size, held, loop; uniform float at, scale, total, rows, up, top, tall, beat, first, r;
uniform vec3 tone, blue[3], grey[3], ink, soft, amber, plate;
vec3 look(float i) { return texture2D(wave, vec2((mod(i, ${ROW}.) + .5) / ${ROW}., (floor(i / ${ROW}.) + .5) / rows)).rgb; }
void main() {
  vec2 xy = vec2(gl_FragCoord.x, size.y - gl_FragCoord.y);
  if (xy.y < top || xy.y >= top + tall) discard;
  float from = up > 0. ? top + tall - xy.y : xy.y - top; // from the middle line outwards
  float bar = floor(xy.x / (2. * r)) * 2. * r, s = at + (bar - size.x / 2.) / scale, here = at + (xy.x - size.x / 2.) / scale;
  vec3 c = plate;
  float i = floor(s * 150.);
  if (i >= 0. && i < total && mod(xy.x, 2. * r) < 1.5 * r) {
    vec3 v = max(max(look(i), look(min(i + 1., total - 1.)) * .8), vec3(0));
    bool inside = s >= held.x && s < held.y;
    vec3 high = min(v * tone * vec3(1., .74, .46), vec3(1.05)) * (tall - 14. * r);
    if (from < max(high.x, r)) c = inside ? blue[0] : grey[0];
    if (from < high.y) c = inside ? blue[1] : grey[1];
    if (from < high.z) c = inside ? blue[2] : grey[2];
  }
  if (loop.y > loop.x && here >= loop.x && here < loop.y) c = mix(c, amber, .16);
  if (loop.y > loop.x && (abs(here - loop.x) * scale < 1.5 * r || abs(here - loop.y) * scale < 1.5 * r)) c = amber;
  if (beat > 0.) {
    float k = floor((here - first) / beat + .5), away = abs(here - first - k * beat) * scale, edge = tall - from;
    bool one = mod(k + .5, 4.) < 1.;
    if (k >= 0. && here < total / 150. && away < (one ? 1. : .55) * r && edge < (one ? 10. : 5.) * r) c = one ? ink : soft;
  }
  gl_FragColor = vec4(c, 1);
}`;

export function near(canvas) {
  const gl = canvas.getContext('webgl', { antialias: false, alpha: false, powerPreference: 'low-power' });
  if (!gl) return null;
  let at, uniform, buffer, textures = new Map();
  const start = () => {
    const program = gl.createProgram();
    for (const [kind, text] of [[gl.VERTEX_SHADER, VERTEX], [gl.FRAGMENT_SHADER, FRAGMENT]]) {
      const s = gl.createShader(kind); gl.shaderSource(s, text); gl.compileShader(s);
      if (!gl.getShaderParameter(s, gl.COMPILE_STATUS) && !gl.isContextLost()) console.error(gl.getShaderInfoLog(s));
      gl.attachShader(program, s);
    }
    gl.linkProgram(program); gl.useProgram(program);
    buffer = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, buffer);
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 1, -1, -1, 1, 1, 1]), gl.STATIC_DRAW);
    at = gl.getAttribLocation(program, 'p'); gl.enableVertexAttribArray(at); gl.vertexAttribPointer(at, 2, gl.FLOAT, false, 0, 0);
    uniform = new Proxy({}, { get: (all, name) => all[name] ??= gl.getUniformLocation(program, name) });
    textures = new Map();
  };
  start();
  canvas.addEventListener('webglcontextlost', e => e.preventDefault());
  canvas.addEventListener('webglcontextrestored', start);

  const texture = wave => {
    let t = textures.get(wave);
    if (!t) {
      if (textures.size > 5) { const [old, gone] = textures.entries().next().value; gl.deleteTexture(gone.id); textures.delete(old); }
      const total = Math.floor(wave.length / 3), rows = Math.max(1, Math.ceil(total / ROW)), full = new Uint8Array(ROW * rows * 3);
      full.set(wave.subarray(0, total * 3));
      t = { id: gl.createTexture(), total, rows };
      gl.bindTexture(gl.TEXTURE_2D, t.id); gl.pixelStorei(gl.UNPACK_ALIGNMENT, 1);
      gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGB, ROW, rows, 0, gl.RGB, gl.UNSIGNED_BYTE, full);
      for (const [k, v] of [[gl.TEXTURE_MIN_FILTER, gl.NEAREST], [gl.TEXTURE_MAG_FILTER, gl.NEAREST], [gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE], [gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE]]) gl.texParameteri(gl.TEXTURE_2D, k, v);
      textures.set(wave, t);
    }
    return t;
  };

  // decks: [{wave, at, held: [from, to], loop: [from, to], beat, first, scale, tone}], all times in seconds, or null for an empty deck
  return (decks, colours) => {
    const r = Math.min(devicePixelRatio, 2), w = Math.round(canvas.clientWidth * r), h = Math.round(canvas.clientHeight * r);
    if (!w || gl.isContextLost()) return;
    if (canvas.width !== w || canvas.height !== h) { canvas.width = w; canvas.height = h; }
    gl.viewport(0, 0, w, h);
    gl.clearColor(...colours.paper, 1); gl.clear(gl.COLOR_BUFFER_BIT);
    const tall = Math.floor((h - 6 * r) / 2);
    gl.uniform2f(uniform.size, w, h); gl.uniform1f(uniform.r, r); gl.uniform1f(uniform.tall, tall);
    for (const name of ['ink', 'soft', 'amber', 'plate']) gl.uniform3fv(uniform[name], colours[name]);
    gl.uniform3fv(uniform['blue[0]'], colours.blue.flat()); gl.uniform3fv(uniform['grey[0]'], colours.grey.flat());
    decks.forEach((d, i) => {
      const t = texture(d?.wave ?? EMPTY);
      gl.bindTexture(gl.TEXTURE_2D, t.id);
      gl.uniform1f(uniform.total, t.total); gl.uniform1f(uniform.rows, t.rows);
      gl.uniform1f(uniform.up, i ? 0 : 1); gl.uniform1f(uniform.top, i ? h - tall : 0);
      gl.uniform1f(uniform.at, d?.at ?? 0); gl.uniform1f(uniform.scale, (d?.scale ?? 118) * r);
      gl.uniform2f(uniform.held, ...(d?.held ?? [0, 0])); gl.uniform2f(uniform.loop, ...(d?.loop ?? [0, 0]));
      gl.uniform1f(uniform.beat, d?.beat ?? 0); gl.uniform1f(uniform.first, d?.first ?? 0); gl.uniform3f(uniform.tone, ...(d?.tone ?? [1, 1, 1]));
      gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
    });
  };
}
const EMPTY = new Uint8Array(3);
