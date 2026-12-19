#!/usr/bin/env python3
"""Replay the missing minute using nine archived responses or a fresh capture."""

from __future__ import annotations

import argparse
import hashlib
import json
import struct
import sys
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "skills/unindexed/scripts"))

from unindexed import evidence, mseed  # noqa: E402
from unindexed.timeline import iso, stamp  # noqa: E402

SNAP = HERE / "snapshot"
STREAM = "CA.CESP..HNZ"
START = stamp("2025-04-28T10:33:30Z")
END = START + 60_000_000
STEP = 5_000
EXPECTED = "5b3c775856e05acb15d9071f25f8a1b3ac510710972cfce39e39cdf8a006e104"


def require(condition, why):
    if not condition:
        raise ValueError(why)


def packed(values):
    return struct.pack(f"<{len(values)}i", *values)


def checked_manifest(folder, lock):
    evidence.verify(folder / "manifest.jsonl")
    wanted = evidence.sources(lock, sealed=True)
    got = evidence.sources(folder / "manifest.jsonl", sealed=True)
    require(got.keys() == wanted.keys(), "file set changed")
    for key in wanted:
        for field in ("url", "status", "sha256", "bytes"):
            require(got[key][field] == wanted[key][field], f"{key}: {field} changed")
    return got


def recover(folder=SNAP):
    return mseed.samples(folder / "micro-910000.mseed", STREAM, START, END, STEP)


def replay(folder=SNAP):
    manifest = checked_manifest(folder, SNAP / "manifest.jsonl")
    available = (folder / "availability.txt").read_text().splitlines()[1].split()
    require(
        available == ["CA", "CESP", "--", "HNZ", "D", "200.0", iso(START), iso(END)],
        "availability no longer spans the target",
    )
    (quality,) = json.loads((folder / "quality.json").read_text())
    require(
        (
            quality["network"],
            quality["station"],
            quality["channel"],
            quality["num_gaps"],
            quality["percent_availability"],
            quality["sample_rate"],
            quality["start_time"],
            quality["end_time"],
        )
        == (
            "CA",
            "CESP",
            "HNZ",
            0,
            100,
            [200],
            "2025-04-28T00:00:00.000Z",
            "2025-04-29T00:00:00.000Z",
        ),
        "catalog changed",
    )
    station = (folder / "station.txt").read_text().splitlines()[1].split("|")
    require(
        ".".join(station[:4]) == STREAM and float(station[14]) == 1_000_000 / STEP,
        "station or sampling rate changed",
    )
    results = {}
    decoded = {}
    by_name = {}
    for key, end in [
        ("minute", "10:34:30"),
        ("end58", "10:35:58"),
        ("micro-909999", "10:35:58.909999"),
        ("micro-910000", "10:35:58.910000"),
        ("end59", "10:35:59"),
        ("wider", "10:37:00"),
    ]:
        filename = f"{key}.mseed"
        row = manifest[filename]
        parts = urlsplit(row["url"])
        require(
            parts.netloc == "ws.icgc.cat"
            and parts.path == "/fdsnws/dataselect/1/query"
            and parse_qs(parts.query, keep_blank_values=True)
            == {
                "net": ["CA"],
                "sta": ["CESP"],
                "cha": ["HNZ"],
                "start": ["2025-04-28T10:33:30"],
                "end": ["2025-04-28T" + end],
            },
            f"{key}: uncontrolled request difference",
        )
        raw = folder / filename
        recs = list(mseed.records(raw))
        require(
            all(r.stream == STREAM and r.step == STEP for r in recs), "unexpected channel or rate"
        )
        for record in recs:
            record.values()
        by_name[key] = recs
        decoded[key] = mseed.samples(raw, STREAM, START, END, STEP, complete=False)
        results[key] = {
            "end_utc": end,
            "http": row["status"],
            "bytes": row["bytes"],
            "records": len(recs),
            "in_minute": len(decoded[key]),
        }
    require(
        results["minute"]["http"] == 204 and not results["minute"]["bytes"], "expected HTTP 204"
    )
    require(
        all(r["http"] == 200 for k, r in results.items() if k != "minute"),
        "unexpected HTTP status",
    )
    require(not decoded["minute"] and not decoded["end58"], "the earlier retrieval now has samples")
    for label, alias in [("micro-909999", "end58"), ("micro-910000", "end59")]:
        require(
            (folder / f"{label}.mseed").read_bytes() == (folder / f"{alias}.mseed").read_bytes()
            and decoded[label] == decoded[alias],
            "microsecond boundary no longer reproduces whole-second behavior",
        )
    require(
        len(decoded["end59"]) == 12000 and decoded["end59"] == decoded["wider"],
        "retrievals disagree or incomplete data",
    )
    require(
        (folder / "end59.mseed").read_bytes().startswith((folder / "end58.mseed").read_bytes()),
        "short body is no longer a byte-for-byte prefix",
    )
    contributing = [r for r in by_name["micro-910000"] if r.start < END and r.end > START]
    span = b"".join(r.raw for r in contributing)
    require(
        [r.offset for r in contributing] == list(range(5120, 19456, 512))
        and (folder / "wider.mseed").read_bytes()[5120:19456] == span,
        "contributing record bytes or offsets changed",
    )
    block = [r.metadata() for r in by_name["micro-910000"][9:11]]
    early, late = (
        stamp("2025-04-28T" + results[k]["end_utc"] + "Z") for k in ("micro-909999", "micro-910000")
    )
    require(
        early > END and late - early == 1 and late == stamp(block[0]["start"]),
        "threshold does not coincide with the next physical record",
    )
    require(
        [r["offset"] for r in block] == [4608, 5120]
        and [r["start"] for r in block]
        == ["2025-04-28T10:35:58.910000Z", "2025-04-28T10:33:28.580000Z"],
        "physical record sequence changed",
    )
    data = decoded["end59"].values()
    fingerprint = hashlib.sha256(packed(data)).hexdigest()
    require(fingerprint == EXPECTED, "decoded sample fingerprint changed")
    return {
        "stream": STREAM,
        "start": iso(START),
        "end_exclusive": iso(END),
        "rate_hz": 1_000_000 // STEP,
        "responses": results,
        "end_change_us": late - early,
        "contributing_records": len(contributing),
        "contributing_bytes_half_open": [5120, 19456],
        "contributing_sha256": hashlib.sha256(span).hexdigest(),
        "first_added_records": block,
        "backward_step_us": stamp(block[0]["start"]) - stamp(block[1]["start"]),
        "sample_range_counts": [min(data), max(data)],
        "sample_sha256_i32le": fingerprint,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--live", type=Path, help="fetch into a NEW directory and compare with the snapshot"
    )
    parser.add_argument("--json", action="store_true", help="print the full proof as JSON")
    args = parser.parse_args()
    if args.live:
        evidence.capture(SNAP / "manifest.jsonl", args.live, hosts=["ws.icgc.cat"], limit=1_000_000)
    result = replay(args.live or SNAP)
    if args.json:
        print(json.dumps(result, indent=2))
    else:
        print(f"{STREAM}  [10:33:30, 10:34:30) UTC  28 Apr 2025  •  {result['rate_hz']} Hz")
        for row in result["responses"].values():
            print(
                f"end {row['end_utc']:<15}   HTTP {row['http']}    {row['bytes']:>6,} bytes    {row['in_minute']:>6,} samples in minute"
            )
        print("PASS  One microsecond. From 0 to 12,000 samples in the same earlier minute.")
        print("SHA-256 of signed int32 little-endian samples:", result["sample_sha256_i32le"])


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError) as exc:
        sys.exit(f"Replay stopped. {exc}")
