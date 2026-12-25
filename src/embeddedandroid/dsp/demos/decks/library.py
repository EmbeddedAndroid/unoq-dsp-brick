# SPDX-License-Identifier: Apache-2.0
"""The music on the board: files, what is known about them, and their sound ready to play."""

import hashlib
import itertools
import json
import logging
import os
import queue
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

logger = logging.getLogger("embeddedandroid.dsp")
HERE = Path(__file__).parent
KINDS = ".mp3", ".wav", ".flac", ".ogg", ".oga", ".opus", ".m4a", ".mp4", ".aac"
FILE_MAX, SECONDS_MAX = 200 * 1024 * 1024, 660
KEEP_FREE = 500 * 1024 * 1024  # of the disk, for everything else on the board
SOUND_MAX = 900 * 1024 * 1024  # decoded tracks: 11 MB for a minute
ABOUT = 8 * 1024 * 1024  # a usual track, to say for how many more there is room


class Refused(Exception):
    """The text is for the user."""


def _run(*args):
    """A process with low priority: music that plays goes first."""
    done = subprocess.run([sys.executable, *map(str, args)], capture_output=True, text=True, timeout=300, preexec_fn=lambda: os.nice(10))
    if done.returncode == 3:
        raise Refused(done.stderr.strip())
    if done.returncode:
        logger.error("%s ended with %s: %s", Path(args[0]).name, done.returncode, done.stderr[-500:])
        raise Refused("This file cannot be read.")


def given():
    """The tracks that come with the app."""
    folder = HERE / "music"
    try:
        return [{**one, "from": str(folder / one["file"])} for one in json.loads((folder / "tracks.json").read_text())]
    except OSError:
        return []


