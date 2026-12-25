# SPDX-License-Identifier: Apache-2.0
"""What the pages of the mixer talk to: a WebSocket, and HTTP for files."""

import asyncio
import collections
import ipaddress
import json
import logging
import re
import secrets

from fastapi import HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, Response
from starlette.requests import ClientDisconnect

from .library import FILE_MAX, Refused

logger = logging.getLogger("embeddedandroid.dsp")
FRAMES_WAIT = 25  # half a second. A page that is slower misses some


def same_origin(headers):
    """Another web site that is open in the same browser must not get in here."""
    origin, host = headers.get("origin", ""), headers.get("host", "")
    if not origin or not host:
        return False
    name = host.rsplit(":", 1)[0].strip("[]")
    try:
        ipaddress.ip_address(name)
    except ValueError:
        if name != "localhost" and "." in name and not name.endswith(".local"):
            return False
    return re.sub(r"^https?://", "", origin) == host


class _Client:
    def __init__(self, phone):
        self.phone = phone  # it has to say again and again that it is there
        self.name, self.goodbye = secrets.token_hex(8), False
        self.loop, self.wake = asyncio.get_running_loop(), asyncio.Event()
        self.listens = True  # it gets the sound too
        self.looks = True  # else it is a tab behind another one, and gets no pictures
        self.said, self.frames = collections.deque(maxlen=400), collections.deque(maxlen=FRAMES_WAIT)

    def rouse(self):
        try:
            self.loop.call_soon_threadsafe(self.wake.set)
        except RuntimeError:  # its loop has ended
            pass


