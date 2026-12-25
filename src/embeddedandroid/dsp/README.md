# DSP Brick

The **DSP** Brick runs your own C code on the DSP of the Arduino® UNO™ Q, with steady timing, and lets you change it while it runs.

## Overview

Your UNO Q has a microprocessor for Linux, a microcontroller for your sketches, and a third processor that is easy to overlook: the
Qualcomm® Hexagon™ DSP. It is built for signals such as sound, and it keeps its timing no matter how busy Linux gets. This Brick lets you
write programs for it.

Curious what it can do? Run the example in the `studio` folder and open **LED Studio** in your web browser. Click an LED on the page: you
have just hit a drum, and the LED matrix on your board shows the wave. Three lines of C make it vibrate. Change them while it is
still ringing.

To use it in your own App, add two Bricks, **DSP** and **WebUI - HTML**, and write:

```python
from arduino.app_utils import App
from embeddedandroid.dsp import Play

Play()
App.run()
```

To show the pattern on the LED matrix, also copy `sketch/sketch.ino` from the example. Without it, you see the pattern only on the page.

| Program | What to try |
|---|---|
| Drum | Hit it, slow it down until you can see the sound move, and cut it into another shape |
| Flame | Press and hold an LED to add heat. Then stress Linux, and compare its timing with the DSP |
| Song | Change notes and beats, or send your own music and your voice through its filter |
| Seeds | Select two of nine pictures, and mix the code that draws them |
| Learn | Draw shapes or say words, and watch three lines of C learn to tell them apart |

## Features

- You can start without writing code, and there is no toolchain to install: the board compiles
- Drag a number in the code, choose another line, or write your own. A new version usually runs in less than a second
- If your code has a mistake, the page explains it and shows the line. The last version that worked keeps running
- An endless loop or a crash does not stop the app
- The DSP keeps its timing to 20 microseconds at 1000 frames a second, also when Linux is busy
- For your own apps: call C from Python, run it at regular times, use signal processing functions and the DSP's own instructions

## Prerequisites

Arduino App CLI 0.15.0 or newer on the board. `arduino-app-cli version` shows it.

The DSP handles **either the headphone output of your board or your code**. The page asks for permission before it uses the DSP. Once you
allow it, the headphone output stops working until you restart the board. Until then, other Apps with this Brick do not
ask again. Your screen and USB audio keep working.

