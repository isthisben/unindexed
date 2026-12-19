"""Cross-check raw data against two independently published PDF exhibits."""

from __future__ import annotations

import hashlib
import json
import math
import re
import subprocess
from pathlib import Path

import numpy as np
from PIL import Image
from scipy.signal import welch
from waveforms import STATIONS as RECOVERED_STATIONS

from replay import HERE, SNAP, STEP, mseed, require
from unindexed import catalog
from unindexed.timeline import iso, stamp


def documents(cache, tmp):
    """Build the same searchable page index an agent would use on a document dump."""
    segments = tmp / "pages.jsonl"
    with segments.open("w", encoding="utf-8") as file:
        for name in ("entsoe.pdf", "icgc-2025.pdf"):
            dest = tmp / (name + ".txt")
            subprocess.run(
                ["pdftotext", "-layout", "-enc", "UTF-8", str(cache / name), str(dest)], check=True
            )
            for row in catalog.pages(name, dest, "utf-8"):
                file.write(json.dumps(row) + "\n")
    db = tmp / "documents.sqlite"
    catalog.build(cache / "manifest.jsonl", segments, db)
    bulletin = next(
        (
            x
            for x in catalog.search(db, "Espinalbet", 100)
            if x["page"] == 9 and x["source"] == "icgc-2025.pdf"
        ),
        None,
    )
    require(
        bulletin and re.search(r"CESP\s+Espinalbet\s+42\.1157\s+1\.8126\s+1143", bulletin["text"]),
        "ICGC Table 1 mismatch",
    )
    for code, name in RECOVERED_STATIONS.items():
        require(
            any(
                row["source"] == "icgc-2025.pdf"
                and row["page"] in (9, 10)
                and re.search(rf"(?m)^\s*{code}\s+{re.escape(name)}\s+\d", row["text"])
                for row in catalog.search(db, code, 100)
            ),
            f"{code}: station name missing from ICGC Table 1",
        )
    event = next(
        (
            x
            for x in catalog.search(db, "12:33:21.535", 100)
            if x["page"] == 12 and x["source"] == "entsoe.pdf"
        ),
        None,
    )
    require(
        event and "12:33:23.960" in event["text"] and "Carmona" in event["text"],
        "ENTSO-E timing anchor not found",
    )
    official = stamp("2025-04-28T12:33:21.535+02:00")
    card = json.loads((HERE / "station-card.json").read_text())
    require(
        len(card["excerpt_utf8"].encode()) == card["byte_range"][1] - card["byte_range"][0]
        and "CA.CESP" in card["excerpt_utf8"]
        and hashlib.sha256(card["excerpt_utf8"].encode()).hexdigest() == card["excerpt_sha256"],
        "card byte range mismatch",
    )
    shown = float(re.search(r"Latitud:</strong>&nbsp;([\d.]+) N", card["excerpt_utf8"])[1])
    reported = float((SNAP / "station.txt").read_text().splitlines()[1].split("|")[4])
    require(
        round(reported, 4) == 42.1157 and shown == 41.1157, "station coordinate conflict changed"
    )
    return {
        "card_latitude": shown,
        "channel_latitude": reported,
        "latitude_delta_degrees": round(reported - shown, 6),
        "bulletin": bulletin["locator_url"],
        "ac_disconnection_utc": iso(official),
        "timing_figure": event["locator_url"],
    }


def _image(cache, tmp):
    # The PDF embeds a raster JPEG. Extract its original pixels, without rendering the page.
    subprocess.run(
        ["pdfimages", "-f", "12", "-l", "12", "-j", str(cache / "entsoe.pdf"), str(tmp / "p12")],
        check=True,
    )
    with Image.open(tmp / "p12-000.jpg") as image:
        require(image.size == (1190, 498) and image.mode == "RGB", "unexpected figure geometry")
        return np.asarray(image).astype(np.int32)


def _blue_hz(image, second, threshold=65):
    # Figure 1-4. x=71..1120 spans 12:32:50..12:33:35 CEST.
    # Right-axis y=15..383 corresponds to 50.1..47.4 Hz. Exclude the red voltage curve.
    x = round(71 + (1120 - 71) * (second + 10) / 45)
    r, g, b = image[16:384, x].T
    blue = b - np.maximum(r, g)
    hit = np.flatnonzero(blue > threshold)
    require(len(hit) > 0 and hit[-1] - hit[0] <= 55, f"ambiguous blue column x={x}")
    y = 16 + np.average(hit, weights=blue[hit])
    return float(50.1 - (y - 15) / (383 - 15) * 2.7)


def _power(x):
    # Eight non-overlapping 10 s Hann periodograms. A 0.1 Hz bin width.
    f, p = welch(
        x, fs=200, window="hann", nperseg=2000, noverlap=0, average="median", scaling="density"
    )
    require(len(x) == 16000, "power window must be 80 s")
    band = (f >= 49.8) & (f <= 50.2)
    return float(np.sum(p[band]) * 0.1)


def _peak(x, half):
    # Refine the location of the strongest local peak. Padding does not improve resolution.
    n = 2 * half + 1
    require(len(x) == n, "incomplete frequency window")
    spectrum = np.abs(np.fft.rfft((x - x.mean()) * np.hanning(n), n=20_000))
    f = np.fft.rfftfreq(20_000, 1 / 200)
    use = (f >= 46) & (f <= 51)
    return float(f[use][spectrum[use].argmax()])


DATES = {"before": "2025-04-21", "event": "2025-04-28", "after": "2025-05-05"}
STATIONS = ("ES.EGRO..HNZ", "ES.EXVI3..HNZ")
QUARTERS = range(66, 93)


