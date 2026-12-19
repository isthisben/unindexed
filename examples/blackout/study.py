#!/usr/bin/env python3
"""Replay the network census, full-day check and independent grid comparison.

Use a separate cache for external inputs. No network unless --fetch is explicit.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import sys
import tempfile
from collections import defaultdict
from dataclasses import dataclass
from itertools import pairwise
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from obspy import UTCDateTime, read
from signals import check_links, documents, grid_comparison
from waveforms import load_traces

from replay import (
    EXPECTED,
    HERE,
    SNAP,
    STEP,
    STREAM,
    checked_manifest,
    evidence,
    mseed,
    packed,
    replay,
    require,
)
from unindexed.timeline import iso, stamp, union

LOCK = HERE / "study.lock.jsonl"
LINKS = HERE / "links.lock.jsonl"
DATES = {
    "before": "2025-04-21",
    "event": "2025-04-28",
    "after": "2025-05-05",
    "small": "2025-04-28",
    "single": "2025-04-28",
    "repeat": "2025-04-28",
    "tail": "2025-04-28",
    "day": "2025-04-28",
}
US = 1_000_000
APPROVED = [
    "ws.icgc.cat",
    "fdsnws.sismologia.ign.es",
    "eepublicdownloads.blob.core.windows.net",
    "icgc-web-pro.s3.eu-central-1.amazonaws.com",
]


def csv_string(rows):
    out = io.StringIO()
    writer = csv.DictWriter(out, list(rows[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return out.getvalue()


def read_inventory(cache):
    inventory = {}
    for net in ("CA", "ES"):
        with (cache / f"stations-{net}.txt").open(encoding="utf-8") as file:
            for r in csv.DictReader(file, delimiter="|"):
                if r["Channel"] not in ("HNZ", "HHZ") or float(r["SampleRate"]) <= 100:
                    continue
                key = ".".join(r[label] for label in ("#Network", "Station", "Location", "Channel"))
                require(key not in inventory, f"resolve overlapping station epochs at {key}")
                inventory[key] = r
    return inventory


@dataclass
class Trace:
    file: str
    spans: list[tuple[int, int]]
    step: int
    values: dict[int, int]
    signal: list[int]

    @property
    def baseline(self):
        return any(a <= -30 * US and b >= 15 * US for a, b in self.spans)

    @property
    def first_break(self):
        return next((b for a, b in self.spans if a <= 0 < b and b < 90 * US), None)

    @property
    def slots(self):
        return 60 * US // self.step


def scan(path, date, inventory):
    """Compare coverage with libmseed. Decode the event and target minute two ways."""
    origin = stamp(date + "T10:33:00Z")
    all_spans, oracle = defaultdict(list), defaultdict(list)
    values, check = defaultdict(dict), defaultdict(dict)
    periods = {}
    for rec in mseed.records(path):
        k = rec.stream
        require(
            k in inventory and rec.step * float(inventory[k]["SampleRate"]) == US,
            f"{k}: not in the dated inventory or wrong rate",
        )
        a, b = rec.start - origin, rec.end - origin
        require(a % rec.step == 0, f"{k}: off-grid timestamp")
        all_spans[k].append((a, b))
        periods[k] = rec.step
        if a < 90 * US and b > 16 * US:
            for i, v in enumerate(rec.values()):
                t = a + rec.step * i
                if 16 * US <= t < 90 * US:
                    require(values[k].setdefault(t, v) == v, f"{path}: conflicting samples for {k}")
    # Separate implementation of record decoding, clock correction and coverage.
    for tr in read(str(path), format="MSEED"):
        k = tr.id
        step = round(tr.stats.delta * US)
        require(tr.stats.starttime.ns % 1000 == 0 and periods[k] == step, f"{k}: clock conflict")
        a = tr.stats.starttime.ns // 1000 - origin
        b = a + step * tr.stats.npts
        oracle[k].append((a, b))
        if a < 90 * US and b > 16 * US:
            start = max(0, (16 * US - a) // step)
            stop = min(tr.stats.npts, (90 * US - a) // step)
            for i in range(start, stop):
                check[k][a + step * i] = int(tr.data[i])
    require(all_spans.keys() == oracle.keys(), f"{path}: stream IDs differ")
    traces = {}
    for k, spans in all_spans.items():
        coverage = union(spans)
        require(coverage == union(oracle[k]), f"{k}: decoders disagree about coverage")
        require(values[k] == check[k], f"{k}: decoders disagree about samples")
        target = {t: v for t, v in values[k].items() if t >= 30 * US}
        signal = [values[k][t] for t in sorted(values[k]) if t <= 23_500_000]
        traces[k] = Trace(path.name, coverage, periods[k], target, signal)
    return traces


def day_report(path):
    start = stamp(DATES["day"] + "T00:00:00Z")
    end = start + 86400 * US
    raw = list(mseed.records(path))
    reversals = [(a, b) for a, b in pairwise(raw) if a.start > b.start]
    x, y = max(reversals, key=lambda pair: pair[0].start - pair[1].start)
    ordered = sorted(raw, key=lambda r: r.start)
    require(
        all(r.stream == STREAM and r.step == STEP for r in ordered), "different day channel/rate"
    )
    require(
        ordered[0].start == start and all(a.end == b.start for a, b in pairwise(ordered)),
        "day contains overlapping or missing data",
    )
    h = hashlib.sha256()
    n = 0
    for r in ordered:
        if r.start >= end:
            continue
        vals = r.values()[: (end - r.start) // STEP]
        h.update(packed(vals))
        n += len(vals)
    st = read(str(path), format="MSEED").sort().merge(method=-1)
    oracle = st.slice(UTCDateTime(ns=start * 1000), UTCDateTime(ns=(end - STEP) * 1000))
    require(
        n == 17_280_000
        and len(oracle) == 1
        and oracle[0].stats.npts == n
        and hashlib.sha256(oracle[0].data.astype("<i4").tobytes()).digest() == h.digest(),
        "day fingerprint disagrees with libmseed",
    )
    (qc,) = json.loads((SNAP / "quality.json").read_text())
    in_day = sum(r.start < end for r in raw)
    require(in_day == qc["num_records"], "record count disagrees with daily catalog")
    # Anchor every short download in the physical day file BEFORE any sort.
    body = path.read_bytes()
    prefix_start = body.index((SNAP / "wider.mseed").read_bytes())
    for label in ("micro-909999", "micro-910000", "wider"):
        chunk = (SNAP / f"{label}.mseed").read_bytes()
        require(body.startswith(chunk, prefix_start), f"{label} is not the expected day slice")
    require(
        y.count == 273
        and not mseed.samples(SNAP / "wider.mseed", STREAM, y.start, y.end, STEP, complete=False),
        "the late record is no longer absent from the short download",
    )
    return {
        "records_received": len(raw),
        "records_in_day": in_day,
        "inside_day_samples": n,
        "outside_day_samples": sum(r.count for r in raw) - n,
        "sha256_i32le": h.hexdigest(),
        "backward_starts": len(reversals),
        "max_reversal_us": x.start - y.start,
        "short_responses_offset": prefix_start,
        "adjacent_records": [x.metadata(), y.metadata()],
    }


def collect(cache, items, inventory):
    groups = defaultdict(dict)
    selected = defaultdict(set)
    for name, row in items.items():
        if not name.endswith(".mseed"):
            continue
        scope = name.split("-")[0]
        q = parse_qs(urlsplit(row["url"]).query)
        date = DATES[scope]
        window_start, window_end = {
            "small": ("T10:31:00", "T10:35:00"),
            "single": ("T10:27:00", "T10:35:00"),
            "day": ("T00:00:00", "T00:00:00"),
            "tail": ("T10:27:00", "T00:00:00"),
        }.get(scope, ("T10:27:00", "T10:50:00"))
        end_date = "2025-04-29" if scope in ("tail", "day") else date
        require(
            q["start"] == [date + window_start] and q["end"] == [end_date + window_end],
            f"{name}: unexpected request bounds",
        )
        for station in q["sta"][0].split(","):
            selected[scope].add((q["net"][0], station, q["cha"][0]))
        found = scan(cache / name, date, inventory)
        for key in found:
            net, code, _, channel = key.split(".")
            require(
                q["net"] == [net]
                and q["cha"] == [channel]
                and (q["sta"] == ["*"] or code in q["sta"][0].split(",")),
                f"{name}: unexpected channel {key}",
            )
        require(not (groups[scope].keys() & found.keys()), f"{name}: repeated station request")
        groups[scope].update(found)
    expected = {(r["#Network"], r["Station"], r["Channel"]) for r in inventory.values()}
    for scope in ("before", "event", "after"):
        require(selected[scope] == expected, f"{scope}: incomplete candidate list")
    return groups


def advertised_counts(path, groups):
    """Test endpoint semantics on observed breaks before interpreting the seven spans."""
    data = {}
    boundaries = {}
    origin = stamp("2025-04-28T10:33:00Z")
    start = stamp("2025-04-28T10:33:30Z")
    end = start + 60 * US
    for line in path.read_text().splitlines()[1:]:
        net, station, loc, chan, quality, rate, a, b = line.split()
        k = f"{net}.{station}..{chan}"
        if stamp(a) <= origin < stamp(b) < origin + 60 * US:
            tr = groups["tail"][k]
            require(
                tr.first_break == stamp(b) - origin and tr.step == STEP,
                f"{k}: the reported Latest differs from the first absent instant",
            )
            boundaries[k] = {
                "latest": b,
                "last_sample_before_break": iso(origin + tr.first_break - tr.step),
            }
        if station not in {"ARES", "CELO", "CESP", "CGRY", "CLLI", "CTAV", "CFLI"}:
            continue
        require(
            k not in data and (loc, quality, float(rate)) == ("--", "D", 200.0),
            f"inspect the availability segments for {k}",
        )
        duration = min(stamp(b), end) - max(stamp(a), start)
        require(duration > 0 and not duration % STEP, f"{k}: invalid time grid")
        data[k] = duration // STEP
    require(
        len(boundaries) == 10
        and max(groups["tail"]["CA.CFLI..HNZ"].values)
        == stamp(boundaries["CA.CFLI..HNZ"]["last_sample_before_break"]) - origin,
        "availability endpoint comparison changed",
    )
    return data, boundaries


def summarize(groups, inventory, items, availability):
    event, small = groups["event"], groups["small"]
    eligible = {s: {k for k, t in group.items() if t.baseline} for s, group in groups.items()}
    active = eligible["event"]
    require(active == eligible["small"], "different baseline populations")
    matched = active & eligible["before"] & eligible["after"]
    blank = {k for k in active if not small[k].values}
    padded_blank = {k for k in active if not event[k].values}
    tail = groups["tail"] | groups["day"]
    require(
        set(tail) == blank
        and set(groups["tail"]) == padded_blank
        and set(groups["day"]) == {STREAM},
        "follow-up set disagrees with apparent gaps",
    )
    rows = []
    for k in sorted(inventory):

        def count(s, k=k):
            return len(groups[s][k].values) if k in groups[s] else ""

        def source(s, k=k):
            return groups[s][k].file if k in groups[s] else ""

        late = tail.get(k)
        if k in active:
            require(
                small[k].values.items() <= event[k].values.items(),
                f"conflicting wider response {k}",
            )
            if late:
                require(
                    event[k].values.items() <= late.values.items(), f"conflicting day response {k}"
                )
        row = {
            "stream": k,
            "rate_hz": int(float(inventory[k]["SampleRate"])),
            "baseline": int(k in active),
            "matched": int(k in matched),
            "narrow_count": count("small"),
            "padded_count": count("event"),
            "extended_count": len(late.values) if late else "",
            "before_count": count("before"),
            "after_count": count("after"),
            "extended_first_break_utc": iso(stamp("2025-04-28T10:33:00Z") + late.first_break)
            if late and late.first_break is not None
            else "",
            "narrow_id": source("small"),
            "padded_id": source("event"),
            "extended_id": late.file if late else "",
            "before_id": source("before"),
            "after_id": source("after"),
        }
        if late:
            row["extended_url"] = items[late.file]["url"]
            row["extended_sample_sha256_i32le"] = (
                hashlib.sha256(packed([late.values[t] for t in sorted(late.values)])).hexdigest()
                if late.values
                else ""
            )
        else:
            row["extended_url"] = row["extended_sample_sha256_i32le"] = ""
        rows.append(row)
    full = {k for k, t in tail.items() if len(t.values) == t.slots}
    partial = {k for k, t in tail.items() if 0 < len(t.values) < t.slots}
    remaining = blank - full - partial
    require(
        {k: len(tail[k].values) for k in full | partial} == availability,
        "recovered counts differ from availability under the end-exclusive convention",
    )
    require(
        hashlib.sha256(
            packed([tail[STREAM].values[t] for t in sorted(tail[STREAM].values)])
        ).hexdigest()
        == EXPECTED,
        "CESP day does not reproduce the snapshot",
    )
    require(
        all(len(small[k].values) == small[k].slots for k in active - blank),
        "new partial coverage in the narrow cohort",
    )
    totals = {
        "inventory": len(inventory),
        "active": len(active),
        "initially_empty": len(blank),
        "padded_empty": len(padded_blank),
        "recovered_complete": sorted(full),
        "recovered_partial": {k: len(tail[k].values) for k in sorted(partial)},
        "still_empty": len(remaining),
        "new_samples": sum(len(t.values) for t in tail.values()),
        "availability_matches_if_latest_exclusive": len(availability),
        "matched": len(matched),
        "matched_narrow_empty": len(blank & matched),
        "matched_empty_after_extension": len(remaining & matched),
        "matched_padded_empty": {
            s: sum(not groups[s][k].values for k in matched) for s in ("before", "event", "after")
        },
        "baselines": {k: len(eligible[k]) for k in ("before", "event", "after")},
    }
    return totals, rows


def recovery_ledger(cache, groups, rows, items):
    """Test one-parameter pairs, and give direct sources for every initially blank channel."""
    suspect = [row for row in rows if row["baseline"] and row["narrow_count"] == 0]
    rescued = [r for r in suspect if r["extended_count"]]
    require(
        set(groups["single"]) == {r["stream"] for r in rescued}
        and set(groups["repeat"]) == {STREAM},
        "unmatched single-channel checks",
    )
    output = [
        "# Every apparent gap",
        "",
        "28 April 2025, UTC. Count distinct samples inside **[10:33:30, 10:34:30)**. "
        "Numbers link directly to the original miniSEED downloads. Some are large. "
        "For pinned lengths and SHA-256 see the [source manifest](../study.lock.jsonl).",
        "",
        "## Holding everything except the end fixed",
        "",
        "These single-channel requests all start at 10:27:00. In each pair the entire shorter "
        "body is the byte-for-byte prefix of the longer return. Each row expects 12,000 samples.",
        "",
        "| Stream | End 10:35 | Longer end | Samples returned | Shared prefix (bytes) |",
        "| --- | ---: | --- | ---: | ---: |",
    ]
    for row in rescued:
        k = row["stream"]
        a = groups["single"][k]
        b = groups["repeat"][k] if k == STREAM else groups["tail"][k]
        short, long = items[a.file]["url"], items[b.file]["url"]
        require(
            short.rsplit("&end=", 1)[0] == long.rsplit("&end=", 1)[0]
            and "&end=" in short
            and "&end=" in long,
            f"uncontrolled query difference for {k}",
        )
        prefix = (cache / a.file).read_bytes()
        with (cache / b.file).open("rb") as file:
            require(prefix and file.read(len(prefix)) == prefix, f"prefix changed for {k}")
        require(
            a.baseline
            and b.baseline
            and not a.values
            and len(b.values) == row["extended_count"]
            and hashlib.sha256(packed([b.values[t] for t in sorted(b.values)])).hexdigest()
            == row["extended_sample_sha256_i32le"],
            f"single-channel check failed for {k}",
        )
        until = "10:50" if k == STREAM else "00:00 next day"
        output.append(
            f"| `{k}` | [0]({short}) | {until} | [{len(b.values):,}]({long}) | {len(prefix):,} |"
        )
    output.extend(
        [
            "",
            "## All initial blanks",
            "",
            "The first two columns are batch requests from 10:31\u201310:35 and 10:27\u201310:50. "
            "Extended queries run from 10:27 to the next UTC midnight, except CESP, which uses the full UTC day. "
            "A zero means no target samples in that response. "
            "See [all candidates and matched controls](coverage.csv) for the denominator.",
            "",
            "| Stream | Narrow | Padded | Extended |",
            "| --- | ---: | ---: | ---: |",
        ]
    )
    for row in suspect:
        cells = [
            f"[{row[scope + '_count']:,}]({items[row[scope + '_id']]['url']})"
            for scope in ("narrow", "padded", "extended")
        ]
        output.append(f"| `{row['stream']}` | " + " | ".join(cells) + " |")
    return "\n".join(output) + "\n"


def run(cache, links=None):
    replay()
    items = checked_manifest(cache, LOCK)
    load_traces(cache)
    inventory = read_inventory(cache)
    groups = collect(cache, items, inventory)
    advertised, boundaries = advertised_counts(cache / "availability-CA.txt", groups)
    totals, rows = summarize(groups, inventory, items, advertised)
    totals["availability_boundary_checks"] = boundaries
    day = day_report(cache / "day-CESP.mseed")
    with tempfile.TemporaryDirectory() as tmp:
        checks = documents(cache, Path(tmp))
        signals, curve, screen = grid_comparison(cache, Path(tmp), groups)
    if links:
        checked_manifest(links, LINKS)
        check_links(cache, links, groups)
    result = {"census": totals, "espinalbet": day, "documents": checks, "grid_comparison": signals}
    return {
        "study.json": json.dumps(result, indent=2, ensure_ascii=False) + "\n",
        "coverage.csv": csv_string(rows),
        "frequency.csv": csv_string(curve),
        "screen.csv": csv_string(screen),
        "recovery.md": recovery_ledger(cache, groups, rows, items),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache", type=Path, help="path for the 80 acquired sources")
    parser.add_argument("--fetch", action="store_true", help="fetch to a new directory (275 MB)")
    parser.add_argument(
        "--resume", action="store_true", help="with --fetch, reverify and reuse intact captures"
    )
    parser.add_argument(
        "--links",
        type=Path,
        help="optionally check the short links and mutable web card in a separate cache",
    )
    parser.add_argument(
        "--out", type=Path, help="save a new report directory instead of checking outputs"
    )
    args = parser.parse_args()
    if args.resume and not args.fetch:
        parser.error("--resume requires --fetch")
    if args.fetch:
        evidence.capture(
            LOCK, args.cache, hosts=APPROVED, timeout=100, pause=1.15, resume=args.resume
        )
        if args.links:
            evidence.capture(
                LINKS, args.links, hosts=[*APPROVED, "www.icgc.cat"], resume=args.resume
            )
    reports = run(args.cache, args.links)
    if args.out:
        args.out.mkdir(parents=True, exist_ok=False)
        for name, value in reports.items():
            (args.out / name).write_bytes(value.encode())
    else:
        for name, value in reports.items():
            require(
                (HERE / "results" / name).read_bytes() == value.encode(),
                f"derived output drifted: {name}",
            )
        print(f"PASS  All {len(reports)} reports reproduced from the pinned inputs.")
    print(json.dumps(json.loads(reports["study.json"])["census"], indent=2))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError) as exc:
        sys.exit(f"Study stopped. {exc}")
