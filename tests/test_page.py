# SPDX-License-Identifier: Apache-2.0
"""The page of Play in a real browser: python3 -m unittest tests.test_page

Needs playwright with chromium, and what test_play.py needs. AT=PORT tests an app that runs on a board, see there.
BROWSER=firefox or webkit takes another browser. The tests for fingers and the microphone are for chromium.
SHOTS=DIRECTORY keeps a picture of each step that is worth one.
"""
import json
import math
import os
import re
import struct
import subprocess
import tempfile
import time
import unittest
import wave
from pathlib import Path

try:
    from playwright.sync_api import Error as PlaywrightError, sync_playwright
except ImportError:
    sync_playwright = None

from tests import test_play

AT, SHOTS = test_play.AT, os.environ.get("SHOTS")
WORLDS = ("Drum", "Flame", "Song", "Seeds", "Learn")
BROWSER = os.environ.get("BROWSER", "chromium")
OPTIONS = {
    "chromium": {"args": ["--autoplay-policy=no-user-gesture-required", "--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream",
                          "--host-resolver-rules=MAP board.example.com 127.0.0.1", "--use-file-for-fake-audio-capture={words}"]},
    "firefox": {"firefox_user_prefs": {"media.navigator.streams.fake": True, "media.navigator.permission.disabled": True, "media.autoplay.default": 0}},
}
# One number for light and sound: so many columns, and a hundred times as many Hz
WIDE = """#include <unoq_play.h>
static float wide;
float sound(float t)
{
	//[ the rule
	wide = 3.0;
	return sine(wide * 100.0) * 0.4;
	//]
}
float light(float x, float y, float t)
{
	return x < wide;
}
"""
# Counts what comes and goes. A test can cut the connection, and let the words of the server wait.
WATCH = """{
  const W = WebSocket;
  window.net = {frames: 0, light: 0, loud: 0, us: 0, sent: [], said: []};
  window.release = () => { const words = window.waiting; window.waiting = null; for (const go of words) go(); };
  window.WebSocket = class extends W {
    constructor(u) {
      super(window.dead ? 'ws://127.0.0.1:65530/' : u);  // nobody listens there
      window.sock = this;
      this.addEventListener('message', ({data}) => {
        if (typeof data === 'string') return;
        const d = new DataView(data), led = new Uint8Array(data, 40, 104);
        net.frames++; net.us = d.getUint32(4, true); net.led = [...led]; net.light = Math.max(...led); net.loud = d.getFloat32(32, true);
        net.sound = new Int16Array(data, 984, d.getUint8(26) * 960);
      });
    }
    set onmessage(f) {
      super.onmessage = (e) => {
        if (typeof e.data === 'string') net.said.push(e.data);
        if (window.waiting && typeof e.data === 'string') waiting.push(() => f(e)); else f(e);
      };
    }
    send(m) { if (typeof m === 'string') net.sent.push(m); super.send(m); }
  };
}"""
BLUE = """(id) => {
  const from = document.getElementById(id), c = Object.assign(document.createElement('canvas'), {width: from.width, height: from.height}), g = c.getContext('2d');
  g.drawImage(from, 0, 0); // the GPU has painted it
  const d = g.getImageData(0, 0, c.width, c.height).data;
  let n = 0;
  for (let i = 0; i < d.length; i += 4) if (d[i + 3] > 20 && d[i + 2] > d[i] + 40) n++;
  return n;
}"""


@unittest.skipUnless(sync_playwright and test_play.READY, "needs playwright, and what test_play.py needs")
class InTheBrowser(unittest.TestCase):
    size, theme, touch, verb = (1440, 900), "dark", False, "Click"

    @classmethod
    def words(cls):
        """What the microphone hears, again and again: one word that goes up, one that goes down."""
        file = tempfile.NamedTemporaryFile(suffix=".wav")
        cls.addClassCleanup(file.close)
        with wave.open(file.name, "wb") as out:
            out.setparams((1, 2, 48000, 0, "NONE", ""))
            for way in (1, -1):
                phase, sound = 0, []
                for i in range(24000):
                    phase += 2 * math.pi * 1000 * 3 ** (way * (i / 12000 - 1)) / 48000
                    sound.append(round(9000 * math.sin(phase) * min(1, i / 500, (24000 - i) / 500)))
                out.writeframes(struct.pack("<96000h", *[0] * 72000, *sound))
        return file.name

    @classmethod
    def setUpClass(cls):
        cls.server = test_play.Board() if AT else test_play.Server()
        if not AT:
            cls.addClassCleanup(cls.server.close)
        cls.tool = sync_playwright().start()
        cls.addClassCleanup(cls.tool.stop)
        options = dict(OPTIONS.get(BROWSER, {}))
        if BROWSER == "chromium":
            options["args"] = [a.replace("{words}", cls.words()) if "{words}" in a else a for a in options["args"]]
        cls.browser = getattr(cls.tool, BROWSER).launch(**options)
        cls.addClassCleanup(cls.browser.close)

    def setUp(self):
        control = test_play.Page(self.server.port)
        control.send("song")
        control.send("runner", name="dsp")
        control.send("world", name="drum")
        control.hear("ran")
        control.ws.close()
        self.troubles, self.hosts = [], set()
        self.page = self.open()

    def open(self, **options):
        context = self.browser.new_context(viewport=dict(zip(("width", "height"), self.size)), color_scheme=self.theme, has_touch=self.touch, **options)
        self.addCleanup(context.close)
        page = context.new_page()
        page.on("pageerror", lambda e: self.troubles.append(f"{e} {(e.stack or '')[:400]}"))
        page.on("console", lambda m: m.type == "error" and "127.0.0.1:65530" not in m.text and self.troubles.append(m.text))
        page.on("request", lambda r: "127.0.0.1:65530" in r.url or self.hosts.add(re.sub(r"^\w+://([^/]*).*", r"\1", r.url)))
        page.add_init_script(WATCH)
        page.goto(f"http://127.0.0.1:{self.server.port}/")
        page.wait_for_function("net.frames > 3 && document.querySelector('#rule .ln')")
        return page

    def tearDown(self):
        self.assertEqual(self.troubles, [])
        self.assertLessEqual(self.hosts, {f"127.0.0.1:{self.server.port}"})  # nothing from the internet

    # Hands and eyes

    def world(self, name):
        self.page.get_by_role("button", name=name, exact=True).click()
        self.page.wait_for_function("(n) => document.querySelector('#worlds [aria-current]')?.textContent === n", arg=name)
        self.page.wait_for_timeout(700)

    def edge(self):
        """Where the meters begin that are always there."""
        return self.page.evaluate("(document.querySelector('footer').offsetHeight ? document.querySelector('footer') : document.getElementById('meters')).getBoundingClientRect().top")

    def at(self, x, y):
        b = self.page.locator("#skin").bounding_box()
        return b["x"] + b["width"] * x, b["y"] + b["height"] * y

    def press(self, x, y, ms=60):
        self.page.mouse.move(*self.at(x, y))
        self.page.mouse.down()
        self.page.wait_for_timeout(ms)
        self.page.mouse.up()

    def drag(self, thing, dx, dy=0):
        thing.scroll_into_view_if_needed()
        b = thing.bounding_box()
        x, y = b["x"] + b["width"] / 2, b["y"] + b["height"] / 2
        self.page.mouse.move(x, y)
        self.page.mouse.down()
        for i in range(1, 11):
            self.page.mouse.move(x + dx * i / 10, y + dy * i / 10)
            self.page.wait_for_timeout(15)
        self.page.mouse.up()

    def program(self, source):
        """Another page changes the program, and this one follows."""
        control = test_play.Page(self.server.port)
        control.send("run", source=source)
        control.hear("ran")
        control.ws.close()
        first = re.search(r"//\[.*\n\s*(.*)", source)[1]
        self.page.wait_for_function("(t) => document.getElementById('rule').textContent.includes(t)", arg=first)

    def dsp(self):
        """The source that the server wants to run now."""
        control = test_play.Page(self.server.port)
        source = control.hear("state")["source"]
        control.ws.close()
        return source

    def columns(self, n, timeout=5000):
        """So many columns of lamps are on: the DSP runs WIDE with this number."""
        self.page.wait_for_function("(n) => net.led?.slice(0, 13).filter(Boolean).length === n", arg=n, timeout=timeout)

    def says(self):
        return self.page.locator("#voice").inner_text()

    def hears(self, words, timeout=4000):
        self.page.wait_for_function("(t) => document.getElementById('voice').innerText.includes(t)", arg=words, timeout=timeout)

    def covered(self):
        """Buttons that something else lies on. The lamps and the meters stay when a phone scrolls, and the rest goes by under them."""
        return self.page.evaluate("""() => [...document.querySelectorAll('button, input')].filter((e) => {
          const b = e.getBoundingClientRect(), x = b.left + b.width / 2, y = b.top + b.height / 2;
          if (!b.width || y < 0 || y > innerHeight || x < 0 || x > innerWidth || getComputedStyle(e).visibility === 'hidden') return false;
          const top = document.elementFromPoint(x, y);
          if (top?.closest(scrollY ? '#stage, footer' : 'footer') && !e.closest('#stage, footer')) return false;
          return top && top !== e && !e.contains(top) && !top.contains(e);
        }).map((e) => e.textContent || e.ariaLabel || e.id)""")

    def rule(self):
        return self.page.locator("#rule").inner_text()

    def lives(self, page=None):
        """New frames come."""
        page = page or self.page
        before = page.evaluate("net.frames")
        page.wait_for_function("(n) => net.frames > n + 5", arg=before, timeout=8000)

    def runs(self):
        """The newest code has reached the DSP and works."""
        self.page.wait_for_timeout(700)
        self.page.wait_for_function("!document.getElementById('code').classList.contains('works')", timeout=10000)
        self.lives()

    def type(self, text):
        """At the end of the last line of the rule."""
        line = self.page.locator("#rule .ln").last
        line.click(position={"x": line.bounding_box()["width"] - 4, "y": 10})
        self.page.locator(".cm-content").wait_for()
        self.page.keyboard.press("Control+End")
        self.page.keyboard.insert_text(text)

    def shot(self, name):
        if SHOTS:
            Path(SHOTS).mkdir(parents=True, exist_ok=True)
            self.page.screenshot(path=f"{SHOTS}/{name}-{self.size[0]}-{self.theme}.png")


class First(InTheBrowser):
    """What a visitor does in the first minute."""

    def test_touch_drag_choose_slow(self):
        page = self.page
        self.assertIn(f"{self.verb} an LED on this screen.", self.says())
        self.shot("1-first")
        self.press(0.4, 0.4)
        page.wait_for_function("net.light === 7 && net.loud > 0.02", timeout=2000)
        page.wait_for_function(f"({BLUE})('print') > 1000", timeout=1000)  # the picture waits for its sound
        self.shot("2-hit")
        self.drag(page.locator("#rule .move", has_text="tight").first, 90)
        self.assertTrue(any('"knob"' in m and '"tight"' in m for m in page.evaluate("net.sent")))
        self.assertIn("the drum again.", self.says())
        self.press(0.4, 0.4)
        self.hears("pull and select another line of code.")
        self.shot("3-tight")
        page.locator("#rule .swap", has_text="pull").first.click()
        page.locator("#slip button", has_text="Each row is a string").click()
        self.runs()
        self.assertIn("left + right - 2 * me", self.rule())
        self.press(0.4, 0.4)
        self.shot("4-strings")
        page.keyboard.press("Escape")
        page.evaluate("scrollTo(0, 0)")  # the lamps stay when it scrolls, and the lever goes under them
        line = page.locator("#line").bounding_box()
        page.mouse.move(line["x"] + 1, line["y"] + 8)
        page.mouse.down()
        for i in range(1, 21):
            page.mouse.move(line["x"] + line["width"] * 0.8 * i / 20, line["y"] + 8)
            page.wait_for_timeout(15)
        page.mouse.up()
        self.assertIn("96 times slower", page.locator("#pace").inner_text())
        self.assertIn("the drum now.", self.says())
        self.assertIn("500 times per second", page.locator("#rulesays").inner_text())
        self.press(0.3, 0.5)
        page.wait_for_timeout(1200)
        self.shot("5-slow")
        self.hears("Cut to reshape the drum.", 10000)

    def test_it_breathes_until_somebody_comes(self):
        """One lamp in the middle goes on and off, on the board too, without a sound. The first tap ends it."""
        page = self.page
        self.assertIn("about to hit a drum.", self.says())
        seen = page.evaluate("""async () => {
          const seen = [];
          for (let i = 0; i < 90; i++) { seen.push([net.led[3 * 13 + 6], net.loud, net.led.filter(Boolean).length]); await new Promise((go) => setTimeout(go, 50)); }
          return [Math.min(...seen.map((s) => s[0])), Math.max(...seen.map((s) => s[0])), Math.max(...seen.map((s) => s[1])), Math.max(...seen.map((s) => s[2])), Math.min(...seen.map((s) => s[2]))];
        }""")
        self.assertEqual(seen[0], 0)
        self.assertIn(seen[1], (2, 3, 4))
        self.assertEqual(seen[2], 0)
        self.assertLess(seen[3], 45)  # not the whole skin
        self.assertEqual(seen[4], 0)
        self.assertEqual(page.evaluate("net.sent.filter((m) => m.includes('touch'))"), [])

    def test_where_to_play(self):
        """Above the lamps stands that they are the place. A hand shows it until somebody has played them."""
        page, sign, pulse = self.page, self.page.locator("#sign"), self.page.locator("#pulse")
        self.assertEqual(sign.inner_text(), f"{self.verb} the LEDs on this screen to play. The LEDs on your board show the same pattern.")
        self.assertTrue(pulse.is_visible())
        self.press(0.5, 0.5)
        self.assertFalse(pulse.is_visible())
        page.locator("#extras").get_by_role("button", name="Cut", exact=True).click()
        self.assertIn("Drag across the LEDs to remove or restore them", sign.inner_text())
        page.wait_for_timeout(300)
        self.shot("cut")
        self.assertEqual(self.covered(), [])
        sign.get_by_role("button", name="Play drum").click()
        self.assertIn("to play", sign.inner_text())
        for name in WORLDS[1:]:
            self.world(name)
            self.assertTrue(pulse.is_visible(), name)
            self.assertTrue(sign.inner_text(), name)

    def test_words_for_this_hand(self):
        """A finger taps and a mouse clicks, whichever was used last."""
        page = self.page
        kinds = [("touch", "Tap"), ("mouse", "Click")] * 2
        for kind, verb in kinds:
            page.evaluate("(pointerType) => document.body.dispatchEvent(new PointerEvent('pointerdown', {pointerType, bubbles: true}))", kind)
            self.assertIn(f"{verb} an LED on this screen.", self.says())
            self.assertIn(f"{verb} the LEDs on this screen", page.locator("#sign").inner_text())

    def test_the_next_person(self):
        """Somebody else did the first steps in this browser: they can be shown again."""
        page = self.page
        self.press(0.4, 0.4)
        self.hears("Drag tight to the right.")
        self.assertNotIn("Show instructions again", self.says())  # it is the same person
        page.reload()
        page.wait_for_function("net.frames > 3 && document.querySelector('#rule .ln')")
        page.locator("#note").get_by_role("button", name="Show instructions again").click()
        self.hears("an LED on this screen.")
        self.assertNotIn("Show instructions again", self.says())

    def test_a_new_browser(self):
        """It changes code at once. Another one, new too, does the same."""
        for text, line in (("Each row is a string", "left + right - 2 * me"), ("pulls back harder", "- 4.6 * me")):
            self.page = page = self.open()
            page.locator("#rule .swap", has_text="pull").first.click()
            page.locator("#slip button", has_text=text).click()
            self.runs()
            self.assertIn(line, self.rule())
            self.assertIn(line, self.dsp())
            self.assertEqual(page.locator("form").count(), 0)


