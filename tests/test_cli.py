import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout

from scrubseeker.cli import main
from scrubseeker.rules import RULES
from tests.support import make_jpeg, make_png, make_tiff


class CliTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = self.tmp.name
        self.dirty_jpg = self.write("dirty.jpg", make_jpeg(tiff=make_tiff("<"), com=b"home"))
        self.clean_jpg = self.write("clean.jpg", make_jpeg())
        self.dirty_png = self.write("dirty.png", make_png(text=[(b"Author", b"Jane")],
                                                          exif_tiff=make_tiff(">")))
        self.broken = self.write("broken.jpg", b"\xff\xd8junk")

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, name: str, data: bytes) -> str:
        path = os.path.join(self.dir, name)
        with open(path, "wb") as fh:
            fh.write(data)
        return path

    def run_cli(self, argv: list[str]) -> tuple[int, str]:
        out = io.StringIO()
        with redirect_stdout(out):
            code = main(argv)
        return code, out.getvalue()


class TestInspectCli(CliTestCase):
    def test_dirty_exit_1(self):
        code, out = self.run_cli(["inspect", self.dirty_jpg])
        self.assertEqual(code, 1)
        self.assertIn("SS-001", out)

    def test_clean_exit_0(self):
        code, out = self.run_cli(["inspect", self.clean_jpg])
        self.assertEqual(code, 0)
        self.assertIn("CLEAN", out)

    def test_broken_exit_2(self):
        code, out = self.run_cli(["inspect", self.broken])
        self.assertEqual(code, 2)
        self.assertIn("ERROR", out)

    def test_error_beats_findings(self):
        code, _ = self.run_cli(["inspect", self.dirty_jpg, self.broken])
        self.assertEqual(code, 2)

    def test_multiple_files(self):
        code, out = self.run_cli(["inspect", self.clean_jpg, self.dirty_png])
        self.assertEqual(code, 1)
        self.assertIn("SS-011", out)
        self.assertIn("SS-012", out)

    def test_json_output(self):
        code, out = self.run_cli(["inspect", "--format", "json", self.dirty_jpg])
        self.assertEqual(code, 1)
        payload = json.loads(out)
        self.assertEqual(payload["command"], "inspect")
        self.assertFalse(payload["files"][0]["clean"])
        rules = [f["rule"] for f in payload["files"][0]["findings"]]
        self.assertIn("SS-001", rules)

    def test_gps_precision_not_in_output(self):
        _, out = self.run_cli(["inspect", self.dirty_jpg])
        self.assertIn("31.55, 74.34", out)
        self.assertNotIn("31.5497", out)

    def test_output_to_file(self):
        target = os.path.join(self.dir, "report.txt")
        code, out = self.run_cli(["inspect", "--output", target, self.clean_jpg])
        self.assertEqual(code, 0)
        self.assertEqual(out, "")
        with open(target) as fh:
            self.assertIn("CLEAN", fh.read())


class TestVerifyCli(CliTestCase):
    def test_dirty_exit_1(self):
        code, _ = self.run_cli(["verify", self.dirty_png])
        self.assertEqual(code, 1)

    def test_clean_exit_0(self):
        code, _ = self.run_cli(["verify", self.clean_jpg])
        self.assertEqual(code, 0)

    def test_broken_exit_2(self):
        code, _ = self.run_cli(["verify", self.broken])
        self.assertEqual(code, 2)


class TestScrubCli(CliTestCase):
    def test_scrub_exit_0_and_verifies(self):
        code, out = self.run_cli(["scrub", self.dirty_jpg])
        self.assertEqual(code, 0)
        self.assertIn("Verification: CLEAN", out)
        scrubbed = os.path.join(self.dir, "dirty.scrubbed.jpg")
        self.assertTrue(os.path.exists(scrubbed))

    def test_scrub_then_verify_clean(self):
        self.run_cli(["scrub", self.dirty_png])
        scrubbed = os.path.join(self.dir, "dirty.scrubbed.png")
        code, _ = self.run_cli(["verify", scrubbed])
        self.assertEqual(code, 0)

    def test_scrub_broken_exit_2_others_continue(self):
        code, out = self.run_cli(["scrub", self.broken, self.dirty_jpg])
        self.assertEqual(code, 2)
        self.assertTrue(os.path.exists(os.path.join(self.dir, "dirty.scrubbed.jpg")))

    def test_scrub_in_place(self):
        code, _ = self.run_cli(["scrub", "--in-place", self.dirty_jpg])
        self.assertEqual(code, 0)
        code, _ = self.run_cli(["verify", self.dirty_jpg])
        self.assertEqual(code, 0)

    def test_scrub_out_dir(self):
        out_dir = os.path.join(self.dir, "out")
        code, _ = self.run_cli(["scrub", "--out-dir", out_dir, self.dirty_jpg])
        self.assertEqual(code, 0)
        self.assertTrue(os.path.exists(os.path.join(out_dir, "dirty.scrubbed.jpg")))

    def test_in_place_and_out_dir_conflict(self):
        with redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as ctx:
                main(["scrub", "--in-place", "--out-dir", self.dir, self.dirty_jpg])
        self.assertEqual(ctx.exception.code, 2)

    def test_scrub_json(self):
        code, out = self.run_cli(["scrub", "--format", "json", self.dirty_jpg])
        self.assertEqual(code, 0)
        payload = json.loads(out)
        entry = payload["files"][0]
        self.assertTrue(entry["verified_clean"])
        self.assertIn("APP1", entry["dropped"])


class TestRulesCli(CliTestCase):
    def test_rules_lists_all(self):
        code, out = self.run_cli(["rules"])
        self.assertEqual(code, 0)
        for rule_id in RULES:
            self.assertIn(rule_id, out)
        self.assertIn(f"{len(RULES)} rules", out)

    def test_no_command_is_usage_error(self):
        with redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as ctx:
                main([])
        self.assertEqual(ctx.exception.code, 2)

    def test_version(self):
        out = io.StringIO()
        with redirect_stdout(out):
            with self.assertRaises(SystemExit) as ctx:
                main(["--version"])
        self.assertEqual(ctx.exception.code, 0)
        self.assertIn("ScrubSeeker", out.getvalue())


if __name__ == "__main__":
    unittest.main()
