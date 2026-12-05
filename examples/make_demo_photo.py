#!/usr/bin/env python3
"""Generate synthetic demo photos with planted metadata for ScrubSeeker.

Creates demo.jpg (EXIF with GPS, camera serial, thumbnail, XMP, comment)
and demo.png (text chunks, eXIf with GPS, tIME) in this directory. The
coordinates and serials are invented test data — no real photo is used.

Usage: python3 examples/make_demo_photo.py
Then:  python3 -m scrubseeker inspect examples/demo.jpg examples/demo.png
       python3 -m scrubseeker scrub examples/demo.jpg examples/demo.png
       python3 -m scrubseeker verify examples/demo.scrubbed.jpg examples/demo.scrubbed.png
"""

from __future__ import annotations

import os
import struct
import sys
import zlib

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tests"))
from support import make_jpeg, make_png, make_tiff  # noqa: E402


def main() -> int:
    here = os.path.dirname(os.path.abspath(__file__))
    tiff = make_tiff("<")  # GPS ≈ 31.55, 74.34 (synthetic), serial, thumbnail, MakerNote
    jpg = make_jpeg(tiff=tiff, xmp=True, com=b"family picnic at the park", jfxx=True)
    png = make_png(
        text=[(b"Author", b"Jane Doe"), (b"Description", b"picnic photo")],
        exif_tiff=make_tiff(">"),
        time_chunk=True,
    )
    for name, blob in (("demo.jpg", jpg), ("demo.png", png)):
        path = os.path.join(here, name)
        with open(path, "wb") as fh:
            fh.write(blob)
        print(f"wrote {path} ({len(blob)} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
