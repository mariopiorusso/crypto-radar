"""Minimal reader for Stata .dta release 118 files (the daily GPR file), standard library only."""
from __future__ import annotations

import datetime as dt
import struct

_NUM = {65526: ("d", 8), 65527: ("f", 4), 65528: ("i", 4), 65529: ("h", 2), 65530: ("b", 1)}
# Stata missing values: anything above these maxima is missing
_MAXV = {"d": 8.988465674311579e307, "f": 1.7014117e38, "i": 2147483620, "h": 32740, "b": 100}
STATA_EPOCH = dt.date(1960, 1, 1)


def read_dta118(b: bytes) -> tuple[list[str], list[list]]:
    """Return (variable names, rows). Strings are decoded, missing numbers become None."""
    if not b.startswith(b"<stata_dta><header><release>118</release>"):
        raise ValueError("not a Stata release 118 file")
    if b"<byteorder>LSF</byteorder>" not in b[:200]:
        raise ValueError("only little-endian files are supported")
    i = b.index(b"<K>") + 3
    k = struct.unpack_from("<H", b, i)[0]
    i = b.index(b"<N>") + 3
    n = struct.unpack_from("<Q", b, i)[0]
    i = b.index(b"<variable_types>") + len(b"<variable_types>")
    types = list(struct.unpack_from(f"<{k}H", b, i))
    i = b.index(b"<varnames>") + len(b"<varnames>")
    names = [b[i + 129 * j:i + 129 * (j + 1)].split(b"\x00")[0].decode("utf-8") for j in range(k)]
    i = b.index(b"<data>") + len(b"<data>")
    rows = []
    for _ in range(n):
        row = []
        for t in types:
            if 1 <= t <= 2045:
                row.append(b[i:i + t].split(b"\x00")[0].decode("utf-8", "replace"))
                i += t
            elif t in _NUM:
                c, w = _NUM[t]
                v = struct.unpack_from("<" + c, b, i)[0]
                row.append(None if v > _MAXV[c] else v)
                i += w
            else:
                raise ValueError(f"unsupported Stata type {t}")
        rows.append(row)
    return names, rows


def stata_day(v) -> dt.date:
    """Stata %td value (days since 1960-01-01) to a date."""
    return STATA_EPOCH + dt.timedelta(days=int(v))
