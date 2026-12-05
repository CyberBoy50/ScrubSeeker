"""Synthetic JPEG/PNG/EXIF builders for tests. No real photos anywhere."""

from __future__ import annotations

import struct
import zlib

# ---------------------------------------------------------------- TIFF/EXIF

_TYPE_SIZES = {1: 1, 2: 1, 3: 2, 4: 4, 5: 8, 7: 1}


def _encode_value(endian: str, ftype: int, value) -> bytes:
    if ftype == 2:  # ASCII
        return value.encode("ascii") + b"\x00"
    if ftype == 3:  # SHORT
        vals = value if isinstance(value, tuple) else (value,)
        return struct.pack(endian + "H" * len(vals), *vals)
    if ftype == 4:  # LONG
        vals = value if isinstance(value, tuple) else (value,)
        return struct.pack(endian + "I" * len(vals), *vals)
    if ftype == 5:  # RATIONAL: tuple of (num, den)
        out = b""
        for n, d in value:
            out += struct.pack(endian + "II", n, d)
        return out
    if ftype in (1, 7):  # BYTE / UNDEFINED
        return bytes(value)
    raise ValueError(ftype)


def _count_of(ftype: int, encoded: bytes) -> int:
    return len(encoded) // _TYPE_SIZES[ftype]


def _build_ifd(endian: str, entries: list[tuple[int, int, object]], ifd_offset: int,
               next_ifd_offset: int = 0) -> tuple[bytes, int]:
    """Build one IFD at ifd_offset. Returns (bytes, total_size incl. overflow)."""
    encoded = [(tag, ftype, _encode_value(endian, ftype, value)) for tag, ftype, value in entries]
    ifd_size = 2 + 12 * len(encoded) + 4
    overflow_offset = ifd_offset + ifd_size
    out = struct.pack(endian + "H", len(encoded))
    overflow = b""
    for tag, ftype, raw in encoded:
        count = _count_of(ftype, raw)
        if len(raw) <= 4:
            value_field = raw + b"\x00" * (4 - len(raw))
        else:
            value_field = struct.pack(endian + "I", overflow_offset + len(overflow))
            overflow += raw
            if len(raw) % 2:
                overflow += b"\x00"
        out += struct.pack(endian + "HHI", tag, ftype, count) + value_field
    out += struct.pack(endian + "I", next_ifd_offset)
    return out + overflow, ifd_size + len(overflow)


def make_tiff(endian: str = "<", *, gps: bool = True, gps_coords: bool = True,
              make: str | None = "TestCam", model: str | None = "TestCam X100",
              software: str | None = "TestOS 1.0", artist: str | None = "Jane Doe",
              serial: str | None = "SN12345678", lens_serial: str | None = None,
              makernote: bool = True, thumbnail: bool = True,
              datetime: str | None = "2026:12:01 10:30:00",
              lat: tuple = ((31, 1), (32, 1), (5892, 100)), lat_ref: str = "N",
              lon: tuple = ((74, 1), (20, 1), (2400, 100)), lon_ref: str = "E") -> bytes:
    """Build a TIFF payload. Default GPS ≈ 31.5497, 74.3400 (synthetic)."""
    header = (b"II" if endian == "<" else b"MM") + struct.pack(endian + "HI", 42, 8)

    exif_entries: list[tuple[int, int, object]] = []
    if datetime:
        exif_entries.append((0x9003, 2, datetime))  # DateTimeOriginal
        exif_entries.append((0x9004, 2, datetime))  # DateTimeDigitized
    if serial:
        exif_entries.append((0xA431, 2, serial))
    if lens_serial:
        exif_entries.append((0xA435, 2, lens_serial))
    if makernote:
        exif_entries.append((0x927C, 7, b"TestMakerNote\x00\x01\x02\x03"))

    gps_entries: list[tuple[int, int, object]] = []
    if gps:
        if gps_coords:
            gps_entries += [(1, 2, lat_ref), (2, 5, lat), (3, 2, lon_ref), (4, 5, lon)]
        gps_entries.append((6, 5, ((217, 1),)))  # GPSAltitude
        gps_entries.append((29, 2, "2026:12:01"))  # GPSDateStamp

    thumb_bytes = b"\xff\xd8\xff\xd9" + b"THUMB" * 4  # fake thumbnail payload

    # Layout: header(8) IFD0 ExifIFD GPSIFD IFD1 thumbnail
    # First pass with placeholder pointer values to measure sizes.
    def ifd0_entries(exif_off: int, gps_off: int):
        entries: list[tuple[int, int, object]] = []
        if make:
            entries.append((0x010F, 2, make))
        if model:
            entries.append((0x0110, 2, model))
        if software:
            entries.append((0x0131, 2, software))
        if datetime:
            entries.append((0x0132, 2, datetime))
        if artist:
            entries.append((0x013B, 2, artist))
        if exif_entries:
            entries.append((0x8769, 4, exif_off))
        if gps_entries:
            entries.append((0x8825, 4, gps_off))
        return entries

    def ifd1_entries(thumb_off: int):
        if not thumbnail:
            return []
        return [(0x0201, 4, thumb_off), (0x0202, 4, len(thumb_bytes))]

    _, ifd0_size = _build_ifd(endian, ifd0_entries(0, 0), 8)
    exif_off = 8 + ifd0_size
    _, exif_size = _build_ifd(endian, exif_entries, exif_off) if exif_entries else (b"", 0)
    gps_off = exif_off + exif_size
    _, gps_size = _build_ifd(endian, gps_entries, gps_off) if gps_entries else (b"", 0)
    ifd1_off = gps_off + gps_size
    _, ifd1_size = _build_ifd(endian, ifd1_entries(0), ifd1_off) if thumbnail else (b"", 0)
    thumb_off = ifd1_off + ifd1_size

    ifd0_bytes, _ = _build_ifd(endian, ifd0_entries(exif_off, gps_off), 8,
                               next_ifd_offset=ifd1_off if thumbnail else 0)
    out = header + ifd0_bytes
    if exif_entries:
        out += _build_ifd(endian, exif_entries, exif_off)[0]
    if gps_entries:
        out += _build_ifd(endian, gps_entries, gps_off)[0]
    if thumbnail:
        out += _build_ifd(endian, ifd1_entries(thumb_off), ifd1_off)[0]
        out += thumb_bytes
    return out


