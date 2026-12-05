"""Command-line interface.

Exit codes (all commands): 0 = clean/success, 1 = metadata found (inspect /
verify) or verification failure (scrub), 2 = usage error or a file could not
be parsed/read. When both findings and errors occur, 2 wins.
"""

from __future__ import annotations

import argparse
import sys

from . import __version__
from .models import FileReport
from .report import render_json, render_rules, render_text
from .scrub import inspect_file, scrub_file, verify_file


def _add_format(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--format", choices=("text", "json"), default="text",
                        help="report format (default: text)")
    parser.add_argument("--output", metavar="FILE",
                        help="write the report to FILE instead of stdout")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="scrubseeker",
        description="Scrub EXIF/GPS/camera metadata from JPEG and PNG photos "
                    "without re-encoding, then verify the result is clean.",
    )
    parser.add_argument("--version", action="version", version=f"ScrubSeeker {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    p_inspect = sub.add_parser("inspect", help="report metadata found in photos (exit 1 if any)")
    p_inspect.add_argument("files", nargs="+", metavar="PHOTO")
    _add_format(p_inspect)

    p_scrub = sub.add_parser("scrub", help="write metadata-free copies and verify them")
    p_scrub.add_argument("files", nargs="+", metavar="PHOTO")
    p_scrub.add_argument("--in-place", action="store_true",
                         help="overwrite the original files (default: write <name>.scrubbed<ext>)")
    p_scrub.add_argument("--out-dir", metavar="DIR",
                         help="write scrubbed copies into DIR")
    _add_format(p_scrub)

    p_verify = sub.add_parser("verify", help="assert photos are clean (exit 0 clean / 1 dirty)")
    p_verify.add_argument("files", nargs="+", metavar="PHOTO")
    _add_format(p_verify)

    sub.add_parser("rules", help="list all numbered rules")
    return parser


def _emit(reports: list[FileReport], command: str, fmt: str, output: str | None) -> None:
    text = render_json(reports, command) if fmt == "json" else render_text(reports, command)
    if output:
        with open(output, "w", encoding="utf-8") as fh:
            fh.write(text)
    else:
        sys.stdout.write(text)


def _exit_code(reports: list[FileReport], command: str) -> int:
    if any(r.error is not None for r in reports):
        return 2
    if command in ("inspect", "verify"):
        return 1 if any(r.findings for r in reports) else 0
    # scrub: error already handled above (verification failure sets error)
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "rules":
        sys.stdout.write(render_rules())
        return 0

    if args.command == "scrub" and args.in_place and args.out_dir:
        parser.error("--in-place and --out-dir cannot be used together")

    if args.command == "inspect":
        reports = [inspect_file(f) for f in args.files]
    elif args.command == "verify":
        reports = [verify_file(f) for f in args.files]
    else:  # scrub
        reports = [scrub_file(f, out_dir=args.out_dir, in_place=args.in_place) for f in args.files]

    _emit(reports, args.command, args.format, args.output)
    return _exit_code(reports, args.command)


if __name__ == "__main__":
    raise SystemExit(main())
