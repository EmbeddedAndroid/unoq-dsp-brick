// A page for one demo alone, until the common page has a place for it.
const {default: demo} = await import(`./demos/${document.documentElement.dataset.demo}.js`), $ = (id) => document.getElementById(id), root = document.documentElement;
let ws, wait = 300, heard = 0;
const say = (what, more) => { if (ws?.readyState === 1) ws.send(JSON.stringify({do: what, ...more})); };
const agree = () => {
	begins('dsp'); // at once, not only when the board has heard it
	if (ws?.readyState !== 1) front(`Starting ${demo.title}.`, LOST, true);
	say('agree');
};
const tools = {say, footer: (html) => { $('does').innerHTML = html; }, speak: (text) => { if ($('live').textContent !== text) $('live').textContent = text; }};

$('title').textContent = demo.title;
$('theme').onclick = () => {
	root.dataset.theme = root.dataset.theme === 'dark' ? 'light' : 'dark';
	try { localStorage.theme = root.dataset.theme; } catch {}
	demo.look();
};
// What stands in front of the demo: the question, or the start. The board says which step it is at
const ASK = ['Allow this App to use the DSP?', 'The DSP normally handles the headphone output of your board. If you allow this, that output stops working until you restart the board. Your screen and USB audio keep working.'];
const STEPS = {dsp: 'The DSP is loading its new firmware.', compile: `${demo.title} is moving onto the DSP.`};
const WAITS = ['It takes a few seconds, once per start of the App.', 'This is taking longer than usual. Please wait a little more.', 'Still no answer from the board. In App Lab, press Stop, then Run. If that does not help, unplug the board and plug it in again.'], LOST = 'The connection to the board is lost. Trying to reconnect.', HELP = 'The App keeps trying. If it still does not start, press Stop in App Lab, then Run. If that does not help, unplug the board and plug it in again.';
let step = '', since = 0, slow = 0, ran = false; // ran: the demo itself has been here
function front(title, text, steps, button = !steps) {
	[$('ask').hidden, $('asktitle').textContent, $('asktext').textContent] = [false, title, text];
	$('start').hidden = !button;
	$('moves').hidden = $('steps').hidden = !steps;
}
function begins(now) {
	if (!step) [since, slow] = [performance.now(), 0];
	step = now;
	const names = Object.keys(STEPS), at = names.indexOf(now);
	$('steps').replaceChildren(...names.map((n, i) => Object.assign(document.createElement('li'), {textContent: STEPS[n], className: i < at ? 'done' : i === at ? 'now' : ''})));
	front(`Starting ${demo.title}.`, WAITS[slow], true);
}
function there() {
	step = '';
	$('ask').hidden = true;
}
setInterval(() => {
	if (!step || ws?.readyState !== 1) return;
	const s = (performance.now() - since) / 1000, now = s > 60 ? 2 : s > 20 ? 1 : 0;
	if (now !== slow) {
		slow = now;
		begins(step);
	};
}, 500);
$('start').onclick = agree;

function connect() {
	ws = new WebSocket(`${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}/demo/${root.dataset.demo}`);
	ws.onopen = () => { wait = 300; };
	ws.onmessage = ({data}) => {
		const m = JSON.parse(data);
		heard = performance.now();
		if (m.type === 'here') return;
		if (m.type === 'trouble') {
			there();
			if (m.kind !== 'ask' && !ran) front(`${demo.title} cannot start.`, /unplug/i.test(m.text) ? m.text : `${m.text} ${HELP}`, false, false); // the board tries again by itself, and says so
			else if (m.kind !== 'ask') demo.message(m);
			else front(...ASK, false);
			root.dataset.drawn = 1; // studio/frame.js takes the cover off
			return;
		}
		if (m.type === 'begins') {
			begins(m.step);
			root.dataset.drawn = 1;
			return;
		}
		if (m.type !== 'lamps') { // those also come while the program does not run
			there();
			ran = true;
		}
		demo.message(m);
		root.dataset.drawn = 1;
	};
	ws.onclose = () => { if (step) front(`Starting ${demo.title}.`, LOST, true); setTimeout(connect, wait); wait = Math.min(wait * 1.6, 4000); };
}
document.fonts.ready.then(() => { demo.make($('box'), tools); connect(); });
setInterval(() => {
	say('here');
	demo.silent(heard && $('ask').hidden ? (performance.now() - heard) / 1000 : 0);
}, 1000);
addEventListener('resize', () => demo.look());
