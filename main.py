#!/usr/bin/env python3
"""u-nenkmaulana98-ops-today-s-news-in-one-image-sum-up-b7b495f1: write the
6 December 2026 world-news front page.

Deterministic, standard library only. Validates the bundled PNG and
copies it byte-identical to $MAKEFUN_OUTPUT_DIR/entry.png, then reads it
back, re-validates the copy chunk by chunk, and verifies the copy is
byte-identical to the source.

The entry must be exactly 1024x1024 and at most 1 MiB; anything else is
rejected loudly before a single byte is written. After writing, a short
verification summary (dimensions, colour type, bit depth, size, sha256,
and the full PNG chunk list with every chunk's CRC checked) is printed
to stdout.

Design notes
------------
The program is a strict validator plus a byte-identical copier, not an
image generator: the front page itself is the bundled entry.png, made
elsewhere, and main.py's job is to prove that file is a clean, legal
PNG of the required size before it is allowed to become the entry.
Validation runs in three layers so a bad file is caught as early as
possible. First, read_source() loads the bundled PNG and validate_png()
checks the 8-byte signature, the IHDR dimensions (exactly 1024x1024),
and that the colour type / bit depth pair is one the PNG spec allows.
Second, validate_png() walks the whole chunk stream, checking every
chunk's CRC32 against the value stored in the file and capping the walk
at MAX_CHUNKS so a pathological file cannot loop forever; the walk ends
only on a proper IEND chunk sitting at the very end of the file, so any
trailing garbage is rejected too. Third, after the copy is written,
verify_copy() reads it back and checks it twice over: the bytes must
match the source exactly, and the copy is then walked chunk by chunk
again, so a write that silently corrupted a byte fails here even if the
byte comparison somehow passed. Only when all three layers pass does
print_summary() report the dimensions, colour, size, sha256 and the
full chunk list. Every failure goes through fail(), which prints to
stderr and exits non-zero, so a broken entry can never be reported as
a success. Chunk framing uses the CHUNK_OVERHEAD constant (4 bytes of
length + 4 of type + 4 of CRC) instead of a bare 12, so the arithmetic
in the chunk walk says what it means.
"""

import hashlib
import os
import struct
import sys
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "entry.png")
ENTRY_NAME = "entry.png"
MAX_BYTES = 1048576
REQUIRED_WIDTH = 1024
REQUIRED_HEIGHT = 1024
MAX_CHUNKS = 4096
# Bytes of framing around a chunk's payload: 4 length + 4 type + 4 CRC.
CHUNK_OVERHEAD = 12

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
IEND_CRC = 0xAE426082

# Valid (color type, bit depth) pairs per the PNG spec.
VALID_IHDR_DEPTHS = {
    0: (1, 2, 4, 8, 16),      # greyscale
    2: (8, 16),               # truecolour
    3: (1, 2, 4, 8),          # indexed-colour
    4: (8, 16),               # greyscale with alpha
    6: (8, 16),               # truecolour with alpha
}

COLOR_TYPE_NAMES = {
    0: "greyscale",
    2: "truecolour",
    3: "indexed-colour",
    4: "greyscale+alpha",
    6: "truecolour+alpha",
}


def fail(msg):
    print(f"error: {msg}", file=sys.stderr)
    sys.exit(1)


def verify_signature(data):
    """Check the 8-byte PNG signature explicitly.

    A PNG file always starts with 89 50 4E 47 0D 0A 1A 0A; anything else
    is not a PNG and is rejected here, before any chunk is parsed.
    """
    if len(data) < 8:
        fail(f"entry.png is only {len(data)} bytes, too short for a PNG")
    if data[:8] != PNG_SIGNATURE:
        fail(
            "entry.png is not a PNG: bad signature "
            f"(got {data[:8]!r}, expected {PNG_SIGNATURE!r})"
        )


def verify_iend(data, pos, length, stored_crc):
    """Check one IEND chunk explicitly and confirm it is the last thing.

    IEND must be exactly 12 bytes long (length 0, type IEND, CRC
    0xAE426082) and must sit at the very end of the file; any trailing
    bytes after it mean the file is not a clean PNG.
    """
    if length != 0:
        fail(f"entry.png IEND chunk has non-zero length {length}")
    if stored_crc != IEND_CRC:
        fail(
            f"entry.png IEND chunk has a bad CRC "
            f"(stored {stored_crc:#010x}, expected {IEND_CRC:#010x})"
        )
    if pos + CHUNK_OVERHEAD != len(data):
        fail("entry.png has trailing data after IEND")


