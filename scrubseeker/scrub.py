"""Orchestration: detect format, inspect, scrub, verify."""

from __future__ import annotations

import os

from .jpeg import JpegError, inspect_jpeg, scrub_jpeg
from .models import FileReport
from .png import PNG_SIGNATURE, PngError, inspect_png, scrub_png

ParseError = (JpegError, PngError)


def detect_format(data: bytes) -> str | None:
    if data[:2] == b"\xff\xd8":
        return "jpeg"
    if data[:8] == PNG_SIGNATURE:
        return "png"
    return None


def inspect_bytes(path: str, data: bytes) -> FileReport:
    report = FileReport(path=path)
    fmt = detect_format(data)
    if fmt is None:
        report.error = "unsupported format (only JPEG and PNG are supported)"
        return report
    report.format = fmt
    try:
        report.findings = inspect_jpeg(data) if fmt == "jpeg" else inspect_png(data)
    except ParseError as exc:
        report.error = str(exc)
    return report


def inspect_file(path: str) -> FileReport:
    try:
        with open(path, "rb") as fh:
            data = fh.read()
    except OSError as exc:
        return FileReport(path=path, error=f"cannot read file: {exc.strerror or exc}")
    return inspect_bytes(path, data)


def verify_file(path: str) -> FileReport:
    """Verify = inspect; clean means zero findings."""
    return inspect_file(path)


def _output_path(path: str, out_dir: str | None, in_place: bool) -> str:
    if in_place:
        return path
    directory, filename = os.path.split(path)
    stem, ext = os.path.splitext(filename)
    name = f"{stem}.scrubbed{ext}"
    return os.path.join(out_dir or directory or ".", name)


def scrub_file(path: str, out_dir: str | None = None, in_place: bool = False) -> FileReport:
    """Scrub one file, then re-inspect the written output to verify it is clean.

    Unparseable files are refused (error set, nothing written). The original
    is never modified unless in_place is True.
    """
    try:
        with open(path, "rb") as fh:
            data = fh.read()
    except OSError as exc:
        return FileReport(path=path, error=f"cannot read file: {exc.strerror or exc}")

    report = FileReport(path=path, bytes_before=len(data))
    fmt = detect_format(data)
    if fmt is None:
        report.error = "unsupported format (only JPEG and PNG are supported)"
        return report
    report.format = fmt
    try:
        report.findings = inspect_jpeg(data) if fmt == "jpeg" else inspect_png(data)
        scrubbed, dropped = scrub_jpeg(data) if fmt == "jpeg" else scrub_png(data)
    except ParseError as exc:
        report.error = f"refusing to scrub unparseable file: {exc}"
        return report

    out_path = _output_path(path, out_dir, in_place)
    try:
        if out_dir:
            os.makedirs(out_dir, exist_ok=True)
        with open(out_path, "wb") as fh:
            fh.write(scrubbed)
    except OSError as exc:
        report.error = f"cannot write output: {exc.strerror or exc}"
        return report

    report.output_path = out_path
    report.bytes_after = len(scrubbed)
    report.dropped = dropped

    check = inspect_bytes(out_path, scrubbed)
    report.verified_clean = check.error is None and not check.findings
    if not report.verified_clean:
        remaining = "; ".join(f"{f.rule_id} {f.title}" for f in check.findings)
        report.error = f"verification failed — metadata remains after scrub: {remaining or check.error}"
    return report
