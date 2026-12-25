// The same text with a cursor in it. Loaded when somebody starts to write.
import {
	EditorView, EditorState, EditorSelection, Decoration, ViewPlugin, WidgetType, StateField, StateEffect, Transaction, Prec, keymap,
	history, historyKeymap, defaultKeymap, indentWithTab, indentUnit, indentOnInput, lineNumbers, cpp, syntaxHighlighting, HighlightStyle, tags,
	bracketMatching, closeBrackets, closeBracketsKeymap, autocompletion, completionKeymap, drawSelection,
} from '../vendor/codemirror.js';
import {isFinger} from './page.js';
import {tokens, region, live} from './code.js';
import {aim} from './words.js';

const ink = HighlightStyle.define([
	{tag: tags.comment, class: 'com'}, {tag: [tags.keyword, tags.typeName, tags.processingInstruction, tags.modifier], class: 'kw'},
]);
const wrong = StateEffect.define();
const at = (list, place) => list.find((t) => t.from <= place && t.to >= place);
const words = (state) => tokens(state.doc.toString()).filter((t) => t.k === 'id');

class Note extends WidgetType {
	constructor(make) { super(); this.toDOM = make; }
}

// The note stands under its line, or at the end if that line is not in here.
const mistakes = (o) => StateField.define({
	create: () => Decoration.none,
	update(set, tr) {
		const news = tr.effects.find((e) => e.is(wrong)), {doc} = tr.state;
		if (!news) return set.map(tr.changes);
		if (!news.value) return Decoration.none;
		const n = news.value.line ? news.value.line - o.firstLine() + 1 : 0, here = n > 0 && n <= doc.lines, line = doc.line(here ? n : doc.lines);
		const note = Decoration.widget({widget: new Note(() => o.mistakeNote(news.value)), block: true, side: 1}).range(line.to);
		return Decoration.set(here ? [Decoration.line({class: 'bad'}).range(line.from), note] : note);
	},
	provide: (f) => EditorView.decorations.from(f),
});
// CodeMirror 6.44: typing in a line with a note under it takes the line break away.
const keepBreak = EditorView.inputHandler.of((view, from, to, insert, normal) => {
	const {doc, selection} = view.state;
	if (to <= selection.main.to || insert.endsWith('\n') || doc.lineAt(to).from !== to) return false;
	view.dispatch({changes: {from, to: to - 1, insert}, selection: normal().newSelection, userEvent: 'input.type'});
	return true;
});

const marksOf = (o) => ViewPlugin.fromClass(class {
	constructor(view) { this.make(view); }
	update(u) { if (u.docChanged || u.viewportChanged) this.make(u.view); }
	make({state: {doc}}) {
		const src = doc.toString(), all = tokens(src), rule = o.whole && region(src), list = [];
		const mark = (t, props) => list.push(Decoration.mark(props).range(t.from, t.to));
		this.moves = all.filter((t) => t.k === 'num' ? !t.fixed : t.k === 'id' && Object.hasOwn(o.knobs(), t.text));
		if (rule) for (let line = doc.lineAt(rule.from); line.from < rule.to; line = doc.line(line.number + 1)) list.push(Decoration.line({class: 'rule'}).range(line.from));
		for (const t of this.moves) mark(t, t.k === 'num' ? {class: 'move'} : {class: 'move knob', attributes: {style: `--at: var(--at-${t.text})`}});
		for (const t of all) {
			const info = t.k === 'id' && aim(o.world, t.text), inRule = !rule || (t.from >= rule.from && t.to <= rule.to);
			if (info?.live && inRule) mark(t, {class: 'live', attributes: {'data-name': t.text, style: live(info)}});
		}
		this.decorations = Decoration.set(list, true);
	}
}, {decorations: (p) => p.decorations});

const complete = (o) => (c) => {
	const word = c.matchBefore(/[A-Za-z_][\w.]*/);
	if (!word || (word.to - word.from < 2 && !c.explicit)) return null;
	const own = words(c.state).filter((t) => t.to < c.pos || t.from > c.pos).map((t) => t.text);
	const names = [...new Set([...own, ...o.names])].filter((n) => n.length > 1);
	return {from: word.from, options: names.map((label) => ({label, detail: aim(o.world, label).say}))};
};

