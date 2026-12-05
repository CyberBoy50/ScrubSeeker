"""PNG chunk surgery: parse, inspect and scrub without re-encoding.

Scrubbing copies kept chunks byte-for-byte (including their CRCs, which stay
valid because chunk bytes never change) and drops metadata chunks: text
(tEXt/iTXt/zTXt), EXIF (eXIf), modification time (tIME) and any unknown
ancillary chunk. Kept ancillary chunks are the rendering ones — transparency,
gamma, color profile/space, background, histogram, pixel dimensions — none
of which carry identifying text. An unknown *critical* chunk makes the file
unscrubbable (refused), because rebuilding without it could corrupt the image.
"""

from __future__ import annotations

import struct
import zlib
from dataclasses import dataclass

from .jpeg import _exif_findings
from .models import Finding
from .rules import make_finding

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"

_CRITICAL = {b"IHDR", b"PLTE", b"IDAT", b"IEND"}
_KEEP_ANCILLARY = {
    b"tRNS",  # transparency
    b"gAMA",  # gamma
    b"cHRM",  # chromaticities
    b"sRGB",  # rendering intent
    b"iCCP",  # ICC color profile
    b"sBIT",  # significant bits
    b"bKGD",  # background color
    b"hIST",  # palette histogram
    b"pHYs",  # pixel dimensions
    b"sPLT",  # suggested palette
}
_TEXT_CHUNKS = {b"tEXt", b"iTXt", b"zTXt"}


class PngError(ValueError):
    """Raised when a PNG cannot be walked structurally."""


@dataclass
class Chunk:
    type: bytes
    start: int
    end: int  # offset just past the CRC
    data: bytes

    @property
    def name(self) -> str:
        return self.type.decode("ascii", "replace")

    @property
    def critical(self) -> bool:
        return bool(self.type[0] & 0x20) is False  # uppercase first letter = critical


def parse_png(data: bytes) -> list[Chunk]:
    if len(data) < 8 or data[:8] != PNG_SIGNATURE:
        raise PngError("missing PNG signature")
    chunks: list[Chunk] = []
    pos = 8
    while pos < len(data):
        if pos + 8 > len(data):
            raise PngError("truncated chunk header")
        length = struct.unpack_from(">I", data, pos)[0]
        ctype = data[pos + 4 : pos + 8]
        end = pos + 8 + length + 4
        if end > len(data):
            raise PngError(f"chunk {ctype!r} runs past end of file")
        payload = data[pos + 8 : pos + 8 + length]
        crc_stored = struct.unpack_from(">I", data, pos + 8 + length)[0]
        crc_actual = zlib.crc32(ctype + payload) & 0xFFFFFFFF
        if crc_stored != crc_actual:
            raise PngError(
                f"CRC mismatch in chunk {ctype.decode('ascii', 'replace')} "
                f"(stored {crc_stored:08x}, computed {crc_actual:08x})"
            )
        chunks.append(Chunk(ctype, pos, end, payload))
        pos = end
        if ctype == b"IEND":
            break
    if not chunks or chunks[0].type != b"IHDR":
        raise PngError("first chunk is not IHDR")
    if not any(c.type == b"IDAT" for c in chunks):
        raise PngError("no IDAT chunk — not a complete PNG image")
    if chunks[-1].type != b"IEND":
        raise PngError("no IEND chunk")
    return chunks


def _text_keyword(chunk: Chunk) -> str:
    raw = chunk.data.split(b"\x00")[0]
    return raw.decode("latin-1", "replace")


def inspect_png(data: bytes) -> list[Finding]:
    chunks = parse_png(data)
    findings: list[Finding] = []
    for chunk in chunks:
        if chunk.type in _TEXT_CHUNKS:
            keyword = _text_keyword(chunk)
            findings.append(
                make_finding(
                    "SS-011",
                    f"{chunk.name} chunk: keyword={keyword!r} ({len(chunk.data)} bytes)",
                )
            )
        elif chunk.type == b"eXIf":
            findings.append(
                make_finding("SS-012", f"eXIf chunk with EXIF payload ({len(chunk.data)} bytes)")
            )
            findings.extend(_exif_findings(chunk.data, "PNG eXIf"))
        elif chunk.type == b"tIME":
            if len(chunk.data) == 7:
                year, month, day, hh, mm, ss = struct.unpack(">HBBBBB", chunk.data)
                stamp = f"{year:04d}-{month:02d}-{day:02d} {hh:02d}:{mm:02d}:{ss:02d} UTC"
            else:
                stamp = "malformed"
            findings.append(make_finding("SS-013", f"tIME chunk: last modified {stamp}"))
        elif chunk.type in _CRITICAL or chunk.type in _KEEP_ANCILLARY:
            continue
        else:
            findings.append(
                make_finding("SS-016", f"unknown ancillary chunk {chunk.name} dropped by scrubbing")
            )
    return findings


def scrub_png(data: bytes) -> tuple[bytes, list[str]]:
    """Return (scrubbed_bytes, dropped_chunk_names). Raises PngError if unscrubbable."""
    chunks = parse_png(data)
    out = bytearray(PNG_SIGNATURE)
    dropped: list[str] = []
    for chunk in chunks:
        if chunk.type in _CRITICAL or chunk.type in _KEEP_ANCILLARY:
            out += data[chunk.start : chunk.end]
        elif chunk.critical:
            raise PngError(
                f"unknown critical chunk {chunk.name} — refusing to rebuild this PNG"
            )
        else:
            dropped.append(chunk.name)
    result = bytes(out)
    parse_png(result)  # structural validation of the output
    return result, dropped
