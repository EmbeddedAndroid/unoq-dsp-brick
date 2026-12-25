// Every text that explains something: names in the code, other lines to try, and what to do next.
// {Tap} and {tap} become "Click" with a mouse. `word` is a word of the page or of the code, _id_ is a button of LABELS.

export const LABELS = {
	save: 'Save program', undo: 'Undo', restore: 'Restore my changes', steps: 'Show instructions again', normal: 'Normal speed',
	phone: 'Audio output', busy: 'Stress Linux', idle: 'Stop the stress test', dsp: 'Run on DSP',
	cut: 'Cut', play: 'Play drum',
	mix: 'Mix these two', any: 'Mix two random pictures', vary: 'Make variations',
	a: 'This is A', b: 'This is B', c: 'This is C', clear: 'Clear drawing', forget: 'Forget all examples', listen: 'Start listening', deaf: 'Stop listening',
	file: 'Choose an audio file', record: 'Record your voice', stop: 'Stop recording', whistle: 'Add a whistle', quiet: 'Stop the whistle',
};

// If the monitor of the board says that it accepts sound. Nobody can know if it has speakers.
export const KEEP = 'Keep playing when the page is closed';
export const MONITOR = {
	true: 'Your monitor accepts audio. If you hear nothing, check that it has speakers, or connect headphones to its audio jack.',
	false: 'Your monitor reports that it does not accept audio. Connect a USB or Bluetooth speaker, or listen on your phone.',
	null: 'No monitor detected.',
};

// The line at the lower edge of the page
export const NOUN = {drum: 'drum', flame: 'flame', song: 'song'};
export const WORK = {
	cpu: (mine, screen, rest) => `Linux, the App and the browser share the four CPU cores. The App uses ${mine} of the CPU. The browser and the display use ${screen}, and other tasks use ${rest}.`,
	gpu: 'The GPU renders the image for a monitor connected to the board. This value shows how long it is awake, not how hard it works.',
	video: 'The video unit encodes and decodes video. This App does not use it. The value shows how long it is awake.',
	dsp: 'This is how much of the DSP\'s time your program uses, measured on the DSP itself.',
	draws: (much) => ` The browser and the display use ${much}. Open this page on another computer to free up that time.`,
	parts: (mine, screen, rest) => `App ${mine}, browser and display ${screen}, other ${rest}`,
	held: 'The DSP program is paused.',
	linux: (what) => [`Linux is running your ${what} now.`, `It is the same C code, but the CPU has many other things to do. Can it keep time under load? {Tap} _busy_ to find out.`],
	dsp_again: (what) => [`The DSP is running your ${what} again.`, 'The CPU is free for other tasks, and the DSP keeps its timing no matter how busy Linux gets.'],
	late: (what) => [`Your ${what} is competing with eight busy programs for the CPU.`, 'The test runs for 20 seconds. The more a mark leans, the later your frames were. Next, {tap} _dsp_ and repeat the test. What changes?'],
};

// at: lamps, counted from "me". live: the word is as bright as that lamp.
const AIM = {
	drum: {
		me: {say: 'how far this part of the drum has moved from its resting position', at: [[0, 0]], live: 1},
		left: {say: 'how far the point to the left of `me` has moved', at: [[-1, 0]], live: 1},
		right: {say: 'how far the point to the right of `me` has moved', at: [[1, 0]], live: 1},
		up: {say: 'how far the point above `me` has moved', at: [[0, -1]], live: 1},
		down: {say: 'how far the point below `me` has moved', at: [[0, 1]], live: 1},
		pull: {say: 'how strongly the nearby points pull on this one', sides: 1},
		speed: {say: 'how fast this point moves, and in which direction', at: [[0, 0]]},
		tight: {springs: 1},
		ring: {trace: 1},
	},
	flame: {
		x: {say: 'the column, from 1 on the left to 13 on the right'},
		y: {say: 'the row, from 1 at the top to 8 at the bottom'},
		me: {say: 'the simulated heat at this LED. More heat makes it brighter', at: [[0, 0]], live: 1},
		'below[0]': {say: 'the simulated heat at the LED directly below', at: [[0, 1]], live: 1},
		'below[-1]': {say: 'the heat one row down and one column to the left', at: [[-1, 1]], live: 1},
		'below[1]': {say: 'the heat one row down and one column to the right', at: [[1, 1]], live: 1},
		wind: {say: 'a random shift that lets more heat come from one side', at: [[-1, 1], [1, 1]]},
		chance: {say: 'a new random number between 0 and 1 each time'},
		cool: {at: [[0, 0]]},
	},
	song: {
		melody: {say: 'the tune', cols: [3, 6]},
		chords: {say: 'the chords under the tune', cols: [0, 3]},
		drums: {say: 'the kick drum, the snare and the hi-hat', cols: [0, 12]},
		bright: {hz: 1},
		whistle: {cols: [7, 7]},
		bpm: {trace: 1},
	},
	learn: {
		me: {say: 'the brightness of LED `i`, compared with the average of this example'},
		vote: {say: 'how closely the example matches a letter. Around 1 is a match'},
		know: {say: 'the weight of LED `i`: how much it raises or lowers the score of a letter'},
		truth: {say: '1 for the letter you chose, 0 for the other letters'},
		wrong: {say: 'the difference between the target and the score. Zero is a match'},
	},
};

