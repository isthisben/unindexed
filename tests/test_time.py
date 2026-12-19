import json
import random

from tests.support import Sandbox
from unindexed import timeline


class TimeTests(Sandbox):
    def test_microsecond_boundary_and_offsets(self):
        parse = timeline.stamp
        self.assertEqual(
            parse("2025-04-28T12:33:21.535+02:00"), parse("2025-04-28T10:33:21.535000Z")
        )
        self.assertEqual(parse("2025-04-28T10:35:58.91Z") - parse("2025-04-28T10:35:58.909999Z"), 1)
        for t in [-86400000000, -999, -1, 0, 1, 5000, 2**53 + 1]:
            self.assertEqual(parse(timeline.iso(t)), t)
        for bad in [
            "12:00",
            "2024-01-01",
            "2024-01-01T00:00:00",
            "2024-01-01T00:00:60Z",
            "2024-01-01T00:00:00.1234567Z",
            "2024-01-01T00:00:00-00:00",
            "2024-01-01T00:00:00+02:60",
            None,
        ]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                parse(bad)

    def test_partition_against_discrete_oracle(self):
        rng = random.Random(137)
        for _ in range(120):

            def spans():
                return [
                    tuple(sorted(rng.sample(range(-30, 71), 2))) for _ in range(rng.randint(0, 7))
                ]

            left, right = spans(), spans()
            got = timeline.compare(left, right, -9, 39)
            self.assertEqual(sum(got["microseconds"].values()), 48)
            labels = ["neither", "left_only", "right_only", "both"]
            for i, k in enumerate(labels):
                expected = {
                    t
                    for t in range(-9, 39)
                    if any(a <= t < b for a, b in left) + 2 * any(a <= t < b for a, b in right) == i
                }
                actual = {
                    t
                    for a, b in got["spans"][k]
                    for t in range(timeline.stamp(a), timeline.stamp(b))
                }
                self.assertEqual(actual, expected)
                self.assertEqual(got["microseconds"][k], len(expected))

    def test_duplicate_and_out_of_order_record_diagnostics(self):
        def row(a, b, h=1, k="A"):
            return {
                "stream": k,
                "start": timeline.iso(a),
                "end": timeline.iso(b),
                "sha256": str(h) * 64,
            }

        p = self.jsonl("low", row(20, 40), row(-10, 10), row(20, 40, 2), row(5, 15, 1, "B"))
        q = self.jsonl("high", row(0, 30))
        out = self.cli(
            "compare", p, q, "--stream", "A", "--start", timeline.iso(0), "--end", timeline.iso(40)
        )
        rep = json.loads(out.stdout)
        self.assertEqual(
            rep["microseconds"], {"neither": 0, "both": 20, "right_only": 10, "left_only": 10}
        )
        for key in [
            "same_span_different_hash",
            "repeated_spans",
            "backward_starts",
            "other_stream_records",
        ]:
            self.assertEqual(rep["left"][key], 1)
        self.cli(
            "compare",
            p,
            q,
            "--stream",
            "missing",
            "--start",
            timeline.iso(0),
            "--end",
            timeline.iso(50),
            status=2,
        )
        with self.assertRaises(ValueError):
            timeline.union([(5, 4)])
        with self.assertRaises(ValueError):
            timeline.compare([], [], 5, 5)

    def anchors(self, rows):
        p = self.root / "anchors.csv"
        p.write_text("local_s,reference_s,role\n" + rows)
        return p

    def test_clock_only_fits_training_anchors(self):
        p = self.anchors("0,7,fit\n1000,1007.2,fit\n400,407.09,check\n")
        rep = timeline.clock(p, 0.02, [500, 1200])
        self.assertAlmostEqual(rep["drift_ppm"], 200)
        self.assertAlmostEqual(rep["offset_s"], 7)
        self.assertAlmostEqual(rep["max_abs_error_s"], 0.01)
        self.assertTrue(rep["within_tolerance"])
        self.assertAlmostEqual(rep["predictions"][0]["reference_s"], 507.1)
        self.assertEqual([x["extrapolated"] for x in rep["predictions"]], [False, True])
        fail = json.loads(
            self.cli("clock", p, "--tolerance", ".001", "--at", "500", status=1).stdout
        )
        self.assertFalse(fail["within_tolerance"])
        self.assertEqual(fail["predictions"], [])
        self.assertEqual(len(fail["anchors_sha256"]), 64)

    def test_clock_rejects_bad_anchors_and_limits(self):
        for rows in [
            "0,1,fit\n1,2,fit",
            "0,0,fit\n0,0,check\n1,1,fit",
            "0,3,fit\n1,2,fit\n2,1,check",
            "0,nan,fit\n1,2,fit\n2,3,check",
            "0,0,fit\n1,1,x\n2,2,check",
            "0,0,fit,ignored\n1,1,fit\n2,2,check",
        ]:
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                timeline.clock(self.anchors(rows), 0.5, [])
        with self.assertRaises(ValueError):
            timeline.clock(self.anchors(""), float("nan"), [0])
