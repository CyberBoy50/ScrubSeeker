import unittest

from scrubseeker.jpeg import JpegError, inspect_jpeg, parse_jpeg, scrub_jpeg
from tests.support import SCAN_DATA, SOS_HDR, make_jpeg, make_tiff


def rule_ids(findings):
    return [f.rule_id for f in findings]


class TestParseJpeg(unittest.TestCase):
    def test_segment_names(self):
        names = [s.name for s in parse_jpeg(make_jpeg())]
        self.assertEqual(names, ["SOI", "APP0", "DQT", "SOF0", "DHT", "SOS", "EOI"])

    def test_missing_soi(self):
        with self.assertRaises(JpegError):
            parse_jpeg(b"\x89PNG\r\n\x1a\n" + b"\x00" * 20)

    def test_truncated_segment(self):
        data = make_jpeg()[:10]
        with self.assertRaises(JpegError):
            parse_jpeg(data)

    def test_no_eoi(self):
        data = make_jpeg()[:-2]
        with self.assertRaises(JpegError):
            parse_jpeg(data)

    def test_no_sos(self):
        data = b"\xff\xd8\xff\xd9"
        with self.assertRaises(JpegError):
            parse_jpeg(data)

    def test_scan_with_stuffing_and_restart(self):
        # SCAN_DATA contains FF00 (stuffed) and FFD0 (restart) — must parse.
        segments = parse_jpeg(make_jpeg())
        sos = [s for s in segments if s.name == "SOS"][0]
        self.assertIn(SCAN_DATA, make_jpeg()[sos.start:sos.end])

    def test_multi_scan_progressive(self):
        names = [s.name for s in parse_jpeg(make_jpeg(multi_scan=True))]
        self.assertEqual(names.count("SOS"), 2)
        self.assertEqual(names[-1], "EOI")

    def test_bad_segment_length(self):
        data = b"\xff\xd8\xff\xe0\x00\x01\xff\xd9"
        with self.assertRaises(JpegError):
            parse_jpeg(data)


class TestInspectJpeg(unittest.TestCase):
    def test_clean_jpeg_no_findings(self):
        self.assertEqual(inspect_jpeg(make_jpeg()), [])

    def test_exif_gps_critical(self):
        findings = inspect_jpeg(make_jpeg(tiff=make_tiff("<")))
        gps = [f for f in findings if f.rule_id == "SS-001"]
        self.assertEqual(len(gps), 1)
        self.assertEqual(gps[0].severity, "critical")
        self.assertIn("31.55, 74.34", gps[0].evidence)

    def test_gps_full_precision_never_reported(self):
        findings = inspect_jpeg(make_jpeg(tiff=make_tiff("<")))
        for f in findings:
            self.assertNotIn("31.5497", f.evidence)
            self.assertNotIn("58.92", f.evidence)

    def test_make_model(self):
        findings = inspect_jpeg(make_jpeg(tiff=make_tiff("<")))
        ss002 = [f for f in findings if f.rule_id == "SS-002"][0]
        self.assertIn("TestCam X100", ss002.evidence)

    def test_serial_masked(self):
        findings = inspect_jpeg(make_jpeg(tiff=make_tiff("<")))
        ss003 = [f for f in findings if f.rule_id == "SS-003"][0]
        self.assertIn("SN***78", ss003.evidence)
        self.assertNotIn("SN12345678", ss003.evidence)

    def test_software_and_timestamps_and_artist(self):
        ids = rule_ids(inspect_jpeg(make_jpeg(tiff=make_tiff("<"))))
        self.assertIn("SS-004", ids)
        self.assertEqual(ids.count("SS-005"), 3)
        self.assertIn("SS-006", ids)

    def test_thumbnail_and_makernote(self):
        ids = rule_ids(inspect_jpeg(make_jpeg(tiff=make_tiff("<"))))
        self.assertIn("SS-007", ids)
        self.assertIn("SS-014", ids)

    def test_gps_without_coords_high(self):
        findings = inspect_jpeg(make_jpeg(tiff=make_tiff("<", gps_coords=False)))
        gps = [f for f in findings if f.rule_id == "SS-001"][0]
        self.assertEqual(gps.severity, "high")

    def test_xmp(self):
        ids = rule_ids(inspect_jpeg(make_jpeg(xmp=True)))
        self.assertIn("SS-008", ids)

    def test_photoshop_irb(self):
        ids = rule_ids(inspect_jpeg(make_jpeg(app13=True)))
        self.assertIn("SS-009", ids)

    def test_comment(self):
        findings = inspect_jpeg(make_jpeg(com=b"shot at home"))
        com = [f for f in findings if f.rule_id == "SS-010"][0]
        self.assertIn("shot at home", com.evidence)

    def test_jfxx_thumbnail(self):
        ids = rule_ids(inspect_jpeg(make_jpeg(jfxx=True)))
        self.assertIn("SS-015", ids)

    def test_app12(self):
        ids = rule_ids(inspect_jpeg(make_jpeg(app12=True)))
        self.assertIn("SS-016", ids)

    def test_icc_and_adobe_kept_no_finding(self):
        findings = inspect_jpeg(make_jpeg(app2_icc=True, app14_adobe=True))
        self.assertEqual(findings, [])

    def test_unparseable_exif_reported(self):
        findings = inspect_jpeg(make_jpeg(tiff=b"ZZ" + b"\x00" * 20))
        ss016 = [f for f in findings if f.rule_id == "SS-016"]
        self.assertTrue(any("unparseable" in f.evidence for f in ss016))


