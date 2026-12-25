// The program as text whose numbers, words and beats can be moved.
import {full, isFinger, make, on} from './page.js';
import {aim, choices, liveKey} from './words.js';

// comment, text, number, name, space, anything else
const RE = /(\/\/[^\n]*|\/\*[\s\S]*?\*\/)|("(?:\\.|[^"\\\n])*"?|'(?:\\.|[^'\\\n])*')|(0[xX][\da-fA-F]+[uUlL]*|0[bB][01]+|(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?[fFuUlL]*)|([A-Za-z_]\w*(?:\.[A-Za-z_]\w*)?(?:\[-?\d+\])?)|(\s+)|(<<|>>|&&|\|\||.)/g;
const KEYWORDS = /^(float|int|for|if|else|return|static|void|struct|const|case|switch|break|while|do|define|include|uint8_t|uint32_t|int16_t|sizeof|EACH_LAMP)$/;
const KINDS = ['', 'com', 'str', 'num', 'id', 'ws', 'op'];

export function tokens(src, from = 0) {
	const list = [];
	let before = '', deep = 0, loop = false, last = null;
	for (const m of src.slice(from).matchAll(RE)) {
		const k = KINDS[m.findIndex((g, i) => i && g !== undefined)], text = m[0], at = from + m.index;
		if (text === '[') deep++;
		if (text === ']') deep--;
		if (text === 'for' || text === '#') loop = true;
		if (text.includes('\n')) loop = false;
		const t = {k: k === 'id' && KEYWORDS.test(text) ? 'kw' : k, text, from: at, to: at + text.length};
		// Nobody wants to move the place in a list, the number of a case, or bits.
		if (k === 'num') t.fixed = loop || deep > 0 || /^(case|define|<<|>>|[&|^])$/.test(before) || /[xu]|^0b/i.test(text);
		if (k === 'num' && /^(%|==)$/.test(before)) t.least = before === '%' ? 2 : 0; // a whole number
		list.push(t);
		if (k === 'ws' || k === 'com') continue;
		if (last?.k === 'num' && /^(<<|>>|[&|^])$/.test(text)) last.fixed = true;
		before = text === '=' && before === '=' ? '==' : text;
		last = t;
	}
	return list;
}

export const live = (info) => `color: var(--c${liveKey(info.at[0])}); font-weight: var(--w${liveKey(info.at[0])})`;

export function region(src) {
	const m = /^[ \t]*\/\/\[.*\n([^]*?)\n[ \t]*\/\/\]/m.exec(src), to = m && m.index + m[0].lastIndexOf('\n');
	return m && {from: to - m[1].length, to};
}
export function indentOf(text, space = /^\s*/) {
	const all = text.split('\n').filter((l) => l.trim()).map((l) => space.exec(l)[0].length);
	return all.length ? Math.min(...all) : 0;
}
export const lineOf = (src, at) => src.slice(0, at).split('\n').length;
export const lineStart = (src, line) => src.split('\n').slice(0, line - 1).reduce((sum, l) => sum + l.length + 1, 0);

// KNOB(name, start, low, high); // what it does
export function knobLines(src) {
	const found = {}, code = src.replace(/\/\/[^\n]*|"(?:\\.|[^"\\\n])*"|\/\*[\s\S]*?\*\//g, (c) => c[1] === '*' ? c.replace(/./g, ' ') : c);
	for (const m of code.matchAll(/^([ \t]*(?:KNOB|DSP_PARAM)\(\s*(\w+)\s*,\s*)([-\d.eE]+)(?=f?\s*,)[^\n]*?\)\s*;[ \t]*(?:\/\/[ \t]*([^\n]*))?/gm)) {
		const from = m.index + m[1].length;
		found[m[2]] = {from, to: from + m[3].length, text: m[3], start: +m[3], say: m[4] || ''};
	}
	return found;
}

