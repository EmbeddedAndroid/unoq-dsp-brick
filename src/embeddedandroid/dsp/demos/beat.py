# SPDX-License-Identifier: Apache-2.0
"""Beat the Board: rock, paper, scissors against the DSP, that learns how you play. beat.c is the part on the DSP."""
import os
import struct
import threading

MOVES = ("rock", "paper", "scissors")
NEW, PLAY = 0, 1
ASK, ANSWER = struct.Struct("<2i32s"), struct.Struct("<3I4i3f4i16s32s104s104s")  # struct ask and struct answer in beat.c
SHOW_SECONDS = 1.6
AFTER = ("After rock", "After paper", "After scissors", "After a tie", "After a win", "After a loss", "")
WHAT = ("take rock", "take paper", "take scissors", "stay with the same move", "take what beats your last move", "take what your last move beats")


def habit(after, what, times, of):
    """What the DSP has noticed, in words. None if luck could do the same."""
    if not of:
        return None
    first = AFTER[after] + " you" if AFTER[after] else "You"
    return f"{first} {'always' if times == of else 'often'} {WHAT[what]}: {times} of {of} times."


class Demo:
    """host has call(bytes) for the DSP, tell(message) for the pages and lamps(bytes) for the LEDs."""

    title, program = "Beat the Board", "beat.c"

    def __init__(self, host, log=print):
        self.host, self.log, self.lock = host, log, threading.RLock()
        self.now, self.past, self.score, self.last, self.times = None, "", [0, 0, 0], None, {}
        self.led, self.timer = b"", None

    def start(self):
        pass

    def stop(self):
        if self.timer:
            self.timer.cancel()

    def rehearse(self, call):
        """How long one round takes, the middle of 101 made up ones."""
        call(ASK.pack(NEW, 0, os.urandom(32)))
        us = sorted(ANSWER.unpack(call(ASK.pack(PLAY, os.urandom(1)[0] % 3, os.urandom(32))))[2] for _ in range(101))
        return us[50]

    def loaded(self, times):
        self.times = times
        self.new()

    def _ask(self, what, move=0):
        v = ANSWER.unpack(self.host.call(ASK.pack(what, move, os.urandom(32))))
        keys = ("rounds", "hits", "us", "you", "board", "guess", "result")
        return {**dict(zip(keys, v)), "sure": v[7:10], "habit": habit(*v[10:14]), "salt": v[14].hex(), "lock": v[15].hex(), "show": v[16], "wait": v[17]}

    def new(self):
        with self.lock:
            self.now, self.past, self.score, self.last = self._ask(NEW), "", [0, 0, 0], None
            self._light(self.now["wait"])
            self.host.tell(self.state(True))

    def play(self, move, lock):
        """A page has to name the lock that it shows. So a tap counts only if the move of the board was locked before it."""
        with self.lock:
            if not self.now or lock != self.now["lock"] or type(move) is not int or move not in range(3):
                return
            before, self.now = self.now["lock"], self._ask(PLAY, move)
            now = self.now
            self.past = (self.past + "01"[now["guess"] == move])[-1000:]
            self.score[now["result"]] += 1
            self.last = {"you": move, "board": now["board"], "guess": now["guess"], "result": now["result"], "salt": now["salt"], "lock": before}
            self._light(now["show"])
            self.host.tell(self.state())
            self.timer = threading.Timer(SHOW_SECONDS, self._lock_again, (now,))
            self.timer.daemon = True
            self.timer.start()

    def _lock_again(self, of):
        with self.lock:
            if of is self.now:  # else there is a newer round
                self._light(of["wait"])

    def _light(self, led):
        self.led = led
        self.host.lamps(led)
        self.host.tell({"type": "lamps", "led": "".join(map(str, led))})

    def state(self, whole=False):
        with self.lock:
            m = {"type": "beat", "last": self.last, "score": self.score, "times": self.times, "rounds": 0, "hits": 0, "lock": "", "habit": None}
            if self.now:
                m |= {k: self.now[k] for k in ("rounds", "hits", "lock", "habit")}
            m["past"] = self.past if whole else self.past[-1:]
            m["whole"] = whole
            if whole:
                m["led"] = "".join(map(str, self.led))
            return m

    def ask(self, m):
        if m.get("do") == "beat_play":
            self.play(m.get("move"), m.get("lock"))
        elif m.get("do") == "beat_new":
            self.new()
