// Beat the Board: three buttons, what the DSP has learned about you, and the lock that keeps it honest.
import {canvas, css, forget, lamps} from './lamps.js';
import {sha256} from './sha256.js';

const MOVES = ['rock', 'paper', 'scissors'], KEYS = {r: 0, p: 1, s: 2}, LUCK = 1 / 3;
// Drawn by us: a stone, a sheet of paper, scissors
const SIGNS = ['<path d="M7 25 12 12l12-5 11 5 5 11-5 11-14 4-10-5z"/>', '<path d="M11 6h17l7 7v27H11zM28 6v7h7M17 20h12M17 26h12M17 32h8"/>',
	'<path d="M13 6l15 24M33 6 18 30"/><circle cx="14" cy="34" r="6"/><circle cx="32" cy="34" r="6"/>'];
let box, tools, $, last = null, led = '', past = '', honest = '', shown = '', quiet = 0;
const text = (e, t) => { // only the text changes, not the node: that is less work for the browser
	if (e.childNodes.length === 1 && e.firstChild.nodeType === 3) e.firstChild.data !== t && (e.firstChild.data = t);
	else if (e.textContent !== t) e.textContent = t;
};

function play(move) {
	if (last?.lock && quiet < 4) tools.say('beat_play', {move, lock: last.lock}); // a second tap for the same lock does not count, so it may be sent again
}
function words() {
	const m = last, l = m.last, named = (i) => MOVES[i];
	text($.say, quiet > 4 ? 'The board is not responding.' : !l ? 'Rock, paper or scissors?' : ['A tie.', 'You win.', 'The board wins.'][l.result]);
	text($.note, quiet > 4 ? 'The game continues when it is back.' : !l ? 'Make your move. The board plays against you, and it learns your habits.'
		: honest === 'no' ? 'Something is wrong: this is not the move the board had locked in. Open “How do I know the board is not cheating?”.'
			: `${l.guess === l.you ? `It saw your ${named(l.guess)} coming.` : `It expected ${named(l.guess)}. You surprised it.`} Next round?`);
	text($.left, l ? `You: ${named(l.you)}` : 'The board has locked in its move.');
	text($.right, l ? `Board: ${named(l.board)}` : '');
	tools.speak(l ? `${$.say.textContent} The board played ${named(l.board)}.` : $.say.textContent);
	['you', 'tie', 'board'].forEach((k, i) => text($[k], m.score[[1, 0, 2][i]]));
	const rate = m.rounds ? m.hits / m.rounds : 0, more = m.rounds >= 20 ? (rate - LUCK) / Math.sqrt(2 / 9 / m.rounds) : 0;
	text($.rate, m.rounds ? `${m.hits} of ${m.rounds} times` : '');
	text($.learned, m.habit ?? (m.rounds < 20 ? `Nothing yet. Give it about 20 rounds${m.rounds ? `, ${20 - m.rounds} to go` : ''}.` : more > 3 ? 'It predicts your moves well, but no single pattern stands out.' : 'Nothing so far. You\'re hard to read. Respect.'));
	text($.lock, m.lock ? `${m.lock.slice(0, 8)} ${m.lock.slice(8, 16)}` : '');
	text($.proof, !l ? 'After your move, you can check it here.'
		: honest === 'yes' ? `The last round: ${MOVES[l.board]} matches the code ${l.lock.slice(0, 8)}, which this page received before your move. The board did not cheat.`
			: honest === 'not seen' ? 'This page was opened after the last move, so it cannot check that round. It checks the next one.' : 'The last move does not match the code shown before your move. Something is wrong.');
	box.classList.toggle('stale', quiet > 4);
	for (const b of $.moves) b.classList.toggle('mine', !!l && +b.dataset.move === l.you);
}
function line() {
	$.reads.hidden = past.length < 5; // a few rounds say nothing
	if ($.reads.hidden) return;
	const [g, w, h] = canvas($.line), x = (i) => 2 + (w - 4) * i / Math.max(30, past.length), y = (v) => h - 4 - (h - 8) * Math.min(v / 0.75, 1);
	const most = Math.max(30, past.length), spread = (i) => 2 * Math.sqrt(2 / 9 / i); // 95 of 100 players without any habit stay in there
	g.fillStyle = css('--lift');
	g.beginPath();
	for (let i = 5; i <= most; i++) g.lineTo(x(i), y(LUCK + spread(i)));
	for (let i = most; i >= 5; i--) g.lineTo(x(i), y(Math.max(0, LUCK - spread(i))));
	g.fill();
	g.strokeStyle = css('--faint');
	g.setLineDash([5, 5]);
	g.beginPath();
	g.moveTo(0, y(LUCK));
	g.lineTo(w, y(LUCK));
	g.stroke();
	g.setLineDash([]);
	g.strokeStyle = css('--b5');
	g.lineWidth = 3;
	g.lineJoin = 'round';
	g.beginPath();
	let hits = 0;
	[...past].forEach((hit, i) => { hits += +hit; if (i > 3) g.lineTo(x(i + 1), y(hits / (i + 1))); }); // the first few jump
	g.stroke();
	$.line.setAttribute('aria-label', `The DSP predicted ${$.rate.textContent} of your moves. Pure luck would be one in three.`);
}

