import os
import tempfile
import unittest

from scrubseeker.scrub import detect_format, inspect_file, scrub_file, verify_file
from tests.support import make_jpeg, make_png, make_tiff


class ScrubFileTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, name: str, data: bytes) -> str:
        path = os.path.join(self.dir, name)
        with open(path, "wb") as fh:
            fh.write(data)
        return path

    def read(self, path: str) -> bytes:
        with open(path, "rb") as fh:
            return fh.read()


class TestDetectFormat(unittest.TestCase):
    def test_jpeg(self):
        self.assertEqual(detect_format(make_jpeg()), "jpeg")

    def test_png(self):
        self.assertEqual(detect_format(make_png()), "png")

    def test_unknown(self):
        self.assertIsNone(detect_format(b"GIF89a...."))


class TestInspectFile(ScrubFileTestCase):
    def test_dirty_jpeg(self):
        path = self.write("a.jpg", make_jpeg(tiff=make_tiff("<")))
        report = inspect_file(path)
        self.assertIsNone(report.error)
        self.assertFalse(report.clean)
        self.assertEqual(report.format, "jpeg")

    def test_clean_png(self):
        path = self.write("a.png", make_png())
        self.assertTrue(inspect_file(path).clean)

    def test_missing_file(self):
        report = inspect_file(os.path.join(self.dir, "nope.jpg"))
        self.assertIsNotNone(report.error)

    def test_unsupported_format(self):
        path = self.write("a.gif", b"GIF89a" + b"\x00" * 20)
        report = inspect_file(path)
        self.assertIn("unsupported format", report.error)


class TestScrubFile(ScrubFileTestCase):
    def test_default_output_name(self):
        path = self.write("photo.jpg", make_jpeg(tiff=make_tiff("<")))
        report = scrub_file(path)
        self.assertEqual(report.output_path, os.path.join(self.dir, "photo.scrubbed.jpg"))
        self.assertTrue(os.path.exists(report.output_path))

    def test_original_untouched_by_default(self):
        original = make_jpeg(tiff=make_tiff("<"))
        path = self.write("photo.jpg", original)
        scrub_file(path)
        self.assertEqual(self.read(path), original)

    def test_verification_clean(self):
        path = self.write("photo.jpg", make_jpeg(tiff=make_tiff("<"), com=b"x"))
        report = scrub_file(path)
        self.assertTrue(report.verified_clean)
        self.assertTrue(verify_file(report.output_path).clean)

    def test_bytes_shrink(self):
        path = self.write("photo.png", make_png(text=[(b"Author", b"Jane")],
                                                exif_tiff=make_tiff("<")))
        report = scrub_file(path)
        self.assertLess(report.bytes_after, report.bytes_before)

    def test_in_place(self):
        path = self.write("photo.jpg", make_jpeg(tiff=make_tiff("<")))
        report = scrub_file(path, in_place=True)
        self.assertEqual(report.output_path, path)
        self.assertTrue(verify_file(path).clean)

    def test_out_dir(self):
        out_dir = os.path.join(self.dir, "clean")
        path = self.write("photo.png", make_png(text=[(b"A", b"b")]))
        report = scrub_file(path, out_dir=out_dir)
        self.assertEqual(report.output_path, os.path.join(out_dir, "photo.scrubbed.png"))
        self.assertTrue(os.path.exists(report.output_path))

    def test_refuses_unparseable(self):
        path = self.write("broken.jpg", b"\xff\xd8garbage")
        report = scrub_file(path)
        self.assertIsNotNone(report.error)
        self.assertIn("refusing to scrub", report.error)
        self.assertIsNone(report.output_path)

    def test_refuses_unsupported(self):
        path = self.write("x.gif", b"GIF89a" + b"\x00" * 10)
        report = scrub_file(path)
        self.assertIn("unsupported format", report.error)

    def test_dropped_listed(self):
        path = self.write("photo.jpg", make_jpeg(tiff=make_tiff("<"), com=b"c"))
        report = scrub_file(path)
        self.assertIn("APP1", report.dropped)
        self.assertIn("COM", report.dropped)

    def test_findings_describe_original(self):
        path = self.write("photo.jpg", make_jpeg(tiff=make_tiff("<")))
        report = scrub_file(path)
        self.assertTrue(any(f.rule_id == "SS-001" for f in report.findings))


class TestVerifyFile(ScrubFileTestCase):
    def test_dirty(self):
        path = self.write("a.png", make_png(text=[(b"GPS", b"31.5")]))
        self.assertFalse(verify_file(path).clean)

    def test_clean(self):
        path = self.write("a.jpg", make_jpeg())
        self.assertTrue(verify_file(path).clean)


if __name__ == "__main__":
    unittest.main()
