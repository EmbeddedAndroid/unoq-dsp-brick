# What the DSP can do

Measured on an UNO Q with Arduino's image 20261109-806 and firmware uqd-261222-162502.
Where the table names a test, you can repeat the measurement with `tests/hardware/run.sh`.

## In one paragraph

The DSP is a processor of its own next to Linux. It is slower than Linux at arithmetic, but better at timing: code that has to
run every millisecond runs every millisecond, even while Linux is busy. Use it for sound, light, control and measurements, and
leave the heavy arithmetic to Linux.

## The processor

| | Measured | Test |
|---|---|---|
| Processor | Hexagon v66, one thread for your code | |
| Clock | 403 MHz, fixed. The firmware can switch to 595 MHz, the brick does not | `firmware.py` |
| Numbers | float (32 bit) and integers in hardware. `double` is slow software | |
| Vector unit (HVX) | none: its instructions stop the program | |
| Own instructions (`Q6_...`) | all 887 of clang's scalar ones for v66 run | `library.py` tests seven of them |
| Largest array | 12,272 KB, with firmware uqd-261223-223652 | `possible.py memory` |
| Fast memory | 16 KB nearest, 512 KB near. Beyond that a read takes 58 cycles instead of 2 to 10 | `possible.py speed` |
| New code | 0.5 to 0.9 s from C to running, 10 ms of it for loading | `worlds.py` |

## Time

How exactly can you hit a beat of one millisecond, for six seconds? "Busy" means that ten programs use all cores of Linux.

| | Linux idle | Linux busy |
|---|---|---|
| DSP, between two beats | 980 to 1020 us, none skipped | 980 to 1020 us, none skipped |
| Linux, a normal program, late by | 83 us, at most 557 | at most **10505 us** |
| Linux, with real-time priority, late by | 29 us, at most 159 | at most 1782 us |

The Python code of an App is a normal program. A program with real-time priority comes close, but Apps do not have the rights for it.
Test: `possible.py linux`.

| How often `frame()` runs | Time for your code in each, nothing skipped |
|---|---|
| 1000 a second | 0.80 ms |
| 500 a second | 1.80 ms |
| 100 a second | 9.8 ms |
| 30 a second | 32.6 ms |

Test: `possible.py budget`.

## Computing, and Linux next to it

Microseconds for one block, the fastest of several runs. All three give the same results.

| Block | Plain C | `unoq_signal.h` | CMSIS-DSP 1.16.2 | Linux, plain C | Linux, CMSIS-DSP |
|---|---|---|---|---|---|
| FFT, 1024 complex numbers | 528 | 196 | 196 | 102 | 32 |
| FFT, 256 complex numbers | 112 | 37 | 39 | 21 | 7 |
| Spectrum of 1024 samples | 792 | 204 | 377 | 117 | 24 |
| FIR filter, 64 weights, 480 samples | 348 | 220 | 342 | 28 | 16 |
| Second-order filter, 480 samples | 21 | 12 | 12 | 5 | 5 |
| Sum of 1024 products, float | 18 | 5.7 | 16 | 2.8 | 0.8 |
| Sum of 1024 products, 16 bit | 15 | 1.6 | 14 | 1.0 | 1.0 |
| Neural network layer, 64 to 32 | 37 | 16 | 17 | 6 | 3 |

Linux ran on one A53 core at 2016 MHz with nothing else to do, and it is faster in every row.
`possible.py speed` prints the column `unoq_signal.h`. The other four were measured once with a benchmark that is not in this
repository.

| Single steps | Cycles |
|---|---|
| Multiply and add, float | 1.8 |
| Divide | 36 |
| `sqrtf`, `sig_sqrt` | 186, 45 |
| `expf`, `sinf`, `powf` | 218, 307, 499 |
| A sine from a table | 9 |

Test: `possible.py speed`. At 48,000 samples a second there are 8400 cycles for each sample.

## Data in and out

| Way | Measured | Test |
|---|---|---|
| `process()`, there and back | 0.2 ms for 16 bytes, 2.2 ms for 16 KB. With Linux busy one call in a hundred takes 12 to 17 ms from a normal program, 0.4 to 2.6 ms with real-time priority, which the service of the brick has | `timing.py` |
| `frame()` to Linux | up to 32 KB each, 500 a second, none lost while Linux is idle | `firmware.py` |
| Sound, 50 blocks a second, 48 kHz | none lost in 3 s, Linux idle and busy | `possible.py blocks` |
| `DSP_PARAM` | 16 numbers for each program | |
| LED matrix | 99 pictures a second at most, the way goes through Linux and the microcontroller | |
| Pin A0 | a sample every 100 to 170 us in bursts, through the microcontroller | |

## What the DSP cannot reach today

The board has no microphone, speaker or motion sensor, and no pin of the header belongs to the DSP. All data comes from Linux.
Sound plays in the browser, on a speaker of Linux, or straight from the DSP on a monitor ([monitor.md](monitor.md)). The following would need new firmware for the DSP, and some of it also a change in the Linux kernel of the board:

| | Needs |
|---|---|
| Headphone and microphone on the high-density connectors, I2S | a driver for these outputs in the firmware, and the codec set up by Linux |
| A second thread for your code | firmware: the processor has two threads, the firmware uses one |
| A beat faster than 1000 a second | firmware |
| Pins without Linux in between | firmware, and it is not clear which pins the DSP may use |
