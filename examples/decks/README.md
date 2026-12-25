<div align="center"><img src="assets/mixer.svg" alt="Two lines of LEDs that swing through each other" width="650"></div>

<h1 align="center">Mixer</h1>

<p align="center">Mix two songs live. Then overload Linux. Who keeps the beat?</p>

<br><br>

<h2 align="center">Description</h2>

<p align="center">This example turns your Arduino® UNO™ Q into a DJ mixer with two decks.<br>
The DSP plays both tracks, matches their beats and applies the effects. Linux only delivers the music.</p>

<br><br>

<h2 align="center">How to use the example</h2>

<p align="center"><b>1.</b> Run the App by clicking the <b>Run</b> button in the top right corner of App Lab.<br>
The first start takes two to three minutes, because App Lab compiles the sketch.<br>
After that, it takes up to a minute.</p>

<p align="center"><b>2.</b> The App opens automatically in your web browser. You can also open it yourself:<br>
at <a href="http://localhost:7000">http://localhost:7000</a> on the board,<br>
or at <b>http://&lt;board-name&gt;.local:7000</b> on a computer or phone on the same network.<br>
The name of your board is in the bottom left corner of App Lab.</p>

<p align="center"><b>3.</b> The first time, the App asks for permission to use the DSP. Click <b>Allow</b>.</p>

<p align="center"><b>Note:</b> The DSP normally handles the headphone output of your UNO Q,<br>
such as the audio jacks of a UNO Media Carrier.<br>
Once the App uses the DSP, that output stops working until you restart the board.<br>
Click <b>Stop</b> in App Lab to end the App.<br>
Only one App can use the DSP at a time.</p>

<br><br>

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

## More

Drop MP3, WAV, FLAC, OGG or M4A files on the page, or click **Add your music**. This also works on a phone. Your files stay on the board. Click **Record** to save your mix as a WAV file.

When you close the page, the music fades out after 5 seconds and waits for you. If your phone goes to sleep or loses the network, the music can play for up to 2 more minutes. To keep the music running, turn on **Keep playing when the page is closed**.

- **Space:** play, then mix. **Left and Right:** crossfader. **Up and Down:** master volume. **R:** record.
- **Q and P:** play deck A or B. **W and O:** cue. **E and I:** sync. **1 to 4:** markers of deck A. **7 to 0:** markers of deck B. Press **?** to see all shortcuts.

The seven demo tracks are by [Loyalty Freak Music](https://loyaltyfreakmusic.com/) and in the public domain (CC0).

**Start the Mixer with the board:** in App Lab, set this App to run at startup. When the App asks for permission, click **Allow, and do not ask again**. To be asked again, delete the file `do-not-ask` from the App.

All three demos are combined in one App: `examples/studio`.