export function neat(v) {
	if (!v) return '0';
	const near = Math.abs(v) > 0.9 && Math.abs(v) < 1 ? 5 : 3;
	let s = v.toPrecision(near);
	if (/e/.test(s) || near < 5) s = v.toFixed(Math.max(0, near - 1 - Math.floor(Math.log10(Math.abs(v)))));
	return s.includes('.') ? s.replace(/\.?0+$/, '') : s;
}

// Ten times more is as far for a small number as for a large one.
const feel = (low, high) => ({to: (v) => Math.log(v / low) / Math.log(high / low), from: (p) => low * (high / low) ** p});
export function scale([, , low, high]) {
	const near1 = feel(1 - high, 1 - low);
	if (low > 0.9 && high <= 1) return {to: (v) => 1 - near1.to(1 - v), from: (p) => 1 - near1.from(1 - p)};
	if (low > 0 && high / low > 30) return feel(low, high);
	return {to: (v) => (v - low) / (high - low), from: (p) => low + p * (high - low)};
}

// key: one press is a step, however small
export function nudge(token, start, pixels, key) {
	if (token.least !== undefined) return String(Math.max(token.least, start + (Math.round(pixels / 25) || (key ? Math.sign(pixels) : 0))));
	const unit = start ? 10 ** Math.floor(Math.log10(Math.abs(start) * 1.0001)) : 0.5, digits = Math.max(0, 2 - Math.floor(Math.log10(unit) + 1e-9));
	const v = start + pixels * unit / 40, s = (start < 0 ? v : Math.max(v, 0)).toFixed(Math.min(digits, 20));
	return +s ? s.replace(/(\.\d+?)0+$/, '$1') : digits ? '0.0' : '0';
}

