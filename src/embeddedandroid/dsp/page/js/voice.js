// What the page says: large what to do now, and under it what has just happened.
import {$, $$, act, clock, full, looks, make, plain, S, store} from './page.js';
import {LABELS, STEPS} from './words.js';
import {grab, knobMove} from './hands.js';
import {leverMove, normalSpeed} from './rail.js';
import {agree, comparing, fails, loads, mistake, onWay, undo, waits} from './run.js';
import {sign} from './stage.js';
import {tie} from './ties.js';
import {lineName, rate} from './rule.js';
import {showSound} from './phone.js';

let news = null; // [large, small, only read aloud]
export let pointed = null; // [a word of the code, what it means]
let newsAt = 0, stays = false, over;
const done = new Set(JSON.parse(store.did || '[]'));
let old = new Set(done); // before this page was opened, perhaps by somebody else
const DO = {save: () => $('keep').click(), restore: undo, undo, phone: showSound, normal: normalSpeed, steps: fromTheStart, dsp: () => $('runner').querySelector('button').click()};
const press = (id) => DO[id] || (() => $$('[data-act]').find((b) => b.dataset.act === id)?.click());

export function pointAt(words) {
	pointed = words;
	rate();
}
// `keep`: until something else happens to the program
export function tell(say, note, keep = false, ms = 20000) {
	const mine = news = [say, note];
	newsAt = clock();
	stays = keep;
	clearTimeout(over);
	if (!keep) over = setTimeout(() => news === mine && forget(), ms);
	voice();
}
export function forget() {
	news = null;
	stays = false;
	voice();
}
export const endOffer = () => stays && forget();

const name = (what) => `${S.world}.${what}`;
export const isDone = (what) => done.has(name(what));
const write = () => { store.did = JSON.stringify([...done]); };
export function did(what, keepNews) {
	const before = isDone(what);
	if (!keepNews && !stays && (!before || clock() - newsAt > 5000)) news = null;
	if (!before) {
		done.add(name(what));
		old.clear();
		write();
		if (what === 'hit' && S.silent && !stays) tell('You can see the drum here, but not hear it.', 'Choose where you want to hear it: _phone_');
	}
	voice();
}
function fromTheStart() {
	for (const one of done) if (one.startsWith(name(''))) done.delete(one);
	write();
	old = new Set(done);
	forget();
}
export function praise() {
	if (S.stale) return;
	const again = isDone('typed');
	did('typed');
	tell('Your change is running.', again ? '{who} is running your new code.' : '{Tap} _save_ to keep it as a C file in your App.', false, again ? 4000 : 20000);
}
export const SEEN = ['The sound now matches the speed of the animation.', 'Each pulse of light is one vibration of the drum. The pitch may be too low to hear. _normal_'];
export const unsee = () => news?.[0] === SEEN[0] && forget();

function step() {
	if (S.live) return ['Say one word.', 'The microphone is on. Then {tap} the letter the word belongs to. _deaf_'];
	const steps = STEPS[S.world] && !looks.contains('whole') && RegExp(`^// ${S.world}:`, 'i').test(S.src) ? STEPS[S.world] : STEPS.drum.slice(-2); // they are about the main lines of our own programs
	const [what, say, note] = steps.find(([what]) => !isDone(what) && !(what === 'kept' && $('keep').hidden) && !(what === 'word' && !navigator.mediaDevices)) || [];
	if (what === 'slow' && S.pace < 0.02) return ['{Tap} the drum now.', 'Watch the wave travel across the LEDs. The tone is just as slow, so it may be too low to hear.'];
	if (what === 'heard' && S.silent) return [say, 'Watch how the pattern has changed. To hear it, open this page on your phone.'];
	if (what === 'heard' && S.pace < 0.5) return [say, 'Watch how the pattern has changed. To hear the drum, go back to _normal_.'];
	const again = [...old].some((one) => one.startsWith(name(''))) || (!what && isDone('swap')) ? ' _steps_' : '';
	if (what) return [say, note + again];
	// At the end: what the file says about itself
	const [, first = '', more = ''] = /^\/\/\s*(?:\w+: )?([^.\n]+\.?)[ \t]*([^\n]*)/.exec(S.src) || [];
	return [full(first), more + again].map((text) => text.replace(/Tap or click/g, '{Tap}').replace(/tap or click/g, '{tap}'));
}

