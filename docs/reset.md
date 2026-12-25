# Why the headphone output has to stop

The DSP of the UNO Q handles the headphone output of the board, and the microphone of a headset. To run your code, this Brick starts its own
firmware on the DSP instead. The page of the App asks for permission first. Your screen and USB audio keep working. The headphone output stops
working until you restart the board. The Brick installs nothing in the system, and you do not need a restart to begin.

The desktop of the board offers no audio over the monitor, with or without this Brick.

## Taking over the DSP

The audio drivers of Linux use clocks and registers that only work while the DSP runs the firmware of the board. If the DSP stops while they are in
use, Linux crashes. On the images 20260528-558 (Linux 7.0.0) and 20261109-806 (Linux 7.2.11), every restart of the DSP with the drivers in place
crashed the board: 100 of 100, with the firmware that comes with the image too.

So the drivers have to let go before the DSP stops:

1. The service writes its firmware to `/run/unoq-dsp`, which is empty after each start of the board, and points the firmware search path of Linux
   to it.
2. It keeps the SoundWire controllers awake, so that none of them wakes up later.
3. It unbinds the driver of the DSP. All audio drivers depend on it, so Linux unbinds them first, one after the other, while the DSP still
   responds.
4. It binds the driver again. Linux loads the firmware of the Brick.

This takes 0.2 to 0.4 seconds. In our tests it almost always worked, on both images. In about 250 first starts after a boot, a driver crashed twice in
step 3, once on each image: `q6afe` sends the old firmware a last command and does not wait for the answer. When the answer came, the driver had
already been removed. After that, Linux cannot finish the change, and a restart from the desktop hangs too. The page asks you to unplug the board.

When the App stops, the firmware of the Brick stays on the DSP and waits. The next App with this Brick finds it there and starts right away.

## Fixes for Linux

Three of the crashes have a fix:

- [bd6e011c8121](https://git.kernel.org/torvalds/c/bd6e011c8121) "ASoC: qcom: q6dsp-lpass-clocks: Set driver data before registering clocks" by
  yzddMr6. It is part of Linux.
- ["soundwire: qcom: Stop accessing the controller while the audio DSP is
  down"](https://lore.kernel.org/all/20261216135802.243329-1-shengchao.guo@oss.qualcomm.com/) by Shawn Guo. It was under review on 24 December 2026.
- [d585740aaf10](https://git.kernel.org/pub/scm/linux/kernel/git/next/linux-next.git/commit/?id=d585740aaf1049fdd2ff033a5f259e41abb2947b)
  "soc: qcom: apr: Flush RX workqueue on device removal" by Lorenzo Golluscio, for the crash in step 3. It was in linux-next on 24 December 2026.

They are not enough. With the first two on the kernel of image 20261109-806, Linux still crashes when a sound server such as PipeWire opens the sound
card after the restart, in `sdw_stream_add_slave`. We do not know of a fix for that one. The Brick depends only on the third one,
and only in rare cases, because it lets the drivers go first.

## Why the headphone output cannot return earlier

The firmware of the board starts again without a crash. The sound card does not come back, because the SoundWire driver of Linux cannot start a
second time:

```
irq: type mismatch, failed to map hwirq-329
```

`soundwire-qcom` asks for its interrupt on a rising edge, and the devicetree says that it is a level. The first time nobody notices, the second time
Linux refuses. This happens without the Brick too: on a board that has just started, unbinding and binding `a610000.soundwire` is enough, on both
images.

A fix has been reviewed, but is not part of Linux yet (24 December 2026): ["soundwire: qcom: Take the interrupt trigger type from
DT"](https://lore.kernel.org/all/20261129151323.1879-1-tvlad744@gmail.com/) by Vladyslav Tymoshchuk. Marek Szyprowski sent [another
one](https://lore.kernel.org/all/e3b383f2364363a710ef5e971f3749c4e4f14c05.1797612032.git.m.szyprowski@samsung.com/) for the same problem. With such a fix
in the kernel of the board, the Brick could give the headphone output back when an App stops.
