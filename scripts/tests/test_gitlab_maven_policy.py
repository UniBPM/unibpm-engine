#!/usr/bin/env python3
"""Mocked tests for fail-closed GitLab Maven duplicate-policy verification."""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import re
import ssl
import sys
import unittest
import urllib.error
from pathlib import Path
from unittest import mock


sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location(
    "check_gitlab_maven_policy", ROOT / "scripts/lib/check_gitlab_maven_policy.py"
)
assert SPEC and SPEC.loader
CHECK = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = CHECK
SPEC.loader.exec_module(CHECK)


def publication_package_names() -> list[str]:
    lines = (
        ROOT / "ci/maven-publication-allowlist.txt"
    ).read_text(encoding="utf-8").splitlines()
    header = next(line for line in lines if line.startswith("kind|")).split("|")
    rows = [
        dict(zip(header, line.split("|")))
        for line in lines
        if line and not line.startswith("#") and not line.startswith("kind|")
    ]
    return [
        f'{row["group_id"].replace(".", "/")}/{row["artifact_id"]}'
        for row in rows
    ]


class Response(io.BytesIO):
    def getcode(self) -> int:
        return 200

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback) -> None:
        self.close()


class Opener:
    def __init__(self, result) -> None:
        self.result = result

    def open(self, request, timeout):
        if isinstance(self.result, BaseException):
            raise self.result
        return self.result


