#!/usr/bin/env python3
"""Mocked tests for fail-closed GitLab Maven duplicate-policy verification."""

from __future__ import annotations

import importlib.util
import io
import json
import ssl
import sys
import unittest
import urllib.error
from pathlib import Path


sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location(
    "check_gitlab_maven_policy", ROOT / "scripts/lib/check_gitlab_maven_policy.py"
)
assert SPEC and SPEC.loader
CHECK = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(CHECK)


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
    packages = ["camunda-engine", "camunda-webapp-webjar"]

    def payload(self, allowed=False, exception=None) -> bytes:
        return json.dumps({
            "data": {
                "namespace": {
                    "packageSettings": {
                        "mavenDuplicatesAllowed": allowed,
                        "mavenDuplicateExceptionRegex": exception,
                    }
                }
            }
        }).encode("utf-8")

    def check(self, result) -> None:
        CHECK.check_gitlab_maven_policy(
            self.url, self.namespace, self.token, self.version, self.packages,
            opener=Opener(result),
        )

    def http_error(self, code: int) -> urllib.error.HTTPError:
        return urllib.error.HTTPError(
            "https://gitlab.example.test/api/graphql", code, "simulated", {}, None
        )

    def test_duplicates_disabled_without_exception_passes(self) -> None:
        self.check(Response(self.payload()))

    def test_duplicates_disabled_with_unrelated_literal_exception_passes(self) -> None:
        self.check(Response(self.payload(exception="^unrelated-package$")))

    def test_duplicates_disabled_with_snapshot_exception_passes(self) -> None:
        self.check(Response(self.payload(exception=".*-SNAPSHOT$")))

    def test_exception_matching_release_fails(self) -> None:
        with self.assertRaisesRegex(CHECK.GitLabPolicyError, "target release"):
            self.check(Response(self.payload(exception=r"^7\.24\.0-unibpm\.1$")))

    def test_exception_matching_release_family_fails(self) -> None:
        with self.assertRaisesRegex(CHECK.GitLabPolicyError, "target release"):
            self.check(Response(self.payload(exception=r"^7\.24\.0-unibpm\..*$")))

    def test_exception_matching_other_release_family_member_fails(self) -> None:
        with self.assertRaisesRegex(CHECK.GitLabPolicyError, "release family"):
            self.check(Response(self.payload(exception=r"^7\.24\.0-unibpm\.2$")))

    def test_exception_matching_package_name_fails(self) -> None:
        with self.assertRaisesRegex(CHECK.GitLabPolicyError, "package names"):
            self.check(Response(self.payload(exception="^camunda-engine$")))

    def test_uninterpretable_exception_fails(self) -> None:
        with self.assertRaisesRegex(CHECK.GitLabPolicyError, "not provably"):
            self.check(Response(self.payload(exception=".*-development.*")))

    def test_invalid_exception_regex_fails(self) -> None:
        with self.assertRaisesRegex(CHECK.GitLabPolicyError, "cannot be interpreted safely"):
            self.check(Response(self.payload(exception="[invalid")))

    def test_duplicates_enabled_fails(self) -> None:
        with self.assertRaisesRegex(CHECK.GitLabPolicyError, "not positively disabled"):
            self.check(Response(self.payload(allowed=True)))

    def test_missing_policy_fails(self) -> None:
        payload = json.dumps({"data": {"namespace": None}}).encode("utf-8")
        with self.assertRaisesRegex(CHECK.GitLabPolicyError, "policy is unavailable"):
            self.check(Response(payload))

    def test_401_fails(self) -> None:
        with self.assertRaisesRegex(CHECK.GitLabPolicyError, "HTTP status 401"):
            self.check(self.http_error(401))

    def test_403_fails(self) -> None:
        with self.assertRaisesRegex(CHECK.GitLabPolicyError, "HTTP status 403"):
            self.check(self.http_error(403))

    def test_5xx_fails(self) -> None:
        with self.assertRaisesRegex(CHECK.GitLabPolicyError, "HTTP status 503"):
            self.check(self.http_error(503))

    def test_invalid_json_fails(self) -> None:
        with self.assertRaisesRegex(CHECK.GitLabPolicyError, "not valid JSON"):
            self.check(Response(b"not-json"))

    def test_graphql_errors_fail(self) -> None:
        payload = json.dumps({"errors": [{"message": "simulated"}]}).encode("utf-8")
        with self.assertRaisesRegex(CHECK.GitLabPolicyError, "returned errors"):
            self.check(Response(payload))

    def test_network_error_fails(self) -> None:
        with self.assertRaisesRegex(CHECK.GitLabPolicyError, "policy is unknown"):
            self.check(urllib.error.URLError("simulated"))

    def test_tls_error_fails(self) -> None:
        with self.assertRaisesRegex(CHECK.GitLabPolicyError, "policy is unknown"):
            self.check(ssl.SSLError("simulated"))


if __name__ == "__main__":
    unittest.main()
