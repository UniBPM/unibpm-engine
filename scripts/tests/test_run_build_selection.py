#!/usr/bin/env python3
"""Exercise the public Run build command without starting a Maven build."""

from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[2]


class RunBuildSelectionTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory(prefix="run build selection ")
        self.addCleanup(directory.cleanup)
        self.home = Path(directory.name)
        (self.home / "scripts").mkdir()
        shutil.copy2(ROOT / "scripts/build-camunda-run.sh", self.home / "scripts")
        for path, body in {
            "scripts/verify-build-toolchain.sh": "#!/bin/bash\nexit 0\n",
            # Stop at the Maven boundary; preserve argument boundaries and failure status.
            "mvnw": "#!/bin/bash\nprintf '%s\\0' \"$@\" > maven-args\nexit 17\n",
        }.items():
            script = self.home / path
            script.write_text(body)
            script.chmod(0o755)

    def run_command(self, *args):
        return subprocess.run(["/bin/bash", str(self.home / "scripts/build-camunda-run.sh"), *args],
                              cwd=self.home, capture_output=True, text=True)

    def assert_selection(self, expected, *args):
        result = self.run_command(*args)
        self.assertEqual(17, result.returncode, result.stderr)
        received = (self.home / "maven-args").read_bytes().decode().split("\0")[:-1]
        self.assertEqual(expected, received[received.index("-pl") + 1])
        self.assertIn("verify", received)
        self.assertNotIn("--boot", received)
        return received

    def test_default_selects_boot4_without_extra_arguments(self):
        self.assert_selection(":camunda-bpm-run-4")

    def test_explicit_boot4(self):
        self.assert_selection(":camunda-bpm-run-4", "--boot", "4")

    def test_preserves_maven_arguments_with_spaces(self):
        received = self.assert_selection(":camunda-bpm-run-4", "-s", "/tmp/settings with spaces.xml",
                                         "--boot", "4", "-DskipTests")
        self.assertEqual(["-s", "/tmp/settings with spaces.xml", "-DskipTests"], received[-3:])

    def test_invalid_or_missing_boot_fails_before_maven(self):
        for args in (("--boot",), ("--boot", "3"), ("--boot", "5"), ("--boot", "-DskipTests")):
            with self.subTest(args=args):
                self.assertEqual(2, self.run_command(*args).returncode)
                self.assertFalse((self.home / "maven-args").exists())

    def test_help_does_not_build(self):
        result = self.run_command("--help")
        self.assertEqual(0, result.returncode)
        self.assertIn("--boot 4", result.stdout)
        self.assertFalse((self.home / "maven-args").exists())


if __name__ == "__main__":
    unittest.main()
