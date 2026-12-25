<h1 align="center">
<picture>
  <source media="(prefers-color-scheme: light)" srcset="examples/studio/assets/sea-light.svg">
  <img src="examples/studio/assets/sea.svg" alt="A sea of blue LEDs, and one orange LED above it" width="650">
</picture>
<picture>
  <source media="(prefers-color-scheme: light)" srcset="examples/studio/assets/name-light.svg">
  <img src="examples/studio/assets/name.svg" alt="DSP Studio" width="650">
</picture>
</h1>

<p align="center">Meet the third brain in your Arduino® UNO™ Q.<br>Three demos to try, and a Brick to run your own C code on it.</p>

<div align="center">

<picture>
  <source media="(prefers-color-scheme: light)" srcset="examples/studio/assets/beat-light.svg">
  <img src="examples/studio/assets/beat.svg" alt="A rock, a sheet of paper and scissors on a line of LEDs" width="650">
</picture>

**Beat the Board**<br>Think you're random? The DSP has doubts.

</div>

<div align="center">

<picture>
  <source media="(prefers-color-scheme: light)" srcset="examples/studio/assets/mixer-light.svg">
  <img src="examples/studio/assets/mixer.svg" alt="Two lines of LEDs that swing through each other" width="650">
</picture>

**Mixer**<br>Mix two songs live. Then overload Linux. Who keeps the beat?

</div>

<div align="center">

<picture>
  <source media="(prefers-color-scheme: light)" srcset="examples/studio/assets/led-light.svg">
  <img src="examples/studio/assets/led.svg" alt="Rings of light spread from one tap" width="650">
</picture>

**LED Studio**<br>Play a drum made of light, and rewrite its code as it rings.

</div>

<br>

## In action

<div align="center"><img src="examples/studio/assets/shot-mixer.webp" alt="In the middle of a mix: the page says that the bass changes sides" width="650"></div>

<br>

All three demos are one App for Arduino App Lab, called DSP Studio. Its [README](examples/studio/README.md) guides you through each of them. The web interface also works on a phone on the same network, in portrait and landscape. We tested it at widths of 360, 390 and 430 pixels.

## Audio output

You can listen on a monitor or television connected to the USB-C port, on a USB or Bluetooth speaker, or on the phone or computer that shows the page.

![LED Studio with the drum, and the audio outputs: "Monitor" or "No sound from the board", a volume slider and a test sound](docs/img/sound.png)

On the board itself, LED Studio selects a speaker if one is connected, and otherwise the monitor if it accepts audio. Click the speaker icon to change the output, adjust the volume or play a test sound. In the Mixer, click the icon with the small screen to listen on your phone or computer.

Turn the monitor on before you start a demo. A monitor reports whether it accepts audio, but not whether it has speakers. Many monitors only have an audio jack. See the [monitor checklist](docs/monitor.md).

Playback starts at a low volume, and the board never sends more than a quarter of the full level to a monitor. While the monitor is playing, the page keeps the screen awake.

**Note:** The DSP handles either the headphone output of the board or your code. The App asks for permission before it uses the DSP. Once you allow it, the headphone output stops working until you restart the board. Your screen and USB audio keep working.

## Install

