"""Reconcile actual coverage, independent of file or response order.

All interval arithmetic is in integer microseconds. The end is exclusive.
"""

from __future__ import annotations

import csv
import math
import re
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from statistics import fmean

EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)
Span = tuple[int, int]


def stamp(value: str) -> int:
    """Parse an RFC 3339 instant. Never infer a local zone or truncate precision."""
    if not isinstance(value, str) or not re.fullmatch(
        r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,6})?(?:Z|[+-]\d\d:\d\d)", value
    ):
        raise ValueError(f"expected a timezone-qualified timestamp (up to 6 decimals): {value!r}")
    if value[-6:] == "-00:00" or (not value.endswith("Z") and int(value[-2:]) > 59):
        raise ValueError("invalid or unknown UTC offset")
    # Python 3.10 accepts three or six fractional digits. Normalize without rounding.
    value = re.sub(r"\.(\d{1,6})", lambda m: "." + m[1].ljust(6, "0"), value)
    when = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return (when - EPOCH) // timedelta(microseconds=1)


def iso(value: int) -> str:
    return (
        (EPOCH + timedelta(microseconds=value))
        .isoformat(timespec="microseconds")
        .replace("+00:00", "Z")
    )


def union(spans: list[Span]) -> list[Span]:
    result: list[Span] = []
    for a, b in sorted(spans):
        if b <= a:
            raise ValueError("empty or reversed interval")
        if result and a <= result[-1][1]:
            result[-1] = (result[-1][0], max(result[-1][1], b))
        else:
            result.append((a, b))
    return result


def compare(left: list[Span], right: list[Span], start: int, end: int) -> dict:
    """Partition a fixed window into covered by neither, either, or both."""
    if end <= start:
        raise ValueError("end must follow start")
    events = defaultdict(lambda: [0, 0])
    events[start] = [0, 0]
    events[end] = [0, 0]
    for side, spans in enumerate((left, right)):
        for a, b in union(spans):
            a, b = max(a, start), min(b, end)
            if a < b:
                events[a][side] += 1
                events[b][side] -= 1
    state = [0, 0]
    last = start
    labels = ("neither", "left_only", "right_only", "both")
    intervals = {label: [] for label in labels}
    duration = dict.fromkeys(labels, 0)
    for t, change in sorted(events.items()):
        if t > last:
            key = labels[state[0] + 2 * state[1]]
            intervals[key].append([iso(last), iso(t)])
            duration[key] += t - last
        state[0] += change[0]
        state[1] += change[1]
        last = t
    return {
        "start": iso(start),
        "end_exclusive": iso(end),
        "microseconds": duration,
        "spans": intervals,
    }


def clock(path: Path, tolerance: float, at: list[float]) -> dict:
    """Fit reference seconds = offset + rate * local seconds, exposing every residual."""
    if not math.isfinite(tolerance) or tolerance < 0 or not all(map(math.isfinite, at)):
        raise ValueError("expected finite times and a nonnegative tolerance")
    rows = []
    with path.open(encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)
        if reader.fieldnames != ["local_s", "reference_s", "role"]:
            raise ValueError("expected CSV header local_s,reference_s,role")
        for line, row in enumerate(reader, 2):
            if None in row or not all(row.values()) or row["role"] not in {"fit", "check"}:
                raise ValueError(f"invalid anchor on line {line}")
            x, y = float(row["local_s"]), float(row["reference_s"])
            if not (math.isfinite(x) and math.isfinite(y)):
                raise ValueError("nonfinite anchor")
            rows.append((x, y, row["role"]))
    if len({x for x, _, _ in rows}) != len(rows):
        raise ValueError("repeated local time cannot serve as an independent anchor")
    fit = [(x, y) for x, y, role in rows if role == "fit"]
    if len(fit) < 2 or len(fit) == len(rows):
        raise ValueError("use at least two fit anchors and one independent check anchor")
    xs, ys = zip(*fit, strict=True)
    x0, y0 = fmean(xs), fmean(ys)
    denom = sum((x - x0) ** 2 for x in xs)
    if denom == 0:
        raise ValueError("fit anchors are too close to resolve")
    rate = sum((x - x0) * (y - y0) for x, y in fit) / denom
    if not math.isfinite(rate) or rate <= 0:
        raise ValueError("clock rate must be finite and positive")

    def predict(x):
        return y0 + (x - x0) * rate

    residuals = [{"local_s": x, "role": role, "error_s": predict(x) - y} for x, y, role in rows]
    error = max(abs(row["error_s"]) for row in residuals)
    return {
        "offset_s": predict(0),
        "rate": rate,
        "drift_ppm": (rate - 1) * 1_000_000,
        "max_abs_error_s": error,
        "within_tolerance": error <= tolerance,
        "tolerance_s": tolerance,
        "residuals": residuals,
        "predictions": [
            {"local_s": x, "reference_s": predict(x), "extrapolated": not min(xs) <= x <= max(xs)}
            for x in at
        ]
        if error <= tolerance
        else [],
    }
