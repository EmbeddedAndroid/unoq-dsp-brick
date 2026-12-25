# SPDX-License-Identifier: Apache-2.0
"""The pages of the demos in a real browser, with a board that is made up. Needs Playwright and its Chromium."""
import functools
import hashlib
import http.server
import json
import threading
import unittest
from pathlib import Path

from playwright.sync_api import sync_playwright

PAGE = Path(__file__).resolve().parent.parent / "src/embeddedandroid/dsp/page"


class Files(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def do_GET(self):
        if self.path == "/beat":
            text = (PAGE / "alone.html").read_text().replace("DEMO", self.path[1:]).encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(text)
        else:
            super().do_GET()

    def translate_path(self, path):  # the mixer has files of its own
        return str(PAGE.parent / "demos/decks/page" / path[7:]) if path.startswith("/mixer/") else super().translate_path(path)


def lock(move, salt):
    return hashlib.sha256(f"{move} {salt}".encode()).hexdigest()


class Pages(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Files, directory=PAGE))
        threading.Thread(target=server.serve_forever, daemon=True).start()
        cls.url = f"http://127.0.0.1:{server.server_address[1]}"
        cls.addClassCleanup(server.server_close)
        play = sync_playwright().start()
        cls.addClassCleanup(play.stop)
        cls.browser = play.chromium.launch()
        cls.addClassCleanup(cls.browser.close)

    def open(self, demo, first):
        """first: what the board says to a new page. It answers "here" as the real one does."""
        page, self.said, self.line, self.quiet = self.browser.new_page(), [], None, False
        self.addCleanup(page.close)

        def board(ws):
            self.line = ws

            def heard(data):
                m = json.loads(data)
                self.said.append(m)
                if m["do"] == "here" and not self.quiet:
                    ws.send(json.dumps({"type": "here"}))
            ws.on_message(heard)
            ws.send(json.dumps(first))
        page.route_web_socket(f"**/demo/{demo}", board)
        page.goto(f"{self.url}/{demo}")
        page.wait_for_timeout(500)
        return page

    def test_the_question_stays_until_somebody_answers(self):
        page = self.open("beat", {"type": "trouble", "kind": "ask", "text": "may I?"})
        self.line.send(json.dumps({"type": "lamps", "led": "0" * 104}))
        page.wait_for_timeout(3500)
        self.assertTrue(page.is_visible("#start"))
        page.click("#start")
        page.wait_for_timeout(200)
        self.assertIn({"do": "agree"}, self.said)
        self.line.send(json.dumps({"type": "trouble", "kind": "refused", "text": "The DSP does not start."}))
        page.wait_for_timeout(200)
        self.assertIn("cannot start", page.inner_text("#asktitle"))
        self.assertIn("The DSP does not start. The App keeps trying.", page.inner_text("#asktext"))
        self.line.send(json.dumps({"type": "trouble", "kind": "ask", "text": "may I?"}))
        page.wait_for_timeout(200)
        self.assertTrue(page.is_enabled("#start"))

    def round(self, move, salt, before, after, whole=False):
        return {"type": "beat", "last": {"you": 0, "board": move, "guess": 0, "result": 0, "salt": salt, "lock": before}, "score": [0, 0, 1], "times": {"dsp": 11, "linux": 6},
                "rounds": 1, "hits": 1, "lock": after, "habit": None, "past": "1", "whole": whole, **({"led": "0" * 104} if whole else {})}

    def test_the_question_comes_again(self):
        page = self.open("beat", {"type": "trouble", "kind": "ask", "text": "may I?"})
        page.click("#start")
        self.line.send(json.dumps({**self.round(1, "", "", "ab" * 32, True), "last": None}))
        page.wait_for_timeout(200)
        self.assertFalse(page.is_visible("#ask"))
        self.line.send(json.dumps({"type": "trouble", "kind": "ask", "text": "may I?"}))
        page.wait_for_timeout(200)
        self.assertTrue(page.is_enabled("#start") and page.is_visible("#start"))
        self.assertEqual(page.inner_text("#start"), "Allow")

    def test_start_while_the_connection_breaks(self):
        page = self.open("beat", {"type": "trouble", "kind": "ask", "text": "may I?"})
        page.click("#start")
        self.line.close()
        page.wait_for_timeout(100)
        self.assertIn("The connection to the board is lost.", page.inner_text("#asktext"))
        page.wait_for_timeout(1500)
        self.assertTrue(page.is_enabled("#start") and page.is_visible("#start"))
        page.click("#start")
        page.wait_for_timeout(200)
        self.assertEqual(self.said.count({"do": "agree"}), 2)

    def test_a_program_that_ran_and_is_lost(self):
        """Then the demo itself says it, and its picture stays."""
        page = self.open("beat", {**self.round(1, "", "", "ab" * 32, True), "last": None})
        self.line.send(json.dumps({"type": "trouble", "kind": "refused", "text": "The DSP does not start."}))
        page.wait_for_timeout(200)
        self.assertFalse(page.is_visible("#ask"))
        self.assertIn("The DSP does not start.", page.inner_text(".note"))

    def test_the_lock_is_checked(self):
        a, b, c = lock("paper", "aa"), lock("rock", "bb"), lock("rock", "cc")
        start = {**self.round(1, "", "", a, True), "last": None, "past": "", "rounds": 0}
        for name, answer, words in (
                ("right", self.round(1, "aa", a, b), "did not cheat"),
                ("another move with the old lock", self.round(2, "aa", a, b), "Something is wrong"),
                ("another lock that fits", self.round(0, "bb", b, c), "Something is wrong"),
                ("after a reconnect", self.round(0, "bb", b, c, True), "This page was opened after")):
            with self.subTest(name):
                page = self.open("beat", start)
                self.line.send(json.dumps(answer))
                page.wait_for_timeout(300)
                self.assertEqual("Something is wrong" in page.inner_text(".note"), words == "Something is wrong")  # nobody has to open anything for that
                page.click("summary")
                self.assertIn(words, page.inner_text(".proof"))

    def test_beat_after_a_short_silence(self):
        page = self.open("beat", {**self.round(1, "", "", "ab" * 32, True), "last": None})
        self.quiet = True
        page.wait_for_timeout(6500)
        self.assertIn("not responding", page.inner_text(".say"))
        self.quiet = False
        page.wait_for_timeout(2500)
        self.assertIn("Rock", page.inner_text(".say"))

    def test_beat_while_it_starts(self):
        page = self.open("beat", {"type": "beat", "last": None, "score": [0, 0, 0], "times": {}, "rounds": 0, "hits": 0, "lock": "", "habit": None, "past": "", "whole": True, "led": ""})
        self.assertIn("Nothing yet", page.inner_text(".learned"))

    def test_a_tap_works_after_a_long_thought(self):
        page = self.open("beat", {**self.round(1, "", "", "ab" * 32, True), "last": None})
        page.wait_for_timeout(6000)
        page.keyboard.press("s")
        page.wait_for_timeout(200)
        self.assertIn({"do": "beat_play", "move": 2, "lock": "ab" * 32}, self.said)