const COMMON = {
	x: {say: 'the column, from 0 on the left to 12 on the right', axis: 'x'},
	y: {say: 'the row, from 0 at the top to 7 at the bottom', axis: 'y'},
	t: {say: 'the time in seconds since the program started', time: 1},
	n: 'the number of the picture, from 0 to 8',
	'finger.x': {say: 'the column where you last pressed on the screen', finger: 1},
	'finger.y': {say: 'the row where you last pressed on the screen', finger: 1},
	'finger.down': {say: '1 while you press an LED on the screen, 0 when you release it', finger: 1},
	'finger.hit': {say: '1 for one moment when you press an LED on the screen', finger: 1},
	'piano.hz': 'the pitch of the piano key, in hertz',
	'piano.down': '1 while you hold a piano key, 0 when you release it',
	'piano.hit': '1 for one moment when you press a piano key',
	'play.pace': {say: 'the speed of the program. 1 is normal speed', time: 1},
	wave: 'rises and falls smoothly between 0 and 1, once for each whole number',
	glow: 'a bright spot that fades towards its edge: x, y, its centre and its size',
	speckle: 'a random number for each LED that never changes',
	clamp: 'keeps a number between the two limits you choose',
	mix: 'blends two values. The third number sets how much of each',
	lamp: '1 if the LED is part of the shape, 0 if you cut it out',
	sinf: 'a sine wave that moves smoothly between -1 and 1',
	cosf: 'a cosine wave: a sine wave that starts a quarter turn ahead',
	hypotf: 'the distance to a point, from how far it is across and down',
	atan2f: 'the direction of a point, from how far it is down and across',
	fabsf: 'turns a negative number into a positive one',
	TAU: 'one full turn in radians, about 6.28',
	noise: 'a hiss: a new random number for each sound sample',
	sine: 'a pure, smooth tone',
	saw: 'a bright, buzzy tone',
	square: 'a hollow tone like in an old video game',
	lowpass: 'keeps the low tones and softens those above the frequency you choose',
	highpass: 'keeps the high tones and softens those below the frequency you choose',
	bandpass: 'keeps the tones near the frequency you choose and softens the others',
	fade: 'starts at 1 and falls to 0 in the time you set',
	smooth: 'makes a value change gradually instead of in one jump',
	echo: 'repeats the sound after a short delay',
	drive: 'makes the sound louder and limits its peaks',
	notes: 'the pitch of the note that plays now',
	tune: 'plays a pattern of notes on a piano',
	chord: 'plays a chord for each note of a pattern',
	pluck: 'plays one note on a piano',
	room: 'makes it sound as if it is played in a room',
	hits: 'starts a sound on the marked steps of a pattern',
	kick: 'the deep sound of a kick drum',
	snare: 'the sharp, rattling sound of a snare drum',
	hat: 'the short, crisp sound of a hi-hat',
	float: 'a number that can have a fraction',
	watch: 'draws a graph next to the code, so you can see how a value changes',
	EACH_LAMP: 'runs the rest of the line once for each of the 104 LEDs',
};

