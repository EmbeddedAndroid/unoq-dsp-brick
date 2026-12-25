# How the Mixer works

What happens to the music when all four cores of Linux are busy? Nothing, because the DSP plays it. The App is
[examples/decks](../examples/decks), and its code is in [src/embeddedandroid/dsp/demos/decks](../src/embeddedandroid/dsp/demos/decks).

## Who does what

| | |
|---|---|
| DSP, `decks.c` | plays both tracks, tempo with or without key lock, sync, loops, tones, filter, echo, room, gate, volume, crossfader, the automatic mix, a limiter, meters, the picture for the LEDs |
| Linux, `decode.py`, `analyse.py` | read a file and find its tempo, beats, key and loudness, once for each track |
| Linux, `__init__.py` | sends the music to the DSP before it is needed, passes on every move of a control, writes the recording |
| Page | shows what comes back from the DSP 25 times a second |

The DSP keeps up to 27 seconds of each track in its own memory: 16 seconds ahead, 2 behind, 1.7 at each mark, and a whole loop. Linux can therefore be
many seconds late before you hear it. The waveform shows this part in blue. The grey part is still on Linux.

The state of the controls is on the DSP. That is why you can open the page on the board, a phone and a computer at the same time: all of them show the same
mixer, and the last move counts. If the monitor of the board already plays the music, a new page starts muted. The button with the small screen turns its
sound on. Playing both at once sounds like an echo, because the sound takes about a tenth of a second longer to reach the phone.

## Key lock

Key lock changes the tempo without changing the pitch. The DSP plays the original sound, which slowly drifts away from the new tempo. Before each half beat it
jumps back to a spot with a similar waveform, so that every hit stays complete and in time. This needs the beats of the track: turn it off for music without
a steady beat.

## Loudness

The Mixer starts at a quarter of its range. A limiter at the end of the DSP program keeps every sample below 0.89 of full scale, whatever the controls
say. For the monitor the level is reduced again, to a quarter at most, because you may wear headphones there. Everything that starts, stops or jumps fades in 4 ms, also when
the next jump comes before that is over. `tests/test_decks.py` moves all controls at random and looks for an edge in the sound.

When the DSP hears nothing from Linux for 3 seconds, it fades the music out and waits, because no page could stop it then.
The music continues when Linux is back.

## When the page is closed
The Mixer plays on the board, so it could play on without any page. Most people do not expect that. The music therefore fades out within a second, and both
decks wait where they are, even in the middle of a mix. The next page you open shows the paused mix, and Play continues it. A recording ends at that point
with a complete file. `listeners.py` decides when:

| The last page | the music stops after |
|---|---|
| is closed: it says goodbye | 5 seconds. A page that is loaded again is back before that |
| is gone without a goodbye: no network, a browser that crashed | 2 minutes |
| is on a phone that sleeps, or behind another app | 2 minutes, unless the phone itself plays the sound |
| is in the background on a computer | it does not stop |

The switch **Keep playing when the page is closed** turns this off. The App saves it as the file `keep-playing` in its folder, so it survives a restart. An App
that runs at startup still plays nothing until you press Play.

## Limits

- The Mixer uses one tempo for the whole track. A recording without a steady tempo drifts out of time.
- Tracks of up to 11 minutes and files of up to 200 MB. It accepts no new file if less than 500 MB of storage
  would stay free, and shows how many more tracks fit.
- The tempo that the analysis finds can be half or double. Sync takes this into account and matches every second beat.
- M4A files with copy protection do not play.

## Open the page from a computer

| Way | Needs | Where the page is |
|---|---|---|
| Arduino App Lab on the computer, board at its USB port | App Lab for Windows, macOS or Linux | opens by itself, `http://127.0.0.1:7000` |
| Wi-Fi | board and computer or phone on the same network | `http://NAME.local:7000` or the address of the board |
| `adb forward tcp:7000 tcp:7000` | Android platform tools | `http://localhost:7000` |

App Lab has the fewest steps. A board that starts the App by itself needs only power, no computer: open the page on a phone in the same network, or
connect a monitor and a mouse to the board.

A network over the USB cable, without App Lab, is not set up on Arduino's image. The kernel has the driver for it (NCM), the
gadget of the image only has a serial port and adb.

### As a USB sound card?

Not with the current images. Linux can make a board look like a USB sound card (the UAC2 gadget), and Windows 10 and later, macOS and
Linux need no driver for one. But the kernels of Arduino's images are built without it (`CONFIG_USB_CONFIGFS_F_UAC2` is not set).
It would take that option in the kernel, a second function beside adb in the USB gadget, and a program that moves the sound from the DSP
to it and makes up for the two clocks. We have not tried this.

### MIDI controllers

An idea for later. It needs a USB port in host mode with a hub that has its own power, access to `/dev/snd` for the app, and a table that says
which knob is which for each controller.