@unittest.skipIf(AT, "needs an app that can be stopped")
class Stops(InTheBrowser):
    SIZES = ((1920, 880), (1366, 650), (390, 844))  # a monitor on the board with the bars of its browser, a laptop, a phone

    def setUp(self):
        type(self).server = test_play.Server()
        self.addCleanup(self.server.close)
        self.troubles, self.hosts = [], set()

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.server.close()

    def seen(self, page, what):
        """All of it, without scrolling."""
        page.wait_for_function("(t) => document.getElementById('voice').innerText.includes(t)", arg=what, timeout=5000)
        page.wait_for_timeout(300)
        for id in ("say", "note"):
            box, edge = page.locator(f"#{id}").bounding_box(), page.evaluate("document.querySelector('footer').getBoundingClientRect().height && document.querySelector('footer').getBoundingClientRect().top || innerHeight")
            self.assertTrue(box and box["y"] >= 0 and box["y"] + box["height"] <= edge, (page.viewport_size, id, box, edge))

    def pages(self):
        for self.size in self.SIZES:
            for whole in False, True:
                page = self.open()
                if whole:
                    page.locator("#whole").click()
                    page.locator(".cm-content").wait_for()
                    page.evaluate("scrollTo(0, 400)")
                yield page

    def test_stop_and_start(self):
        """The page says how the sound comes back, and forgets it when the app runs again."""
        pages = list(self.pages())
        self.server.stop()
        for page in pages:
            self.seen(page, f"{test_play.NAME} has stopped.")
            self.assertIn("To bring back the headphone output, restart the board. To keep playing, click Run in App Lab.", page.locator("#voice").inner_text())
        self.page = pages[0]
        if SHOTS:
            pages[0].screenshot(path=f"{SHOTS}/stopped-1920.png")
        self.server.process = subprocess.Popen(self.server.process.args, stdout=self.server.log, stderr=self.server.log, env={**os.environ, "APP": self.server.dir.name})
        for page in pages:
            page.wait_for_function("!document.body.innerText.includes('has stopped')", timeout=90000)
            self.lives(page)
        self.troubles.clear()

    def test_the_network_is_lost(self):
        for page in self.pages():
            page.evaluate("window.dead = 1; sock.close()")
            self.seen(page, "The connection to the board is lost.")
            self.assertNotIn("has stopped", page.locator("#voice").inner_text())