class Library:
    """tell(track) is called whenever something about a track changes."""

    def __init__(self, folder, given=None, tell=lambda track: None):
        self.folder, self.tell = Path(folder), tell
        self.sound = self.folder / "sound"
        self.sound.mkdir(parents=True, exist_ok=True)
        for left in (*self.folder.glob("*.part"), *self.sound.glob("*.part*")):  # the board lost power in the middle
            left.unlink()
        self.lock, self.work = threading.RLock(), queue.PriorityQueue()
        self.few = threading.Semaphore(6)  # so many tracks are read at once for the decks
        self.doing = set()  # tracks that a process reads now
        self.used = set()  # tracks that are on a deck
        self.coming = 0  # bytes of the files that are on their way
        self.tracks = {}
        self._numbers = itertools.count(1)  # several threads take one
        for file in sorted(self.folder.glob("*.json")):
            try:
                track = json.loads(file.read_text())
                track.pop("wrong", None)  # another try: perhaps the board was only full
                if (self.folder / track["file"]).is_file():
                    self.tracks[track["id"]] = track
            except (ValueError, KeyError):
                file.unlink()  # its music is still there and is read again below
        known = {t["file"] for t in self.tracks.values()}
        for file in sorted(self.folder.iterdir()):
            if file.suffix.lower() in KINDS and file.name not in known:
                self._new(file.stem, file.name, file.stem, "")
        for one in given or ():
            if one["id"] not in self.tracks and not (self.folder / f"{one['id']}.gone").exists():
                self._given(one)
        order = [one["id"] for one in given or ()]  # ours as we list them, then the others as they came
        self.tracks = dict(sorted(self.tracks.items(), key=lambda t: (order.index(t[0]) if t[0] in order else len(order), t[1].get("added", 0))))
        threading.Thread(target=self._worker, daemon=True, name="music").start()
        for track in self.tracks.values():
            if "bpm" not in track:
                self._later(5, track["id"])

    def _given(self, one):
        """A track that comes with the app. It stays where it is."""
        source = Path(one["from"])
        track = {**{k: v for k, v in one.items() if k != "from"}, "file": f"{one['id']}{source.suffix}", "given": True}
        (self.folder / track["file"]).unlink(missing_ok=True)
        (self.folder / track["file"]).symlink_to(source)
        shutil.copy(source.with_suffix(".wave"), self.folder / f"{one['id']}.wave")
        self.tracks[one["id"]] = track
        self._save(track)

    def _new(self, ident, file, name, by):
        track = self.tracks[ident] = {"id": ident, "file": file, "name": name[:80], "by": by[:80], "cues": [None] * 4, "added": time.time()}
        self._save(track)
        return track

    def _save(self, track):
        part = self.folder / f"{track['id']}.part"
        part.write_text(json.dumps(track))
        part.replace(self.folder / f"{track['id']}.json")

    def all(self):
        with self.lock:
            return list(self.tracks.values())

    def change(self, ident, **what):
        with self.lock:
            track = self.tracks.get(ident)
            if track is None:  # it was removed meanwhile
                return
            track.update(what)
            self._save(track)
        self.tell(track)

    def room(self):
        """Bytes that music may still take."""
        spare = sum(size for _, size, _, ident in self._sounds() if ident not in self.used)  # it can be decoded again
        return max(self.free() + spare - KEEP_FREE - self.coming, 0)

    def free(self):
        return shutil.disk_usage(self.folder).free

    def _sounds(self):
        """All decoded tracks: when they were last used, size, file, track."""
        found = []
        for file in self.sound.glob("*.pcm"):
            try:
                facts = file.stat()
                found.append((facts.st_mtime, facts.st_size, file, file.name.removesuffix(".pcm").removesuffix(".part")))
            except FileNotFoundError:  # gone in this moment
                pass
        return sorted(found, key=lambda f: f[0])

    def more(self):
        return self.room() // ABOUT

    def adding(self, name):
        """A place for a new file. add() takes it from there."""
        if Path(name).suffix.lower() not in KINDS:
            raise Refused(f"{Path(name).name[:60]} is not a supported audio file. Use MP3, WAV, FLAC, OGG or M4A.")
        if self.room() <= 0:
            raise Refused("There is not enough storage. Remove a track first.")
        return self.folder / f"new{next(self._numbers)}-{os.getpid()}.part"

    def add(self, part, name):
        """Takes a file that has arrived. Returns the track; tempo and waveform come later."""
        try:
            return self._add(part, name)
        finally:
            part.unlink(missing_ok=True)

    def _add(self, part, name):
        digest = hashlib.sha256()
        with open(part, "rb") as file:
            while piece := file.read(1 << 20):
                digest.update(piece)
        ident, name = digest.hexdigest()[:16], Path(name)
        with self.lock:
            if ident in self.tracks:
                return self.tracks[ident]
            file = f"{ident}{name.suffix.lower()}"
            part.replace(self.folder / file)
            track = self._new(ident, file, name.stem, "yours")
        self._later(1, ident)
        self.tell(track)
        return track

    def remove(self, ident):
        with self.lock:
            if ident in self.used:
                raise Refused("This track is loaded on a deck. Load another one there first.")
            track = self.tracks.pop(ident)
            if track.get("given"):
                (self.folder / f"{ident}.gone").touch()
            for file in (self.folder / track["file"], self.folder / f"{ident}.json", self.folder / f"{ident}.wave", self.sound / f"{ident}.pcm"):
                file.unlink(missing_ok=True)

    def wave(self, ident):
        file = self.folder / f"{ident}.wave"
        return file if ident in self.tracks and file.is_file() else None

    def need(self, ident):
        """The sound of this track is wanted now."""
        def read():  # not in the queue: somebody may press Play now
            with self.few:
                self._read(ident)
                if ident in self.tracks and self.ready(ident):
                    self.tell(self.tracks[ident])  # also after a try that went wrong

        threading.Thread(target=read, daemon=True, name="music now").start()

    def ready(self, ident):
        """The file with the decoded sound, or None. It may still grow: see whole()."""
        whole, part = self.sound / f"{ident}.pcm", self.sound / f"{ident}.part.pcm"
        return whole if whole.is_file() else part if part.is_file() else None

    def _later(self, turn, ident):
        self.work.put((turn, next(self._numbers), ident))

    def _worker(self):
        while True:
            self._read(self.work.get()[2])

    def _read(self, ident):
        with self.lock:
            track = self.tracks.get(ident)
            if track is None or "wrong" in track or ident in self.doing:
                return
            self.doing.add(ident)
        try:
            wrong = None
            try:
                self._prepare(track)
            except Refused as e:
                wrong = str(e)
            except Exception as e:  # nothing may end this thread: it reads all the others too
                logger.error("%s: %r", track["name"], e)
                wrong = "This file cannot be read."
            if wrong:
                for left in self.sound.glob(f"{ident}.part*"):
                    left.unlink(missing_ok=True)
                if "samples" in track:  # it was good before, so this may pass: the next try is free
                    if ident in self.tracks:
                        self.tell({**track, "wrong": wrong})
                    return
                try:
                    self.change(ident, wrong=wrong)
                except OSError as e:
                    logger.error("%s: %s", track["name"], e)
        finally:
            with self.lock:
                self.doing.discard(ident)
                if ident not in self.tracks:  # removed meanwhile
                    for left in (self.folder / f"{ident}.wave", *self.sound.glob(f"{ident}.*")):
                        left.unlink(missing_ok=True)

    def _prepare(self, track):
        ident = track["id"]
        whole, part = self.sound / f"{ident}.pcm", self.sound / f"{ident}.part.pcm"
        if whole.is_file():
            whole.touch()
        elif self.ready_for(track):
            _run(HERE / "decode.py", self.folder / track["file"], part, SECONDS_MAX)
            part.replace(whole)
        if "bpm" in track and self.wave(ident):
            return
        _run(HERE / "analyse.py", whole, self.sound / f"{ident}.part")
        facts = json.loads((self.sound / f"{ident}.part.json").read_text())
        (self.sound / f"{ident}.part.json").unlink()
        (self.sound / f"{ident}.part.wave").replace(self.folder / f"{ident}.wave")
        if not any(c is not None for c in track["cues"]):
            facts["cues"] = [max(facts["first"], 0), facts["full"], None, None]
        self.change(ident, **facts)

    def ready_for(self, track):
        """Makes room for one more decoded track. The oldest ones that nobody plays go."""
        while True:
            sounds = self._sounds()
            with self.lock:
                keep = self.used | self.doing
            files = [file for _, _, file, ident in sounds if ident not in keep]
            if sum(size for _, size, _, _ in sounds) < SOUND_MAX - 130 * 1024 * 1024 and self.free() > KEEP_FREE // 2:
                return True
            if not files:
                if self.free() > 150 * 1024 * 1024:
                    return True
                raise Refused("There is not enough storage. Remove a track first.")
            files[0].unlink(missing_ok=True)
