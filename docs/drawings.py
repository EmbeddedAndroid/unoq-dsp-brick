#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""The drawings of the READMEs and of the first page: python3 docs/drawings.py. Needs fontTools with brotli.

All of them are lamps on the grid of the LED matrix. One lamp is orange, as in the logo: that is now. The files with "-light" are for white pages.
"""
import math
from pathlib import Path

from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTFont
from fontTools.varLib.instancer import instantiateVariableFont

ROOT = Path(__file__).resolve().parent.parent
FONT = ROOT / "src/embeddedandroid/dsp/page/vendor/recursive.woff2"
OUT = ROOT / "src/embeddedandroid/dsp/page/studio/art", ROOT / "examples/studio/assets"
# From a weak lamp to a bright one, the name, now, and how much a weak lamp fades
SETS = {"": (("#2458b8", "#3f83f6", "#79adff"), "#78a8ff", "#f3a93c", 0.45), "-light": (("#5b8fe8", "#2f6fe0", "#174fb8"), "#2463d6", "#e08a12", 0.72)}
WIDTH, COLS, PITCH, ROWS = 1300, 130, 10, 15
MID, LINE, GAP = 64, 7, 17  # the middle column, the row of the line, the room above and below a drawing


def ease(t):
    t = min(max(t, 0), 1)
    return t * t * (3 - 2 * t)


def mix(a, b, t):
    return "#" + "".join(f"{round(int(a[i:i + 2], 16) * (1 - t) + int(b[i:i + 2], 16) * t):02x}" for i in (1, 3, 5))


def colour(ramp, v):
    return mix(ramp[0], ramp[1], v * 2) if v < 0.5 else mix(ramp[1], ramp[2], v * 2 - 1)


def lamp(x, y, r, fill, opacity=1.0):
    # Not opacity: with it, a browser may draw each lamp into a picture of its own first. App Lab did, and its window could freeze
    if r < 0.4 or opacity < 0.03:
        return ""
    return f'<circle cx="{x:g}" cy="{y:g}" r="{round(r, 1):g}" fill="{fill}"' + (f' fill-opacity="{round(opacity, 2):g}"' if opacity < 0.99 else "") + "/>"


def save(name, height, body, *more):
    for folder in (*OUT, *more):
        folder.mkdir(parents=True, exist_ok=True)
        (folder / f"{name}.svg").write_text(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {WIDTH} {height}">{body}</svg>\n')


def title(text, size, fill, height, base, weight=650):
    """Outlines, so the font need not be there."""
    font = TTFont(FONT)
    font = instantiateVariableFont(font, {a.axisTag: weight if a.axisTag == "wght" else a.defaultValue for a in font["fvar"].axes})
    k, cmap, glyphs, widths = size / font["head"].unitsPerEm, font.getBestCmap(), font.getGlyphSet(), font["hmtx"]
    names = [cmap[ord(c)] for c in text]
    at, path = (WIDTH - sum(widths[n][0] * k + 1 for n in names)) / 2, ""
    for n in names:
        pen = SVGPathPen(glyphs, ntos=lambda v: f"{v:.1f}".rstrip("0").rstrip("."))
        glyphs[n].draw(TransformPen(pen, (k, 0, 0, -k, at, base)))
        path, at = path + pen.getCommands(), at + widths[n][0] * k + 1
    return f'<path d="{path}" fill="{fill}"/>'


def sea(ramp, now, weak):
    """A landscape of lamps, seen from above the water."""
    height, cols, rows, points = 280, 120, 58, []
    for j in range(rows):
        for i in range(cols):
            x, z = (i / (cols - 1) - 0.5) * 13, j / (rows - 1) * 8
            h = 1.35 * math.sin(0.9 * x + 0.8 * z - 1) * math.exp(-((x - 0.2) / 3.8) ** 2 - ((z - 2.2) / 3) ** 2) + 0.13 * math.sin(1.9 * x - 1.3 * z)
            d, v = 3.4 + z, min(max(0.42 + h * 0.5, 0), 1)
            px, py = WIDTH / 2 + 508.4 * x / d, -32 + 690 * (1.45 - h * 0.66) / d
            fade = ease((1 - j / (rows - 1)) * 1.9) * ease((0.5 - abs(px / WIDTH - 0.5)) * 5) * ease((height - py) / 120)
            points.append((z, px, py, 29 / d * (0.13 + 0.95 * v ** 2.1), v, fade))
    groups = {}  # lamps of the same kind are one path of points: that keeps the file small
    for z, px, py, r, v, fade in sorted(points)[::-1]:
        light = round((weak * 0.27 + (1 - weak * 0.27) * v ** 1.4) * fade * 14) / 14
        if r > 0.4 and light > 0:
            groups.setdefault((round(r * 2.5) / 2.5, round(v * 14) / 14, light), []).append(f"M{px:.1f} {py:.1f}h0")
    body = "".join(f'<path d="{"".join(p)}" stroke="{colour(ramp, v)}" stroke-width="{2 * r:.1f}"' + (f' stroke-opacity="{light:.2f}"' if light < 1 else "") + "/>"
                   for (r, v, light), p in sorted(groups.items(), key=lambda g: g[0][2]))
    return height, f'<g fill="none" stroke-linecap="round">{body}</g>' + lamp(822, 34, 11, now)  # over the slope beside the crest


def stroke(distance, width=0.72):
    return math.exp(-(distance / width) ** 2)


def curve(f):
    """How near a lamp is to the line y = f(x)."""
    return lambda x, y: max(stroke(math.hypot(x - u, y - f(u)), 0.8) for u in (x + k / 5 for k in range(-10, 11)))


def segment(x, y, ax, ay, bx, by):
    k = max(0, min(1, ((x - ax) * (bx - ax) + (y - ay) * (by - ay)) / ((bx - ax) ** 2 + (by - ay) ** 2)))
    return math.hypot(x - ax - k * (bx - ax), y - ay - k * (by - ay))


def song(sign):
    return curve(lambda x: LINE + sign * 6 * math.sin((x - MID) * 0.2) * math.exp(-((x - MID) / 40) ** 4))


ONE, OTHER = song(-1), song(1)


def mixer(x, y):
    return max(ONE(x, y), 0.5 * OTHER(x, y))


def beat(x, y):
    """Rock, paper and scissors on the line."""
    rock, paper, scissors, y = x - 35, x - MID, x - 93, y - LINE
    if abs(rock) <= 8:
        turn = math.atan2(y, rock)
        inside = 6.1 + 0.75 * math.sin(2 * turn + 0.6) + 0.55 * math.sin(3 * turn + 2.2) - math.hypot(rock, y * 1.12)
        return max(ease(inside + 0.4) * (0.72 - 0.045 * rock - 0.035 * y), 1 if y == 0 and inside < 0 else 0)  # light comes from the left above
    if abs(paper) <= 5:
        return 1 if abs(paper) == 5 or abs(y) == 7 else 0.55 if abs(paper) <= 2 and y in (-3, 0, 3) else 0
    if abs(scissors) <= 10.6:
        blades = min(segment(scissors, y, -4.6, 2.2, 10, -4.6), segment(scissors, y, -4.6, -2.2, 10, 4.6))
        return max(stroke(blades, 0.8), *(stroke(math.hypot(scissors + 7, y - s) - 2.9) for s in (-4, 4)))
    return y == 0


def led(x, y):
    """One tap, and what runs out from it."""
    r, side = math.hypot(x - MID, y - LINE), abs(x - MID)
    rings = max(stroke(r - at) * light for at, light in ((4, 1), (7, 0.62), (11, 0.4), (15.5, 0.26), (20.5, 0.16)) if at < 8 or abs(y - LINE) < 6.2) if r < 24 else 0
    return max(r < 1.2, rings, (y == LINE) * ease((side - 21) / 5))


def strip(draw, ramp, weak):
    """The same room above the first lamp and below the last one, so that all names stand at the same distance."""
    lit = {(x, y): min(float(draw(x, y)), 1) for y in range(ROWS) for x in range(COLS)}
    seen = [y for (x, y), v in lit.items() if v > 0.3]
    top, bottom = min(seen), max(seen)
    body = "".join(lamp((x + 0.5) * PITCH, GAP + (y - top + 0.5) * PITCH, 4.7 * v ** 0.8, colour(ramp, v), (weak + (1 - weak) * v) * ease(x / 36) * ease((COLS - 1 - x) / 36))
                   for (x, y), v in lit.items() if v > 0.04 and top <= y <= bottom)
    return 2 * GAP + (bottom - top + 1) * PITCH, body


for kind, (ramp, name, now, weak) in SETS.items():
    save(f"sea{kind}", *sea(ramp, now, weak))
    save(f"name{kind}", 98, title("DSP Studio", 78, name, 98, 76))
    for draw, app in (mixer, "decks"), (beat, "beat-the-board"), (led, None):
        save(f"{draw.__name__}{kind}", *strip(draw, ramp, weak), *([ROOT / "examples" / app / "assets"] if app and not kind else []))
