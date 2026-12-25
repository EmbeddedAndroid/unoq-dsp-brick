// How large everything is.
import {$, $$, captions, clamp, large, looks, many, root, vars} from './page.js';
import {print} from './stage.js';
import {ties} from './ties.js';
import {editor} from './write.js';

// As large as it can be without a broken line
export function fit() {
	size(); // the lamps decide how wide the code is
	const rule = $('rule'), wide = large(), rows = () => $$('#rule .ln');
	const lengths = editor ? editor.text().split('\n').map((l) => l.trim().length) : rows().map((l) => l.textContent.length);
	const least = wide ? 17 : many() ? 14 : 12.4, fits = (rule.clientWidth - 6) / Math.max(20, ...lengths) / 0.605;
	const broken = () => rows().some((l) => l.offsetHeight > parseFloat(getComputedStyle(l).lineHeight) * 1.5 + 14);
	const set = (px) => vars(rule, {size: px.toFixed(2) + 'px'});
	let px = fits < least ? least + (wide ? 0 : 2) : Math.min(wide ? Math.min(innerHeight / 27, 34) : 21, fits);
	set(px);
	while (fits >= least && px > least && broken()) set(px -= 0.25);
	size();
}

const main = document.querySelector('main'), edge = () => document.querySelector('footer').offsetHeight || $('meters').offsetHeight;
function room(wide) {
	const css = getComputedStyle(main), px = (what) => parseFloat(css[what]), whole = looks.contains('whole');
	const w = main.clientWidth - px('paddingLeft') - px('paddingRight'), rail = $('rail').offsetHeight + $('sign').offsetHeight;
	if (wide) {
		const notes = $$('#rule .mistake').reduce((sum, m) => sum + m.offsetHeight, 0);
		const code = whole ? 250 : $('code').offsetHeight - notes + (many() ? 74 : 90);
		return {w: whole ? Math.max(w * 0.42, 370) : w - 330 - px('columnGap'), h: main.offsetHeight - edge() - rail - code};
	}
	if (innerWidth > innerHeight) return {w: w * (innerWidth > 899 ? 0.55 : 0.52), h: innerHeight - document.querySelector('header').offsetHeight - rail - edge() - 20};
	return {w, h: whole ? innerHeight * 0.24 : 1e4};
}

// The sign above the lamps is as wide as they are, and they get the height that it leaves. It starts at full width: small lamps would keep themselves small.
export function size() {
	brand();
	vars(root, {foot: edge() + 'px'});
	vars(root, {w: room(large()).w + 'px'});
	const high = $('sign').offsetHeight;
	lamps();
	if ($('sign').offsetHeight !== high) lamps();
	ties();
}
// The menu comes first: before it needs a second line the name goes, then the logo
function brand() {
	const menu = $('worlds'), breaks = () => menu.children.length && menu.lastElementChild.offsetTop > menu.firstElementChild.offsetTop;
	looks.remove('noname', 'nologo');
	if (breaks()) looks.add('noname');
	if (breaks()) looks.add('nologo');
	if (breaks()) looks.remove('nologo'); // it needs two either way
}
new MutationObserver(brand).observe($('worlds'), {childList: true});
function lamps() {
	const wide = large(), {w, h} = room(wide), p = Math.max(Math.min(w / 13, h / 8), wide ? 16 : 4);
	if (many()) nine(w, h, wide); else place(13 * p, 8 * p, p, [{x: 0, y: 0}]);
}
function nine(w, h, wide) {
	const gap = wide ? clamp(w / 18, 12, 30) : 12, rowGap = wide ? 18 : 12, all = $('captions');
	const lamp = (cap) => Math.min((w - 2 * gap) / 39, (h - 3 * cap - 2 * rowGap) / 24);
	const font = clamp(lamp(75) * 0.82, 13, 17), cap = captions() ? font * 1.46 * 3 + 11 : 0, p = Math.max(lamp(cap), 4);
	const plates = Array.from({length: 9}, (_, i) => ({x: i % 3 * (13 * p + gap), y: Math.floor(i / 3) * (8 * p + cap + rowGap)}));
	vars(all, {cap: font + 'px'});
	[...all.children].forEach((c, i) => c.style.cssText = `left: ${plates[i].x}px; top: ${plates[i].y + 8 * p + 11}px; width: ${13 * p + 14}px`);
	place(39 * p + 2 * gap, 24 * p + 3 * cap + 2 * rowGap, p, plates);
}
function place(w, h, p, plates) {
	vars(root, {w: w + 'px', h: h + 'px', sign: $('sign').offsetHeight + 'px'});
	if (print.w !== w || print.h !== h || print.p !== p) print.size(w, h, p, plates, p * 1.8);
}
