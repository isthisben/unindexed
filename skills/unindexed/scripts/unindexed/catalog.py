"""A local FTS5 index. Search normalized text, cite the untouched segment."""

from __future__ import annotations

import json
import math
import re
import sqlite3
import unicodedata
from pathlib import Path

from .evidence import digest, lines, sources, verify


def normalized(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).replace("\u00ad", "")
    text = re.sub(r"(?<=[^\W\d_])[-\u2010][ \t]*\r?\n[ \t]*(?=[^\W\d_])", "", text)
    return " ".join(text.split())


def pages(source: str, file: Path, encoding: str):
    """Split pdftotext -layout or OCR output, counting blank physical pages."""
    text = file.read_bytes().decode(encoding, errors="strict")
    if "\x00" in text:
        raise ValueError("unexpected NUL, check encoding or input type")
    for number, page in enumerate(text.split("\f"), 1):
        if page.strip():
            yield {"source": source, "page": number, "text": page}


def _location(row: dict) -> dict:
    if "page" in row:
        if (
            type(row["page"]) is not int
            or row["page"] < 1
            or any(k in row for k in ("start_s", "end_s"))
        ):
            raise ValueError("use a 1-based page or an elapsed interval, not both")
        return {"page": row["page"]}
    a, b = row.get("start_s"), row.get("end_s")
    if any(type(t) not in (int, float) or not math.isfinite(t) for t in (a, b)) or not 0 <= a < b:
        raise ValueError("expected finite elapsed seconds 0 <= start_s < end_s")
    return {"start_s": a, "end_s": b}


def locator(url: str, row: dict) -> dict:
    cite = _location(row)
    link = f"#page={cite['page']}" if "page" in cite else f"#t={cite['start_s']},{cite['end_s']}"
    return {**cite, "locator_url": url + link}


def build(manifest: Path, segments: Path, database: Path) -> dict:
    verify(manifest)
    registry = sources(manifest, sealed=True)
    total = 0
    segment_hash = digest(segments)
    # Exclusive create protects any existing index, including on an invalid import.
    database.touch(exist_ok=False)
    try:
        conn = sqlite3.connect(database)
        try:
            with conn:
                conn.execute("""CREATE VIRTUAL TABLE records USING fts5(
                    folded, original UNINDEXED, citation UNINDEXED,
                    tokenize='unicode61 remove_diacritics 2')""")
                for i, row in enumerate(lines(segments), 1):
                    key = row.get("source")
                    if (
                        not isinstance(key, str)
                        or key not in registry
                        or not registry[key]["bytes"]
                    ):
                        raise ValueError(f"line {i}: unknown or empty source")
                    entry = registry[key]
                    if not isinstance(row.get("text"), str) or not row["text"].strip():
                        raise ValueError(f"line {i}: missing text")
                    cite = {
                        "source": key,
                        "url": entry["url"],
                        "sha256": entry["sha256"],
                        "segments_sha256": segment_hash,
                        "line": i,
                        **locator(entry["url"], row),
                    }
                    conn.execute(
                        "INSERT INTO records VALUES (?,?,?)",
                        (normalized(row["text"]), row["text"], json.dumps(cite)),
                    )
                    total += 1
                if not total:
                    raise ValueError("empty segment set")
        finally:
            conn.close()
    except Exception:
        database.unlink(missing_ok=True)
        raise
    return {"segments": total, "segments_sha256": segment_hash}


def search(database: Path, query: str, limit: int):
    term = normalized(query)
    if not any(ch.isalnum() for ch in term) or not 1 <= limit <= 1000:
        raise ValueError("use a literal phrase and a limit of 1 to 1000")
    conn = sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True)
    try:
        # Keep punctuation and search operators inside a quoted FTS phrase.
        hits = conn.execute(
            """SELECT original, citation, snippet(records,0,'[',']','…',18)
                              FROM records WHERE folded MATCH ? ORDER BY rank, rowid LIMIT ?""",
            ('"' + term.replace('"', '""') + '"', limit),
        )
        for original, cite, excerpt in hits:
            yield {**json.loads(cite), "normalized_excerpt": excerpt, "text": original}
    finally:
        conn.close()
