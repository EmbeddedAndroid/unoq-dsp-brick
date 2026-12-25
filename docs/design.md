# Design

```
 python/main.py            container of the app
 embeddedandroid.dsp       the brick, plain Python
        | TCP, not open to other computers
 unoq-dsp                  container of the brick
        | compiles with clang, /dev/mem
 shared memory, 66 KB of 2 MB
        |
 Zephyr firmware           stays on the DSP
        | loads with LLEXT
 your code
```

**One firmware for all Apps.** The DSP starts its firmware once. After that, only
your code is replaced. A small program loads in 0.7 ms, and the Linux drivers do not notice.

**One owner.** The service holds a lock and is the only program that talks to
the DSP. If the last connection of an app ends, its code is stopped and
unloaded. The firmware stays for the next app.

**Neither side trusts the other.** Every length and offset is copied once and
checked by the side that uses it.

**Compile on the board.** clang 19 in the container builds plain C for the
Hexagon v66 core in about 0.25 s, a program with light and sound in 0.5 to
0.7 s. The large functions of `unoq_play.h` and `unoq_signal.h` are compiled
once, when the container is built, and the linker lld adds those that a program
uses. The compiler runs as `nobody` with limits on
time, memory and output. The service translates the messages of the compiler to plain words, and the address of
a crash to a line of your code.

## What happens to bad code

| The code | What happens |
|---|---|
| does not compile | the old code keeps running |
| uses a NULL pointer or too much stack | its thread ends, the error names the line |
| never returns | stopped after 1 s, or `timeout_ms` |
| returns too much or a negative number | an error, nothing is copied |
| overwrites the firmware or the shared memory | the service sees that the DSP does not answer, or answers nonsense, and starts it again, 6 to 10 s |

**Warning:** There is no memory protection between your code and the firmware, and
the container has access to `/dev/mem`. Neither of them is a sandbox.

The table is about code on the DSP. With **Run on Linux**, your program is a process of its own with the rights of `nobody` and
two filters for system calls: before your code is loaded it loses the network, new processes and writing files, and before
the first call everything except waiting and reading the clock.

Docker does not open the port of the service to other computers. Every program
on the board can reach it, without a password, and run code on the DSP.

## The page

`Play` in the brick runs one program for all open pages, on the same engine as
`DSP.live()`. The DSP makes 20 ms of sound and one picture in each `frame()`.
Each frame carries the last four blocks of sound, so a frame that Linux reads
late costs nothing. The page plays the sound and draws the LEDs from the same
bytes, and the sketch gets the same picture.

Slow motion is part of the engine: `sound()` is called less often and the
samples between two calls are a straight line. A program does not know about it.

When you drag a number in the code, `Play` does not compile the program for each
step. When only one number of the new source differs from the one that runs,
`Play` compiles it as a hidden parameter. From then on the DSP gets the value,
10 to 60 ms later, and the program continues where it was. What a program works
out only once, behind an `if (!ready)`, keeps the old number until the next
compilation. With a `setup()` every step is compiled.

New code starts from nothing, except for the variable in `KEEP()`. The DSP can
answer a question only while no frames run. So `Play` first lets the service
compile the new code while the old program plays on, then stops the frames, asks
the old program for the variable, loads the new one and hands it over.

Two numbers show who does the work. The DSP measures how long each `frame()`
takes, and the page shows the mean of a second as a part of the 20 ms. For
Linux the app reads what the kernel counts, once a second and only while a page
is open: how busy each core was, and how long the GPU and the video unit had
power. Linux does not measure how hard those two work, so the page says "awake".
What Linux uses for the program is the CPU time of the app and of the service.
One look at all this costs 2 ms of CPU, 0.05 % of the board.

**Run on Linux** compiles the same C source with the same compiler for the CPU
and calls the same `frame()` 50 times a second. The DSP waits meanwhile. The
program is a normal one there, with the priority that any app has. Linux
computes faster, as [possible.md](possible.md) says. The switch shows you
how much of the four cores the program takes, and what happens to the timing of a normal
program when they are overloaded.

With a song Linux has to send the samples, so it calls `process()` every 20 ms
instead of letting the DSP run `frame()`. The beat is the one of Linux then.

Everybody on the same network who can open the page can change and run code on
the DSP, and that code can do anything on the board. The page asks for no
password. The UNO Q is a development board: use it in a network that you trust.
A page of another web site in the same browser is refused.

## Measured

On an UNO Q with Arduino's image 20261109-806, by `tests/hardware/run.sh`. The
busy column is for a caller with real-time priority, like the service:

| | Linux idle | Linux busy |
|---|---|---|
| Call, 16 bytes, median | 0.20 ms | 0.20 ms |
| Call, 16 bytes, 99th percentile | 0.6 ms | 0.3 ms |
| Call, 16 KB, median | 2.2 ms | 2.2 ms |
| Call, 16 KB, longest of 2000 | 3.1 ms | 56 ms |
| 1000 frames a second, time between two | 0.98 to 1.02 ms | 0.98 to 1.02 ms |
| Frames the DSP skipped in 20 s | 0 | 0 |

The service reads every frame at up to 500 a second, also the largest of 32752
bytes. At 1000 a second it reads about 870 of 1000 frames of 96 bytes, 830 of
4 KB, 590 of 16 KB and next to none of 32752 bytes. If none comes through for a
second the app gets an error.

How late a picture of the Flame starts, the longest delay of 500 pictures. The
page was open in the browser of the board, which has work to do then:

| | Linux idle | Linux busy |
|---|---|---|
| The DSP runs it | 0.12 ms | 0.12 ms |
| Linux runs it as a normal program, 7.2.11 | 2 to 4 ms | 4 to 12 ms |
| Linux runs it as a normal program, 7.0.0 | 4 to 5 ms | 15 to 43 ms |
| Linux runs it with real-time priority | 0.2 to 0.9 ms | 0.2 to 0.4 ms |

With real-time priority, Linux keeps this beat too. But only an administrator can
grant it, and an endless loop then blocks a core. The DSP keeps the beat without
that, and its own timer is accurate to 20 microseconds.

The Drum keeps the DSP 50 % busy, and Linux needs 4 to 6 % for the page and the
lights. With the Drum on Linux it is 13 to 15 %, and the DSP is free.

Loading 200 different programs 10 times each and calling each one twice gave no
wrong answer.

To the microcontroller, Arduino's Bridge carries 99 pictures of 104 bytes a
second at most. The examples send 30.
