# SPDX-License-Identifier: Apache-2.0
"""One demo with a page of its own, until the frame of DSP Studio has a place for it."""
import asyncio
import collections
import json
import threading
from pathlib import Path

from arduino.app_utils import Bridge, brick
from fastapi import WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse

from .. import DSPError, Live, _farewell, _Link, display, logger
from ..play import Play

HERE = Path(__file__).resolve().parent.parent


class _Page:
    def __init__(self):
        self.loop, self.wake, self.said = asyncio.get_running_loop(), asyncio.Event(), collections.deque(maxlen=100)

    def tell(self, message):
        self.said.append(message)
        try:
            self.loop.call_soon_threadsafe(self.wake.set)
        except RuntimeError:  # its loop has ended
            pass


@brick
class Alone(Live):
    """Runs a demo: Alone(beat.Demo)."""

    def __init__(self, demo):
        from arduino.app_bricks.web_ui import WebUI

        self._pages, self._picture, self._new, self._sound_off, self._agreed = set(), b"", threading.Event(), False, False
        self.demo = demo(self, log=logger.info)
        self._mistake, self._begun, self._pause, self._timer = None, None, 3, threading.Timer(0, print)
        self._ui = WebUI(assets_dir_path=str(HERE / "page"))
        name = Path(demo.program).stem
        self._ui.app.add_api_route("/", lambda: HTMLResponse((HERE / "page/alone.html").read_text().replace("DEMO", name)))
        self._ui.app.add_api_websocket_route(f"/demo/{name}", self._page)  # a page that is still open when another demo starts must not show its lamps
        logger.debug(f"sound of the display: {display.open_once()}")  # only before the DSP is taken, and other apps need it until the next start
        super().__init__(HERE / "demos" / demo.program, 1, 0, None, {})
        self._leds = threading.Thread(target=self._matrix, daemon=True, name="LED matrix")
        self._leds.start()
        self.demo.start()

    def stop(self):
        """Called by the App framework."""
        self.demo.stop()
        try:
            self._sound_off = self._values.ask("usage", patience=0.5)[0]["sound_off"]
        except DSPError:  # the service stops too, and was faster
            pass
        self.close()
        self._leds.join(2)  # a picture after the goodbye would stay
        try:
            Bridge.notify("bye")  # the LEDs go off
        except Exception as e:
            logger.debug(repr(e))
        logger.info(_farewell(self._sound_off))

    # What a demo needs

    def _lost(self, error, loads):
        """The program of that load does not run any more."""
        with self._lock:
            if loads == self._loads and self._loaded is not None and not self._closed.is_set():
                self._loaded = None
                self._failed(error)
                self._load_good(None)

    def call(self, data):
        return self._control.ask("call", data)[1]

    def tell(self, message):
        for page in list(self._pages):
            page.tell(message)

    def lamps(self, picture):
        self._picture = picture
        self._new.set()

    def _matrix(self):
        while not self._closed.is_set():
            if self._new.wait(1):
                self._new.clear()
            if self._picture:  # a picture that does not change goes out every second, or the microcontroller thinks that nobody is there
                try:
                    Bridge.notify("draw", self._picture)
                except Exception as e:
                    logger.debug(repr(e))

    def _load_good(self, bad):
        """There is one program only. If the DSP or its service is gone, it comes back later. Each time it waits longer, up to 5 minutes."""
        if self._loaded is None and self._mistake and self._mistake["kind"] != "ask" and not self._closed.is_set():
            self._timer.cancel()
            self._timer = threading.Timer(self._pause, self._again)
            self._timer.daemon = True
            self._timer.start()
            self._pause = min(2 * self._pause, 300)

    def _come_back(self):
        """_again() does that here."""

    def _failed(self, error):
        if not self._mistake or self._mistake["text"] != str(error):
            super()._failed(error)
        self._mistake = {"type": "trouble", "kind": error.kind, "text": str(error)}
        self.tell(self._mistake)

    def _start(self, source):
        times = {}  # Linux runs it first, only to see how long it takes there
        for runner in ("linux", "dsp"):
            answer, _ = self._control.ask("load", source.encode(), name=self._path.name, on=runner)
            times[runner] = self.demo.rehearse(self.call)
        self._times = times
        return {**answer, "sent": {}}

    def _run(self):
        """There are no frames: a demo asks the DSP when somebody plays."""

    def _runs(self, answer, ms):
        self._mistake, self._pause, self._sound_off = None, 3, answer.get("sound_off", False)
        super()._runs(answer, ms)
        self.demo.loaded(self._times)

    async def _page(self, ws: WebSocket):
        await ws.accept()
        if not Play._same_origin(ws):
            await ws.close(1008, "Open this page with the address of the board, or with its name and .local")
            return
        page = _Page()
        self._pages.add(page)
        if self._loaded is None and (now := self._mistake or self._begun):
            page.tell(now)
        if self._loaded is not None:  # looked at once more: it may have come meanwhile
            page.tell(self.demo.state(whole=True))
        sender = asyncio.create_task(self._send(ws, page))
        try:
            while True:  # an open page says "here" every second. A phone that sleeps or is gone does not
                text, loads = await asyncio.wait_for(ws.receive_text(), 5), self._loads
                if len(text) > 1000:
                    break
                message = json.loads(text)
                if message.get("do") == "here":
                    page.tell({"type": "here"})
                elif message.get("do") == "agree":
                    if not self._mistake or self._mistake["kind"] != "ask":
                        continue
                    await asyncio.get_running_loop().run_in_executor(None, self._agree)
                else:
                    await asyncio.get_running_loop().run_in_executor(None, self.demo.ask, message)
        except DSPError as e:  # the DSP had to start again, for example
            await asyncio.get_running_loop().run_in_executor(None, self._lost, e, loads)
        except (WebSocketDisconnect, RuntimeError, ValueError, KeyError, TypeError, AttributeError, asyncio.TimeoutError):
            pass
        finally:
            self._pages.discard(page)
            sender.cancel()
            try:
                await ws.close()
            except (WebSocketDisconnect, RuntimeError):  # it is gone already
                pass

    def _begins(self, step):
        """What the board does before the demo runs, for the pages: "dsp" or "compile"."""
        self._mistake, self._begun = None, {"type": "begins", "step": step}
        self.tell(self._begun)

    def _agree(self):
        """Somebody lets the app have the DSP."""
        self._again(agree=True)

    def _again(self, agree=False):
        with self._lock:
            if self._loaded is not None or self._closed.is_set():
                return
            self._agreed |= agree
            new = []
            try:  # one of the old connections may be broken, and nobody knows which
                for _ in range(3):
                    new.append(_Link(5))
                if self._agreed:  # until it has arrived
                    self._begins("dsp")
                    logger.debug(f"sound of the display: {display.open_once()}")  # it may be connected only now
                    new[0].ask("agree")
                    self._agreed = False
                    new[0].ask("hello")  # it takes the DSP now, and not in the middle of the compilation
                    self._begins("compile")
            except DSPError as e:
                for link in new:
                    link.close()
                self._failed(e)
                return self._load_good(None)
            old = self._control, self._frames, self._values
            self._control, self._frames, self._values = new
            self._cut = False
            for link in (*old, *(new if self._closed.is_set() else ())):
                link.close()
            if self._closed.is_set():  # the App was stopped meanwhile
                return
            source = self._path.read_text()
            self._load(source)
            self._load_good(source)

    @staticmethod
    async def _send(ws, page):
        try:
            while True:
                await page.wake.wait()
                page.wake.clear()
                while page.said:
                    await ws.send_text(json.dumps(page.said.popleft()))
        except (WebSocketDisconnect, RuntimeError, ConnectionError):
            pass
