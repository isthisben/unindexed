import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SKILL = REPO / "skills/unindexed"
TOOL = SKILL / "scripts"
CASE = REPO / "examples/blackout"
SNAP = CASE / "snapshot"
sys.path[:0] = [str(TOOL), str(CASE)]


class Sandbox(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def jsonl(self, name, *rows):
        p = self.root / name
        p.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
        return p

    def cli(self, *args, status=0):
        out = subprocess.run(
            [sys.executable, "-I", str(TOOL), *map(str, args)],
            cwd=self.root,
            capture_output=True,
            encoding="utf-8",
            timeout=15,
            env={**os.environ, "PYTHONIOENCODING": "utf-8"},
        )
        self.assertEqual(out.returncode, status, out.stderr)
        self.assertNotIn("Traceback", out.stderr)
        return out
