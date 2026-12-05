"""JPEG segment surgery: parse, inspect and scrub without re-encoding.

Scrubbing rebuilds the file from its original segments: image-data segments
(quantization/Huffman tables, frame headers, scan data) are copied
byte-for-byte, metadata segments (EXIF/XMP APP1, Photoshop APP13, comments,
JFXX thumbnails, unknown APPn) are dropped. Because the entropy-coded scan
data is never touched, a photo that decoded before scrubbing decodes
identically after.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass

from .exif import ExifError, mask_serial, parse_exif
from .models import Finding
from .rules import make_finding

# Marker codes (byte after 0xFF)
M_TEM = 0x01
M_SOF0 = 0xC0
M_DHT = 0xC4
M_JPG = 0xC8
M_DAC = 0xCC
M_RST0 = 0xD0
M_RST7 = 0xD7
M_SOI = 0xD8
M_EOI = 0xD9
M_SOS = 0xDA
M_DQT = 0xDB
M_DNL = 0xDC
M_DRI = 0xDD
M_EXP = 0xDF
M_APP0 = 0xE0
M_APP1 = 0xE1
M_APP2 = 0xE2
M_APP12 = 0xEC
M_APP13 = 0xED
M_APP14 = 0xEE
M_COM = 0xFE

_STANDALONE = {M_TEM, M_SOI, M_EOI} | set(range(M_RST0, M_RST7 + 1))
_SOF_MARKERS = set(range(0xC0, 0xD0)) - {M_DHT, M_JPG, M_DAC}
# Segments required for decoding / rendering that scrubbing always keeps.
_KEEP_ALWAYS = {M_DQT, M_DHT, M_DAC, M_DRI, M_DNL, M_EXP} | _SOF_MARKERS


class JpegError(ValueError):
    """Raised when a JPEG cannot be walked structurally."""


@dataclass
class Segment:
    marker: int
    start: int  # offset of the 0xFF
    end: int  # offset just past the segment (for SOS: past the scan data)
    data: bytes  # segment payload (after length field); empty for standalone/SOS scan
    name: str

    def raw(self, blob: bytes) -> bytes:
        return blob[self.start : self.end]


def _marker_name(marker: int) -> str:
    names = {
        M_SOI: "SOI", M_EOI: "EOI", M_SOS: "SOS", M_DQT: "DQT", M_DHT: "DHT",
        M_DAC: "DAC", M_DRI: "DRI", M_DNL: "DNL", M_COM: "COM", M_TEM: "TEM",
    }
    if marker in names:
        return names[marker]
    if 0xE0 <= marker <= 0xEF:
        return f"APP{marker - 0xE0}"
    if marker in _SOF_MARKERS:
        return f"SOF{marker - 0xC0}"
    if M_RST0 <= marker <= M_RST7:
        return f"RST{marker - M_RST0}"
    return f"FF{marker:02X}"


def _scan_data_end(data: bytes, pos: int) -> int:
    """Walk entropy-coded scan data starting at pos.

    Returns the offset of the 0xFF that begins the next real marker
    (EOI or a following segment in progressive files). FF00 is a stuffed
    data byte and FFD0–FFD7 are restart markers — both are scan data.
    """
    i = pos
    n = len(data)
    while i < n:
        if data[i] != 0xFF:
            i += 1
            continue
        # skip padding FF bytes
        j = i + 1
        while j < n and data[j] == 0xFF:
            j += 1
        if j >= n:
            raise JpegError("truncated scan data (dangling 0xFF)")
        marker = data[j]
        if marker == 0x00 or (M_RST0 <= marker <= M_RST7):
            i = j + 1
            continue
        return i
    raise JpegError("scan data runs to end of file without EOI")


def parse_jpeg(data: bytes) -> list[Segment]:
    """Walk all JPEG segments. Raises JpegError on structural problems."""
    if len(data) < 4 or data[0:2] != b"\xff\xd8":
        raise JpegError("missing JPEG SOI marker")
    segments: list[Segment] = [Segment(M_SOI, 0, 2, b"", "SOI")]
    pos = 2
    seen_sos = False
    while True:
        if pos >= len(data):
            raise JpegError("file ends without EOI")
        if data[pos] != 0xFF:
            raise JpegError(f"expected marker at offset {pos}")
        start = pos
        pos += 1
        while pos < len(data) and data[pos] == 0xFF:
            pos += 1
        if pos >= len(data):
            raise JpegError("truncated marker")
        marker = data[pos]
        pos += 1
        if marker == M_EOI:
            segments.append(Segment(M_EOI, start, pos, b"", "EOI"))
            break
        if marker in _STANDALONE:
            segments.append(Segment(marker, start, pos, b"", _marker_name(marker)))
            continue
        if pos + 2 > len(data):
            raise JpegError("truncated segment length")
        length = struct.unpack_from(">H", data, pos)[0]
        if length < 2:
            raise JpegError(f"invalid segment length {length} at offset {start}")
        seg_end = pos + length
        if seg_end > len(data):
            raise JpegError(f"segment {_marker_name(marker)} runs past end of file")
        payload = data[pos + 2 : seg_end]
        if marker == M_SOS:
            seen_sos = True
            scan_end = _scan_data_end(data, seg_end)
            segments.append(Segment(marker, start, scan_end, payload, "SOS"))
            pos = scan_end
            continue
        segments.append(Segment(marker, start, seg_end, payload, _marker_name(marker)))
        pos = seg_end
    if not seen_sos:
        raise JpegError("no SOS (scan) segment — not a complete JPEG image")
    return segments


def _exif_findings(tiff_bytes: bytes, source: str) -> list[Finding]:
    findings: list[Finding] = []
    try:
        exif = parse_exif(tiff_bytes)
    except ExifError as exc:
        findings.append(
            make_finding("SS-016", f"{source}: EXIF payload present but unparseable ({exc})", "medium")
        )
        return findings
    if exif.has_gps_coords:
        findings.append(
            make_finding(
                "SS-001",
                f"{source}: GPS coordinates present (≈{exif.rounded_coords()}, rounded to 2 decimals)",
            )
        )
    elif exif.gps_ifd_present:
        extra = f" fields: {', '.join(exif.gps_fields)}" if exif.gps_fields else ""
        findings.append(
            make_finding("SS-001", f"{source}: GPS IFD present without coordinates;{extra}", "high")
        )
    device_bits = []
    if exif.make:
        device_bits.append(f"Make={exif.make}")
    if exif.model:
        device_bits.append(f"Model={exif.model}")
    if device_bits:
        findings.append(make_finding("SS-002", f"{source}: " + ", ".join(device_bits)))
    for name, value in exif.serials.items():
        findings.append(
            make_finding("SS-003", f"{source}: {name}={mask_serial(value)} (masked)")
        )
    if exif.software:
        findings.append(make_finding("SS-004", f"{source}: Software={exif.software}"))
    for name, value in exif.datetimes.items():
        findings.append(make_finding("SS-005", f"{source}: {name}={value}"))
    if exif.artist:
        findings.append(make_finding("SS-006", f"{source}: Artist={exif.artist}"))
    if exif.has_thumbnail:
        findings.append(
            make_finding("SS-007", f"{source}: IFD1 embedded thumbnail image present")
        )
    if exif.makernote:
        findings.append(
            make_finding("SS-014", f"{source}: MakerNote present (not decoded)")
        )
    return findings


def inspect_jpeg(data: bytes) -> list[Finding]:
    segments = parse_jpeg(data)
    findings: list[Finding] = []
    for seg in segments:
        if seg.marker == M_APP1:
            if seg.data.startswith(b"Exif\x00\x00"):
                findings.extend(_exif_findings(seg.data[6:], "EXIF"))
            elif seg.data.startswith(b"http://ns.adobe.com/xap/1.0/\x00"):
                findings.append(
                    make_finding("SS-008", f"XMP packet in APP1 ({len(seg.data)} bytes)")
                )
            else:
                findings.append(
                    make_finding("SS-016", f"APP1 segment with unrecognised payload ({len(seg.data)} bytes)")
                )
        elif seg.marker == M_APP0 and seg.data.startswith(b"JFXX\x00"):
            findings.append(
                make_finding("SS-015", "JFXX extension with thumbnail image in APP0")
            )
        elif seg.marker == M_APP13:
            if seg.data.startswith(b"Photoshop 3.0\x00"):
                findings.append(
                    make_finding("SS-009", f"Photoshop IRB in APP13 ({len(seg.data)} bytes) — may carry IPTC")
                )
            else:
                findings.append(make_finding("SS-016", f"APP13 segment ({len(seg.data)} bytes)"))
        elif seg.marker == M_APP12:
            findings.append(
                make_finding("SS-016", f"APP12 segment ({len(seg.data)} bytes) — often legacy camera info", "medium")
            )
        elif seg.marker == M_COM:
            text = seg.data.decode("utf-8", "replace").strip()
            findings.append(
                make_finding("SS-010", f"JPEG comment: {text[:80]!r}" if text else "JPEG comment (empty)")
            )
        elif 0xE0 <= seg.marker <= 0xEF and not _is_kept_app(seg):
            findings.append(
                make_finding("SS-016", f"{seg.name} segment ({len(seg.data)} bytes) dropped by scrubbing")
            )
    return findings


def _is_kept_app(seg: Segment) -> bool:
    """APP segments scrubbing keeps: JFIF APP0, ICC APP2, Adobe APP14."""
    if seg.marker == M_APP0:
        return seg.data.startswith(b"JFIF\x00")
    if seg.marker == M_APP2:
        return seg.data.startswith(b"ICC_PROFILE\x00")
    if seg.marker == M_APP14:
        return seg.data.startswith(b"Adobe")
    return False


def scrub_jpeg(data: bytes) -> tuple[bytes, list[str]]:
    """Return (scrubbed_bytes, dropped_segment_names).

    Kept segments and scan data are copied byte-for-byte. Raises JpegError
    if the input does not walk cleanly to SOS + EOI.
    """
    segments = parse_jpeg(data)
    out = bytearray()
    dropped: list[str] = []
    for seg in segments:
        keep = (
            seg.marker in (M_SOI, M_EOI, M_SOS)
            or seg.marker in _KEEP_ALWAYS
            or _is_kept_app(seg)
        )
        if keep:
            out += seg.raw(data)
        else:
            dropped.append(seg.name)
    result = bytes(out)
    # Structural validation of the output: must walk to SOS + EOI.
    parse_jpeg(result)
    return result, dropped
