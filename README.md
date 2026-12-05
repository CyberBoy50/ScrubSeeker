# ScrubSeeker

**Photo metadata scrubber with proof — remove EXIF/GPS/camera data from JPEG and PNG photos without re-encoding, then verify it is really gone.**

Every photo from a phone carries hidden metadata: GPS coordinates of where it was taken, camera model and serial number, timestamps, author names, even a thumbnail of the pre-edit image. ScrubSeeker finds that metadata, removes it by byte-preserving segment surgery (the image data is copied byte-for-byte, never re-encoded, so quality is untouched), and then re-inspects the output to prove nothing remains. Built for safe photo sharing: check a client's product photos — or your own social posts — and prove the GPS is gone before anything is posted.

- **16 numbered rules (SS-001 … SS-016)**, each with severity and evidence
- **Byte-preserving scrub**: JPEG scan data and PNG IDAT chunks are copied byte-identical — no re-encode, no quality loss
- **GPS-safe reporting**: coordinates are only ever shown rounded to 2 decimals; serial numbers are masked
- **Self-verifying**: `scrub` automatically re-inspects its own output; `verify` is a CI gate (exit 0 clean / 1 dirty / 2 error)
- **Safe by default**: originals are never touched unless you pass `--in-place`; unparseable files are refused, never "fixed" by guessing
- **Zero dependencies**: Python 3.10+ standard library only — nothing to `pip install`

## Upstream

