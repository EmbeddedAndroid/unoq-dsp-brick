# SPDX-License-Identifier: Apache-2.0
"""Is anybody there? Music must not go on alone after the last page is gone. The mixer uses this, and so do the programs with sound."""

import logging
import threading
import time

logger = logging.getLogger("embeddedandroid.dsp")
CLOSED_S = 5  # after a goodbye. A page that is loaded again is back before that
LOST_S = 120  # without one: a phone in a pocket, another app, no network. A look at a message is shorter
FOREVER = float("inf")


class Listeners:
    """plays() is true while there is sound or a recording. rest() fades it out and keeps its place. tell(message) goes to all pages.

    page is a name of an open page, a new one for each. A computer is there as long as its socket is open: browsers slow down the
    timers of a tab in the background, but they always answer a ping. The socket of a phone stays open while it sleeps, so a
    phone has to say here() again and again.
    """

    def __init__(self, plays, rest, folder, tell):
        self._plays, self._rest, self._tell = plays, rest, tell
        self._file = folder / "keep-playing"
        self._pages, self._now = {}, 0.0  # until when each of them counts
        self._lock, self._closed = threading.Lock(), threading.Event()
        threading.Thread(target=self._watch, daemon=True, name="listeners").start()

    @property
    def keep(self):
        """The music goes on when nobody is there."""
        return self._file.exists()

    def keep_playing(self, on):
        self._file.touch() if on else self._file.unlink(missing_ok=True)
        self._tell({"type": "keep", "on": bool(on)})

    def here(self, page, phone=False):
        """It has said something."""
        with self._lock:
            self._pages[page] = self._now + LOST_S if phone else FOREVER

    def gone(self, page, goodbye):
        """Its socket is closed. goodbye: by the page itself. That may also come a little later, on another way."""
        with self._lock:
            if page in self._pages:
                self._pages[page] = min(self._pages[page], self._now + (CLOSED_S if goodbye else LOST_S))

    def close(self):
        self._closed.set()

    def _alone(self, passed):
        # When all of Linux stood still, no page could say anything: such a time does not count
        with self._lock:
            self._now += min(passed, 1)
            self._pages = {page: until for page, until in self._pages.items() if until > self._now}
            return not self._pages

    def _watch(self):
        last = time.monotonic()
        while not self._closed.wait(0.25):
            now = time.monotonic()
            alone, last = self._alone(now - last), now
            try:
                if alone and not self.keep and self._plays():
                    logger.info("No page is open any more: the music fades out and waits.")
                    self._rest()
            except Exception as e:  # the DSP may be starting again
                logger.warning("no page is open, but the music does not stop: %s", e)