The Brick is not in the App Lab registry yet, and there is no package to download. [Build the package](#build-it-yourself) first.

We tested these steps on a freshly written image 806 with App Lab 0.13.0 and App CLI 0.15.0. The package is 160 MB. The installer needs 800 MB of free space. It leaves Arduino's image in place, including the kernel and boot firmware.

1. Check the version of Arduino App CLI on the board. You need 0.15.0 or newer. App Lab updates it.

   ```sh
   arduino-app-cli version
   ```

2. Copy `unoq-dsp-0.2.0.tar` into the home folder of the board.
3. Open a terminal on the board and run these commands. Installation takes less than a minute and needs no password.

   ```sh
   cd ~
   tar xmf unoq-dsp-0.2.0.tar && sh unoq-dsp-0.2.0/install.sh
   ```

4. Open **App Lab**, then **Apps**, then **DSP Studio**. Click **Run**. The first start takes two to three minutes, later starts up to a minute. The App opens automatically in your web browser. You can also open [http://localhost:7000](http://localhost:7000) on the board.
5. Choose a demo and click **Start**. The first time, the App asks for permission to use the DSP. Click **Allow**.

From a computer or phone on the same network, open `http://NAME.local:7000` with the name of your board in place of `NAME`.

**Anyone on the same network who can open the page can change and run code on the DSP.**

### Remove it

Click **Stop** in App Lab. Then run this command in the home folder of the board:

```sh
sh unoq-dsp-0.2.0/back.sh
```

This restores what was on the board before the installation. Programs and music that you added are kept.

To bring back the headphone output, restart the board.

## Your own code

The Arduino UNO Q has a DSP next to its four Linux cores (Arm Cortex-A53): a Qualcomm® Hexagon™ v66, part of the QRB2210. This Brick for Arduino App Lab lets you run your own C code on it.

The quickest way to start is LED Studio, with five small DSP programs that you can change while they run: **Drum**, **Flame**, **Song**, **Seeds** and **Learn**. Three lines of C make the drum vibrate, 48,000 times per second.

<div align="center"><img src="examples/studio/assets/shot-led.webp" alt="The LEDs of the drum after a tap, next to its three lines of C code" width="650"></div>

Now write your own. Click **Show full code** and replace everything with these five lines:

```c
#include <unoq_play.h>
float light(float x, float y, float t)
{
	return sinf(hypotf(x - 6, y - 3.5) - 4 * t);
}
```

<div align="center"><img src="examples/studio/assets/shot-own.webp" alt="Rings of light on the LED matrix, next to the five lines of C" width="650"></div>

Rings of light spread across the LED matrix. What happens if you replace the `4` with a `-4`? Click **Save program** to keep your version in the `dsp` folder of the App.

The board compiles the code itself. The first compile of the drum took 0.46 and 0.48 seconds in our tests. While you drag a number, nothing is compiled again.

If your code does not compile, the page shows you the line and explains the problem, while the last working version keeps running. An endless loop or a crash only stops your program, not the App.

Each demo is also available as a separate example with a short Python program. See [Beat the Board](examples/beat-the-board), [Mixer](examples/decks), [live-leds](examples/live-leds), [pocket-scope](examples/pocket-scope) and the [other examples](examples).

In your own app, load C with `DSP().load(source)`, then call it from Python with `call(bytes)`.

```python
from embeddedandroid.dsp import DSP

code = DSP().load("""
#include <unoq_dsp.h>

int process(const void *in, int in_len, void *out, int out_max)
{
	const uint8_t *a = in;
	uint8_t *b = out;

	for (int i = 0; i < in_len; i++)
		b[i] = 255 - a[i];
	return in_len;
}
""")
print(code.call(b"hello"))
```

The [API](docs/API.md) also covers `frame()` for work at regular intervals, `light()` and `sound()` in one line each, a library for signals and the DSP's own instructions.

## What the DSP is good for

The Linux cores compute faster than the DSP. The DSP is for timing.

We measured this version on Arduino's images 20261109-806 and 20260528-558, on one board each.

With Linux fully loaded, we ran `frame()` 1000 times a second for 20 seconds. On both images we got about 20,000 frames, none missed, with 980 to 1021 microseconds between frames.

With Linux fully loaded, a normal Linux program calling the DSP and waiting for the answer (1 KB) usually took 0.3 ms. One call in a hundred took over 12 ms. The worst took 34 ms.

| Computation | DSP | One Linux core with CMSIS-DSP |
| --- | ---: | ---: |
| Sum of 1024 float products | 5.7 us | 0.8 us |
| FFT of 1024 points | 196 us | 32 us |

The Linux numbers are from an earlier benchmark, on one core at 2016 MHz with nothing else to do.

A test program connected to the page ten times, one after the other, while the drum played. No frame was more than 0.12 ms late.

With the drum page open on another computer, the DSP was 50 % busy and Linux spent 5 % of its time on the app. The board's own screen and browser at 1920 x 1080 needed about 30 % more.

In a run of 3.5 hours on image 20261109-806, changing between the five programs in LED Studio every 20 seconds, 629,504 frames reached the test program. None was lost, and none was more than 0.13 ms late.

The app started 20 times in a row without a failure. We loaded 2000 programs one after the other, and none went wrong. On each image, 154 hardware checks passed and none failed.

In our tests on a board, a demo opened in 1 to 2 seconds. Returning to the start page took just as long. Of 320 changes, none failed.

### Sizes

- The DSP firmware is 221 KB in the file. It uses 1.5 of the DSP's 16 MB of memory.
- While the app runs, Python uses about 125 MB of memory and the DSP service uses 19 MB.

See [what the DSP can do](docs/possible.md).

## Known limitations

Only one app can use the DSP at a time.

Because of a fault in the Linux audio driver, the headphone output only returns after a restart. [Why the board needs a restart](docs/reset.md) explains what happens. A [fix that brings the output back without a restart](https://lore.kernel.org/all/20261129151323.1879-1-tvlad744@gmail.com/) is in review.

On today's UNO Q images, Linux can crash and reboot if the audio DSP restarts while the sound drivers are using it. The Brick lets the drivers go first, and that avoids it in almost all cases. **In rare cases the sound driver of Linux still crashes when you click Allow.** The page tells you so. Unplug the board and plug it in again: a restart from the desktop hangs in that state. Three of the causes are being fixed in Linux itself:

- [ASoC: qcom: q6dsp-lpass-clocks: Set driver data before registering clocks](https://git.kernel.org/torvalds/c/bd6e011c8121), by yzddMr6: merged, and already in Arduino's 7.3.9 and 7.4 branches
- [soundwire: qcom: Stop accessing the controller while the audio DSP is down](https://lore.kernel.org/all/20261216135802.243329-1-shengchao.guo@oss.qualcomm.com/), by Shawn Guo: in review
- [soc: qcom: apr: Flush RX workqueue on device removal](https://git.kernel.org/pub/scm/linux/kernel/git/next/linux-next.git/commit/?id=d585740aaf1049fdd2ff033a5f259e41abb2947b), by Lorenzo Golluscio: on its way into Linux. This is the one that can happen when you click Allow

If a speaker fails to open, the page says for a while that the DSP can't run your program, even though it's running.

See how [Beat the Board](docs/beat.md) works and what it can't do.

### Not tested yet

- There are no real monitors in our test setup. We heard an earlier build on one real monitor through a USB-C adapter, with headphones plugged into the monitor's jack. We haven't heard this version on a real monitor yet.
- We haven't tried whether sound comes back after you turn the monitor off or unplug it. If it doesn't come back by itself, restart the board.
- We haven't tried USB or Bluetooth speakers with a real device.

## Build it yourself

### Firmware

On x86-64 Linux you need git, curl, zstd, docker and 3 GB of free space. Run `bash fw/setup.sh` once. Then build the firmware and copy it into `service/firmware/`.

```sh
bash fw/build.sh
cp ~/unoq-dsp-work/out/uqd-*.mbn service/firmware/
```

There must be exactly one `.mbn` file in `service/firmware/`.

One open compiler, LLVM (clang 23.1.6), builds Zephyr, the C library picolibc and Qualcomm's H2 hypervisor. The compiler version is fixed and checked against a checksum. The build stops if another compiler made a file. You don't need Qualcomm's closed tools.

The board compiles your C code with clang 19 inside the container.

The software pipeliner is turned off for all DSP code. It generates wrong code for some loops (LLVM issues 209946 and 255192). A test with 224 checksums covers this.

### Container and package

On ARM64 Linux with docker, build the container image and then make the package on the same machine.

```sh
docker build -t ghcr.io/embeddedandroid/unoq-dsp:0.2.0 -f service/Dockerfile .
bash package/make.sh
```

The last command writes `unoq-dsp-0.2.0.tar` and prints its sha256.

## What is where

| Directory | Contents |
| --- | --- |
| [src/embeddedandroid/dsp](src/embeddedandroid/dsp) | The DSP brick |
| [examples](examples) | Example apps, including DSP Studio |
| [service](service) | The container that owns the DSP and compiles your code |
| [fw](fw) | The firmware that stays on the DSP |
| [package](package) | `install.sh` installs DSP Studio and saves the previous version, `back.sh` restores it |
| [docs](docs) | The API, what the DSP can do, monitor sound, the design, and why the headphone output has to stop |
| [tests](tests) | Unit tests, page tests and tests for the board |

[docs/pictures.py](docs/pictures.py) takes the screenshots of the demos again from a running app, and [docs/drawings.py](docs/drawings.py) makes the drawings.

This project is not made or endorsed by Arduino or Qualcomm.

## Licence

Apache-2.0, except the patches in `fw/h2`, which have the licence of H2
(BSD-3-Clause-Clear), `fw/h2/udivsi3.S` from LLVM, and `src/embeddedandroid/dsp/page/vendor`: CodeMirror (MIT) and the font
Recursive (SIL Open Font License 1.1), and the six Arduino libraries in the `libraries`
folder of each example with a sketch. Their sources are unchanged, only their examples and tests are left out: Arduino_RouterBridge and Arduino_RPClite
(MPL-2.0), MsgPack, DebugLog, ArxTypeTraits and ArxContainer (MIT). The licence is in the folder of each library. The container also holds work of others:
[fw/licenses](fw/licenses/README) lists it and says where the source code is. The
container has the texts in `/opt/unoq-dsp/licenses` and, for Debian packages, in
`/usr/share/doc/*/copyright`. `packages.txt` in the first directory has the exact
version of each Debian package.