class TestScrubJpeg(unittest.TestCase):
    def test_scrub_removes_all_metadata(self):
        dirty = make_jpeg(tiff=make_tiff("<"), xmp=True, com=b"hi", jfxx=True,
                          app13=True, app12=True)
        scrubbed, dropped = scrub_jpeg(dirty)
        self.assertEqual(inspect_jpeg(scrubbed), [])
        for name in ("APP1", "APP13", "APP12", "COM"):
            self.assertIn(name, dropped)

    def test_scan_data_byte_identical(self):
        dirty = make_jpeg(tiff=make_tiff(">"), com=b"secret")
        scrubbed, _ = scrub_jpeg(dirty)
        self.assertIn(SOS_HDR + SCAN_DATA, scrubbed)

    def test_jfif_kept(self):
        scrubbed, _ = scrub_jpeg(make_jpeg(tiff=make_tiff("<")))
        names = [s.name for s in parse_jpeg(scrubbed)]
        self.assertIn("APP0", names)

    def test_jfxx_dropped_jfif_kept(self):
        scrubbed, dropped = scrub_jpeg(make_jpeg(jfxx=True))
        app0s = [s for s in parse_jpeg(scrubbed) if s.name == "APP0"]
        self.assertEqual(len(app0s), 1)
        self.assertTrue(app0s[0].data.startswith(b"JFIF\x00"))
        self.assertIn("APP0", dropped)

    def test_icc_kept(self):
        scrubbed, dropped = scrub_jpeg(make_jpeg(app2_icc=True))
        self.assertIn("APP2", [s.name for s in parse_jpeg(scrubbed)])
        self.assertNotIn("APP2", dropped)

    def test_adobe_app14_kept(self):
        scrubbed, _ = scrub_jpeg(make_jpeg(app14_adobe=True))
        self.assertIn("APP14", [s.name for s in parse_jpeg(scrubbed)])

    def test_output_structure_valid(self):
        scrubbed, _ = scrub_jpeg(make_jpeg(tiff=make_tiff("<"), multi_scan=True))
        names = [s.name for s in parse_jpeg(scrubbed)]
        self.assertEqual(names[-1], "EOI")
        self.assertEqual(names.count("SOS"), 2)

    def test_scrub_clean_file_unchanged(self):
        clean = make_jpeg()
        scrubbed, dropped = scrub_jpeg(clean)
        self.assertEqual(scrubbed, clean)
        self.assertEqual(dropped, [])

    def test_scrub_refuses_garbage(self):
        with self.assertRaises(JpegError):
            scrub_jpeg(b"not a jpeg at all")

    def test_scrub_smaller(self):
        dirty = make_jpeg(tiff=make_tiff("<"), xmp=True)
        scrubbed, _ = scrub_jpeg(dirty)
        self.assertLess(len(scrubbed), len(dirty))


if __name__ == "__main__":
    unittest.main()
