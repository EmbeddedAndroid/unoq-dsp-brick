// Who does the work: always at the lower edge. Every number is measured on the board, once a second.
import {$, clamp, keys, looks, make, root, S, vars} from './page.js';
import {NOUN, WORK} from './words.js';
import {say} from './link.js';
import {extras} from './extras.js';
import {theme} from './lamps.js';
import {print} from './stage.js';
import {tell, voice} from './voice.js';

const meters = {}, choices = [...$('runner').querySelectorAll('button')];

// On a phone the sentence is under the words of the page, and only the meters stay at the edge
const phone = matchMedia('(max-width: 899px)'), home = $('who').parentNode;
const place = () => { if (phone.matches) $('keys').after($('who')); else home.prepend($('who')); };
phone.onchange = place;
place();

function meter(name, bars, title) {
	const all = Array.from({length: bars}, () => make('i')), value = make('b'), more = make('small');
	const m = {title}, e = make('button', {onclick: () => tell(name, name === 'DSP' ? `${m.title} This is version ${S.version} of the DSP brick.` : m.title)}, make('span', {}, name), make('span', {className: 'bars'}, ...all), value, more);
	$('meters').append(make('li', {}, e));
	return Object.assign(m, {e, all, value, more});
}
function set(m, parts, value, more = '') {
	while (m.all.length < parts.length) m.all.push(m.all[0].parentNode.appendChild(make('i')));
	m.all.forEach((bar, i) => vars(bar, {much: Math.min(parts[i] ?? 0, 100) / 100}));
	m.value.textContent = value;
	m.more.textContent = more;
}
const percent = (v) => v > 0 && v < 1 ? 'less than 1%' : `${Math.round(v)}%`;
const facts = (mhz, heat) => [mhz && (mhz < 1000 ? `${mhz} MHz` : `${(mhz / 1000).toFixed(1)} GHz`), heat && `${heat} °C`].filter(Boolean).join(', ');
const awake = (v) => v ? `awake ${v}%` : 'asleep'; // Linux counts the time, not the work

export function onLoad(m) {
	const {cpu, busy, mine, desktop, runs} = m, all = cpu.reduce((sum, v) => sum + v, 0) / cpu.length, linux = S.runner === 'linux';
	meters.cpu ??= meter('CPU', 3, '');
	meters.cpu.e.classList.add('parts');
	if (m.gpu !== null) meters.gpu ??= meter('GPU', 1, WORK.gpu);
	if (m.video !== null) meters.video ??= meter('Video', 1, WORK.video);
	meters.dsp ??= meter('DSP', 1, WORK.dsp);
	const share = runs ? linux ? mine + busy / cpu.length : mine : 0, screen = clamp(desktop ?? 0, 0, Math.max(all - share, 0)), parts = [share, screen, Math.max(all - share - screen, 0)];
	set(meters.cpu, parts, percent(all), WORK.parts(...parts.map(percent)));
	meters.cpu.title = [WORK.cpu(...parts.map(percent)), facts(m.cpu_mhz, m.cpu_heat)].filter(Boolean).join(' ') + (m.cpu_mhz ? '.' : '');
	if (meters.gpu) set(meters.gpu, [m.gpu], awake(m.gpu), m.gpu ? facts(m.gpu_mhz, m.gpu_heat) : '');
	if (meters.video) set(meters.video, [m.video], awake(m.video));
	const dsp = runs && !linux ? busy : 0;
	set(meters.dsp, [dsp], dsp ? percent(dsp) : 'free', S.khz ? facts(Math.round(S.khz / 1000)) : '');
	meters.dsp.e.classList.toggle('lit', dsp > 0);
	looks.toggle('works', runs || S.held);
	const what = NOUN[S.world] || 'program';
	$('does').replaceChildren(...!runs ? [S.held ? WORK.held : '']
		: linux ? [make('b', {}, `Linux is running your ${what}`), ` and uses ${percent(share)} of its time for it. The DSP has nothing to do.`]
			: [make('b', {}, `The DSP is running your ${what}`), `: ${percent(busy)} busy. Linux uses ${percent(share)} for it.${S.here && !S.busy && screen > 2 * share ? WORK.draws(percent(screen)) : ''}`]);
}

let asked = null; // what this page chose
export function showRunner() {
	const linux = S.runner === 'linux', was = root.dataset.runner;
	for (const b of choices) b.ariaChecked = b.value === S.runner;
	if (was === S.runner) return;
	root.dataset.runner = S.runner; // blue is for the DSP
	theme();
	print.renew();
	if (!was) return;
	extras();
	voice();
	const words = WORK[linux ? 'linux' : 'dsp_again'](NOUN[S.world] || 'program');
	if (asked === S.runner) tell(...words, linux);
	asked = null;
}
for (const b of choices) b.onclick = () => {
	if (b.value === S.runner || !S.up) return;
	asked = b.value;
	say('runner', {name: b.value});
};
keys($('runner'), {ArrowRight: 1, ArrowDown: 1, ArrowLeft: 0, ArrowUp: 0}, (to) => {
	choices[to].focus();
	choices[to].click();
});
