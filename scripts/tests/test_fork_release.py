#!/usr/bin/env python3
"""Focused regression tests for fork release validation helpers."""

from __future__ import annotations

import contextlib
import importlib.util
import io
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock


sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location("fork_release", ROOT / "scripts/lib/fork_release.py")
assert SPEC and SPEC.loader
FORK_RELEASE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(FORK_RELEASE)


def ci_job(pipeline: str, name: str) -> str:
    sections = pipeline.split(f"\n{name}:\n", 1)
    return re.split(r"\n(?=\S)", sections[1], maxsplit=1)[0]


class ForkReleaseValidationTest(unittest.TestCase):

    def test_keycloak_import_preserves_upstream_package(self) -> None:
        path = ("extensions/keycloak-spring-7/src/main/java/"
                "org/camunda/bpm/extension/keycloak/KeycloakContext.java")
        with mock.patch.object(FORK_RELEASE, "files_at", side_effect=[[], [path]]), \
                mock.patch.object(FORK_RELEASE, "compare_git_grep"), \
                mock.patch.object(FORK_RELEASE, "read_at", return_value=
                                  "package org.camunda.bpm.extension.keycloak;"), \
                contextlib.redirect_stdout(io.StringIO()):
            FORK_RELEASE.verify_java_packages()

    def test_keycloak_import_cannot_replace_engine_package(self) -> None:
        path = ("extensions/keycloak-spring-7/src/main/java/"
                "org/camunda/bpm/extension/keycloak/KeycloakContext.java")
        with mock.patch.object(FORK_RELEASE, "files_at", side_effect=[[], [path]]), \
                mock.patch.object(FORK_RELEASE, "compare_git_grep"), \
                mock.patch.object(FORK_RELEASE, "read_at", return_value=
                                  "package org.camunda.bpm.engine;"), \
                contextlib.redirect_stdout(io.StringIO()), \
                contextlib.redirect_stderr(io.StringIO()), \
                self.assertRaises(SystemExit):
            FORK_RELEASE.verify_java_packages()

    def test_maven_policy_callers_use_gitlab_package_paths_and_safe_modes(self) -> None:
        callers = (
            "scripts/ci/verify-protected-maven-policy.sh",
            "scripts/publish-allowlisted-artifacts.sh",
        )
        for relative_path in callers:
            with self.subTest(path=relative_path):
                source = (ROOT / relative_path).read_text(encoding="utf-8")
                self.assertIn(
                    'gitlab_package_name="${group_id//./\\/}/$artifact_id"',
                    source,
                )
                self.assertIn("SAFE_TARGETED_IMMUTABLE", source)
                self.assertNotIn("SAFE_GLOBAL_IMMUTABLE", source)
                self.assertNotIn('--package-name "$artifact_id"', source)

    def test_postgresql16_ci_keeps_database_properties_consistent(self) -> None:
        script = (ROOT / "scripts/ci/run-postgresql16-tests.sh").read_text(
            encoding="utf-8"
        )
        self.assertIn('-Ddatabase.url="$database_url"', script)
        self.assertIn('-Ddatabase.host="${PGHOST}"', script)
        self.assertIn('-Ddatabase.port="${PGPORT:-5432}"', script)

    def test_ci_requires_fork_delta_checkstyle_and_runtime_license_gates(self) -> None:
        pipeline = (ROOT / ".gitlab/ci/fork-release.yml").read_text(encoding="utf-8")
        self.assertIn("fork:checkstyle:", pipeline)
        self.assertIn("./scripts/ci/verify-fork-java-style.sh", pipeline)
        self.assertIn("build/reports/checkstyle.txt", pipeline)
        self.assertIn("build/reports/license-compliance.txt", pipeline)
        self.assertIn("fork:dependency-scan:", pipeline)
        self.assertIn("python3 scripts/ci/run_dependency_scan.py", pipeline)

    def test_maven_publication_is_manual_protected_development_only(self) -> None:
        pipeline = (ROOT / ".gitlab/ci/fork-release.yml").read_text(encoding="utf-8")
        publish_job = ci_job(pipeline, "release:maven-publish")
        self.assertIn('CI_COMMIT_BRANCH == "development"', publish_job)
        self.assertIn("CI_COMMIT_TAG == null", publish_job)
        self.assertIn('CI_COMMIT_REF_PROTECTED == "true"', publish_job)
        self.assertIn("      when: manual", publish_job)
        self.assertIn("      allow_failure: false", publish_job)
        self.assertIn("    - when: never", publish_job)

        publisher = (ROOT / "scripts/publish-allowlisted-artifacts.sh").read_text(
            encoding="utf-8"
        )
        self.assertIn('if [[ "$release_branch" != "development" ]]', publisher)
        self.assertIn('if [[ -n "$release_tag" ]]', publisher)
        self.assertIn('if [[ "$protected_ref" != "true" ]]', publisher)
        self.assertNotIn('git describe --tags --exact-match HEAD', publisher)
        self.assertIn("write_maven_publication_receipt.py", publisher)

    def test_final_tag_pipeline_has_no_gitlab_maven_registry_job(self) -> None:
        pipeline = (ROOT / ".gitlab/ci/fork-release.yml").read_text(encoding="utf-8")
        policy_job = ci_job(pipeline, "release:maven-policy")
        publish_job = ci_job(pipeline, "release:maven-publish")
        self.assertIn("extends: .development-release", policy_job)
        self.assertNotIn("CI_COMMIT_TAG =~", policy_job)
        self.assertNotIn("CI_COMMIT_TAG =~", publish_job)

    def test_central_publication_is_manual_after_protected_tag_checks(self) -> None:
        pipeline = (ROOT / ".gitlab/ci/fork-release.yml").read_text(encoding="utf-8")
        publish_job = ci_job(pipeline, "release:central-publish")
        self.assertIn(r'CI_COMMIT_TAG =~ /^7\.25\.[0-9]+$/ && $CI_COMMIT_REF_PROTECTED == "true"', publish_job)
        self.assertIn("      when: manual", publish_job)
        self.assertIn("      allow_failure: false", publish_job)
        self.assertIn("    - when: never", publish_job)
        self.assertIn("  stage: publish", publish_job)
        self.assertNotIn("  needs:", publish_job)
        self.assertIn("    name: maven-central", publish_job)

    def test_connect_wiremock_tests_use_dynamic_ports(self) -> None:
        test_sources = (
            "connect/http-client/src/test/java/org/camunda/connect/httpclient/HttpConnectorSystemPropertiesTest.java",
            "connect/http-client/src/test/java/org/camunda/connect/httpclient/HttpRequestConfigTest.java",
            "connect/soap-http-client/src/test/java/org/camunda/connect/httpclient/soap/SoapHttpConnectorSystemPropertiesTest.java",
        )
        for relative_path in test_sources:
            with self.subTest(path=relative_path):
                source = (ROOT / relative_path).read_text(encoding="utf-8")
                self.assertIn(".dynamicPort()", source)
                self.assertIn("wireMockRule.port()", source)
                self.assertNotIn("51234", source)

    def test_supported_scope_ci_keeps_local_repository_in_one_argument(self) -> None:
        pipeline = (ROOT / ".gitlab/ci/fork-release.yml").read_text(encoding="utf-8")
        supported_scope = (ROOT / "scripts/verify-supported-scope.sh").read_text(
            encoding="utf-8"
        )
        self.assertIn("    - unset MAVEN_CONFIG\n", pipeline)
        self.assertIn("./mvnw \\\n", supported_scope)

        repository = "/some/path/repository"
        with tempfile.TemporaryDirectory() as temp_dir:
            java = Path(temp_dir) / "bin/java"
            java.parent.mkdir()
            java.write_text(
                "#!/usr/bin/env bash\nprintf '%s\\n' \"$@\"\n", encoding="utf-8"
            )
            java.chmod(0o755)
            environment = os.environ.copy()
            environment.update({
                "JAVA_HOME": temp_dir,
                "MAVEN_CONFIG": repository,
                "MAVEN_OPTS": (
                    f"-Dmaven.repo.local={repository} -Djava.awt.headless=true"
                ),
            })
            result = subprocess.run(
                [
                    "/bin/bash",
                    "-c",
                    "unset MAVEN_CONFIG; exec ./mvnw -pl :camunda-bom -am validate",
                ],
                cwd=ROOT,
                env=environment,
                check=True,
                capture_output=True,
                text=True,
            )

        java_arguments = result.stdout.splitlines()
        self.assertEqual(
            1, java_arguments.count(f"-Dmaven.repo.local={repository}")
        )
        self.assertNotIn("-Dmaven.repo.local", java_arguments)
        self.assertNotIn(repository, java_arguments)

    def test_git_grep_accepts_no_matches(self) -> None:
        result = subprocess.CompletedProcess(["git", "grep"], 1, "", "")
        with mock.patch.object(FORK_RELEASE, "run_git", return_value=result):
            self.assertEqual("", FORK_RELEASE.git_grep("pattern"))

    def test_git_grep_rejects_operational_failure(self) -> None:
        result = subprocess.CompletedProcess(["git", "grep"], 2, "", "fatal: simulated failure")
        stderr = io.StringIO()
        with mock.patch.object(FORK_RELEASE, "run_git", return_value=result):
            with contextlib.redirect_stderr(stderr), self.assertRaises(SystemExit):
                FORK_RELEASE.git_grep("pattern")
        self.assertIn("exit 2", stderr.getvalue())
        self.assertIn("simulated failure", stderr.getvalue())

    def test_missing_webjar_reports_propagating_edge(self) -> None:
        rows = [
            row for row in FORK_RELEASE.read_allowlist()
            if row["artifact_id"] != "camunda-webapp-webjar"
        ]
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr), self.assertRaises(SystemExit):
            FORK_RELEASE.validate_allowlist(rows)
        message = stderr.getvalue()
        self.assertIn("requires non-allowlisted fork dependency", message)
        self.assertIn("camunda-webapp-webjar:jar:-:7.25.2", message)

    def test_database_inventory_contains_previous_blind_spot(self) -> None:
        inventory = FORK_RELEASE.database_resource_paths(None)
        self.assertIn(
            "spring-boot-starter/starter/src/test/resources/db/sql/insert-history-data.sql",
            inventory,
        )

    def test_database_inventory_contains_act_xml_mapping(self) -> None:
        inventory = FORK_RELEASE.database_resource_inventory(None)
        path = "engine/src/main/resources/org/camunda/bpm/engine/impl/mapping/entity/Attachment.xml"
        self.assertEqual("xml-act", inventory[path])


if __name__ == "__main__":
    unittest.main()
