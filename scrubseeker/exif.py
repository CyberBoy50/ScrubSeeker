"""Minimal EXIF/TIFF parser (read-only).

Parses a TIFF payload (the bytes after the JPEG APP1 "Exif\\0\\0" header, or a
PNG eXIf chunk body) and extracts the privacy-relevant signals: GPS
coordinates, make/model, serial numbers, timestamps, author, software,
MakerNote presence and the IFD1 embedded thumbnail.

GPS coordinates are exposed rounded to 2 decimal places only — full
precision never leaves this module in a report.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass, field

# TIFF field type sizes
_TYPE_SIZES = {1: 1, 2: 1, 3: 2, 4: 4, 5: 8, 6: 1, 7: 1, 8: 2, 9: 4, 10: 8, 11: 4, 12: 8, 13: 4}

TAG_MAKE = 0x010F
TAG_MODEL = 0x0110
TAG_SOFTWARE = 0x0131
TAG_DATETIME = 0x0132
TAG_ARTIST = 0x013B
TAG_XP_AUTHOR = 0x9C9D
TAG_EXIF_IFD = 0x8769
TAG_GPS_IFD = 0x8825
TAG_DATETIME_ORIGINAL = 0x9003
TAG_DATETIME_DIGITIZED = 0x9004
TAG_MAKERNOTE = 0x927C
TAG_BODY_SERIAL = 0xA431
TAG_LENS_SERIAL = 0xA435
TAG_JPEG_INTERCHANGE_FORMAT = 0x0201
TAG_JPEG_INTERCHANGE_FORMAT_LENGTH = 0x0202
TAG_STRIP_OFFSETS = 0x0111

GPS_LAT_REF, GPS_LAT, GPS_LON_REF, GPS_LON = 1, 2, 3, 4
GPS_ALTITUDE = 6
GPS_TIMESTAMP = 7
GPS_DATESTAMP = 29


class ExifError(ValueError):
    """Raised when a TIFF payload cannot be parsed."""


@dataclass
class ExifData:
    make: str | None = None
    model: str | None = None
    software: str | None = None
    datetimes: dict[str, str] = field(default_factory=dict)
    artist: str | None = None
    serials: dict[str, str] = field(default_factory=dict)
    makernote: bool = False
    has_thumbnail: bool = False
    gps_ifd_present: bool = False
    gps_fields: list[str] = field(default_factory=list)
    latitude: float | None = None
    longitude: float | None = None

    @property
    def has_gps_coords(self) -> bool:
        return self.latitude is not None and self.longitude is not None

    def rounded_coords(self) -> str:
        """Coordinates rounded to 2 decimals — the only precision ever reported."""
        if not self.has_gps_coords:
            return ""
        return f"{self.latitude:.2f}, {self.longitude:.2f}"


def mask_serial(value: str) -> str:
    """Mask a serial number for reports: first 2 + last 2 chars only."""
    value = value.strip()
    if len(value) <= 4:
        return "*" * len(value)
    return f"{value[:2]}***{value[-2:]}"


class _Tiff:
    def __init__(self, data: bytes):
        if len(data) < 8:
            raise ExifError("TIFF payload too short")
        order = data[:2]
        if order == b"II":
            self.endian = "<"
        elif order == b"MM":
            self.endian = ">"
        else:
            raise ExifError("bad TIFF byte-order mark")
        self.data = data
        magic = self._u16(2)
        if magic != 42:
            raise ExifError(f"bad TIFF magic {magic}")
        self.ifd0_offset = self._u32(4)

    def _u16(self, off: int) -> int:
        if off + 2 > len(self.data):
            raise ExifError("TIFF read past end")
        return struct.unpack_from(self.endian + "H", self.data, off)[0]

    def _u32(self, off: int) -> int:
        if off + 4 > len(self.data):
            raise ExifError("TIFF read past end")
        return struct.unpack_from(self.endian + "I", self.data, off)[0]

    def read_ifd(self, offset: int) -> tuple[dict[int, object], int]:
        """Return ({tag: value}, next_ifd_offset). Values are decoded Python objects."""
        if offset == 0:
            return {}, 0
        count = self._u16(offset)
        entries: dict[int, object] = {}
        pos = offset + 2
        for _ in range(count):
            if pos + 12 > len(self.data):
                raise ExifError("IFD entry past end of TIFF payload")
            tag = self._u16(pos)
            ftype = self._u16(pos + 2)
            num = self._u32(pos + 4)
            raw_value_field = self.data[pos + 8 : pos + 12]
            entries[tag] = self._decode(ftype, num, raw_value_field)
            pos += 12
        next_ifd = self._u32(pos) if pos + 4 <= len(self.data) else 0
        return entries, next_ifd

    def _decode(self, ftype: int, num: int, value_field: bytes) -> object:
        size = _TYPE_SIZES.get(ftype, 1) * num
        if size <= 4:
            raw = value_field[:size]
        else:
            off = struct.unpack(self.endian + "I", value_field)[0]
            if off + size > len(self.data):
                raise ExifError("TIFF value offset past end")
            raw = self.data[off : off + size]
        e = self.endian
        if ftype == 2:  # ASCII
            return raw.split(b"\x00")[0].decode("utf-8", "replace").strip()
        if ftype == 1 or ftype == 6 or ftype == 7:  # BYTE/SBYTE/UNDEFINED
            return bytes(raw)
        if ftype == 3:
            vals = struct.unpack(e + "H" * num, raw)
            return vals[0] if num == 1 else vals
        if ftype == 8:
            vals = struct.unpack(e + "h" * num, raw)
            return vals[0] if num == 1 else vals
        if ftype == 4 or ftype == 13:
            vals = struct.unpack(e + "I" * num, raw)
            return vals[0] if num == 1 else vals
        if ftype == 9:
            vals = struct.unpack(e + "i" * num, raw)
            return vals[0] if num == 1 else vals
        if ftype == 5:  # RATIONAL
            out = []
            for i in range(num):
                n, d = struct.unpack_from(e + "II", raw, i * 8)
                out.append(n / d if d else 0.0)
            return tuple(out)
        if ftype == 10:  # SRATIONAL
            out = []
            for i in range(num):
                n, d = struct.unpack_from(e + "ii", raw, i * 8)
                out.append(n / d if d else 0.0)
            return tuple(out)
        if ftype == 11:
            vals = struct.unpack(e + "f" * num, raw)
            return vals[0] if num == 1 else vals
        if ftype == 12:
            vals = struct.unpack(e + "d" * num, raw)
            return vals[0] if num == 1 else vals
        return bytes(raw)


def _as_text(value: object) -> str | None:
    if isinstance(value, str):
        return value or None
    if isinstance(value, (bytes, bytearray)):
        text = bytes(value).split(b"\x00")[0].decode("utf-8", "replace").strip()
        return text or None
    return None


def _dms_to_decimal(dms: object, ref: object) -> float | None:
    if not isinstance(dms, tuple) or len(dms) < 3:
        return None
    try:
        deg, minutes, seconds = float(dms[0]), float(dms[1]), float(dms[2])
    except (TypeError, ValueError):
        return None
    value = deg + minutes / 60.0 + seconds / 3600.0
    ref_text = _as_text(ref) or ""
    if ref_text.upper() in ("S", "W"):
        value = -value
    return value


def parse_exif(data: bytes) -> ExifData:
    """Parse a TIFF payload into ExifData. Raises ExifError on malformed input."""
    tiff = _Tiff(data)
    result = ExifData()
    ifd0, next_ifd = tiff.read_ifd(tiff.ifd0_offset)

    result.make = _as_text(ifd0.get(TAG_MAKE))
    result.model = _as_text(ifd0.get(TAG_MODEL))
    result.software = _as_text(ifd0.get(TAG_SOFTWARE))
    result.artist = _as_text(ifd0.get(TAG_ARTIST)) or _as_text(ifd0.get(TAG_XP_AUTHOR))
    dt = _as_text(ifd0.get(TAG_DATETIME))
    if dt:
        result.datetimes["DateTime"] = dt

    exif_off = ifd0.get(TAG_EXIF_IFD)
    if isinstance(exif_off, int) and exif_off:
        exif_ifd, _ = tiff.read_ifd(exif_off)
        dto = _as_text(exif_ifd.get(TAG_DATETIME_ORIGINAL))
        if dto:
            result.datetimes["DateTimeOriginal"] = dto
        dtd = _as_text(exif_ifd.get(TAG_DATETIME_DIGITIZED))
        if dtd:
            result.datetimes["DateTimeDigitized"] = dtd
        body = _as_text(exif_ifd.get(TAG_BODY_SERIAL))
        if body:
            result.serials["BodySerialNumber"] = body
        lens = _as_text(exif_ifd.get(TAG_LENS_SERIAL))
        if lens:
            result.serials["LensSerialNumber"] = lens
        if TAG_MAKERNOTE in exif_ifd:
            result.makernote = True

    gps_off = ifd0.get(TAG_GPS_IFD)
    if isinstance(gps_off, int) and gps_off:
        gps_ifd, _ = tiff.read_ifd(gps_off)
        result.gps_ifd_present = True
        result.latitude = _dms_to_decimal(gps_ifd.get(GPS_LAT), gps_ifd.get(GPS_LAT_REF))
        result.longitude = _dms_to_decimal(gps_ifd.get(GPS_LON), gps_ifd.get(GPS_LON_REF))
        if GPS_ALTITUDE in gps_ifd:
            result.gps_fields.append("GPSAltitude")
        if GPS_TIMESTAMP in gps_ifd:
            result.gps_fields.append("GPSTimeStamp")
        if GPS_DATESTAMP in gps_ifd:
            result.gps_fields.append("GPSDateStamp")

    if next_ifd:
        ifd1, _ = tiff.read_ifd(next_ifd)
        if TAG_JPEG_INTERCHANGE_FORMAT in ifd1 or TAG_STRIP_OFFSETS in ifd1:
            result.has_thumbnail = True

    return result
