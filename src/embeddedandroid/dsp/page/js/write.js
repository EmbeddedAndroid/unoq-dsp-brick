// Writing: the same lines with a cursor in them, or the whole file.
import {$, code, looks, S, splice, vars} from './page.js';
import {indentOf, knobLines, lineOf, lineStart} from './code.js';
import {allNames} from './words.js';
import {hurry, mistake, run, type} from './run.js';
import {pointAt} from './voice.js';
import {grab, knobMove, numberMove, once} from './hands.js';
import {draw, focusNear, mistakeNote, point, redraw, showWay} from './rule.js';
import {fit, size} from './layout.js';
import {tie, ties} from './ties.js';
import {closeSheet, startPatterns} from './choose.js';
import {extras} from './extras.js';

export let editor = null; // {whole, from, after: letters before and behind it}

const part = (whole) => whole ? {from: 0, to: S.src.length} : code();

export async function edit(from, to = from, whole = false) {
	closeSheet();
	const {write} = await import('./editor.js'), r = part(whole), text = S.src.slice(r.from, r.to), box = $('rule');
	const tab = innerWidth > 899 ? 4 : 2;
	if (editor) close(true);
	box.style.minHeight = whole ? '' : box.offsetHeight + 'px';
	box.textContent = $('captions').textContent = '';
	startPatterns();
	tie(null);
	box.classList.toggle('dedent', !whole);
	vars(box, {tab, tabs: whole ? 0 : indentOf(text, /^\t*/)});
	editor = {whole, from: r.from, after: S.src.length - r.to};
	Object.assign(editor, write(box, {
		text, whole, tab, world: S.world, at: [from - r.from, to - r.from], names: allNames,
		knobs: () => S.knobs, firstLine: () => lineOf(S.src, editor.from), mistakeNote, point, now: () => run(),
		leave(back) { if (editor?.whole) $('whole').focus(); else if (editor) close(false, back); },
		change(doc) {
			type(splice(S.src, editor.from, S.src.length - editor.after, doc));
			ties();
		},
		grab: (e, t, host, tap) => grab(e, host, moveOf(t), host, tap),
		step: (t, pixels) => once(moveOf(t), pixels),
	}));
	if (mistake) editor.wrong(mistake);
	fit();
	showWay();
}

// The first number of a KNOB line moves that knob.
function moveOf(t) {
	const at = editor.from + t.from, knob = S.knobs[t.text] ? t.text : Object.entries(knobLines(S.src)).find(([, k]) => k.from === at)?.[0];
	return S.knobs[knob] ? knobMove(knob) : numberMove(t, () => editor.from);
}

// back: the keyboard goes on where the cursor was
export function close(quiet, back) {
	const old = editor, place = old.from + old.place();
	editor = null;
	old.end();
	$('rule').style.minHeight = '';
	hurry();
	if (quiet) return;
	pointAt(null);
	tie(null);
	draw();
	if (back) focusNear(place);
}

export function follows(from, to, text) {
	if (!editor) return;
	const more = text.length - (to - from);
	if (to <= editor.from && !editor.whole) editor.from += more;
	else if (from >= S.src.length - more - editor.after && !editor.whole) editor.after += more;
	else editor.put(from - editor.from, to - editor.from, text);
}

export function show(other) {
	if (!editor && other) draw();
	else if (!editor) {
		redraw();
		pointAt(null); // the news come first
	}
	else if (!other) refill();
	else if (editor.whole) edit(0, 0, true);
	else {
		close(true);
		draw();
	}
	extras();
}
function refill() {
	const r = part(editor.whole), text = S.src.slice(r.from, r.to), old = editor.text(), most = Math.min(old.length, text.length);
	let same = 0, end = 0;
	while (same < most && old[same] === text[same]) same++;
	while (end < most - same && old.at(-1 - end) === text.at(-1 - end)) end++;
	Object.assign(editor, {from: r.from, after: S.src.length - r.to});
	if (old !== text) editor.put(same, old.length - end, text.slice(same, text.length - end));
	showWay();
}

function morph(change) {
	if (matchMedia('(prefers-reduced-motion: reduce)').matches || !document.startViewTransition) change(); else document.startViewTransition(change);
}
export async function open(line) {
	await import('./editor.js');
	morph(async () => {
		looks.add('whole');
		const at = line ? lineStart(S.src, line) : code().from;
		await edit(at, at, true);
		size();
	});
}
export function shut() {
	morph(() => {
		looks.remove('whole');
		close();
	});
}