class Work(InTheBrowser):
    def every_button(self, name):
        """Each button, again and again until there is no new one. The program goes on."""
        self.world(name)
        done, gone, still = set(), 0, False
        while True:
            texts = self.page.evaluate("""() => {
              document.querySelector('[data-next]')?.removeAttribute('data-next');
              window.buttons = [...document.querySelectorAll('main button')].filter((b) => b.offsetWidth && getComputedStyle(b).visibility !== 'hidden' && !b.disabled && !(b.dataset.k % 5));
              return buttons.map((b) => (b.getAttribute('aria-label') || b.textContent.slice(0, 40) + b.id).replace(/^.*, step/, 'step'));
            }""")
            new = next((i for i, t in enumerate(texts) if t not in done), None)
            if new is None and still:
                break
            still = new is None  # look twice: the page may be in the middle of a movement
            if still:
                self.page.wait_for_timeout(900)
                continue
            text = texts[new]
            if text.startswith("Choose an audio"):
                done.add(text)  # opens a file: test_song
                continue
            self.page.evaluate("(i) => { buttons[i].dataset.next = 1; }", new)
            try:
                self.page.locator("[data-next]").click(timeout=8000)
            except PlaywrightError as e:  # the page has just drawn it again
                gone += 1
                self.assertLess(gone, 6, f"{name}, {text}: {e}")
                continue
            done.add(text)
            self.page.wait_for_timeout(250)
            if "Record" in text:
                self.page.wait_for_timeout(500)
            for form in self.page.locator("#worlds form").all():
                self.page.keyboard.press("Escape")
                form.wait_for(state="detached")
        self.assertGreater(len(done), 9, done)
        self.assertEqual(self.troubles, [], done)
        if self.page.locator("#seal[aria-pressed=true]").count():
            self.page.locator("#seal").click()
        self.runs()

    def test_every_button_drum(self):
        self.every_button("Drum")

    def test_every_button_flame(self):
        self.every_button("Flame")

    def test_every_button_song(self):
        self.every_button("Song")

    def test_every_button_seeds(self):
        self.every_button("Seeds")

    def test_every_button_learn(self):
        self.every_button("Learn")

    def test_lines_of_each_program(self):
        """What is large on the page. The comments above may talk about the marks around it."""
        for name in WORLDS:
            self.world(name)
            with self.subTest(name):
                code = self.page.evaluate("[...document.querySelectorAll('#rule .ln, #captions .ln')].map((e) => e.textContent.trim()).filter(Boolean)")
                self.assertEqual(len(code), 9 if name == "Seeds" else 3, code)
                self.assertNotIn("//", "".join(code))

    def test_the_browser_works_too(self):
        """On the monitor of the board the page says why the CPU has so much to do. Another computer draws for itself."""
        for board in (True, False):
            page = self.page.context.new_page()
            page.add_init_script("""Object.defineProperty(navigator, 'userAgentData', {value: {getHighEntropyValues: async () => ({platform: 'Linux', architecture: '%s'})}});
              { const W = WebSocket; window.WebSocket = class extends W { set onmessage(f) { super.onmessage = (e) => {
                const m = typeof e.data === 'string' && JSON.parse(e.data);
                f(m && m.type === 'load' ? {data: JSON.stringify({...m, cpu: [70, 60, 50, 60], mine: 6, desktop: 48})} : e);
              }; } }; }""" % ("arm" if board else "x86"))
            page.goto(self.page.url)
            page.wait_for_function("document.getElementById('does').textContent.includes('Linux uses 6% for it.')")
            page.wait_for_timeout(1200)
            with self.subTest(board=board):
                self.assertEqual("The browser and the display use 48%. Open this page on another computer to free up that time." in page.locator("#does").inner_text(), board)
                self.assertEqual([page.evaluate("(i) => +document.querySelectorAll('.parts i')[i].style.getPropertyValue('--much')", i) for i in range(3)], [0.06, 0.48, 0.06])
                page.locator("#meters button", has_text="CPU").click()
                self.assertIn("The App uses 6% of the CPU. The browser and the display use 48%, and other tasks use 6%.", page.locator("#voice").inner_text())
                self.assertEqual(page.evaluate("document.querySelector('#pulse .wave').getAnimations()[0]?.effect.getTiming().iterations"), 8 if board else None if page.locator("#pulse").is_hidden() else float("inf"))
            page.close()

    @unittest.skipIf(AT, "needs a server of its own")
    def test_logo(self):
        """It never costs the menu a line, and it stays blue when Linux runs the program."""
        server = test_play.Server()  # other tests save programs, and the menu keeps their names
        self.addCleanup(server.close)
        url = f"http://127.0.0.1:{server.port}/"
        for width, height, logo, name in (1440, 900, True, True), (1000, 800, True, False), (390, 780, False, False), (844, 390, True, False):
            page = self.page.context.new_page()
            page.set_viewport_size({"width": width, "height": height})
            page.goto(url)
            page.wait_for_function("document.querySelectorAll('#worlds button').length > 4 && document.querySelector('#app').textContent")
            with self.subTest(width=width):
                self.assertEqual((page.locator("#brand svg").is_visible(), page.locator("#app").is_visible()), (logo, name))
                self.assertEqual(page.locator("#app").text_content(), page.title())
                self.assertEqual(len({b["y"] for b in (e.bounding_box() for e in page.locator("#worlds button").all()[:5])}), 1)
                blue = "getComputedStyle(document.querySelector('#brand .on')).fill"
                before = page.evaluate(blue)
                page.evaluate("document.documentElement.dataset.runner = 'linux'")
                self.assertEqual(page.evaluate(blue), before)
            page.close()
        page = self.page.context.new_page()
        page.set_viewport_size({"width": 1440, "height": 900})
        page.goto(url)
        page.wait_for_function("document.querySelector('#app').textContent")
        seen = []
        for more in range(14):  # programs of the user
            page.evaluate("document.querySelector('#worlds').append(Object.assign(document.createElement('button'), {textContent: 'my program'}))")
            page.wait_for_timeout(60)
            rows = page.evaluate("new Set([...document.querySelectorAll('#worlds button')].map((b) => b.offsetTop)).size")
            seen.append((page.locator("#app").is_visible(), page.locator("#brand svg").is_visible(), rows))
        self.assertEqual((seen[0], seen[-1][:2]), ((True, True, 1), (False, True)))
        self.assertIn((False, True, 1), seen)
        self.assertFalse([s for s in seen if s[0] and s[2] > 1 or not s[1] and s[2] > 1], "a line lost to the name or for nothing")
        page.close()
        icon = self.page.request.get(url + self.page.get_attribute("link[rel=icon]", "href"))
        self.assertIn("svg", icon.headers["content-type"])

    def test_the_board_never_plays_in_its_browser(self):
        """Not even before the server has said where the sound plays: it would be loud, or play twice."""
        for arm, made in (True, 0), (False, 1):
            page = self.page.context.new_page()
            page.add_init_script(WATCH)
            page.add_init_script("""window.made = 0; { const A = AudioContext; window.AudioContext = class extends A { constructor(o) { super(o); window.made++; } }; }
              Object.defineProperty(navigator, 'userAgentData', {value: {getHighEntropyValues: async () => ({platform: 'Linux', architecture: '%s'})}});
              { const W = WebSocket; window.WebSocket = class extends W {
                set onmessage(f) { super.onmessage = (e) => { if (typeof e.data !== 'string' || JSON.parse(e.data).type !== 'board') f(e); }; } }; }""" % ("arm" if arm else "x86"))
            page.goto(self.page.url)
            page.wait_for_function("net.frames > 3")
            page.mouse.click(200, 200)
            page.wait_for_timeout(300)
            with self.subTest(arm=arm):
                self.assertEqual(page.evaluate("made"), made)
            page.close()

    def test_where_the_sound_plays(self):
        """On the screen of the board: what its monitor says, and nothing that nobody can know. Each choice starts quietly."""
        for monitor, outputs, says in ((True, [["display", "Monitor"], ["usb", "USB speaker"]], "Your monitor accepts audio. If you hear nothing, check that it has speakers, or connect headphones to its audio jack."),
                                       (False, [], "Your monitor reports that it does not accept audio. Connect a USB or Bluetooth speaker, or listen on your phone."), (None, [], "No monitor detected.")):
            page = self.page.context.new_page()
            page.add_init_script(WATCH)
            page.add_init_script("""window.output = null; Object.defineProperty(navigator, 'userAgentData', {value: {getHighEntropyValues: async () => ({platform: 'Linux', architecture: 'arm'})}});
              { const W = WebSocket; window.WebSocket = class extends W {
                set onmessage(f) { this.go = f; super.onmessage = (e) => { const m = typeof e.data === 'string' && JSON.parse(e.data);
                  f(m && m.type === 'board' ? {data: JSON.stringify({...m, monitor: %s, outputs: %s, output: window.output, address: 'http://10.0.0.7:7000'})} : e); }; }
                send(s) { const m = typeof s === 'string' && JSON.parse(s); if (m?.do !== 'output') return super.send(s); net.sent.push(s); window.output = m.name; this.go({data: JSON.stringify({type: 'output', name: m.name})}); }
              }; }""" % (json.dumps(monitor), json.dumps(outputs)))
            page.goto(self.page.url)
            page.wait_for_function("net.frames > 3 && document.body.classList.contains('here')")
            with self.subTest(monitor):
                page.locator("#mute").click()
                sheet = page.locator("#slip")
                self.assertIn(says, sheet.inner_text())
                self.assertIn("http://10.0.0.7:7000", sheet.inner_text())
                box = sheet.bounding_box()
                self.assertLessEqual(box["y"] + box["height"], page.evaluate("document.querySelector('footer').getBoundingClientRect().top"))
                self.assertEqual(sheet.locator("button", has_text="test sound").count(), 0)  # nothing plays on the board yet
                self.assertEqual(sheet.locator("button", has_text="Monitor").count(), bool(outputs))
                if outputs:
                    sheet.locator("button", has_text="Monitor").click()
                    sheet.locator("button", has_text="Play a test sound").click()
                    sent = [json.loads(m) for m in page.evaluate("net.sent")]
                    self.assertNotIn("loud", next(m for m in sent if m["do"] == "output"))  # the board knows how it starts quietly
                    self.assertIn("test_sound", [m["do"] for m in sent])
                    self.assertEqual(sheet.locator("button[aria-pressed=true]").inner_text(), "Monitor")
                    if SHOTS:
                        page.screenshot(path=f"{SHOTS}/sound-sheet.png")
            page.close()

    def test_who_does_the_work(self):
        """What each processor does, always at the lower edge. The same program runs on Linux too, and comes back."""
        page, does, dsp = self.page, self.page.locator("#does"), self.page.locator("#meters li").last
        for name, what in zip(WORLDS, ("drum", "flame", "song", "program", "program")):
            self.world(name)
            page.wait_for_function("(t) => document.getElementById('does').textContent.startsWith(t)", arg=f"The DSP is running your {what}: ")
            self.assertRegex(does.inner_text(), r"busy\. Linux uses .*% for it\.")
        self.world("Drum")
        self.assertRegex(page.locator("#meters").inner_text(), r"(?s)CPU.*%.*GPU.*asleep.*Video.*asleep.*DSP.*%")
        self.assertIn("The DSP calculates every point", self.says())
        runner = page.locator("#runner")
        runner.get_by_role("radio", name="Linux").click()
        self.hears("Linux is running your drum now.")
        self.assertNotIn("does all the work", self.says())
        page.wait_for_function("document.getElementById('does').textContent.startsWith('Linux is running your drum')")
        self.assertIn("free", dsp.inner_text())
        self.lives()
        self.press(0.4, 0.4)
        page.wait_for_function("net.light === 7 && net.loud > 0.02", timeout=2000)
        self.shot("linux")
        page.locator("#what button", has_text="Stress Linux").click()
        self.hears("Your drum is competing with eight busy programs for the CPU.")
        self.assertIn("Linux with your drum", page.locator("#extras").inner_text())
        page.locator("#what button", has_text="Run on DSP").click()
        self.hears("The DSP is running your drum again.")
        page.wait_for_function("document.getElementById('does').textContent.startsWith('The DSP is running your drum: ')")
        self.assertNotIn("Linux with a simple clock", page.locator("#extras").inner_text())
        runner.get_by_role("radio", name="DSP").press("ArrowRight")
        self.hears("Linux is running your drum now.")
        page.keyboard.press("ArrowLeft")
        self.hears("The DSP is running your drum again.")
        page.locator("#meters button", has_text="GPU").click()  # what a meter counts
        self.hears("not how hard it works")
        page.locator("#meters button", has_text="DSP").click()
        self.assertRegex(self.says(), r"This is version \d+\.\d+\.\d+ of the DSP brick\.")
        page.locator("#seal").click()
        page.wait_for_function("document.getElementById('does').textContent.includes('program is paused')")
        page.locator("#seal").click()

    def test_mistake(self):
        self.type(" me = me * smoth(1, 0.01);")
        self.page.locator(".mistake").wait_for(timeout=8000)
        self.assertIn("Your code does not compile yet.", self.says())
        self.assertIn("Check line 3.", self.says())  # as people count, not as the compiler does
        self.assertIn("The last working version is running, not this one.", self.page.locator("#rulesays").inner_text())
        self.shot("mistake")
        self.lives()  # the last good one
        box = self.page.locator(".mistake").first.bounding_box()
        self.assertGreaterEqual(box["x"], 0)
        self.assertLessEqual(box["x"] + box["width"], self.size[0])
        self.page.locator(".mistake button").first.click()  # Replace it with smooth
        self.runs()
        self.assertIn("smooth", self.rule())
        self.hears("Your change is running.", 2000)

    def test_two_letters_the_wrong_way_round(self):
        """`up` has fewer letters to change, and is not what somebody means who types `plul`."""
        for typed, meant in ((" me = me * 1; plul = 0;", "pull"), (" me = me * smotoh(1, 0.01);", "smooth")):
            with self.subTest(typed):
                self.type(typed)
                self.page.locator(".mistake button", has_text=f"Replace it with {meant}").click(timeout=8000)
                self.runs()
                self.page.locator("#again").click()
                self.page.wait_for_timeout(600)

    def test_mistake_in_the_whole_file(self):
        """The numbers of the lines stand beside their lines, also after the note."""
        page = self.page
        self.type(" me = me * smoth(1, 0.01);")
        page.locator(".mistake").wait_for(timeout=8000)
        page.locator("#whole").click()
        page.locator(".cm-lineNumbers").wait_for()
        page.wait_for_timeout(600)
        line = int(re.search(r"Check line (\d+)\.", self.says())[1])
        self.assertGreater(line, 20)
        self.shot("whole-mistake")
        off = page.evaluate("""() => {
          const top = (e) => e.getBoundingClientRect(), lines = [...document.querySelectorAll('.cm-line')].map(top);
          return [...document.querySelectorAll('.cm-lineNumbers .cm-gutterElement')].filter((e) => top(e).height > 5).map((e) => {
            const b = top(e), beside = Math.min(...lines.map((l) => Math.abs(l.top - b.top)));
            return [e.textContent, beside];
          });
        }""")
        self.assertGreater(len(off), 20)
        self.assertGreater(max(int(n) for n, _ in off), line)
        self.assertEqual([o for o in off if o[1] > 1.5], [])

    def test_write_on_in_a_wrong_line(self):
        """The note stands between two lines of the text. Who types over it changes one of them, not both."""
        page = self.page
        line = page.locator("#rule .ln").nth(1)
        line.click(position={"x": line.bounding_box()["width"] - 4, "y": 10})
        page.locator(".cm-content").wait_for()
        page.keyboard.press("End")
        page.keyboard.type(" smoth")
        lines = page.locator(".cm-line")
        first, _, last = lines.all_inner_texts()
        for keys, text in ([], "xy"), (["ArrowLeft"] * 3, "z"), (["End", "Control+Shift+ArrowLeft"], "word"):
            page.locator(".mistake").wait_for(timeout=8000)
            page.wait_for_timeout(700)
            for key in keys:
                page.keyboard.press(key)
            page.keyboard.type(text)
            now = lines.all_inner_texts()
            self.assertEqual([now[0], *now[2:]], [first, last], text)
            self.assertIn(text, now[1])
        page.keyboard.press("Control+z")
        self.assertEqual(lines.count(), 3)
        self.assertEqual(self.troubles, [])

    def test_on_its_way(self):
        """Nothing runs before the DSP says so."""
        page = self.page
        page.locator("#rule .swap", has_text="pull").first.click()
        self.assertIn("is running now", page.locator("#slip [aria-checked=true]").inner_text())
        page.evaluate("window.waiting = []")
        page.locator("#slip button", has_text="Each row is a string").click()
        page.wait_for_timeout(1500)
        self.assertIn("is loading", page.locator("#slip [aria-checked=true]").inner_text())
        self.assertIn("The board is compiling this code", page.locator("#rulesays").inner_text())
        self.shot("on-its-way")
        page.evaluate("release()")
        page.wait_for_function("document.querySelector('#slip [aria-checked=true]').innerText.includes('is running now')")
        self.assertIn("These three lines make the drum vibrate", page.locator("#rulesays").inner_text())

    def test_praise(self):
        """Only for the line that ran: not when an older change arrives after a wrong line was typed."""
        page = self.page
        page.evaluate("""() => {
          window.waiting = [], window.heard = [];
          new MutationObserver(() => heard.push(document.getElementById('new').textContent)).observe(document.getElementById('new'), {childList: true});
        }""")
        self.drag(page.locator("#rule .move:not(.knob)").first, 40)
        self.type(" me = me * smoth(1, 0.01);")
        page.evaluate("release()")
        page.locator(".mistake").wait_for(timeout=8000)
        self.assertIn("Your code does not compile yet.", self.says())
        self.assertNotIn("Your change is running.", page.evaluate("heard"))

    def test_drag_a_number(self):
        """Light and sound follow the pointer. Undo is one step back."""
        page = self.page
        self.program(WIDE)
        self.columns(3)
        number = page.locator("#rule .move").first
        b = number.bounding_box()
        x, y = b["x"] + b["width"] / 2, b["y"] + b["height"] / 2
        page.mouse.move(x, y)
        page.mouse.down()
        page.mouse.move(x + 20, y)
        self.columns(4)  # 3.5: this step is compiled
        page.wait_for_function("net.said.some((m) => m.includes('ran') && m.includes('wide = 3.5'))")
        page.evaluate("net.said = []")
        for way, columns in ((60, 5), (100, 6), (140, 7), (260, 10), (180, 8)):  # each time half a column less than that
            page.mouse.move(x + way, y)
            started = time.monotonic()
            self.columns(columns, 1000)
            self.assertLess(time.monotonic() - started, 0.4)
        page.wait_for_timeout(200)
        said = [m for m in page.evaluate("net.said.map(JSON.parse)") if m["type"] == "ran"]
        self.assertGreaterEqual(len(said), 5)
        self.assertEqual({m["ms"] for m in said}, {0})  # no compiler
        page.mouse.up()
        self.assertIn("wide = 7.5", self.rule())
        self.runs()
        self.assertIn("wide = 7.5", self.dsp())
        rises = page.evaluate("[...net.sound].filter((v, i, all) => i && all[i - 1] < 0 && v >= 0).length")
        self.assertAlmostEqual(rises, 750 * 0.02, delta=1)
        page.locator("#undo").click()
        self.columns(3)
        self.assertIn("wide = 3.0", self.rule())
        self.assertTrue(page.locator("#undo").is_visible())  # what the other page wrote is still behind it

    def test_drag_after_a_knob(self):
        """A knob that was moved does not make the next number wait for two compilations."""
        page = self.page
        self.drag(page.locator("#rule [data-knob=tight]"), 60)
        page.evaluate("net.said = []")
        self.drag(page.locator("#rule .move:not(.knob)").first, 40)
        self.runs()
        times = [m["ms"] for m in page.evaluate("net.said.map(JSON.parse)") if m["type"] == "ran"]
        self.assertEqual(sum(ms > 0 for ms in times), 1, times)

    def test_drag_ends_on_the_way(self):
        """The last step counts, also if the DSP still had the first one when the pointer went up."""
        page = self.page
        self.program(WIDE)
        self.columns(3)
        page.evaluate("window.waiting = []")
        self.drag(page.locator("#rule .move").first, 200)
        self.assertIn("wide = 8.0", self.rule())
        page.wait_for_timeout(500)
        self.assertNotIn("wide = 8.0", self.dsp())
        page.evaluate("release()")
        self.columns(8)
        self.runs()
        self.assertIn("wide = 8.0", self.dsp())

    def other_width(self):
        """WIDE with 3 columns, then with 8."""
        self.program(WIDE)
        self.columns(3)
        self.drag(self.page.locator("#rule .move").first, 200)
        self.columns(8)
        self.runs()

    def test_hear_the_one_before(self):
        """It plays as long as the button is held. Whatever ends that, the new one comes back."""
        page = self.page
        self.other_width()
        button = page.locator("#before")
        x, y = (button.bounding_box()[k] + 10 for k in "xy")
        page.mouse.move(x, y)
        page.mouse.down()
        self.columns(3)
        self.assertIn("wide = 3.0", self.rule())
        self.assertIn("This is the version before your last change.", self.says())
        self.shot("one-before")
        page.mouse.up()
        self.columns(8)
        self.assertIn("wide = 8.0", self.rule())
        page.mouse.move(5, 5)

        button.focus()
        for key in ("Space", "Enter"):
            page.keyboard.down(key)
            self.columns(3)
            page.keyboard.up(key)
            self.columns(8)
        for lost in ("document.activeElement.blur()", "dispatchEvent(new Event('blur'))", "dispatchEvent(new Event('pagehide'))",
                     "Object.defineProperty(document, 'hidden', {value: true, configurable: true}); document.dispatchEvent(new Event('visibilitychange')); delete document.hidden"):
            with self.subTest(lost):
                button.focus()
                page.keyboard.down("Space")
                self.columns(3)
                page.evaluate(lost)
                self.columns(8)
                page.keyboard.up("Space")
        with self.subTest("the pointer is taken away"):
            page.mouse.move(x, y)
            page.mouse.down()
            self.columns(3)
            page.evaluate("document.getElementById('before').dispatchEvent(new PointerEvent('pointercancel'))")
            self.columns(8)
            page.mouse.up()
        with self.subTest("shorter than the DSP needs"):
            page.evaluate("net.sent = []")
            page.keyboard.press("Space")
            page.wait_for_timeout(400)
            self.columns(8)
            self.assertIn("wide = 8.0", self.dsp())
        self.assertIn("wide = 8.0", self.rule())

    def test_a_tap_compares(self):
        """Who only taps hears the old one for three seconds."""
        page = self.page
        self.other_width()
        page.locator("#before").click()
        for _ in range(4):
            page.wait_for_timeout(500)
            self.columns(3)
        self.columns(8, timeout=3000)
        self.assertIn("wide = 8.0", self.rule())
        page.locator("#before").click()
        self.columns(3)
        page.keyboard.press("Tab")  # and whoever goes on has the new one at once
        self.columns(8, timeout=1500)

    def test_hear_the_one_before_and_close(self):
        """The page is closed, or loses its connection, while the old one plays."""
        page = self.page
        self.other_width()
        page.locator("#before").focus()
        page.keyboard.down("Space")
        self.columns(3)
        page.evaluate("window.dead = 1; sock.close()")
        page.wait_for_function("document.body.innerText.includes('The connection to the board is lost')", timeout=5000)
        page.keyboard.up("Space")
        page.evaluate("window.dead = 0")
        self.columns(8)
        self.assertIn("wide = 8.0", self.rule())
        page.locator("#before").focus()
        page.keyboard.down("Space")
        self.columns(3)
        page.close()
        time.sleep(1)
        self.assertIn("wide = 8.0", self.dsp())

    def test_hear_the_drum_before(self):
        """Both programs get the same touch, also when only a knob is different and nothing is compiled."""
        page = self.page
        self.press(0.3, 0.6)
        self.drag(page.locator("#rule [data-knob=tight]"), 60)
        page.wait_for_timeout(300)
        tight = "document.querySelector('#rule [data-knob=tight]').getAttribute('aria-valuenow')"
        now = page.evaluate(tight)
        page.evaluate("net.sent = []")
        page.locator("#before").focus()
        page.keyboard.down("Space")
        page.wait_for_timeout(300)
        self.assertLess(float(page.evaluate(tight)), float(now))
        touches = "net.sent.map(JSON.parse).filter((m) => m.do === 'touch' && m.down)"
        self.assertEqual(len(page.evaluate(touches)), 1)
        page.keyboard.up("Space")
        page.wait_for_timeout(300)
        self.assertEqual(page.evaluate(tight), now)
        self.assertEqual(len(page.evaluate(touches)), 2)
        self.assertEqual(len({(m["x"], m["y"]) for m in page.evaluate(touches)}), 1)
        self.assertFalse(page.evaluate("net.sent.some((m) => m.includes('\"run\"'))"))
    def test_crash(self):
        """The DSP stops the program, the page says at which line, and the last good one plays again."""
        self.type(" *(volatile int *)1 = 5;")
        self.page.locator(".mistake").wait_for(timeout=15000)
        self.assertRegex(self.page.locator(".mistake").first.inner_text(), "Your code used (memory|a pointer)")
        self.assertIn("The DSP stopped your program.", self.says())
        self.shot("crash")
        self.lives()
        self.press(0.4, 0.4)
        self.page.wait_for_function("net.light === 7", timeout=3000)

    def test_endless_loop(self):
        self.page.evaluate("""() => { window.heard = []; new MutationObserver(() => heard.push(document.getElementById('new').textContent))
          .observe(document.getElementById('new'), {childList: true, subtree: true}); }""")
        self.type(" while (1) ;")
        self.page.locator(".mistake").wait_for(timeout=15000)
        self.assertNotIn("Your change is running.", self.page.evaluate("heard"))
        self.assertRegex(self.page.locator(".mistake").first.inner_text(), "did not return|sends no frames")
        self.lives()

    def test_words_of_the_headline(self):
        """What the large words say can be done with them: drag a knob and the time, open the list."""
        page, big = self.page, self.page.locator("#say .word")
        self.press(0.4, 0.4)
        page.wait_for_timeout(5200)
        self.press(0.4, 0.4)
        self.assertEqual(self.says().splitlines()[0], "Drag tight to the right.")
        was = float(page.locator("#rule [data-knob=tight]").get_attribute("aria-valuenow"))
        self.drag(big, 100)
        self.assertGreater(float(page.locator("#rule [data-knob=tight]").get_attribute("aria-valuenow")), was * 1.5)
        self.hears("Click the drum again.")
        self.press(0.4, 0.4)
        self.hears("Click pull and select another line of code.")
        big.click()
        page.locator("#slip button", has_text="Each row is a string").click()
        self.runs()
        self.assertIn("left + right - 2 * me", self.dsp())
        page.keyboard.press("Escape")
        page.locator("#rule .swap", has_text="pull").first.hover()
        self.assertIn("How strongly the nearby points pull on this one.", page.locator("#rulesays").inner_text())
        self.assertIn("Drag time to the mark on the right.", self.says())  # what to do keeps its place
        self.assertEqual(page.locator("#ties .ring:not(.soft)").count(), 2)  # a string has two
        page.mouse.move(5, 300)
        self.hears("Drag time to the mark")
        self.drag(big, 150)
        self.assertIn("times slower", page.locator("#pace").inner_text())

    def test_each_program_keeps_my_line(self):
        self.page.locator("#rule .swap", has_text="pull").first.click()
        self.page.locator("#slip button", has_text="pulls back harder").click()
        self.runs()
        self.page.keyboard.press("Escape")
        self.drag(self.page.locator("#rule [data-knob=tight]"), 60)
        mine = self.rule()
        self.world("Flame")
        self.assertFalse(self.page.locator("#again").is_visible())
        self.world("Drum")
        self.runs()
        self.assertEqual(self.rule(), mine)
        self.assertIn("4.6 * me", self.dsp())
        self.page.locator("#again").click()
        self.runs()
        self.assertNotIn("4.6 * me", self.dsp())
        self.world("Flame")
        self.world("Drum")
        self.assertNotIn("4.6 * me", self.rule())

    def test_time_selects_no_text(self):
        self.drag(self.page.locator("#time"), 300)
        self.assertEqual(self.page.evaluate("getSelection().toString()"), "")

    def test_calm_lamps(self):
        """Who asks for less motion gets lamps that do not flash: at most 3 times a second."""
        flashes = """async () => {
          const c = document.getElementById('print'), g = Object.assign(document.createElement('canvas'), {width: c.width, height: c.height}).getContext('2d', {willReadFrequently: true}), b = document.getElementById('skin').getBoundingClientRect(), k = c.width / c.getBoundingClientRect().width;
          const spots = [[3, 3], [6, 3], [9, 4], [6, 6], [1, 1]].map(([x, y]) => [(b.left - c.getBoundingClientRect().left + (x + 0.5) * b.width / 13) * k | 0, (b.top - c.getBoundingClientRect().top + (y + 0.5) * b.height / 8) * k | 0]);
          const seen = spots.map(() => []);
          for (const end = performance.now() + 3000; performance.now() < end;) {
            await new Promise(requestAnimationFrame);
            g.drawImage(c, 0, 0); // the GPU has painted it
            spots.forEach(([x, y], i) => { const [r, green, b] = g.getImageData(x, y, 1, 1).data; seen[i].push((r * 0.2126 + green * 0.7152 + b * 0.0722) / 255); });
          }
          return Math.max(...seen.map((all) => {
            let turns = 0, way = 0, from = all[0];
            for (const v of all) {
              if (way >= 0 && v < from - 0.1 || way <= 0 && v > from + 0.1) { way = v > from ? 1 : -1; from = v; turns++; }
              else if (way > 0 ? v > from : v < from) from = v;
            }
            return turns / 2 / 3;
          }));
        }"""
        self.press(0.4, 0.4)
        self.assertGreater(self.page.evaluate(flashes), 3)  # else this test sees nothing
        self.page = self.open(reduced_motion="reduce")
        self.press(0.4, 0.4)
        self.page.wait_for_timeout(1000)
        self.assertGreater(self.page.evaluate(BLUE, "print"), 1000)
        self.assertLessEqual(self.page.evaluate(flashes), 3)

    def test_a_program_of_ones_own(self):
        """All out, five lines in: the empty page is no fault of the memory, the click may go below the text, and the words are not about the drum."""
        page = self.page
        page.locator("#whole").click()
        page.locator(".cm-content").click()
        page.keyboard.press("Control+a")
        page.keyboard.press("Delete")
        page.wait_for_function("document.getElementById('news').innerText.includes('compile') || document.getElementById('code').innerText.includes('empty')", timeout=8000)
        self.assertIn("This program is empty.", page.locator("body").inner_text())
        page.evaluate("document.activeElement.blur()")
        b, last = page.locator("#code").bounding_box(), page.locator(".cm-content").bounding_box()
        page.mouse.click(b["x"] + b["width"] / 2, min(b["y"] + b["height"], self.edge()) - 12)
        self.assertGreater(min(b["y"] + b["height"], self.edge()) - 12, last["y"] + last["height"])
        self.assertTrue(page.evaluate("document.activeElement.classList.contains('cm-content')"))
        page.evaluate("""() => { const data = new DataTransfer();
          data.setData('text/plain', 'float light(float x, float y, float t)\\n{\\n\\treturn sinf(hypotf(x - 6, y - 3.5) - 4 * t);\\n}\\n');
          document.activeElement.dispatchEvent(new ClipboardEvent('paste', {clipboardData: data, bubbles: true, cancelable: true})); }""")
        self.runs()
        line, below = page.locator(".cm-line").first.bounding_box(), page.locator(".cm-content").bounding_box()
        page.mouse.move(line["x"] + 50, line["y"] + 8)  # what somebody marks stays marked, also when the mouse goes up below the text
        page.mouse.down()
        page.mouse.move(line["x"] + 80, below["y"] + below["height"] + 30, steps=5)
        page.mouse.up()
        self.assertGreater(len(page.evaluate("getSelection().toString()")), 20)
        words = page.locator("body").inner_text()
        for old in ("`pull`", "another line of code", "make the drum", "makes the drum"):
            self.assertNotIn(old, words)

    def test_the_last_program_is_not_lost(self):
        """Somebody leaves the page without saving, and the board starts the drum anew: their version is offered."""
        page = self.page
        page.locator("#rule .swap", has_text="pull").first.click()
        page.locator("#slip button", has_text="Each row is a string").click()
        self.runs()
        self.assertIn("2 * me", self.rule())
        page.wait_for_function("Object.keys(localStorage).some((k) => k.startsWith('draft.'))")
        original = page.evaluate("import('./js/page.js').then((m) => m.S.original)")
        page.goto("about:blank")
        control = test_play.Page(self.server.port)
        control.send("run", source=original)
        control.hear("ran")
        control.ws.close()
        page.goto(f"http://127.0.0.1:{self.server.port}/")
        self.hears("You changed this program the last time.", 8000)
        self.assertIn("4 * me", self.rule())
        page.locator("#news").get_by_role("button", name="Restore my changes").click()
        self.runs()
        self.assertIn("2 * me", self.rule())

    def test_a_browser_that_is_full(self):
        """What the page wants to keep there is not worth a program that stands still."""
        page = self.page
        page.evaluate("() => { Storage.prototype.setItem = () => { throw new DOMException('full', 'QuotaExceededError'); }; }")
        page.locator("#rule .swap", has_text="pull").first.click()
        page.locator("#slip button", has_text="Each row is a string").click()
        self.runs()
        self.assertNotIn("compiling", page.locator("#rulesays").inner_text())
        page.locator("#undo").click()
        self.runs()
        self.assertIn("4 * me", self.rule())

    def test_a_brace_stays_one(self):
        """Who types a program from a page types both braces."""
        page = self.page
        page.locator("#whole").click()
        page.locator(".cm-content").click()
        page.keyboard.press("Control+a")
        page.keyboard.press("Delete")
        for line in ("float light(float x, float y, float t)", "{", "return x / 12;", "}"):
            page.keyboard.type(line)
            page.keyboard.press("Enter")
        self.runs()
        self.assertEqual(self.dsp().count("}"), 1)

    def test_numbers_that_come_later(self):
        """The program says which numbers can be dragged when it runs. That may be after the page is there."""
        self.assertEqual(self.page.locator("#rule .move", has_text="tight").count(), 1)
        self.page.evaluate("import('./js/page.js').then((m) => { m.S.knobs = {}; return import('./js/rule.js'); }).then((m) => m.redraw())")
        self.page.wait_for_timeout(200)
        self.assertEqual(self.page.locator("#rule .move", has_text="tight").count(), 0)
        control = test_play.Page(self.server.port)
        control.send("runner", name="linux")
        control.hear("state")
        control.ws.close()
        self.page.locator("#rule .move", has_text="tight").wait_for(timeout=5000)
        control = test_play.Page(self.server.port)
        control.send("runner", name="dsp")
        control.hear("state")
        control.ws.close()
        self.world("Flame")  # here one of them is not in the lines, but below them
        rain = self.page.locator("#extras .knobs", has_text="rain")
        self.assertEqual(rain.count(), 1)
        self.page.evaluate("import('./js/page.js').then((m) => { m.S.knobs = {}; return import('./js/extras.js'); }).then((m) => m.extras())")
        self.assertEqual(rain.count(), 0)
        control = test_play.Page(self.server.port)
        control.send("runner", name="linux")
        control.hear("state")
        control.ws.close()
        rain.wait_for(timeout=5000)

    def test_whole_file_and_undo(self):
        self.page.locator("#whole").click()
        self.page.locator(".cm-content").wait_for()
        self.page.locator(".cm-content").click()
        self.page.keyboard.press("Control+Home")  # the editor has only the lines in the page that it shows
        self.page.locator(".cm-line", has_text="#include <unoq_play.h>").wait_for()
        self.shot("whole")
        self.page.locator("#whole").click()
        self.page.locator("#rule .ln").first.wait_for()
        before = self.rule()
        self.page.locator("#rule .swap", has_text="pull").first.click()
        self.page.locator("#slip button", has_text="pulls back harder").click()
        self.runs()
        self.assertNotEqual(self.rule(), before)
        self.page.keyboard.press("Escape")
        self.page.locator("#undo").click()
        self.runs()
        self.assertEqual(self.rule(), before)

    def test_keep(self):
        self.page.locator("#rule .swap", has_text="pull").first.click()
        self.page.locator("#slip button", has_text="Each row is a string").click()
        self.runs()
        self.page.keyboard.press("Escape")
        self.page.locator("#keep").click()
        self.page.locator("#worlds input").fill("eight strings")
        self.page.keyboard.press("Enter")
        self.page.get_by_role("button", name="Eight strings", exact=True).wait_for(timeout=8000)
        self.assertIn("dsp/eight-strings.c", self.says())
        self.world("Flame")
        self.world("Eight strings")
        self.assertIn("left + right - 2 * me", self.rule())
        self.page.locator("#rule .swap", has_text="pull").first.click()
        self.page.locator("#slip button", has_text="pulls back harder").click()
        self.runs()
        self.page.keyboard.press("Escape")
        self.page.locator("#keep").click()  # it is yours: the same name again
        self.assertEqual(self.page.locator("#worlds input").get_attribute("placeholder"), "eight strings")
        self.page.keyboard.press("Enter")
        self.page.locator("#worlds form").wait_for(state="detached")
        self.runs()

    def test_free_names(self):
        for name in ("My drum", "My drum 2"):
            self.world("Drum")
            self.page.locator("#rule .swap", has_text="pull").first.click()
            self.page.locator("#slip button", has_text="Each row is a string").click()
            self.runs()
            self.page.keyboard.press("Escape")
            self.page.locator("#keep").click()
            self.page.keyboard.press("Enter")
            self.page.get_by_role("button", name=name, exact=True).wait_for(timeout=8000)

    @unittest.skipUnless(BROWSER == "chromium", "needs a name for the board")
    def test_not_this_way(self):
        """A name that could belong to another site: the page says which address works."""
        context = self.browser.new_context()
        self.addCleanup(context.close)
        page = context.new_page()
        page.goto(f"http://board.example.com:{self.server.port}/")
        page.wait_for_function("document.getElementById('say').textContent === 'The board cannot show this page.'", timeout=5000)
        self.assertEqual(page.locator("#note").inner_text(), "Open this page with the address of the board, or with its name and .local.")

    def test_two_pages(self):
        other = self.open()
        self.page.locator("#rule .swap", has_text="pull").first.click()
        self.page.locator("#slip button", has_text="Each row is a string").click()
        self.runs()
        other.wait_for_function("document.getElementById('rule').innerText.includes('left + right - 2 * me')")
        self.drag(self.page.locator("#rule .move", has_text="ring").first, -60)
        value = "document.querySelector('#rule [data-knob=ring]').getAttribute('aria-valuenow')"
        other.wait_for_function(f"(v) => {value} === v", arg=self.page.evaluate(value))
        other.context.close()
        self.lives()

    def test_connection_lost(self):
        self.press(0.4, 0.4)
        self.page.evaluate("window.dead = 1; sock.close()")
        self.page.wait_for_function("document.body.innerText.includes('The connection to the board is lost')", timeout=5000)
        self.assertFalse(self.page.locator("#does").is_visible() or self.page.locator("#meters").is_visible())  # old numbers
        self.shot("lost")
        self.page.evaluate("window.dead = 0")
        self.lives()
        self.page.locator("#does", has_text="The DSP is running your drum").wait_for()
        self.page.wait_for_function("!document.body.innerText.includes('The connection to the board is lost')", timeout=5000)

    def test_nothing_happens_without_the_board(self):
        for name, button, says in (("Flame", "#busy", "far too much work"), ("Learn", "[data-act=a]", "example of A")):
            self.world(name)
            self.press(0.5, 0.5, 300)
            self.page.evaluate("window.dead = 1; sock.close()")
            self.hears("The connection to the board is lost")
            self.page.locator(button).click()
            self.assertNotIn(says, self.says())
            self.page.evaluate("window.dead = 0")
            self.page.wait_for_function("!document.body.innerText.includes('The connection to the board is lost')", timeout=8000)
            self.lives()

    def test_another_page_changes_the_program(self):
        """What I wrote is there when I come back, sent or not."""
        self.type(" // mine")
        control = test_play.Page(self.server.port)
        control.send("world", name="flame")
        self.page.wait_for_function("document.querySelector('#worlds [aria-current]')?.textContent === 'Flame'")
        self.page.wait_for_timeout(1000)
        self.assertNotIn("mine", self.dsp())
        self.world("Drum")
        self.runs()
        self.assertIn("// mine", self.dsp())
        self.assertTrue(self.page.locator("#undo").is_visible())

    def test_a_page_that_only_watched(self):
        """It sends nothing of what another page wrote."""
        other = self.open()
        self.type(" // theirs")
        self.runs()
        other.wait_for_function("document.getElementById('rule').innerText.includes('theirs')")
        self.world("Flame")
        other.wait_for_function("document.querySelector('#worlds [aria-current]')?.textContent === 'Flame'")
        other.get_by_role("button", name="Drum", exact=True).click()
        other.wait_for_function("document.querySelector('#worlds [aria-current]')?.textContent === 'Drum'")
        other.wait_for_timeout(1000)
        self.assertEqual([m for m in other.evaluate("net.sent") if '"run"' in m], [])

    @unittest.skipIf(AT, "needs the files of the app")
    def test_save_a_copy(self):
        """Twice, and somebody who types on. The drum it came from stays as it was."""
        self.type(" // mine")
        self.runs()
        self.page.locator("#keep").click()
        form = self.page.locator("#worlds form")
        form.locator("input").fill("copied")
        self.page.evaluate("{ const f = document.querySelector('#worlds form'); f.requestSubmit(); f.requestSubmit(); }")
        self.hears("Your program is saved.")
        self.assertNotIn("Another page", self.says())
        self.assertIn("mine", Path(self.server.dir.name, "dsp/copied.c").read_text())
        self.world("Drum")
        self.runs()
        self.assertNotIn("mine", self.dsp())
        self.assertNotIn("mine", self.rule())

    @unittest.skipIf(AT, "needs the files of the app")
    def test_type_on_after_a_save(self):
        self.type(" // one")
        self.runs()
        self.page.evaluate("window.waiting = []")  # the answers take their time
        self.page.locator("#keep").click()
        self.page.locator("#worlds form input").fill("typed on")
        self.page.keyboard.press("Enter")
        self.page.wait_for_timeout(300)
        self.page.locator(".cm-content").click()
        self.page.keyboard.press("Control+End")
        self.page.keyboard.insert_text(" // two")
        self.page.evaluate("release()")
        self.page.wait_for_function("document.querySelector('#worlds [aria-current]')?.textContent === 'Typed on'")
        self.runs()
        self.assertIn("// two", self.rule())
        self.assertIn("// two", self.dsp())

    @unittest.skipIf(AT, "needs the files of the app")
    def test_a_program_that_is_gone(self):
        control = test_play.Page(self.server.port)
        control.send("keep", name="gone", source="// gone")
        control.send("world", name="drum")
        self.page.locator("#worlds button", has_text="Gone").wait_for()
        self.page.wait_for_timeout(1000)
        Path(self.server.dir.name, "dsp/gone.c").unlink()
        self.page.locator("#worlds button", has_text="Gone").click()
        self.hears("The board could not load this program.")
        self.page.locator("#rule .swap", has_text="pull").first.click()
        self.page.locator("#slip button", has_text="Each row is a string").click()
        self.runs()
        self.assertIn("left + right - 2 * me", self.dsp())

    def test_a_program_that_is_too_long(self):
        opened = self.page.evaluate("net.sent.length")
        self.type(" // " + "x" * 70_000)
        self.hears("longer than 64 KB")
        self.assertFalse(any('"run"' in m for m in self.page.evaluate("(n) => net.sent.slice(n)", opened)))
        self.lives()

    def test_two_fingers(self):
        """The second one takes over, and the end of the first changes nothing."""
        self.page.evaluate("""() => {
          const skin = document.getElementById('skin'), b = skin.getBoundingClientRect(); skin.setPointerCapture = () => {};
          window.poke = (type, pointerId, x) => skin.dispatchEvent(new PointerEvent(type, {pointerId, pointerType: 'touch', bubbles: true, clientX: b.left + b.width * x, clientY: b.top + b.height / 2}));
          net.sent.length = 0; poke('pointerdown', 11, .2); poke('pointerdown', 12, .8); poke('pointerup', 11, .2); }""")
        touches = "net.sent.map(JSON.parse).filter((m) => m.do === 'touch').map((m) => [m.x > 6, m.down])"
        self.assertEqual(self.page.evaluate(touches), [[False, True], [False, False], [True, True]])
        self.page.evaluate("poke('pointerup', 12, .8)")
        self.assertEqual(self.page.evaluate(touches)[3:], [[True, False]])

    def test_two_piano_keys(self):
        self.world("Song")
        self.page.locator(".piano").first.wait_for()
        self.page.evaluate("net.sent.length = 0")
        for go, key in (("down", "a"), ("down", "d"), ("up", "a")):
            getattr(self.page.keyboard, go)(key)
        keys = "net.sent.map(JSON.parse).filter((m) => m.do === 'key').map((m) => [m.key, m.down])"
        self.assertEqual(self.page.evaluate(keys)[-1], [64, True])
        self.page.keyboard.up("d")
        self.assertEqual(self.page.evaluate(keys)[-1], [64, False])

    def test_an_older_browser(self):
        """One that keeps nothing for this page, and knows less."""
        context = self.browser.new_context(viewport={"width": 1440, "height": 900})
        self.addCleanup(context.close)
        self.page = page = context.new_page()
        page.on("pageerror", lambda e: self.troubles.append(str(e)))
        page.add_init_script(WATCH)
        page.add_init_script("""Object.defineProperty(window, 'localStorage', {get() { throw new DOMException('no', 'SecurityError'); }});
          delete Set.prototype.isSubsetOf; delete Document.prototype.startViewTransition;""")
        page.goto(f"http://127.0.0.1:{self.server.port}/")
        page.wait_for_function("net.frames > 3 && document.querySelector('#rule .ln')")
        page.locator("#theme").click()
        page.locator("#mute").click()
        page.locator("#whole").click()
        page.locator(".cm-content").wait_for()

    def test_small_points(self):
        """Many computers draw no point as large as the light of a lamp. There each lamp is drawn by itself."""
        page = self.page.context.new_page()
        page.add_init_script(WATCH)
        page.add_init_script("{ const gl = WebGLRenderingContext.prototype, old = gl.getParameter; gl.getParameter = function (n) { return n === this.ALIASED_POINT_SIZE_RANGE ? [1, 255] : old.call(this, n); }; }")
        page.goto(self.page.url)
        page.wait_for_function("net.frames > 3 && document.querySelector('#rule .ln')")
        self.page = page
        self.press(0.5, 0.5)
        page.wait_for_function(f"({BLUE})('print') > 1000", timeout=3000)
        self.assertTrue(page.evaluate("!!document.getElementById('print').getContext('2d')"))

    def test_the_last_picture_before_a_pause(self):
        """The browser of the board leaves out most pictures, but not the one that stays."""
        control = test_play.Page(self.server.port)
        self.addCleanup(control.ws.close)
        control.send("run", source="#include <unoq_play.h>\nfloat light(float x, float y, float t) { return x == (int)(t * 50) % 13; }\n//[\n//]\n")
        control.hear("ran")
        self.page.wait_for_function("net.led?.filter(Boolean).length === 8")
        for _ in range(6):
            control.send("hold", on=True)
            self.page.wait_for_timeout(500)
            lit = self.page.evaluate("""() => {
              const from = document.getElementById('print'), c = Object.assign(document.createElement('canvas'), {width: from.width, height: from.height}), g = c.getContext('2d'); g.drawImage(from, 0, 0);
              const a = from.getBoundingClientRect(), b = document.getElementById('skin').getBoundingClientRect(), k = from.width / a.width;
              return Array.from({length: 13}, (_, x) => { const d = g.getImageData((b.left - a.left + (x + .5) * b.width / 13) * k, (b.top - a.top + 3.5 * b.height / 8) * k, 1, 1).data; return d[2] > 150 ? x : -1; }).filter((x) => x >= 0); }""")
            self.assertEqual(lit, self.page.evaluate("[...new Set(net.led.flatMap((v, i) => v ? [i % 13] : []))]"))
            control.send("hold", on=False)
            self.page.wait_for_timeout(130)

    def test_paused(self):
        self.page.locator("#seal").focus()
        self.page.keyboard.press("Enter")
        self.page.locator("#does", has_text="The DSP program is paused").wait_for()
        self.page.keyboard.press("Enter")
        self.page.locator("#does", has_text="The DSP is running your drum").wait_for()

    def test_no_byte_no_blue(self):
        """Blue is what the DSP sent. Without a frame there is none, and while the DSP is held nothing moves."""
        self.press(0.4, 0.4)
        self.page.locator("#seal").focus()
        self.page.keyboard.press("Enter")
        self.page.wait_for_timeout(500)
        look = "document.getElementById('print').toDataURL() + document.getElementById('trace').toDataURL()"
        before = self.page.evaluate(look)
        self.page.wait_for_timeout(900)
        self.assertEqual(self.page.evaluate(look), before)
        self.page.keyboard.press("Enter")
        self.lives()
        dead = self.browser.new_page()
        self.addCleanup(dead.close)
        dead.add_init_script("{ const W = WebSocket; window.WebSocket = class extends W { set onmessage(f) { super.onmessage = (e) => typeof e.data === 'string' && f(e); } }; }")
        dead.goto(f"http://127.0.0.1:{self.server.port}/")
        dead.locator("#rule .ln").first.wait_for()
        dead.wait_for_timeout(800)
        self.assertEqual((dead.evaluate(BLUE, "print"), dead.evaluate(BLUE, "trace")), (0, 0))

    def test_flame_and_busy_linux(self):
        self.world("Flame")
        self.press(0.5, 0.9, 500)
        self.page.locator("#busy").click()
        self.assertIn("All four CPU cores are overloaded.", self.says())
        self.page.wait_for_timeout(5000)
        self.shot("flame-busy")
        dsp, linux = (float(re.search(r"up to ([\d.]+) ms", t)[1]) for t in self.page.locator(".ruler .lane span").all_inner_texts())
        if AT:
            self.assertLess(dsp, 0.3)
            self.assertGreater(linux, dsp)
        self.page.locator("#busy").click()
        self.assertIn("Stress Linux", self.page.locator("#busy").inner_text())

    def test_a_beat_that_leans(self):
        """Strokes that came at the right time stand straight, and one that was off leans by as much."""
        self.page.evaluate("""() => {
          const [unsigned, signed] = [DataView.prototype.getUint32, DataView.prototype.getInt32];
          DataView.prototype.getUint32 = function (at, little) { return at === 12 ? 10000 : unsigned.call(this, at, little); };
          DataView.prototype.getInt32 = function (at, little) { return at === 36 ? 100 : signed.call(this, at, little); };
        }""")
        self.world("Flame")
        self.page.wait_for_timeout(2500)
        self.assertEqual(self.page.locator(".ruler .lane span").all_inner_texts(), ["wrong by up to 0.1 ms", "wrong by up to 10 ms"])
        foot_and_head = """(lane) => {
          const c = document.getElementById('beats'), g = c.getContext('2d'), half = c.height / 2;
          return [half - 15, 31].map((y) => {
            const d = g.getImageData(0, lane * half + y, c.width, 1).data, at = [];
            for (let x = 1; x < c.width; x++) if (d[x * 4 + 2] > 180 && d[x * 4 - 2] <= 180) at.push(x);
            return at;
          });
        }"""
        for lane, leans in ((0, 0), (1, 0.45)):  # of the way to the next stroke
            foot, head = self.page.evaluate(foot_and_head, lane)
            self.assertAlmostEqual((head[3] - foot[3]) / (foot[4] - foot[3]), leans, delta=0.08)

    def test_time_opens_the_wave(self):
        """The window is half a second. At a tenth of the speed a tenth of the waves is in it."""
        self.program(WIDE.replace("wide = 3.0", "wide = 1.0"))  # 100 Hz
        waves = """() => {
          const c = document.getElementById('trace'), d = c.getContext('2d').getImageData(0, c.height >> 1, c.width, 1).data;
          let n = 0;
          for (let i = 4; i < d.length; i += 4) if (d[i + 3] > 100 && d[i - 1] <= 100) n++;
          return n / 2;
        }"""
        self.page.wait_for_timeout(900)
        self.assertAlmostEqual(self.page.evaluate(waves), 50, delta=4)
        self.page.locator("#time").focus()
        for _ in range(4):
            self.page.keyboard.press("PageUp")
        self.assertIn("10 times slower", self.page.locator("#pace").inner_text())
        self.page.wait_for_timeout(1200)
        self.assertAlmostEqual(self.page.evaluate(waves), 5, delta=1)

    def test_where_light_meets_sound(self):
        """The notch has its name, and nobody reads it as the end of the line."""
        page, words = self.page, self.page.locator("#far")
        middle = """() => {
          const line = document.getElementById('line').getBoundingClientRect(), b = document.getElementById('far').getBoundingClientRect(), notch = getComputedStyle(document.getElementById('line'), '::before');
          return [(b.left + b.width / 2 - line.left) / line.width, (parseFloat(notch.left)) / line.width, (b.right - line.left) / line.width];
        }"""
        self.assertEqual(words.inner_text(), "Same speed as the LEDs")
        label, notch, _ = page.evaluate(middle)
        self.assertAlmostEqual(notch, 0.8, delta=0.01)
        self.assertAlmostEqual(label, notch, delta=0.01)
        page.locator("#time").focus()
        for _ in range(8):
            page.keyboard.press("PageUp")
        self.assertEqual(page.locator("#pace").inner_text(), "96 times slower")
        self.assertFalse(words.is_visible())  # the words of the lever stand there now
        page.locator("#fast").click()
        self.assertEqual(page.locator("#pace").inner_text(), "normal speed")
        words.click()
        self.assertEqual(page.locator("#pace").inner_text(), "96 times slower")
        page.locator("#time").focus()
        page.keyboard.press("Home")
        self.world("Flame")
        self.assertEqual(words.inner_text(), "300 times slower")
        self.assertAlmostEqual(page.evaluate(middle)[2], 1, delta=0.01)

    def test_one_moment(self):
        """A program that needs longer than a blink says so, and not over the lamps too."""
        self.page.evaluate("window.waiting = []")
        self.page.get_by_role("button", name="Flame", exact=True).click()
        self.page.wait_for_timeout(100)
        self.assertNotIn("is loading", self.says())
        self.hears("Loading the next program.", 2000)
        self.page.evaluate("release()")
        self.hears("Press and hold an LED on this screen.")

    def test_song(self):
        self.world("Song")
        self.assertEqual(self.page.evaluate("net.led[7 + 13 * 6]"), 0)  # no tone before somebody asks for it
        self.page.locator("#extras").get_by_role("button", name="Add a whistle").click()
        self.page.wait_for_function("net.led[7 + 13 * 7] > 0", timeout=3000)
        self.page.mouse.move(*self.at(7.5 / 13, 0.5))  # the column that whistles
        self.page.mouse.down()
        self.hears("The whistle is gone.", 2000)
        self.page.wait_for_function("net.led[7 + 13 * 6] === 0 && net.led[3 + 13 * 7] > 0", timeout=3000)
        self.page.mouse.up()
        self.page.locator("#extras").get_by_role("button", name="Stop the whistle").click()
        self.assertTrue(self.page.locator("#extras").get_by_role("button", name="Add a whistle").is_visible())
        self.page.locator("#rule .beat").nth(1).click()
        self.runs()
        self.shot("song")
        self.page.locator("#rule .swap", has_text="melody").first.click()
        self.assertIn("Ode to Joy", self.page.locator("#slip").inner_text())
        self.page.locator("#slip button", has_text="Jingle Bells").click()
        self.runs()
        self.assertRegex(self.dsp(), r'melody = tune\("A4-A4-A4---(.|\n)*chord\("F2-x-x-x-')  # and its chords
        self.page.keyboard.press("Escape")
        self.page.locator("#undo").click()
        self.runs()
        self.assertRegex(self.dsp(), r'melody = tune\("A4(.|\n)*chord\("F2---x---\|C3')
        rate, seconds = 8000, 2
        wav = b"".join((b"RIFF", (36 + rate * seconds * 2).to_bytes(4, "little"), b"WAVEfmt ", (16).to_bytes(4, "little"), (1).to_bytes(2, "little"), (1).to_bytes(2, "little"),
                        rate.to_bytes(4, "little"), (rate * 2).to_bytes(4, "little"), (2).to_bytes(2, "little"), (16).to_bytes(2, "little"), b"data", (rate * seconds * 2).to_bytes(4, "little"),
                        b"".join((9000 if i // 9 % 2 else -9000).to_bytes(2, "little", signed=True) for i in range(rate * seconds))))
        self.page.locator("input[type=file]").set_input_files({"name": "beep.wav", "mimeType": "audio/wav", "buffer": wav})
        self.page.get_by_role("button", name="Stop beep").wait_for()
        self.page.evaluate("document.activeElement.blur()")
        self.page.mouse.move(5, 5)
        self.assertIn("Your own music plays in place", self.page.locator("#rulesays").inner_text())
        self.page.wait_for_function("net.loud > 0.02")
        self.page.get_by_role("button", name="Stop beep").click()
        if BROWSER == "chromium":
            self.page.get_by_role("button", name="Record your voice").click()
            self.page.wait_for_timeout(1500)
            self.page.locator("#extras").get_by_role("button", name="Stop recording").click()
            self.page.get_by_role("button", name="Stop your recording").click()
        self.page.locator("input[type=file]").set_input_files({"name": "x.mp3", "mimeType": "audio/mpeg", "buffer": b"no music"})
        self.hears("Your browser cannot decode this file.")
        self.lives()

    SHAPES = {"A": [(6, y / 2) for y in range(15)], "B": [(2 + x / 2, 3) for x in range(17)], "C": [(3 + y, y) for y in range(8)] + [(10 - y, y) for y in range(8)]}

    def draw(self, letter, x=0, y=0):
        mouse, points = self.page.mouse, [self.at((px + x + 0.5) / 13, (py + y + 0.5) / 8) for px, py in self.SHAPES[letter]]
        mouse.move(*points[0])
        mouse.down()
        for point in points:
            mouse.move(*point)
            self.page.wait_for_timeout(25)
        mouse.up()

    def forgets(self):
        """Asks before it does that, if there is something to forget."""
        self.page.locator("#extras").get_by_role("button", name="Forget all examples").click()
        if self.page.locator("#slip").is_visible():
            self.page.locator("#slip").get_by_role("button", name="Forget them").click()
        self.page.wait_for_timeout(300)

    def teaches(self, *letters):
        self.world("Learn")
        self.forgets()
        for letter in letters:
            self.draw(letter)
            self.page.wait_for_timeout(200)
            self.page.locator(".lessons").get_by_role("button", name=f"This is {letter}").click()
            self.page.locator(f".lessons div:has-text('This is {letter}')", has_text="1 example").wait_for(timeout=3000)
            self.page.wait_for_timeout(400)

    def test_learn(self):
        """It learns three drawings, knows them again at another place, and learns them anew with another rule."""
        page = self.page
        self.world("Learn")
        self.forgets()
        page.locator(".lessons").get_by_role("button", name="This is A").click()
        self.hears("Start with an example.")
        self.teaches("A", "B", "C")
        for letter, x, y in (("B", 0, 2), ("A", 3, 0), ("C", -2, 0)):
            self.draw(letter, x, y)
            self.hears("The DSP is watching you draw.")
            self.hears(f"The DSP thinks this is {letter}.")
            page.wait_for_timeout(800)  # until it shows the letter, a stroke more belongs to the same drawing
        self.shot("learn")
        vote = lambda letter: float(page.get_by_role("meter", name=f"How well it matches {letter}").get_attribute("aria-valuenow"))
        self.assertGreater(vote("C"), 0.5)
        self.assertLess(vote("A"), 0.5)
        page.locator("#rule .swap", has_text="wrong").first.click()
        page.locator("#slip button", has_text="Only check if").click()
        self.runs()
        page.keyboard.press("Escape")
        self.assertIn("wrong = truth - (vote > 0.5);", self.dsp())
        page.wait_for_function("[...document.querySelectorAll('.lessons span')].every((e) => e.textContent === '1 example')", timeout=2000)  # it was not forgotten
        self.draw("A", 2)
        self.hears("The DSP thinks this is A.")

    def test_learn_strokes(self):
        """A drawing can have many strokes, with time between them. Then it goes dim, and the next stroke starts a new one."""
        page, lit = self.page, lambda: page.evaluate("net.led.filter((v) => v > 4).length")
        self.teaches("A")
        self.hears("Added as an example of A.")
        self.assertIn("Draw a cross.", self.says())
        self.draw("B")
        page.wait_for_timeout(2500)  # it knows one thing: there is nothing to guess yet
        self.assertIn("Is this a new shape?", self.says())
        one = lit()
        self.draw("A")
        page.wait_for_timeout(200)
        self.assertGreater(lit(), one + 8)
        page.get_by_role("button", name="Clear drawing").click()
        page.wait_for_function("!net.led.some(Boolean)")
        self.hears("The drawing is cleared.")
        self.draw("B")
        page.locator(".lessons").get_by_role("button", name="This is B").click()
        self.hears("Added as an example of B.")
        self.assertIn("Draw one of the two again, somewhere else.", self.says())
        page.wait_for_function("Math.max(...net.led) < 5 && net.led.some(Boolean)", timeout=4000)
        self.draw("A")
        self.hears("The DSP thinks this is A.")
        page.wait_for_timeout(3000)
        self.assertIn("The DSP thinks this is A.", self.says())  # there is time to read it
        self.assertEqual(page.evaluate("Math.max(...net.led)"), 3)
        self.draw("B")
        self.hears("The DSP thinks this is B.")
        self.hears("Teach it a spoken word.", timeout=10000)

    def test_learn_with_my_own_vote(self):
        """The answer comes from the lines on the page, so it follows what somebody writes there."""
        page = self.page
        self.teaches("A", "B")
        page.locator("#rule .ln").first.click()
        page.locator(".cm-content").wait_for()
        page.locator(".cm-content").press("Control+Home")
        page.locator(".cm-content").press("End")
        page.keyboard.insert_text(" vote = vote * 2;")
        self.runs()
        page.get_by_role("button", name="Done", exact=True).click()
        for letter in "AB":
            self.draw(letter)
            self.hears(f"The DSP thinks this is {letter}.")
            page.wait_for_timeout(800)
        page.locator("#rule .ln").first.click()
        page.locator(".cm-content").wait_for()
        page.locator(".cm-content").press("Control+Home")
        page.locator(".cm-content").press("End")
        page.keyboard.insert_text(" vote = 0;")
        self.runs()
        page.get_by_role("button", name="Done", exact=True).click()
        self.draw("A")
        page.wait_for_timeout(2500)
        self.assertNotIn("thinks this is", self.says())

    def test_learn_and_leave(self):
        """A button is up again, although the page that pressed it has gone."""
        self.teaches("A")
        self.forgets()
        self.page.reload()
        self.page.wait_for_function("net.frames > 3 && document.querySelector('#rule .ln')")
        self.page.wait_for_timeout(300)
        self.assertEqual(self.page.locator("#again").is_visible(), False)
        self.draw("A")
        self.page.wait_for_function("net.led.some(Boolean)")

    @unittest.skipUnless(BROWSER == "chromium", "needs a microphone that speaks")
    def test_learn_listens(self):
        """Two words, each shown once: then it knows them, and says so each time."""
        page = self.page
        self.teaches()
        page.get_by_role("button", name="Start listening", exact=True).click()
        self.hears("Say one word.")
        page.wait_for_timeout(4200)  # each word once: the browser finds out how loud they are
        rises = """() => { const middle = (x) => { let sum = 0, all = 0; for (let y = 0; y < 8; y++) { sum += y * net.led[y * 13 + x]; all += net.led[y * 13 + x]; } return sum / all; };
          return middle(1) > middle(7) + 1 && net.led.filter(Boolean).length > 10; }"""
        falls = rises.replace("middle(1) > middle(7)", "middle(7) > middle(1)")
        for letter, word in (("A", rises), ("B", falls)):
            page.wait_for_function(word, timeout=9000)
            page.wait_for_timeout(300)
            page.locator(".lessons").get_by_role("button", name=f"This is {letter}").click()
        self.shot("word")
        page.wait_for_timeout(1000)
        for letter, word in (("A", rises), ("B", falls), ("A", rises)):
            page.wait_for_function(word, timeout=9000)
            self.hears(f"The DSP thinks this is {letter}.")
        self.hears("Say one word.")
        page.locator("#extras").get_by_role("button", name="Stop listening").click()
        page.get_by_role("button", name="Start listening", exact=True).wait_for()

    def test_each_program_has_its_own_undo(self):
        page, undo = self.page, self.page.locator("#undo")
        page.locator("#rule .swap", has_text="pull").first.click()
        page.locator("#slip button", has_text="Each row is a string").click()
        self.runs()
        page.keyboard.press("Escape")
        self.world("Flame")
        self.assertFalse(undo.is_visible())
        self.world("Drum")
        self.runs()
        self.assertIn("left + right - 2 * me", self.rule())
        undo.click()
        self.runs()
        self.assertIn("left + right + up + down - 4 * me", self.rule())

    def test_each_program_has_its_own_cuts(self):
        page, off = self.page, lambda: page.evaluate("[...net.sent].reverse().find((m) => m.includes('shape'))?.match(/[01]{104}/)[0].replaceAll('1', '').length ?? 0")
        page.get_by_role("button", name="Cut", exact=True).click()
        page.mouse.move(*self.at(0.2, 0.2))
        page.mouse.down()
        page.mouse.move(*self.at(0.2, 0.8), steps=20)
        page.mouse.up()
        page.wait_for_timeout(300)
        cut = off()
        self.assertGreater(cut, 3)
        self.world("Flame")
        page.evaluate("net.sent = []")
        self.world("Drum")
        self.assertEqual(off(), cut)
        self.press(0.6, 0.5)
        page.wait_for_function("net.light > 4")
        self.assertEqual(page.evaluate("net.led[3 * 13 + 2]"), 0)

    def test_a_drum_that_is_dead(self):
        """A rule can take the skin away. The page says so, and has the way back."""
        page = self.page
        self.type(" me = 0;")
        self.runs()
        page.get_by_role("button", name="Done", exact=True).click()
        self.press(0.5, 0.5)
        self.hears("The drum has stopped responding.")
        page.locator("#news").get_by_role("button", name="Undo").click()
        self.runs()
        self.press(0.5, 0.5)
        page.wait_for_function("net.light > 4")

    def test_a_line_with_a_knob(self):
        """The mark stays under the pointer, and goes to where somebody taps."""
        page = self.page
        self.world("Flame")
        way = page.locator(".way").first
        knob = way.locator("xpath=ancestor-or-self::*[@role='slider']")
        box = way.bounding_box()
        at = lambda: float(knob.evaluate("(e) => e.style.getPropertyValue('--at')"))
        for part in (0.8, 0.2):
            page.mouse.click(box["x"] + box["width"] * part, box["y"] + 1)
            page.wait_for_timeout(200)
            self.assertAlmostEqual(at(), part, delta=0.04)
        page.mouse.move(box["x"] + box["width"] * 0.2, box["y"] + 1)
        page.mouse.down()
        page.mouse.move(box["x"] + box["width"] * 0.6, box["y"] + 1, steps=12)
        page.mouse.up()
        page.wait_for_timeout(200)
        self.assertAlmostEqual(at(), 0.6, delta=0.05)

    def test_a_word_leads_to_its_knob(self):
        """`rain` of the headline has its place further down."""
        self.world("Flame")
        self.press(0.5, 0.8)
        self.hears("Drag rain to the right.")
        self.page.locator("#say .move").click()
        self.assertEqual(self.page.evaluate("document.activeElement.dataset.knob"), "rain")

    def test_no_name_after_all(self):
        self.type(" me = me * 0.999;")
        self.runs()
        self.page.locator("#keep").click()
        self.hears("Name your program.")
        self.assertRegex(self.page.evaluate("getSelection().toString() || document.activeElement.value"), "^my drum")
        self.page.keyboard.press("Escape")
        self.assertNotIn("Name your program.", self.says())

    def test_seeds(self):
        self.world("Seeds")
        self.press(0.15, 0.15)
        self.assertTrue(self.page.get_by_role("button", name="Make variations").is_visible())
        self.press(0.85, 0.75)
        self.assertEqual(self.page.evaluate("""() => {  // the lowest lamps of the first picture, and its line under them
          const b = document.getElementById('skin').getBoundingClientRect(), p = (b.width - 60) / 39, at = (row) => document.elementFromPoint(b.left + 2 * p, b.top + row * p);
          return [at(7.5).id, !!at(8 + 20 / p).closest('.cap')];
        }"""), ["skin", True])
        self.assertLess(self.page.evaluate("[...document.querySelectorAll('button, [tabindex]')].filter((e) => e.tabIndex >= 0 && e.offsetWidth).length"), 40)
        before = self.page.evaluate("document.body.innerText")
        self.assertIn("Click Mix these two.", self.says())
        self.page.get_by_role("button", name="Mix these two").last.click()
        self.runs()
        self.assertNotEqual(self.page.evaluate("document.body.innerText"), before)
        self.shot("seeds")

    def test_keyboard(self):
        """Without a mouse: hit the drum, move a knob, slow down, hold."""
        page = self.page
        page.locator("#skin").focus()
        for key in ("ArrowLeft", "ArrowUp", "Enter"):
            page.keyboard.press(key)
        page.wait_for_function("net.light === 7", timeout=2000)
        seen = set()
        for _ in range(40):
            page.keyboard.press("Tab")
            if page.evaluate("document.activeElement === document.body"):
                break
            what = page.evaluate("(e => e.id || e.dataset?.knob || e.textContent)(document.activeElement)")
            seen.add(what)
            self.assertTrue(page.evaluate("""() => { const e = document.activeElement;
              return [e, ...e.querySelectorAll('*'), ...document.querySelectorAll('#ties .mark')].some((e) => {
                const s = getComputedStyle(e);
                return s.outlineStyle !== 'none' || s.boxShadow !== 'none' || e.classList.contains('mark'); }); }"""), f"no focus ring: {what}")
        self.assertLessEqual({"time", "seal", "tight", "ring", "whole"}, seen)
        page.locator("#time").focus()
        page.keyboard.press("PageUp")
        self.assertIn("slower", page.locator("#time").get_attribute("aria-valuetext"))
        page.locator("#rule [data-knob=tight]").focus()
        was = page.locator("#rule [data-knob=tight]").get_attribute("aria-valuenow")
        page.keyboard.press("ArrowRight")
        self.assertNotEqual(page.locator("#rule [data-knob=tight]").get_attribute("aria-valuenow"), was)

    def test_song_by_keyboard(self):
        """A pattern is one stop, the piano is one, and each name says what it belongs to."""
        page = self.page
        self.world("Song")
        stops = page.evaluate("[...document.querySelectorAll('button, input, [tabindex]')].filter((e) => e.checkVisibility() && e.tabIndex >= 0).map((e) => e.closest('.beats, .piano')?.className || e.id || e.textContent)")
        self.assertLess(len(stops) - page.locator("#worlds button").count(), 45, stops)
        self.assertEqual((stops.count("beats"), stops.count("piano")), (page.locator(".beats").count(), 1))
        names = page.evaluate("[...document.querySelectorAll('#rule .move:not(.knob), #rule .beat, .piano button')].map((e) => e.ariaLabel)")
        self.assertEqual(len(names), len(set(names)))
        for name in ("melody, tune, step 2: holds the note before", "chords, chord, step 5: a beat", "drums, kick hits, step 1: a beat", "Play C4"):
            self.assertIn(name, names)
        now = "document.activeElement.ariaLabel"
        page.locator("#rule .beats").nth(2).locator(".beat").first.focus()  # x.......
        page.keyboard.press("ArrowRight")
        self.assertEqual(page.evaluate(now), "drums, kick hits, step 2: a rest")
        page.keyboard.press("Space")
        self.assertEqual(page.evaluate(now), "drums, kick hits, step 2: a beat")
        self.runs()
        self.assertIn('"xx......"', self.dsp())
        page.keyboard.press("End")
        self.assertEqual(page.evaluate(now), "drums, kick hits, step 8: a rest")
        page.keyboard.press("Tab")
        self.assertNotIn("step", page.evaluate(now))
        page.keyboard.press("Shift+Tab")
        self.assertEqual(page.evaluate(now), "drums, kick hits, step 8: a rest")  # back to the same one
        page.locator("#rule .beats").first.locator(".beat").first.focus()
        page.keyboard.press("ArrowUp")
        self.assertEqual(page.evaluate(now), "melody, tune, step 1: Bb4")
        page.wait_for_timeout(300)  # the new note has ended
        page.locator(".piano button").first.focus()
        page.keyboard.press("ArrowRight")
        page.evaluate("net.sent = []")
        page.keyboard.press("Enter")
        page.wait_for_timeout(100)
        self.assertEqual([(m["key"], m["down"]) for m in page.evaluate("net.sent.map(JSON.parse)") if m["do"] == "key"], [(61, True), (61, False)])

    def test_contrast(self):
        """WCAG AA for all text, in both themes: 4.5 to 1, large text 3 to 1."""
        check = """() => {
          const light = (c) => c.match(/[\\d.]+/g).slice(0, 3).map((v) => (v /= 255) <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4).reduce((s, v, i) => s + v * [0.2126, 0.7152, 0.0722][i], 0);
          const low = [];
          for (const e of document.querySelectorAll('body *')) {
            if (e.closest('#ties, small, #live') || !e.checkVisibility({opacityProperty: true}) || ![...e.childNodes].some((n) => n.nodeType === 3 && n.textContent.trim())) continue;
            let under = e, s = getComputedStyle(e);
            while (under && /, 0\\)$/.test(getComputedStyle(under).backgroundColor)) under = under.parentElement;
            const [a, b] = [light(s.color), light(getComputedStyle(under || document.documentElement).backgroundColor)].sort((a, b) => b - a), ratio = (a + 0.05) / (b + 0.05);
            const size = parseFloat(s.fontSize), large = size >= 24 || (size >= 18.66 && +s.fontWeight >= 700);
            if (ratio < (large ? 3 : 4.5)) low.push(`${e.textContent.slice(0, 20)} ${ratio.toFixed(2)}`);
          }
          return low;
        }"""
        for theme in ("dark", "light"):
            if self.page.evaluate("document.documentElement.dataset.theme") != theme:
                self.page.locator("#theme").click()
            for name in WORLDS:
                self.world(name)
                with self.subTest(name, theme=theme):
                    self.assertEqual(self.page.evaluate(check), [])
            self.world("Drum")
            self.page.locator("#rule .swap", has_text="pull").first.click()
            self.assertEqual(self.page.evaluate(check), [], f"{theme}, other lines")
            self.page.keyboard.press("Escape")
            self.page.locator("#whole").click()
            self.page.locator(".cm-lineNumbers").wait_for()
            self.page.wait_for_timeout(500)
            self.assertEqual(self.page.evaluate(check), [], f"{theme}, whole file")
            self.page.locator("#whole").click()
            self.page.locator("#rule .ln").first.wait_for()

    def test_paints_what_changed(self):
        """Frames that bring the same picture and no sound cost no painting."""
        self.program(WIDE.replace("sine(wide * 100.0) * 0.4", "0"))
        self.columns(3)
        self.page.wait_for_timeout(500)
        self.page.evaluate("""() => {
          window.painted = {};
          for (const what of ['drawImage', 'stroke', 'fill', 'clearRect']) {
            const old = CanvasRenderingContext2D.prototype[what];
            CanvasRenderingContext2D.prototype[what] = function (...a) { painted[this.canvas.id + ' ' + what] = (painted[this.canvas.id + ' ' + what] || 0) + 1; return old.apply(this, a); };
          }
          const gl = WebGLRenderingContext.prototype, old = gl.drawArrays;
          gl.drawArrays = function (...a) { painted[this.canvas.id + ' drawArrays'] = (painted[this.canvas.id + ' drawArrays'] || 0) + 1; return old.apply(this, a); };
          net.frames = 0;
        }""")
        self.page.wait_for_timeout(1500)
        self.assertGreater(self.page.evaluate("net.frames"), 50)
        self.assertEqual(self.page.evaluate("painted"), {})
        self.drag(self.page.locator("#rule .move").first, 40)
        self.columns(4)
        self.assertGreater(self.page.evaluate("painted['print drawArrays'] || painted['print drawImage']"), 0)


@unittest.skipIf(AT, "stops the server")
class Restart(InTheBrowser):
    """The app or the board starts again, and the server has forgotten what the user wrote."""

    def setUp(self):
        super().setUp()

    def again(self):
        self.server.kill()
        self.page.wait_for_function("document.body.innerText.includes('The connection to the board is lost')", timeout=5000)
        self.server.process = subprocess.Popen(self.server.process.args, stdout=self.server.log, stderr=self.server.log, env={**os.environ, "APP": self.server.dir.name})
        self.page.evaluate("net.frames = 0")
        self.page.wait_for_function("net.frames > 5", timeout=30000)
        self.troubles.clear()  # the browser reports each try to connect

    def test_my_line_is_not_lost(self):
        page = self.page
        page.locator("#rule .swap", has_text="pull").first.click()
        page.locator("#slip button", has_text="Each row is a string").click()
        self.runs()
        page.keyboard.press("Escape")
        mine = self.rule()
        self.again()
        self.assertIn("The App was restarted.", self.says())
        self.assertIn("left + right + up + down - 4 * me", self.rule())  # this is what runs
        self.shot("started-again")
        self.press(0.4, 0.4)
        self.assertIn("The App was restarted.", self.says())  # a tap does not send it away
        page.get_by_role("button", name="Restore my changes").click()
        self.runs()
        self.assertEqual(self.rule(), mine)
        self.assertIn("left + right - 2 * me", self.dsp())
        self.assertNotIn("started again", self.says())

    def test_another_program(self):
        """Not only the lines come back, also the program they belong to. Undo is the same tap."""
        page = self.page
        self.world("Song")
        page.locator("#rule .beats").nth(3).locator(".beat").nth(1).click()  # ..x...x.
        self.runs()
        self.assertIn(".xx...x.", self.rule())
        self.again()
        self.assertEqual(page.locator("#worlds [aria-current]").inner_text(), "Drum")
        self.assertIn("The App was restarted.", self.says())
        page.locator("#undo").click()
        self.runs()
        self.assertEqual(page.locator("#worlds [aria-current]").inner_text(), "Song")
        self.assertIn(".xx...x.", self.rule())
        self.assertIn(".xx...x.", self.dsp())

    def test_nothing_to_bring_back(self):
        before = self.rule()
        self.again()
        self.assertEqual(self.rule(), before)
        self.assertNotIn("started again", self.says())


@unittest.skipIf(AT, "needs a board that has just started")
class Consent(InTheBrowser):
    """The DSP plays the sound of the board. The page asks for it once."""

    def setUp(self):
        self.troubles, self.hosts = [], set()

    def test_may_it(self):
        self.server = test_play.Server(ONBOARD_SOUND="ask")
        self.addCleanup(self.server.close)
        context = self.browser.new_context(viewport={"width": 1440, "height": 900})
        self.addCleanup(context.close)
        self.page = page = context.new_page()
        page.add_init_script(WATCH)
        page.goto(f"http://127.0.0.1:{self.server.port}/")
        self.hears(f"Allow {test_play.NAME} to use the DSP?")
        self.assertIn("If you allow this, that output stops working until you restart the board. Your screen and USB audio keep working.", self.says())
        self.assertFalse(page.locator("#pulse").is_visible())  # there is nothing to play yet
        self.assertFalse(page.locator("#news").is_visible())
        self.shot("may-it")
        page.evaluate("window.dead = 1; sock.close()")
        self.hears("The connection to the board is lost.")
        self.assertFalse(page.locator("#start").is_visible())
        page.evaluate("window.dead = 0")
        page.locator("#start").wait_for(timeout=10000)
        page.wait_for_timeout(500)
        self.assertFalse(page.locator("#why").is_visible())
        other = context.new_page()
        other.add_init_script(WATCH)
        other.goto(f"http://127.0.0.1:{self.server.port}/")
        other.locator("#start").wait_for()
        for dead in page, other:  # what a page shows that hears of the start only from the board
            dead.evaluate("(m) => sock.dispatchEvent(new MessageEvent('message', {data: JSON.stringify(m)}))", {"type": "begins", "step": "dsp"})
            dead.wait_for_timeout(100)
            self.assertFalse(dead.locator("#start").is_visible())
            self.assertTrue(dead.locator("#moves").is_visible())
            self.assertIn("Starting", dead.locator("#say").inner_text())
            dead.evaluate("(m) => sock.dispatchEvent(new MessageEvent('message', {data: JSON.stringify(m)}))", {"type": "begins", "step": None})
        page.locator("#start").click()
        self.hears(f"Starting {test_play.NAME}.", 1000)  # at once, and until the drum is there
        self.assertTrue(page.locator("#moves").is_visible())
        page.wait_for_function("net.frames > 5", timeout=10000)
        self.hears("Click an LED on this screen.")
        self.assertFalse(page.locator("#start").is_visible())
        self.assertFalse(page.locator("#moves").is_visible())
        self.press(0.5, 0.5)
        page.wait_for_function("net.light === 7", timeout=3000)
        other.locator("#start").wait_for(state="hidden")  # one answer is enough for all pages

    def test_the_dsp_does_not_start(self):
        """Then nobody can hit a drum, so the headline must not invite to it."""
        self.server = test_play.Server(ONBOARD_SOUND="ask")
        self.addCleanup(self.server.close)
        context = self.browser.new_context(viewport={"width": 1440, "height": 900})
        self.addCleanup(context.close)
        self.page = page = context.new_page()
        page.add_init_script(WATCH)
        page.goto(f"http://127.0.0.1:{self.server.port}/")
        page.locator("#start").wait_for()
        says = {"type": "mistake", "kind": "refused", "line": None, "text": "The DSP does not start: the DSP did not start. Stop the app and run it again."}
        page.evaluate("(m) => sock.dispatchEvent(new MessageEvent('message', {data: JSON.stringify(m)}))", says)
        self.hears("The DSP does not start.")
        self.assertIn("The DSP did not start. Stop the app and run it again.", self.says())
        self.assertNotIn("You're about to hit a drum", self.says())
        self.assertFalse(page.locator("#news").is_visible())  # not the same a second time
        self.assertFalse(page.locator("#start").is_visible())
        self.assertEqual(page.locator("#sign").inner_text(), "")
        self.assertFalse(page.locator("#pulse").is_visible())
        self.shot("does-not-start")
        page.evaluate("window.dead = 1; sock.close()")
        self.hears("The connection to the board is lost.")


class Phone(First):
    size, theme, touch = (390, 844), "light", BROWSER != "firefox"  # with a finger, a test in Firefox has no mouse
    verb = "Tap" if touch else "Click"

    def tap(self, thing):
        if not self.touch:
            self.skipTest("needs a finger")
        thing.evaluate("(e) => e.scrollIntoView({block: 'center'})")
        b = thing.bounding_box()
        self.page.touchscreen.tap(b["x"] + b["width"] / 2, b["y"] + b["height"] / 2)

    def swipe(self, thing, dx, dy=0):
        """A finger, not a mouse."""
        if BROWSER != "chromium":
            self.skipTest("no other browser lets a test move a finger")
        b = thing.bounding_box()
        x, y = b["x"] + b["width"] / 2, b["y"] + b["height"] / 2
        finger = self.page.context.new_cdp_session(self.page)
        finger.send("Input.dispatchTouchEvent", {"type": "touchStart", "touchPoints": [{"x": x, "y": y}]})
        for i in range(1, 11):
            finger.send("Input.dispatchTouchEvent", {"type": "touchMove", "touchPoints": [{"x": x + dx * i / 10, "y": y + dy * i / 10}]})
            self.page.wait_for_timeout(15)
        finger.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})

    def test_the_lamps_stay(self):
        """Who moves something further down sees what it does. The programs are not covered by that."""
        page = self.page
        self.world("Flame")
        self.assertTrue(page.evaluate("document.elementFromPoint(40, 28).closest('#worlds') !== null"))
        page.locator("#busy").scroll_into_view_if_needed()
        page.wait_for_timeout(200)
        self.assertGreater(page.evaluate("scrollY"), 60)
        box = page.locator("#skin").bounding_box()
        self.assertGreaterEqual(box["y"], 0)
        self.assertTrue(page.evaluate("([x, y]) => document.elementFromPoint(x, y).id === 'skin'", [box["x"] + 30, box["y"] + 30]))
        page.locator("#rule .move").first.focus()  # it does not hide behind them
        self.assertGreater(page.locator("#rule .move").first.bounding_box()["y"], box["y"] + box["height"])

    def test_a_pattern_for_fingers(self):
        """A pattern opens as a row of large steps. A tap changes one, a drag moves a note."""
        page = self.page
        self.world("Song")
        self.tap(page.locator("#rule .beats").nth(3).locator(".beat").nth(1))  # ..x...x.
        steps = page.locator("#slip .beat")
        self.assertEqual(steps.count(), 8)
        for b in (steps.nth(i).bounding_box() for i in range(8)):
            self.assertGreaterEqual(min(b["width"], b["height"]), 44)
            self.assertGreaterEqual(b["y"], 0)
            self.assertLessEqual(b["y"] + b["height"], self.size[1])
        self.assertIn("..x...x.", self.rule())  # nothing changed yet
        self.shot("steps")
        self.tap(steps.nth(1))
        self.runs()
        self.assertIn(".xx...x.", self.rule())
        self.assertEqual(steps.nth(1).inner_text(), "x")
        page.wait_for_function("document.querySelector('#slip .beat.now')")
        self.tap(page.locator("#slip").get_by_text("Close"))
        self.assertFalse(page.locator("#slip").is_visible())

        self.tap(page.locator("#rule .beats").first.locator(".beat").first)
        self.swipe(page.locator("#slip .beat").first, 0, -40)
        self.runs()
        self.assertRegex(self.rule(), r'tune\("(?!A4)[A-G][b#]?\d-A4-Bb4-C5-\|')  # only the first note
        self.assertRegex(self.dsp(), r'tune\("(?!A4)[A-G][b#]?\d-A4-Bb4-C5-\|')

    def test_numbers_for_fingers(self):
        """44 pixels high, and as wide, or up to the next thing that can be moved."""
        self.world("Song")
        small = self.page.evaluate("""() => [...document.querySelectorAll('#rule .move, #rule .swap')].map((e) => {
          e.scrollIntoView({block: 'center'});
          const b = e.getClientRects()[0], x = b.left + b.width / 2, y = b.top + b.height / 2, at = (x, y) => document.elementFromPoint(x, y)?.closest('.move, .swap, .beats');
          let up = y, down = y, left = x, right = x;
          while (at(x, up - 1) === e) up--;
          while (at(x, down + 1) === e) down++;
          while (at(left - 1, y) === e) left--;
          while (at(right + 1, y) === e) right++;
          const wide = right - left >= 43 || at(left - 2, y) || at(right + 2, y) || (left < 22 || right > innerWidth - 22);
          return [e.textContent, Math.round(right - left), Math.round(down - up), wide];
        }).filter(([, , high, wide]) => high < 43 || !wide)""")
        self.assertEqual(small, [])

    def test_a_finger_on_a_knob(self):
        """It follows the finger to the end, in the code and in the headline. Then the page goes on with its next words."""
        tight = self.page.locator("#rule [data-knob=tight]")
        value = lambda: float(tight.get_attribute("aria-valuenow"))
        self.press(0.4, 0.4)
        self.page.wait_for_timeout(5200)
        self.press(0.4, 0.4)
        was = value()
        self.swipe(self.page.locator("#say .word", has_text="tight"), 80)
        self.assertGreater(value(), was * 2)
        was = value()
        self.swipe(tight, -80)
        self.assertLess(value(), was / 2)
        self.assertIn("tight 0.0", self.page.locator("#rulesays").inner_text())
        self.hears("the drum again.")

    def test_a_finger_on_a_number(self):
        """A plain number in the line, and in the line while somebody writes in it."""
        self.world("Flame")
        self.swipe(self.page.locator("#rule .move", has_text="0.5").first, 80)
        self.runs()
        self.assertNotIn("below[0] * 0.5", self.dsp())
        was = self.dsp()
        self.tap(self.page.locator("#rule .ln").nth(1))
        self.page.locator(".cm-content").wait_for()
        self.swipe(self.page.locator(".cm-content .move").first, 80)
        self.runs()
        self.assertNotEqual(self.dsp(), was)


class Fits(InTheBrowser):
    def test_sizes(self):
        """Nothing hangs over the edge, from a small phone to a large screen."""
        for name in WORLDS:
            self.world(name)
            for size in ((320, 640), (360, 640), (640, 360), (390, 844), (844, 390), (430, 932), (932, 430), (768, 1024), (901, 868), (1024, 600), (1024, 768), (1280, 720), (1920, 1080)):
                self.page.set_viewport_size({"width": size[0], "height": size[1]})
                self.page.wait_for_timeout(250)
                with self.subTest(name, size=size):
                    self.assertLessEqual(self.page.evaluate("document.documentElement.scrollWidth"), size[0])
                    lost = self.page.evaluate("""() => [...document.querySelectorAll('main button, main .move, main .swap, header button, footer button')].filter((e) => {
                      const b = e.getBoundingClientRect();
                      return b.width && getComputedStyle(e).visibility === 'visible' && (b.left < -1 || b.right > innerWidth + 1);
                    }).map((e) => e.textContent)""")
                    self.assertEqual(lost, [])

    @unittest.skipIf(AT, "needs a server of its own")
    def test_menu_with_own_programs(self):
        """All names can be read and tapped, nothing is cut off, also with programs that somebody has saved."""
        server = test_play.Server()  # the menu keeps these names
        self.addCleanup(server.close)
        control = test_play.Page(server.port)
        for name in ("a tone for the evening", "deep bell", "my flame 2", "sirens"):
            control.send("keep", name=name, source="// saved")
        self.page.goto(f"http://127.0.0.1:{server.port}/")
        self.page.locator("#worlds button", has_text="Sirens").wait_for()
        for w, h in ((360, 740), (390, 844), (430, 932)):
            for size in (w, h), (h, w):
                self.page.set_viewport_size({"width": size[0], "height": size[1]})
                self.page.evaluate("scrollTo(0, 0)")
                self.page.wait_for_timeout(300)
                with self.subTest(size=size):
                    boxes = self.page.evaluate("[...document.querySelectorAll('#worlds button, header > button')].map((e) => { const b = e.getBoundingClientRect(); return [b.left, b.top, b.right, b.bottom]; })")
                    self.assertGreaterEqual(len(boxes), 11)
                    self.assertTrue(all(l >= 0 and r <= size[0] and b - t >= 44 for l, t, r, b in boxes), boxes)
                    self.assertFalse(any(a is not b and a[0] < b[2] - 1 and b[0] < a[2] - 1 and a[1] < b[3] - 1 and b[1] < a[3] - 1 for a in boxes for b in boxes), boxes)
                    self.assertEqual(self.covered(), [])
        self.shot("menu")
        control.ws.close()
        self.hosts.clear()  # this one is another server

    def test_the_window_of_a_laptop(self):
        """Low and wide: the code stands beside the lamps, and they are large."""
        for name in WORLDS:
            self.world(name)
            for size in ((1366, 650), (1280, 600), (1440, 780)):
                self.page.set_viewport_size({"width": size[0], "height": size[1]})
                self.page.wait_for_timeout(250)
                with self.subTest(name, size=size):
                    skin, code = (self.page.locator(what).bounding_box() for what in ("#skin", "#rule"))
                    self.assertGreater(code["x"], skin["x"] + skin["width"])
                    self.assertLess(code["y"], size[1] * 0.75)
                    self.assertGreater(skin["width"] * skin["height"], size[0] * size[1] * 0.24)

    def test_words_move_nothing(self):
        """What the mouse points at says what it is, and stays where it is. Else it would flicker."""
        page = self.page
        where = "(e) => [e, document.getElementById('seal'), document.getElementById('rule')].map((e) => Math.round(e.getBoundingClientRect().top)).join()"
        for size in ((1440, 900), (1366, 768)):
            page.set_viewport_size({"width": size[0], "height": size[1]})
            for name in WORLDS:
                self.world(name)
                moved, seen = {}, set()
                for thing in page.locator("#seal, #line, #time, #rule :is(.move, .swap, .beat), #extras button, #extras [role=slider]").element_handles():
                    text = thing.evaluate("(e) => e.ariaLabel || e.textContent || e.id")
                    if text in seen or not thing.is_visible():
                        continue
                    seen.add(text)
                    page.mouse.move(5, 5)
                    page.wait_for_timeout(60)
                    was, box = thing.evaluate(where), thing.bounding_box()
                    if box["y"] < 0 or box["y"] + box["height"] > size[1]:
                        continue
                    page.mouse.move(box["x"] + min(box["width"] / 2, 9), box["y"] + min(box["height"] / 2, 9))
                    page.wait_for_timeout(100)
                    if thing.evaluate(where) != was:
                        moved[text] = page.locator("#rulesays").inner_text()
                with self.subTest(name, size=size):
                    self.assertGreater(len(seen), 2)
                    self.assertEqual(moved, {})

    def test_first_screen(self):
        """Lamps, words, time and the first line of code are there without scrolling. On a computer all the code is."""
        self.page.wait_for_selector("#meters li")
        for name in WORLDS:
            self.world(name)
            for size in ((390, 844), (844, 390), (901, 868), (1280, 720), (1366, 650), (1440, 900), (1920, 932), (1920, 1080)):
                self.page.set_viewport_size({"width": size[0], "height": size[1]})
                self.page.wait_for_timeout(250)
                wide, low = size[0] > 899, size[1] < 820
                code = ["#code" if wide else "#rule .ln"]
                if name == "Song" and (low or not wide):  # its first words are about the keys
                    code = [".piano", "#rule .ln"] if wide else [".piano"]
                elif name == "Learn" and low:
                    code = ["#rule"] if wide else [".lessons .act"] if size[1] > 600 else ["#rule .ln"]
                elif name == "Learn" and not wide:
                    code = [".lessons .act"]
                with self.subTest(name, size=size):
                    self.assertEqual(self.page.evaluate("scrollY"), 0)
                    meters = self.page.locator("#meters").bounding_box()
                    self.assertAlmostEqual(meters["y"] + meters["height"], size[1], delta=6)
                    self.assertGreater(self.page.locator("#skin").bounding_box()["width"], 200)
                    for what in ["#skin", "#say", "#note", "#time b", *code]:
                        b = self.page.locator(what).first.bounding_box()
                        self.assertGreaterEqual(b["y"], 0, what)
                        self.assertLessEqual(b["y"] + min(b["height"], 44 if what == "#rule .ln" else 1e4), self.edge(), what)

    def test_messages_without_scrolling(self):
        """In each program and both views, on the monitor of a board with the bars of its browser and on a laptop."""
        for self.size in (1920, 880), (1366, 650):
            self.page = page = self.open()
            for world in WORLDS:
                self.world(world)
                for whole in False, True:
                    if whole:
                        page.locator("#whole").click()
                        page.locator(".cm-content").wait_for()
                        page.wait_for_timeout(600)
                    page.evaluate("""import('./js/voice.js').then((v) => v.tell('Added as an example of A.',
                      'The bar above each letter shows how well the lamps match it. If that is wrong, choose the right letter. The program learns from it.', true))""")
                    page.wait_for_timeout(200)
                    edge = page.evaluate("document.querySelector('footer').getBoundingClientRect().top")
                    for id in ("#news",) if whole and self.size[1] < 820 else ("#say", "#note", "#news"):
                        box = page.locator(id).bounding_box()
                        if id == "#note" and not box:
                            continue  # the news stand in its place
                        self.assertTrue(box and box["y"] >= 0 and box["y"] + box["height"] <= edge, (self.size, world, whole, id, box, edge))
                    page.evaluate("import('./js/voice.js').then((v) => v.forget())")
                page.locator("#whole").click()
                page.wait_for_timeout(400)

    def test_news_leave_the_code_there(self):
        """The browser of the board on a monitor with 1080 lines: maximized, and the window that opens by itself."""
        for size in ((1920, 932), (901, 868)):
            self.page.set_viewport_size({"width": size[0], "height": size[1]})
            for name in WORLDS:
                self.world(name)
                for runner in ("Linux", "DSP"):
                    self.page.locator("#runner").get_by_role("radio", name=runner, exact=True).click()
                    self.hears("Linux is running your" if runner == "Linux" else "The DSP is running your")
                    part = "#code"
                    if runner == "Linux" and name in ("Song", "Learn"):  # the marks of Linux push some of it down
                        part = "#rule .ln" if size[0] > 999 else "#news"
                    b = self.page.locator(part).first.bounding_box()
                    with self.subTest(name, runner=runner, size=size):
                        self.assertLessEqual(b["y"] + b["height"], self.edge())
                        self.assertGreater(self.page.locator("#skin").bounding_box()["width"], 380)


if __name__ == "__main__":
    unittest.main()
