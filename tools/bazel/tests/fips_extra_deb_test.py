"""Regression for the deferred first visit of a FIPS extra DEB on warm builds."""

import os
from pathlib import Path
import subprocess
import tempfile
import time
import unittest


ROOT = Path(__file__).resolve().parents[3]


class FipsExtraDebTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.cwd = Path(temp.name)
        (self.cwd / "debs").mkdir()
        self.main = self.cwd / "debs/symcrypt.deb"
        self.extra = self.cwd / "debs/openssl.deb"
        self.image = self.cwd / "installer"
        self.before = int(time.time()) - 40
        self.output(".platform", -2)
        self.output("debs/symcrypt.deb", 0)
        self.output("debs/openssl.deb", -1)  # main_deb_newer_than_companions
        self.output("installer", 10)
        source = (ROOT / "slave.mk").read_text()
        start = source.index("$(addprefix $(DEBS_PATH)/, $(SONIC_EXTRA_DEBS)) : ")
        rule = source[start:source.index("\nSONIC_TARGET_LIST +=", start)]
        (self.cwd / "Makefile").write_text(
            ".ONESHELL:\n.SHELLFLAGS := -ec\n.SECONDEXPANSION:\nDEBS_PATH := debs\n"
            "SONIC_EXTRA_DEBS := openssl.deb\nSYMCRYPT_OPENSSL := symcrypt.deb\n"
            "openssl.deb_MAIN_DEB := symcrypt.deb\nENABLE_SBOM := n\n"
            "sbom_emit_fragment = $(if $(filter y,$(ENABLE_SBOM)),echo sbom >> calls,:)\n" +
            rule + "\ninstaller: debs/openssl.deb\n\t@echo assembled >> calls; touch $@\n")

    def output(self, name, delta):
        path = self.cwd / name
        path.write_text(name)
        timestamp = self.before + delta
        os.utime(path, (timestamp, timestamp))

    def run_make(self, *args):
        return subprocess.run(["make", "--no-print-directory", "installer", *args],
                              cwd=self.cwd, capture_output=True, text=True)

    def test_first_warm_visit_does_not_assemble(self):
        saved = self.image.stat().st_mtime_ns
        for _ in range(2):
            result = self.run_make()
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(self.image.stat().st_mtime_ns, saved)
            self.assertEqual(self.extra.stat().st_mtime_ns, self.main.stat().st_mtime_ns)
        self.assertFalse((self.cwd / "calls").exists())

    def test_new_publication_reassembles_once(self):
        self.output("debs/symcrypt.deb", 20)
        self.output("debs/openssl.deb", 19)
        self.assertEqual(self.run_make().returncode, 0)
        self.assertEqual(self.run_make().returncode, 0)
        self.assertEqual((self.cwd / "calls").read_text(), "assembled\n")

    def test_sbom_and_other_producers_keep_original_behavior(self):
        self.assertEqual(self.run_make("ENABLE_SBOM=y").returncode, 0)
        self.assertEqual((self.cwd / "calls").read_text(), "sbom\nassembled\n")
        self.output("debs/openssl.deb", -1)
        self.output("installer", 10)
        self.assertEqual(self.run_make("SYMCRYPT_OPENSSL=other.deb").returncode, 0)
        self.assertEqual((self.cwd / "calls").read_text(), "sbom\nassembled\nassembled\n")

    def test_missing_extra_fails(self):
        self.extra.unlink()
        self.assertNotEqual(self.run_make().returncode, 0)
        self.assertFalse((self.cwd / "calls").exists())


if __name__ == "__main__":
    unittest.main()
