#!/usr/bin/env python3
"""Check the source launcher boundary and preservation of local state."""

import fcntl
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest
import zipfile


ROOT = Path(__file__).resolve().parents[2]
VERSION = "7.25.2"


class RunLauncherTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory(prefix="run launcher with spaces ")
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name).resolve()
        (self.root / "scripts").mkdir()
        shutil.copy2(ROOT / "start.sh", self.root)
        shutil.copy2(ROOT / "scripts/start_camunda_run.py", self.root / "scripts")
        (self.root / "pom.xml").write_text(
            f'<project xmlns="http://maven.apache.org/POM/4.0.0"><version>{VERSION}</version></project>')
        self.env = dict(os.environ, RUN_EXIT="0", RUN_HOLD="", BUILD_EXIT="0")
        java = self.root / "jdk with spaces/bin/java"
        java.parent.mkdir(parents=True)
        java.write_text('#!/bin/bash\necho "    java.specification.version = ${FAKE_JAVA_VERSION:-17}" >&2\n')
        java.chmod(0o755)
        self.env.update(JAVA_HOME=str(java.parent.parent), FAKE_JAVA_VERSION="17")
        self.env.pop("JAVA", None)
        builder = self.root / "scripts/build-camunda-run.sh"
        builder.write_text('''#!/usr/bin/env python3
import json, os, pathlib, shutil, sys
root = pathlib.Path(__file__).resolve().parents[1]
boot = sys.argv[sys.argv.index("--boot") + 1]
with (root / "build-calls").open("a") as log:
    log.write(json.dumps(sys.argv[1:]) + "\\n")
if os.environ.get("BUILD_EXIT") != "0":
    sys.exit(int(os.environ["BUILD_EXIT"]))
suffix = "" if boot == "3" else "-4"
artifact = "camunda-bpm-run" if boot == "3" else "unibpm-engine-run-boot4"
target = root / f"distro/run{suffix}/distro/target/{artifact}-7.25.2.zip"
target.parent.mkdir(parents=True, exist_ok=True)
shutil.copyfile(root / f"fixture-{boot}.zip", target)
''')
        builder.chmod(0o755)
        self.fixture("3")
        self.fixture("4")

    def fixture(self, boot, content="original"):
        with zipfile.ZipFile(self.root / f"fixture-{boot}.zip", "w") as archive:
            archive.writestr("start.sh", '''#!/bin/bash
python3 -c 'import json, os, sys; open("started.json", "w").write(json.dumps({"cwd": os.getcwd(), "args": sys.argv[1:]}))' "$@"
if [[ -n "$RUN_HOLD" ]]; then exec sleep 60; fi
exit "$RUN_EXIT"
''')
            archive.writestr("internal/run.sh", "#!/bin/bash\n")
            archive.writestr("internal/library.jar", content)
            archive.writestr("configuration/default.yml", content)
            archive.writestr(f"configuration/userlib/driver-{content}.jar", content)

    def home(self, boot="4"):
        return self.root / f".camunda-run/boot-{boot}/{VERSION}"

    def launch(self, *args):
        # Invoke by absolute path from a different working directory.
        return subprocess.run(["/bin/bash", str(self.root / "start.sh"), *args],
                              cwd=self.root.parent, env=self.env, capture_output=True, text=True, timeout=15)

    def assert_success(self, *args):
        result = self.launch(*args)
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)
        return result

    def test_first_start_builds_default_boot4_and_repeat_reuses_archive(self):
        self.assert_success()
        received = json.loads((self.root / "build-calls").read_text())
        self.assertEqual(["--boot", "4", "-DskipTests"], received)
        started = json.loads((self.home() / "started.json").read_text())
        self.assertEqual(str(self.home()), started["cwd"])
        self.assertEqual(["--webapps", "--rest", "--example"], started["args"])
        self.assert_success()
        self.assertEqual(1, len((self.root / "build-calls").read_text().splitlines()))

    def test_boot3_uses_a_separate_database_and_configuration_directory(self):
        self.assert_success()
        (self.home() / "camunda-h2-default").mkdir()
        self.assert_success("--boot", "3")
        self.assertTrue((self.home("3") / "started.json").is_file())
        self.assertFalse((self.home("3") / "camunda-h2-default").exists())

    def test_rebuild_updates_binaries_preserving_configuration_and_database(self):
        self.assert_success()
        self.home().joinpath("configuration/default.yml").write_text("my settings")
        self.home().joinpath("configuration/userlib/custom.jar").write_bytes(b"custom")
        database = self.home() / "camunda-h2-default/process-engine.mv.db"
        database.parent.mkdir()
        database.write_bytes(b"persistent data")
        self.fixture("4", "updated")
        self.assert_success("--rebuild", "--", "-s", "/settings with spaces.xml")
        self.assertEqual("updated", self.home().joinpath("internal/library.jar").read_text())
        self.assertEqual("updated", self.home().joinpath("distribution-defaults/default.yml").read_text())
        self.assertEqual("my settings", self.home().joinpath("configuration/default.yml").read_text())
        self.assertEqual(b"custom", self.home().joinpath("configuration/userlib/custom.jar").read_bytes())
        self.assertFalse(self.home().joinpath("configuration/userlib/driver-original.jar").exists())
        self.assertEqual("updated", self.home().joinpath("configuration/userlib/driver-updated.jar").read_text())
        self.assertEqual(b"persistent data", database.read_bytes())
        args = json.loads((self.root / "build-calls").read_text().splitlines()[-1])
        self.assertEqual(["-s", "/settings with spaces.xml"], args[-2:])

    def test_build_failure_does_not_start_stale_distribution(self):
        self.assert_success()
        (self.home() / "started.json").unlink()
        self.env["BUILD_EXIT"] = "17"
        self.assertEqual(17, self.launch("--rebuild").returncode)
        self.assertFalse((self.home() / "started.json").exists())

    def test_incomplete_archive_does_not_replace_existing_runtime(self):
        self.assert_success()
        with zipfile.ZipFile(self.root / "fixture-4.zip", "w") as archive:
            archive.writestr("start.sh", "invalid")
        result = self.launch("--rebuild")
        self.assertEqual(1, result.returncode)
        self.assertIn("Incomplete Run archive", result.stderr)
        self.assertEqual("original", self.home().joinpath("internal/library.jar").read_text())

    def test_help_and_invalid_options_do_not_build(self):
        self.env["FAKE_JAVA_VERSION"] = "23"
        self.assert_success("--help")
        for args in (("--boot", "5"), ("--boot",), ("--detached",), ("--", "-s", "settings.xml")):
            with self.subTest(args=args):
                self.assertEqual(2, self.launch(*args).returncode)
        self.assertFalse((self.root / "build-calls").exists())

    def test_unsupported_java_fails_before_build_or_runtime_preparation(self):
        for version in ("11", "16", "28", "unknown"):
            with self.subTest(java=version):
                self.env["FAKE_JAVA_VERSION"] = version
                result = self.launch()
                self.assertEqual(1, result.returncode)
                self.assertIn("requires JDK 17 through 27", result.stderr)
                self.assertIn(f"selected Java {version}", result.stderr)
                self.assertFalse((self.root / "build-calls").exists())
                self.assertFalse(self.home().exists())

    def test_cached_distribution_cannot_bypass_java_check(self):
        for boot in ("3", "4"):
            with self.subTest(boot=boot):
                self.env["FAKE_JAVA_VERSION"] = "17"
                self.assert_success("--boot", boot)
                (self.home(boot) / "started.json").unlink()
                rejected = "23" if boot == "3" else "28"
                self.env["FAKE_JAVA_VERSION"] = rejected
                result = self.launch("--boot", boot)
                self.assertEqual(1, result.returncode)
                self.assertIn(f"selected Java {rejected}", result.stderr)
                self.assertFalse((self.home(boot) / "started.json").exists())

    def test_boot4_can_launch_a_cached_distribution_on_java_27(self):
        self.assert_success("--boot", "4")
        self.env["FAKE_JAVA_VERSION"] = "27"
        self.assert_success("--boot", "4")

    def test_java21_starts_prebuilt_distributions_without_rebuilding(self):
        for boot in ("3", "4"):
            with self.subTest(boot=boot):
                self.env["FAKE_JAVA_VERSION"] = "17"
                self.assert_success("--boot", boot)
                build_calls = (self.root / "build-calls").read_text()
                (self.home(boot) / "started.json").unlink()
                self.env["FAKE_JAVA_VERSION"] = "21"
                result = self.assert_success("--boot", boot)
                self.assertIn("Using JDK 21:", result.stdout)
                self.assertTrue((self.home(boot) / "started.json").is_file())
                self.assertEqual(build_calls, (self.root / "build-calls").read_text())

    def test_explicit_java_override_is_checked_instead_of_java_home(self):
        override = self.root / "java override"
        override.write_text('#!/bin/bash\necho "    java.specification.version = 28" >&2\n')
        override.chmod(0o755)
        self.env["JAVA"] = str(override)
        result = self.launch()
        self.assertEqual(1, result.returncode)
        self.assertIn("selected Java 28", result.stderr)
        self.assertFalse((self.root / "build-calls").exists())

    def test_exit_status_is_preserved(self):
        self.env["RUN_EXIT"] = "27"
        self.assertEqual(27, self.launch().returncode)

    def test_concurrent_builds_of_shared_reactor_are_rejected(self):
        (self.root / ".camunda-run").mkdir()
        with (self.root / ".camunda-run/.build.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            result = self.launch("--boot", "3")
            self.assertEqual(1, result.returncode)
            self.assertIn("Another Run launcher is building", result.stderr)
            self.assertFalse((self.root / "build-calls").exists())

    def test_running_instance_is_locked_and_signals_are_forwarded(self):
        for stop_signal in (signal.SIGINT, signal.SIGTERM):
            with self.subTest(signal=stop_signal):
                self.assert_running_instance_stops(stop_signal)
        self.env["RUN_HOLD"] = ""
        self.assert_success()

    def test_sigint_is_forwarded_when_inherited_as_ignored(self):
        self.assert_running_instance_stops(signal.SIGINT, ignore_sigint=True)
        self.env["RUN_HOLD"] = ""
        self.assert_success()

    def assert_running_instance_stops(self, stop_signal, ignore_sigint=False):
        (self.home() / "started.json").unlink(missing_ok=True)
        self.env["RUN_HOLD"] = "1"
        command = ["/bin/bash", str(self.root / "start.sh")]
        if ignore_sigint:
            # Simulate a CI/background parent without changing the test runner's signals.
            command = [sys.executable, "-c",
                       "import os, signal, sys; signal.signal(signal.SIGINT, signal.SIG_IGN); "
                       "os.execv(sys.argv[1], sys.argv[1:])", *command]
        with subprocess.Popen(command, env=self.env, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, text=True) as process:
            try:
                deadline = time.monotonic() + 10
                while not (self.home() / "started.json").exists():
                    if process.poll() is not None or time.monotonic() > deadline:
                        self.fail("Launcher did not start the child process")
                    time.sleep(0.05)
                result = self.launch("--rebuild")
                self.assertEqual(1, result.returncode)
                self.assertIn("already starting or running", result.stderr)
                process.send_signal(stop_signal)
                process.communicate(timeout=10)
                self.assertEqual(128 + stop_signal, process.returncode)
            finally:
                if process.poll() is None:
                    process.terminate()
                    process.communicate(timeout=10)


if __name__ == "__main__":
    unittest.main()