class Pages:
    """All open pages show the same mixer. decks: a Decks, set after both exist."""

    def __init__(self, app):
        self.clients, self.decks, self.asks, self.extra = set(), None, None, lambda message: False
        app.add_api_websocket_route("/decks", self._page)
        app.add_api_route("/decks/bye/{name}", self._bye, methods=["POST"])
        app.add_api_route("/decks/upload", self._upload, methods=["POST"])
        app.add_api_route("/decks/wave/{ident}", self._wave)
        app.add_api_route("/decks/recordings/{name}", self._recording)

    def ask(self, **more):
        """The mixer cannot start before somebody says yes, or not at all: also for the pages that open later."""
        self.asks = {"type": "decks_ask", **more}
        self.tell(self.asks)

    def begins(self, step):
        """What the board does before the mixer is there: "dsp", "compile", "music". The pages show it, also those that open meanwhile."""
        self.asks = {"type": "decks_begins", "step": step}
        self.tell(self.asks)

    def tell(self, message):
        for client in list(self.clients):
            client.said.append(message)
            client.rouse()

    def show(self, state, sound):
        whole = state + sound
        for client in list(self.clients):
            if client.looks or client.listens:
                client.frames.append(whole if client.listens else state)
                client.rouse()

    async def _page(self, ws: WebSocket):
        await ws.accept()
        if not same_origin(ws.headers):
            return await ws.close(1008, "Open this page with the address of the board, or with its name and .local")
        client = _Client("phone" in ws.query_params)
        sender = asyncio.create_task(self._send(ws, client))
        client.said.append({"type": "decks_you", "name": client.name})
        try:
            self._here(client)
            self._gone(ws.query_params.get("was", ""))  # the same page after a lost connection: its old name counts no more
            self.clients.add(client)
            if not self.decks and (asks := self.asks):  # with neither it is just starting
                client.said.append(asks)
            if self.decks:  # looked at once more: it may have come meanwhile
                client.said.append(self.decks.hello())
            client.wake.set()
            while True:
                text = await ws.receive_text()
                if len(text) > 4096:
                    break
                try:
                    message = json.loads(text)
                    message["do"]
                except (KeyError, TypeError, ValueError):
                    continue
                if message["do"] == "bye":  # closed or loaded again
                    client.goodbye = True
                    break
                self._here(client)
                if message["do"] == "here":
                    continue
                if message["do"] == "decks_look":
                    client.looks = bool(message.get("on"))
                    continue
                if message["do"] == "decks_listen":
                    client.listens = bool(message.get("on"))
                    continue
                await asyncio.get_running_loop().run_in_executor(None, self._do, message)
        except WebSocketDisconnect as e:
            client.goodbye |= e.code in (1000, 1001)  # said by the browser. A lost connection has another number
        except (RuntimeError, KeyError):
            pass
        finally:
            self.clients.discard(client)
            sender.cancel()
            if self.decks:
                self.decks.listeners.gone(client.name, client.goodbye)

    async def _bye(self, request: Request, name: str):
        """The goodbye once more, as a beacon: Safari throws away what a page that closes puts into its socket."""
        if same_origin(request.headers):
            self._gone(name)
        return Response(status_code=204)

    def _gone(self, name):
        for client in list(self.clients):
            if client.name == name:
                client.goodbye = True
        if self.decks:
            self.decks.listeners.gone(name, True)  # its socket may have ended before

    def _here(self, client):
        if self.decks and not client.goodbye:  # what it has sent before that may still come in
            self.decks.listeners.here(client.name, client.phone)

    def show_decks(self, decks):
        """The mixer is there now, perhaps after a page that has asked for it."""
        self.decks, self.asks = decks, None
        for client in list(self.clients):
            self._here(client)
        self.tell(decks.hello())

    def _do(self, message):
        try:
            if not self.extra(message) and self.decks:
                self.decks.message(message)
        except Exception as e:  # the DSP may be starting again
            logger.warning("%s: %s", message["do"], e)
            self.tell({"type": "decks_note", "text": str(e)})

    @staticmethod
    async def _send(ws, client):
        try:
            while True:
                await client.wake.wait()
                client.wake.clear()
                while client.said:
                    await ws.send_text(json.dumps(client.said.popleft()))
                while client.frames:
                    await ws.send_bytes(client.frames.popleft())
        except (WebSocketDisconnect, RuntimeError):
            pass

    async def _upload(self, request: Request, name: str):
        if not self.decks or not same_origin(request.headers):
            raise HTTPException(403, "Open this page with the address of the board.")
        library, size, part, length, loop = self.decks.library, 0, None, 0, asyncio.get_running_loop()
        try:
            length = request.headers.get("content-length", "")
            length = int(length) if length.isdecimal() and len(length) < 16 else 0
            if not length:
                raise Refused("This file is empty.")
            if length > FILE_MAX:
                raise Refused("This file is too large. The limit is 200 MB.")
            if length > library.room():
                raise Refused("There is not enough storage for this file. Remove a track first.")
            part = library.adding(name)
            file, last = open(part, "wb"), None
            library.coming += length
            try:
                async for piece in request.stream():
                    size += len(piece)
                    if size > length:
                        raise Refused("The file is larger than expected. Upload it again.")
                    last = loop.run_in_executor(None, file.write, piece)
                    await asyncio.shield(last)
            finally:
                library.coming -= length
                if last:  # when the upload breaks off, a thread may still write
                    await asyncio.wait([last])
                file.close()
            if size < length:
                raise Refused("The upload was interrupted. Try again.")
            whole, part = part, None  # add() looks after it from here on
            track = await asyncio.shield(loop.run_in_executor(None, library.add, whole, name))
            return {"track": track["id"], "more": library.more()}
        except Refused as e:
            raise HTTPException(400, str(e)) from None
        except ClientDisconnect:
            raise HTTPException(400, "The connection was lost during the upload.") from None
        except OSError as e:
            logger.warning("upload: %s", e)
            raise HTTPException(400, "The board could not store this file. The storage may be full.") from None
        finally:
            if part and part.exists():
                part.unlink()

    def _wave(self, ident: str):
        file = self.decks and self.decks.library.wave(ident)
        if not file:
            raise HTTPException(404)
        return FileResponse(file, media_type="application/octet-stream", headers={"Cache-Control": "max-age=31536000"})

    def _recording(self, name: str):
        file = self.decks and self.decks.recordings / name
        if not file or not re.fullmatch(r"mix-[\d-]+\.wav", name) or not file.is_file():
            raise HTTPException(404)
        return FileResponse(file, media_type="audio/wav", filename=name)
