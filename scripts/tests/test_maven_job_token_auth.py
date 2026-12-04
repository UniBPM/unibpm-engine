#!/usr/bin/env python3
"""Regression tests for ephemeral GitLab Maven job-token authentication."""

from __future__ import annotations

import hashlib
import json
import os
import stat
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path


sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[2]
GENERATOR = ROOT / "scripts/ci/generate-maven-job-token-settings.sh"
PUBLISHER = ROOT / "scripts/publish-allowlisted-artifacts.sh"
RECEIPT = ROOT / "scripts/ci/write_maven_publication_receipt.py"
SENTINEL = "job-token-secret-sentinel"


class MavenJobTokenAuthTest(unittest.TestCase):
    def test_generator_writes_secure_indirect_job_token_settings(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            settings = Path(temporary) / "settings.xml"
            environment = os.environ.copy()
            environment["CI_JOB_TOKEN"] = SENTINEL
            result = subprocess.run(
                ["/bin/bash", str(GENERATOR), str(settings), "unibpm-gitlab-maven"],
                cwd=ROOT,
                env=environment,
                check=True,
                capture_output=True,
                text=True,
            )

            contents = settings.read_text(encoding="utf-8")
            root = ET.fromstring(contents)
            namespace = {"m": "http://maven.apache.org/SETTINGS/1.0.0"}
            self.assertEqual(
                "unibpm-gitlab-maven", root.findtext(".//m:server/m:id", namespaces=namespace)
            )
            self.assertEqual(
                "Job-Token", root.findtext(".//m:property/m:name", namespaces=namespace)
            )
            self.assertEqual(
                "${env.CI_JOB_TOKEN}",
                root.findtext(".//m:property/m:value", namespaces=namespace),
            )
            self.assertNotIn(SENTINEL, contents)
            self.assertNotIn(SENTINEL, result.stdout + result.stderr)
            self.assertEqual(0o600, stat.S_IMODE(settings.stat().st_mode))

    def test_generator_fails_without_job_token(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            environment = os.environ.copy()
            environment.pop("CI_JOB_TOKEN", None)
            result = subprocess.run(
                [
                    "/bin/bash",
                    str(GENERATOR),
                    str(Path(temporary) / "settings.xml"),
                    "unibpm-gitlab-maven",
                ],
                cwd=ROOT,
                env=environment,
                check=False,
                capture_output=True,
                text=True,
            )
        self.assertNotEqual(0, result.returncode)
        self.assertIn("CI_JOB_TOKEN", result.stderr)

    def test_unprotected_ref_aborts_before_publication_without_leaking_token(self) -> None:
        environment = os.environ.copy()
        environment.update(
            {
                "CI_JOB_TOKEN": SENTINEL,
                "CI_COMMIT_REF_PROTECTED": "false",
                "CI_COMMIT_BRANCH": "development",
                "CI_COMMIT_TAG": "",
            }
        )
        result = subprocess.run(
            ["/bin/bash", str(PUBLISHER)],
            cwd=ROOT,
            env=environment,
            check=False,
            capture_output=True,
            text=True,
        )
        self.assertNotEqual(0, result.returncode)
        self.assertIn("protected GitLab ref", result.stderr)
        self.assertNotIn(SENTINEL, result.stdout + result.stderr)

    def test_feature_branch_aborts_before_publication_without_leaking_token(self) -> None:
        environment = os.environ.copy()
        environment.update(
            {
                "CI_JOB_TOKEN": SENTINEL,
                "CI_COMMIT_REF_PROTECTED": "true",
                "CI_COMMIT_BRANCH": "feature/not-development",
                "CI_COMMIT_TAG": "",
            }
        )
        result = subprocess.run(
            ["/bin/bash", str(PUBLISHER)],
            cwd=ROOT,
            env=environment,
            check=False,
            capture_output=True,
            text=True,
        )
        self.assertNotEqual(0, result.returncode)
        self.assertIn("development branch", result.stderr)
        self.assertNotIn(SENTINEL, result.stdout + result.stderr)

    def test_tag_pipeline_aborts_before_publication_without_leaking_token(self) -> None:
        environment = os.environ.copy()
        environment.update(
            {
                "CI_JOB_TOKEN": SENTINEL,
                "CI_COMMIT_REF_PROTECTED": "true",
                "CI_COMMIT_BRANCH": "development",
                "CI_COMMIT_TAG": "7.25.3",
            }
        )
        result = subprocess.run(
            ["/bin/bash", str(PUBLISHER)],
            cwd=ROOT,
            env=environment,
            check=False,
            capture_output=True,
            text=True,
        )
        self.assertNotEqual(0, result.returncode)
        self.assertIn("tag pipeline", result.stderr)
        self.assertNotIn(SENTINEL, result.stdout + result.stderr)

    def test_receipt_records_exact_non_secret_publication_metadata(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            manifest = directory / "publication-manifest.json"
            json_output = directory / "receipt.json"
            text_output = directory / "receipt.txt"
            manifest.write_text('{"totalArtifactCount": 47}\n', encoding="utf-8")
            candidate = directory / "candidate.zip"
            candidate.write_bytes(b"synthetic release candidate")
            environment = os.environ.copy()
            environment["CI_JOB_TOKEN"] = SENTINEL
            result = subprocess.run(
                [
                    sys.executable,
                    str(RECEIPT),
                    "--manifest",
                    str(manifest),
                    "--candidate-zip",
                    str(candidate),
                    "--repository-url",
                    "https://gitlab.example/api/v4/projects/14/packages/maven",
                    "--fork-version",
                    "7.25.3",
                    "--git-commit-sha",
                    "a" * 40,
                    "--git-ref",
                    "development",
                    "--pipeline-id",
                    "8037",
                    "--pipeline-url",
                    "https://gitlab.example/reunico/unibpm-engine/-/pipelines/8037",
                    "--coordinate-count",
                    "47",
                    "--json-output",
                    str(json_output),
                    "--text-output",
                    str(text_output),
                ],
                cwd=ROOT,
                env=environment,
                check=True,
                capture_output=True,
                text=True,
            )
            receipt = json.loads(json_output.read_text(encoding="utf-8"))
            all_output = result.stdout + result.stderr + json_output.read_text(
                encoding="utf-8"
            ) + text_output.read_text(encoding="utf-8")

        self.assertEqual("7.25.3", receipt["forkVersion"])
        self.assertEqual("a" * 40, receipt["gitCommitSha"])
        self.assertEqual("development", receipt["gitRef"])
        self.assertEqual("8037", receipt["pipelineId"])
        self.assertEqual(47, receipt["publishedCoordinateCount"])
        self.assertRegex(receipt["publicationManifestSha256"], r"^[0-9a-f]{64}$")
        self.assertEqual(hashlib.sha256(b"synthetic release candidate").hexdigest(),
                         receipt["candidateZipSha256"])
        self.assertNotIn(SENTINEL, all_output)

    def test_legacy_maven_auth_variables_are_not_used(self) -> None:
        source = PUBLISHER.read_text(encoding="utf-8")
        for legacy in (
            "MAVEN_REPOSITORY_URL",
            "MAVEN_REPOSITORY_ID",
            "MAVEN_SETTINGS_FILE",
            "MAVEN_REPOSITORY_AUTH_HEADER_NAME",
            "MAVEN_REPOSITORY_AUTH_TOKEN",
        ):
            self.assertNotIn(legacy, source)
        for predefined in (
            "CI_API_V4_URL",
            "CI_PROJECT_ID",
            "CI_PROJECT_PATH",
            "CI_JOB_TOKEN",
        ):
            self.assertIn(predefined, source)


if __name__ == "__main__":
    unittest.main()
