"""Verify the standalone install and independently reconcile the public evidence ledgers."""

import csv
import hashlib
import json
import math
import re
import shutil
import struct
import subprocess
import sys
from statistics import median

from tests.support import CASE, REPO, SNAP, Sandbox
from unindexed import evidence
from unindexed.timeline import stamp


def csv_rows(file):
    with file.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


class Distribution(Sandbox):
    def test_waveform_check_works_outside_the_checkout_in_isolated_python(self):
        run = subprocess.run(
            [sys.executable, "-I", "-S", str(CASE / "waveforms.py")],
            check=True,
            capture_output=True,
            encoding="utf-8",
            timeout=10,
            cwd=self.root,
        )
        self.assertEqual(len(run.stdout.splitlines()), 7)
        self.assertIn("CFLI     105  Flix", run.stdout)
        self.assertEqual(run.stdout.count("12,000"), 6)

    def test_graphic_uses_every_sample_and_leaves_flix_incomplete(self):
        from waveforms import load_traces

        from launch.render import CENTER, trace_points

        traces = load_traces()
        self.assertEqual(sorted(map(len, traces.values())), [105] + [12000] * 6)
        self.assertEqual(
            (CASE / "traces/CESP.mseed").read_bytes(),
            (SNAP / "micro-910000.mseed").read_bytes()[5120:19456],
        )
        for code, values in traces.items():
            path = list(trace_points(values, 300, 30))
            self.assertEqual(len(path), len(values))
            # Compute elapsed time independently from the projected coordinates.
            for i, (x, y) in enumerate(path):
                angle = math.degrees(math.atan2(x - CENTER[0], CENTER[1] - y)) % 360
                self.assertAlmostEqual(angle / 4.5, i / 200, places=8)
            self.assertAlmostEqual(angle / 4.5, 0.520 if code == "CFLI" else 59.995)

    def test_graphic_rejects_bad_record_and_overlapping_source_ranges(self):
        from waveforms import TRACES, load_traces

        copy = self.root / "traces"
        shutil.copytree(TRACES, copy)
        path = copy / "CFLI.mseed"
        raw = path.read_bytes()
        path.write_bytes(raw[:-1] + bytes([raw[-1] ^ 1]))
        with self.assertRaisesRegex(ValueError, "excerpt bytes changed"):
            load_traces(folder=copy)
        path.write_bytes(raw)
        index = copy / "index.json"
        entries = json.loads(index.read_text())
        pair = next(e["ranges"] for e in entries if len(e["ranges"]) > 1)
        pair[1][0] = pair[0][0]
        index.write_text(json.dumps(entries))
        with self.assertRaisesRegex(ValueError, "invalid record range"):
            load_traces(folder=copy)

    def test_second_captures_match_each_pinned_response(self):
        originals = {}
        for path in [SNAP / "manifest.jsonl", CASE / "study.lock.jsonl", CASE / "links.lock.jsonl"]:
            originals.update(evidence.sources(path, sealed=True))
        repeat = csv_rows(CASE / "repeat-captures.csv")
        self.assertEqual(len(repeat), 93)
        self.assertEqual({r["id"] for r in repeat}, originals.keys())
        for row in repeat:
            pinned = originals[row["id"]]
            self.assertGreater(row["captured_utc"], pinned["captured_utc"])
            for key in ["status", "bytes", "sha256"]:
                self.assertEqual(row[key], str(pinned[key]))

    def test_self_contained_skill_install_and_no_overwrite(self):
        dest = self.root / "project with spaces" / ".agents/skills"
        cmd = [
            sys.executable,
            "-I",
            "-S",
            str(REPO / "install_skill.py"),
            "--skills-dir",
            str(dest),
        ]
        subprocess.run(cmd, check=True, capture_output=True, timeout=10, cwd=self.root)
        skill = dest / "unindexed"
        for name in (
            "SKILL.md",
            "agents/openai.yaml",
            "references/fieldwork.md",
            "references/tools.md",
            "LICENSE",
        ):
            self.assertTrue((skill / name).is_file())
        self.assertFalse(any(skill.rglob("*.egg-info")))
        run = subprocess.run(
            [
                sys.executable,
                "-I",
                "-S",
                str(skill / "scripts"),
                "verify",
                str(SNAP / "manifest.jsonl"),
            ],
            check=True,
            capture_output=True,
            timeout=10,
            cwd=self.root,
        )
        self.assertEqual(json.loads(run.stdout)["verified"], 9)
        (skill / "SKILL.md").write_text("preserve local edits")
        failure = subprocess.run(cmd, capture_output=True, timeout=10, cwd=self.root)
        self.assertNotEqual(failure.returncode, 0)
        self.assertEqual((skill / "SKILL.md").read_text(), "preserve local edits")

    def test_census_matches_all_reported_rows_and_download_links(self):
        items = evidence.sources(CASE / "study.lock.jsonl", sealed=True)
        self.assertEqual((len(items), sum(x["bytes"] for x in items.values())), (80, 274759590))
        totals = json.loads((CASE / "results/study.json").read_text())["census"]
        rows = csv_rows(CASE / "results/coverage.csv")
        self.assertEqual(len({r["stream"] for r in rows}), totals["inventory"])
        eligible = [r for r in rows if r["baseline"] == "1"]
        initial = [r for r in eligible if r["narrow_count"] == "0"]
        self.assertEqual((len(eligible), len(initial)), (77, 33))
        self.assertEqual(sum(r["padded_count"] == "0" for r in eligible), totals["padded_empty"])
        self.assertEqual(sum(int(r["extended_count"]) for r in initial), totals["new_samples"])
        self.assertEqual(sum(r["extended_count"] == "0" for r in initial), totals["still_empty"])
        self.assertEqual(
            sorted(
                r["stream"] for r in initial if int(r["extended_count"]) == 60 * int(r["rate_hz"])
            ),
            totals["recovered_complete"],
        )
        self.assertEqual(
            {
                r["stream"]: int(r["extended_count"])
                for r in initial
                if 0 < int(r["extended_count"]) < 60 * int(r["rate_hz"])
            },
            totals["recovered_partial"],
        )
        matched = [r for r in eligible if r["matched"] == "1"]
        self.assertEqual(len(matched), 71)
        for group, field in [("before", "before"), ("event", "padded"), ("after", "after")]:
            self.assertEqual(
                sum(r[field + "_count"] == "0" for r in matched),
                totals["matched_padded_empty"][group],
            )
        ledger = (CASE / "results/recovery.md").read_text()
        for row in initial:
            self.assertEqual(row["extended_url"], items[row["extended_id"]]["url"])
            for scope in ("narrow", "padded", "extended"):
                self.assertIn(items[row[scope + "_id"]]["url"], ledger)

    def test_signal_aggregates_and_closest_control(self):
        signals = json.loads((CASE / "results/study.json").read_text())["grid_comparison"]
        screen = csv_rows(CASE / "results/screen.csv")
        freq = csv_rows(CASE / "results/frequency.csv")
        self.assertEqual(len(screen), signals["screen_channels"])
        self.assertEqual(
            min(float(row[s + "_mean_abs_hz"]) for row in screen for s in ("before", "after")),
            signals["smallest_control_mean_abs_hz"],
        )
        ranked = sorted(screen, key=lambda r: float(r["event_mean_abs_hz"]))
        self.assertEqual({r["stream"] for r in ranked[:2]}, set(signals["stations"]))
        for station, details in signals["stations"].items():
            subset = [r for r in freq if r["stream"] == station]
            self.assertEqual(len(subset), 27)
            error = [float(r["abs_diff_hz"]) for r in subset]
            self.assertEqual(median(error), details["median_abs_difference_hz"])
            self.assertEqual(max(error), details["max_abs_difference_hz"])
            for r in subset:
                self.assertAlmostEqual(
                    abs(float(r["peak_hz"]) - float(r["chart_hz_approx"])),
                    float(r["abs_diff_hz"]),
                    delta=0.010001,
                )

    def test_available_until_is_one_step_after_last_sample(self):
        totals = json.loads((CASE / "results/study.json").read_text())["census"]
        checks = totals["availability_boundary_checks"]
        self.assertEqual(len(checks), 10)
        for pair in checks.values():
            self.assertEqual(stamp(pair["latest"]) - stamp(pair["last_sample_before_break"]), 5000)
        start = stamp("2025-04-28T10:33:30Z")
        endpoint = checks["CA.CFLI..HNZ"]
        self.assertEqual((stamp(endpoint["last_sample_before_break"]) - start) // 5000 + 1, 105)

    def test_published_links_and_graphic(self):
        urls = set()
        for lock in [CASE / "study.lock.jsonl", CASE / "links.lock.jsonl", SNAP / "manifest.jsonl"]:
            urls.update(r["url"] for r in evidence.sources(lock, sealed=True).values())
        # Every public station link in the guide must refer to a captured response.
        guide = (REPO / "launch/README.md").read_text()
        self.assertIn("[View the full-size graphic](blackout.png)", guide)
        for key in ("minute.mseed", "wider.mseed", "availability.txt"):
            self.assertIn(evidence.sources(SNAP / "manifest.jsonl", sealed=True)[key]["url"], guide)
        for path in [
            REPO / "README.md",
            CASE / "README.md",
            REPO / "launch/README.md",
            REPO / "NOTICE.md",
        ]:
            for dest in re.findall(r"\]\(([^)]+)\)", path.read_text()):
                if dest.startswith("https://"):
                    if "/fdsnws/" in dest or "/eidaws/" in dest:
                        self.assertIn(dest.split("#")[0], urls)
                else:
                    self.assertTrue((path.parent / dest.split("#")[0]).exists(), dest)
        art = (REPO / "launch/blackout.png").read_bytes()
        self.assertEqual(art[:8], b"\x89PNG\r\n\x1a\n")
        self.assertEqual(struct.unpack_from(">II", art, 16), (1600, 1840))

    def test_dated_literature_screen(self):
        rows = csv_rows(CASE / "search/openalex.csv")
        self.assertEqual(len(rows), len({r["openalex"] for r in rows}))
        self.assertEqual(len(rows), 305)
        self.assertEqual(sum(r["broad"] == "1" for r in rows), 302)
        self.assertEqual(sum("1" in (r["terms_a"], r["terms_b"]) for r in rows), 14)
        requests = list(evidence.lines(CASE / "search/queries.jsonl"))
        self.assertEqual(sum(r["returned"] for r in requests[:4]), 302)
        for i, column in enumerate(("terms_a", "terms_b"), 4):
            self.assertEqual(sum(int(r[column]) for r in rows), requests[i]["total"])

    def test_card_excerpt_agrees_with_lock_and_byte_range(self):
        card = json.loads((CASE / "station-card.json").read_text())
        record = evidence.sources(CASE / "links.lock.jsonl", sealed=True)["card.html"]
        for field in ("url", "bytes", "sha256"):
            self.assertEqual(card[field], record[field])
        text = card["excerpt_utf8"].encode()
        a, b = card["byte_range"]
        self.assertEqual(len(text), b - a)
        self.assertEqual(hashlib.sha256(text).hexdigest(), card["excerpt_sha256"])
