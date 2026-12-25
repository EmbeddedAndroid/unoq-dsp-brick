# DSP Studio on your Arduino UNO Q

DSP Studio puts the third brain in your UNO Q to work: play rock, paper, scissors against it, mix music, and program it in C while it runs.

**What you need:** an Arduino UNO Q with App Lab and 800 MB of free storage. The installer does not flash the board, and it does not ask for a password.

1. Copy `NAME.tar` to the home folder of your board. Then open a terminal on the board and run:
   `cd ~ && tar xmf NAME.tar && sh NAME/install.sh`
2. Open App Lab, select **DSP Studio** and click **Run**. The first start takes two to three minutes, because App Lab compiles the sketch.
3. The App opens automatically in your web browser. Choose a demo and click **Start**.

**Updating?** An older version of DSP Studio is replaced. Your programs, music, markers and settings are kept. If you had Beat the Board and the Mixer as separate Apps, they are now part of DSP Studio.

**To undo the installation** and restore what was there before, run `sh ~/NAME/back.sh`
