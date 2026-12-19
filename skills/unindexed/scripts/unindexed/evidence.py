"""Small, bounded acquisitions and offline SHA-256 receipts."""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import tempfile
import time
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from .timeline import stamp

READ_SIZE = 256 * 1024
MANIFEST = "manifest.jsonl"


def _unique(pairs):
    row = {}
    for key, value in pairs:
        if key in row:
            raise ValueError(f"duplicate JSON key {key!r}")
        row[key] = value
    return row


def lines(path: Path):
    with path.open(encoding="utf-8-sig") as file:
        for index, line in enumerate(file, 1):
            try:
                entry = json.loads(line, object_pairs_hook=_unique)
            except ValueError as exc:
                raise ValueError(f"{path.name}:{index}: {exc}") from exc
            if not isinstance(entry, dict):
                raise ValueError(f"{path.name}:{index}: expected a JSON object")
            yield entry


def digest(path: Path) -> str:
    sha = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(READ_SIZE), b""):
            sha.update(chunk)
    return sha.hexdigest()


def sources(path: Path, *, sealed=False) -> dict[str, dict]:
    """Receipt IDs are portable leaf filenames. IDs are unique even on case-folding disks."""
    result = {}
    seen = {MANIFEST}
    for item in lines(path):
        key = item.get("id")
        if (
            not isinstance(key, str)
            or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._-]{0,119}", key)
            or key.endswith(".")
            or key.lower() in seen
        ):
            raise ValueError(f"unsafe or duplicate source id: {key!r}")
        seen.add(key.lower())
        url = item.get("url")
        if not isinstance(url, str) or any(c.isspace() or ord(c) < 32 for c in url):
            raise ValueError(f"{key}: expected a public HTTPS URL")
        parts = urlsplit(url)
        if (
            parts.scheme != "https"
            or not parts.hostname
            or parts.username is not None
            or parts.fragment
            or "\\" in url
            or parts.port not in (443, None)
        ):
            raise ValueError(f"{key}: use a direct HTTPS URL without credentials or fragments")
        if (sealed or "sha256" in item) and (
            not isinstance(item.get("sha256"), str)
            or not re.fullmatch("[0-9a-f]{64}", item["sha256"])
        ):
            raise ValueError(f"{key}: invalid or missing SHA-256")
        if (sealed or "bytes" in item) and (
            type(item.get("bytes")) is not int or item["bytes"] < 0
        ):
            raise ValueError(f"{key}: invalid byte count")
        if sealed or "status" in item:
            if item.get("status") != "import" and (
                type(item.get("status")) is not int or item["status"] not in (200, 204)
            ):
                raise ValueError(f"{key}: invalid response status")
            if item["status"] == 204 and item.get("bytes", 0):
                raise ValueError(f"{key}: a 204 response cannot have a body")
        if sealed:
            stamp(item.get("captured_utc"))
        result[key] = item
    if not result:
        raise ValueError("empty source list")
    return result


def check_file(folder: Path, row: dict) -> Path:
    key = row["id"]
    raw = folder / key
    if raw.is_symlink() or not raw.is_file():
        raise ValueError(f"{key}: missing or not a regular file")
    if raw.stat().st_size != row["bytes"] or digest(raw) != row["sha256"]:
        raise ValueError(f"{key}: evidence differs from its manifest")
    return raw


def verify(path: Path) -> dict:
    entries = sources(path, sealed=True)
    by_hash = defaultdict(list)
    for key, row in entries.items():
        check_file(path.parent, row)
        if row["bytes"]:
            by_hash[row["sha256"]].append(key)
    return {
        "verified": len(entries),
        "duplicates": [ids for ids in by_hash.values() if len(ids) > 1],
        "empty": [k for k, r in entries.items() if not r["bytes"]],
    }


