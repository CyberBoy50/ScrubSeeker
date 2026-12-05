import unittest

from scrubseeker.exif import ExifError, mask_serial, parse_exif
from tests.support import make_tiff


class TestParseExif(unittest.TestCase):
    def test_little_endian_full(self):
        exif = parse_exif(make_tiff("<"))
        self.assertEqual(exif.make, "TestCam")
        self.assertEqual(exif.model, "TestCam X100")
        self.assertEqual(exif.software, "TestOS 1.0")
        self.assertEqual(exif.artist, "Jane Doe")

    def test_big_endian_full(self):
        exif = parse_exif(make_tiff(">"))
        self.assertEqual(exif.make, "TestCam")
        self.assertEqual(exif.model, "TestCam X100")
        self.assertTrue(exif.has_gps_coords)

    def test_gps_coordinates(self):
        exif = parse_exif(make_tiff("<"))
        # 31 + 32/60 + 58.92/3600 = 31.5497 ; 74 + 20/60 + 24/3600 = 74.34
        self.assertAlmostEqual(exif.latitude, 31.5497, places=3)
        self.assertAlmostEqual(exif.longitude, 74.34, places=3)

    def test_gps_rounded_two_decimals(self):
        exif = parse_exif(make_tiff("<"))
        self.assertEqual(exif.rounded_coords(), "31.55, 74.34")

    def test_gps_south_west_negative(self):
        exif = parse_exif(make_tiff("<", lat_ref="S", lon_ref="W"))
        self.assertLess(exif.latitude, 0)
        self.assertLess(exif.longitude, 0)

    def test_gps_ifd_without_coords(self):
        exif = parse_exif(make_tiff("<", gps_coords=False))
        self.assertTrue(exif.gps_ifd_present)
        self.assertFalse(exif.has_gps_coords)
        self.assertIn("GPSAltitude", exif.gps_fields)
        self.assertIn("GPSDateStamp", exif.gps_fields)

    def test_no_gps(self):
        exif = parse_exif(make_tiff("<", gps=False))
        self.assertFalse(exif.gps_ifd_present)
        self.assertFalse(exif.has_gps_coords)

    def test_serials(self):
        exif = parse_exif(make_tiff("<", lens_serial="LENS98765"))
        self.assertEqual(exif.serials["BodySerialNumber"], "SN12345678")
        self.assertEqual(exif.serials["LensSerialNumber"], "LENS98765")

    def test_no_serial(self):
        exif = parse_exif(make_tiff("<", serial=None))
        self.assertEqual(exif.serials, {})

    def test_datetimes(self):
        exif = parse_exif(make_tiff("<"))
        self.assertEqual(exif.datetimes["DateTime"], "2026:12:01 10:30:00")
        self.assertEqual(exif.datetimes["DateTimeOriginal"], "2026:12:01 10:30:00")
        self.assertEqual(exif.datetimes["DateTimeDigitized"], "2026:12:01 10:30:00")

    def test_makernote_present(self):
        self.assertTrue(parse_exif(make_tiff("<")).makernote)

    def test_makernote_absent(self):
        self.assertFalse(parse_exif(make_tiff("<", makernote=False)).makernote)

    def test_thumbnail_detected(self):
        self.assertTrue(parse_exif(make_tiff("<")).has_thumbnail)

    def test_thumbnail_absent(self):
        self.assertFalse(parse_exif(make_tiff("<", thumbnail=False)).has_thumbnail)

    def test_minimal_tiff(self):
        exif = parse_exif(make_tiff("<", gps=False, make=None, model=None, software=None,
                                    artist=None, serial=None, makernote=False,
                                    thumbnail=False, datetime=None))
        self.assertIsNone(exif.make)
        self.assertEqual(exif.datetimes, {})

    def test_bad_byte_order(self):
        with self.assertRaises(ExifError):
            parse_exif(b"ZZ" + b"\x00" * 10)

    def test_bad_magic(self):
        with self.assertRaises(ExifError):
            parse_exif(b"II\x2b\x00\x08\x00\x00\x00")

    def test_too_short(self):
        with self.assertRaises(ExifError):
            parse_exif(b"II\x2a")

    def test_truncated_ifd(self):
        tiff = make_tiff("<")
        with self.assertRaises(ExifError):
            parse_exif(tiff[:20])


class TestMaskSerial(unittest.TestCase):
    def test_masks_middle(self):
        self.assertEqual(mask_serial("SN12345678"), "SN***78")

    def test_short_serial_fully_masked(self):
        self.assertEqual(mask_serial("AB12"), "****")

    def test_empty(self):
        self.assertEqual(mask_serial(""), "")


if __name__ == "__main__":
    unittest.main()
