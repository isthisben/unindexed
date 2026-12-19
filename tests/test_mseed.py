"""Independent, tiny hand-packed records and unmodified real archive failures."""

import hashlib
import json
import shutil
import struct
import subprocess
import sys

from tests.support import CASE, SNAP, Sandbox
from unindexed import evidence, mseed, receipt, timeline

# Imports are relative to the installed layout set in tests.support.
import replay  # isort: skip

STREAM = "YY.TEST..BHZ"
START = timeline.stamp("2024-12-31T23:59:59Z")


def record(*, frac=0, first=20, corr=0, usec=0, flags=0, rate=100, multiplier=1):
    """Steim1 vector [20, 23, 21, 20], d0 deliberately nonzero, four signed bytes."""
    buf = bytearray(256)
    buf[:20] = b"000001D TEST   BHZYY"
    struct.pack_into(">HHBBBxHHhh", buf, 20, 2024, 366, 23, 59, 59, frac, 4, rate, multiplier)
    struct.pack_into(">BBBBiHH", buf, 36, flags, 0, 0, 2, corr, 64, 48)
    struct.pack_into(">HHBBBB", buf, 48, 1000, 56, 10, 1, 8, 0)
    struct.pack_into(">HHBbBB", buf, 56, 1001, 0, 80, usec, 0, 1)
    struct.pack_into(">Iii4b", buf, 64, 1 << 24, first, first, 9, 3, -2, -1)
    return bytes(buf)


class MiniSeedTests(Sandbox):
    def write(self, data):
        file = self.root / "data.mseed"
        file.write_bytes(data)
        return file

    def test_signed_differences_correction_and_end(self):
        p = self.write(record(corr=4, usec=-12) + record(corr=4, usec=-12, flags=2))
        a, b = mseed.records(p)
        self.assertEqual(a.stream, STREAM)
        self.assertEqual(a.start, START + 388)
        self.assertEqual(a.values(), [20, 23, 21, 20])
        self.assertEqual(b.start, START - 12)
        self.assertEqual(b.end, b.start + 40_000)
        self.assertEqual(b.offset, 256)
        self.assertEqual(b.metadata()["encoding"], "Steim1")
        self.assertEqual(b.metadata()["sha256"], hashlib.sha256(p.read_bytes()[256:]).hexdigest())

    def test_rate_reciprocal_and_invalid_headers(self):
        r = next(mseed.records(self.write(record(rate=-2, multiplier=4))))
        self.assertEqual(r.step, 500_000)
        orig = record()
        for bad in [
            orig[:-1],
            orig[:15],
            orig + b"bad",
            record(rate=3),
            record(rate=0),
            record(flags=16),
            record(frac=10000),
            record(multiplier=0),
        ]:
            with self.assertRaises(ValueError):
                list(mseed.records(self.write(bad)))
        for index, v in [(6, 0), (24, 24), (26, 60), (39, 7), (52, 5), (53, 0), (54, 17), (56, 1)]:
            with self.subTest(index=index), self.assertRaises(ValueError):
                list(mseed.records(self.write(orig[:index] + bytes([v]) + orig[index + 1 :])))

    def test_steim1_and_steim2_packing_shapes(self):
        for codec, control, word, expected in [
            (10, 2, 0xFFFF0002, [-1, 2]),
            (10, 3, 0xFFFFFFFB, [-5]),
            (11, 1, 0x01FF0180, [1, -1, 1, -128]),
            (11, 2, 0x7FFFFFFF, [-1]),
            (11, 2, 0xBFFFFFFF, [-1] * 2),
            (11, 2, 0xFFFFFFFF, [-1] * 3),
            (11, 3, 0x3FFFFFFF, [-1] * 5),
            (11, 3, 0x7FFFFFFF, [-1] * 6),
            (11, 3, 0x8FFFFFFF, [-1] * 7),
        ]:
            frame = struct.pack(">4I48x", control << 24, 0, 0, word)
            self.assertEqual(list(mseed._differences(frame, codec)), expected)
        for code, word in [(2, 0), (3, 0xFFFFFFFF)]:
            with self.assertRaisesRegex(ValueError, "reserved"):
                list(mseed._differences(struct.pack(">4I48x", code << 24, 0, 0, word), 11))

    def test_counts_and_integration_constants_must_agree(self):
        for offset, replacement in [
            (30, b"\0\3"),
            (30, b"\0\5"),
            (64, b"\0"),
            (64, b"\x81"),
            (75, b"\x01"),
        ]:
            raw = bytearray(record())
            raw[offset : offset + len(replacement)] = replacement
            with self.subTest(offset=offset), self.assertRaises(ValueError):
                next(mseed.records(self.write(raw))).values()
        with self.assertRaisesRegex(ValueError, "overflow"):
            next(mseed.records(self.write(record(first=2**31 - 1)))).values()

    def test_deduplication_sort_clipping_and_conflict(self):
        p = self.write(record(frac=400) + record() + record())
        out = mseed.samples(p, STREAM, START + 10_000, START + 70_000, 10_000)
        self.assertEqual(list(out.values()), [23, 21, 20, 20, 23, 21])
        self.assertEqual(list(out), list(range(START + 10_000, START + 70_000, 10_000)))
        self.write(record() + record(first=30))
        with self.assertRaisesRegex(ValueError, "conflicting"):
            mseed.samples(p, STREAM, START, START + 40_000, 10_000)
        self.write(record(usec=1))
        with self.assertRaisesRegex(ValueError, "off-grid"):
            mseed.samples(p, STREAM, START, START + 40_000, 10_000)
        self.write(record())
        with self.assertRaisesRegex(ValueError, "incomplete"):
            mseed.samples(p, STREAM, START, START + 50_000, 10_000)
        with self.assertRaisesRegex(ValueError, "invalid sample grid"):
            mseed.samples(p, STREAM, START, START + 40_001, 10_000)

    def test_measured_holes_survive_partial_window(self):
        path = self.write(record(frac=400))
        spec = self.jsonl("sources", {"id": path.name, "url": "https://observatory.example/data"})
        folder = self.root / "verified"
        evidence.capture(spec, folder, local=self.root)
        request = (timeline.iso(START), timeline.iso(START + 100_000))
        result = receipt.make(
            folder / "manifest.jsonl", path.name, window=request, stream=STREAM, rate=100
        )
        measured = result["measured"]
        self.assertEqual(measured["observed"], 4)
        self.assertEqual(result["declared"]["expected"], 10)
        self.assertEqual(
            measured["missing_spans"],
            [
                [request[0], timeline.iso(START + 40_000)],
                [timeline.iso(START + 80_000), request[1]],
            ],
        )
        with self.assertRaisesRegex(ValueError, "absent"):
            receipt.make(
                folder / "manifest.jsonl", path.name, window=request, stream="XX", rate=100
            )


