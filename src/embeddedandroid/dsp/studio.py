# SPDX-License-Identifier: Apache-2.0
"""One app with all demos. Its first page starts them, one at a time.

The app itself loads everything once and then does nothing but wait. Each demo, and the first page too, runs in a process of its own that begins
as a copy of it. So a demo starts quickly, always from nothing, and if it ends in any way the first page comes back.
"""

import asyncio
import html
import json
import os
import select
import signal
import socket
import sys
import threading
import time
from pathlib import Path

from arduino.app_utils import App, Bridge
from fastapi import WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import DSPError, _name, logger
from .demos import alone, beat
from .demos.decks.app import Mixer
from .play import HERE, Play

PAGE = HERE / "page"
PORT = 7000  # where Arduino's web server listens too
WORLDS = "drum", "flame", "song", "seeds", "learn"
NAMES = {"home": "The first page", "beat": "Beat the Board", "mixer": "Mixer", "play": "LED Studio"}
SECONDS = {"home": 2, "mixer": 2, "beat": 2, "play": 2}  # until it has started for the first time
QUICK = 10  # a first page that ends sooner than this is broken
STOPS = 4.2  # seconds until a demo that does not end is killed. App Lab kills the whole app after 5
SIGNALS = signal.SIGTERM, signal.SIGINT, signal.SIGCHLD


def _html(now):
    """The page of a demo, with the way back to all demos at the left of its header."""
    if now == "home":
        text = (PAGE / "home.html").read_text().replace(">DSP<", f">{html.escape(_name())}<")  # at once, not only when the script runs
    elif now == "mixer":
        text = (HERE / "demos/decks/page/index.html").read_text()
    elif now == "play":
        text = (PAGE / "index.html").read_text()
    else:
        text = (PAGE / "alone.html").read_text().replace("DEMO", now)
    # Two demos may have a file of the same name, and a browser must not take the one of the demo before
    text = text.replace('<meta charset="utf-8">', f'<meta charset="utf-8">\n<base href="/{now}/">\n<script>\n{(PAGE / "studio/whole.js").read_text()}</script>', 1)
    if now == "home":
        return text
    text = text.replace("<html ", f'<html data-part="{now}" ', 1)
    text = text.replace('href="data:,"', 'href="/studio/icon.svg" type="image/svg+xml"')
    head, body = text.split("<header>\n", 1)
    # The cover stays until the page is drawn: on a slow board that takes seconds
    frame = ('<link rel="stylesheet" href="/studio/frame.css">\n<script type="module" src="/studio/frame.js"></script>\n<body>\n'
             f'<div id="goes" role="status"><b>Starting {NAMES[now]}.</b><i hidden></i><p></p></div>')
    return head.replace("<body>", frame, 1) + "<header>\n" + (PAGE / "studio/back.html").read_text() + body