def validate_png(data):
    """Walk the PNG chunk stream, checking every chunk CRC.

    Verifies the signature, the IHDR (dimensions must be exactly
    1024x1024, colour type and bit depth must be a valid PNG pair),
    every chunk's CRC, and that the stream ends with a proper IEND
    chunk. A PNG that fails any of these is rejected before anything
    is written.

    Returns (width, height, color_type, bit_depth, chunks) where chunks
    is the ordered list of (type, length) pairs seen in the file, so
    the caller can report the full chunk walk in the verification
    summary.
    """
    if len(data) > MAX_BYTES:
        fail(f"entry.png is {len(data)} bytes, over the 1 MiB limit")
    verify_signature(data)
    if len(data) < 33 or data[12:16] != b"IHDR":
        fail("entry.png has no IHDR chunk")
    width, height = struct.unpack(">II", data[16:24])
    if width != REQUIRED_WIDTH or height != REQUIRED_HEIGHT:
        fail(
            f"entry.png is {width}x{height}, but the entry must be "
            f"exactly {REQUIRED_WIDTH}x{REQUIRED_HEIGHT}"
        )
    bit_depth, color_type = data[24], data[25]
    if color_type not in VALID_IHDR_DEPTHS or (
        bit_depth not in VALID_IHDR_DEPTHS[color_type]
    ):
        fail(
            f"entry.png has invalid IHDR color type {color_type} / "
            f"bit depth {bit_depth}"
        )
    pos = 8
    chunks = 0
    chunk_list = []
    seen_iend = False
    while pos < len(data):
        if len(data) - pos < CHUNK_OVERHEAD:
            fail("entry.png has a truncated chunk header")
        length, ctype = struct.unpack(">I4s", data[pos:pos + 8])
        if pos + CHUNK_OVERHEAD + length > len(data):
            fail(f"entry.png chunk {ctype!r} overruns the file")
        stored_crc, = struct.unpack(
            ">I", data[pos + 8 + length:pos + CHUNK_OVERHEAD + length]
        )
        actual_crc = zlib.crc32(data[pos + 4:pos + 8 + length]) & 0xFFFFFFFF
        if stored_crc != actual_crc:
            fail(
                f"entry.png chunk {ctype!r} has a bad CRC "
                f"(stored {stored_crc:#010x}, computed {actual_crc:#010x})"
            )
        chunks += 1
        if chunks > MAX_CHUNKS:
            fail(f"entry.png has more than {MAX_CHUNKS} chunks")
        chunk_list.append((ctype.decode("latin-1"), length))
        if ctype == b"IEND":
            verify_iend(data, pos, length, stored_crc)
            seen_iend = True
            break
        pos += CHUNK_OVERHEAD + length
    if not seen_iend:
        fail("entry.png does not end with a proper IEND chunk")
    return width, height, color_type, bit_depth, chunk_list


def print_summary(dst, data, width, height, color_type, bit_depth, chunk_list):
    """Print a short verification summary for the written entry.

    Besides dimensions, colour type, bit depth, size and sha256, the
    summary lists every PNG chunk found during the walk (type and data
    length), each of which already passed its CRC check in
    validate_png, plus the total bytes carried by the IDAT chunks.
    """
    digest = hashlib.sha256(data).hexdigest()
    color_name = COLOR_TYPE_NAMES.get(color_type, f"unknown({color_type})")
    idat_bytes = sum(length for ctype, length in chunk_list if ctype == "IDAT")
    print("verification summary:")
    print(f"  file:       {dst}")
    print(f"  dimensions: {width}x{height}")
    print(f"  colour:     {color_name}, {bit_depth}-bit")
    print(f"  size:       {len(data)} bytes ({idat_bytes} bytes of IDAT)")
    print(f"  sha256:     {digest}")
    print("  signature:  OK (PNG)")
    print("  IEND:       OK (clean trailer, no trailing data)")
    print(f"  chunks:     {len(chunk_list)} chunks, all CRCs OK")
    for ctype, length in chunk_list:
        print(f"    {ctype} {length} bytes")


def read_source():
    """Read the bundled entry.png, failing clearly if it is missing."""
    if not os.path.isfile(SRC):
        fail(f"{ENTRY_NAME} not found next to main.py ({SRC})")
    with open(SRC, "rb") as f:
        return f.read()


def verify_copy(dst, data):
    """Read the written copy back and check it twice over.

    First the copy must be byte-identical to the source; then the copy
    itself is walked chunk by chunk, so a write that silently
    corrupted a byte fails here even if the byte comparison somehow
    passed. Returns the copy's chunk list for the summary.
    """
    with open(dst, "rb") as f:
        back = f.read()
    if back != data:
        fail("read-back mismatch: output differs from entry.png")
    _w, _h, _ct, _bd, chunk_list = validate_png(back)
    print("  read-back:  OK (byte-identical, chunks re-validated)")
    return chunk_list


def main():
    data = read_source()
    width, height, color_type, bit_depth, chunk_list = validate_png(data)
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR") or os.environ.get(
        "OUTPUT_DIR", "/output"
    )
    os.makedirs(out_dir, exist_ok=True)
    dst = os.path.join(out_dir, ENTRY_NAME)
    with open(dst, "wb") as f:
        f.write(data)
    copy_chunks = verify_copy(dst, data)
    if copy_chunks != chunk_list:
        fail("read-back mismatch: copy chunk list differs from source")
    print_summary(dst, data, width, height, color_type, bit_depth, chunk_list)


if __name__ == "__main__":
    main()