const NOTES = ['C', 'Db', 'D', 'Eb', 'E', 'F', 'Gb', 'G', 'Ab', 'A', 'Bb', 'B'];
export function noteNumber(s) {
	const m = /^([a-gA-G])([#b]?)(\d?)$/.exec(s);
	return m ? NOTES.indexOf(m[1].toUpperCase()) + (m[2] === '#') - (m[2] === 'b') + 12 * (+(m[3] || 4) + 1) : null;
}
export const noteName = (n) => NOTES[n % 12] + (Math.floor(n / 12) - 1);

function steps(token) {
	const text = token.text.slice(1, -1);
	if (!/^[\sx.\-|A-G#b0-8]*[.x0-8][\sx.\-|A-G#b0-8]*$/.test(text)) return null;
	const list = [...text.matchAll(/[A-G][#b]?[0-8]?|[x.\-]/g)].map((m) => ({text: m[0], from: token.from + 1 + m.index, to: token.from + 1 + m.index + m[0].length}));
	return list.length ? list : null;
}

const el = (tag, className = '', textContent = '') => make(tag, {className, textContent});

// What is in the brackets of watch(), as the compiler names it
function watched(list, i) {
	let deep = 0, text = '';
	for (const t of list.slice(i + 1)) {
		if (t.text === ')' && !--deep) break;
		if (deep) text += /ws|com/.test(t.k) ? ' ' : t.text;
		if (t.text === '(') deep++;
	}
	return text.replace(/ +/g, ' ').trim().slice(0, 12);
}

// Draws a piece of the program as lines. Places count from o.base.
export function render(box, src, from, to, o) {
	const piece = src.slice(from, to), all = tokens(piece), lines = piece.split('\n'), first = lineOf(src, from), said = knobLines(src), seen = new Set(), names = [];
	const indent = indentOf(piece), base = from - (o.base ?? from);
	let at = base;
	box.textContent = '';
	lines.forEach((line, i) => {
		const row = el('div', 'ln'), low = at - base + Math.min(indent, line.length), high = at - base + line.length;
		const list = all.filter((t) => t.from < high && t.to > low).map((t) => { // a comment can go over many lines
			const a = Math.max(t.from, low), b = Math.min(t.to, high);
			return {...t, text: piece.slice(a, b), from: base + a, to: base + b};
		});
		const title = o.title || /^\s*(?:(?:static|const|float|int|EACH_LAMP)\s+)*(\w+)(?:\[[^\]]*\])?\s*[-+*/]?=[^=]/.exec(line)?.[1] || `line ${i + 1}`;
		row.append(...drawLine({line, from: at, to: at + line.length, title}, list, {...o, src, said, seen}));
		at += line.length;
		row.dataset.end = at++;
		if (!line.trim()) row.append('\u00a0');
		all.forEach((t, i) => {
			if (t.text !== 'watch' || t.from < low || t.to > high) return;
			const canvas = el('canvas', 'probe'), watch = watched(all, i);
			Object.assign(canvas.dataset, {watch, nth: names.filter((name) => name === watch).length});
			names.push(watch);
			row.append(canvas);
		});
		box.append(row);
		if (o.mistake?.line === first + i) box.append(o.mistakeNote(o.mistake));
	});
}

function drawLine(line, list, o) {
	const isKnob = (t) => t.k === 'id' && Object.hasOwn(o.knobs, t.text), isNumber = (t) => t.k === 'num' && !t.fixed;
	const ids = list.filter((t) => t.k === 'id'), numbers = list.filter(isNumber), lead = /^\s*(?:(?:float|EACH_LAMP)\s+)?(\w+)/.exec(line.line)?.[1];

	const slider = (t) => {
		const e = el('span', isKnob(t) ? 'move knob' : 'move', t.text), nth = numbers.length > 1 ? ` ${numbers.indexOf(t) + 1} of ${numbers.length}` : '';
		o.slider(Object.assign(e, {tabIndex: 0, role: 'slider'}), t, isKnob(t) ? t.text : `${line.title}, number${nth}`, o.said[t.text]?.say || '');
		return e;
	};
	const word = (t, i) => {
		const {text} = t, info = aim(o.world, text), leads = lead === text && t === list.find((b) => b.text === text);
		const others = (leads || list[i + 1]?.text === '(') && choices(o.world, line.line.replace(/\/\/.*|\/\*.*?\*\//g, '').trim(), text, o.src);
		const e = el(others ? 'button' : 'span', others ? 'swap' : t.k === 'kw' ? 'kw' : 'name', text);
		if (others) {
			e.ariaHasPopup = 'menu';
			e.ariaLabel = `${text}${text === line.title ? '' : ' in ' + line.title}${info.say ? '. ' + full(info.say) : '.'} Choose another`;
			e.onclick = () => o.pick({...t, line: line.line, lineFrom: line.from}, others, e);
		} else if (info.say && !o.seen.has(text)) {
			o.seen.add(text);
			Object.assign(e, {tabIndex: 0, role: 'note', ariaLabel: `${text}. ${full(info.say)}`});
		}
		if (info.live) {
			e.classList.add('live');
			e.dataset.name = text;
			e.style.cssText = live(info);
		}
		return e;
	};
	const pattern = (t) => {
		const names = ids.filter((b) => b.to <= t.from).slice(-2).map((b) => b.text).filter((n) => n !== line.title);
		return o.pattern({text: t.text, from: t.from, line, steps: steps(t), name: `${line.title}, ${names.join(' ')}`});
	};

	return list.map((t, i) => {
		const named = t.k === 'id' || t.k === 'kw';
		const e = isKnob(t) || isNumber(t) ? slider(t) : named ? word(t, i) : t.k === 'str' && steps(t) ? pattern(t) : el('span', t.k === 'com' ? 'com' : '', t.text);
		e.dataset.from ??= t.from;
		if (named) notice(e, (is) => o.point(is ? t.text : null, e));
		return e;
	});
}

// show(true): the mouse is over it, or it has the focus
export function notice(e, show, focused = () => true) {
	on(e, 'pointerenter pointerleave', (p) => !isFinger(p) && show(p.type === 'pointerenter'));
	on(e, 'focus', () => focused() && show(true));
	on(e, 'blur', () => show(false));
}
