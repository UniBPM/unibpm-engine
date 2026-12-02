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
from datetime import date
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
if mode == "partial":
    print(os.environ.get("DEPENDENCY_SCAN_SECRET", ""), file=sys.stderr)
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
        *,
        internal: bool = False,
        tag: str = "",
        protected: bool = False,
    ) -> subprocess.CompletedProcess[str]:
        environment = os.environ.copy()
        for name in (SCAN.EXCEPTION_APPROVAL, "CI_COMMIT_SHA", "CI_COMMIT_REF_PROTECTED"):
            environment.pop(name, None)
        environment.update(
            {
                "FAKE_OSV_MODE": mode,
                "FAKE_OSV_EXIT": str(exit_code),
                "FAKE_OSV_RESULT": result if isinstance(result, str) else json.dumps(result),
                "DEPENDENCY_SCAN_SECRET": SECRET,
                "CI_COMMIT_TAG": tag,
                "CI_COMMIT_REF_PROTECTED": str(protected).lower(),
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
                *(["--internal-inventory"] if internal else []),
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

    def test_critical_and_high_findings_block_release_and_preserve_reports(self) -> None:
        result = self._run(self._result("9.8", "7.5"), 1)
        self.assertNotEqual(0, result.returncode)
        self.assertIn("Critical: 1", self._summary())
        self.assertIn("High: 1", self._summary())
        self.assertIn("Blocking findings: 2", self._summary())
        self.assertTrue((self.output / SCAN.RAW_RESULT_NAME).is_file())
        findings = json.loads((self.output / SCAN.TRIAGE_NAME).read_text())["findings"]
        self.assertEqual(["BLOCK_RELEASE", "BLOCK_RELEASE"], [entry["action"] for entry in findings])

    def test_medium_and_low_findings_succeed(self) -> None:
        result = self._run(self._result("6.5", "3.1"), 1)
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertIn("Medium: 1", self._summary())
        self.assertIn("Low: 1", self._summary())
        findings = json.loads((self.output / SCAN.TRIAGE_NAME).read_text())["findings"]
        self.assertEqual(["REGISTER_DEFECT", "INFORMATION"], [entry["action"] for entry in findings])
        self.assertEqual(["OSV-1"], findings[0]["advisories"])

    def test_internal_inventory_is_informational_and_unavailable_on_public_tags(self) -> None:
        result = self._run(self._result("9.8"), 1, internal=True)
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertIn("Policy: INTERNAL_INVENTORY", self._summary())
        self.assertIn("Critical: 1", self._summary())
        allowed = self._run(self._result(), 0, internal=True, tag="7.25.2")
        self.assertEqual(0, allowed.returncode, allowed.stderr)
        rejected = self._run(self._result(), 0, internal=True, tag="7.25.2", protected=True)
        self.assertNotEqual(0, rejected.returncode)
        self.assertIn("public release tag requires the release dependency policy", rejected.stderr)

    def test_unscored_findings_block_and_zero_is_a_valid_score(self) -> None:
        result = self._run(self._result("", None, True, "NaN", "0.0"), 1)
        self.assertNotEqual(0, result.returncode)
        self.assertIn("Unknown: 4", self._summary())
        self.assertIn("Low: 1", self._summary())

    def test_every_advisory_must_have_a_severity_group(self) -> None:
        payload = self._result("5.0", "9.0")
        payload["results"][0]["packages"][0]["groups"].pop()
        result = self._run(payload, 1)
        self.assertNotEqual(0, result.returncode)
        self.assertIn("severity groups do not cover", result.stderr)

    def test_scanner_score_cannot_hide_higher_vendor_or_unscored_package_severity(self) -> None:
        payload = self._result("2.0", "3.0")
        advisories = payload["results"][0]["packages"][0]["vulnerabilities"]
        advisories[0]["database_specific"] = {"severity": "CRITICAL"}
        advisories[1]["affected"] = [{"severity": [{"type": "CVSS_V4", "score": "additional vector"}]}]
        result = self._run(payload, 1)
        self.assertNotEqual(0, result.returncode)
        self.assertIn("Critical: 1", self._summary())
        self.assertIn("Unknown: 1", self._summary())

    def test_only_exact_approved_and_unexpired_high_exceptions_are_applied(self) -> None:
        registry = self.directory / "exceptions.json"
        backport = self.directory / "example.patch"
        backport.write_text("synthetic reviewed patch")
        row = {
            "scope": "webapp", "ecosystem": "npm", "package": "example", "version": "1.0.0",
            "advisory": "CVE-2099-1111", "kind": "backport", "expires": "2099-06-01",
            "reason": "The staged package contains the reviewed upstream fix",
            "approval": "synthetic decision", "patch": "example.patch",
            "patchSha256": SCAN.sha256_file(backport), "verification": "ExampleBackportTest",
        }
        registry.write_text(json.dumps([row]))
        today = date(2099, 5, 1)
        commit = "a" * 40
        protected = {"CI_COMMIT_SHA": commit, "CI_COMMIT_REF_PROTECTED": "true"}
        finding = SCAN.Finding("npm", "example", "1.0.0", ("CVE-2099-1111", "GHSA-1111-2222-3333"), "High")
        with mock.patch.dict(os.environ, protected, clear=True):
            self.assertEqual({}, SCAN.approved_exceptions(registry, today))
        with mock.patch.dict(os.environ, {**protected, SCAN.EXCEPTION_APPROVAL: f"{commit}:{'0' * 64}"}, clear=True):
            with self.assertRaisesRegex(SCAN.OperationalError, "digest does not match"):
                SCAN.approved_exceptions(registry, today)
        with mock.patch.dict(os.environ, {
            "CI_COMMIT_SHA": commit, SCAN.EXCEPTION_APPROVAL: f"{commit}:{SCAN.sha256_file(registry)}",
        }, clear=True), mock.patch.object(SCAN, "ROOT", self.directory), mock.patch.object(
            SCAN.subprocess, "check_output", return_value=commit,
        ):
            self.assertEqual({}, SCAN.approved_exceptions(registry, today))
            os.environ["CI_COMMIT_REF_PROTECTED"] = "true"
            approved = SCAN.approved_exceptions(registry, today)
            self.assertEqual({}, SCAN.approved_exceptions(registry, date(2099, 6, 2)))
            with mock.patch.dict(os.environ, {"CI_COMMIT_SHA": "b" * 40}):
                self.assertEqual({}, SCAN.approved_exceptions(registry, today))
            with mock.patch.object(SCAN.subprocess, "check_output", return_value="b" * 40):
                with self.assertRaisesRegex(SCAN.OperationalError, "checked-out candidate"):
                    SCAN.approved_exceptions(registry, today)
            backport.write_text("changed patch")
            with self.assertRaisesRegex(SCAN.OperationalError, "backport patch digest does not match"):
                SCAN.approved_exceptions(registry, today)
        self.assertEqual("APPROVED_EXCEPTION", SCAN.triage_findings([finding], "webapp", approved)[0]["action"])
        cases = (
            (finding, "maven"),
            (finding._replace(version="2.0.0"), "webapp"),
            (finding._replace(advisories=("CVE-2099-2222",)), "webapp"),
            (finding._replace(advisories=(*finding.advisories, "CVE-2099-2222")), "webapp"),
            (finding._replace(severity="Critical"), "webapp"),
        )
        for candidate, scope in cases:
            with self.subTest(candidate=candidate, scope=scope):
                self.assertEqual("BLOCK_RELEASE", SCAN.triage_findings([candidate], scope, approved)[0]["action"])
        registry.write_text(json.dumps([{**row, "approval": None, "expires": None}]))
        with mock.patch.dict(os.environ, {
            **protected, SCAN.EXCEPTION_APPROVAL: f"{commit}:{SCAN.sha256_file(registry)}",
        }, clear=True), mock.patch.object(SCAN.subprocess, "check_output", return_value=commit):
            self.assertEqual({}, SCAN.approved_exceptions(registry, today))
        del row["verification"]
        registry.write_text(json.dumps([row]))
        with mock.patch.dict(os.environ, clear=True), self.assertRaisesRegex(SCAN.OperationalError, "verifying test"):
            SCAN.approved_exceptions(registry, today)

    def test_policy_error_retains_findings_and_defect_list(self) -> None:
        with mock.patch.dict(os.environ, {
            "FAKE_OSV_EXIT": "1", "FAKE_OSV_RESULT": json.dumps(self._result("6.0", "8.0")),
        }), mock.patch.object(
            SCAN, "approved_exceptions", side_effect=SCAN.OperationalError("invalid exception policy"),
        ):
            with self.assertRaisesRegex(SCAN.OperationalError, "invalid exception policy"):
                SCAN.execute(self.scanner, self.sbom, self.output)
        triage = json.loads((self.output / SCAN.TRIAGE_NAME).read_text())
        self.assertEqual("invalid exception policy", triage["policyError"])
        self.assertEqual(["REGISTER_DEFECT", "BLOCK_RELEASE"], [entry["action"] for entry in triage["findings"]])

    def test_partial_scan_with_findings_fails_without_exposing_error_output(self) -> None:
        self.assertEqual(0, self._run(self._result(), 0).returncode)
        result = self._run(self._result("6.0"), 1, mode="partial")
        self.assertNotEqual(0, result.returncode)
        self.assertIn("reported an error", result.stderr)
        self.assertNotIn(SECRET, result.stdout + result.stderr)
        self.assertFalse((self.output / SCAN.SUMMARY_NAME).exists())
        self.assertFalse((self.output / SCAN.TRIAGE_NAME).exists())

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

    def test_public_sbom_must_identify_the_verified_archive(self) -> None:
        archive = self.directory / "public.zip"
        archive.write_bytes(b"synthetic release ZIP")
        digest = SCAN.sha256_file(archive)
        document = json.loads(self.sbom.read_text())
        document["metadata"] = {"component": {"hashes": [{"alg": "SHA-256", "content": digest}]}}
        self.sbom.write_text(json.dumps(document))
        self.assertEqual(2, SCAN.validate_sbom(self.sbom, archive_sha256=digest))
        archive.write_bytes(b"rebuilt synthetic release ZIP")
        with self.assertRaisesRegex(SCAN.OperationalError, "does not match the verified ZIP"):
            SCAN.validate_sbom(self.sbom, archive_sha256=SCAN.sha256_file(archive))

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
