#!/usr/bin/env python3
"""The packaged launchers must reject unsupported Java before starting the JVM app."""

import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[2]


class PackagedRunJavaTest(unittest.TestCase):
    def test_runtime_java_check_for_both_distributions(self):
        with tempfile.TemporaryDirectory(prefix="run java with spaces ") as directory:
            home = Path(directory)
            internal = home / "internal"
            internal.mkdir()
            java = home / "jdk with spaces/bin/java"
            java.parent.mkdir(parents=True)
            java.write_text('''#!/bin/bash
if [[ "$*" == *-version* ]]; then
  echo "    java.specification.version = $FAKE_JAVA_VERSION" >&2
  exit "$FAKE_JAVA_EXIT"
fi
printf '%s\\n' "$@" > "$LAUNCH_ARGUMENTS"
''')
            java.chmod(0o755)
            arguments = home / "launch-arguments"
            for module in ("run", "run-4"):
                script = internal / "run.sh"
                shutil.copy2(ROOT / f"distro/{module}/assembly/resources/run.sh", script)
                for version, exit_code in (("17", "0"), ("21", "0"), ("11", "0"), ("18", "0"),
                                           ("19", "0"), ("20", "0"), ("22", "0"), ("23", "0"),
                                           ("25", "0"), ("unknown", "0"), ("17", "1"), ("21", "1")):
                    with self.subTest(module=module, java=version, java_exit=exit_code):
                        arguments.unlink(missing_ok=True)
                        env = dict(os.environ, JAVA=str(java), FAKE_JAVA_VERSION=version,
                                   FAKE_JAVA_EXIT=exit_code, LAUNCH_ARGUMENTS=str(arguments))
                        result = subprocess.run(["/bin/bash", str(script), "start", "--webapps", "--rest", "--example"],
                                                cwd=home, env=env, capture_output=True, text=True)
                        if version in ("17", "21") and exit_code == "0":
                            self.assertEqual(0, result.returncode, result.stdout + result.stderr)
                            self.assertIn(f"Using JDK {version}:", result.stdout)
                            self.assertIn("-jar", arguments.read_text())
                        else:
                            self.assertEqual(1, result.returncode, result.stdout + result.stderr)
                            self.assertIn("JDK 17 or JDK 21", result.stderr)
                            self.assertFalse(arguments.exists(), "Application JVM must not be started")


if __name__ == "__main__":
    unittest.main()
