#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Take the pictures of the READMEs again: python3 docs/pictures.py http://BOARD:7000/ OUT [NAME...]

DSP Studio has to run there, and nobody else may use it meanwhile. It takes about four minutes. Needs Playwright with Chromium, and Pillow.
"""
import io
import math
import struct
import sys
import tempfile
import time
import urllib.request
import wave
from pathlib import Path

from PIL import Image, ImageDraw
from playwright.sync_api import sync_playwright

URL, OUT, ONLY = sys.argv[1], Path(sys.argv[2]), sys.argv[3:]
WIDE, STEP, PHONE = (1280, 800), (1000, 580), (390, 780)

# This stands in the README of the app
RINGS = """#include <unoq_play.h>
float light(float x, float y, float t)
{
	return sinf(hypotf(x - 6, y - 3.5) - 4 * t);
}
"""


def card(im, phone=False):
    """The same card for each picture: 650 points wide at twice the size, the same margin, the same corners."""
    width, pad, corner = (560, 0, 44) if phone else (1300, 56, 28)
    im = im.resize((width - 2 * pad, round(im.height * (width - 2 * pad) / im.width)), Image.LANCZOS)
    whole = Image.new("RGBA", (width, im.height + 2 * pad), (13, 12, 11, 255))
    whole.paste(im, (pad, pad))
    mask = Image.new("L", (whole.width * 4, whole.height * 4), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, mask.width - 1, mask.height - 1), corner * 4, fill=255)
    whole.putalpha(mask.resize(whole.size, Image.LANCZOS))
    return whole


class Studio:
    def __init__(self, browser):
        self.browser, self.page = browser, None

    def open(self, demo, size=STEP, world=None, phone=False):
        """A new browser that has seen nothing, on this demo."""
        if self.page:
            self.page.context.close()
        self.page = self.browser.new_context(viewport=dict(zip(("width", "height"), size)), color_scheme="dark", locale="en-US", has_touch=phone, is_mobile=phone,
                                             device_scale_factor=2).new_page()
        self.page.goto(URL)
        self.page.wait_for_function("document.querySelector('#demos') || document.querySelector('#new')")
        if self.page.locator("#demos").count():
            self.page.locator("#demos").click()
        self.page.wait_for_selector("#new")
        self.page.wait_for_timeout(700)
        if demo != "home":
            self.page.locator(f"[data-demo={demo}]" + (f"[data-world={world}]" if world else "")).click()
            self.page.wait_for_selector("#demos", timeout=20000)
            self.page.wait_for_function("!document.querySelector('#goes')", timeout=20000)
            self.page.wait_for_timeout(1500)
            ask = self.page.locator("#ask")
            if ask.count() and ask.is_visible():
                ask.locator("#yes, #start").first.click()
                self.page.wait_for_function("document.querySelector('#ask').hidden", timeout=30000)
                self.page.wait_for_timeout(1500)
        return self.page

    def shot(self, name, clip=None):
        """clip: x, y, width, height."""
        if ONLY and not any(name.startswith(n) for n in ONLY):
            return
        self.page.evaluate("document.fonts.ready")
        got = self.page.screenshot(**({"clip": dict(zip(("x", "y", "width", "height"), clip))} if clip else {}))
        card(Image.open(io.BytesIO(got)).convert("RGB"), phone=self.page.viewport_size["width"] < 500).save(OUT / f"shot-{name}.webp", quality=88, method=6)
        print(name, (OUT / f"shot-{name}.webp").stat().st_size // 1024, "KB", flush=True)


def tune(path):
    """Eight bars of a tune of our own, so that no title of somebody else is in a picture."""
    with wave.open(str(path), "wb") as w:
        w.setparams((1, 2, 48000, 0, "NONE", ""))
        for i in range(48000 * 16):
            t = i / 48000
            beat, note = t * 2 % 1, (220, 262, 330, 392)[int(t * 2) % 4]
            v = 0.5 * math.sin(2 * math.pi * 55 * beat ** 0.7 * 2) * math.exp(-9 * beat) + 0.2 * math.sin(2 * math.pi * note * t) * math.exp(-4 * (t * 4 % 1))
            w.writeframesraw(struct.pack("<h", int(v * 30000)))


def mixer(s):
    p = s.open("mixer", WIDE)
    p.locator("#mix").click()
    p.wait_for_timeout(9000)
    p.locator("#mix").click()
    p.wait_for_function("/bass/i.test(document.querySelector('#box').innerText.split('Add your music')[0]) && +getComputedStyle(document.querySelector('#mix')).getPropertyValue('--done') > 0.45", timeout=60000)
    lamps, mix = p.locator("#lamps").bounding_box(), p.locator("#mix").bounding_box()
    s.shot("mixer", clip=(mix["x"] + mix["width"] / 2 - 318, lamps["y"] - 2, 636, mix["y"] + mix["height"] + 60 - lamps["y"]))
    with tempfile.TemporaryDirectory() as d:
        tune(Path(d, "My first track.wav"))
        p.locator("input[type=file]").first.set_input_files(str(Path(d, "My first track.wav")))
        p.wait_for_function("/My first track/.test(document.body.innerText)", timeout=60000)
        p.wait_for_timeout(9000)
    p.evaluate("document.querySelector('#music').scrollLeft = 0")
    b = p.locator("#music").bounding_box()
    s.shot("mixer-own", clip=(b["x"], b["y"] - 1, 596, b["height"]))
    s.open("mixer", PHONE, phone=True).locator("#mix").click()
    s.page.wait_for_timeout(9000)
    s.shot("phone")


def beat(s):
    p = s.open("beat", (760, 700))
    p.wait_for_function("document.querySelector('.lock').textContent.length > 8")
    p.wait_for_timeout(1500)
    p.locator("[data-move='1']").click()
    p.wait_for_function("document.querySelector('.beat .score').innerText.match(/[1-9]/)")
    p.wait_for_timeout(600)
    lamps, moves = p.locator("canvas.lamps").bounding_box(), p.locator(".moves").bounding_box()
    s.shot("beat", clip=(36, lamps["y"], 688, moves["y"] + moves["height"] + 4 - lamps["y"]))
    for i in range(34):  # somebody with a habit
        p.keyboard.press("rps"[(i + (i % 7 == 0)) % 3])
        p.wait_for_timeout(1500)
    p.set_viewport_size({"width": 760, "height": 1100})
    p.wait_for_timeout(700)
    first, last = p.locator(".reads").bounding_box(), p.locator(".learned").bounding_box()
    s.shot("beat-learned", clip=(18, first["y"], 724, last["y"] + last["height"] - first["y"] + 4))


def led(s):
    p = s.open("play", (900, 700), world="drum")
    skin, whole = p.locator("#skin").bounding_box(), p.locator("#whole").bounding_box()
    p.mouse.click(skin["x"] + skin["width"] * 0.5, skin["y"] + skin["height"] * 0.44)
    p.wait_for_timeout(110)
    top = p.locator("#say").bounding_box()["y"]
    s.shot("led", clip=(20, top, 860, max(whole["y"] + whole["height"], skin["y"] + skin["height"] + 78) - top))
    p = s.open("play", STEP, world="drum")
    p.locator("#whole").click()
    p.locator(".cm-content").click()
    p.keyboard.press("Control+a")
    p.keyboard.insert_text(RINGS)
    p.wait_for_timeout(4000)
    skin = p.locator("#skin").bounding_box()
    p.evaluate("document.querySelector('#sign').style.visibility = 'hidden'")
    s.shot("own", clip=(24, 64, 952, skin["y"] + skin["height"] - 60))


with sync_playwright() as player:
    studio = Studio(player.chromium.launch())
    OUT.mkdir(parents=True, exist_ok=True)
    for _ in range(30):  # the app may just be starting
        try:
            urllib.request.urlopen(URL, timeout=3)
            break
        except OSError:
            time.sleep(2)
    for demo, names in (mixer, ("mixer", "phone")), (beat, "beat"), (led, ("led", "own")):
        if not ONLY or any(n.startswith(names) for n in ONLY):
            demo(studio)
