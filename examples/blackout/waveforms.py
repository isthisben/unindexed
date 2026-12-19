"""Verify the seven launch traces, optionally against the original full responses."""

from __future__ import annotations

import csv
import hashlib
import json
import sys
from pathlib import Path

if __name__ == "__main__":
    # In isolated mode Python leaves the script's own directory off sys.path.
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from replay import END, HERE, START, STEP, evidence, mseed, packed, recover, require

# ICGC 2025 bulletin, Table 1, PDF pp. 9-10. Order runs outside to inside.
STATIONS = {
    "CESP": "Espinalbet",
    "CLLI": "Llívia",
    "CTAV": "Tavertet",
    "ARES": "Montsec",
    "CGRY": "Granyena",
    "CELO": "Sant Celoni",
    "CFLI": "Flix",
}
TRACES = HERE / "traces"
SLOTS = (END - START) // STEP


def load_traces(cache=None, *, folder=TRACES):
    """Return actual counts in chronological order. Reject any internal gap."""
    index = json.loads((folder / "index.json").read_text(encoding="utf-8"))
    locked = evidence.sources(HERE / "study.lock.jsonl", sealed=True)
    with (HERE / "results/coverage.csv").open(encoding="utf-8", newline="") as file:
        rows = {r["stream"]: r for r in csv.DictReader(file) if r["extended_sample_sha256_i32le"]}
    require(
        len(index) == len(STATIONS)
        and {e["station"] for e in index} == STATIONS.keys()
        and rows.keys() == {f"CA.{code}..HNZ" for code in STATIONS},
        "station set changed",
    )
    traces = {}
    for entry in index:
        code = entry["station"]
        stream = f"CA.{code}..HNZ"
        row = rows[stream]
        source = locked[row["extended_id"]]
        require(
            stream == entry["stream"]
            and entry["source_id"] == row["extended_id"]
            and entry["url"] == row["extended_url"] == source["url"]
            and row["narrow_count"] == "0"
            and row["rate_hz"] == "200",
            f"{code}: source or baseline changed",
        )
        path = folder / f"{code}.mseed"
        body = path.read_bytes()
        require(
            hashlib.sha256(body).hexdigest() == entry["excerpt_sha256"],
            f"{code}: excerpt bytes changed",
        )
        # Range endpoints are zero-based, end-exclusive offsets in the original file.
        previous = position = 0
        for start, end in entry["ranges"]:
            require(
                previous <= start < end <= source["bytes"] and not (start % 512 or end % 512),
                f"{code}: invalid record range",
            )
            if cache is not None:
                with (cache / row["extended_id"]).open("rb") as file:
                    file.seek(start)
                    require(
                        file.read(end - start) == body[position : position + end - start],
                        f"{code}: record bytes differ from complete response",
                    )
            position += end - start
            previous = end
        require(position == len(body), f"{code}: incomplete ranges")
        require(
            all(
                r.stream == stream and r.step == STEP and r.start < END and r.end > START
                for r in mseed.records(path)
            ),
            f"{code}: unrelated record",
        )
        samples = mseed.samples(path, stream, START, END, STEP, complete=False)
        n = 105 if code == "CFLI" else SLOTS
        require(
            int(row["extended_count"]) == n
            and list(samples) == list(range(START, START + n * STEP, STEP)),
            f"{code}: sample times changed",
        )
        digest = hashlib.sha256(packed(samples.values())).hexdigest()
        require(
            digest == entry["sample_sha256_i32le"] == row["extended_sample_sha256_i32le"],
            f"{code}: decoded samples changed",
        )
        traces[code] = tuple(samples.values())
    require(traces["CESP"] == tuple(recover().values()), "one-microsecond recovery differs")
    require(sum(map(len, traces.values())) == 72_105, "recovery total changed")
    return traces


if __name__ == "__main__":
    for station, values in load_traces().items():
        print(f"{station}  {len(values):>6,}  {STATIONS[station]}")
