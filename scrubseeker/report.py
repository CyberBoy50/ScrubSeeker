"""Text and JSON report rendering."""

from __future__ import annotations

import json

from . import __version__
from .models import FileReport
from .rules import RULES


def _finding_lines(report: FileReport) -> list[str]:
    lines = []
    for f in report.findings:
        lines.append(f"  [{f.rule_id}] {f.title} — severity: {f.severity}")
        lines.append(f"    Evidence: {f.evidence}")
    return lines


def render_text(reports: list[FileReport], command: str) -> str:
    out: list[str] = []
    out.append("=" * 72)
    out.append(f"ScrubSeeker v{__version__} — photo metadata {command} report")
    out.append("=" * 72)
    out.append("")
    dirty = sum(1 for r in reports if r.error is None and r.findings)
    errors = sum(1 for r in reports if r.error is not None)
    clean = sum(1 for r in reports if r.clean)
    out.append("Summary")
    out.append("-" * 72)
    out.append(f"Files processed: {len(reports)} · clean: {clean} · with metadata: {dirty} · errors: {errors}")
    out.append("")
    out.append("Per-file detail")
    out.append("-" * 72)
    for r in reports:
        fmt = (r.format or "unknown").upper()
        if r.error is not None and r.output_path is None:
            out.append(f"{r.path} ({fmt}) — ERROR: {r.error}")
            out.append("")
            continue
        verdict = "CLEAN" if not r.findings else f"{len(r.findings)} finding(s)"
        out.append(f"{r.path} ({fmt}) — {verdict}")
        out.extend(_finding_lines(r))
        if r.output_path is not None:
            out.append(
                f"  Scrubbed → {r.output_path} ({r.bytes_before} → {r.bytes_after} bytes; "
                f"dropped: {', '.join(r.dropped) if r.dropped else 'nothing'})"
            )
            out.append(
                "  Verification: CLEAN — re-inspection found no metadata"
                if r.verified_clean
                else f"  Verification: FAILED — {r.error}"
            )
        out.append("")
    return "\n".join(out).rstrip() + "\n"


def render_json(reports: list[FileReport], command: str) -> str:
    payload = {
        "tool": "ScrubSeeker",
        "version": __version__,
        "command": command,
        "files": [r.to_dict() for r in reports],
        "summary": {
            "files": len(reports),
            "clean": sum(1 for r in reports if r.clean),
            "with_metadata": sum(1 for r in reports if r.error is None and r.findings),
            "errors": sum(1 for r in reports if r.error is not None),
        },
    }
    return json.dumps(payload, indent=2) + "\n"


def render_rules() -> str:
    lines = [f"ScrubSeeker v{__version__} — {len(RULES)} rules", ""]
    for rule_id in sorted(RULES):
        title, severity, description = RULES[rule_id]
        lines.append(f"[{rule_id}] {title} (severity: {severity})")
        lines.append(f"    {description}")
    return "\n".join(lines) + "\n"