You do not need a restart to begin, and this Brick does not change the system. The headphone output cannot return
earlier because of a fault in the Linux audio driver, see
[Why the headphone output has to stop](https://github.com/EmbeddedAndroid/unoq-dsp-brick/blob/main/docs/reset.md).

An app without a page cannot ask. Set `ONBOARD_SOUND` to `off` in the settings of its DSP brick.

## Code example and usage

### Your own light and sound

`dsp/mine.c`:

```c
#include <unoq_play.h>

KNOB(tone, 220, 50, 2000);

float light(float x, float y, float t)      /* how bright is this LED, 0 to 1? */
{
	return glow(x, y, finger.x, finger.y, 3) * finger.down + wave(x / 13 - t) * level();
}

float sound(float t)                        /* the next sample, -1 to 1 */
{
	return sine(tone) * fade(finger.hit || hits("x..x..x."), 0.4);
}
```

```python
Play("dsp/mine.c")
```

The page has it next to the other programs, with a knob for `tone`. **Save program** on the page saves what you changed there
into the `dsp` folder of your app.

### Call your code

`dsp/invert.c`:

```c
#include <unoq_dsp.h>

int process(const void *in, int in_len, void *out, int out_max)
{
	const uint8_t *a = in;
	uint8_t *b = out;

	for (int i = 0; i < in_len; i++)
		b[i] = 255 - a[i];
	return in_len;
}
```

`python/main.py`:

```python
from arduino.app_utils import App
from embeddedandroid.dsp import DSP

dsp = DSP()
code = dsp.load("dsp/invert.c")
print(code.call(b"hello"))

App.run()
```

`call()` takes bytes or a NumPy array, at most about 32 KB, and returns bytes.
A round trip takes about 0.2 ms for 16 bytes and 2.2 ms for 16 KB.

### Run on a beat

`dsp/wave.c`:

```c
#include <math.h>
#include <unoq_dsp.h>

DSP_PARAM(speed, 1.0f, 0.0f, 10.0f);

int frame(void *out, int out_max, uint32_t ms)
{
	*(float *)out = sinf(ms * 0.001f * speed);
	return 4;
}
```

```python
import numpy

code = dsp.load("dsp/wave.c", speed=2)
for data in code.frames(fps=100, size=4):
    value = numpy.frombuffer(data, numpy.float32)[0]
    code.set(speed=3)     # changes the running code
```

### Change it while it runs

```python
from arduino.app_utils import Bridge

dsp.live("dsp/pattern.c", fps=30, size=104, on_frame=lambda picture: Bridge.notify("draw", picture))
```

Save the file and the new version takes over. If you make a mistake, the
console tells you:

```
pattern.c, line 27: A ';' is missing here.
    27 |     int n = 0
       |              ^
```

### What your C code can use

- `unoq_play.h`: light, sound, music, knobs, the finger on the page
- `unoq_signal.h`: Fourier transform, filters, correlation, small classifiers
- `hexagon_protos.h`: the DSP's own instructions, `Q6_...`. It is a Hexagon v66 without the vector unit
- `unoq_dsp.h`: `setup`, `process`, `frame`, `DSP_PARAM`, `dsp_micros()` and
  `dsp_log("text")`, which prints in the console of the app
- `math.h`: the usual functions for `float`, like `sinf` and `powf`. `double`
  works and is slow
- `string.h`: `memcpy`, `memmove` and `memset`
- `stdint.h`, `stddef.h`, `stdbool.h` and `limits.h`

One program runs at a time. It has 32 KB of stack, can be 256 KB large and can
have 16 `DSP_PARAM` values. There is no `malloc` and there are no files.

## Configuration

| Variable | Default | |
|---|---|---|
| `ONBOARD_SOUND` | `ask` | With `ask` the page asks before it takes the DSP. `off` takes it without asking. `on` leaves it to the sound of the board, and your code does not run. See [Prerequisites](#prerequisites) |

## Methods

| | |
|---|---|
| `Play(file, draw, **params)` | opens the page and runs `light()` and `sound()` |
| `DSP()` | connects to the DSP. Make one per app |
| `DSP.load(source, **params)` | compiles a `.c` file or C code, loads it and returns a `Code` |
| `DSP.live(file, fps, size, on_frame, **params)` | runs `frame()` and follows the file |
| `Code.call(data, timeout_ms=1000)` | runs `process()` once |
| `Code.frames(fps, size)` | runs `frame()` and yields its output |
| `Code.set(**values)` | changes `DSP_PARAM` values |
| `Code.unload()` | removes the code |

The API documentation has the details.

## Errors

`DSPError` says in plain words what happened. An app that does not catch it
stops with that text in its console. `DSPError.kind` is `compile`, `code` (it
crashed or took too long), `refused`, `ask` (the DSP plays the sound of the
board, and nobody has allowed the app to take it) or `gone` (the DSP had to
start again).

## Limits

- Your code is not locked in. It can overwrite the DSP firmware: the brick sees
  that and starts the DSP again. A write to a wrong hardware address can also
  reset the board. Only run DSP code you trust.
- The container of this brick can reach all memory of the board. That makes it
  as powerful as the administrator. Other programs on the board can send it DSP
  code, other computers cannot.
- Everybody on the same network who can open the page can change and run code on the DSP.
- Open the page with the address of the board, or with its name and `.local`. Other names, like those a router gives, are
  refused: a foreign web site could hide behind one.
- On a computer or a phone the page plays the sound itself. The board can play it on a monitor that accepts sound, or on a USB or
  Bluetooth speaker: press the loudspeaker on the page. The board cannot know if a monitor has speakers. See
  [Hear it on your monitor](https://github.com/EmbeddedAndroid/unoq-dsp-brick/blob/main/docs/monitor.md).
- A browser gives a page the microphone only at `127.0.0.1`: speak with the board on USB. A sound file works
  everywhere.
- Learn is as small as three lines of C can be. It tells drawings apart that look different, and a few words of one
  voice in a quiet room. Similar drawings, other voices and noise confuse it. More examples help.
- While a song or your voice plays, Linux sends it to the DSP piece by piece. Linux keeps the beat then, not the DSP.
- The DSP is not faster than the main processor at plain math. Use it when
  something has to happen at the right moment.

## Permissions

A container of the Brick, the DSP service, compiles your code and loads it onto the DSP. It is not privileged, its files are read-only, and it
opens no network port to other computers. It runs as `root`, because the files and the device below belong to `root`, with only these permissions:

| Permission | What it is for |
|---|---|
| Four folders in `/sys` (the rest is read-only) | `module/firmware_class/parameters`: tell Linux where the firmware of the Brick is. `bus/platform/drivers/qcom_q6v5_pas`: switch the DSP to it. `power` of the two SoundWire controllers: keep them awake meanwhile |
| `/dev/mem`, `SYS_RAWIO` | Exchange data with the DSP through the 2 MB of memory that Linux and the DSP share. |
| `SYS_NICE` | Answer in time, also when Linux is busy |
| `SETUID`, `SETGID`, `KILL` | Give permissions away: the compiler runs as the user `nobody`, and so does your code with **Run on Linux**. It is stopped when it hangs |
| `/run/unoq-dsp` | The firmware file, and which App uses the DSP. The folder is empty after each start of the board |

The container does not start if one of the four folders is missing: the second comes from the Linux driver `qcom_q6v5_pas`, and the two of SoundWire from the devicetree of the UNO Q.

**Warning:** A wrong pointer into the memory of Linux only stops your program. But nothing protects the firmware on the DSP from your code, and we have not tested how far code can get that is written to do harm. Only run code you trust.

This Brick is not made or endorsed by Arduino or Qualcomm.

## License

Apache-2.0. The page contains CodeMirror (MIT) and the font Recursive (SIL
Open Font License), see `page/vendor`. The container also holds work of others, among it Debian packages,
Zephyr, Qualcomm's H2, LLVM, and software developed at Cygnus Support, Inc.
Licences and the places of the source code are in
`/opt/unoq-dsp/licenses/README` in the container.
