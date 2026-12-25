# SPDX-License-Identifier: Apache-2.0
"""The mixer as an app: its page on port 7000, its sound on the monitor of the board, its beat on the LEDs."""

import logging
import os
import threading
import time

from arduino.app_utils import brick

from ... import APP, DSPError, _farewell, _Link, display
from ... import logger as console
from . import CONTROLS, DECK, Decks
from .library import given
from .web import Pages

logger = logging.getLogger("embeddedandroid.dsp")
logger.handlers, logger.propagate = console.handlers, False  # what App Lab shows
logger.setLevel(logging.INFO)
LAMPS = 32 + 8 + 2 * DECK.size + 4 * len(CONTROLS) + 48  # in what Pages.show() gets
LED_PERIOD = 1 / 30


@brick
class Mixer:
    """Two decks and a mixer on the DSP, with a page for them.

        from arduino.app_utils import App
        from embeddedandroid.dsp.demos.decks.app import Mixer

        Mixer()
        App.run()
    """

    def __init__(self, folder=None):
        from arduino.app_bricks.web_ui import WebUI
        from arduino.app_utils import Bridge

        self._folder = folder or APP / "music"
        self._ui = WebUI(assets_dir_path=os.path.join(os.path.dirname(__file__), "page"))
        self._pages = Pages(self._ui.app)
        self._pages.extra = self._message
        self._link, self._lock, self._closed = _Link(), threading.Lock(), threading.Event()
        self._picture, self._bridge = b"", Bridge
        display.open_once()  # before the DSP is taken: afterwards nobody can set up the monitor for sound
        self._always = APP / "do-not-ask"  # somebody has said yes for each start
        if self._always.exists():
            try:
                self._link.ask("agree")
            except DSPError as e:
                logger.warning("%s", e)
        threading.Thread(target=self._begin, daemon=True, name="decks begin").start()
        threading.Thread(target=self._lamps, daemon=True, name="LED matrix").start()

    def _begin(self):
        with self._lock:
            if self._pages.decks or self._closed.is_set():
                return
            self._pages.begins("dsp")
            try:
                self._link.ask("hello")
            except DSPError as e:
                if e.kind != "ask":
                    logger.error("%s", e)
                    self._pages.ask(text=str(e))
                else:
                    logger.info("The DSP is still handling the headphone output of your board. Open the page of this App and allow it to use the DSP.")
                    self._pages.ask()
                return
            sound = bool(display.takes_sound())
            if sound:
                try:
                    self._link.ask("display", loud=1)  # the service holds the limit for headphones
                except DSPError as e:
                    logger.warning("No sound on the monitor: %s", e)
                    sound = False
            try:
                decks = Decks(_Link, self._folder, self._pages.tell, self._show, given(), sound, self._pages.begins)
            except (DSPError, OSError) as e:
                logger.error("%s", e)
                self._pages.ask(text=str(e))
                return
            self._pages.show_decks(decks)
            logger.info("The mixer is running. Audio output: %s.", "the monitor and the page" if sound else "the page")

    def _message(self, message):
        """What is not for the decks. True: done."""
        if message["do"] != "decks_agree":
            return False
        if message.get("always"):
            self._always.touch()
        with self._lock:
            if self._pages.decks:
                return True
            self._pages.begins("dsp")  # the question is answered, for all pages
            display.open_once()
            try:
                self._link.ask("agree")
            except DSPError as e:
                self._pages.ask(text=str(e))
                return True
        self._begin()
        return True

    def _show(self, state, sound):
        self._picture = state[LAMPS : LAMPS + 104]
        self._pages.show(state, sound)

    def _lamps(self):
        last, trouble = None, ""
        while not self._closed.wait(LED_PERIOD):
            if not self._picture or self._picture == last:
                continue
            last = self._picture
            try:
                self._bridge.notify("draw", last)
                trouble = ""
            except Exception as e:
                if repr(e) != trouble:
                    logger.warning("The LED matrix receives no frames: %r. The page works without it.", e)
                trouble = repr(e)
                time.sleep(2)

    def stop(self):
        """Called by the App framework, before the web server stops."""
        self._closed.set()
        off = False
        try:
            off = self._link.ask("usage", patience=0.5)[0]["sound_off"]
        except DSPError:
            pass
        words = _farewell(off)
        self._pages.tell({"type": "decks_bye", "text": words})
        decks = self._pages.decks
        if decks:
            decks.fade()
            decks.close()
        time.sleep(0.1)
        self._link.close()
        logger.info(words)
