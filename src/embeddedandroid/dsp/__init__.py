# SPDX-License-Identifier: Apache-2.0
"""Run your own C code on the DSP of the Arduino UNO Q.

    from embeddedandroid.dsp import DSP

    dsp = DSP()
    code = dsp.load("dsp/double.c")
    print(code.call(b"1234"))
"""

import json
import re
import socket
import threading
import time
from pathlib import Path

from arduino.app_utils import Logger, brick
from arduino.app_utils.errors import AppError

__all__ = ["DSP", "Code", "DSPError", "Play"]

HOST, PORT = "unoq-dsp", 5511
BODY_MAX = 256 * 1024  # in server.py too
APP = Path("/app")
logger = Logger("DSP")


def _name():
    """What App Lab calls this app."""
    try:
        return re.search(r"^name:\s*[\"']?(.+?)[\"']?\s*$", (APP / "app.yaml").read_text(), re.M)[1]
    except (OSError, TypeError):
        return "The app"


def _farewell(sound_off):
    return f"{_name()} has stopped." + " To bring back the headphone output, restart the board." * sound_off


class DSPError(AppError):
    """The DSP cannot do what the app asked for. The text says why in plain words.

    kind is "compile", "code" (it crashed or took too long), "refused", "missing" (a program of the page has no file), "gone" (the DSP
    had to start again) or "ask" (it plays the sound of the board, and nobody has agreed yet that it stops).
    """

    def __init__(self, text, hint=None, kind="refused"):
        super().__init__(text, hint=hint)
        self.kind = kind


def _period_us(fps):
    if not 0.1 <= fps <= 1000:
        raise DSPError(f"fps must be between 0.1 and 1000, not {fps}.")
    return round(1e6 / fps)


BROKEN = ("The connection to the DSP service", "The DSP service has stopped", "The DSP service is not responding")


class _Link:
    """One connection to the DSP service. Several threads may share it."""

    def __init__(self, wait_s=30):
        end = time.monotonic() + wait_s
        while True:
            try:
                self._sock = socket.create_connection((HOST, PORT), timeout=90)
                break
            except OSError:
                if time.monotonic() > end:
                    raise DSPError("The DSP service is not responding.", hint="Stop the App and run it again.") from None
                time.sleep(0.2)
        self._sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        self._file = self._sock.makefile("rb")
        self._lock = threading.Lock()

    def ask(self, op, body=b"", patience=None, **fields):
        """patience: seconds to wait for another thread and for the service, else as long as it takes."""
        if len(body) > BODY_MAX:  # the service would close the connection
            raise DSPError(f"That is {len(body)} bytes. At most {BODY_MAX} fit into one message to the DSP service.")
        request = json.dumps({"op": op, "size": len(body), **fields}).encode() + b"\n" + body
        if not self._lock.acquire(timeout=-1 if patience is None else patience):
            raise DSPError("The DSP service is busy.")
        try:
            try:
                if patience is not None:
                    self._sock.settimeout(patience)
                self._sock.sendall(request)
                answer = json.loads(self._file.readline())
                data = self._file.read(answer["size"])
                if len(data) != answer["size"]:
                    raise ValueError
            except OSError as e:
                raise DSPError(f"The connection to the DSP service was lost: {e}.", hint="Stop the App and run it again.") from None
            except ValueError:  # an answer that ends too early, or none
                raise DSPError("The DSP service has stopped.", hint="Stop the App and run it again.") from None
        finally:
            self._lock.release()
        for line in answer.get("log", ()):
            print(line, flush=True)
        if not answer["ok"]:
            raise DSPError(answer["error"], hint=answer.get("hint") or None, kind=answer.get("kind", "refused"))
        return answer, data

    def close(self):
        try:
            self._sock.shutdown(socket.SHUT_RDWR)  # close() alone does not wake a thread that waits for an answer
        except OSError:
            pass
        self._file.close()
        self._sock.close()


class Code:
    """A program that is loaded on the DSP. DSP.load() makes one."""

    def __init__(self, link, name, params):
        self._link = link
        self.name = name
        self.params = params
        """Name of each DSP_PARAM: [start value, lowest, highest]."""

    def call(self, data=b"", timeout_ms=1000):
        """Run process() once.

        Args:
            data: bytes, bytearray or a NumPy array. At most about 32 KB.
            timeout_ms (int): the DSP stops your code after this time.

        Returns:
            bytes: what process() wrote to out. numpy.frombuffer() turns it into an array.
        """
        return self._link.ask("call", memoryview(data).tobytes(), deadline_ms=timeout_ms)[1]

    def set(self, **values):
        """Change DSP_PARAM values while the code runs: code.set(zoom=2.5)."""
        self._link.ask("set", params=values)

    def frames(self, fps, size):
        """Run frame() on the DSP fps times a second and yield what it writes.

        The DSP keeps the pace by itself. If the app is too slow it gets the
        newest frame and misses the ones in between.

        Args:
            fps (float): 0.1 to 1000 frames a second.
            size (int): bytes in one frame, at most about 32 KB.
        """
        self._link.ask("start", period_us=_period_us(fps), frame_size=size)
        try:
            n = 0
            while True:
                answer, data = self._link.ask("frame", after=n, wait_s=1 + 1 / fps)
                n = answer["n"]
                yield data
        finally:
            try:
                self._link.ask("stop")
            except DSPError:
                pass

    def unload(self):
        """Stop the code and remove it from the DSP."""
        self._link.ask("unload")