function trouble() {
	if (S.shut) return ['The board cannot show this page.', `${S.shut}.`];
	if (!S.up && S.bye) return S.bye.split(/(?<=stopped\.) /);
	if (S.held) return ['The DSP program is paused.', '{Tap} Resume next to the LED matrix to continue.'];
	if (!S.up && (mistake?.kind === 'ask' || noDsp() || S.begins)) return ['The connection to the board is lost.', 'Trying to reconnect.'];
	if (!S.up && S.stale) return ['The connection to the board is lost.', 'You see the last frame the board sent. Trying to reconnect.'];
	if (loads()) return ['Loading the next program.', 'The board is compiling it for the DSP.'];
	if (S.begins) return [`Starting ${S.name}.`, `${BEGINS[S.begins]}${clock() - S.since > 20000 ? ' This is taking longer than usual. If nothing happens, press Stop in App Lab, then Run. If that does not help, unplug the board and plug it in again.' : ''}`];
	if (mistake?.kind === 'ask') return [`Allow ${S.name} to use the DSP?`, `The DSP normally handles the headphone output of your board. If you allow this, that output stops working until you restart the board. Your screen and USB audio keep working.`];
	if (noDsp()) return ['The DSP does not start.', mistake.text.replace(/^The DSP does not start: (.)/, (_, first) => first.toUpperCase())];
	if (comparing() && !onWay() && !fails()) return ['This is the version before your last change.', 'Release the button, or wait three seconds, to return to your version.'];
	return null;
}
const BEGINS = {dsp: 'The DSP is loading its new firmware.', compile: 'Your program is moving onto the DSP.'};
export const noDsp = () => mistake?.kind === 'refused' && mistake.text.startsWith('The DSP does not start: ');
function wrong() {
	if (!mistake || noDsp() || mistake.kind === 'ask') return null;
	if (waits) return ['The board is compiling your change.', 'You can keep editing.'];
	if (mistake.kind === 'refused') return ['{who} cannot run this program.', mistake.text];
	if (mistake.kind === 'compile') return ['Your code does not compile yet.', `${mistake.line ? `Check ${lineName(mistake.line)}. ` : ''}The last working version is still running.`, mistake.text];
	return [mistake.kind === 'code' ? '{who} stopped your program.' : 'The board could not run your change.', `${mistake.text} The last working version keeps running. _undo_`];
}

const shown = {};
let was; // the trouble before
export function voice() {
	const bad = trouble(), large = bad || step(), small = (!(S.bye && !S.up) && (news || wrong())) || ['', ''];
	const texts = {say: large[0], note: large[1], new: small[0], what: small[1]};
	for (const [id, text] of Object.entries(texts)) {
		const now = plain(text);
		if (shown[id] !== now) speak($(id), shown[id] = now);
	}
	if (looks.toggle('trouble', !!bad) && bad[0] !== was && !comparing()) scrollTo({top: 0}); // it is above the code
	was = bad?.[0];
	looks.toggle('news', !!small[0]);
	$('news').hidden = !small[0];
	$('start').hidden = !S.up || !!S.begins || large[0] !== bad?.[0] || mistake?.kind !== 'ask';
	$('moves').hidden = !S.begins || large !== bad;
	$('why').hidden = !$('start').hidden || !!S.begins; // nothing plays yet
	const aloud = plain([...large, ...small].join(' ')).replace(PIECES, (_, word, id) => word || LABELS[id]).trim();
	if ($('live').textContent !== aloud) $('live').textContent = aloud;
	sign();
}
$('start').onclick = agree;

// `word` is one of the page or of the code, _id_ is a button of LABELS
const PIECES = /`([^`]+)`|(?<!\w)_([a-z]+)_(?!\w)/g;
function speak(box, text) {
	const kids = [];
	let from = 0;
	for (const m of text.matchAll(PIECES)) {
		kids.push(text.slice(from, m.index), m[1] ? wordButton(m[1]) : act(LABELS[m[2]], press(m[2])));
		from = m.index + m[0].length;
	}
	box.replaceChildren(...kids, text.slice(from));
}
function wordButton(word) {
	const target = () => word === 'time' ? $('time') : wordOnPage(word);
	const move = S.knobs[word] ? knobMove(word) : word === 'time' && leverMove;
	const go = () => target()?.[target().matches('.swap') ? 'click' : 'focus']();
	const b = make('button', {
		className: 'move word', textContent: word,
		onpointerenter: () => tie(word, target()),
		onpointerleave: () => tie(null),
		onpointerdown: (p) => move && grab(p, b, move, $('voice'), go), // these words change during the drag
		onclick: (c) => (move && c.detail) || go(),
	});
	return b;
}
function wordOnPage(word) {
	const all = $$('#rule [data-from], #captions [data-from], #extras .move');
	return all.find((e) => (e.dataset.knob || e.textContent) === word && (e.matches('.move, .swap') || e.tabIndex >= 0));
}
