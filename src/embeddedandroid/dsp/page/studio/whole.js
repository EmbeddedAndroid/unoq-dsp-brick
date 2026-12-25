// In each page, before all else. Another page may change the demo while this one loads. Then the rest of it is not on the board any more:
// no style, no script, no way on. Load the page of the demo that runs now. A part that is missing for another reason is no reason to.
{
	const own = new URL(document.baseURI).pathname.split('/')[1];
	let looks = false;
	addEventListener('error', ({target: {tagName, src, href}}) => {
		const part = src || href;
		if (looks || !/^(LINK|SCRIPT|IMG)$/.test(tagName) || !/^http/.test(part)) return;
		looks = true;
		(async function look() {
			try {
				const get = (at) => fetch(at, {cache: 'no-store', signal: AbortSignal.timeout(2000)});
				if ((await (await get('/studio/now')).json()).now !== own || (await get(part)).ok) location.reload(); else looks = false;
			} catch { setTimeout(look, 300); }
		})();
	}, true);
}
