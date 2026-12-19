"""CLI front end. Reports are JSON, streaming results are JSON Lines."""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from http.client import HTTPException
from itertools import pairwise
from pathlib import Path

from . import catalog, evidence, mseed, receipt, timeline


def _spans(path, stream):
    intervals = []
    skipped = 0
    if path.suffix.lower() in (".mseed", ".msd"):
        rows = (r.metadata() for r in mseed.records(path))
    else:
        rows = evidence.lines(path)
    digests = {}
    mismatched = set()
    for r in rows:
        if not isinstance(r.get("stream"), str) or not r["stream"]:
            raise ValueError(f"{path.name}: missing stream")
        a, b = timeline.stamp(r.get("start")), timeline.stamp(r.get("end"))
        if a >= b:
            raise ValueError(f"{path.name}: empty or reversed interval")
        if r["stream"] != stream:
            skipped += 1
            continue
        if r.get("sha256") and digests.setdefault((a, b), r["sha256"]) != r["sha256"]:
            mismatched.add((a, b))
        intervals.append((a, b))
    return intervals, {
        "sha256": evidence.digest(path),
        "records": len(intervals),
        "other_stream_records": skipped,
        "backward_starts": sum(a > b for (a, _), (b, _) in pairwise(intervals)),
        "repeated_spans": len(intervals) - len(set(intervals)),
        "same_span_different_hash": len(mismatched),
    }


def _parser():
    p = argparse.ArgumentParser(prog="unindexed", description=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser(
        "inventory", help="hash local files and flag exact copies or suspect formats"
    )
    s.add_argument("directory", type=Path)
    s = sub.add_parser("capture", help="capture a reviewed JSONL source list in a new directory")
    s.add_argument("sources", type=Path)
    s.add_argument("output", type=Path)
    s.add_argument(
        "--resume",
        action="store_true",
        help="rehash completed files and continue an intact interrupted capture",
    )
    mode = s.add_mutually_exclusive_group(required=True)
    mode.add_argument("--host", action="append", help="reviewed HTTPS host, repeat for more hosts")
    mode.add_argument("--from-dir", type=Path, help="copy local files named by ID, no network")
    s.add_argument(
        "--max-bytes", type=int, default=64 * 1024**2, help="per source (default 64 MiB)"
    )
    s.add_argument("--pause", type=float, default=1.0, help="seconds between network requests")
    s.add_argument(
        "--timeout", type=float, default=45.0, help="network operation timeout in seconds"
    )
    s = sub.add_parser("verify", help="rehash a local manifest offline")
    s.add_argument("manifest", type=Path)
    s = sub.add_parser(
        "receipt", help="bind a byte range, page, time or sample grid to a verified source"
    )
    s.add_argument("manifest", type=Path)
    s.add_argument("source", help="source id")
    where = s.add_mutually_exclusive_group()
    where.add_argument(
        "--bytes",
        dest="byte_range",
        type=int,
        nargs=2,
        metavar=("START", "STOP"),
        help="zero-based, stop exclusive",
    )
    where.add_argument("--page", type=int, help="declared physical page, one-based")
    where.add_argument(
        "--seconds", type=float, nargs=2, metavar=("START", "STOP"), help="declared elapsed seconds"
    )
    where.add_argument(
        "--window",
        nargs=2,
        metavar=("START", "STOP"),
        help="decode miniSEED in an absolute half-open interval",
    )
    s.add_argument("--stream", help="stream for --window")
    s.add_argument("--rate-hz", type=int, help="expected samples per second for --window")
    s = sub.add_parser("records", help="miniSEED 2 record headers in wire order, as JSONL")
    s.add_argument("file", type=Path)
    s.add_argument("--decode", action="store_true", help="also check Steim counts and end values")
    s = sub.add_parser(
        "compare", help="compare two .mseed or interval JSONL files on one UTC window"
    )
    s.add_argument("left", type=Path)
    s.add_argument("right", type=Path)
    s.add_argument("--stream", required=True)
    s.add_argument("--start", required=True, help="ISO timestamp with timezone")
    s.add_argument("--end", required=True, help="exclusive ISO timestamp with timezone")
    s = sub.add_parser(
        "clock", help="fit and test a clock using CSV landmarks, fail closed on drift"
    )
    s.add_argument("anchors", type=Path)
    s.add_argument("--tolerance", type=float, required=True, help="max error in seconds")
    s.add_argument(
        "--at", type=float, action="append", default=[], help="map elapsed seconds, repeatable"
    )
    s = sub.add_parser("pages", help="convert form-feed-delimited text to page JSONL")
    s.add_argument("source", help="source ID in your manifest")
    s.add_argument("file", type=Path)
    s.add_argument("--encoding", default="utf-8-sig")
    s = sub.add_parser("index", help="index page or transcript JSONL against verified sources")
    s.add_argument("manifest", type=Path)
    s.add_argument("segments", type=Path)
    s.add_argument("database", type=Path)
    s = sub.add_parser("search", help="find a literal phrase with raw text and source locators")
    s.add_argument("database", type=Path)
    s.add_argument("phrase")
    s.add_argument("--limit", type=int, default=10)
    s.add_argument(
        "--compact",
        action="store_true",
        help="omit original text, retain pointers and normalized excerpt",
    )
    return p


def emit(data):
    print(json.dumps(data, ensure_ascii=False, allow_nan=False))


def run(a):
    if a.cmd == "inventory":
        emit(evidence.inventory(a.directory))
    elif a.cmd == "capture":
        emit(
            evidence.capture(
                a.sources,
                a.output,
                local=a.from_dir,
                hosts=a.host,
                resume=a.resume,
                limit=a.max_bytes,
                pause=a.pause,
                timeout=a.timeout,
            )
        )
    elif a.cmd == "verify":
        emit(evidence.verify(a.manifest))
    elif a.cmd == "receipt":
        emit(
            receipt.make(
                a.manifest,
                a.source,
                byte_range=a.byte_range,
                page=a.page,
                seconds=a.seconds,
                window=a.window,
                stream=a.stream,
                rate=a.rate_hz,
            )
        )
    elif a.cmd == "records":
        for rec in mseed.records(a.file):
            if a.decode:
                rec.values()
            emit(rec.metadata())
    elif a.cmd == "compare":
        left, ls = _spans(a.left, a.stream)
        right, rs = _spans(a.right, a.stream)
        if not left and not right:
            raise ValueError("requested stream absent from both inputs")
        result = timeline.compare(left, right, timeline.stamp(a.start), timeline.stamp(a.end))
        emit({"stream": a.stream, "left": ls, "right": rs, **result})
    elif a.cmd == "clock":
        report = timeline.clock(a.anchors, a.tolerance, a.at)
        emit({"anchors_sha256": evidence.digest(a.anchors), **report})
        if not report["within_tolerance"]:
            return 1
    elif a.cmd == "pages":
        for row in catalog.pages(a.source, a.file, a.encoding):
            emit(row)
    elif a.cmd == "index":
        emit(catalog.build(a.manifest, a.segments, a.database))
    elif a.cmd == "search":
        for row in catalog.search(a.database, a.phrase, a.limit):
            if a.compact:
                del row["text"]
            emit(row)
    return 0


def main(args=None):
    a = _parser().parse_args(args)
    try:
        return run(a)
    except BrokenPipeError:
        return 1
    except (OSError, ValueError, LookupError, sqlite3.Error, OverflowError, HTTPException) as exc:
        print(f"unindexed: {exc}", file=sys.stderr)
        return 2
