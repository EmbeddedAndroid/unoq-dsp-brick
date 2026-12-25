import struct

from arduino.app_bricks.web_ui import WebUI
from arduino.app_utils import App
from embeddedandroid.dsp import DSP

GUESS = -1
CLOSE_ENOUGH = 0.35  # smaller is stricter

code = DSP().load("dsp/gesture.c")
names = []  # what the user calls the shapes, at most 8


def ask_dsp(teach, points):
    """What process() in gesture.c returns. Nothing if the drawing is too short."""
    return code.call(struct.pack("2i", teach, len(points)) + b"".join(struct.pack("2f", *p) for p in points))


def teach(drawing: dict):
    name = drawing["name"].strip()[:20]
    known = names if name in names else names + [name]
    if not name or len(known) > 8:
        return {"text": "Give it a name." if not name else "Eight names are all it can learn."}
    if not ask_dsp(known.index(name), drawing["points"]):
        return {"text": "That was too short."}
    names[:] = known
    return {"text": f"Learned another '{name}'.", "names": names}


def guess(drawing: dict):
    answer = ask_dsp(GUESS, drawing["points"])
    if not names or not answer:
        return {"text": "Teach it something first." if not names else "That was too short."}
    scores = struct.unpack("8f", answer)
    best = min(range(len(names)), key=lambda i: scores[i])
    found = scores[best] < CLOSE_ENOUGH
    return {"text": f"This is '{names[best]}'." if found else "I do not know this one.",
            "scores": {name: round(scores[i], 2) for i, name in enumerate(names)}}


ui = WebUI()
ui.expose_api("POST", "/teach", teach)
ui.expose_api("POST", "/guess", guess)

App.run()
