"""Bind a locator to one verified source. Never infer content from a pointer."""

from __future__ import annotations

import hashlib
import struct
from pathlib import Path

from . import catalog, evidence, mseed, timeline


def _bytes(path, a, b):
    if not 0 <= a < b <= path.stat().st_size:
        raise ValueError("use zero-based byte offsets within the file, end exclusive")
    h = hashlib.sha256()
    with path.open("rb") as f:
        f.seek(a)
        remaining = b - a
        while remaining:
            block = f.read(min(evidence.READ_SIZE, remaining))
            if not block:
                raise ValueError("source changed while reading range")
            h.update(block)
            remaining -= len(block)
    return {"start_byte": a, "end_exclusive_byte": b, "range_sha256": h.hexdigest()}


def _window(path, row, window, stream, rate):
    if not stream or not rate or rate <= 0 or 1_000_000 % rate:
        raise ValueError(
            "a miniSEED window requires --stream and an integral --rate-hz dividing 1000000"
        )
    a, b = map(timeline.stamp, window)
    step = 1_000_000 // rate
    if b <= a or (b - a) % step:
        raise ValueError("invalid sample grid")
    declared = {
        "stream": stream,
        "start": timeline.iso(a),
        "end_exclusive": timeline.iso(b),
        "rate_hz": rate,
        "expected": (b - a) // step,
    }
    if not row["bytes"]:
        # An empty body has no instrument ID, rate, or time axis to measure.
        return {
            "declared": declared,
            "measured": None,
            "reason": "Empty response. No record confirms the requested stream or grid.",
        }
    if not any(r.stream == stream for r in mseed.records(path)):
        raise ValueError("requested stream absent from response")
    data = mseed.samples(path, stream, a, b, step, complete=False)
    h = hashlib.sha256()
    holes = []
    cursor = a
    for t, value in data.items():
        if cursor < t:
            holes.append([timeline.iso(cursor), timeline.iso(t)])
        h.update(struct.pack("<i", value))
        cursor = t + step
    if cursor < b:
        holes.append([timeline.iso(cursor), timeline.iso(b)])
    return {
        "declared": declared,
        "measured": {
            "scope": "returned_body",
            "observed": len(data),
            "missing_spans": holes,
            "sample_sha256_i32le": h.hexdigest() if data else None,
        },
    }


def make(
    manifest: Path,
    source: str,
    *,
    byte_range=None,
    page=None,
    seconds=None,
    window=None,
    stream=None,
    rate=None,
):
    rows = evidence.sources(manifest, sealed=True)
    if source not in rows:
        raise ValueError("unknown source id")
    row = rows[source]
    path = evidence.check_file(manifest.parent, row)
    result = {k: row[k] for k in ("id", "url", "status", "captured_utc", "bytes", "sha256")}
    if sum(x is not None for x in (byte_range, page, seconds, window)) > 1:
        raise ValueError("choose one locator")
    if window is None and (stream is not None or rate is not None):
        raise ValueError("use --stream and --rate-hz with --window")
    if byte_range is not None:
        result["measured"] = _bytes(path, *byte_range)
    elif window is not None:
        result.update(_window(path, row, window, stream, rate))
    elif page is not None or seconds is not None:
        if not row["bytes"]:
            raise ValueError("cannot locate content in an empty source")
        where = {"page": page} if page is not None else {"start_s": seconds[0], "end_s": seconds[1]}
        result["declared"] = catalog.locator(row["url"], where)
    return result
