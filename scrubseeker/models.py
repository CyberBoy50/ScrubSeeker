"""Data models for ScrubSeeker findings and per-file reports."""

from __future__ import annotations

from dataclasses import dataclass, field

SEVERITIES = ("critical", "high", "medium", "low")


@dataclass
class Finding:
    rule_id: str
    title: str
    severity: str
    evidence: str

    def to_dict(self) -> dict:
        return {
            "rule": self.rule_id,
            "title": self.title,
            "severity": self.severity,
            "evidence": self.evidence,
        }


@dataclass
class FileReport:
    path: str
    format: str | None = None  # "jpeg" | "png"
    findings: list[Finding] = field(default_factory=list)
    error: str | None = None
    # scrub-only fields
    output_path: str | None = None
    bytes_before: int | None = None
    bytes_after: int | None = None
    dropped: list[str] = field(default_factory=list)
    verified_clean: bool | None = None

    @property
    def clean(self) -> bool:
        return self.error is None and not self.findings

    def to_dict(self) -> dict:
        data: dict = {
            "path": self.path,
            "format": self.format,
            "clean": self.clean,
            "findings": [f.to_dict() for f in self.findings],
        }
        if self.error is not None:
            data["error"] = self.error
        if self.output_path is not None:
            data["output_path"] = self.output_path
            data["bytes_before"] = self.bytes_before
            data["bytes_after"] = self.bytes_after
            data["dropped"] = self.dropped
            data["verified_clean"] = self.verified_clean
        return data