class _DirectOnly(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def _copy_body(source, target, limit):
    total = 0
    sha = hashlib.sha256()
    while chunk := source.read(min(READ_SIZE, limit - total + 1)):
        total += len(chunk)
        if total > limit:
            raise ValueError(f"body exceeds {limit} bytes")
        target.write(chunk)
        sha.update(chunk)
    return {"bytes": total, "sha256": sha.hexdigest()}


def _check_spec(row, spec):
    for field in ("url", "status", "bytes", "sha256"):
        if field in spec and row[field] != spec[field]:
            raise ValueError(
                f"{row['id']}: {field} changed, expected {spec[field]}, got {row[field]}"
            )


def _progress(path, items, *, imported, limit):
    """Reuse only an intact, verified prefix in an otherwise untouched capture."""
    if (
        path.parent.is_symlink()
        or path.is_symlink()
        or not path.is_file()
        or path.stat().st_nlink != 1
    ):
        raise ValueError("resume requires a private capture manifest or .capture.partial")
    if path.stat().st_size:
        with path.open("rb") as f:
            f.seek(-1, 2)
            if f.read() != b"\n":
                raise ValueError("incomplete final receipt line")
        previous = sources(path, sealed=True)
    else:
        previous = {}
    if list(previous) != list(items)[: len(previous)]:
        raise ValueError("existing receipts are not a prefix of this source list")
    if {p.name for p in path.parent.iterdir()} != {path.name, *previous}:
        raise ValueError("capture contains unlisted or missing files")
    for key, row in previous.items():
        if (row["status"] == "import") != imported or row["bytes"] > limit:
            raise ValueError(f"{key}: acquisition mode or limit differs")
        _check_spec(row, items[key])
        check_file(path.parent, row)
    return len(previous)


def capture(
    source_list: Path,
    dest: Path,
    *,
    local: Path | None = None,
    limit: int = 64 * 1024**2,
    pause: float = 1.0,
    timeout: float = 45.0,
    hosts: list[str] | None = None,
    resume: bool = False,
) -> dict:
    """Capture a reviewed list. No redirects, overwrites or automatic retries."""
    items = sources(source_list)
    if (
        limit <= 0
        or not math.isfinite(pause)
        or pause < 0
        or not math.isfinite(timeout)
        or timeout <= 0
    ):
        raise ValueError("invalid limits")
    if local is None:
        for item in items.values():
            if urlsplit(item["url"]).hostname not in (hosts or []):
                raise ValueError(f"{item['id']}: approve the reviewed HTTPS host with --host")
    manifest = dest / MANIFEST
    pending = dest / ".capture.partial"
    skip = 0
    continuing = resume and dest.exists()
    if continuing:
        log = manifest if manifest.exists() else pending
        skip = _progress(log, items, imported=local is not None, limit=limit)
        if log == manifest:
            if skip != len(items):
                raise ValueError("cannot extend a completed capture")
            return verify(manifest)
    else:
        dest.mkdir(parents=True, exist_ok=False)
    opener = build_opener(_DirectOnly())
    with pending.open("a" if continuing else "x", encoding="utf-8") as out:
        for i, (key, spec) in enumerate(items.items()):
            if i < skip:
                continue
            row = {"id": key, "url": spec["url"]}
            if i and local is None:
                time.sleep(pause)
            if local is not None:
                p = local / key
                if p.is_symlink() or not p.is_file():
                    raise ValueError(f"{key}: import expects a regular file")
                response = p.open("rb")
                row["status"] = "import"
            else:
                req = Request(
                    row["url"],
                    headers={
                        "User-Agent": "unindexed/0.1 (public archive replay)",
                        "Accept-Encoding": "identity",
                    },
                )
                try:
                    response = opener.open(req, timeout=timeout)
                except HTTPError as exc:
                    exc.close()
                    raise OSError(f"{key}: {exc}") from exc
                except OSError as exc:
                    raise OSError(f"{key}: {exc}") from exc
            with response, tempfile.NamedTemporaryFile(dir=dest, delete=False) as tmp:
                try:
                    declared = None
                    if local is None:
                        row["status"] = response.status
                        if response.status not in (200, 204):
                            raise ValueError(f"{key}: unexpected status {response.status}")
                        declared = response.headers.get("Content-Length")
                        if declared is not None and int(declared) > limit:
                            raise ValueError(f"{key}: declared length exceeds limit")
                        for h in (
                            "Date",
                            "Content-Type",
                            "Content-Encoding",
                            "ETag",
                            "Last-Modified",
                        ):
                            if response.headers.get(h):
                                row[h.lower()] = response.headers[h]
                    row.update(_copy_body(response, tmp, limit))
                    if row["status"] == 204 and row["bytes"]:
                        raise ValueError(f"{key}: unexpected body with 204 status")
                    if declared is not None and int(declared) != row["bytes"]:
                        raise ValueError(f"{key}: incomplete response")
                    _check_spec(row, spec)
                    row["captured_utc"] = (
                        datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
                    )
                    tmp.flush()
                    tmp.close()
                    os.link(tmp.name, dest / key)
                finally:
                    tmp.close()
                    Path(tmp.name).unlink(missing_ok=True)
            out.write(json.dumps(row, ensure_ascii=False) + "\n")
            out.flush()
    verify(pending)
    pending.rename(manifest)
    return verify(manifest)


def inventory(root: Path) -> dict:
    """Group byte-identical copies, retaining paths and conspicuous format mismatches."""
    if not root.is_dir():
        raise ValueError("inventory expects a directory")
    groups = defaultdict(list)
    warnings = []
    for p in sorted(root.rglob("*")):
        name = p.relative_to(root).as_posix()
        if p.is_symlink():
            warnings.append([name, "symlink skipped"])
            continue
        if not p.is_file():
            continue
        with p.open("rb") as f:
            prefix = f.read(512)
        if not prefix:
            warnings.append([name, "empty"])
        elif p.suffix.lower() not in {".htm", ".html"} and prefix.lstrip().lower().startswith(
            (b"<!doctype html", b"<html")
        ):
            warnings.append([name, "HTML body under another extension"])
        elif p.suffix.lower() == ".pdf" and b"%PDF-" not in prefix:
            warnings.append([name, "PDF signature absent from first 512 bytes"])
        groups[digest(p)].append(name)
    return {
        "files": sum(map(len, groups.values())),
        "by_sha256": dict(groups),
        "warnings": warnings,
    }
