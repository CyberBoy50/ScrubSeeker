import unittest
import zlib

from scrubseeker.png import PngError, inspect_png, parse_png, scrub_png
from tests.support import make_png, make_tiff


def rule_ids(findings):
    return [f.rule_id for f in findings]


class TestParsePng(unittest.TestCase):
    def test_chunk_names(self):
        names = [c.name for c in parse_png(make_png())]
        self.assertEqual(names, ["IHDR", "gAMA", "IDAT", "IEND"])

    def test_bad_signature(self):
        with self.assertRaises(PngError):
            parse_png(b"\xff\xd8" + b"\x00" * 30)

    def test_crc_mismatch_detected(self):
        with self.assertRaises(PngError) as ctx:
            parse_png(make_png(corrupt_crc=True))
        self.assertIn("CRC mismatch", str(ctx.exception))

    def test_truncated(self):
        with self.assertRaises(PngError):
            parse_png(make_png()[:20])

    def test_missing_iend(self):
        data = make_png()[:-12]
        with self.assertRaises(PngError):
            parse_png(data)


class TestInspectPng(unittest.TestCase):
    def test_clean_png_no_findings(self):
        self.assertEqual(inspect_png(make_png()), [])

    def test_text_chunk_keyword(self):
        findings = inspect_png(make_png(text=[(b"Author", b"Jane Doe")]))
        ss011 = [f for f in findings if f.rule_id == "SS-011"][0]
        self.assertIn("Author", ss011.evidence)

    def test_multiple_text_chunks(self):
        findings = inspect_png(make_png(text=[(b"Author", b"Jane"), (b"Location", b"Lahore")]))
        self.assertEqual(rule_ids(findings).count("SS-011"), 2)

    def test_ztxt(self):
        ids = rule_ids(inspect_png(make_png(ztxt=True)))
        self.assertIn("SS-011", ids)

    def test_itxt(self):
        ids = rule_ids(inspect_png(make_png(itxt=True)))
        self.assertIn("SS-011", ids)

    def test_exif_chunk_with_gps(self):
        findings = inspect_png(make_png(exif_tiff=make_tiff(">")))
        ids = rule_ids(findings)
        self.assertIn("SS-012", ids)
        self.assertIn("SS-001", ids)
        gps = [f for f in findings if f.rule_id == "SS-001"][0]
        self.assertIn("31.55, 74.34", gps.evidence)

    def test_time_chunk(self):
        findings = inspect_png(make_png(time_chunk=True))
        ss013 = [f for f in findings if f.rule_id == "SS-013"][0]
        self.assertIn("2026-12-01 10:30:00", ss013.evidence)

    def test_unknown_ancillary(self):
        ids = rule_ids(inspect_png(make_png(unknown_ancillary=True)))
        self.assertIn("SS-016", ids)


class TestScrubPng(unittest.TestCase):
    def test_scrub_removes_metadata(self):
        dirty = make_png(text=[(b"Author", b"Jane")], ztxt=True, itxt=True,
                         exif_tiff=make_tiff("<"), time_chunk=True,
                         unknown_ancillary=True)
        scrubbed, dropped = scrub_png(dirty)
        self.assertEqual(inspect_png(scrubbed), [])
        for name in ("tEXt", "zTXt", "iTXt", "eXIf", "tIME", "vpAg"):
            self.assertIn(name, dropped)

    def test_idat_byte_identical(self):
        dirty = make_png(text=[(b"Author", b"Jane")])
        scrubbed, _ = scrub_png(dirty)
        idat_dirty = [c for c in parse_png(dirty) if c.type == b"IDAT"][0]
        idat_clean = [c for c in parse_png(scrubbed) if c.type == b"IDAT"][0]
        self.assertEqual(dirty[idat_dirty.start:idat_dirty.end],
                         scrubbed[idat_clean.start:idat_clean.end])
        self.assertEqual(zlib.decompress(idat_clean.data), b"\x00\xff\x00\x00")

    def test_gama_kept(self):
        scrubbed, dropped = scrub_png(make_png(text=[(b"A", b"b")]))
        self.assertIn("gAMA", [c.name for c in parse_png(scrubbed)])
        self.assertNotIn("gAMA", dropped)

    def test_unknown_critical_refused(self):
        with self.assertRaises(PngError) as ctx:
            scrub_png(make_png(unknown_critical=True))
        self.assertIn("unknown critical chunk", str(ctx.exception))

    def test_bad_crc_refused(self):
        with self.assertRaises(PngError):
            scrub_png(make_png(corrupt_crc=True))

    def test_scrub_clean_unchanged(self):
        clean = make_png()
        scrubbed, dropped = scrub_png(clean)
        self.assertEqual(scrubbed, clean)
        self.assertEqual(dropped, [])

    def test_output_crcs_valid(self):
        scrubbed, _ = scrub_png(make_png(text=[(b"A", b"b")], exif_tiff=make_tiff("<")))
        parse_png(scrubbed)  # raises if any CRC is wrong


if __name__ == "__main__":
    unittest.main()