ScrubSeeker is an independent upgrade inspired by the public concept of **[Draklyfg/photo-scrub](https://github.com/Draklyfg/photo-scrub)** (MIT License) — a byte-preserving EXIF/GPS scrubber with verification. ScrubSeeker keeps the "scrub without re-encoding, then prove it" idea, rewrites it from scratch in dependency-free Python, and adds numbered rules with severities, PNG eXIf/text handling, GPS/serial reporting safeguards and CI-friendly exit codes. **No upstream code is copied** — every parser, rule and report line here is original.

## Quick start (step by step)

You need: Python 3.10 or newer. Nothing else — no `pip install`, no API key, fully offline.

**Step 1 — Download the tool**

```bash
git clone https://github.com/CyberBoy50/ScrubSeeker.git
cd ScrubSeeker
```

**Step 2 — Check it runs**

```bash
python3 -m scrubseeker --version
```

You should see:

```
ScrubSeeker 1.0.0
```

**Step 3 — Inspect the included example photo**

```bash
python3 -m scrubseeker inspect examples/demo.jpg
```

You should see (first lines):

```
ScrubSeeker v1.0.0 — photo metadata inspect report

Summary
Files processed: 1 · clean: 0 · with metadata: 1 · errors: 0

examples/demo.jpg (JPEG) — 13 finding(s)
  [SS-001] GPS location data present — severity: critical
```

(If `examples/demo.jpg` is missing, regenerate it first: `python3 examples/make_demo_photo.py`.)

**Step 4 — Scrub it and verify the copy is clean**

```bash
python3 -m scrubseeker scrub examples/demo.jpg --out-dir scrubbed
python3 -m scrubseeker verify scrubbed/demo.scrubbed.jpg
```

The verify report should say `clean: 1 · with metadata: 0`.

**Step 5 — Scrub your own photo**

```bash
python3 -m scrubseeker scrub my-photo.jpg
```

This writes `my-photo.scrubbed.jpg` next to the original — the original is never changed unless you pass `--in-place`.

Full command list: see [Usage](#usage) below. All rules: `python3 -m scrubseeker rules`.

## Install

ScrubSeeker needs only Python 3.10 or newer:

```bash
git clone https://github.com/CyberBoy50/ScrubSeeker.git
cd ScrubSeeker
python3 -m scrubseeker --version
```

Optionally install the `scrubseeker` command:

```bash
pip install .
scrubseeker --version
```

## Usage

```bash
# What metadata is hiding in these photos? (exit 1 if anything is found)
python3 -m scrubseeker inspect photo.jpg screenshot.png

# Scrub: writes photo.scrubbed.jpg etc., originals untouched, output auto-verified
python3 -m scrubseeker scrub photo.jpg screenshot.png

# Scrub into a folder, or overwrite in place (explicit opt-in)
python3 -m scrubseeker scrub *.jpg --out-dir ./clean
python3 -m scrubseeker scrub photo.jpg --in-place

# CI gate: fail the build if a photo still carries metadata
python3 -m scrubseeker verify ./clean/*.jpg

# Machine-readable JSON report
python3 -m scrubseeker inspect photo.jpg --format json --output report.json

# List all 16 rules
python3 -m scrubseeker rules
```

Exit codes: `0` = clean/success, `1` = metadata found (`inspect`/`verify`) or verification failure (`scrub`), `2` = usage error or a file could not be parsed/read. When both findings and errors occur, `2` wins.

## Example

Generate the synthetic demo photos (planted GPS, serial, thumbnail, XMP, text chunks — invented test data, no real photo), then run the round-trip:

```bash
python3 examples/make_demo_photo.py
python3 -m scrubseeker inspect examples/demo.jpg examples/demo.png
python3 -m scrubseeker scrub examples/demo.jpg examples/demo.png
python3 -m scrubseeker verify examples/demo.scrubbed.jpg examples/demo.scrubbed.png
```

Real output from that run (trimmed):

```
examples/demo.jpg (JPEG) — 13 finding(s)
  [SS-001] GPS location data present — severity: critical
    Evidence: EXIF: GPS coordinates present (≈31.55, 74.34, rounded to 2 decimals)
  [SS-002] Camera make/model tags — severity: medium
    Evidence: EXIF: Make=TestCam, Model=TestCam X100
  [SS-003] Camera or lens serial number — severity: high
    Evidence: EXIF: BodySerialNumber=SN***78 (masked)
  [SS-007] Embedded EXIF thumbnail — severity: high
    Evidence: EXIF: IFD1 embedded thumbnail image present
  [SS-008] XMP packet — severity: medium
    Evidence: XMP packet in APP1 (56 bytes)
  [SS-010] JPEG comment segment — severity: medium
    Evidence: JPEG comment: 'family picnic at the park'
  Scrubbed → examples/demo.scrubbed.jpg (745 → 146 bytes; dropped: APP0, APP1, APP1, COM)
  Verification: CLEAN — re-inspection found no metadata

examples/demo.scrubbed.jpg (JPEG) — CLEAN
examples/demo.scrubbed.png (PNG) — CLEAN
```

`inspect` exited 1 (metadata found), `scrub` exited 0, `verify` on the scrubbed copies exited 0. The PNG demo (665 → 85 bytes) dropped its `tEXt`, `eXIf` and `tIME` chunks.

ScrubSeeker was also checked against a real 1600×1600 JPEG with EXIF GPS planted by an external encoder: the GPS was detected, the scrubbed file verified clean (563,557 → 563,349 bytes), and the decoded pixels before and after scrubbing were bit-identical — the scrub removed metadata only, never touching image data.

## Rules

| Rule | Severity | Detects |
| --- | --- | --- |
| SS-001 | critical | GPS location data (coordinates reported rounded to 2 decimals) |
| SS-002 | medium | Camera make/model tags |
| SS-003 | high | Camera/lens serial number (reported masked) |
| SS-004 | low | Software tag |
| SS-005 | medium | Creation timestamps (DateTime / Original / Digitized) |
| SS-006 | medium | Author/artist tag |
| SS-007 | high | Embedded EXIF thumbnail (may show the pre-edit image) |
| SS-008 | medium | XMP packet (JPEG APP1) |
| SS-009 | medium | IPTC / Photoshop IRB (JPEG APP13) |
| SS-010 | medium | JPEG comment segment |
| SS-011 | medium | PNG text chunk (tEXt/iTXt/zTXt) |
| SS-012 | high | PNG eXIf chunk (full EXIF payload) |
| SS-013 | low | PNG tIME modification-time chunk |
| SS-014 | low | MakerNote present (reported, not decoded) |
| SS-015 | high | JFXX thumbnail extension (JPEG APP0) |
| SS-016 | low | Other metadata segment / unknown ancillary chunk dropped by scrubbing |

## How the scrub works

**JPEG**: the file is walked segment by segment. Decoding segments (quantization and Huffman tables, frame headers, restart intervals) and the entropy-coded scan data are copied byte-for-byte; the JFIF APP0 header, ICC color profile (APP2) and Adobe APP14 transform are kept because they affect rendering, not identity. Everything else — EXIF/XMP APP1, Photoshop APP13, comments, JFXX thumbnails, unknown APPn — is dropped. The output is re-walked to prove it still reaches SOS and EOI.

**PNG**: chunks are copied byte-for-byte (CRCs stay valid because kept chunk bytes never change). Critical chunks plus rendering ancillaries (transparency, gamma, color profile/space, background, histogram, pixel dimensions) are kept; text, eXIf, tIME and unknown ancillary chunks are dropped. An unknown *critical* chunk makes the file unscrubbable — ScrubSeeker refuses rather than risk corrupting the image.

After writing, `scrub` re-inspects the output file and fails loudly if anything remains. Files that do not parse cleanly (truncated, bad CRC, missing SOS/EOI) are refused with an error — never partially rewritten.

## Tests

```bash
python3 -m unittest discover -s tests -v
```

**115 tests, all passing.** The suite builds synthetic JPEG/PNG/EXIF bytes in code (both TIFF endiannesses, GPS extraction, thumbnail detection, scan-data stuffing/restart handling, progressive multi-scan files, PNG CRC handling) and covers scrub byte-preservation (scan data and IDAT identical before/after), refusal of unparseable files, GPS-precision and serial masking in reports, JSON output and CLI exit codes. No real photos are used anywhere.

## AUTHORISED USE ONLY

ScrubSeeker is a privacy tool for photos **you own or have permission to process** — your own photos, or a client's under an agreed review. Removing metadata does not anonymize the image itself: faces, license plates, documents and landmarks visible in the pixels are untouched, and a scrubbed photo can still identify people and places by what it shows. Do not use scrubbing to strip copyright or ownership metadata from other people's work.

## Known limits (honest list)

- **JPEG and PNG only.** HEIC, WebP, TIFF, GIF and RAW formats are reported as unsupported (exit 2), never guessed at. Many phones shoot HEIC by default — convert to JPEG first, then scrub.
- **Metadata only.** ScrubSeeker removes data *around* the image, not content *in* it: faces, plates, screens and reflections in the pixels remain exactly as photographed.
- **Structure is validated, pixels are not decoded.** JPEG output is proven to walk cleanly to SOS + EOI and PNG CRCs are verified; because scan/IDAT data is copied byte-for-byte, a file that decoded before scrubbing decodes identically after (verified on a real JPEG, above). A file that was already corrupt will be refused, not repaired.
- **EXIF parsing covers the standard IFDs.** GPS, device, serial, timestamp, author and thumbnail signals are decoded; MakerNotes are reported but not decoded (they are proprietary per-vendor blobs — scrubbing removes them with the rest of EXIF). Malformed EXIF is reported as unparseable and still removed by scrubbing.
- **Kept color data is a judgement call.** ICC profiles, gamma and Adobe transform segments are kept so colors render unchanged; an ICC profile could in principle carry a descriptive name string, but it is color data, not identity data, and removing it shifts colors.
- **GPS precision is deliberately destroyed in reports.** Inspect shows coordinates rounded to 2 decimals (~1 km) so the report itself does not become a location leak; the scrubbed file contains no GPS at all.

## Project layout

```
scrubseeker/
├── scrubseeker/
│   ├── __main__.py   # python -m scrubseeker
│   ├── cli.py        # inspect / scrub / verify / rules, exit codes
│   ├── jpeg.py       # JPEG segment walk, inspect, byte-preserving rebuild
│   ├── png.py        # PNG chunk walk + CRC, inspect, rebuild
│   ├── exif.py       # TIFF/EXIF parser (GPS, serials, thumbnail, MakerNote)
│   ├── scrub.py      # format detection, file orchestration, verification
│   ├── rules.py      # SS-001 … SS-016
│   ├── report.py     # text + JSON reports
│   └── models.py     # Finding / FileReport dataclasses
├── tests/            # 115 unittest tests + synthetic image builders
└── examples/         # make_demo_photo.py + generated demo.jpg / demo.png
```

## License

MIT — see [LICENSE](LICENSE). Copyright (c) 2026 CyberBoy50.

Upstream concept: [Draklyfg/photo-scrub](https://github.com/Draklyfg/photo-scrub) (MIT). ScrubSeeker is an original reimplementation; it is not affiliated with the upstream project.
