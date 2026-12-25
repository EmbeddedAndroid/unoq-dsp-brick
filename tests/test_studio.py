# SPDX-License-Identifier: Apache-2.0
"""The app with all demos in real browsers: its first page, the way to each demo and back, and what happens when one ends."""
import http.client
import importlib.util
import os
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.request
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
READY = shutil.which(os.environ.get("CLANG", "clang-19")) and all(importlib.util.find_spec(m) for m in ("fastapi", "uvicorn", "websockets", "playwright"))
OWN = {"home": "#new", "mixer": "#box #waves, #waves", "beat": "#box *", "play": "#worlds button"}


class App:
    def __init__(self, **env):
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            self.port = s.getsockname()[1] % 20000 + 20000
        self.url, self.dir = f"http://127.0.0.1:{self.port}/", tempfile.TemporaryDirectory()
        shutil.copy(HERE.parent / "examples/studio/app.yaml", self.dir.name)
        for name in env.pop("files", ()):
            Path(self.dir.name, name).touch()
        self.log = open(f"{self.dir.name}/log", "w+")
        self.process = subprocess.Popen([sys.executable, HERE / "studio_server.py", str(self.port)], stdout=self.log, stderr=self.log, env={**os.environ, "APP": self.dir.name, **env})
        self.until(lambda n: n)

    def now(self):
        try:
            return json.load(urllib.request.urlopen(self.url + "studio/now", timeout=2))
        except (OSError, http.client.HTTPException):  # also an answer that was cut off, because the demo has just ended
            return {}

    def until(self, good, seconds=40):
        end = time.monotonic() + seconds
        while not good(now := self.now()):
            if time.monotonic() > end:
                raise AssertionError(f"{now} {self.said()[-3000:]}")
            time.sleep(0.05)
        return now

    def said(self):
        return Path(self.log.name).read_text()

    def child(self):
        return int(self.now()["run"].split("-")[0])

    def close(self):
        self.process.terminate()
        try:
            self.process.wait(10)
        finally:
            self.process.kill()
            self.log.close()
            self.dir.cleanup()


