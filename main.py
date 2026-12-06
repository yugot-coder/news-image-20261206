#!/usr/bin/env python3
"""Ship the finished front page.

Copies the rendered poster (entry.png, sitting next to this file)
to /output/entry.png, the path the grader reads. Only the Python
standard library is used, so the program runs with nothing installed.

Hard validation before anything is written out:
  * the source file exists and starts with the PNG signature bytes
  * it is at most 1 MiB, the competition's size cap
  * its IHDR declares at most 1024 x 1024 pixels
  * every PNG chunk is whole: length, type, data and a matching CRC,
    ending in IEND (a truncated or corrupt file is refused)
  * the copy lands byte-for-byte identical (sha256 compared)

Usage:  python3 main.py
"""

import hashlib
import shutil
import struct
import sys
import zlib
from pathlib import Path

PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
MAX_BYTES = 1_048_576
MAX_DIM = 1024


def sha256_of(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 16), b""):
            digest.update(chunk)
    return digest.hexdigest()


def validate_png(data):
    """Return (width, height) or raise ValueError with the reason."""
    if data[: len(PNG_MAGIC)] != PNG_MAGIC:
        raise ValueError("not a PNG (bad magic bytes)")
    if len(data) > MAX_BYTES:
        raise ValueError(
            "PNG is %d bytes, over the %d cap" % (len(data), MAX_BYTES))
    pos = len(PNG_MAGIC)
    seen_ihdr = False
    seen_iend = False
    width = height = 0
    while pos < len(data):
        if pos + 8 > len(data):
            raise ValueError("truncated chunk header at offset %d" % pos)
        (length,) = struct.unpack_from(">I", data, pos)
        ctype = data[pos + 4:pos + 8]
        end = pos + 12 + length
        if end > len(data):
            raise ValueError("truncated %s chunk" % ctype.decode("latin-1"))
        chunk_data = data[pos + 8:pos + 8 + length]
        (crc,) = struct.unpack_from(">I", data, end - 4)
        if zlib.crc32(data[pos + 4:pos + 8 + length]) & 0xFFFFFFFF != crc:
            raise ValueError(
                "bad CRC in %s chunk" % ctype.decode("latin-1"))
        if ctype == b"IHDR":
            if length != 13:
                raise ValueError("bad IHDR length")
            width, height = struct.unpack_from(">II", chunk_data, 0)
            if width > MAX_DIM or height > MAX_DIM:
                raise ValueError(
                    "image is %dx%d, over the %dx%d cap"
                    % (width, height, MAX_DIM, MAX_DIM))
            seen_ihdr = True
        if ctype == b"IEND":
            seen_iend = True
            if end != len(data):
                raise ValueError("trailing bytes after IEND")
            break
        pos = end
    if not seen_ihdr:
        raise ValueError("missing IHDR")
    if not seen_iend:
        raise ValueError("missing IEND (truncated PNG)")
    return width, height


def main():
    here = Path(__file__).resolve().parent
    source = here / "entry.png"
    target = Path("/output/entry.png")

    if not source.is_file():
        print("missing: %s" % source, file=sys.stderr)
        return 1

    data = source.read_bytes()
    try:
        width, height = validate_png(data)
    except ValueError as exc:
        print("entry.png rejected: %s" % exc, file=sys.stderr)
        return 1

    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, target)

    if sha256_of(target) != hashlib.sha256(data).hexdigest():
        print("copy failed verification", file=sys.stderr)
        return 1

    print("OK: %s (%dx%d, %d bytes) -> %s"
          % (source, width, height, len(data), target))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
