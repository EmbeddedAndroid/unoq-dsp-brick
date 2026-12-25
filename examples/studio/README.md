<div align="center"><img src="assets/sea.svg" alt="A sea of blue LEDs, and one orange LED above it" width="650"></div>

<div align="center"><img src="assets/name.svg" alt="DSP Studio" width="650"></div>

<p align="center">Meet the third brain in your UNO Q. Go on, give it something to do.</p>

<div align="center"><img src="assets/beat.svg" alt="A rock, a sheet of paper and scissors on a line of LEDs" width="650"></div>

<p align="center"><b>Beat the Board</b><br>Think you're random? The DSP has doubts.</p>

<div align="center"><img src="assets/mixer.svg" alt="Two lines of LEDs that swing through each other" width="650"></div>

<p align="center"><b>Mixer</b><br>Mix two songs live. Then overload Linux. Who keeps the beat?</p>

<div align="center"><img src="assets/led.svg" alt="Rings of light spread from one tap" width="650"></div>

<p align="center"><b>LED Studio</b><br>Play a drum made of light, and rewrite its code as it rings.</p>

<br><br>

<h2 align="center">Description</h2>

<p align="center">Your Arduino® UNO™ Q has a microprocessor for Linux and a microcontroller for your sketches.<br>
Most projects stop there. The one we'd like you to meet is the Qualcomm® Hexagon™ DSP.</p>

<p align="center">It is built for signals such as sound, and it keeps its timing no matter how busy Linux gets.<br>
This App gives you three ways to put it to work.</p>

<br><br>

<h2 align="center">How to use the example</h2>

<p align="center"><b>1.</b> Run the App by clicking the <b>Run</b> button in the top right corner of App Lab.<br>
The first start takes two to three minutes, because App Lab compiles the sketch.<br>
After that, it takes up to a minute.</p>

<p align="center"><b>2.</b> The App opens automatically in your web browser. You can also open it yourself:<br>
at <a href="http://localhost:7000">http://localhost:7000</a> on the board,<br>
or at <b>http://&lt;board-name&gt;.local:7000</b> on a computer or phone on the same network.<br>
The name of your board is in the bottom left corner of App Lab.</p>

<p align="center"><b>3.</b> Choose a demo and click <b>Start</b>.<br>
The first time, the App asks for permission to use the DSP. Click <b>Allow</b>.</p>

<p align="center"><b>4.</b> Click <b>All demos</b> in the top left corner to try another one.</p>

<p align="center"><b>Note:</b> The DSP normally handles the headphone output of your UNO Q,<br>
such as the audio jacks of a UNO Media Carrier.<br>
Once the App uses the DSP, that output stops working until you restart the board.<br>
Click <b>Stop</b> in App Lab to end the App.<br>
Only one App can use the DSP at a time.</p>

<br><br>

<h2 align="center">Beat the Board</h2>

<p align="center">Rock, paper, scissors against a DSP that takes notes.</p>

<div align="center"><img src="assets/shot-beat.webp" alt="Your move and the move of the board on the LED matrix, and the result" width="650"></div>

<br>

<p align="center"><b>Try it</b></p>

<p align="center"><b>1.</b> Wait for the padlock on the LED matrix. The board has made its move and locked it in.<br>
<b>2.</b> Click <b>Rock</b>, <b>Paper</b> or <b>Scissors</b>.<br>
<b>3.</b> Play about 30 rounds, and try to be as random as you can.</p>

<p align="center"><b>What you will notice</b></p>

<p align="center">People are rarely as random as they think.<br>
The DSP looks for patterns in your moves, and tells you about the ones it can put into words.</p>

<p align="center"><b>What next?</b></p>

<p align="center">Play one simple pattern on purpose, and watch how quickly the blue line climbs.</p>

<br><br>

<h2 align="center">Mixer</h2>

<p align="center">Two tracks, two decks, and one button that shows you how it's done.</p>

<div align="center"><img src="assets/shot-mixer.webp" alt="In the middle of a mix: the page says that the bass changes sides" width="650"></div>

<br>

<p align="center"><b>Try it</b></p>

<p align="center"><b>1.</b> Click <b>Play</b>.<br>
<b>2.</b> Click <b>Mix into B</b>. The button shows <b>Mixing</b> while the controls move by themselves.<br>
<b>3.</b> Click <b>Stress Linux</b> to load all four CPU cores for 20 seconds.</p>

<p align="center"><b>What you will notice</b></p>

<p align="center">The music doesn't mind.</p>

<p align="center">The DSP plays it, not Linux, and it keeps up to 16 seconds of audio ready in its own buffer.</p>

<p align="center"><b>What next?</b></p>

<p align="center">Drop your own music on the page and mix it yourself.</p>

<br><br>

<h2 align="center">LED Studio</h2>

<p align="center">Five small DSP programs that make light and sound: Drum, Flame, Song, Seeds and Learn.</p>

<div align="center"><img src="assets/shot-led.webp" alt="The LEDs of the drum after a tap, next to its three lines of C code" width="650"></div>

<br>

<p align="center"><b>Try it</b></p>

<p align="center"><b>1.</b> Open <b>Drum</b> and click an LED.<br>
<b>2.</b> Drag the orange word <b>tight</b> to the right, and click again. You've just changed C code while it was running.<br>
<b>3.</b> Drag <b>time</b> to the mark on the right, and click the drum again. The sound is now as slow as the LEDs.</p>

