"""Read a gzip'ed `mongodump --archive` file without a MongoDB server.

Archive layout: magic int32 (0x8199e26d), a prelude (header BSON + metadata BSONs, then a
terminator 0xFFFFFFFF), then blocks: a namespace-header BSON {db, collection, EOF, CRC},
the documents of that block, and a terminator.
"""
from __future__ import annotations

import gzip
import struct
from collections.abc import Iterator

import bson

MAGIC = 0x8199E26D
TERMINATOR = 0xFFFFFFFF


def _read_exact(f, n: int) -> bytes:
    b = f.read(n)
    if len(b) != n:
        raise EOFError
    return b


def iter_docs(path: str, wanted: set[str] | None = None) -> Iterator[tuple[str, dict]]:
    """Yield (collection, document) for every data document, optionally only for `wanted` collections."""
    with gzip.open(path, "rb") as f:
        (magic,) = struct.unpack("<I", _read_exact(f, 4))
        if magic != MAGIC:
            raise ValueError("not a mongodump archive")
        # prelude: docs until the first terminator
        while True:
            (size,) = struct.unpack("<I", _read_exact(f, 4))
            if size == TERMINATOR:
                break
            _read_exact(f, size - 4)
        current = None
        expect_header = True
        while True:
            try:
                raw = _read_exact(f, 4)
            except EOFError:
                return
            (size,) = struct.unpack("<I", raw)
            if size == TERMINATOR:
                expect_header = True
                continue
            body = raw + _read_exact(f, size - 4)
            if expect_header:
                h = bson.decode(body)
                current = h.get("collection")
                expect_header = False
                if h.get("EOF"):
                    current = None
                continue
            if current is None or (wanted is not None and current not in wanted):
                continue
            yield current, bson.decode(body)


def count_collections(path: str) -> dict[str, int]:
    counts: dict[str, int] = {}
    for coll, _ in iter_docs(path):
        counts[coll] = counts.get(coll, 0) + 1
    return counts


if __name__ == "__main__":
    import sys

    print(count_collections(sys.argv[1]))