@unittest.skipIf(not READY, "needs clang, FastAPI and Playwright")
class Studio(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from playwright.sync_api import sync_playwright

        cls.player = sync_playwright().start()
        cls.browser = cls.player.chromium.launch()

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.player.stop()

    def app(self, **env):
        app = App(**env)
        self.addCleanup(app.close)
        return app

    def page(self, app, width=1440, height=900):
        context = self.browser.new_context(viewport={"width": width, "height": height}, color_scheme="dark")
        self.addCleanup(context.close)
        page = context.new_page()
        page.errors = []
        page.on("pageerror", lambda e: page.errors.append(str(e)))
        page.goto(app.url)
        return page

    def shows(self, page, now):
        page.wait_for_function("([now, own]) => window.name !== 'x' && !document.querySelector('#goes') && document.querySelector(own) && (now === 'home') === !document.querySelector('#demos')", arg=[now, OWN[now]], timeout=20000)

    def test_every_demo_and_back(self):
        """All pages that are open go along, also the one of a phone, and the way back is at the same place in each."""
        app = self.app()
        board, phone = self.page(app), self.page(app, 360, 780)
        places = []
        self.shows(board, "home")
        self.assertGreater(phone.evaluate("parseFloat(getComputedStyle(document.querySelector('#app')).fontSize)"), 30)  # the rules for the header of a demo are not for this page
        for now in ("mixer", "beat", "play"):
            with self.subTest(now):
                board.locator(f"[data-demo={now}]").first.click()
                self.assertIn("Starting", board.locator("#goes").inner_text())
                self.assertRegex(board.locator("#goes").inner_text(), r"about \d+ second")
                app.until(lambda n: n.get("now") == now)
                for page in (board, phone):
                    self.shows(page, now)
                    self.assertTrue(page.locator("#demos").is_visible())
                    self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth"), page.viewport_size["width"])
                box = board.locator("#demos").bounding_box()
                places.append((box["x"], box["y"]))
                (phone if now == "beat" else board).locator("#demos").click()
                app.until(lambda n: n.get("now") == "home")
                for page in (board, phone):
                    self.shows(page, "home")
        for x, y in places:
            self.assertAlmostEqual(x, places[0][0], delta=1, msg=places)
            self.assertAlmostEqual(y, places[0][1], delta=8, msg=places)
        self.assertEqual((board.errors, phone.errors), ([], []))
        self.assertTrue(board.locator("#news").is_hidden())

    def test_a_program(self):
        """The small pictures open LED Studio with their program."""
        app = self.app()
        page = self.page(app)
        self.shows(page, "home")
        page.locator("[data-world=flame]").click()
        self.shows(page, "play")
        page.wait_for_function("document.querySelector('#worlds [aria-current]')?.textContent === 'Flame'")

    def test_ends_by_itself(self):
        """Killed: the first page comes back and says so. Nothing of the demo is left."""
        app = self.app()
        page = self.page(app)
        self.shows(page, "home")
        for now, name in ("play", "LED Studio"), ("mixer", "Mixer"):
            with self.subTest(now):
                page.locator(f"[data-demo={now}]").first.click()
                app.until(lambda n: n.get("now") == now)
                self.shows(page, now)
                child = app.child()
                os.kill(child, signal.SIGKILL)
                app.until(lambda n: n.get("now") == "home")
                self.shows(page, "home")
                page.wait_for_function("!document.querySelector('#news').hidden")
                self.assertIn("stopped unexpectedly", page.locator("#news").inner_text())
                with self.assertRaises(ProcessLookupError):
                    os.killpg(child, 0)

    def test_does_not_start(self):
        app = self.app(TROUBLE="beat")
        page = self.page(app)
        self.shows(page, "home")
        page.locator("[data-demo=beat]").click()
        page.wait_for_function("document.querySelector('#news') && !document.querySelector('#news').hidden", timeout=20000)
        self.assertEqual(page.locator("#news").inner_text(), "Beat the Board did not start. The test wants it so.")

    def test_a_demo_that_hangs(self):
        """It is killed, on the way back and when App Lab stops the app."""
        app = self.app(HANG="1")
        page = self.page(app)
        for way in "back", "stop":
            with self.subTest(way):
                self.shows(page, "home")
                page.locator("[data-demo=mixer]").click()
                app.until(lambda n: n.get("now") == "mixer")
                self.shows(page, "mixer")
                if way == "back":
                    page.locator("#demos").click()
                    app.until(lambda n: n.get("now") == "home", 9)
                else:
                    began = time.monotonic()
                    app.process.terminate()
                    app.process.wait(8)
                    self.assertLess(time.monotonic() - began, 5)

    def test_stopped_at_any_moment(self):
        """Also while it is just making a process for the next demo."""
        for i in range(12):
            app = self.app()
            urllib.request.urlopen(app.url + "studio/now", timeout=5)
            now = app.now()["run"]
            os.kill(int(now.split("-")[0]), signal.SIGKILL)  # the first page starts again
            time.sleep(i * 0.004)
            app.process.terminate()
            with self.subTest(i):
                self.assertEqual(app.process.wait(6), 0)

    def test_nothing_runs_beside_it(self):
        """A copy of a process has only one of its threads. The others must not hold a lock then."""
        self.assertRegex(self.app().said(), r"threads 1\n")

    def test_the_name_of_the_part(self):
        """Whatever answers first: the board, or the frame around all demos."""
        app = self.app()
        page = self.page(app)
        page.locator("[data-demo=play]").first.click()
        self.shows(page, "play")
        for _ in range(4):
            page.wait_for_timeout(900)
            self.assertEqual(page.locator("#app").text_content(), "LED Studio")
            page.reload()
            self.shows(page, "play")

    def test_offline(self):
        """While the app is stopped a page asks at a steady pace, not faster and faster."""
        app = self.app()
        page = self.page(app)
        self.shows(page, "home")
        app.process.terminate()
        app.process.wait(6)
        asked = []
        page.on("request", lambda r: r.url.endswith("/studio/now") and asked.append(1))
        page.wait_for_timeout(5000)
        first = len(asked)
        page.wait_for_timeout(5000)
        self.assertLess(len(asked) - first, 1.3 * first + 3)
        self.assertIn("Click Run in App Lab", page.locator("#goes").inner_text())

    def test_stop_in_app_lab(self):
        """It ends within the time that App Lab gives, with every demo."""
        for now in ("home", "mixer", "beat", "play"):
            with self.subTest(now):
                app = self.app()
                page = self.page(app)
                self.shows(page, "home")
                if now != "home":
                    page.locator(f"[data-demo={now}]").first.click()
                    app.until(lambda n: n.get("now") == now)
                    self.shows(page, now)
                began = time.monotonic()
                app.process.terminate()
                self.assertEqual(app.process.wait(6), 0)
                self.assertLess(time.monotonic() - began, 4.5)

    def test_a_page_that_lost_a_part(self):
        """Another page changes the demo while this one loads: no style or no script. It comes back by itself, and only once."""
        app = self.app()
        for part in ("studio/home.css", "studio/home.js", "studio/frame.js", "studio/art/sea.svg"):
            with self.subTest(part):
                page, asked = self.browser.new_page(color_scheme="dark"), []
                self.addCleanup(page.close)

                def lose(route):
                    asked.append(route.request.url)
                    route.abort() if len(asked) == 1 else route.continue_()
                page.route(f"**/{part}", lose)
                page.goto(app.url, wait_until="commit")
                page.wait_for_function("document.title === 'DSP Studio' && [...document.images].some((i) => i.naturalWidth) && getComputedStyle(document.querySelector('li a')).textDecorationLine === 'none'", timeout=8000)
                page.wait_for_timeout(1500)
                self.assertIn(len(asked), range(1, 9))
                page.locator("[data-demo=beat]").click()
                page.wait_for_selector("#goes")
                app.until(lambda n: n.get("now") == "beat", 10)
                self.page(app).locator("#demos").click()
                app.until(lambda n: n.get("now") == "home", 10)

    def test_the_door_stays_open(self):
        """Whoever asks while the demos change waits a moment. Nobody finds the port closed."""
        import urllib.request

        app, seen, end = self.app(), [], [False]

        def ask():
            while not end[0]:
                try:
                    with urllib.request.urlopen(app.url + "studio/now", timeout=10) as answer:
                        seen.append(json.loads(answer.read())["now"])
                except Exception as e:  # one that is being answered when the demo ends may be cut off
                    seen.append(e)
        asker = threading.Thread(target=ask)
        asker.start()
        page = self.page(app)
        for now in ("beat", "home", "play", "home"):
            page.locator("#demos" if now == "home" else f"[data-demo={now}]").first.click()
            app.until(lambda n: n.get("now") == now, 10)
            self.shows(page, now)
        end[0] = True
        asker.join()
        refused = [e for e in seen if isinstance(e, Exception) and "refused" in str(e)]
        self.assertEqual(refused, [])
        self.assertGreater(len(seen), 20)

    def test_the_buttons_of_the_mixer(self):
        """Each of them has room, and none stands out of its deck, in any window of a computer."""
        app = self.app()
        page = self.page(app)
        page.locator("[data-demo=mixer]").click()
        self.shows(page, "mixer")
        for width in (1000, 1024, 1100, 1150, 1151, 1239, 1240, 1280, 1500, 1920):
            page.set_viewport_size({"width": width, "height": 800})
            page.wait_for_timeout(150)
            with self.subTest(width):
                self.assertEqual(page.evaluate("""() => [...document.querySelectorAll('.deck')].flatMap((deck) => { const d = deck.getBoundingClientRect();
                  return [...deck.querySelectorAll('.go > *')].filter((e) => e.offsetWidth).filter((e) => { const b = e.getBoundingClientRect(); return b.width < 12 || e.scrollWidth > e.clientWidth + 1 || b.left < d.left - 1 || b.right > d.right + 1; }).map((e) => e.textContent); })"""), [])

    def test_nothing_jumps_while_it_loads(self):
        """The name and the places of the pictures are there before any script or picture is."""
        app, page = self.app(), self.browser.new_page(viewport={"width": 1280, "height": 800})
        self.addCleanup(page.close)
        page.route("**/*.svg", lambda route: None)
        page.route("**/*.js", lambda route: None)
        page.goto(app.url, wait_until="commit")
        page.wait_for_selector("#programs")
        page.wait_for_timeout(500)
        self.assertEqual((page.title(), page.inner_text("h1")), ("DSP Studio", "DSP Studio"))
        where = "[...document.querySelectorAll('li b')].map((e) => Math.round(e.getBoundingClientRect().top))"
        before = page.evaluate(where)
        done = self.page(app, 1280, 800)
        self.shows(done, "home")
        done.wait_for_timeout(800)
        self.assertEqual(before, done.evaluate(where))

    def test_no_page_is_seen_half_done(self):
        """A cover with the name of the demo stands there from the first moment until the page is drawn."""
        app = self.app()
        for now, name in (("mixer", "Mixer"), ("beat", "Beat the Board"), ("play", "LED Studio")):
            with self.subTest(now):
                page = self.page(app)
                page.locator(f"[data-demo={now}]").first.click()
                app.until(lambda n: n.get("now") == now)
                late, waits, hold = self.browser.new_page(), [], [True]
                self.addCleanup(late.close)
                late.route("**/*.js", lambda route: waits.append(route) if hold else route.continue_())
                late.goto(app.url, wait_until="commit")
                late.wait_for_selector("#goes")
                late.wait_for_timeout(300)
                self.assertEqual(late.inner_text("#goes").strip(), f"Starting {name}.")
                hold.clear()
                for route in waits:
                    route.continue_()
                self.shows(late, now)
                self.assertTrue(late.evaluate("document.documentElement.dataset.drawn"))
                if now == "mixer":  # it has asked for nothing that nobody has to answer. The steps of the start may stand there for a moment
                    self.assertFalse(late.is_visible("#yes"))
                    late.wait_for_selector("#ask", state="hidden")
                late.close()
                page.locator("#demos").click()
                app.until(lambda n: n.get("now") == "home")

    def test_the_cover_does_not_stay(self):
        """The line of the frame never comes: then the page itself has to say what is wrong."""
        app = self.app()
        page = self.page(app)
        page.locator("[data-demo=beat]").click()
        app.until(lambda n: n.get("now") == "beat")
        late = self.browser.new_page()
        self.addCleanup(late.close)
        late.route_web_socket("**/studio", lambda ws: None)
        late.goto(app.url)
        late.wait_for_timeout(1500)
        self.assertTrue(late.is_visible("#goes"))
        late.wait_for_selector("#goes", state="detached", timeout=9000)

    def test_a_part_that_is_not_there(self):
        """That is no reason to load the page again and again."""
        app, page, seen, asked = self.app(), self.browser.new_page(color_scheme="dark"), [], []
        self.addCleanup(page.close)
        page.on("framenavigated", lambda f: seen.append(f.url))
        page.route("**/studio/art/sea.svg", lambda route: (asked.append(1), route.fulfill(status=404)))
        page.goto(app.url)
        page.wait_for_timeout(2500)
        self.assertEqual((len(seen), bool(asked)), (1, True))

    def test_the_header_on_a_small_phone(self):
        """The name stays in one line and touches nothing."""
        app = self.app()
        page = self.page(app, 360, 640)
        page.locator("[data-demo=beat]").click()
        app.until(lambda n: n.get("now") == "beat")
        self.shows(page, "beat")
        page.wait_for_timeout(500)
        boxes = page.evaluate("[...document.querySelectorAll('#demos, #title, #theme')].filter((e) => e.offsetWidth).map((e) => { const b = e.getBoundingClientRect(); return [b.left, b.right, b.top, b.height, e.id]; }).sort((a, b) => a[0] - b[0])")
        self.assertEqual([b[4] for b in boxes], ["demos", "title", "theme"])
        self.assertTrue(all(a[1] + 4 <= b[0] for a, b in zip(boxes, boxes[1:])), boxes)
        self.assertTrue(all(b[2] >= 0 and b[3] < 50 for b in boxes) and boxes[-1][1] <= 360, boxes)

    def test_all_three_at_once(self):
        """In the window that opens by itself on the board, and on a small laptop, each demo can be started without scrolling."""
        app = self.app()
        for size in ((901, 868), (1280, 800)):
            page = self.page(app, *size)
            self.shows(page, "home")
            page.wait_for_timeout(500)
            self.assertLessEqual(page.locator("[data-demo=play] b, a[data-demo=play]").first.evaluate("(e) => e.closest('a').querySelector('b').getBoundingClientRect().bottom"), size[1])

    def test_first_click_counts(self):
        """Somebody is faster than the connection to the board."""
        app = self.app()
        page = self.browser.new_page()
        self.addCleanup(page.close)
        page.add_init_script("{ const W = WebSocket; window.WebSocket = function (u) { const s = new W(u), f = s.addEventListener.bind(s); Object.defineProperty(s, 'onmessage', {set: (g) => f('message', (e) => setTimeout(g, 1500, e))}); return s; }; }")
        page.goto(app.url)
        page.locator("[data-demo=beat]").click()
        self.assertIn("Starting", page.locator("#goes").inner_text())
        app.until(lambda n: n.get("now") == "beat", 10)
        self.assertNotIn("Exception in ASGI", app.said())

    def test_a_click_before_the_script(self):
        """The network is slow, and the pictures are there before the script is."""
        app = self.app()
        page = self.browser.new_page()
        self.addCleanup(page.close)
        page.route("**/studio/frame.js", lambda route: (time.sleep(1.5), route.continue_()))
        page.goto(app.url, wait_until="commit")
        page.locator("[data-demo=beat]").click(no_wait_after=True)
        app.until(lambda n: n.get("now") == "beat", 10)
        self.shows(page, "beat")
        page.reload(wait_until="commit")
        page.locator("#demos").click(no_wait_after=True)
        app.until(lambda n: n.get("now") == "home", 10)
        self.shows(page, "home")

    def test_first_page_is_first(self):
        """Also for somebody who has told the mixer that it need not ask again."""
        self.assertEqual(self.app(files=["do-not-ask"]).until(lambda n: n)["now"], "home")

    def test_no_is_an_answer(self):
        """The way back is there while a demo asks for the DSP."""
        app = self.app()
        page = self.page(app, 390, 780)
        for now in "mixer", "beat":
            with self.subTest(now):
                self.shows(page, "home")
                page.locator(f"[data-demo={now}]").click()
                app.until(lambda n: n.get("now") == now)
                self.shows(page, now)
                page.evaluate("document.querySelector('#ask').hidden = false")
                page.locator("#demos").click(timeout=3000)
                app.until(lambda n: n.get("now") == "home")

    def test_nobody_else_switches(self):
        """Another web site in the same browser cannot start a demo."""
        from websockets.exceptions import ConnectionClosed
        from websockets.sync.client import connect

        app = self.app()
        with connect(app.url.replace("http", "ws") + "studio", origin="http://evil.example") as ws, self.assertRaises(ConnectionClosed):
            ws.send(json.dumps({"do": "go", "to": "mixer"}))
            while True:
                ws.recv(timeout=5)
        self.assertEqual(app.now()["now"], "home")


if __name__ == "__main__":
    unittest.main()
