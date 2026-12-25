// Song: The DSP plays a tune, and the LED matrix shows how loud each tone is.
//
// Low tones are on the left, high ones on the right. Hold an LED down and the
// filter takes out the tones of its column. Drop a music file on the page and
// it goes through the same filter.
//
// The tune is the Ode to Joy by Ludwig van Beethoven, from 1824.

#include <unoq_play.h>

KNOB(bpm, 104, 50, 180); // This sets the tempo in beats per minute. Higher numbers play faster.
KNOB(bright, 2500, 300, 8000); // A higher setting lets more of the melody's high tones through.
KNOB(whistle, 0, 0, 0.2); // This sets the volume of the whistle. Set it to zero to stop it.

static float tone(float column) // the tone in the middle of a column, in Hz
{
	return 94 * powf(2, (column + 1) * 0.505);
}

float sound(float t)
{
	tempo(bpm / 2); // two steps are one beat

	//[ the song
	float melody = tune("A4-A4-Bb4-C5-|C5-Bb4-A4-G4-|F4-F4-G4-A4-|A4--G4G4---|A4-A4-Bb4-C5-|C5-Bb4-A4-G4-|F4-F4-G4-A4-|G4--F4F4---");
	float chords = chord("F2---x---|C3---x---|D3---x---|F2---C3---|F2---x---|C3---x---|D3---x---|C3---F2---");
	float drums  = kick(hits("x.......")) * 0.2 + hat(hits("..x...x.")) * 0.03;
	//]

	float you = pluck(piano.hz, piano.hit) * 0.4;
	float all = song.on ? song.now + you : room(lowpass(melody, bright, 0) * 0.5 + chords * 0.3 + you, 0.25) + drums;

	all += sine(tone(7)) * whistle;

	static float out;
	if (play.now % 32 == 0)
		out = tone(roundf(finger.x)) / play.pace; // slow motion makes all tones lower
	return all - finger.down * bandpass(all, out, 0.9) * 0.236;
}

float light(float x, float y, float t)
{
	return clamp(bar(x) * 11 - (7 - y), 0, 1);
}
