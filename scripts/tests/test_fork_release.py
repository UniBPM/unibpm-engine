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

    def test_database_mapper_requires_its_original_doctype(self) -> None:
        path = FORK_RELEASE.ENGINE_RESOURCES + "impl/mapping/entity/Attachment.xml"
        baseline = '<!DOCTYPE mapper SYSTEM "mybatis-3-mapper.dtd">\n<mapper namespace="Attachment"/>\n'
        without_doctype = re.sub(r"(?m)^<!DOCTYPE\s[^>]+>\n", "", baseline)
        self.assertNotEqual(baseline, without_doctype)
        with mock.patch.object(FORK_RELEASE, "read_at", side_effect=[baseline, without_doctype]):
            self.assertFalse(FORK_RELEASE.retained_database_mapping_matches(path))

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
                    'gitlab_package_name="${group_id//.//}/$artifact_id"',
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
        self.assertIn('CI_PIPELINE_SOURCE == "web"', publish_job)
        self.assertIn('UNIBPM_PREPARE_RELEASE_CANDIDATE == "true"', publish_job)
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

    def test_maven_publication_reuses_the_consumer_verified_build(self) -> None:
        pipeline = (ROOT / ".gitlab/ci/fork-release.yml").read_text(encoding="utf-8")
        consumer_job = ci_job(pipeline, "fork:fresh-consumer")
        publish_job = ci_job(pipeline, "release:maven-publish")
        self.assertIn("job: fork:maven-verify\n      artifacts: true", consumer_job)
        self.assertIn("UNIBPM_GENERATE_SBOM=true UNIBPM_VERIFY_CLIRR=true ./scripts/test-publication-consumer.sh\n"
                      "    - python3 scripts/ci/publication_input_bundle.py record-consumer", consumer_job)
        self.assertIn("- build/reports/clirr/", consumer_job)
        self.assertIn("- build/reports/publication-inputs.tar.gz", consumer_job)
        self.assertIn("- build/reports/publication-inputs.json", consumer_job)
        self.assertIn("- build/reports/verification-reactor.txt", consumer_job)
        self.assertIn("- build/reports/publication-consumer-smoke.txt", consumer_job)
        self.assertIn("publish_maven_central.py --verify-candidate-consumer", consumer_job)
        self.assertIn("job: fork:fresh-consumer\n      artifacts: true", publish_job)
        self.assertIn("job: fork:maven-verify\n      artifacts: true", publish_job)
        self.assertIn("job: fork:dependency-scan\n      artifacts: true", publish_job)
        self.assertIn("reuse_maven_verification.py --verify-handoff", publish_job)
        self.assertIn("expire_in: 1 year", publish_job)
        for path in ("maven-release-candidate.json", "publication-inputs.tar.gz", "unibpm-run-4-sbom.cdx.json",
                     "webapp-dependencies.cdx.json"):
            self.assertIn(f"- build/reports/{path}", publish_job)
        self.assertIn("- target/public-maven/unibpm-engine-public.zip", publish_job)
        self.assertIn("- distro/run-4/distro/target/*.zip", publish_job)
        self.assertIn("- distro/run-4/distro/target/*.tar.gz", publish_job)

        publisher = (ROOT / "scripts/publish-allowlisted-artifacts.sh").read_text(encoding="utf-8")
        self.assertIn("publish_maven_central.py --restore-for-gitlab", publisher)
        self.assertIn("-Dsources=", publisher)
        self.assertIn("-Djavadoc=", publisher)
        self.assertNotIn("-Dclassifier=", publisher)
        self.assertNotIn("./scripts/verify-supported-scope.sh", publisher)
        self.assertNotIn("./scripts/test-publication-consumer.sh", publisher)

    def test_central_publication_is_manual_after_protected_tag_checks(self) -> None:
        pipeline = (ROOT / ".gitlab/ci/fork-release.yml").read_text(encoding="utf-8")
        prepare_job = ci_job(pipeline, "release:central-prepare")
        preflight_job = ci_job(pipeline, "release:central-preflight")
        publish_job = ci_job(pipeline, "release:central-publish")
        verify_job = ci_job(pipeline, "release:central-verify")
        status_job = ci_job(pipeline, "release:central-status")
        manual_rules = ci_job(pipeline, ".public-tag-publish")
        for job in (prepare_job, preflight_job, manual_rules, verify_job, status_job):
            self.assertIn(r'CI_COMMIT_TAG =~ /^7\.25\.[0-9]+$/ && $CI_COMMIT_REF_PROTECTED == "true"', job)
        self.assertIn("  stage: release-check", prepare_job)
        self.assertNotIn("  needs:", prepare_job)
        self.assertIn("  dependencies:\n    - fork:fresh-consumer\n    - fork:dependency-scan", prepare_job)
        self.assertIn("publish_maven_central.py --validate-prepared", prepare_job)
        self.assertNotIn("  environment:", prepare_job)
        build_job = ci_job(pipeline, "fork:maven-verify")
        public_rules = ci_job(pipeline, ".public-maven-verification")
        self.assertIn("PREPARE_PUBLIC_MAVEN: \"true\"", public_rules)
        self.assertIn("./scripts/verify-supported-scope.sh --public-release", build_job)
        self.assertIn("reuse_maven_verification.py --record", build_job)
        consumer_job = ci_job(pipeline, "fork:fresh-consumer")
        for job in (build_job, consumer_job):
            self.assertIn("extends: .public-maven-verification", job)
        self.assertIn("publish_maven_central.py --verify-consumer", consumer_job)
        scan_job = ci_job(pipeline, "fork:dependency-scan")
        self.assertIn("extends: .public-maven-verification", scan_job)
        self.assertIn('|| [ "${PREPARE_MAVEN_CANDIDATE:-}" = true ]', scan_job)
        for job in (build_job, consumer_job, prepare_job):
            self.assertIn("target/public-maven/unibpm-engine-public.zip", job)
            self.assertIn("target/public-maven/unibpm-engine-public.json", job)
        self.assertIn("      when: manual", manual_rules)
        self.assertIn("      allow_failure: false", manual_rules)
        self.assertIn("    - when: never", manual_rules)
        self.assertIn("  stage: publish", manual_rules)
        sign_job = ci_job(pipeline, "release:public-maven-sign")
        mirrors_job = ci_job(pipeline, "release:public-sources")
        for job in (publish_job, sign_job, mirrors_job):
            self.assertIn("extends: .public-tag-publish", job)
            self.assertNotIn("optional: true", job)
        self.assertIn("job: release:central-prepare\n      artifacts: true", sign_job)
        self.assertIn("job: release:central-prepare\n      artifacts: false", mirrors_job)
        self.assertIn("job: release:public-maven-sign\n      artifacts: true", publish_job)
        for job in (sign_job, publish_job):
            self.assertIn("job: release:public-sources\n      artifacts: true", job)
        self.assertNotIn("release:russian-maven-publish:", pipeline)
        run_job = ci_job(pipeline, "release:public-run")
        self.assertIn("extends: .public-tag-publish", run_job)
        for dependency in ("fork:maven-verify", "fork:camunda-run", "fork:dependency-scan", "release:public-sources"):
            self.assertIn(f"job: {dependency}\n      artifacts: true", run_job)
        self.assertIn("publish_public_release.py run", run_job)
        self.assertNotIn("optional: true", run_job)
        self.assertIn("publish_maven_central.py --verify-development-consumer", consumer_job)
        for job in (preflight_job, publish_job, verify_job, status_job):
            self.assertIn("    name: maven-central", job)
        self.assertIn("  stage: validate", preflight_job)
        self.assertIn("publish_maven_central.py --preflight", preflight_job)
        self.assertIn("job: release:central-preflight\n      artifacts: false", publish_job)
        self.assertIn("publish_maven_central.py --upload-only", publish_job)
        self.assertIn("build/reports/maven-central-upload.json", publish_job)
        for job in ("release:central-publish", "release:public-sources", "release:public-maven-sign"):
            self.assertIn(f"job: {job}\n      artifacts: true", verify_job)
        self.assertIn("publish_maven_central.py --verify-upload", verify_job)
        self.assertIn("  timeout: 45 minutes", verify_job)
        self.assertNotIn("when: manual", verify_job)
        self.assertIn("      when: manual", status_job)
        self.assertIn("      allow_failure: true", status_job)
        self.assertIn("  needs: []", status_job)
        self.assertIn("    action: verify", status_job)
        self.assertIn("publish_maven_central.py --status-only", status_job)

    def test_maven_candidate_is_opt_in_and_the_release_keeps_its_verification_jobs(self) -> None:
        pipeline = (ROOT / ".gitlab/ci/fork-release.yml").read_text(encoding="utf-8")
        rules = ci_job(pipeline, ".public-maven-verification")
        verification = ci_job(pipeline, "fork:maven-verify")
        self.assertIn('CI_PIPELINE_SOURCE == "web" && $CI_COMMIT_BRANCH == "development"'
                      ' && $CI_COMMIT_REF_PROTECTED == "true" && $UNIBPM_PREPARE_RELEASE_CANDIDATE == "true"', rules)
        self.assertIn("python3 scripts/ci/reuse_maven_verification.py || exit 1\n        exit 0", verification)
        self.assertIn("    exclude:\n", verification)
        self.assertIn("- build/reports/publication-consumer-smoke.txt", verification)
        self.assertIn("python3 scripts/ci/reuse_maven_verification.py --record", verification)
        self.assertIn("./scripts/verify-supported-scope.sh --public-release", verification)
        self.assertIn("policy: pull-push", verification)
        self.assertEqual(1, pipeline.count("policy: pull-push"))
        for name in ("fork:fresh-consumer", "fork:camunda-run", "fork:dependency-scan"):
            self.assertNotIn("reuse_maven_verification.py", ci_job(pipeline, name))

    def test_dependency_gate_preserves_all_scan_scopes_and_propagates_failures(self) -> None:
        pipeline = (ROOT / ".gitlab/ci/fork-release.yml").read_text(encoding="utf-8")
        scan_job = ci_job(pipeline, "fork:dependency-scan")
        self.assertIn("  stage: security", scan_job)
        self.assertNotIn("allow_failure: true", scan_job)
        self.assertEqual(4, scan_job.count("|| status=1"))
        self.assertIn('exit "$status"', scan_job)
        self.assertIn("    when: always", scan_job)
        self.assertIn("--internal-inventory", scan_job)
        for name in ("fork-dependency-scan-triage.json", "run-4-dependency-scan/", "webapp-dependency-scan/",
                     "internal-dependency-scan/"):
            self.assertIn(f"build/reports/{name}", scan_job)
        self.assertIn("job: fork:sbom\n      artifacts: true", scan_job)
        self.assertNotIn("job: fork:fresh-consumer", scan_job)
        self.assertIn("build/reports/unibpm-public-maven-sbom.cdx.json", ci_job(pipeline, "fork:fresh-consumer"))

    def test_ci_validates_one_consumer_generated_sbom(self) -> None:
        pipeline = (ROOT / ".gitlab/ci/fork-release.yml").read_text(encoding="utf-8")
        consumer = ci_job(pipeline, "fork:fresh-consumer")
        sbom = ci_job(pipeline, "fork:sbom")
        self.assertEqual(1, pipeline.count("./scripts/test-publication-consumer.sh"))
        self.assertIn("generate-release-sbom.sh --record-consumer", consumer)
        self.assertIn("job: fork:fresh-consumer\n      artifacts: true", sbom)
        self.assertIn("publication_input_bundle.py restore-for-publication", sbom)
        self.assertIn("generate-release-sbom.sh --from-consumer", sbom)
        self.assertIn("target/public-maven/unibpm-engine-public.zip", sbom)
        self.assertIn("build/reports/license-compliance.txt", sbom)

    def test_postgresql16_reuses_verified_results_with_full_test_fallback(self) -> None:
        pipeline = (ROOT / ".gitlab/ci/fork-release.yml").read_text(encoding="utf-8")
        postgres = ci_job(pipeline, "fork:postgresql16")
        self.assertIn("  dependencies: []", postgres)
        self.assertIn("if python3 scripts/ci/reuse_postgresql16_verification.py; then\n        exit 0", postgres)
        self.assertIn("    - ./scripts/ci/run-postgresql16-tests.sh", postgres)
        self.assertIn("job: fork:postgresql16\n      artifacts: false", ci_job(pipeline, "release:maven-policy"))

    def test_sbom_handoff_rejects_incomplete_or_changed_artifacts(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            script_dir = root / "scripts/ci"
            script_dir.mkdir(parents=True)
            script = script_dir / "generate-release-sbom.sh"
            script.write_bytes((ROOT / "scripts/ci/generate-release-sbom.sh").read_bytes())
            (script_dir / "verify_release_sbom.py").write_text("print('checked inventory')\n")
            license_check = script_dir / "verify_release_licenses.py"
            license_check.write_text("print('checked licenses')\n")
            reports = root / "build/reports"
            reports.mkdir(parents=True)
            for name in (
                "publication-inputs.json", "publication-consumer-smoke.txt", "unibpm-release-sbom-boot4.cdx.json",
                "unibpm-release-sbom.cdx.json", "unibpm-run-4-sbom.cdx.json", "webapp-dependencies.cdx.json",
            ):
                (reports / name).write_text(name, encoding="utf-8")

            def execute(option):
                return subprocess.run(["bash", str(script), option], cwd=root, capture_output=True, text=True)

            self.assertEqual(0, execute("--record-consumer").returncode)
            verified = execute("--from-consumer")
            self.assertEqual(0, verified.returncode, verified.stderr)
            self.assertIn("checked inventory", verified.stdout)
            self.assertIn("checked licenses", verified.stdout)
            license_check.write_text("raise SystemExit(1)\n")
            self.assertEqual(1, execute("--from-consumer").returncode)
            manifest = reports / "publication-inputs.json"
            manifest.write_text("other build", encoding="utf-8")
            changed = execute("--from-consumer")
            self.assertEqual(1, changed.returncode)
            self.assertIn("SBOM inputs differ", changed.stderr)
            manifest.unlink()
            missing = execute("--from-consumer")
            self.assertEqual(1, missing.returncode)
            self.assertIn("SBOM inputs differ", missing.stderr)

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
                    "unset MAVEN_CONFIG; exec ./mvnw -pl :unibpm-engine-bom -am validate",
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
            if row["artifact_id"] != "unibpm-engine-webapp-webjar"
        ]
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr), self.assertRaises(SystemExit):
            FORK_RELEASE.validate_allowlist(rows)
        message = stderr.getvalue()
        self.assertIn("requires non-allowlisted fork dependency", message)
        self.assertIn("unibpm-engine-webapp-webjar:jar:-:7.25.3", message)

    def test_database_inventory_contains_previous_blind_spot(self) -> None:
        inventory = FORK_RELEASE.database_resource_paths(None)
        self.assertIn(
            "spring-boot-4-starter/starter/src/test/resources/db/sql/insert-history-data.sql",
            inventory,
        )

    def test_database_inventory_contains_act_xml_mapping(self) -> None:
        inventory = FORK_RELEASE.database_resource_inventory(None)
        path = "engine/src/main/resources/org/camunda/bpm/engine/impl/mapping/entity/Attachment.xml"
        self.assertEqual("xml-act", inventory[path])


if __name__ == "__main__":
    unittest.main()