export function aim(world, name) {
	const about = COMMON[name];
	return {...typeof about === 'string' ? {say: about} : about, ...AIM[world]?.[name]};
}
export const liveKey = (at) => `${at[0] + 1}${at[1] + 1}`;
export const liveAt = (world) => Object.values(AIM[world] || {}).filter((i) => i.live).map((i) => i.at[0]);

// The first is the one of the file.
const LINES = {
	drum: [
		['pull', [
			['Four neighbours pull together', 'pull  = left + right + up + down - 4 * me;'],
			['Each row is a string', 'pull  = left + right - 2 * me;'],
			['Bigger bends pull harder', 'pull  = left + right + up + down - 4 * me - 40 * me * me * me;'],
			['Each point pulls back harder', 'pull  = left + right + up + down - 4.6 * me;'],
		]],
		['speed', [
			['The drum rings out', 'speed = speed * ring + tight * pull;'],
			['The sound fades sooner', 'speed = speed * ring * 0.9996 + tight * pull;'],
			['Add a little random motion', 'speed = speed * ring + tight * pull + noise() * 0.00004;'],
		]],
		['me', [
			['Let the drum move freely', 'me    = me + speed;'],
			['Limit how far it dips', 'me    = fmaxf(me + speed, -0.1);'],
			['Weaken each movement a little', 'me    = (me + speed) * 0.9998;'],
		]],
	],
	flame: [
		['me', [
			['The flame drifts sideways', 'me = below[0] * 0.5 + below[-1] * (0.25 + wind) + below[1] * (0.25 - wind);'],
			['Heat rises straight up', 'me = below[0];'],
			['Heat drifts to the right', 'me = below[0] * 0.3 + below[-1] * (0.6 + wind) + below[1] * (0.1 - wind);'],
		]],
		['me', [
			['Each LED cools at random', 'me = me - cool * chance();'],
			['Every LED cools equally', 'me = me - cool * 0.5;'],
			['Cooling speeds up and slows', 'me = me - cool * wave(play.now * 0.00001);'],
		]],
		['me', [
			['Press to add heat', 'me = me + 0.8 * finger.down * glow(x - 1, y - 1, finger.x, finger.y, 2);'],
			['Press to cool the flame', 'me = me - 1.5 * finger.down * glow(x - 1, y - 1, finger.x, finger.y, 4);'],
			['Press to heat a wider area', 'me = me + 0.8 * finger.down * glow(x - 1, y - 1, finger.x, finger.y, 5);'],
		]],
	],
	song: [
		['melody', [
			['Ode to Joy', 'float melody = tune("A4-A4-Bb4-C5-|C5-Bb4-A4-G4-|F4-F4-G4-A4-|A4--G4G4---|A4-A4-Bb4-C5-|C5-Bb4-A4-G4-|F4-F4-G4-A4-|G4--F4F4---");'],
			['Jingle Bells', 'float melody = tune("A4-A4-A4---|A4-A4-A4---|A4-C5-F4--G4|A4-------|Bb4-Bb4-Bb4--Bb4|Bb4-A4-A4-A4A4|A4-G4-G4-A4-|G4---C5---");'],
			["Pachelbel's Canon", 'float melody = tune("A4---G4---|F4---E4---|D4---C4---|D4---E4---|F4-A4-C5-Bb4-|A4-F4-A4-G4-|F4-D4-F4-C4-|Bb3-D4-C4-Bb3-");'],
		]],
		['chords', [
			['Chords for Ode to Joy', 'float chords = chord("F2---x---|C3---x---|D3---x---|F2---C3---|F2---x---|C3---x---|D3---x---|C3---F2---");'],
			['Chords for Jingle Bells', 'float chords = chord("F2-x-x-x-|F2-x-x-x-|F2-x-x-x-|F2-x-x-x-|Bb2-x-x-x-|F2-x-x-x-|G2-x-x-x-|C3-x-x-x-");'],
			["Chords for Pachelbel's Canon", 'float chords = chord("F2-x-C3-x-|D3-x-A2-x-|Bb2-x-F2-x-|Bb2-x-C3-x-");'],
		]],
		['drums', [
			['Soft and slow', 'float drums  = kick(hits("x.......")) * 0.2 + hat(hits("..x...x.")) * 0.03;'],
			['A small band', 'float drums  = kick(hits("x...x...")) * 0.3 + snare(hits("..x...x.")) * 0.06 + hat(hits(".x.x.x.x")) * 0.03;'],
			['Lively', 'float drums  = kick(hits("x..x..x.")) * 0.3 + snare(hits("....x..x")) * 0.08 + hat(hits("xxx.xxx.")) * 0.03;'],
		]],
	],
	learn: [
		['vote', [
			['Use all 104 LEDs', 'EACH_LAMP vote = vote + me[i] * know[i];'],
			['Ignore the six left columns', 'EACH_LAMP vote = vote + (i % 13 > 5) * me[i] * know[i];'],
			['Use every fourth LED', 'EACH_LAMP vote = vote + (i % 4 == 0) * me[i] * know[i];'],
		]],
		['wrong', [
			['Measure how wrong it was', 'wrong = truth - vote;'],
			['Only check if it was right', 'wrong = truth - (vote > 0.5);'],
			['Ignore the score', 'wrong = truth;'],
		]],
		['know', [
			['Add to what it has learned', 'EACH_LAMP know[i] = know[i] + quick * wrong * me[i];'],
			['Forget a little each time', 'EACH_LAMP know[i] = know[i] * 0.98 + quick * wrong * me[i];'],
			['Learn from bright LEDs only', 'EACH_LAMP know[i] = know[i] + quick * wrong * fmaxf(me[i], 0);'],
		]],
	],
};