class Frame:
    """What all pages have in common: which demo runs, the way to another one, and what went wrong."""

    def __init__(self, now, note, seconds, tell_parent):
        self.now, self.note, self.seconds, self._tell = now, note, seconds, tell_parent
        self.run, self.goes, self._pages, self._lock = f"{os.getpid()}-{time.monotonic_ns()}", None, set(), threading.Lock()

    def about(self):
        return {"now": self.now, "name": NAMES[self.now], "run": self.run, "app": _name(), "note": self.note, "seconds": self.seconds}

    def routes(self, app, files):
        async def page():  # async: an answer in a thread of its own is cut off when the demo ends, and that leaves an error in the log
            return HTMLResponse(_html(self.now), headers={"Cache-Control": "no-store"})

        async def now():
            return JSONResponse(self.about(), headers={"Cache-Control": "no-store"})

        app.add_api_route("/", page)
        app.add_api_route("/studio/now", now)
        app.add_api_websocket_route("/studio", self._page)
        app.add_api_route("/studio/icon.svg", lambda: FileResponse(PAGE / "icon.svg"))
        app.mount("/studio", StaticFiles(directory=PAGE / "studio"))
        app.mount(f"/{self.now}", StaticFiles(directory=files))

    async def _page(self, ws: WebSocket):
        await ws.accept()
        if not Play._same_origin(ws):
            await ws.close(1008, "Open this page with the address of the board, or with its name and .local")
            return
        page = (asyncio.get_running_loop(), asyncio.Queue())
        self._pages.add(page)
        page[1].put_nowait({"type": "now", **self.about()})
        if self.goes:
            page[1].put_nowait(self.goes)
        sender = asyncio.create_task(self._send(ws, page[1]))
        try:
            while True:
                text = await ws.receive_text()
                m = json.loads(text) if len(text) < 1000 else {}
                if m.get("do") == "go":
                    await asyncio.get_running_loop().run_in_executor(None, self.go, m.get("to"), m.get("world"))
        except (WebSocketDisconnect, RuntimeError, ValueError, AttributeError, KeyError):
            pass
        finally:
            self._pages.discard(page)
            sender.cancel()

    @staticmethod
    async def _send(ws, queue):
        try:
            while True:
                await ws.send_text(json.dumps(await queue.get()))
        except (WebSocketDisconnect, RuntimeError, ConnectionError):
            pass

    def go(self, to, world=None):
        """Ends this demo and starts another one, on all pages that are open."""
        if to not in NAMES or world is not None and world not in WORLDS:
            return
        with self._lock:
            if self.goes:
                return
            self.goes = {"type": "go", "to": to, "name": world.capitalize() if world else NAMES[to], "seconds": self.seconds[to]}
        self._all(self.goes)
        time.sleep(0.1)  # the pages hear it before the line goes
        self._tell({"to": to, "world": world})
        os.kill(os.getpid(), signal.SIGTERM)  # the framework stops everything in order

    def _all(self, message):
        for loop, queue in list(self._pages):
            try:
                loop.call_soon_threadsafe(queue.put_nowait, message)
            except RuntimeError:  # its loop has ended
                pass

    def ends(self):
        """App Lab stops the app: no other demo comes."""
        if not self.goes:
            self._all({"type": "end"})
            time.sleep(0.1)


def _framed(frame, door):
    """All web servers of this process get the frame, and the door that is already open."""
    import uvicorn
    from arduino.app_bricks import web_ui

    serve = uvicorn.Server.serve
    uvicorn.Server.serve = lambda self, sockets=None: serve(self, sockets or [door])

    class Framed(web_ui.WebUI):
        def __init__(self, assets_dir_path):
            super().__init__(assets_dir_path=assets_dir_path)
            frame.routes(self.app, assets_dir_path)

        def start(self):
            # The page of the demo before may still look for its own line. Without this the server prints an error for that
            self.app.add_api_websocket_route("/{path:path}", lambda ws: ws.close())
            super().start()

        def stop(self):
            frame.ends()
            super().stop()

    web_ui.WebUI = Framed
    return Framed


def _run(now, world, note, seconds, tell_parent, door):
    """The life of one demo, in its own process."""
    WebUI = _framed(Frame(now, note, seconds, tell_parent), door)
    if now == "home":
        try:
            Bridge.notify("bye")  # a demo that was killed has not said it, and its last picture would stay for 3 seconds
        except Exception as e:
            logger.debug(f"the LEDs do not answer: {e}")
        WebUI(assets_dir_path=str(PAGE))
    elif now == "mixer":
        Mixer()
    elif now == "play":
        Play(program=world or "drum")
    else:
        alone.Alone(beat.Demo)
    App.run(user_loop=_ready(tell_parent))


def _ready(tell_parent):
    """The first turn of the main loop: the web server answers a moment later."""
    told = []

    def loop():
        if not told:
            told.append(1)
            tell_parent({"ready": True})
        time.sleep(1)

    return loop