@brick
class DSP:
    """The DSP of the UNO Q. Make one of these for an app."""

    def __init__(self):
        self._link = _Link()
        self._live = []
        try:
            answer, _ = self._link.ask("hello")
        except DSPError:
            self._link.close()
            raise
        self._sound_off = answer.get("sound_off", False)
        self.khz = answer["khz"]
        """Clock of the DSP core in kHz."""
        self.block_size = answer["block"]
        """Largest input of call() and largest output of a program, in bytes."""
        logger.info(f"DSP ready: {self.khz / 1000:.0f} MHz, firmware {answer['firmware']}")

    def load(self, source, **params):
        """Compile C code and load it. It replaces the code that ran before.

        Args:
            source (str): a .c file of the app, like "dsp/pattern.c", or C code.
            **params: start values for DSP_PARAM values.

        Returns:
            Code: use it to call the code.

        Raises:
            DSPError: the code does not compile or does not start. The old code keeps running if it does not compile.
        """
        if "\n" in source or "{" in source:
            name, text = "code.c", source
        else:
            path = Path(source) if Path(source).is_absolute() else APP / source
            try:
                name, text = path.name, path.read_text(errors="replace")
            except OSError as e:
                raise DSPError(f"Cannot read {source}: {e.strerror}.") from None
        answer, _ = self._link.ask("load", text.encode(), name=name, params=params)
        for warning in answer["warnings"]:
            logger.warning(warning)
        return Code(self._link, name, answer["params"])

    def live(self, file, fps, size, on_frame, **params):
        """Run frame() of a .c file and load it again each time you save it.

        A mistake is printed and the last version that worked keeps running.

        Args:
            file (str): a .c file of the app, like "dsp/pattern.c".
            fps (float): frames a second.
            size (int): bytes in one frame.
            on_frame (callable): gets each frame as bytes.
            **params: start values for DSP_PARAM values.

        Returns:
            Live: its set() changes DSP_PARAM values.
        """
        live = Live(APP / file, fps, size, on_frame, params)
        self._live.append(live)
        return live

    def stop(self):
        """Called by the App framework."""
        for live in self._live:
            live.close()
        try:
            self._sound_off = self._link.ask("usage", patience=0.5)[0]["sound_off"]
        except DSPError:  # a call takes long, or the service stops too and was faster
            pass
        self._link.close()
        logger.info(_farewell(self._sound_off))