def _values(path, station, date):
    t = stamp(date + "T10:33:00Z")
    return mseed.samples(path, station, t - 100_000_000, t + 120_000_000, STEP)


def check_links(cache, links, groups):
    """Compare every sample in each short public window with the analysis download."""
    start = stamp(DATES["event"] + "T10:31:00Z")
    stop = stamp(DATES["event"] + "T10:35:00Z")
    for station in STATIONS:
        short = links / (station.split(".")[1] + ".mseed")
        batch = cache / groups["event"][station].file
        require(
            mseed.samples(short, station, start, stop, STEP)
            == mseed.samples(batch, station, start, stop, STEP),
            f"short link mismatch at {station}",
        )
    card = json.loads((HERE / "station-card.json").read_text())
    a, b = card["byte_range"]
    raw = (links / "card.html").read_bytes()
    require(
        raw[a:b] == card["excerpt_utf8"].encode()
        and hashlib.sha256(raw).hexdigest() == card["sha256"],
        "station page changed",
    )
    names = (links / "names.txt").read_text().splitlines()
    require(
        "El Granado (Huelva)" in names[1] and "Vielha e Mijaran (Lleida)" in names[2],
        "station names changed",
    )


def _separation_km(cache):
    # Approximate great-circle distance using the two event-epoch channel latitudes and longitudes.
    coordinates = {}
    for line in (cache / "stations-ES.txt").read_text().splitlines()[1:]:
        cols = line.split("|")
        key = ".".join(cols[:4])
        if key in STATIONS:
            coordinates[key] = [math.radians(float(v)) for v in cols[4:6]]
    (lat1, lon1), (lat2, lon2) = (coordinates[k] for k in STATIONS)
    s = (
        math.sin((lat2 - lat1) / 2) ** 2
        + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    )
    return round(2 * 6371 * math.asin(math.sqrt(s)))


def _screen(groups, reference):
    """Apply one fixed band, clock and window to every matched 200 Hz record."""
    eligible = [
        {
            k
            for k, tr in groups[s].items()
            if tr.baseline and tr.step == STEP and len(tr.signal) == 1501
        }
        for s in DATES
    ]
    screen = []
    for key in sorted(set.intersection(*eligible)):
        row = {"stream": key}
        for scope in DATES:
            tr = groups[scope][key]
            x = np.asarray(tr.signal, dtype=float)
            f = [_peak(x[i * 50 : i * 50 + 201], 100) for i in range(len(QUARTERS))]
            error = np.abs(np.asarray(f) - reference)
            row[scope + "_mean_abs_hz"] = round(float(np.mean(error)), 3)
            row[scope + "_median_abs_hz"] = round(float(np.median(error)), 3)
            row[scope + "_id"] = tr.file
        screen.append(row)
    return sorted(screen, key=lambda x: x["event_mean_abs_hz"])


def grid_comparison(cache: Path, tmp: Path, groups):
    image = _image(cache, tmp)
    ref = np.array([_blue_hz(image, q / 4) for q in QUARTERS])
    screen = _screen(groups, ref)
    rows, results = [], {}
    for station in STATIONS:
        metrics = {}
        for scope, date in DATES.items():
            path = cache / groups[scope][station].file
            data = _values(path, station, date)
            x = np.array(list(data.values()), dtype=float)
            before, after = _power(x[:16000]), _power(x[-16000:])
            metrics[date] = {
                "source": path.name,
                "pre_counts_squared": round(before, 6),
                "post_counts_squared": round(after, 6),
                "change_db": round(float(10 * np.log10(after / before)), 2),
            }
            if scope == "event":
                event = x
                origin = stamp(date + "T10:33:00Z")
                require(
                    groups[scope][station].signal == x[23200:24701].tolist(),
                    "screen and detailed signal disagree",
                )

        differences = []
        for quarter, digit in zip(QUARTERS, ref, strict=True):
            i = 20_000 + quarter * 50
            hz = _peak(event[i - 100 : i + 101], 100)
            differences.append(float(abs(digit - hz)))
            rows.append(
                {
                    "stream": station,
                    "utc": iso(origin + quarter * 250_000),
                    "peak_hz": round(hz, 2),
                    "chart_hz_approx": round(float(digit), 2),
                    "abs_diff_hz": round(differences[-1], 2),
                }
            )
        # Change window length and line-colour threshold without moving the clocks.
        errors = []
        for half in (75, 100, 125):
            for threshold in (45, 65, 85):
                diffs = []
                for q in QUARTERS:
                    i = 20000 + q * 50
                    freq = _peak(event[i - half : i + half + 1], half)
                    diffs.append(abs(freq - _blue_hz(image, q / 4, threshold)))
                errors.append(round(float(np.median(diffs)), 2))
        selection = next(row for row in screen if row["stream"] == station)
        require(
            selection["event_mean_abs_hz"] == round(float(np.mean(differences)), 3),
            "different mean error in screen and detailed analysis",
        )
        results[station] = {
            "band_power": metrics,
            "chart_points": len(differences),
            "median_abs_difference_hz": round(float(np.median(differences)), 2),
            "max_abs_difference_hz": round(max(differences), 2),
            "sensitivity_median_range_hz": [min(errors), max(errors)],
        }
    return (
        {
            "screen_channels": len(screen),
            "smallest_control_mean_abs_hz": min(
                row[s + "_mean_abs_hz"] for row in screen for s in ("before", "after")
            ),
            "separation_approx_km": _separation_km(cache),
            "stations": results,
        },
        rows,
        screen,
    )
