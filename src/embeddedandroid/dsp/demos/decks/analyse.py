# SPDX-License-Identifier: Apache-2.0
"""Finds tempo, beats, key and loudness of a track, and makes its waveform. Once for each track.

    python3 analyse.py SOUND OUT      SOUND from decode.py, OUT.json and OUT.wave

The tempo has to be constant: one line of beats goes through the whole track.
"""

import json
import sys

import numpy as np

RATE, HOP, SIZE = 48000, 480, 2048  # a picture of the tones each 10 ms
WAVE = 150  # columns of the waveform for a second, 3 bytes each: low, mid, high
SLOW, FAST = 78, 156  # beats a minute
NAMES = "C", "C#", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B"
# How often each tone of the scale is heard in music of a key (Krumhansl and Kessler, 1982)
MAJOR = 6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88
MINOR = 6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17


def pictures(sound):
    """For each 10 ms: how much each of 40 bands gets louder, and the strength of the 12 tones and of low, mid and high."""
    count = max(len(sound) // HOP - SIZE // HOP - 1, 1)
    window = np.hanning(SIZE).astype(np.float32)
    hertz = np.fft.rfftfreq(SIZE, 1 / RATE)
    edges = np.unique(np.searchsorted(hertz, np.geomspace(40, 16000, 41)))
    tones = np.zeros((len(hertz), 12), np.float32)
    for i in np.flatnonzero((hertz > 100) & (hertz < 2000)):
        tones[i, int(round(12 * np.log2(hertz[i] / 440) + 69)) % 12] = 1
    rise, chroma, last = np.zeros((count, 2), np.float32), np.zeros(12), None
    for start in range(0, count, 500):  # little memory: the board may have 2 GB
        n = min(500, count - start)
        part = sound[start * HOP : (start + n) * HOP + SIZE].astype(np.float32).mean(1) / 32768
        frames = np.lib.stride_tricks.sliding_window_view(part, SIZE)[::HOP][:n] * window
        strong = np.abs(np.fft.rfft(frames, axis=1)).astype(np.float32)
        chroma += np.log1p(strong[::4] @ tones).sum(0)
        bands = np.log1p(np.add.reduceat(strong, edges[:-1], axis=1)[:, :] * 10)
        up = np.maximum(np.diff(bands, axis=0, prepend=bands[:1] if last is None else last), 0)
        rise[start : start + n, 0], rise[start : start + n, 1] = up.sum(1), up[:, :6].sum(1)
        last = bands[-1:]
    return rise, chroma


def _comb(rise, period, first):
    """Mean of the curve at first, first + period and so on, for many periods and starts at once"""
    beats = np.arange(int((len(rise) - 2 - first.max()) / period.max()))
    at = first[:, None] + period[:, None] * beats
    low = at.astype(int)
    part = at - low
    return (rise[low] * (1 - part) + rise[low + 1] * part).mean(1)


def beats(rise):
    """Beats a minute, the place of the first strong beat in samples, and how sure this is: 0 to 1."""
    curve = rise[:, 0] - np.convolve(rise[:, 0], np.ones(40) / 40, "same")
    curve = np.maximum(curve, 0)
    if len(curve) < 1000 or curve.max() <= 0:
        return 0, 0, 0
    # The tempo at which the curve is most like itself, one, two and four beats later
    size = 1 << (2 * len(curve) - 1).bit_length()
    alike = np.fft.irfft(np.abs(np.fft.rfft(curve - curve.mean(), size)) ** 2)[: 6000 // (HOP // 48) + 10]
    bpm = np.arange(SLOW, FAST, 0.1)
    lag = 60 * RATE / HOP / bpm
    score = sum(w * np.interp(lag * k, np.arange(len(alike)), alike) for k, w in ((1, 1), (2, 1), (4, 1), (0.5, 0.5)))
    score *= np.exp(-0.5 * (np.log2(bpm / 118) / 0.7) ** 2)
    best = bpm[score.argmax()]
    # Then a comb over the whole track: wrong by 0.01 beats a minute is wrong by 25 ms after five minutes
    for step, width in ((0.02, 0.6), (0.002, 0.03)):
        tries = np.arange(best - width, best + width, step)
        result = []
        for one in tries:
            period = 60 * RATE / HOP / one
            first = np.arange(0, period, 0.5 if step > 0.01 else 0.25)
            value = _comb(curve, np.full(len(first), period), first)
            result.append((value.max(), first[value.argmax()]))
        k = max(range(len(tries)), key=lambda i: result[i][0])
        best = tries[k]
    # Music made with a computer has a round tempo. Take it if it fits as well.
    period = 60 * RATE / HOP / best
    for whole in (round(best), round(best * 2) / 2, round(best * 10) / 10):
        near = 60 * RATE / HOP / whole
        first = np.arange(0, near, 0.25)
        value = _comb(curve, np.full(len(first), near), first)
        if value.max() > 0.985 * result[k][0]:
            best, period = whole, near
            result[k] = value.max(), first[value.argmax()]
            break
    first, sure = result[k][1], result[k][0] / (curve.mean() + 1e-9)
    # The bass drum says which of the beats is the one
    low = rise[:, 1]
    bar = [_comb(low, np.array([4 * period]), np.array([first + i * period]))[0] for i in range(4)]
    one = int(np.argmax(bar)) if max(bar) > 1.15 * np.mean(bar) else 0
    # A picture shows its middle, and the rise is seen when a hit enters the window
    return best, first * HOP + one * period * HOP, min(max((sure - 1) / 4, 0), 1)


def exact(sound, bpm, first):
    """Moves the beats to where the hits begin: the steepest rise of the loudness, 1 ms fine. Looks at the sound and at its sharp part."""
    beat, ms = 60 * RATE / bpm, RATE // 1000
    whole = sound[: len(sound) // ms * ms].astype(np.int32).sum(1)
    sharp = np.diff(np.diff(whole, prepend=whole[:1]), prepend=0)
    span, best = np.arange(-45, 50), (0, None)
    for curve in (whole, sharp):
        loud = np.abs(curve).reshape(-1, ms).max(1).astype(np.float32)
        parts = [loud[at + span[0] : at + span[-1] + 1] for k in range(int((len(sound) - first) / beat) - 1)
                 if (at := int((first + k * beat) / ms)) >= 45 and at + 51 < len(loud)]
        if not parts:
            continue
        up = np.diff(np.log(np.array(parts) + 100), axis=1).mean(0)
        up = np.convolve(np.maximum(up, 0), (1, 1, 1), "same")  # in 3 ms
        peak = int(up.argmax())
        clear = up[peak] / (np.median(up) + 0.02)
        if clear > best[0]:
            best = clear, span[peak] * ms
    first += best[1] if best[0] > 3 else 0
    first %= 4 * beat
    return first - 4 * beat if first > 3.8 * beat else first  # a track may begin just after its first beat


def key(chroma):
    if np.ptp(chroma) == 0:
        return ""
    fit = []
    for shape, name in ((MAJOR, "major"), (MINOR, "minor")):
        for tone in range(12):
            fit.append((np.corrcoef(np.roll(shape, tone), chroma)[0, 1], f"{NAMES[tone]} {name}"))
    return max(fit)[1]


def wave(sound):
    """Three bytes for each column: how strong is low, mid and high."""
    size, count = 1024, len(sound) * WAVE // RATE
    window = np.hanning(size).astype(np.float32)
    hertz = np.fft.rfftfreq(size, 1 / RATE)
    out = np.zeros((count, 3), np.float32)
    padded = np.concatenate([np.zeros((size // 2, 2), np.int16), sound, np.zeros((size, 2), np.int16)]) if len(sound) < RATE else None
    for start in range(0, count, 1000):
        at = np.arange(start, min(start + 1000, count)) * RATE // WAVE - size // 2
        source, shift = (padded, size // 2) if padded is not None else (sound, 0)
        at = np.clip(at + shift, 0, len(source) - size)
        frames = source[at[:, None] + np.arange(size)].astype(np.float32).mean(2) * window
        strong = np.abs(np.fft.rfft(frames, axis=1)) ** 2
        for k, (a, b) in enumerate(((20, 250), (250, 2500), (2500, 16000))):
            out[start : start + len(at), k] = np.sqrt(strong[:, (hertz >= a) & (hertz < b)].sum(1))
    top = np.maximum(np.percentile(out, 99.5, axis=0), out.max() * 0.05 + 1e-9)
    return (np.clip(out / top, 0, 1) ** 0.8 * 255).astype(np.uint8)


def loudness(sound):
    """Of the loud half of the track, 1 is a full scale."""
    part = sound[: len(sound) // RATE * RATE]
    if not len(part):
        return 0.0
    each = [float(np.sqrt(np.mean(np.square(part[i : i + RATE], dtype=np.float32)))) / 32768 for i in range(0, len(part), RATE)]
    return float(np.sqrt(np.mean(np.square(np.sort(each)[len(each) // 2 :]))))


def full(sound, bpm, first, bars=4):
    """Where the track gets going: the first four bars that are nearly as loud as the loud half of it, also in the bass."""
    long = int(4 * bars * 60 * RATE / bpm)
    count = int((len(sound) * 0.5 - first) / long)
    if count < 2:
        return None
    level = []
    for k in range(int((len(sound) - first) / long)):
        at = max(int(first + k * long), 0)
        part = sound[at : at + long].astype(np.float32).mean(1) / 32768
        low = part[: len(part) // 160 * 160].reshape(-1, 160).mean(1)  # below 150 Hz
        level.append((float(np.sqrt(np.mean(part**2))), float(np.sqrt(np.mean(low**2)))))
    level = np.array(level)
    usual = np.median(np.sort(level, axis=0)[len(level) // 2 :], axis=0)
    for k in range(1, count):
        # and it stays so: the next four bars too
        if (level[k : k + 2] > 0.75 * usual).all():
            return first + k * long
    return None


def analyse(sound):
    rise, chroma = pictures(sound)
    bpm, first, sure = beats(rise)
    if bpm:
        first = exact(sound, bpm, first + SIZE // 2)
    loud = loudness(sound)
    return {
        "samples": len(sound), "seconds": len(sound) / RATE, "bpm": round(float(bpm), 3), "first": round(float(first), 1),
        "beat": 60 * RATE / bpm if bpm else 0, "full": full(sound, bpm, first) if bpm else None, "sure": round(float(sure), 2), "key": key(chroma), "loud": round(loud, 4),
        "trim": round(float(min(max(0.18 / max(loud, 0.01), 0.25), 2.5)), 3),
    }, wave(sound)


if __name__ == "__main__":
    data = np.memmap(sys.argv[1], np.int16, "r")
    data = data[: len(data) // 2 * 2].reshape(-1, 2)
    if len(data) < RATE:
        print("This track is shorter than one second.", file=sys.stderr)
        sys.exit(3)
    facts, columns = analyse(data)
    with open(sys.argv[2] + ".wave", "wb") as out:
        out.write(columns.tobytes())
    with open(sys.argv[2] + ".json", "w") as out:
        json.dump(facts, out)
