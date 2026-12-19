import json

from tests.support import Sandbox
from unindexed import catalog, evidence, receipt


class CatalogTests(Sandbox):
    def setUp(self):
        super().setUp()
        self.page = {"id": "scan.pdf", "url": "https://records.example/doc"}
        self.sound = {"id": "reel.flac", "url": "https://records.example/reel"}
        src = self.jsonl("sources", self.page, self.sound)
        for row in [self.page, self.sound]:
            (self.root / row["id"]).write_bytes(b"synthetic stand-in for an original")
        out = self.root / "capture"
        evidence.capture(src, out, local=self.root)
        self.mf = out / "manifest.jsonl"
        self.db = self.root / "search # report.sqlite"
        self.rec = {"source": "scan.pdf", "text": "café  ﬁgure inter-\n  rupted", "page": 3}

    def test_transcript_and_ocr_hits_link_to_untouched_originals(self):
        sound = {
            "source": "reel.flac",
            "text": "CAFÉ. Figure interrupted",
            "start_s": 2.5,
            "end_s": 3.6,
        }
        segments = self.jsonl("segments", self.rec, sound)
        out = catalog.build(self.mf, segments, self.db)
        self.assertEqual(out["segments"], 2)
        results = list(catalog.search(self.db, "cafe figure interrupted", 10))
        self.assertEqual(len(results), 2)
        self.assertEqual(results[0]["text"], self.rec["text"])
        self.assertEqual(results[0]["locator_url"], "https://records.example/doc#page=3")
        self.assertEqual(results[1]["locator_url"], "https://records.example/reel#t=2.5,3.6")
        self.assertEqual(results[1]["line"], 2)
        self.assertEqual(results[1]["segments_sha256"], evidence.digest(segments))
        self.assertEqual(results[1]["sha256"], evidence.digest(self.root / "reel.flac"))
        self.assertEqual(list(catalog.search(self.db, 'absent" OR "cafe', 3)), [])
        with self.assertRaises(FileExistsError):
            catalog.build(self.mf, segments, self.db)
        compact = json.loads(
            self.cli("search", self.db, "cafe", "--limit", "1", "--compact").stdout
        )
        self.assertNotIn("text", compact)
        self.assertIn("normalized_excerpt", compact)
        self.assertEqual(receipt.make(self.mf, "scan.pdf", page=3)["declared"]["page"], 3)
        timed = receipt.make(self.mf, "reel.flac", seconds=(2.5, 3.6))
        self.assertEqual(timed["declared"]["locator_url"], results[1]["locator_url"])

    def test_page_splitting_preserves_offsets_and_fails_bad_encoding(self):
        p = self.root / "ocr"
        p.write_bytes("Älpha\f \f\u2013 café\f".encode("cp1252"))
        with self.assertRaises(UnicodeDecodeError):
            list(catalog.pages("scan.pdf", p, "utf-8"))
        self.assertEqual(
            list(catalog.pages("scan.pdf", p, "cp1252")),
            [
                {"source": "scan.pdf", "page": 1, "text": "Älpha"},
                {"source": "scan.pdf", "page": 3, "text": "\u2013 café"},
            ],
        )
        p.write_bytes(b"looks\x00binary")
        with self.assertRaises(ValueError):
            list(catalog.pages("scan.pdf", p, "utf-8"))

    def test_failed_index_does_not_leave_a_database(self):
        for bad in [
            dict(self.rec, source="ghost"),
            dict(self.rec, page=True),
            dict(self.rec, page=0),
            dict(self.rec, start_s=3),
            dict(self.rec, text=" \n "),
            {"source": "scan.pdf", "start_s": 0, "end_s": 0, "text": "abc"},
        ]:
            with self.subTest(row=bad), self.assertRaises(ValueError):
                catalog.build(self.mf, self.jsonl("segments", self.rec, bad), self.db)
            self.assertFalse(self.db.exists())
        with self.assertRaises(ValueError):
            catalog.build(self.mf, self.jsonl("empty"), self.db)
        for term, n in [("??", 10), ("a", 0), ("a", 1001)]:
            with self.assertRaises(ValueError):
                list(catalog.search(self.db, term, n))
        self.assertFalse(self.db.exists())
