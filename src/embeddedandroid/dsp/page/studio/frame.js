// What all pages have in common: which demo runs, the way to another one, and what happens in between.
const url = new URL('/studio', location.href);
url.protocol = location.protocol === 'https:' ? 'wss:' : 'ws:';
export const about = {};
const waits = [];
const ask = document.getElementById('ask'); // the question whether the App may use the DSP: frame.css leaves only the way back then
const asks = () => document.documentElement.toggleAttribute('data-asks', !ask.hidden);
if (ask) {
	new MutationObserver(asks).observe(ask, {attributeFilter: ['hidden']});
	asks();
}
export const ready = new Promise((r) => waits.push(r));
const own = new URL(document.baseURI).pathname.split('/')[1]; // the demo that this page belongs to
let looks = false; // for an answer
let ws, cover = document.getElementById('goes'), going = null, wish = null, since = 0, lost = 0, ended = false, refused = false;
// A page says that it is drawn with data-drawn. One that never does is shown all the same
function uncover() {
	if (!cover || going || ended || performance.now() < 8000 && !refused && !(about.run && document.documentElement.dataset.drawn)) return;
	cover.remove();
	cover = null;
}
const first = setInterval(() => { uncover(); if (!cover) clearInterval(first); }, 100);

export const go = (to, world) => {
	if (going) return;
	const card = {type: 'go', to, name: '', seconds: about.seconds?.[to]};
	starts(card); // at once, not only when the board has heard it
	wish = JSON.stringify({do: 'go', to, ...world && {world}}); // a page that is just open may not have its line yet
	send();
};

function send() {
	if (!wish || !about.run || ws?.readyState !== 1) return;
	ws.send(wish); // and again after a lost connection, until the board says that it goes
}
function show(title, text) {
	if (!cover) {
		cover = Object.assign(document.createElement('div'), {id: 'goes'});
		cover.setAttribute('role', 'status');
		cover.append(document.createElement('b'), document.createElement('i'), document.createElement('p'));
		document.body.append(cover);
	}
	cover.children[0].textContent = title;
	cover.children[1].hidden = !going;
	cover.children[2].textContent = text;
}
function starts(m) {
	const first = !going;
	going = m;
	const n = Math.max(1, Math.round(m.seconds || 3));
	show(m.to === 'home' ? 'Back to all demos.' : m.name ? `Starting ${m.name}.` : 'Starting.', `This takes about ${n} second${n > 1 ? 's' : ''}.`);
	if (!first) return;
	since = performance.now();
	requestAnimationFrame(function grow() {
		if (!cover || !going) return;
		cover.style.setProperty('--part', `${100 * (1 - Math.exp(-2.2 * (performance.now() - since) / 1000 / (going.seconds || 3)))}%`);
		requestAnimationFrame(grow);
	});
}
// Another run answers: the page of what runs now is at the same address
async function look() {
	looks = true;
	try {
		const now = await (await fetch('/studio/now', {cache: 'no-store', signal: AbortSignal.timeout(2000)})).json();
		lost = 0;
		if (now.now !== own || about.run && now.run !== about.run) return location.reload();
	} catch {
		lost ||= performance.now();
		const s = (performance.now() - (going ? since : lost)) / 1000;
		if (ended) { /* that stands there already */ }
		else if (going && s > 30) show('The board is not responding.', 'Check in App Lab whether the App is still running. Click Stop, then Run.');
		else if (going && s > 3 * (going.seconds || 3) + 3) show(cover.children[0].textContent, 'This is taking longer than usual. Please wait.');
		else if (!going && s > 4 && document.getElementById('demos') === null) show('The connection to the board is lost.', 'Trying to reconnect. If you stopped the App, click Run in App Lab to start it again.');
	}
	looks = ws?.readyState !== 1;
	if (looks) setTimeout(look, 200);
}
(function connect() {
	ws = new WebSocket(url);
	ws.onmessage = ({data}) => {
		const m = JSON.parse(data);
		if (m.type === 'go') {
			wish = null;
			return starts(m);
		}
		if (m.type === 'end') {
			ended = true;
			going = null;
			return show('The App has stopped.', 'Click Run in App Lab to start it again. To bring back the headphone output of the board, restart the board.');
		}
		if (m.now !== own || about.run && m.run !== about.run) return location.reload();
		Object.assign(about, m);
		send();
		if (about.now !== 'home') for (const e of document.querySelectorAll('#app')) e.textContent = about.name; // next to the way back
		ended = false;
		uncover();
		waits.splice(0).forEach((r) => r(about));
	};
	ws.onclose = ({code}) => {
		refused = code === 1008; // this address is not allowed, and the page under the cover says so
		if (!looks) look();
		setTimeout(connect, 1500);
	};
})();
const back = document.getElementById('demos');
if (back) back.onclick = () => go('home');
if (back?.dataset.early) go('home'); // somebody was faster than this script
