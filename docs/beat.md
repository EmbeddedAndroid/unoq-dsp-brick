# Beat the Board

Think you are random? Play rock, paper, scissors against the DSP. It learns a little after each round and predicts your next move. You only need the
board. Run the example `examples/beat-the-board`, and play with the buttons or the keys R, P and S.

## What it learns

People are bad at being random. Many change their move after a loss, some go around in a circle, and some return to rock. A small neural network with
one layer looks at your last two rounds: what you chose, what the board chose, who won, and how you changed. After each round it adjusts the
weight of each of these clues a little. You find this in the function `learn()` of `demos/beat.c`. The network starts with no knowledge, and **Start over and
forget me** erases what it has learned. All open pages play the same game, so play alone if you want it to learn your habits.

If you really play at random, the DSP has no advantage and stays near 33 %. The grey area in the chart shows where pure luck ends up 95 times out of 100
in any one round. Now and then luck rises above it, for about one player in ten between rounds 30 and 100. That is why the page only claims to have found a
habit when the line is far above the grey area.

## Do people have such habits?

Yes, and researchers have measured them. A study that everybody can read: Zhang, Moisan and Gonzalez,
[Rock-Paper-Scissors Play: Beyond the Win-Stay/Lose-Change Strategy](https://www.mdpi.com/2073-4336/12/3/52), Games 2021. The blue line
shows how well the DSP predicts you. Can you bring it back down?

## It cannot change its move

The DSP chooses its move before you tap. It gives away a code first, the SHA-256 of the move and of a random number, and the page
shows it under "How do I know the board is not cheating?". After your tap it opens the lock: the move and the number. The page computes the code again and compares. A tap counts only
with the code that the page has shown.

This proves that the move was not changed after your tap, for every page that was open before it. It does not prove more: the board could leave a
round out that it has lost. It does not, and you can read the program.

## Time

One round, guessing and learning: 11 millionths of a second on the DSP, 6 on Linux (Arduino's image 20260528-558). Linux is faster. Neither is work.
