# DSP firmware

One Zephyr image that stays on the ADSP of the QRB2210 and loads user code
while it runs. Zephyr runs as a guest of Qualcomm's H2 hypervisor.

## Build

On an x86-64 Linux host with git, curl, zstd, docker and 3 GB of free space. The
compiler is LLVM alone, for Zephyr and for H2. Qualcomm's Hexagon Tools are not
needed, and `build.sh` stops if another compiler made one of the object files. The build record
in `out/` names the compiler of all of them.

```bash
bash fw/setup.sh       # once
bash fw/build.sh       # each build gets a new fingerprint
cp ~/unoq-dsp-work/out/uqd-*.mbn service/firmware/     # exactly one file there
```

`setup.sh` fetches fixed versions:

| Input | Version |
|---|---|
| Zephyr | [main](https://github.com/zephyrproject-rtos/zephyr/tree/04d9fb10f443670eb3f261d683533b9cd5933ad0) 04d9fb10f443 with two open pull requests, see below |
| H2 | [update_20260805](https://github.com/qualcomm/hexagon-hypervisor/tree/23d5bde4313c1e63ba64dd5d7f542b1055188ef8) 23d5bde4313c with the patches in `h2/`, see below |
| LLVM | [toolchain_for_hexagon](https://github.com/qualcomm/toolchain_for_hexagon/releases) 23.1.6 |
| picolibc | [Zephyr's fork](https://github.com/zephyrproject-rtos/picolibc) 01254932e8e8 |
| qtestsign | [msm8916-mainline](https://github.com/msm8916-mainline/qtestsign) 0eef3b552b1a |

A new version or a new library can bring other licences. Compare
`zephyr/zephyr.map` in the build directory and the link maps of H2,
`h2-*/h2/linux/*.map`, with [licenses](licenses/README).

Nothing of the libraries and start files of LLVM is in H2, and `h2/build-h2` stops
if that changes: `h2/start.S` starts the boot loader, `h2/memset.c` and
`h2/udivsi3.S` (from LLVM 22.1.8) are all that the H2 kernel needs.
`h2/fname.patch` removes `sscanf` from the boot loader, so the only thing it still
needs from a C library is `exit`, which `h2/start.S` has.

## Zephyr

The firmware uses Zephyr's main branch, two open pull requests by Dhruv Menon, and the module in `module/`.

| Part | What it is for |
|---|---|
| [#130588](https://github.com/zephyrproject-rtos/zephyr/pull/130588) | driver for the hardware spinlocks that Linux and the DSP share |
| [#130623](https://github.com/zephyrproject-rtos/zephyr/pull/130623) | driver for the interrupt from the DSP to Linux |
| `module/` | the QRB2210, the DSP of the UNO Q as a board, and the shared memory protocols SMEM and SMP2P |

The commits of the pull requests are in `zephyr/`, unchanged and with their author.
So the build stays the same if a pull request changes or is closed. When one is
merged, we take a newer main and delete its patch. When it changes, we take the
new version and test again. `zephyr/pulls.txt` has the exact commits.

Dhruv Menon's [tracker](https://github.com/zephyrproject-rtos/zephyr/issues/130578) lists
the way of the Qualcomm DSPs into Zephyr, the UNO Q among them. What arrives
there replaces a part of `module/`.

## Patches for H2

Without `vmwait.patch` the DSP sooner or later stops for good. An interrupt that
arrives at the wrong moment stays pending and H2 puts Zephyr to sleep anyway. No
other H2 change is needed to load code again and again. Brian Cain fixed the same
problem in another place, in Qualcomm's
[toolchain](https://github.com/qualcomm/toolchain_for_hexagon/blob/f95bc2fc183826f79be4e81a6f7bf9aab4a72188/patches/hexagon-hypervisor/update_20261121/0008-h2-vmwork-keep-VMWORK-set-while-guest-interrupts-are.patch).
Once an H2 release has that, this patch can go.

H2 is written for Qualcomm's Hexagon Tools. These patches let LLVM build it:

| Patch | Why | From |
|---|---|---|
| `offsets.patch` | the build ran a DSP program in Qualcomm's simulator | H2 [416f7a831270](https://github.com/qualcomm/hexagon-hypervisor/commit/416f7a831270b68f1bac36f15530a3ead397480c) |
| `pmu.patch` | LLVM does not know seven registers and takes `pmucfg` for another one | [toolchain_for_hexagon](https://github.com/qualcomm/toolchain_for_hexagon) 8748b1ae9431 |
| `predicates.patch` | `if !p0` needs parentheses | this repository |
| `picolibc.patch` | other C library headers, stricter compiler | H2 [3b01f706c064](https://github.com/qualcomm/hexagon-hypervisor/commit/3b01f706c0646c5fda33ae1624eaa8f3386285b8) and toolchain_for_hexagon |
| `linker.patch` | lld takes `-mv65` for something else | this repository |
| `lib.patch` | H2's test loader needs a C library for v65, which LLVM does not bring | this repository |

LLVM before 23 does not work: H2 reserves the registers r20 to r28.

## How it works

Linux and the DSP share SMEM item 511, about 66 KB. `app/include/uqd_proto.h`
describes it. Linux cannot send an interrupt to the DSP from user space, so the
DSP looks at a command word: every 100 us for 200 ms after a command, every
millisecond after that.

`app/src/module.c` loads one user program at a time with LLEXT and runs it in
its own thread. The service has the higher priority, so it can end a thread
that takes too long. A crash ends only that thread. A stream of frames runs on
the clock of the DSP, not of Linux.

The core runs at 403.2 MHz. It leaves reset at 19.2 MHz and nothing in Linux
raises it, `app/src/q6clk.c` does.

## What is not protected

The program has the same rights as the firmware. It can overwrite the firmware,
and then only a new start of the DSP helps. The service sees that and does it.
It can also write to every hardware register the DSP can reach, and a wrong
write there can reset the board. How far a hostile program could get was not
tested. Treat code for the DSP like code that runs as root.