class Live:
    """Code that follows its file. DSP.live() makes one."""

    def __init__(self, path, fps, size, on_frame, params):
        self._path, self._fps, self._size, self._on_frame = path, fps, size, on_frame
        self._period_us = _period_us(fps)
        self._params = dict(params)
        # The old code keeps running while the new one compiles, so loads need a connection of their own.
        self._control, self._frames, self._values = _Link(), _Link(), _Link()
        self._lock, self._setting = threading.Lock(), threading.Lock()  # for a load from start to end, and for the values
        self._loaded = self._good = self._last = None  # sources: on the DSP now, the one before it that worked, and what it shall run
        self._loads = 0  # counts up with every load
        self._works = 0  # the newest load that has made a frame
        self._held = self._cut = False  # _cut: the service has gone, and its connections with it
        self.us = self.missed = 0
        """Microseconds the last frame() took, and how many frames the DSP had to skip."""
        self._closed = threading.Event()
        threading.Thread(target=self._watch, daemon=True, name="DSP file watch").start()
        threading.Thread(target=self._run, daemon=True, name="DSP live").start()

    def set(self, **values):
        """Change DSP_PARAM values while the code runs. They survive a reload."""
        with self._setting:
            try:
                if self._loaded is not None:  # else they count from the next load on
                    self._values.ask("set", params=values)
            except DSPError as e:
                if str(e).startswith(BROKEN):  # the program that is loaded next gets them
                    self._params.update(values)
                raise
            self._params.update(values)

    def hold(self, on=True):
        """Stop the clock of the program, or let it go on where it was."""
        with self._lock:
            if self._held == on or self._loaded is None:
                return
            try:
                if on:
                    self._control.ask("stop")
                else:
                    self._loads += 1  # a request from before the pause may run out now. That is no fault of the program
                    self._control.ask("start", period_us=self._period_us, frame_size=self._size)
            except DSPError as e:
                if not str(e).startswith(BROKEN):  # else _run() sees it too when it goes on, and loads the program again
                    raise
            self._held = on

    def close(self):
        self._closed.set()
        self._control.close()
        self._frames.close()
        self._values.close()

    def _load(self, source, again=True):
        started, self._last = time.monotonic(), source
        try:
            if self._cut:
                self._connect()
            answer = self._start(source)
            with self._setting:
                self._replace(source)
                self._runs(answer, (time.monotonic() - started) * 1000)
        except DSPError as e:
            if self._closed.is_set():
                return
            if again and not self._cut and str(e).startswith(BROKEN):
                self._replace(None)  # what ran is gone too
                self._cut = True
                return self._load(source, again=False)
            self._cut = str(e).startswith(BROKEN)
            self._failed(e)
            if e.kind != "compile":  # the old code had to go before the new one failed
                self._replace(None)

    def _start(self, source):
        sent = dict(self._params)
        answer, _ = self._control.ask("load", source.encode(), name=self._path.name, params=sent,
                                      period_us=self._period_us, frame_size=self._size)
        return {**answer, "sent": sent}

    def _failed(self, error):
        logger.error(str(error))

    def _runs(self, answer, ms):
        # set() works while the code compiles
        late = {k: v for k, v in self._params.items() if k in answer["params"] and answer["sent"].get(k) != v}
        if late:
            self._control.ask("set", params=late)
        for warning in answer["warnings"]:
            logger.warning(warning)
        logger.info(f"{self._path.name} runs on the DSP ({ms:.0f} ms).")

    def _replace(self, source):
        if self._loaded and self._works == self._loads:
            self._good = self._loaded
        self._loads += 1
        self._loaded, self._held = source, False

    def _load_good(self, bad):
        """Back to the last version that worked, unless that is the one that failed."""
        if self._loaded is None and self._good not in (None, bad) and not self._cut and not self._closed.is_set():
            logger.info("The last working version is running again.")
            self._load(self._good)

    def _connect(self):
        """The service has started again, for example with a new version of its container. The old connections are of no use then."""
        new = []
        try:
            for _ in range(3):
                new.append(_Link(1))
        except DSPError:
            for link in new:
                link.close()
            raise
        old = self._control, self._frames, self._values
        self._control, self._frames, self._values = new
        self._cut = False
        for link in (*old, *(new if self._closed.is_set() else ())):
            link.close()

    def _come_back(self):
        """Once a second while the service is away: is it there again? Then what ran, or what somebody wrote meanwhile, runs again."""
        with self._lock:
            if not self._cut or self._loaded is not None or self._closed.is_set():
                return False
            try:
                self._connect()
            except DSPError:
                return False
            source = self._newest()
            self._load(source)
            self._load_good(source)
            return True

    def _newest(self):
        return self._last

    def _watch(self):
        seen = None
        while not self._closed.is_set():
            try:
                now = self._path.read_text(errors="replace")
            except OSError as e:
                now = seen  # an editor may just replace the file
                if seen is None:
                    logger.error(f"Cannot read {self._path}: {e.strerror}.")
                    seen = now = ""
            if now and now != seen:
                with self._lock:
                    self._load(now)
                    self._load_good(now)
            seen = now
            self._closed.wait(0.1)

    def _next(self, n):
        return self._frames.ask("frame", after=n, wait_s=1 + 1 / self._fps)

    def _run(self):
        n, trouble = 0, ""
        while not self._closed.is_set():
            loads = self._loads
            if self._loaded is None or self._held:
                if self._cut:
                    self._come_back()
                self._closed.wait(1 if self._cut else 0.05)
                continue
            try:
                answer, data = self._next(n)
            except DSPError as e:
                with self._lock:
                    if loads != self._loads or self._loaded is None or self._held or self._closed.is_set():
                        continue  # the watcher has replaced it already
                    self._failed(e)
                    bad, self._loaded = self._loaded, None
                    self._cut = str(e).startswith(BROKEN)
                    if self._cut:  # no fault of the program
                        self._good = self._last = bad
                    self._load_good(bad)
                continue
            n = answer["n"]
            self._works = loads
            self.us, self.missed = answer["us"], answer["missed"]
            try:
                self._on_frame(data)
                trouble = ""
            except Exception as e:
                if repr(e) != trouble:  # once, not with every frame
                    logger.error(f"on_frame failed: {e!r}")
                trouble = repr(e)


def __getattr__(name):
    # Only apps that open the page need the web server.
    if name == "Play":
        from .play import Play

        return Play
    raise AttributeError(name)