const FAMILIES = [
	['sine', 'saw', 'square'],
	['lowpass', 'bandpass', 'highpass'],
	['kick', 'snare', 'hat'],
	['sinf', 'cosf'],
];

const tight = (s) => s.replace(/\s+/g, ''), bare = (s) => tight(s).replace(/[\d.]+/g, '#');
const names = (s) => s.replace(/"[^"]*"/g, '').match(/[A-Za-z_]\w*/g) || [];

// A tune needs its own chords: they change with it, if nobody has written other ones
export function partner(code, source) {
	const [[, tunes], [, chords]] = LINES.song, nth = tunes.findIndex(([, tune]) => tune === code);
	const now = nth >= 0 && source.split('\n').find((line) => chords.some(([, known]) => tight(known) === tight(line)));
	return now && {now, code: chords[nth][1]};
}

// Also for copies of a program, if they have the same names
export function choices(world, line, word, source) {
	const list = (LINES[world] || Object.values(LINES).flat()).filter(([name]) => name === word && RegExp(`^\\s*((float|EACH_LAMP)\\s+)?${name}(\\[i\\])?\\s*=`).test(line));
	const same = list.find(([, all]) => all.some(([, code]) => bare(code) === bare(line))) || (list.length === 1 && list[0]);
	if (same) {
		const known = new Set([...names(source), ...Object.keys(COMMON), 'fmaxf', 'fminf']);
		const fits = same[1].filter(([, code]) => names(code).every((n) => known.has(n)));
		if (fits.length > 1) return fits.map(([title, code]) => ({title, code, line: true, now: tight(code) === tight(line)}));
	}
	return FAMILIES.find((f) => f.includes(word))?.map((w) => ({title: w, code: COMMON[w], word: w, now: w === word}));
}

export const RULE = {
	drum: 'These three lines make the drum vibrate, 48,000 times per second.',
	flame: 'These three lines update the simulated heat at each LED, 50 times per second.',
	song: 'These lines play the melody, the chords and the drums. A dash holds a note. A dot is a rest.',
	seeds: 'One line of C draws each picture.',
	learn: 'These three lines check each example and learn from every mistake.',
};

// Above the lamps: what to do with them, and what the board does
export const SIGNS = {
	drum: ['{Tap} the LEDs on this screen to play.'],
	flame: ['Press and hold an LED on this screen.'],
	song: ['Press and hold a column of LEDs on this screen.'],
	seeds: ['{Tap} the pictures you like.', 'Your board shows the last one.'],
	learn: ['Draw here.'],
	none: ['This shows the LED matrix on your board.', 'It shows the output of your DSP program.'],
	board: 'The LEDs on your board show the same pattern.',
	cut: 'Drag across the LEDs to remove or restore them.',
};