# --------------------------------------------------------------------- JPEG

def _seg(marker: int, payload: bytes) -> bytes:
    return b"\xff" + bytes([marker]) + struct.pack(">H", len(payload) + 2) + payload


JFIF_APP0 = _seg(0xE0, b"JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00")
JFXX_APP0 = _seg(0xE0, b"JFXX\x00\x10" + b"\xff\xd8\xff\xd9")
DQT = _seg(0xDB, bytes([0x00]) + bytes([16] * 64))
SOF0 = _seg(0xC0, struct.pack(">BHHB", 8, 16, 16, 1) + bytes([1, 0x11, 0]))
DHT = _seg(0xC4, bytes([0x00]) + bytes([0, 1] + [0] * 14) + bytes([0x00]))
SOS_HDR = _seg(0xDA, bytes([1, 1, 0x00, 0, 63, 0]))
SCAN_DATA = b"\x11\x22\xff\x00\x33\xff\xd0\x44\x55\x66"
EOI = b"\xff\xd9"
SOI = b"\xff\xd8"


def make_jpeg(*, tiff: bytes | None = None, xmp: bool = False, com: bytes | None = None,
              jfxx: bool = False, app13: bool = False, app12: bool = False,
              app2_icc: bool = False, app14_adobe: bool = False,
              multi_scan: bool = False, scan_data: bytes = SCAN_DATA) -> bytes:
    out = bytearray(SOI)
    out += JFIF_APP0
    if jfxx:
        out += JFXX_APP0
    if tiff is not None:
        out += _seg(0xE1, b"Exif\x00\x00" + tiff)
    if xmp:
        out += _seg(0xE1, b"http://ns.adobe.com/xap/1.0/\x00<x:xmpmeta>test</x:xmpmeta>")
    if app13:
        out += _seg(0xED, b"Photoshop 3.0\x00" + b"\x38\x42\x49\x4d\x04\x04")
    if app12:
        out += _seg(0xEC, b"PictureInfo\x00camera data")
    if app2_icc:
        out += _seg(0xE2, b"ICC_PROFILE\x00\x01\x01" + b"\x00" * 16)
    if app14_adobe:
        out += _seg(0xEE, b"Adobe" + b"\x00\x64\x00\x00\x00\x00\x01")
    if com is not None:
        out += _seg(0xFE, com)
    out += DQT + SOF0 + DHT
    out += SOS_HDR + scan_data
    if multi_scan:
        out += DHT + SOS_HDR + scan_data
    out += EOI
    return bytes(out)


# ---------------------------------------------------------------------- PNG

def png_chunk(ctype: bytes, data: bytes, corrupt_crc: bool = False) -> bytes:
    crc = zlib.crc32(ctype + data) & 0xFFFFFFFF
    if corrupt_crc:
        crc ^= 0xFF
    return struct.pack(">I", len(data)) + ctype + data + struct.pack(">I", crc)


IHDR = png_chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0))
IDAT = png_chunk(b"IDAT", zlib.compress(b"\x00\xff\x00\x00"))
IEND = png_chunk(b"IEND", b"")
GAMA = png_chunk(b"gAMA", struct.pack(">I", 45455))
PNG_SIG = b"\x89PNG\r\n\x1a\n"


def make_png(*, text: list[tuple[bytes, bytes]] | None = None, ztxt: bool = False,
             itxt: bool = False, exif_tiff: bytes | None = None, time_chunk: bool = False,
             gama: bool = True, unknown_ancillary: bool = False,
             unknown_critical: bool = False, corrupt_crc: bool = False) -> bytes:
    out = bytearray(PNG_SIG)
    out += IHDR
    if gama:
        out += GAMA
    for keyword, value in (text or []):
        out += png_chunk(b"tEXt", keyword + b"\x00" + value)
    if ztxt:
        out += png_chunk(b"zTXt", b"Comment\x00\x00" + zlib.compress(b"hidden note"))
    if itxt:
        out += png_chunk(b"iTXt", b"Description\x00\x00\x00\x00\x00" + "a description".encode())
    if exif_tiff is not None:
        out += png_chunk(b"eXIf", exif_tiff)
    if time_chunk:
        out += png_chunk(b"tIME", struct.pack(">HBBBBB", 2026, 12, 1, 10, 30, 0))
    if unknown_ancillary:
        out += png_chunk(b"vpAg", b"\x00\x01")
    if unknown_critical:
        out += png_chunk(b"XYZW", b"\x00\x01")
    out += png_chunk(b"IDAT", zlib.compress(b"\x00\xff\x00\x00"), corrupt_crc=corrupt_crc)
    out += IEND
    return bytes(out)
