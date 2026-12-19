#!/usr/bin/env python3
"""Draw the seven recovered traces on a common 60-second dial, entirely offline."""

from __future__ import annotations

import argparse
import hashlib
import math
import sys
from functools import lru_cache
from pathlib import Path
from statistics import median

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "examples/blackout"))

from waveforms import SLOTS, STATIONS, load_traces  # noqa: E402

from replay import replay, require  # noqa: E402

W, H, S = 1600, 1840, 2
PAPER, INK, GRAY = "#F7F4E9", "#181F24", "#60645C"
TEAL, VERMILION = "#265F65", "#CA391E"
CENTER = (787, 1094)
SWEEP = 270
FONTS = {
    "sans": (
        "InstrumentSans.ttf",
        "b24f1812584816958afcf22e22d08e44318c5e51651e25d2438efdde389b33b1",
    ),
    "mono": (
        "IBMPlexMono-Medium.ttf",
        "a9b4c49bb299e05b5f6c481e7fb5e78943d2793249a0c8874ab574a2d1ea6755",
    ),
    "serif": (
        "SourceSerif4-Display.ttf",
        "7acb153c0666dde213ff27c71536aa05e972e32adf1a8fcfc7c1ab8974e006d2",
    ),
}


@lru_cache(maxsize=32)
def face(family, size, weight):
    from PIL import ImageFont

    name, expected = FONTS[family]
    path = HERE / "fonts" / name
    require(hashlib.sha256(path.read_bytes()).hexdigest() == expected, "typeface changed")
    result = ImageFont.truetype(path, size * S, layout_engine=ImageFont.Layout.BASIC)
    if family == "sans":
        result.set_variation_by_axes([100, weight])
    return result


def point(radius, degrees):
    angle = math.radians(degrees)
    x, y = CENTER
    return (x + math.sin(angle) * radius, y - math.cos(angle) * radius)


def trace_points(values, radius, amplitude):
    """Use the full minute as denominator, even when only half a second survived."""
    middle = median(values)
    peak = max(abs(v - middle) for v in values)
    require(peak > 0, "flat trace")
    for i, value in enumerate(values):
        yield point(radius + amplitude * (value - middle) / peak, SWEEP * i / SLOTS)


def render():
    from PIL import Image, ImageDraw

    proof = replay()
    traces = load_traces()
    total = sum(map(len, traces.values()))
    image = Image.new("RGB", (W * S, H * S), PAPER)
    pen = ImageDraw.Draw(image)

    def label(x, y, txt, size, color=INK, *, family="sans", weight=450, align="left", track=0):
        font = face(family, size, weight)
        advance = [pen.textlength(ch, font=font) + S * track for ch in txt]
        span = sum(advance) - S * track
        px = S * x - {"left": 0, "center": span / 2, "right": span}[align]
        require(px >= 0 and px + span < W * S, f"out of bounds: {txt}")
        for ch, dx in zip(txt, advance, strict=True):
            pen.text((round(px), round(y * S)), ch, fill=color, font=font, anchor="ls")
            px += dx

    def line(points, color, stroke=1.5):
        path = [(round(x * S), round(y * S)) for x, y in points]
        pen.line(path, fill=color, width=round(stroke * S))

    def dot(x, y, color):
        pen.ellipse(((x - 4) * S, (y - 4) * S, (x + 4) * S, (y + 4) * S), fill=color)

    label(98, 97, "IBERIAN BLACKOUT", 32, family="mono", track=1.5)
    label(1500, 97, "28 APRIL 2025", 32, family="mono", align="right", track=1.5)
    label(87, 259, "The missing minute", 161, family="serif", track=-5)
    label(
        97,
        354,
        "Seven seismic records looked blank for the same minute.",
        49,
        weight=440,
        track=-0.75,
    )
    label(
        97,
        413,
        f"Longer requests to the archive recovered {total:,} readings.",
        49,
        weight=440,
        track=-0.75,
    )

    # The open quarter holds the direct labels. Each tick is one elapsed second.
    x, y = CENTER
    for second in range(61):
        angle = SWEEP * second / 60
        major = second % 5 == 0
        if major:
            line([point(108, angle), point(574, angle)], "#DFDCCF")
        line([point(580, angle), point(604 if major else 591, angle)], INK if major else GRAY, 2)
        if second and second % 10 == 0:
            tx, ty = point(641, angle)
            label(tx, ty + 11, f"{second}s", 30, GRAY, family="mono", align="center")
    label(x, 488, proof["start"][11:19] + " UTC", 30, family="mono", align="center")

    for i, (code, name) in enumerate(STATIONS.items()):
        radius = 533 - i * 66
        color = VERMILION if code == "CESP" else TEAL
        bounds = tuple(v * S for v in (x - radius, y - radius, x + radius, y + radius))
        pen.arc(bounds, -90, SWEEP - 90, fill="#C2C5B9", width=3)
        line(trace_points(traces[code], radius, 43 if i == 0 else 31), color, 1.9)
        label(x - 33, y - radius + 12, name, 40, color, weight=550, align="right", track=-0.6)
        dot(x, y - radius, color)

    label(96, 668, f"+{proof['end_change_us']} µs", 84, VERMILION, family="serif", track=-2)
    line([(325, 644), (454, 644), (536, 561)], VERMILION)
    dot(536, 561, VERMILION)
    note = (
        "At Espinalbet, asking",
        "for one microsecond",
        "more brought back",
        f"all {len(traces['CESP']):,} readings.",
    )
    for i, text in enumerate(note):
        label(99, 740 + 44 * i, text, 38, track=-0.6)
    label(x, y - 20, str(len(traces["CFLI"])), 62, TEAL, family="serif", align="center", track=-2)
    label(x, y + 20, "at Flix", 33, TEAL, weight=470, align="center", track=-0.7)

    label(
        95,
        1800,
        "ICGC  /  200 Hz  /  CC BY 4.0      TRACES SCALED INDIVIDUALLY",
        24,
        GRAY,
        family="mono",
        track=0.2,
    )
    label(1498, 1800, "unindexed", 42, weight=650, align="right", track=-1.6)
    return image.resize((W, H), Image.Resampling.LANCZOS)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", nargs="?", type=Path, default=HERE / "blackout.png")
    args = parser.parse_args()
    render().save(args.output, format="PNG", optimize=True)


if __name__ == "__main__":
    main()