class RealCase(Sandbox):
    def test_offline_snapshot_equals_committed_report(self):
        report = replay.replay()
        self.assertEqual(report, json.loads((CASE / "results/minute.json").read_text()))
        self.assertEqual(report["end_change_us"], 1)
        self.assertEqual(report["backward_step_us"], 150330000)
        self.assertEqual(report["contributing_records"], 28)
        self.assertEqual(
            report["sample_sha256_i32le"],
            "5b3c775856e05acb15d9071f25f8a1b3ac510710972cfce39e39cdf8a006e104",
        )
        self.assertEqual(
            list(replay.recover().values())[:5], [205433, 205465, 205458, 205455, 205508]
        )
        checks = evidence.verify(SNAP / "manifest.jsonl")
        self.assertEqual(checks["empty"], ["minute.mseed"])
        self.assertEqual(len(checks["duplicates"]), 2)

    def test_cli_measures_empty_and_complete_downloads(self):
        window = [
            "--window",
            timeline.iso(replay.START),
            timeline.iso(replay.END),
            "--stream",
            replay.STREAM,
            "--rate-hz",
            "200",
        ]
        for file, count in [("minute", 0), ("micro-909999", 0), ("micro-910000", 12000)]:
            out = self.cli("receipt", SNAP / "manifest.jsonl", file + ".mseed", *window)
            row = json.loads(out.stdout)
            self.assertEqual(row["declared"]["expected"], 12000)
            if file == "minute":
                self.assertEqual((row["status"], row["bytes"]), (204, 0))
                self.assertIsNone(row["measured"])
                continue
            self.assertEqual(row["measured"]["observed"], count)
            self.assertEqual(
                row["measured"]["sample_sha256_i32le"], replay.EXPECTED if count else None
            )
        out = self.cli(
            "compare",
            SNAP / "micro-909999.mseed",
            SNAP / "micro-910000.mseed",
            "--start",
            window[1],
            "--end",
            window[2],
            "--stream",
            replay.STREAM,
        )
        self.assertEqual(json.loads(out.stdout)["microseconds"]["right_only"], 60_000_000)
        rows = self.cli("records", SNAP / "micro-910000.mseed", "--decode").stdout.splitlines()
        self.assertEqual(len(rows), 43)
        self.assertEqual(json.loads(rows[10])["offset"], 5120)

    def test_empty_body_cannot_measurably_establish_an_unrelated_gap(self):
        wrong = receipt.make(
            SNAP / "manifest.jsonl",
            "minute.mseed",
            stream="ES.EXVI3..HNZ",
            window=("2024-01-01T00:00:00Z", "2024-01-01T00:01:00Z"),
            rate=200,
        )
        self.assertEqual(wrong["declared"]["stream"], "ES.EXVI3..HNZ")
        self.assertIsNone(wrong["measured"])
        self.assertNotIn("missing_spans", json.dumps(wrong))
        with self.assertRaisesRegex(ValueError, "grid"):
            receipt.make(
                SNAP / "manifest.jsonl",
                "minute.mseed",
                stream=replay.STREAM,
                rate=200,
                window=(timeline.iso(replay.END), timeline.iso(replay.START)),
            )

    def test_changed_body_or_resealed_link_fails(self):
        copied = self.root / "input"
        shutil.copytree(SNAP, copied)
        source = copied / "end59.mseed"
        source.write_bytes(b"\0" + source.read_bytes()[1:])
        with self.assertRaisesRegex(ValueError, "differs"):
            replay.replay(copied)
        shutil.copyfile(SNAP / source.name, source)
        mf = copied / "manifest.jsonl"
        mf.write_text(mf.read_text().replace("ws.icgc.cat", "different.example", 1))
        with self.assertRaisesRegex(ValueError, "url changed"):
            replay.replay(copied)

    def test_run_proof_outside_repo_without_site_packages(self):
        out = subprocess.run(
            [sys.executable, "-I", "-S", str(CASE / "replay.py"), "--json"],
            check=True,
            capture_output=True,
            timeout=10,
            cwd=self.root,
        )
        self.assertEqual(json.loads(out.stdout)["sample_sha256_i32le"], replay.EXPECTED)