class Starts(unittest.TestCase):
    """What the pages show between the answer and the first picture: what the board says it does, and nothing half ready behind it."""
    setUpClass = Pages.__dict__["setUpClass"]
    DEMOS = {"mixer": ("**/decks?was=*", "decks_ask", "decks_begins", "#yes", "decks_agree"), "beat": ("**/demo/beat", "trouble", "begins", "#start", "agree")}

    def open(self, demo, first=None, page=None):
        where, asks, _, start, _ = self.DEMOS[demo]
        first = first or {"type": asks, "kind": "ask", "text": "" if demo == "mixer" else "may I?"}
        page = page or self.browser.new_page()
        self.addCleanup(page.close)
        lines, said = [], []

        def board(ws):
            lines.append(ws)
            ws.on_message(lambda data: said.append(json.loads(data)))
            ws.send(json.dumps(first))
        page.route_web_socket(where, board)
        page.clock.install()
        page.goto(f"{self.url}/{demo if demo != 'mixer' else 'mixer/index.html'}")
        page.wait_for_function("document.documentElement.dataset.drawn")
        return page, lines, said

    def step(self, page, lines, demo, step):
        lines[-1].send(json.dumps({"type": self.DEMOS[demo][2], "step": step}))
        page.clock.run_for(100)

    def starting(self, page):
        self.assertTrue(page.is_visible("#ask") and page.is_visible("#moves") and page.is_visible("#steps"))
        self.assertTrue(page.inner_text("#asktitle").startswith("Starting "))
        self.assertEqual(page.locator("#ask button:visible").count(), 0)
        self.assertTrue(page.evaluate("(() => { const m = document.querySelector('#ask'), r = m.getBoundingClientRect(); const e = document.elementFromPoint(innerWidth / 2, innerHeight - 40);"
                                      " return r.width >= innerWidth && m.contains(e); })()"))  # nothing half ready can be seen or pressed
        self.assertTrue(page.evaluate("document.querySelector('#moves').getAnimations({subtree: true}).some((a) => a.playState === 'running')"))

    def test_from_the_answer_to_the_demo(self):
        for demo in self.DEMOS:
            with self.subTest(demo):
                page, lines, said = self.open(demo)
                page.click(self.DEMOS[demo][3])
                self.starting(page)  # at once, before the board has said anything
                self.assertEqual([m["do"] for m in said if "agree" in m["do"]], [self.DEMOS[demo][4]])
                self.assertEqual(page.locator("#steps .now").count(), 1)
                self.step(page, lines, demo, "dsp")
                self.step(page, lines, demo, "compile")
                self.starting(page)
                self.assertEqual([page.locator("#steps .done").count(), page.locator("#steps li").nth(1).get_attribute("class")], [1, "now"])
                if demo == "beat":
                    lines[-1].send(json.dumps({**Pages.round(self, 1, "", "", "ab" * 32, True), "last": None}))
                    page.clock.run_for(100)
                    self.assertFalse(page.is_visible("#ask"))

    def test_a_slow_start(self):
        for demo in self.DEMOS:
            with self.subTest(demo):
                page, lines, _ = self.open(demo)
                page.click(self.DEMOS[demo][3])
                page.clock.fast_forward(15000)
                page.wait_for_timeout(50)
                self.assertNotIn("longer", page.inner_text("#asktext"))
                page.clock.fast_forward(10000)
                page.wait_for_timeout(50)
                self.assertIn("This is taking longer than usual.", page.inner_text("#asktext"))
                page.clock.fast_forward(40000)
                page.wait_for_timeout(50)
                self.assertIn("press Stop, then Run", page.inner_text("#asktext"))
                self.starting(page)

    def test_a_start_that_fails(self):
        for demo in self.DEMOS:
            with self.subTest(demo):
                page, lines, said = self.open(demo)
                page.click(self.DEMOS[demo][3])
                self.step(page, lines, demo, "dsp")
                lines[-1].send(json.dumps({"type": self.DEMOS[demo][1], "kind": "refused", "text": "The DSP does not answer."}))
                page.clock.run_for(100)
                self.assertIn("cannot start", page.inner_text("#asktitle"))
                self.assertIn("The DSP does not answer.", page.inner_text("#asktext"))
                self.assertIn("press Stop in App Lab, then Run", page.inner_text("#asktext"))
                self.assertFalse(page.is_visible("#moves") or page.is_visible("#steps"))  # nothing moves any more
                lines[-1].send(json.dumps({"type": self.DEMOS[demo][1], "kind": "refused", "text": "The DSP does not start: a sound driver of Linux has crashed. Unplug the board."}))
                page.clock.run_for(100)
                self.assertTrue(page.inner_text("#asktext").endswith("Unplug the board."))  # Stop and Run do not help then
                if demo == "mixer":  # here somebody has to say it again, the other one tries again by itself
                    self.assertEqual(page.inner_text("#ask button:visible"), "Try again")
                    page.click("#yes")
                    self.assertEqual([m["do"] for m in said].count("decks_agree"), 2)
                else:  # the board says it again each time it has tried in vain, and nothing half ready comes out
                    lines[-1].send(json.dumps({"type": "trouble", "kind": "refused", "text": "The DSP does not answer."}))
                    page.clock.run_for(100)
                    self.assertIn("cannot start", page.inner_text("#asktitle"))
                    other, _, _ = self.open(demo, {"type": "trouble", "kind": "refused", "text": "The DSP does not answer."})
                    self.assertIn("cannot start", other.inner_text("#asktitle"))
                self.step(page, lines, demo, "dsp")
                self.starting(page)

    def test_an_answer_while_the_connection_is_away(self):
        for demo in self.DEMOS:
            with self.subTest(demo):
                page, lines, said = self.open(demo)
                lines[-1].close()
                page.click(self.DEMOS[demo][3])
                self.assertIn("The connection to the board is lost.", page.inner_text("#asktext"))
                self.assertEqual(page.locator("#steps li").count(), 3 if demo == "mixer" else 2)

    def test_a_question_after_an_empty_shelf(self):
        """The mixer comes up without a track after 5 seconds. A question that comes meanwhile stays."""
        page, lines, _ = self.open("mixer")
        page.click("#yes")
        empty = json.dumps({"type": "decks_hello", "decks": {}, "tracks": []})
        lines[-1].send(empty)
        page.clock.run_for(100)
        lines[-1].send(json.dumps({"type": "decks_ask", "text": ""}))
        page.clock.run_for(6000)
        self.assertTrue(page.is_visible("#yes"))
        page.click("#yes")
        page.clock.run_for(17000)
        lines[-1].send(empty)
        page.clock.run_for(4000)
        self.assertIn("longer than usual", page.inner_text("#asktext"))
        page.clock.run_for(2000)
        self.assertFalse(page.is_visible("#ask"))  # also when the page has said meanwhile that it takes longer

    def test_the_connection_is_lost(self):
        for demo in self.DEMOS:
            with self.subTest(demo):
                page, lines, _ = self.open(demo)
                page.click(self.DEMOS[demo][3])
                lines[-1].close()
                page.clock.run_for(50)
                self.assertIn("The connection to the board is lost.", page.inner_text("#asktext"))
                for _ in range(40):
                    page.clock.run_for(300)
                    if len(lines) > 1:
                        break
                self.assertGreater(len(lines), 1)
                self.step(page, lines, demo, "compile")  # the board says to each new connection where it is
                self.starting(page)
                self.assertNotIn("lost", page.inner_text("#asktext"))

    def test_another_page(self):
        """It opens while the demo starts, or it still shows the question that somebody else has answered."""
        for demo, (_, _, begins, start, _) in self.DEMOS.items():
            with self.subTest(demo):
                page, _, _ = self.open(demo, {"type": begins, "step": "compile"})
                self.starting(page)
                other, lines, _ = self.open(demo)
                self.assertTrue(other.is_visible(start))
                self.step(other, lines, demo, "dsp")
                self.starting(other)

    def test_do_not_ask_again(self):
        page, _, said = self.open("mixer")
        page.click("#always")
        self.starting(page)
        self.assertIn({"do": "decks_agree", "always": True}, said)

    def test_a_hidden_mixer(self):
        page, _, said = self.open("mixer")
        page.evaluate("Object.defineProperty(document, 'hidden', {value: true, configurable: true}); document.dispatchEvent(new Event('visibilitychange'))")
        page.clock.run_for(50)
        self.assertEqual([m["on"] for m in said if m["do"] == "decks_look"], [True, False])


if __name__ == "__main__":
    unittest.main()