class GitLabMavenPolicyTest(unittest.TestCase):
    url = "https://gitlab.example.test"
    namespace = "unibpm/releases"
    token = "test-placeholder"
    version = "7.24.0-unibpm.1"
    packages = publication_package_names()

    def payload(self, allowed=False, exception="", gitlab_version="17.9.0-ee") -> bytes:
        return json.dumps({
            "data": {
                "metadata": {"version": gitlab_version},
                "namespace": {
                    "packageSettings": {
                        "mavenDuplicatesAllowed": allowed,
                        "mavenDuplicateExceptionRegex": exception,
                    }
                }
            }
        }).encode("utf-8")

    def check(self, result):
        return CHECK.check_gitlab_maven_policy(
            self.url,
            self.namespace,
            self.token,
            self.version,
            self.packages,
            opener=Opener(result),
        )

    def http_error(self, code: int) -> urllib.error.HTTPError:
        return urllib.error.HTTPError(
            "https://gitlab.example.test/api/graphql", code, "simulated", {}, None
        )

    # Global duplicate rejection

    def test_global_off_with_empty_exception_passes(self) -> None:
        state = self.check(Response(self.payload()))
        self.assertEqual(CHECK.PolicyState.SAFE_GLOBAL_IMMUTABLE, state)

    def test_global_off_with_unrelated_literal_exception_passes(self) -> None:
        state = self.check(Response(self.payload(exception="unrelated-package")))
        self.assertEqual(CHECK.PolicyState.SAFE_GLOBAL_IMMUTABLE, state)

    def test_global_off_with_snapshot_exception_passes(self) -> None:
        state = self.check(Response(self.payload(exception=".*-SNAPSHOT")))
        self.assertEqual(CHECK.PolicyState.SAFE_GLOBAL_IMMUTABLE, state)

    def test_global_off_with_exception_allowing_target_release_fails(self) -> None:
        with self.assertRaisesRegex(CHECK.GitLabPolicyError, "target version"):
            self.check(Response(self.payload(exception=r"7\.24\.0-unibpm\.1")))

    def test_global_off_with_exception_allowing_family_member_fails(self) -> None:
        with self.assertRaisesRegex(CHECK.GitLabPolicyError, "release family"):
            self.check(Response(self.payload(exception=r"7\.24\.0-unibpm\.2")))

    def test_global_off_with_exception_allowing_one_protected_package_fails(self) -> None:
        with self.assertRaisesRegex(CHECK.GitLabPolicyError, "protected package"):
            self.check(Response(self.payload(exception=re.escape(self.packages[0]))))

    def test_global_off_with_ambiguous_exception_fails_unknown(self) -> None:
        with self.assertRaisesRegex(CHECK.GitLabPolicyError, "UNKNOWN.*not provably"):
            self.check(Response(self.payload(exception=".*development.*")))

    # Group-safe targeted duplicate rejection

    def test_group_safe_on_with_empty_exception_fails(self) -> None:
        with self.assertRaisesRegex(CHECK.GitLabPolicyError, "UNSAFE.*empty"):
            self.check(Response(self.payload(allowed=True)))

    def test_group_safe_on_with_release_family_exception_passes(self) -> None:
        state = self.check(Response(self.payload(
            allowed=True,
            exception=r"7\.24\.0-unibpm\.[0-9]+",
        )))
        self.assertEqual(CHECK.PolicyState.SAFE_TARGETED_IMMUTABLE, state)

    def test_group_safe_on_requires_gitlab_17_9_or_newer(self) -> None:
        with self.assertRaisesRegex(CHECK.GitLabPolicyError, "UNKNOWN.*17.9 or newer"):
            self.check(Response(self.payload(
                allowed=True,
                exception=r"7\.24\.0-unibpm\.[0-9]+",
                gitlab_version="17.8.6-ee",
            )))

    def test_new_release_family_and_combined_legacy_protection_pass(self) -> None:
        self.version = "7.25.2"
        for pattern in (
            r"7\.24\.0-unibpm\.[0-9]+|7\.25\.[0-9]+",
            r"7\.25\.[0-9]+|7\.24\.0-unibpm\.[0-9]+",
        ):
            with self.subTest(pattern=pattern):
                state = self.check(Response(self.payload(allowed=True, exception=pattern)))
                self.assertEqual(CHECK.PolicyState.SAFE_TARGETED_IMMUTABLE, state)

    def test_new_only_policy_does_not_protect_legacy_release(self) -> None:
        self.version = "7.25.2"
        with self.assertRaisesRegex(CHECK.GitLabPolicyError, "UNSAFE"):
            self.check(Response(self.payload(allowed=True, exception=r"7\.25\.[0-9]+")))

    def test_global_off_cannot_reallow_legacy_release(self) -> None:
        self.version = "7.25.2"
        for legacy in (r"7\.24\.0-unibpm\.1", r"7\.24\.0-unibpm\.2"):
            with self.subTest(legacy=legacy), self.assertRaisesRegex(CHECK.GitLabPolicyError, "release family"):
                self.check(Response(self.payload(exception=legacy)))

    def test_old_release_policy_does_not_protect_new_release(self) -> None:
        self.version = "7.25.2"
        with self.assertRaisesRegex(CHECK.GitLabPolicyError, "UNSAFE.*does not block"):
            self.check(Response(self.payload(allowed=True, exception=r"7\.24\.0-unibpm\.[0-9]+")))

    def test_new_release_policy_must_protect_the_entire_family(self) -> None:
        self.version = "7.25.2"
        with self.assertRaisesRegex(CHECK.GitLabPolicyError, "only the current version"):
            self.check(Response(self.payload(allowed=True, exception=r"7\.25\.2")))

    def test_global_off_rejects_combined_exception_allowing_new_release(self) -> None:
        self.version = "7.25.2"
        with self.assertRaisesRegex(CHECK.GitLabPolicyError, "target version"):
            self.check(Response(self.payload(exception=r"7\.24\.0-unibpm\.[0-9]+|7\.25\.[0-9]+")))

    def test_group_safe_on_with_anchored_release_family_exception_passes(self) -> None:
        state = self.check(Response(self.payload(
            allowed=True,
            exception=r"^7\.24\.0-unibpm\.[0-9]+$",
        )))
        self.assertEqual(CHECK.PolicyState.SAFE_TARGETED_IMMUTABLE, state)

    def test_group_safe_on_with_all_package_names_protected_passes(self) -> None:
        state = self.check(Response(self.payload(
            allowed=True,
            exception=r"org/camunda/.*|com/unibpm/engine/.*",
        )))
        self.assertEqual(CHECK.PolicyState.SAFE_TARGETED_IMMUTABLE, state)

    def test_group_safe_on_with_only_legacy_package_names_fails(self) -> None:
        with self.assertRaisesRegex(CHECK.GitLabPolicyError, "only 10 of 47 packages"):
            self.check(Response(self.payload(allowed=True, exception=r"org/camunda/.*")))

    def test_group_safe_on_with_partial_package_coverage_fails(self) -> None:
        with self.assertRaisesRegex(CHECK.GitLabPolicyError, "only 1 of 47 packages"):
            self.check(Response(self.payload(
                allowed=True,
                exception=re.escape(self.packages[0]),
            )))

    def test_group_safe_on_with_unrelated_exception_fails(self) -> None:
        with self.assertRaisesRegex(CHECK.GitLabPolicyError, "UNSAFE.*does not block"):
            self.check(Response(self.payload(
                allowed=True,
                exception="unrelated-package",
            )))

    def test_group_safe_on_with_wrong_version_fails(self) -> None:
        with self.assertRaisesRegex(CHECK.GitLabPolicyError, "UNSAFE.*does not block"):
            self.check(Response(self.payload(
                allowed=True,
                exception=r"7\.24\.0-unibpm\.2",
            )))

    def test_group_safe_on_with_only_current_version_fails(self) -> None:
        with self.assertRaisesRegex(CHECK.GitLabPolicyError, "only the current version"):
            self.check(Response(self.payload(
                allowed=True,
                exception=r"7\.24\.0-unibpm\.1",
            )))

    def test_group_safe_on_with_malformed_regex_fails_unknown(self) -> None:
        with self.assertRaisesRegex(CHECK.GitLabPolicyError, "UNKNOWN.*regex is invalid"):
            self.check(Response(self.payload(allowed=True, exception="[invalid")))

    def test_group_safe_on_with_unsupported_regex_fails_unknown(self) -> None:
        with self.assertRaisesRegex(CHECK.GitLabPolicyError, "UNKNOWN.*RE2-safe subset"):
            self.check(Response(self.payload(
                allowed=True,
                exception=r"(?:7\.24\.0-unibpm\.[0-9]+)",
            )))

    def test_current_group_state_is_unsafe(self) -> None:
        with self.assertRaisesRegex(CHECK.GitLabPolicyError, "UNSAFE.*empty"):
            self.check(Response(self.payload(allowed=True, exception="")))

    def test_cli_reports_each_safe_mode_exactly(self) -> None:
        for state in (
            CHECK.PolicyState.SAFE_GLOBAL_IMMUTABLE,
            CHECK.PolicyState.SAFE_TARGETED_IMMUTABLE,
        ):
            with self.subTest(state=state.value):
                stdout = io.StringIO()
                with (
                    mock.patch.object(CHECK, "check_gitlab_maven_policy", return_value=state),
                    mock.patch.object(sys, "argv", [
                        "check_gitlab_maven_policy.py",
                        "--target-version", self.version,
                        "--package-name", self.packages[0],
                    ]),
                    contextlib.redirect_stdout(stdout),
                ):
                    self.assertEqual(0, CHECK.main())
                self.assertEqual(
                    f"Maven immutability policy: {state.value}\n",
                    stdout.getvalue(),
                )

    # Operational and response failures

    def test_missing_policy_fails(self) -> None:
        payload = json.dumps({
            "data": {"metadata": {"version": "17.9.0-ee"}, "namespace": None},
        }).encode("utf-8")
        with self.assertRaisesRegex(CHECK.GitLabPolicyError, "UNKNOWN.*unavailable"):
            self.check(Response(payload))

    def test_missing_duplicates_setting_fails(self) -> None:
        payload = json.dumps({
            "data": {"metadata": {"version": "17.9.0-ee"}, "namespace": {"packageSettings": {
                "mavenDuplicateExceptionRegex": "",
            }}},
        }).encode("utf-8")
        with self.assertRaisesRegex(CHECK.GitLabPolicyError, "UNKNOWN.*fields are missing"):
            self.check(Response(payload))

    def test_missing_exception_setting_fails(self) -> None:
        payload = json.dumps({
            "data": {"metadata": {"version": "17.9.0-ee"}, "namespace": {"packageSettings": {
                "mavenDuplicatesAllowed": True,
            }}},
        }).encode("utf-8")
        with self.assertRaisesRegex(CHECK.GitLabPolicyError, "UNKNOWN.*fields are missing"):
            self.check(Response(payload))

    def test_null_exception_setting_fails(self) -> None:
        with self.assertRaisesRegex(CHECK.GitLabPolicyError, "UNKNOWN.*unexpected type"):
            self.check(Response(self.payload(allowed=True, exception=None)))

    def test_missing_gitlab_version_fails_unknown(self) -> None:
        payload = json.loads(self.payload())
        del payload["data"]["metadata"]
        with self.assertRaisesRegex(CHECK.GitLabPolicyError, "UNKNOWN.*version is missing"):
            self.check(Response(json.dumps(payload).encode("utf-8")))

    def test_wrong_package_count_fails_before_request(self) -> None:
        with self.assertRaisesRegex(CHECK.GitLabPolicyError, "exactly 47"):
            CHECK.check_gitlab_maven_policy(
                self.url,
                self.namespace,
                self.token,
                self.version,
                self.packages[:-1],
                opener=Opener(Response(self.payload())),
            )

    def test_401_fails(self) -> None:
        with self.assertRaisesRegex(CHECK.GitLabPolicyError, "UNKNOWN.*HTTP status 401"):
            self.check(self.http_error(401))

    def test_403_fails(self) -> None:
        with self.assertRaisesRegex(CHECK.GitLabPolicyError, "UNKNOWN.*HTTP status 403"):
            self.check(self.http_error(403))

    def test_5xx_fails(self) -> None:
        with self.assertRaisesRegex(CHECK.GitLabPolicyError, "UNKNOWN.*HTTP status 503"):
            self.check(self.http_error(503))

    def test_invalid_json_fails(self) -> None:
        with self.assertRaisesRegex(CHECK.GitLabPolicyError, "UNKNOWN.*not valid JSON"):
            self.check(Response(b"not-json"))

    def test_graphql_errors_fail(self) -> None:
        payload = json.dumps({"errors": [{"message": "simulated"}]}).encode("utf-8")
        with self.assertRaisesRegex(CHECK.GitLabPolicyError, "UNKNOWN.*returned errors"):
            self.check(Response(payload))

    def test_network_error_fails(self) -> None:
        with self.assertRaisesRegex(CHECK.GitLabPolicyError, "UNKNOWN.*policy is unknown"):
            self.check(urllib.error.URLError("simulated"))

    def test_tls_error_fails(self) -> None:
        with self.assertRaisesRegex(CHECK.GitLabPolicyError, "UNKNOWN.*policy is unknown"):
            self.check(ssl.SSLError("simulated"))


if __name__ == "__main__":
    unittest.main()
