import hashlib
import io
import json
from unittest.mock import patch
from urllib.error import HTTPError

from tests.support import Sandbox
from unindexed import evidence, receipt

URL = "https://archive.example.org/f"
SPEC = {"id": "data.bin", "url": URL}


class Response(io.BytesIO):
    def __init__(self, data, status=200, **headers):
        super().__init__(data)
        self.status = status
        self.headers = headers


class Acquisitions(Sandbox):
    def setUp(self):
        super().setUp()
        self.spec = self.jsonl("urls.jsonl", SPEC)
        self.out = self.root / "raw"
        self.hosts = ["archive.example.org"]

    def test_inventory_preserves_duplicate_aliases_and_suspect_files(self):
        raw = self.out
        raw.mkdir()
        (raw / "a.pdf").write_bytes(b" <html>denied")
        (raw / "a.txt").write_bytes(b" <html>denied")
        (raw / "b.pdf").write_bytes(b"no signature")
        (raw / "c").write_bytes(b"")
        (raw / "again").symlink_to(raw / "b.pdf")
        report = evidence.inventory(raw)
        self.assertEqual(report["files"], 4)
        self.assertIn(["a.pdf", "a.txt"], report["by_sha256"].values())
        self.assertEqual(
            {x[0] for x in report["warnings"]}, {"a.pdf", "a.txt", "b.pdf", "c", "again"}
        )

    def test_import_copies_and_records_provenance(self):
        p = self.root / "data.bin"
        p.write_bytes(b"12345")
        evidence.capture(self.spec, self.out, local=self.root, limit=5)
        p.write_bytes(b"x")
        mf = self.out / "manifest.jsonl"
        self.assertEqual(evidence.verify(mf)["verified"], 1)
        data = receipt.make(mf, "data.bin", byte_range=(1, 3))
        self.assertEqual(data["status"], "import")
        self.assertEqual(data["measured"]["range_sha256"], hashlib.sha256(b"23").hexdigest())
        for bounds in [(-1, 1), (2, 2), (4, 6)]:
            with self.assertRaises(ValueError):
                receipt.make(mf, "data.bin", byte_range=bounds)
        with self.assertRaises(FileExistsError):
            evidence.capture(self.spec, self.out, local=self.root)
        (self.out / "data.bin").write_bytes(b"12346")
        with self.assertRaisesRegex(ValueError, "differs"):
            evidence.verify(mf)
        with self.assertRaises(ValueError):
            receipt.make(mf, "data.bin")

    def test_host_gate_applies_to_entire_list_before_requests(self):
        inputs = self.jsonl(
            "bad.jsonl", SPEC, {"id": "two", "url": "https://archive.example.org.fake/x"}
        )
        with patch.object(evidence, "build_opener") as opener:
            with self.assertRaisesRegex(ValueError, "--host"):
                evidence.capture(inputs, self.out, hosts=self.hosts)
            opener.assert_not_called()
        self.assertFalse(self.out.exists())

    def test_rejects_bad_ids_and_ambiguous_urls(self):
        for name in ["../copy", "/a", "foo/", "a\\b", "mAnifest.jsonl", "x.", ".hidden", "", None]:
            with self.subTest(name=name), self.assertRaises(ValueError):
                evidence.sources(self.jsonl("bad", dict(SPEC, id=name)))
        for url in [
            "http://archive.example.org",
            "https://user:token@host/",
            "https://host:404/x",
            "file:///test",
            URL + "#t=1",
            URL + " a",
            URL + "\r\nheader",
        ]:
            with self.subTest(url=url), self.assertRaises(ValueError):
                evidence.sources(self.jsonl("bad", dict(SPEC, url=url)))
        with self.assertRaisesRegex(ValueError, "duplicate"):
            evidence.sources(self.jsonl("bad", SPEC, dict(SPEC, id="DATA.BIN")))
        self.spec.write_text('{"id":"a","id":"b","url":"https://host.test"}\n')
        with self.assertRaisesRegex(ValueError, "duplicate JSON key"):
            evidence.sources(self.spec)

    def test_selective_capture_204_and_two_identical_payloads(self):
        inp = self.jsonl(
            "three",
            SPEC,
            dict(SPEC, id="other", url=URL + "2"),
            dict(SPEC, id="empty", url=URL + "3"),
        )
        with patch.object(evidence, "build_opener") as fn:
            fn.return_value.open.side_effect = [
                Response(b"abc", **{"Content-Length": "3", "ETag": '"7"'}),
                Response(b"abc"),
                Response(b"", 204),
            ]
            result = evidence.capture(inp, self.out, hosts=self.hosts, pause=0)
        self.assertEqual(
            result, {"verified": 3, "duplicates": [["data.bin", "other"]], "empty": ["empty"]}
        )
        mf = self.out / "manifest.jsonl"
        rows = evidence.sources(mf, sealed=True)
        self.assertEqual(rows["data.bin"]["etag"], '"7"')
        self.assertEqual(rows["empty"]["status"], 204)
        self.assertEqual(fn.return_value.open.call_count, 3)
        self.assertFalse((self.out / ".capture.partial").exists())
        with self.assertRaises(ValueError):
            receipt.make(mf, "empty", page=1)

    def test_rejects_oversize_incomplete_or_drifted_responses(self):
        cases = [
            (Response(b"abcd"), {}),
            (Response(b"x", **{"Content-Length": "2"}), {}),
            (Response(b"x", **{"Content-Length": "10"}), {}),
            (Response(b"abc"), {"sha256": "0" * 64}),
            (Response(b""), {"status": 204}),
            (Response(b"x", 204), {}),
            (Response(b"x", 206), {}),
        ]
        for n, (response, extra) in enumerate(cases):
            d = self.root / f"case{n}"
            with self.subTest(n=n), patch.object(evidence, "build_opener") as fn:
                fn.return_value.open.return_value = response
                spec = self.jsonl("pinned", dict(SPEC, **extra))
                with self.assertRaises(ValueError):
                    evidence.capture(spec, d, hosts=self.hosts, limit=3)
                self.assertEqual([x.name for x in d.iterdir()], [".capture.partial"])
                self.assertTrue(response.closed)

    def test_no_redirect_following_or_retry(self):
        self.assertIsNone(
            evidence._DirectOnly().redirect_request(None, None, 302, "", {}, URL + "2")
        )
        with patch.object(evidence, "build_opener") as fn:
            fn.return_value.open.side_effect = HTTPError(URL, 302, "redirect", {}, None)
            with self.assertRaisesRegex(OSError, "data.bin"):
                evidence.capture(self.spec, self.out, hosts=self.hosts)
            fn.return_value.open.assert_called_once()

    def test_interrupted_batch_retains_only_completed_receipts(self):
        inp = self.jsonl("two", SPEC, dict(SPEC, id="fail"))
        with patch.object(evidence, "build_opener") as fn:
            fn.return_value.open.side_effect = [Response(b"a"), TimeoutError("timeout")]
            with self.assertRaises(OSError):
                evidence.capture(inp, self.out, hosts=self.hosts, pause=0)
        self.assertEqual(evidence.verify(self.out / ".capture.partial")["verified"], 1)
        self.assertFalse((self.out / "manifest.jsonl").exists())
        self.assertFalse((self.out / "fail").exists())

    def test_import_and_verify_refuse_symlinks(self):
        alias = self.root / "data.bin"
        alias.symlink_to(self.spec)
        with self.assertRaisesRegex(ValueError, "regular"):
            evidence.capture(self.spec, self.out, local=self.root)
        mf = self.jsonl(
            "local.jsonl",
            dict(
                SPEC, bytes=0, status="import", sha256="0" * 64, captured_utc="2025-01-01T00:00:00Z"
            ),
        )
        with self.assertRaisesRegex(ValueError, "regular"):
            evidence.verify(mf)

    def test_malformed_manifests_and_limits(self):
        for raw in ["", "[]", "broken", "null", "1"]:
            self.spec.write_text(raw)
            with self.assertRaises(ValueError):
                evidence.sources(self.spec)
        for extra in [
            dict(status=200.0),
            dict(bytes=True),
            dict(bytes=-1),
            dict(status=204, bytes=2),
            dict(sha256="x" * 64),
        ]:
            with self.assertRaises(ValueError):
                evidence.sources(self.jsonl("bad", dict(SPEC, **extra)))
        self.spec.write_text(json.dumps(SPEC))
        for kw in [dict(limit=0), dict(pause=float("nan")), dict(timeout=-1)]:
            with self.assertRaisesRegex(ValueError, "limits"):
                evidence.capture(self.spec, self.out, hosts=self.hosts, **kw)

    def test_resume_rehashes_prefix_and_only_fetches_missing_rows(self):
        plan = self.jsonl("two", SPEC, dict(SPEC, id="b", url=URL + "2"))
        with patch.object(evidence, "build_opener") as fn:
            fn.return_value.open.side_effect = [Response(b"a"), TimeoutError("timeout")]
            with self.assertRaises(OSError):
                evidence.capture(plan, self.out, hosts=self.hosts, pause=0)
        first = (self.out / ".capture.partial").read_bytes()
        with patch.object(evidence, "build_opener") as fn:
            fn.return_value.open.return_value = Response(b"b")
            result = evidence.capture(plan, self.out, hosts=self.hosts, resume=True, pause=0)
            self.assertEqual(result["verified"], 2)
            fn.return_value.open.assert_called_once()
            self.assertEqual(fn.return_value.open.call_args[0][0].full_url, URL + "2")
        self.assertTrue((self.out / "manifest.jsonl").read_bytes().startswith(first))
        with patch.object(evidence, "build_opener") as fn:
            self.assertEqual(
                evidence.capture(plan, self.out, hosts=self.hosts, resume=True), result
            )
            fn.assert_not_called()

    def test_resume_refuses_tampering_unlisted_files_and_changed_spec(self):
        plan = self.jsonl("two", SPEC, dict(SPEC, id="b", url=URL + "2"))
        with patch.object(evidence, "build_opener") as fn:
            fn.return_value.open.side_effect = [Response(b"a"), TimeoutError("timeout")]
            with self.assertRaises(OSError):
                evidence.capture(plan, self.out, hosts=self.hosts, pause=0)
        original = (self.out / ".capture.partial").read_bytes()
        with patch.object(evidence, "build_opener") as fn:
            for change in (dict(url=URL + "/new"), dict(sha256="0" * 64), dict(id="new")):
                new = self.jsonl("changed", dict(SPEC, **change), dict(SPEC, id="b", url=URL + "2"))
                with self.assertRaises(ValueError):
                    evidence.capture(new, self.out, hosts=self.hosts, resume=True)
            orphan = self.out / "orphan"
            orphan.touch()
            with self.assertRaisesRegex(ValueError, "unlisted"):
                evidence.capture(plan, self.out, hosts=self.hosts, resume=True)
            orphan.unlink()
            (self.out / "data.bin").write_bytes(b"b")
            with self.assertRaisesRegex(ValueError, "differs"):
                evidence.capture(plan, self.out, hosts=self.hosts, resume=True)
            fn.assert_not_called()
        self.assertEqual((self.out / ".capture.partial").read_bytes(), original)

    def test_resume_after_first_file_failure(self):
        with patch.object(evidence, "build_opener") as fn:
            fn.return_value.open.side_effect = [TimeoutError("timeout"), Response(b"a")]
            with self.assertRaises(OSError):
                evidence.capture(self.spec, self.out, hosts=self.hosts, pause=0)
            self.assertEqual((self.out / ".capture.partial").stat().st_size, 0)
            result = evidence.capture(self.spec, self.out, hosts=self.hosts, resume=True, pause=0)
            self.assertEqual(result["verified"], 1)
