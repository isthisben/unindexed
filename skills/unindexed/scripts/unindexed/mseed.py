"""Small, conservative miniSEED 2 reader for auditing archive boundaries.

SEED 2.4, ch. 8 and appendix B. Supports big-endian data-only records with
blockette 1000, optional 1001, Steim 1/2, and whole microseconds per sample.
Reject other layouts rather than guessing. Use ObsPy for general conversion.
"""

from __future__ import annotations

import calendar
import hashlib
import struct
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from fractions import Fraction
from pathlib import Path

from .timeline import EPOCH, iso

_LAYOUT = {
    # (control, dnib): (number of differences, bits per difference)
    (2, 1): (1, 30),
    (2, 2): (2, 15),
    (2, 3): (3, 10),
    (3, 0): (5, 6),
    (3, 1): (6, 5),
    (3, 2): (7, 4),
}


def _differences(data: bytes, encoding: int):
    for frame in range(0, len(data), 64):
        words = struct.unpack_from(">16I", data, frame)
        if words[0] >> 30 or (frame == 0 and words[0] & 0x3C000000):
            raise ValueError("invalid Steim control word")
        for i in range(3 if frame == 0 else 1, 16):
            code = (words[0] >> (30 - 2 * i)) & 3
            if not code:
                continue
            word = words[i]
            if code == 1:
                count, width = 4, 8
            elif encoding == 10:
                count, width = (2, 16) if code == 2 else (1, 32)
            else:
                layout = _LAYOUT.get((code, word >> 30))
                if not layout:
                    raise ValueError("reserved Steim 2 code")
                count, width = layout
            sign = 1 << (width - 1)
            mask = (1 << width) - 1
            for shift in range((count - 1) * width, -1, -width):
                yield (((word >> shift) & mask) ^ sign) - sign


@dataclass(frozen=True)
class Record:
    stream: str
    offset: int
    start: int
    step: int
    count: int
    encoding: int
    raw: bytes

    @property
    def end(self) -> int:
        return self.start + self.count * self.step

    def metadata(self) -> dict:
        return {
            "stream": self.stream,
            "start": iso(self.start),
            "end": iso(self.end),
            "offset": self.offset,
            "bytes": len(self.raw),
            "samples": self.count,
            "step_us": self.step,
            "encoding": f"Steim{self.encoding - 9}",
            "sha256": hashlib.sha256(self.raw).hexdigest(),
        }

    def values(self) -> list[int]:
        """Check forward/reverse integration constants and count independently."""
        first, last = struct.unpack_from(">ii", self.raw, 68)
        deltas = _differences(self.raw[64:], self.encoding)
        if next(deltas, None) is None:
            raise ValueError("missing first difference")
        # d0 spans two records. X0 is already the first sample in this record.
        values = [first]
        for delta in deltas:
            if len(values) >= self.count:
                raise ValueError(f"excess differences at byte {self.offset}")
            value = values[-1] + delta
            if not -(2**31) <= value < 2**31:
                raise ValueError(f"int32 overflow at byte {self.offset}")
            values.append(value)
        if len(values) != self.count or values[-1] != last:
            raise ValueError(f"Steim count or reverse integration mismatch at byte {self.offset}")
        return values


def _factor(x):
    if not x:
        raise ValueError("zero sample rate")
    return Fraction(x) if x > 0 else Fraction(1, -x)


def records(path: Path):
    """Yield physical records in wire order, keeping byte offsets intact."""
    with path.open("rb") as f:
        while h := f.read(64):
            offset = f.tell() - len(h)
            if len(h) != 64 or h[6:7] not in (b"D", b"R", b"Q", b"M"):
                raise ValueError(f"truncated or unsupported miniSEED 2 record at byte {offset}")
            station, loc, channel, net = (
                v.decode("ascii").strip() for v in struct.unpack_from(">5s2s3s2s", h, 8)
            )
            if not all((station, channel, net)):
                raise ValueError("incomplete stream ID")
            stream = ".".join((net, station, loc, channel))
            year, day, hh, mm, ss, frac, count, factor, mult = struct.unpack_from(
                ">HHBBBxHHhh", h, 20
            )
            corr, data_offset, block = struct.unpack_from(">iHH", h, 40)
            if (
                not 1900 <= year <= 2500
                or not 1 <= day <= 365 + calendar.isleap(year)
                or ss >= 60
                or frac >= 10000
                or not count
                or h[36] & 0x30
            ):
                raise ValueError(f"invalid date, leap second or sample count at byte {offset}")
            if data_offset != 64 or block != 48 or h[39] not in (1, 2):
                raise ValueError(f"unsupported blockette layout at byte {offset}")
            typ, nxt, encoding, order, power = struct.unpack_from(">HHBBB", h, block)
            if (
                typ != 1000
                or order != 1
                or encoding not in (10, 11)
                or not 8 <= power <= 16
                or nxt != (56 if h[39] == 2 else 0)
            ):
                raise ValueError(
                    f"unsupported encoding, byte order or record length at byte {offset}"
                )
            usec = 0
            if nxt:
                typ, follow, usec = struct.unpack_from(">HHxb", h, nxt)
                if typ != 1001 or follow != 0:
                    raise ValueError("expected final blockette 1001")
            date = datetime(year, 1, 1, hh, mm, ss, frac * 100, tzinfo=timezone.utc)
            start = (date + timedelta(days=day - 1) - EPOCH) // timedelta(microseconds=1)
            start += usec + (0 if h[36] & 2 else 100 * corr)
            step = 1_000_000 / (_factor(factor) * _factor(mult))
            if step.denominator != 1:
                raise ValueError("non-integral microsecond sample period")
            raw = h + f.read((1 << power) - 64)
            if len(raw) != 1 << power:
                raise ValueError(f"truncated record at byte {offset}")
            yield Record(stream, offset, start, int(step), count, encoding, raw)


def samples(path: Path, stream: str, start: int, end: int, step: int, *, complete: bool = True):
    """Extract unique samples. Fail on off-grid records, conflicts and undesired gaps."""
    if step <= 0 or end <= start or (end - start) % step:
        raise ValueError("invalid sample grid")
    found = {}
    for rec in records(path):
        if rec.stream != stream or rec.start >= end or rec.end <= start:
            continue
        if rec.step != step or (rec.start - start) % step:
            raise ValueError("off-grid data or sample-rate change")
        for i, value in enumerate(rec.values()):
            t = rec.start + i * step
            if start <= t < end and found.setdefault(t, value) != value:
                raise ValueError(f"conflicting samples at {iso(t)}")
    if complete and len(found) != (end - start) // step:
        raise ValueError(f"{path.name}: incomplete coverage ({len(found)} samples)")
    return dict(sorted(found.items()))
