"""Numbered finding rules SS-001 … SS-016.

Every metadata signal ScrubSeeker reports maps to exactly one rule, so a
report can be audited rule by rule. Severities: critical = direct location
exposure, high = strong identifying data, medium = identifying context,
low = weak signals worth removing anyway.
"""

from __future__ import annotations

from .models import Finding

RULES: dict[str, tuple[str, str, str]] = {
    # rule_id: (title, severity, description)
    "SS-001": (
        "GPS location data present",
        "critical",
        "EXIF GPS IFD with latitude/longitude (or other GPS fields) — reveals where the photo was taken",
    ),
    "SS-002": (
        "Camera make/model tags",
        "medium",
        "EXIF Make/Model tags identify the device that took the photo",
    ),
    "SS-003": (
        "Camera or lens serial number",
        "high",
        "EXIF BodySerialNumber/LensSerialNumber uniquely identify a physical device",
    ),
    "SS-004": (
        "Software tag",
        "low",
        "EXIF Software tag names the app or firmware that produced the file",
    ),
    "SS-005": (
        "Creation timestamp",
        "medium",
        "EXIF DateTime/DateTimeOriginal/DateTimeDigitized reveal when the photo was taken or edited",
    ),
    "SS-006": (
        "Author/artist tag",
        "medium",
        "EXIF Artist/XPAuthor tags name the photo's author",
    ),
    "SS-007": (
        "Embedded EXIF thumbnail",
        "high",
        "IFD1 thumbnail image inside EXIF — may show the pre-edit version of the photo",
    ),
    "SS-008": (
        "XMP packet",
        "medium",
        "Adobe XMP metadata packet (JPEG APP1) — can carry descriptions, history and identifiers",
    ),
    "SS-009": (
        "IPTC / Photoshop IRB metadata",
        "medium",
        "JPEG APP13 Photoshop image resource block — commonly carries IPTC captions and credits",
    ),
    "SS-010": (
        "JPEG comment segment",
        "medium",
        "JPEG COM segment with free-text comment",
    ),
    "SS-011": (
        "PNG text chunk",
        "medium",
        "PNG tEXt/iTXt/zTXt chunk with keyword/value text (author, description, location, …)",
    ),
    "SS-012": (
        "PNG eXIf chunk",
        "high",
        "PNG eXIf chunk carrying a full EXIF/TIFF payload",
    ),
    "SS-013": (
        "PNG modification time chunk",
        "low",
        "PNG tIME chunk records when the image was last modified",
    ),
    "SS-014": (
        "MakerNote present",
        "low",
        "EXIF MakerNote (proprietary camera data; reported, not decoded — may contain serials/settings)",
    ),
    "SS-015": (
        "JFXX thumbnail extension",
        "high",
        "JPEG APP0 JFXX extension carrying a thumbnail image",
    ),
    "SS-016": (
        "Other metadata segment/chunk",
        "low",
        "Non-essential APP segment (JPEG) or unknown ancillary chunk (PNG) dropped by scrubbing",
    ),
}


def make_finding(rule_id: str, evidence: str, severity: str | None = None) -> Finding:
    title, default_severity, _ = RULES[rule_id]
    return Finding(
        rule_id=rule_id,
        title=title,
        severity=severity or default_severity,
        evidence=evidence,
    )
