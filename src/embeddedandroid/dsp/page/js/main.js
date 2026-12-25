// Start, and the buttons at the top and of the program.
import {$, abs, captions, chosen, clock, keys, large, looks, newHand, on, question, rect, root, S, store} from './page.js';
import {connect, leave} from './link.js';
import {mute, muted, wake} from './sound.js';
import {theme} from './lamps.js';
import {lineOf} from './code.js';
import {hearBefore, hearMine, hurry, noAnswer, startAgain, undo} from './run.js';
import {forget, tell, voice} from './voice.js';
import {draw} from './rule.js';
import {close, edit, editor, open, shut} from './write.js';
import {print} from './stage.js';
import {ties} from './ties.js';
import {fit} from './layout.js';
import {closeSheet} from './choose.js';
import {beats, extras} from './extras.js';
import {repaint} from './learn.js';
import {paceWords, showHeld} from './rail.js';
import {arrived} from './music.js';
import {BRICK, keep, onFrame, onMessage, trace} from './board.js';
import {showMute, showSound} from './phone.js';

$('mute').onclick = () => {
	if (S.here !== false) return S.here && showSound();
	mute(!muted());
	showMute();
};

function paint(light) {
	root.dataset.theme = light ? 'light' : 'dark';
	theme();
	print.renew();
	beats?.draw();
	repaint();
	trace();
}
$('theme').onclick = () => {
	paint(root.dataset.theme === 'dark');
	store.theme = root.dataset.theme;
};
matchMedia('(prefers-color-scheme: light)').onchange = (e) => store.theme || paint(e.matches);

$('undo').onclick = undo;
$('again').onclick = () => {
	S.likes = [];
	if (editor) close(true);
	looks.remove('whole');
	startAgain();
};
$('whole').onclick = () => editor?.whole ? shut() : open(chosen().length ? lineOf(S.src, chosen().at(-1).from) : 0);
$('done').onclick = () => close(false, true);
$('keep').onclick = () => {
	let name = S.world.replaceAll('-', ' '); // your own program goes back into its file
	if (BRICK.includes(name)) for (let n = 1; name === S.world || S.worlds.includes(name.replaceAll(' ', '-')); n++) name = `my ${S.world}${n > 1 ? ` ${n}` : ''}`;
	const form = question({value: name, placeholder: name, maxLength: 30, size: 9, ariaLabel: 'Name of your program'}, 'Save', (name) => {
		hurry();
		keep(name);
	});
	$('worlds').querySelector('form')?.remove();
	$('worlds').append(form);
	keys(form, {Escape: 1}, () => {
		form.remove();
		forget();
		$('keep').focus();
	});
	form.elements[0].select();
	form.scrollIntoView({inline: 'end', block: 'nearest'});
	tell('Name your program.', 'Type a name at the top of this page. The App saves your program as a C file in its dsp folder.');
};

// Whatever happens to the button, the new program comes back.
const before = $('before');
let heldAt = 0, tapped = null; // after a tap it comes back by itself
on(before, 'pointerdown', (e) => {
	if (e.button) return;
	e.preventDefault();
	before.setPointerCapture(e.pointerId);
	before.focus({preventScroll: true}); // it ends when somebody goes on
	heldAt = clock();
	tapped = clearTimeout(tapped);
	hearBefore();
});
keys(before, {Enter: 1}, hearBefore);
on(before, 'keyup contextmenu', (e) => e.preventDefault()); // else Space clicks, and a long press opens a menu
on(before, 'pointerup', () => {
	if (clock() - heldAt < 300) tapped = setTimeout(mine, 3000);
});
function mine() {
	tapped = clearTimeout(tapped);
	hearMine();
}
on(before, 'keyup pointerup pointercancel lostpointercapture', () => tapped || mine());
on(before, 'blur', mine);
on(window, 'blur', mine);
on(window, 'pagehide', () => { mine(); leave(); }); // in this order: the goodbye closes the line
on(document, 'visibilitychange', () => document.hidden && mine());
// A screen reader only clicks.
on(before, 'click', (e) => {
	if (e.detail) return;
	hearBefore();
	tapped = setTimeout(mine, 3000);
});

on(window, 'keydown', (e) => {
	if (e.key === 'Escape') closeSheet(true);
	if (!(e.ctrlKey || e.metaKey) || e.key !== 'z' || e.target.closest('input, .cm-editor')) return;
	e.preventDefault();
	undo();
});

on($('rule'), 'click', (e) => {
	const line = e.target.closest('.ln');
	if (editor || !line || e.target.closest('button, .move, .mistake')) return;
	if (e.pointerType === 'touch' && e.target.matches('.name') && document.activeElement !== e.target) return; // the word says what it means
	const word = e.target.closest('[data-from]'), b = word && rect(word);
	edit(abs(word ? +word.dataset.from + Math.round((e.clientX - b.left) / b.width * word.textContent.length) : +line.dataset.end));
});
on($('captions'), 'click', (e) => {
	const word = e.target.closest('.cap [data-from]');
	if (word && !e.target.closest('button, .move')) open(lineOf(S.src, abs(+word.dataset.from)));
});

theme();
showMute();
connect({
	frame: onFrame, message: onMessage,
	line(up, why) {
		S.up = up;
		S.shut = why; // the board does not want this page
		if (!up) {
			S.held = false; // the board lets go
			showHeld();
			arrived(false);
			noAnswer();
		}
		voice();
	},
});
// A browser allows sound only after a tap or a click: for a finger, when it is lifted.
on(window, 'pointerdown pointerup keydown', (e) => {
	wake();
	if (e.type !== 'keydown' && newHand(e)) voice();
}, true);
let resized, wide = large();
new ResizeObserver(() => {
	cancelAnimationFrame(resized);
	resized = requestAnimationFrame(() => {
		if (!S.src) return;
		if (wide !== large()) {
			wide = !wide;
			extras(); // the piano has another place
		}
		if (!editor && looks.contains('captions') !== captions()) draw(); else fit();
		paceWords();
	});
}).observe(document.body);
on(window, 'scroll', ties, true);
const grows = new ResizeObserver(ties); // then what is below moves
grows.observe($('voice'));
grows.observe($('rulesays'));
document.fonts.ready.then(() => S.src && fit());