<p align="center"><b>What you will notice</b></p>

<p align="center">You can see a sound move. Three lines of C make the drum vibrate, 48,000 times per second.</p>

<p align="center"><b>What next?</b></p>

<p align="center">Click <b>pull</b> in the code and turn the drum into eight strings.</p>

<br><br>

## More

<details><summary>Beat the Board: how it learns, and why it cannot cheat</summary>

The DSP starts with no knowledge about you. It uses your last two rounds to predict the next one, and adjusts itself after every round. Pure luck would be right in one of three rounds. If the blue line climbs above the gray area, it can read you.

<div align="center"><img src="assets/shot-beat-learned.webp" alt="The prediction rate of the DSP, and the habit it has found" width="650"></div>

Can the board change its move after it has seen yours? No: it shows you a code of its move before you play, and the page checks the code afterwards. You can also play with the keys **R**, **P** and **S**.

</details>

<details><summary>Mixer: your own music, recording and keyboard shortcuts</summary>

Drop MP3, WAV, FLAC, OGG or M4A files on the page, or click **Add your music**. This also works on a phone. Your files stay on the board. Click **Record** to save your mix as a WAV file.

<div align="center"><img src="assets/shot-mixer-own.webp" alt="The track list, which starts with Add your music" width="650"></div>

When you close the page, the music fades out after 5 seconds and waits for you. If your phone goes to sleep or loses the network, the music can play for up to 2 more minutes. To keep the music running, turn on **Keep playing when the page is closed**.

- **Space:** play, then mix. **Left and Right:** crossfader. **Up and Down:** master volume. **R:** record.
- **Q and P:** play deck A or B. **W and O:** cue. **E and I:** sync. **1 to 4:** markers of deck A. **7 to 0:** markers of deck B. Press **?** to see all shortcuts.

The seven demo tracks are by [Loyalty Freak Music](https://loyaltyfreakmusic.com/) and in the public domain (CC0).

</details>

<details><summary>LED Studio: write your own five lines of C</summary>

Click **Show full code**, delete everything, and enter this program:

```c
#include <unoq_play.h>
float light(float x, float y, float t)
{
	return sinf(hypotf(x - 6, y - 3.5) - 4 * t);
}
```

Rings of light spread across the LED matrix. What happens if you replace the `4` with a `-4`? Click **Save program** to keep your version as a C file in the `dsp` folder of this App.

<div align="center"><img src="assets/shot-own.webp" alt="Rings of light on the LED matrix, next to the five lines of C" width="650"></div>

If your code does not compile, the page shows you the line and explains the problem, while the last working version keeps running.

Curious how the DSP compares with Linux? Open **Flame**, select **Linux** next to **Run on**, and click **Stress Linux**. Then repeat the test on the DSP and compare the timing.

</details>

<details><summary>How it works</summary>

Three processors share the work:

- **DSP:** runs the C code of each demo. It plays and mixes the audio, learns your habits, and calculates the pattern for the LED matrix.
- **Microprocessor (Linux):** serves the web interface, stores your files, and compiles your C code for the DSP. The Python code is in `python/main.py`.
- **Microcontroller:** drives the LED matrix. The sketch is in `sketch/sketch.ino`.

Each demo runs in its own process. When you switch, the previous one is stopped completely before the next one starts.

</details>

<details><summary>Bricks and hardware</summary>

**Bricks:** `dsp` runs C code on the DSP. `web_ui` serves the web interface.

**Hardware:** an Arduino UNO Q with 2 GB or 4 GB of RAM. For sound, use a monitor that accepts audio, a USB or Bluetooth speaker, or the computer or phone that shows the page.

</details>

<details><summary>Use it on your phone</summary>

All open pages show the same demo, so your phone becomes a remote control for the board.

<div align="center"><img src="assets/shot-phone.webp" alt="The Mixer on a phone" width="280"></div>

</details>

<details><summary>No sound?</summary>

- **On a phone or another computer:** the page can play the audio itself. In the Mixer, click the icon with the small screen.
- **On a monitor:** turn it on before you start a demo, and turn up its volume. It has to accept audio over HDMI or DisplayPort, and your USB-C adapter has to pass it on.
- **No speakers in the monitor?** Many monitors only have an audio jack. Connect your headphones there.
- **In LED Studio on the board:** click the speaker icon at the top to select the audio output and play a test sound.

</details>

<details><summary>The page does not open?</summary>

- The first start takes two to three minutes. After that, open [http://localhost:7000](http://localhost:7000) on the board.
- Another App may be using the same address. Stop all other Apps.
- On a phone, check that it is on the same network as the board, and include `http://` in the address.
- If the page says "The board is not responding", check in App Lab whether the App is still running. Click **Stop**, then **Run**.
- If a demo stays on "Starting" for more than a minute, click **Stop**, then **Run**. If that does not help, or if the page asks for it, unplug the board and plug it in again. Don't use the restart menu: in rare cases, a sound driver of Linux crashes when the App takes over the DSP, and a restart hangs then.

</details>

<details><summary>App Lab stays on "Running..."?</summary>

If App Lab no longer reacts, close its window and open it again. The App keeps running while App Lab is closed. On a board with 2 GB of memory, closing the window also frees 200 to 400 MB.

</details>

<details><summary>Security</summary>

Anyone in your network who can open the page can use the App, and can change and run code on the DSP. Only run DSP code that you trust.

</details>
