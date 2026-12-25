<div align="center"><img src="assets/beat.svg" alt="A rock, a sheet of paper and scissors on a line of LEDs" width="650"></div>

<h1 align="center">Beat the Board</h1>

<p align="center">Think you're random? The DSP has doubts.</p>

<br><br>

<h2 align="center">Description</h2>

<p align="center">In this example you play rock, paper, scissors against the DSP of your Arduino® UNO™ Q.<br>
It learns from every round, and it locks in its move before you make yours.</p>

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

<p align="center"><b>1.</b> Wait for the padlock on the LED matrix. The board has made its move and locked it in.<br>
<b>2.</b> Click <b>Rock</b>, <b>Paper</b> or <b>Scissors</b>.<br>
<b>3.</b> Play about 30 rounds, and try to be as random as you can.</p>

<p align="center"><b>What you will notice</b></p>

<p align="center">People are rarely as random as they think.<br>
The DSP looks for patterns in your moves, and tells you about the ones it can put into words.</p>

<p align="center"><b>What next?</b></p>

<p align="center">Play one simple pattern on purpose, and watch how quickly the blue line climbs.</p>

<br><br>

## More

The DSP starts with no knowledge about you. It uses your last two rounds to predict the next one, and adjusts itself after every round. Pure luck would be right in one of three rounds. If the blue line climbs above the gray area, it can read you.

Can the board change its move after it has seen yours? No: it shows you a code of its move before you play, and the page checks the code afterwards. You can also play with the keys **R**, **P** and **S**.

All three demos are combined in one App: `examples/studio`.
