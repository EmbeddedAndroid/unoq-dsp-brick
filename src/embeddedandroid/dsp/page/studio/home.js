// The first page: a click starts a demo.
import {about, go, ready} from './frame.js';

const root = document.documentElement, $ = (id) => document.getElementById(id);
$('theme').onclick = () => {
	root.dataset.theme = root.dataset.theme === 'dark' ? 'light' : 'dark';
	try { localStorage.theme = root.dataset.theme; } catch { /* it stays for this page */ }
};
for (const a of document.querySelectorAll('a[data-demo]')) {
	a.onclick = (e) => {
		e.preventDefault();
		go(a.dataset.demo, a.dataset.world);
	};
}
// Somebody was faster than this script: then only the address has changed
const early = location.hash && [...document.querySelectorAll('a[data-demo]')].find((a) => a.hash === location.hash);
if (location.hash) history.replaceState(null, '', '/');
if (early) early.click();
await ready;
document.title = $('app').textContent = about.app;
if (about.note) {
	const {name, started, why} = about.note;
	$('news').textContent = `${name} ${started ? 'stopped unexpectedly' : 'did not start'}. ${why || 'You can start it again.'}`;
	$('news').hidden = false;
}
