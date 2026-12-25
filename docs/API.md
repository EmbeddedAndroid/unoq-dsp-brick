# DSP API

```python
from embeddedandroid.dsp import Play, DSP, DSPError
```

There are two ways to start. `Play` gives your App a web interface where you play with a DSP program and change it while it runs. `DSP` runs your
own C code from Python, without a web interface. Both run the same C code, see [C side](#c-side).

### `Play(file=None, draw=None, **params)`

```python
from arduino.app_utils import App
from embeddedandroid.dsp import Play

Play()
App.run()
```

Runs the functions `light()` and `sound()` of a DSP program and serves the web interface on port 7000.

- `file`: a `.c` file of the App, like `"dsp/mine.c"`. Without it, the App starts with the drum
- `draw`: a function that gets the 104 brightness values, 0 to 7, about 30 times a second. Without it they go to
  `draw` in the sketch, see `examples/studio`
- `params`: start values of knobs

Everything the page does, your App can do too:

| | |
|---|---|
| `touch(x, y, down=True)` | press an LED, like a finger on the page: x 0 to 12, y 0 to 7 |
| `key(number, down=True)` | a key of the piano, 60 is the middle C |
| `set(**values)` | move knobs |
| `press(**values)` | use knobs as buttons: the values are there for a tenth of a second. `press(teach=1)` in Learn is "This is A" |
| `pace(part)` | slow motion: 1 is real time, 0.001 a thousand times slower |
| `shape(leds)` | 104 values, 0 cuts an LED out |
| `song(name, samples)` | send a sound through the program. `samples` are bytes: 16 bit, 48000 a second, one channel. From NumPy: `array.tobytes()`. `song(None)` ends it |
| `hear(samples)` | the same with sound that comes in now, piece by piece, for example from a microphone. `song(None)` ends it |
| `play(name)` | change to another program of the page |
| `run(source)` | compile and run C code |
| `keep(name, source)` | save C code as `dsp/NAME.c` in the app |
| `hold(on=True)` | pause the program, `hold(False)` resumes it |
| `busy(on=True)` | keep all cores of Linux busy for 20 seconds |
| `outputs()` | where the board can play the sound now: `[(name, name for people)]`. `"display"` is the monitor |
| `output(name=None, loud=None)` | play it there, `loud` from 0 to 1. `None`: only phones and other computers play it |
| `test_sound()` | play a soft tone for two seconds |
| `run_on(runner)` | `"linux"` runs the same C code on Linux, so that you can compare. `"dsp"` moves it back. Code with the DSP's own instructions runs only on the DSP |

### `DSP()`

Create one per App. It raises `DSPError` if the DSP cannot be used. Its `kind` is `ask` while the DSP still handles the headphone
output of the board and nobody has allowed the App to take over. A page made with `Play` asks the user. For other Apps, set `ONBOARD_SOUND`
to `off`.

| | |
|---|---|
| `khz` | clock of the DSP core |
| `block_size` | largest input and largest output in bytes |

#### `load(source, **params) -> Code`

Compiles C code and loads it onto the DSP in place of the code that ran before.

- `source`: a `.c` file of the app, like `"dsp/pattern.c"`, or C code
- `params`: start values for `DSP_PARAM` values

Raises `DSPError`. If the code does not compile, the old code keeps running.

#### `live(file, fps, size, on_frame, **params) -> Live`

Runs `frame()` of a file and loads it again each time you save it.

- `fps`: frames a second, 0.1 to 1000
- `size`: bytes in one frame, at most `block_size`. Linux cannot read big frames
  at a high rate, see [Measured](design.md#measured). A program with `unoq_play.h` needs 50 frames a second of 9584 bytes:
  use `Play` for it
- `on_frame`: called with each frame as `bytes`

If `on_frame` raises an error, the first one is printed and the frames keep coming.

`Live.set(**values)` changes `DSP_PARAM` values. They survive a reload.

### `Code`

| | |
|---|---|
| `call(data=b"", timeout_ms=1000)` | runs `process()` once and returns its output as `bytes` |
| `frames(fps, size)` | runs `frame()` and yields what it writes. A slow app gets the newest frame |
| `set(**values)` | changes `DSP_PARAM` values while the code runs |
| `unload()` | stops the code and removes it |
| `params` | name of each `DSP_PARAM`: `[start, lowest, highest]` |

### `DSPError`

The text says what happened in plain words. `kind` is one of:

| | |
|---|---|
| `compile` | the code does not compile |
| `code` | it crashed, took too long, or returned too much or a negative number |
| `refused` | the request cannot work: a value is out of range, another program uses the DSP, or frames come faster than Linux can read them |
| `gone` | the DSP had to restart. Load your code again |
| `missing` | `play()` found no program with this name |
| `ask` | the DSP still handles the headphone output of the board, and nobody has allowed your App to take over |

If your App does not catch the error, it stops, and you find the text in the console of App Lab.

## C side

There are three levels, from a few lines for light and sound down to single instructions of the DSP. Each level is a header that you include, and
you can mix them in one file.

### 1. Light and sound: `unoq_play.h`

Write one of these functions, or both:

```c
#include <unoq_play.h>

KNOB(tone, 220, 50, 2000);

float light(float x, float y, float t)
{
	return wave(x / 13 - t) * level();
}

float sound(float t)
{
	return sine(tone) * fade(hits("x..x..x."), 0.4);
}
```

- `light(x, y, t)` returns the brightness of the LED in column `x` (0 to 12) and row `y` (0 to 7), `t` seconds after the program started.
  0 is off, 1 is brightest. The DSP calls it 50 times a second for each LED.
- `sound(t)` returns the next sample, -1 to 1. The DSP calls it 48,000 times a second. Make tones with `sine(hz)`: after some minutes `t` is
  too coarse for `sinf(TAU * hz * t)`.
- `many(n, x, y, t)`: 9 pictures side by side, `n` is 0 to 8, for a page that lets you choose.

When you change the code, all variables start again. To keep one, write `KEEP(variable);` after its definition: the next version of the program
receives its value, even after a crash. A program can keep one variable of up to 32,000 bytes, and that can be a struct. If its size changes, it starts
again too.

| Sources | |
|---|---|
| `sine(hz)` `saw(hz)` `square(hz)` | a tone, -1 to 1 |
| `noise()` | hiss, -1 to 1 |
| `song.now`, `song.on` | the next sample of the file or the voice from the page, and whether there is one |
| `word(picture)` | waits in `song.now` for a word and draws it into 104 `float`: 13 columns of 50 ms, 8 tones from 190 to 6200 Hz, high ones on top. Returns the number of columns when a new one is ready, else 0. 13 is a whole word. For `sound()` |

| Change a sound | |
|---|---|
| `lowpass(in, hz, ring)` `highpass` `bandpass` | keeps what is below, above or around `hz`. `ring` 0 to 1 |
| `fade(on, seconds)` | 1 when `on`, then falling to 0 |
| `smooth(value, seconds)` | follows `value` slowly, so a knob does not click |
| `echo(in, seconds, again)` | up to half a second, at most 4 in a program, each turn of a loop is one |
| `room(in, much)` | plays it in a room, `much` 0 to 1. It takes the place of one `echo` |
| `drive(in, amount)` | makes it louder and softly limits it |

| Music | |
|---|---|
| `tempo(bpm)` | beats a minute, 120 at the start |
| `hits("x..x..x.")` | 1 when a step starts. Four steps are one beat, up to 64 steps |
| `notes("C2 . Eb3 -")` | the tone of the step in Hz. In a rest (dot) and a hold (dash) it stays the same: `fade(hits("C2 . Eb3 -"), 0.3)` with the same text makes the loudness |
| `key(number)` | Hz of a piano key, 60 is the middle C |
| `kick(on)` `snare(on)` `hat(on)` | drums |
| `tune("E4-E4-F4-G4-")` | a melody on a piano, up to 64 steps. A dash lets the note ring, a dot ends it, an `x` plays it again. `\|` and spaces only make it easier to read |
| `chord("C3---x---")` | the same with a chord on each note: from the white keys, or the major chord of a black one. At an `x` the low note stays silent |
| `pluck(hz, on)` | one note of the piano when `on` is not 0: `pluck(piano.hz, piano.hit)` |

| For the lights | |
|---|---|
| `level()` | how loud it is now, 0 to 1 |
| `bar(x)` | how loud the tones of column `x` are, low ones left |
| `wave(v)` | 0 to 1 and back for each 1 of `v` |
| `glow(x, y, at_x, at_y, size)` | 1 at a point, 0 at the distance `size` |
| `EACH_LAMP` | a loop over all LEDs, `i` is the number: `EACH_LAMP picture[i] = 0;` |
| `speckle(x, y)` | a random number that stays the same for this place |
| `lamp(x, y)` | 0 if this LED was cut out on the page |

| From the page | |
|---|---|
| `KNOB(name, start, lowest, highest)` | a knob, and a `float` in your code. At most 8 |
| `finger.x` `finger.y` `finger.down` `finger.hit` | where somebody presses the LEDs on the page. `hit` is 1 when that starts |
| `piano.hz` `piano.down` `piano.hit` | the piano |
| `watch(value)` | draws the value on the page and passes it on. At most 6 |

Small helpers: `clamp(v, low, high)`, `mix(a, b, part)`, `TAU`.

**Note:** Functions that make a tone or fade remember their state separately for each place in your code where you call them, for each turn of a loop, and
in `light()` for each LED. `hits()` and `hit` are 1 for one sample in `sound()` and for one picture in `light()`.

### 2. Blocks of numbers: `unoq_signal.h`

Works with `process()`, `frame()` and inside `light()` and `sound()`. Pitches are parts of the sample rate: `440.0 / 48000`.

```c
#include <unoq_signal.h>

static struct sig_filter low;

int process(const void *in, int in_len, void *out, int out_max)
{
	float x[1024], strong[512];

	memcpy(x, in, sizeof(x));
	sig_lowpass(&low, 800.0 / 48000, 0.7);
	sig_run(&low, x, 1024);
	sig_spectrum(x, strong, 1024);
	memcpy(out, strong, sizeof(strong));
	return sizeof(strong);
}
```

| | | Time on the DSP |
|---|---|---|
| `sig_fft(data, n)` | Fourier transform in place, `n` 4 to 1024, a power of two | 196 us for 1024 |
| `sig_spectrum(in, out, n)` | how strong each tone is, `n` 8 to 1024 | 204 us for 1024 |
| `sig_tone(in, n, pitch)` | how strong one tone is | |
| `sig_lowpass` `sig_highpass` `sig_bandpass` `sig_notch` `sig_boost`, then `sig_run(f, x, n)` | a filter, one block in place | 12 us for 480 |
| `sig_fir(weights, count, past, in, out, n)` | a filter from your own list of weights, the last one is for the newest sample. `static float past[count + n]` starts at zero | 220 us for 480 with 64 weights |
| `sig_resample(in, n, out, m)` | another number of samples for the same time. If `m` is smaller, use `sig_lowpass` first | |
| `sig_mean` `sig_rms` `sig_peak` | measure a block | |
| `sig_dot(a, b, n)` | sum of the products | 6 us for 1024 |
| `sig_find(x, n, pattern, count, &score)` | where the pattern is, and how alike they are | |
| `sig_dense` `sig_relu` `sig_softmax` | layers of a small neural network | 16 us for 64 to 32 |
| `sig_nearest(x, examples, n, count, &distance)` | which example is nearest | |
| `sig_sqrt(v)` | a square root, 4 times as fast as `sqrtf()`, wrong by less than 1 in 100000 | 45 cycles |
| `sig_dot16` `sig_fir16` | the same for 16 bit numbers | 1.6 us for 1024 |

Is the DSP faster than Linux? No, not in a single row of the comparison in [possible.md](possible.md). Use these functions when the timing counts more than
the speed: to keep a beat, or to answer before Linux wakes up.

### 3. The DSP's own instructions: `hexagon_protos.h`

The DSP is a Hexagon v66 without the vector unit HVX. `Q6_...` functions and `__builtin_HEXAGON_...` work as in
Qualcomm's manuals: all 887 of clang 19 for v66 without HVX compile, load and run. Functions for HVX do not compile, and
the message says why.

Four products of 16 bit numbers in one instruction, 6 times as fast as plain C:

```c
#include <hexagon_protos.h>

int64_t sum = 0;
for (int i = 0; i < n; i += 4)      /* a and b start at a multiple of 8 */
	sum = Q6_P_vrmpyhacc_PP(sum, *(int64_t *)&a[i], *(int64_t *)&b[i]);
```

A ring buffer: the address returns to the start by itself. The array starts at a multiple of the next power of two
of its size.

```c
static int32_t ring[48] __attribute__((aligned(256)));

void *at = ring;
int32_t v = Q6_R_memw_IM_circ(&at, 4, sizeof(ring), ring);     /* reads, then goes on by 4 bytes */
```

The order an FFT needs: the bits of the index in reverse. The lower 16 bits of the pointer are kept in reverse, and the array
starts at a multiple of its size, here 256 numbers of 4 bytes.

```c
uint32_t low = Q6_R_brev_R((uint32_t)w) >> 16;
void *at = (void *)(((uint32_t)w & 0xffff0000) | low);

for (int i = 0; i < 256; i++)
	at = __builtin_brev_ldw(at, &v[i], 1 << (16 - 10));     /* 1024 bytes are 2 to the power of 10 */
```

| 256 numbers, 100 times | Plain C | Own instruction |
|---|---|---|
| Sum of 16 bit products | 336 us | 54 us |
| Sum with limits, 16 bit | 255 us | 46 us |
| Product of complex numbers, 16 bit | 1051 us | 282 us |
| Count the bits that are set | 3366 us | 162 us |
| Ring in memory | 478 us | 465 us |
| Bits in reverse | 471 us | 450 us |
| Multiply and add, float | 257 us | 256 us: C uses it already |

`tests/hardware/mods/metal.c` has all of these, `tests/hardware/library.py` runs them. `unoq_signal.c` shows how a whole
FFT uses them.

### Your own frames: `unoq_dsp.h`

```c
#include <unoq_dsp.h>

int setup(void);
int process(const void *in, int in_len, void *out, int out_max);
int frame(void *out, int out_max, uint32_t ms);
```

Write `process`, `frame` or both. `setup` is optional and runs once after
loading: return 0, or a negative number to refuse. `process` and `frame` return
how many bytes they wrote to `out`, or a negative number to report an error.
`in` and `out` start at a multiple of 8. None
of them may wait.

`DSP_PARAM(name, start, lowest, highest)` makes a `float` that Python can change.

`dsp_speaker(samples, count, channels)` plays 16 bit samples on the monitor, 48000 a second for each of 1 or 2 channels.
Bring 20 ms of them every 20 ms. The user sets the loudness.

`unoq_play.h` has its own `frame()` and `process()`: use it or write yours, not both in one file.

What can your code, and everybody who opens the page, do to the board? See [Limits](../src/embeddedandroid/dsp/README.md#limits).
