# SPDX-License-Identifier: Apache-2.0
"""The host of one demo when the DSP or its service goes away, with a service that is made up."""
import json
import socketserver
import sys
import threading
import time
import types
import unittest
import unittest.mock
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
ARGV, sys.argv = sys.argv, sys.argv[:1]  # page_server.py takes a port from there
code = (HERE / "page_server.py").read_text()
exec(compile(code, "page_server.py", "exec"), page := {"__name__": "page", "__file__": str(HERE / "page_server.py")})
sys.argv = ARGV


class Service(socketserver.ThreadingTCPServer):
    allow_reuse_address = daemon_threads = True


class Client(socketserver.StreamRequestHandler):
    def handle(self):
        s = self.server
        while line := self.rfile.readline():
            req = json.loads(line)
            self.rfile.read(req["size"])
            if s.dead or s.breaks == req["op"]:
                s.breaks = None
                return
            answer, data = {"ok": True, "sound_off": True}, b""
            if s.gone and req["op"] != "load":
                answer = {"ok": False, "kind": "gone", "error": "gone"}
            elif req["op"] == "agree":
                s.asks = False
            elif req["op"] == "load" and s.asks:
                answer = {"ok": False, "kind": "ask", "error": "may I?"}
            elif req["op"] == "load":  # that brings it back
                s.gone = False
                s.loads += 1
                answer |= {"warnings": [], "params": {}}
            self.wfile.write(json.dumps({**answer, "size": len(data)}).encode() + b"\n" + data)


class Demo:
    title, program = "x", "beat.c"

    def __init__(self, host, log=print):
        self.times = None

    def start(self): pass
    def stop(self): pass
    def state(self, whole=False): return {"type": "x"}

    def rehearse(self, call):
        call(b"")
        return 5

    def loaded(self, times):
        self.times = times


class Comeback(unittest.TestCase):
    def setUp(self):
        page["stubs"]()
        sys.modules["arduino.app_utils"].Bridge = types.SimpleNamespace(notify=lambda *_: None)
        from embeddedandroid import dsp
        from embeddedandroid.dsp.demos import alone

        self.service = self.serve(0)
        dsp.HOST, dsp.PORT = "127.0.0.1", self.service.server_address[1]
        self.app = alone.Alone(Demo)
        time.sleep(1)

    def serve(self, port):
        s = Service(("127.0.0.1", port), Client)
        s.gone, s.dead, s.asks, s.breaks, s.loads = False, False, False, None, 0
        threading.Thread(target=s.serve_forever, daemon=True).start()
        self.addCleanup(s.server_close)
        return s

    def runs(self):
        """Somebody plays a round. As on a page, that is also how the App notices that the DSP is gone."""
        from embeddedandroid.dsp import DSPError

        loads = self.app._loads
        try:
            self.app.call(b"")
        except DSPError as e:
            self.app._lost(e, loads)
        return self.app._loaded is not None

    def test_the_dsp_starts_again(self):
        self.assertTrue(self.runs())
        self.service.gone = True
        self.assertFalse(self.runs())
        time.sleep(6)
        self.assertTrue(self.runs())
        self.app.stop()

    def test_one_connection_breaks(self):
        self.assertTrue(self.runs())
        self.assertEqual((self.service.loads, self.app.demo.times), (2, {"linux": 5, "dsp": 5}))  # Linux first, then the DSP
        self.service.breaks = "call"
        self.assertFalse(self.runs())
        time.sleep(6)
        self.assertTrue(self.runs())
        self.assertEqual(self.service.loads, 4)
        self.app.stop()

    def test_stopped_while_it_connects_again(self):
        """Nothing is loaded after that, and no connection stays open."""
        from embeddedandroid.dsp.demos import alone

        self.assertTrue(self.runs())
        made, link = [], alone._Link

        def slow(wait_s):
            made.append(link(wait_s))
            if len(made) == 3:
                self.app.close()
            return made[-1]

        self.app._loaded, before = None, self.service.loads
        with mock.patch.object(alone, "_Link", slow):
            self.app._again()
        self.assertEqual(self.service.loads, before)
        self.assertEqual([one._sock.fileno() for one in made], [-1] * 3)

    def test_an_old_failure_does_not_stop_the_new_program(self):
        from embeddedandroid.dsp import DSPError

        self.assertTrue(self.runs())
        self.app._lost(DSPError("The DSP service has stopped."), self.app._loads - 1)
        self.assertIsNotNone(self.app._loaded)
        self.app.stop()

    def test_agree_after_the_service_was_away(self):
        self.app._loaded = None
        self.service.asks, self.service.breaks = True, "agree"
        self.app._agree()
        time.sleep(0.5)
        self.assertFalse(self.runs())
        time.sleep(5)
        self.assertTrue(self.runs())
        self.app.stop()

    def test_two_agree_at_once(self):
        self.app._loaded = None
        self.service.asks = True
        pages = [threading.Thread(target=self.app._agree) for _ in range(3)]
        [p.start() for p in pages]
        [p.join() for p in pages]
        self.assertTrue(self.runs())
        self.assertFalse(self.app._agreed)
        self.app.stop()

    def test_a_display_that_comes_late(self):
        """It has to be prepared before the DSP is taken, or no app can play on it until the next start."""
        from embeddedandroid.dsp.demos import alone

        self.app._loaded = None
        self.service.asks = True
        with unittest.mock.patch.object(alone.display, "open_once", side_effect=lambda: self.assertTrue(self.service.asks)) as opened:
            self.app._agree()
        opened.assert_called_once()
        self.assertFalse(self.service.asks)
        self.app.stop()

    def test_a_picture_that_stands_still(self):
        """It is sent every second, or the microcontroller thinks that nobody is there."""
        from embeddedandroid.dsp.demos import alone

        with unittest.mock.patch.object(alone, "Bridge") as bridge:
            self.app.lamps(bytes(104))
            time.sleep(3.6)
            self.assertTrue(3 <= bridge.notify.call_count <= 5, bridge.notify.call_count)
        self.app.stop()

    def test_the_service_starts_again(self):
        self.assertTrue(self.runs())
        self.service.dead = True
        self.service.shutdown()
        self.service.server_close()
        time.sleep(2)
        self.assertFalse(self.runs())
        self.serve(self.service.server_address[1])
        time.sleep(9)
        self.assertTrue(self.runs())
        self.app.stop()


if __name__ == "__main__":
    unittest.main()
