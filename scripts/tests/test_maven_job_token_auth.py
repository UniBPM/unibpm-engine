#!/usr/bin/env python3
"""Regression tests for ephemeral GitLab Maven job-token authentication."""

from __future__ import annotations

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
                "CI_COMMIT_TAG": "7.24.0-unibpm.1",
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