export function write(parent, o) {
	const marks = marksOf(o), moveAt = (place) => at(view.plugin(marks).moves, place);
	const moveUnder = (e) => {
		const el = e.target.closest?.('.move');
		return el && moveAt(view.posAtDOM(el));
	};
	const step = (pixels) => () => {
		const t = moveAt(view.state.selection.main.head);
		if (t) o.step(t, pixels);
		return !!t;
	};
	// Later: the editor does not tell places while it is at work.
	let hovered;
	const point = (w) => setTimeout(() => {
		const there = w && view.dom.isConnected && w.to <= view.state.doc.length, a = there && view.coordsAtPos(w.from, 1), b = there && view.coordsAtPos(w.to, -1);
		if (!there) o.point(null);
		else if (a && b) o.point(w.text, {getBoundingClientRect: () => new DOMRect(a.left, a.top, Math.max(b.right - a.left, 1), b.bottom - a.top)});
	});
	const events = {
		mousedown: (e) => !!moveUnder(e),
		pointerdown(e) {
			const t = moveUnder(e);
			if (t) o.grab(e, t, view.scrollDOM, () => {
				view.focus();
				view.dispatch({selection: {anchor: t.from, head: t.to}});
			});
		},
		pointermove(e) {
			if (isFinger(e) || e.buttons) return;
			const place = view.posAtCoords({x: e.clientX, y: e.clientY}), w = place === null ? null : at(words(view.state), place);
			if (w?.from === hovered) return;
			hovered = w?.from;
			point(w);
		},
		pointerleave() {
			hovered = undefined;
			o.point(null);
		},
		focusout(e) { if (!o.whole && !parent.closest('section').contains(e.relatedTarget)) setTimeout(o.leave, 0, false); },
	};
	const updated = (u) => {
		if (u.docChanged && !u.transactions.some((t) => t.annotation(Transaction.userEvent) === 'page')) o.change(u.state.doc.toString());
		if ((u.selectionSet || u.docChanged) && u.view.hasFocus) point(at(words(u.state), u.state.selection.main.head));
	};
	const always = (go) => () => { go(); return true; };

	const view = new EditorView({
		parent, doc: o.text, selection: EditorSelection.single(...o.at),
		extensions: [
			history(), drawSelection(), indentUnit.of('\t'), EditorState.tabSize.of(o.tab), indentOnInput(), bracketMatching(), keepBreak, closeBrackets(), Prec.highest(EditorState.languageData.of(() => [{closeBrackets: {brackets: ['(', '[', "'", '"']}}])), // no second brace: who types a program from a page types both
			cpp(), syntaxHighlighting(ink), EditorView.lineWrapping, marks, mistakes(o), o.whole ? lineNumbers() : [],
			autocompletion({icons: false, override: [complete(o)]}),
			Prec.high(keymap.of([
				{key: 'Escape', run: always(() => o.leave(true))}, {key: 'Mod-Enter', run: always(o.now)},
				{key: 'Alt-ArrowUp', run: step(4)}, {key: 'Alt-ArrowDown', run: step(-4)},
			])),
			keymap.of([...closeBracketsKeymap, ...completionKeymap, ...historyKeymap, ...defaultKeymap, ...(o.whole ? [indentWithTab] : [])]),
			EditorView.contentAttributes.of({'aria-label': o.whole ? 'Full C code' : 'C code that you can change'}),
			EditorView.updateListener.of(updated),
			EditorView.domEventHandlers(events),
		],
	});
	view.focus();
	let from = null;
	const around = parent.closest('section'), press = (e) => { from = e; }, below = ({target, clientX, clientY}) => { // the empty place under a short program is a place to write too
		if (!o.whole || from?.target !== target || Math.hypot(clientX - from.clientX, clientY - from.clientY) > 4 || !(target === around || target === parent || target.matches('.cm-editor, .cm-scroller'))) return;
		view.focus();
		view.dispatch({selection: {anchor: view.state.doc.length}});
	};
	around?.addEventListener('mousedown', press, true);
	around?.addEventListener('click', below);
	if (o.whole) view.dispatch({effects: EditorView.scrollIntoView(o.at[0], {y: 'center'})});
	return {
		text: () => view.state.doc.toString(),
		place: () => view.state.selection.main.head,
		put: (from, to, insert) => view.dispatch({changes: {from, to, insert}, userEvent: 'page'}),
		wrong: (m) => view.dispatch({effects: wrong.of(m)}),
		end() {
			around?.removeEventListener('mousedown', press, true);
			around?.removeEventListener('click', below);
			view.destroy();
		},
	};
}