export default {
	title: 'Beat the Board',
	make(into, with_) {
		[box, tools] = [into, with_];
		box.classList.add('beat');
		box.innerHTML = `<section class="cols"><div class="col mid"><canvas class="lamps" role="img" aria-label="The LED matrix of your board: you on the left, the board on the right"></canvas>
<p class="who"><span class="left"></span><span class="right"></span></p><div class="voice"><p class="say"></p><p class="note"></p></div>
<div class="moves">${MOVES.map((m, i) => `<button class="pad" data-move="${i}"><svg viewBox="0 0 46 46" aria-hidden="true">${SIGNS[i]}</svg><span>${m[0].toUpperCase() + m.slice(1)}</span></button>`).join('')}</div>
<p class="score"><span>You <b class="you">0</b></span><span>Ties <b class="tie">0</b></span><span>Board <b class="board">0</b></span></p></div>
<div class="col"><div class="reads" hidden><h2>It predicted your move <b class="rate"></b></h2><canvas class="line" role="img"></canvas><p class="fine">Blue line above the gray area: the DSP is reading you. Inside it, it may just be lucky.</p></div><h2>What the DSP knows about you</h2><p class="learned"></p>
<p class="fine how">It uses your last two rounds to predict the next one, and adjusts itself after every round.</p>
<details><summary class="word">How do I know the board is not cheating?</summary><p class="fine">The board chooses before you do. It turns its move into a secret code, and shows you the code before your tap. After your tap it shows the move, and this page works the code out again. If the board had changed its move, the code would be another one.</p>
<p>Code of its next move: <b class="lock"></b></p><p class="proof fine"></p></details><button class="word again">Start over and forget me</button></div></section>`;
		const one = (s) => box.querySelector('.' + s);
		$ = Object.fromEntries(['lamps', 'left', 'right', 'say', 'note', 'you', 'tie', 'board', 'rate', 'line', 'learned', 'lock', 'proof', 'reads'].map((n) => [n, one(n)]));
		$.moves = [...box.querySelectorAll('[data-move]')];
		for (const b of $.moves) b.onclick = () => play(+b.dataset.move);
		one('again').onclick = () => tools.say('beat_new');
		addEventListener('keydown', (e) => { if (!e.repeat && !e.ctrlKey && !e.metaKey && !e.altKey && e.key.toLowerCase() in KEYS) play(KEYS[e.key.toLowerCase()]); });
		lamps($.lamps, led);
	},
	message(m) {
		if (m.type === 'lamps') { led = m.led; return lamps($.lamps, led); }
		if (m.type === 'trouble') { text($.say, 'The game is not running on the DSP.'); return text($.note, m.text); }
		if (m.type !== 'beat') return;
		last = m;
		quiet = 0;
		past = m.whole ? m.past : past + m.past;
		if (m.whole) { led = m.led; lamps($.lamps, led); }
		honest = !m.last ? '' : sha256(`${MOVES[m.last.board]} ${m.last.salt}`) !== m.last.lock ? 'no' : m.last.lock === shown ? 'yes' : m.whole ? 'not seen' : 'no';
		if (m.lock) shown = m.lock; // what the page shows from now on
		words();
		line();
		if (m.times.dsp) tools.footer(`<b>The DSP plays and learns</b> in ${m.times.dsp} microseconds per round.`);
	},
	silent(seconds) {
		const was = quiet > 4;
		quiet = seconds;
		if (last && (was || seconds > 4)) words();
	},
	look() { forget(); if ($) { lamps($.lamps, led); line(); } },
	stop() {},
};
