#!/usr/bin/env python3
"""Deterministic tests for the task-8037 OSV dependency scan."""

from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock


sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[2]
RUNNER = ROOT / "scripts/ci/run_dependency_scan.py"
SPEC = importlib.util.spec_from_file_location("run_dependency_scan", RUNNER)
assert SPEC and SPEC.loader
SCAN = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(SCAN)
SECRET = "dependency-scan-secret-sentinel"


class DependencyScanTest(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.directory = Path(self.temporary.name)
        self.sbom = self.directory / "input.cdx.json"
        self.output = self.directory / "reports"
        self.scanner = self.directory / "fake-osv-scanner"
        self._write_sbom(2)
        self.scanner.write_text(
            """#!/usr/bin/env python3
import os
import sys
from pathlib import Path

if "--version" in sys.argv:
    print("osv-scanner version: 2.4.0")
    print("osv-scalibr version: test")
    raise SystemExit(0)
mode = os.environ.get("FAKE_OSV_MODE", "result")
if mode == "npm" and not {"--offline", "--download-offline-databases"}.issubset(sys.argv):
    raise SystemExit(2)
if mode == "error":
    print(os.environ.get("DEPENDENCY_SCAN_SECRET", ""))
    print(os.environ.get("DEPENDENCY_SCAN_SECRET", ""), file=sys.stderr)
    raise SystemExit(int(os.environ.get("FAKE_OSV_EXIT", "127")))
output = next(arg.split("=", 1)[1] for arg in sys.argv if arg.startswith("--output-file="))
Path(output).write_text(os.environ.get("FAKE_OSV_RESULT", "{}"), encoding="utf-8")
raise SystemExit(int(os.environ.get("FAKE_OSV_EXIT", "0")))
""",
            encoding="utf-8",
        )
        self.scanner.chmod(0o755)

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def _write_sbom(self, count: int, ecosystem: str = "maven") -> None:
        namespace = "example/" if ecosystem == "maven" else ""
        components = [
            {
                "type": "library",
                "group": "example",
                "name": f"component-{index}",
                "version": "1.0.0",
                "purl": f"pkg:{ecosystem}/{namespace}component-{index}@1.0.0",
            }
            for index in range(count)
        ]
        self.sbom.write_text(
            json.dumps(
                {"bomFormat": "CycloneDX", "specVersion": "1.6", "components": components}
            ),
            encoding="utf-8",
        )

    @staticmethod
    def _result(*severities: object) -> dict[str, object]:
        if not severities:
            return {"results": []}
        groups = [
            {"ids": [f"OSV-{index}"], "max_severity": severity}
            for index, severity in enumerate(severities, 1)
        ]
        vulnerabilities = [{"id": group["ids"][0]} for group in groups]
        return {
            "results": [
                {
                    "source": {"type": "sbom", "path": "input.cdx.json"},
                    "packages": [
                        {
                            "package": {
                                "ecosystem": "Maven",
                                "name": "example:component",
                                "version": "1.0.0",
                            },
                            "groups": groups,
                            "vulnerabilities": vulnerabilities,
                        }
                    ],
                }
            ]
        }

    def _run(
        self,
        result: dict[str, object] | str,
        exit_code: int,
        mode: str = "result",
    ) -> subprocess.CompletedProcess[str]:
        environment = os.environ.copy()
        environment.update(
            {
                "FAKE_OSV_MODE": mode,
                "FAKE_OSV_EXIT": str(exit_code),
                "FAKE_OSV_RESULT": result if isinstance(result, str) else json.dumps(result),
                "DEPENDENCY_SCAN_SECRET": SECRET,
            }
        )
        return subprocess.run(
            [
                sys.executable,
                str(RUNNER),
                "--scanner",
                str(self.scanner),
                "--sbom",
                str(self.sbom),
                "--output-directory",
                str(self.output),
                *(["--offline-ecosystem", "npm"] if mode == "npm" else []),
            ],
            cwd=ROOT,
            env=environment,
            check=False,
            capture_output=True,
            text=True,
        )

    def _summary(self) -> str:
        return (self.output / SCAN.SUMMARY_NAME).read_text(encoding="utf-8")

    def test_clean_scan_succeeds(self) -> None:
        result = self._run(self._result(), 0)
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertIn("Components scanned: 2", self._summary())
        self.assertIn("Critical: 0", self._summary())

    def test_npm_scan_requires_npm_sbom_and_scans_offline(self) -> None:
        rejected = self._run(self._result(), 0, mode="npm")
        self.assertNotEqual(0, rejected.returncode)
        self.assertIn("zero relevant npm components", rejected.stderr)
        self._write_sbom(2, "npm")
        result = self._run(self._result(), 0, mode="npm")
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertIn("Components scanned: 2", self._summary())

    def test_critical_and_high_findings_are_reported_but_succeed(self) -> None:
        result = self._run(self._result("9.8", "7.5"), 1)
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertIn("Critical: 1", self._summary())
        self.assertIn("High: 1", self._summary())
        self.assertIn("Policy: REPORT_ONLY_FOR_FINDINGS", self._summary())

    def test_medium_and_low_findings_succeed(self) -> None:
        result = self._run(self._result("6.5", "3.1"), 1)
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertIn("Medium: 1", self._summary())
        self.assertIn("Low: 1", self._summary())

    def test_malformed_scanner_result_fails(self) -> None:
        result = self._run("{not-json", 0)
        self.assertNotEqual(0, result.returncode)
        self.assertIn("cannot be parsed", result.stderr)

    def test_missing_sbom_fails(self) -> None:
        self.sbom.unlink()
        result = self._run(self._result(), 0)
        self.assertNotEqual(0, result.returncode)
        self.assertIn("SBOM is absent", result.stderr)

    def test_empty_component_universe_fails(self) -> None:
        self._write_sbom(0)
        result = self._run(self._result(), 0)
        self.assertNotEqual(0, result.returncode)
        self.assertIn("zero relevant Maven components", result.stderr)

    def test_malformed_sbom_fails(self) -> None:
        self.sbom.write_text("{not-json", encoding="utf-8")
        result = self._run(self._result(), 0)
        self.assertNotEqual(0, result.returncode)
        self.assertIn("SBOM is malformed", result.stderr)

    def test_scanner_execution_error_fails(self) -> None:
        result = self._run({}, 2, mode="error")
        self.assertNotEqual(0, result.returncode)
        self.assertIn("exit code 2", result.stderr)

    def test_advisory_network_failure_fails_without_printing_secrets(self) -> None:
        result = self._run({}, 127, mode="error")
        self.assertNotEqual(0, result.returncode)
        self.assertIn("exit code 127", result.stderr)
        self.assertNotIn(SECRET, result.stdout + result.stderr)

    def test_checksum_mismatch_fails(self) -> None:
        binary = self.directory / "osv-scanner_linux_amd64"
        binary.write_bytes(b"tampered binary")
        with self.assertRaisesRegex(SCAN.OperationalError, "SHA-256"):
            SCAN.verify_downloaded_asset(binary, binary.name)

    def test_binary_download_failure_fails(self) -> None:
        with mock.patch.object(
            SCAN.urllib.request,
            "urlopen",
            side_effect=urllib.error.URLError("simulated network failure"),
        ):
            with self.assertRaisesRegex(SCAN.OperationalError, "download failed"):
                SCAN.download_scanner(self.directory / "scanner")

    def test_exit_code_and_findings_must_be_consistent(self) -> None:
        result = self._run(self._result("9.8"), 0)
        self.assertNotEqual(0, result.returncode)
        self.assertIn("inconsistent", result.stderr)


if __name__ == "__main__":
    unittest.main()