// One thing to do at a time: what did() gets, a sentence, and a second one
const DUTY = [
	['typed', 'Now edit the code yourself.', '{Tap} a line and start typing. If your code does not compile, the last working version keeps running.'],
	['kept', 'Your code is running on the board.', '{Tap} _save_ to keep this version as a C file in your App.'],
];
export const STEPS = {
	drum: [
		['hit', '{Tap} an LED on this screen.', 'You\'re about to hit a drum. Watch the wave spread, here and on your board. {DSP The DSP calculates every point of it.}'],
		['knob', 'Drag `tight` to the right.', 'This changes a number in the C code while it runs. A tighter drum has a higher pitch. You can drag anything underlined in orange.'],
		['heard', '{Tap} the drum again.', 'Can you hear the difference? Try moving `tight` the other way too.'],
		['swap', '{Tap} `pull` and select another line of code.', 'Each one makes the drum vibrate differently. The board compiles your choice while the old version keeps playing.'],
		['slow', 'Drag `time` to the mark on the right.', 'The LEDs show the vibration 96 times slower than you hear it. At the mark, the sound slows down to match. {Tap} the drum again and watch the sound move.'],
		['cut', '{Tap} _cut_ to reshape the drum.', 'What does a triangular drum sound like? Drag across the LEDs to remove them, then {tap} _play_.'],
		...DUTY,
	],
	flame: [
		['feed', 'Press and hold an LED on this screen.', 'You add heat, and the flame grows, here and on your board.'],
		['rain', 'Drag `rain` to the right.', 'Rain cools the flame. Drag it back to zero, and the fire returns from the bottom.'],
		['busy', 'What happens when Linux is overloaded?', '{Tap} _busy_ to load all four CPU cores for 20 seconds, then compare the timing of the two rows. {DSP Does the flame stutter?}'],
		['swap', '{Tap} `me` at the start of a line.', 'Select another rule for how heat rises, cools down, or follows your finger.'],
		...DUTY,
	],
	song: [
		['piano', 'Play along on the piano.', '{Tap} the keys. {mouse Or type H H U K K U H G, the opening of the melody.}'],
		['swap', '{Tap} `melody` and select another tune.', 'The music keeps playing while the board compiles, and the chords change to match.'],
		['beat', '{Tap} a dot in the drum pattern.', 'An x is a hit and a dot is a rest. The step in blue is playing now.'],
		['pitch', 'Drag a note of the melody.', 'Drag up for a higher note and down for a lower one. You hear it the next time the melody comes around.'],
		['whistle', '{Tap} _whistle_.', 'This adds a whistle to the music. Which column stays lit? {Tap} _whistle_ again to stop it.'],
		['rub', 'Press and hold the column that stays lit.', '{who} filters that frequency out of the music until you release it.'],
		...DUTY,
	],
	seeds: [
		['like', '{Tap} two pictures you like.', 'Your board shows the last one you selected. {Tap} a picture again to deselect it.'],
		['sow', '{Tap} _mix_.', 'Your two pictures stay. Their code combines into seven new ones.'],
		['num', 'Drag an orange number in the code.', 'One number can change the whole picture. How far can you push it?'],
		...DUTY,
	],
	learn: [
		['draw', 'Draw a circle on this screen.', 'Use {hand} and as many strokes as you like. Your board shows the drawing too.'],
		['first', '{Tap} _a_.', 'This makes your drawing the first example of A.'],
		['other', 'Draw a cross.', 'Then {tap} _b_. The DSP learns to tell the two shapes apart.'],
		['ask', 'Draw one of the two again, somewhere else.', 'Does the DSP recognize it? After a second it shows the letter, or a question mark if it is not sure.'],
		['word', 'Teach it a spoken word.', '{Tap} _listen_ and say a word. The LEDs show its sound from left to right, with high tones at the top. Then {tap} a letter for it.'],
		['swap', '{Tap} `wrong` and select another line.', 'This changes how the DSP learns from mistakes. It keeps your examples and starts learning again.'],
		...DUTY,
	],
};
export const allNames = Object.keys(COMMON).filter((n) => n.length > 1);
