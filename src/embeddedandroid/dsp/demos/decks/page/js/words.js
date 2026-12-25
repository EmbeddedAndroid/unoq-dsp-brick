export const KEEP = 'Keep playing when the page is closed';
export const NAMES = { app: 'DSP Studio', mixer: 'Decks' };

// One short line for each control: what it does, and when to use it. % is the deck.
export const SAY = {
  ready: ['Two tracks are ready.', 'They match in tempo and key. Press Play.'],
  next: ['Ready for your first mix?', 'Press the big button and watch the controls move.'],
  more: ['Ready for another mix?', 'Move the crossfader by hand, or press the big button.'],
  ending: ['The track on deck % is ending.', 'Press the big button to mix in the other track.'],
  two: ['Both tracks are playing.', 'Move the crossfader below to blend them.'],
  done: ['That was a mix. Now try it yourself.', 'The next track is loaded. Move the crossfader by hand, or press the button again.'],
  yours: ['You\'re in control.', 'Both tracks are playing. Move the crossfader to blend them.'],
  empty: ['Loading the music.', 'The board is reading your tracks.'],
  both: ['Both decks are playing.', 'Stop one of them first, or press A or B on the track.'],
  coming: ['Deck % starts in a few seconds.', 'The board is decoding this track. Next time it starts right away.'],
  again: 'Select the track again, or try another one.',
  rests: ['Your mix is paused.', 'The music stopped because no page was open. Press Play to continue.'],
  keeps: ['The music keeps playing when you close the page.', 'To stop it, open the page again or press Stop in App Lab.'],
  stops: ['The music stops when you close the page.', 'It fades out after 5 seconds, and you can continue later.'],
  wait: ['This track is not ready yet.', 'The board is analyzing its beat.'],
  drop: ['Drop it on deck A or B.', 'The other deck keeps playing.'],
  load: ['Load this track on deck %.', 'With Sync on, it follows the tempo of the other deck.'],
  play: ['Play: start or stop deck %.', 'With Sync on, it starts on the beat.'],
  cue: ['Cue: return to the first marker.', 'The track waits there until you press Play.'],
  sync: ['Sync: deck % follows the other beat.', 'Want a challenge? Turn it off and match the beats by hand.'],
  nudge: ['Nudge: shift the beat of deck % slightly.', 'Use it when the beats are almost aligned.'],
  jump: ['Jump: go to a saved position.', 'Press an empty marker to save this beat. Hold a saved one to clear it.'],
  cleared: ['Marker cleared.', ''],
  loop: ['Loop: repeat this many beats.', 'Press it again to continue the track.'],
  echo: ['Echo: repeat the sound in time.', 'Try it just before you fade a track out.'],
  room: ['Room: place deck % in a large hall.', 'A little goes a long way.'],
  gate: ['Gate: chop the sound in time.', 'It works best on long, sustained sounds.'],
  strength: ['Strength: the amount of the effect.', 'Start low.'],
  tempo: ['Tempo: play deck % faster or slower.', 'Double-click to reset it.'],
  lock: ['Key lock: keep the pitch.', 'Without it, a faster track also sounds higher.'],
  gain: ['Gain: the input level of deck %.', 'Set it so that both tracks are equally loud.'],
  high: ['High: cymbals and hi-hats.', 'Press the label to mute this range.'],
  mid: ['Mid: voices and melodies.', 'Press the label to mute this range.'],
  low: ['Low: bass and kick drum.', 'For a clean mix, play the bass of one track at a time.'],
  cut: ['Turn this range off or on.', 'Press the label again to switch it.'],
  filter: ['Filter: left keeps the lows, right the highs.', 'Turn it slowly.'],
  fader: ['Volume: the level of deck %.', 'The blue meter shows what the DSP measures.'],
  cross: ['Crossfader: blend from deck A to deck B.', 'In the middle you hear both.'],
  loudness: ['Master volume.', 'It starts low. Turn it up slowly.'],
  whole: ['Jump to any position on deck %.', 'It always lands on the beat.'],
  wave: ['Drag the waveform of deck %.', 'While it plays, this shifts the beat slightly.'],
  deck: ['The controls of deck %.', ''],
  busy: ['All four CPU cores are overloaded.', 'What happens to the music? Listen for 20 seconds.'],
};

// What the big button says while it mixes: until this part, large, small. % comes in, & goes out.
export const STEPS = [
  [.45, 'Deck % comes in without its bass.', 'Two bass lines at once sound muddy.'],
  [.62, 'Now the bass changes sides.', 'Watch the two Low knobs.'],
  [1.01, 'Deck & fades out.', 'Watch the crossfader below.'],
];

export const KEYS = [
  ['Space', 'Play, then mix'], ['← →', 'Crossfader'], ['↑ ↓', 'Master volume'], ['R', 'Record'],
  ['Q  P', 'Play A, play B'], ['W  O', 'Cue'], ['E  I', 'Sync'], ['A S  K L', 'Nudge'],
  ['1 2 3 4', 'Markers of A'], ['7 8 9 0', 'Markers of B'], ['Z X C  B N M', 'Loops of 1, 4 and 16 beats'], ['Double-click', 'Reset a control'],
];

export const ASK = {
  title: 'Allow this App to use the DSP?',
  text: 'The DSP normally handles the headphone output of your board. If you allow this, that output stops working until you restart the board. Your screen and USB audio keep working.',
  yes: 'Allow',
  always: 'Allow, and do not ask again',
};
// Between "Allow" and the mixer. The board says which step it is at.
export const START = {
  title: 'Starting the Mixer.',
  steps: { dsp: 'The DSP is loading its new firmware.', compile: 'The Mixer is moving onto the DSP.', music: 'Linux is opening your first two tracks.' },
  usual: 'Your music is on its way.',
  slow: 'This is taking longer than usual. Please wait a little more.',
  stuck: 'Still no answer from the board. In App Lab, press Stop, then Run. If that does not help, unplug the board and plug it in again.',
  lost: 'The connection to the board is lost. Trying to reconnect.',
  wrong: 'The Mixer cannot start.',
  help: 'Try again. If it still does not start, press Stop in App Lab, then Run. If that does not help, unplug the board and plug it in again.',
  again: 'Try again',
};