class Studio:
    """The whole app:

    from embeddedandroid.dsp.studio import Studio

    Studio().run()
    """

    def __init__(self):
        self._child, self._stopping, self._seconds, self._until = None, False, dict(SECONDS), None

    def run(self):
        self._woken, self._wake = os.pipe2(os.O_NONBLOCK | os.O_CLOEXEC)
        signal.set_wakeup_fd(self._wake)
        signal.signal(signal.SIGCHLD, lambda *_: None)
        signal.signal(signal.SIGTERM, self._stop)
        signal.signal(signal.SIGINT, self._stop)
        # Open from the first demo to the last. Who asks while the demos change waits for the next one, and no page loses a part
        try:
            self._door = socket.create_server(("", PORT), backlog=100)
        except OSError as e:
            logger.error(f"Port {PORT} is not free: {e.strerror}. Stop the other App, then run this one again.")
            sys.exit(1)
        now, world, note, broken = "home", None, None, 0
        asked = time.monotonic()
        while not self._stopping:
            began = time.monotonic()
            says, status = self._one(now, world, note, asked)
            asked = time.monotonic()
            if self._stopping:
                break
            if "to" in says:
                now, world, note = says["to"], says["world"], None
                continue
            why = says.get("error")
            logger.error(f"{NAMES[now]} has ended by itself: {why or signal.strsignal(-status) if status < 0 else why or status}")
            broken = broken + 1 if now == "home" and time.monotonic() - began < QUICK else 0
            if broken > 2:
                sys.exit(1)
            started = says.get("ready")
            note = None if now == "home" else {"name": world.capitalize() if world else NAMES[now], "started": bool(started), "why": why}
            now, world = "home", None
        sys.exit(0)

    def _one(self, now, world, note, asked):
        """Runs one demo to its end. Returns what it said last, and how it ended."""
        read, write = os.pipe()
        sys.stdout.flush()
        sys.stderr.flush()
        signal.pthread_sigmask(signal.SIG_BLOCK, SIGNALS)  # a signal between the fork and the next lines would be lost
        self._until = None
        self._child = os.fork()
        if self._child == 0:
            os.close(read)
            self._begin(now, world, note, write)
        signal.pthread_sigmask(signal.SIG_UNBLOCK, SIGNALS)
        os.close(write)
        if self._stopping:  # App Lab was faster
            self._stop()
        says, text, status, open_ = {}, b"", None, True
        while status is None:  # not until the end of the pipe: what the demo has started holds it too
            left = None if self._until is None else max(0, self._until - time.monotonic())
            select.select([read, self._woken] if open_ else [self._woken], [], [], left)
            status = self._ended(self._child)
            if status is None and self._until is not None and time.monotonic() >= self._until:
                logger.warning(f"{NAMES[now]} does not end, so it is killed.")
                os.kill(self._child, signal.SIGKILL)
                self._until = None
            while open_ and select.select([read], [], [], 0)[0]:
                if not (more := os.read(read, 4096)):
                    open_ = False
                text += more
            *lines, text = text.split(b"\n")
            for line in lines:
                says |= json.loads(line)
                if "to" in says:
                    self._until = self._until or time.monotonic() + STOPS
                if "ready" in says and "to" not in says:
                    self._seconds[now] = round(0.3 + time.monotonic() - asked, 1)
        os.close(read)
        try:
            os.killpg(self._child, signal.SIGKILL)  # what the demo has left behind
        except (ProcessLookupError, PermissionError):
            pass
        self._child = None
        return says, status

    def _begin(self, now, world, note, write):
        os.setpgid(0, 0)
        signal.set_wakeup_fd(-1)
        os.close(self._woken)
        os.close(self._wake)
        signal.signal(signal.SIGCHLD, signal.SIG_DFL)
        signal.signal(signal.SIGTERM, signal.SIG_DFL)
        signal.signal(signal.SIGINT, signal.default_int_handler)
        signal.pthread_sigmask(signal.SIG_UNBLOCK, SIGNALS)
        pipe = os.fdopen(write, "w", buffering=1)
        tell = lambda message: print(json.dumps(message), file=pipe, flush=True)
        try:
            _run(now, world, note, self._seconds, tell, self._door)
        except SystemExit as e:  # not further up: there are the lines of the parent
            sys.stdout.flush()
            sys.stderr.flush()
            os._exit(e.code if isinstance(e.code, int) else e.code is not None)
        except BaseException as e:
            hint = getattr(e, "hint", None)
            tell({"error": f"{e} {hint}" if hint else str(e) or type(e).__name__})
            if not isinstance(e, DSPError):
                import traceback

                traceback.print_exc()
            sys.stderr.flush()
            os._exit(1)
        sys.stdout.flush()
        os._exit(0)

    def _ended(self, child):
        """How the child has ended, or None. The others that end here were left to us."""
        try:
            os.read(self._woken, 4096)
        except BlockingIOError:
            pass
        found = None
        while True:
            try:
                pid, status = os.waitpid(-1, os.WNOHANG)
            except ChildProcessError:
                return found
            if not pid:
                return found
            if pid == child:
                found = os.waitstatus_to_exitcode(status)

    def _stop(self, *_):
        self._stopping = True
        self._until = self._until or time.monotonic() + STOPS
        if self._child:
            try:
                os.kill(self._child, signal.SIGTERM)
            except ProcessLookupError:
                pass
