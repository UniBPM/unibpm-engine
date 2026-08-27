#!/usr/bin/env python3
"""Unit tests for fail-closed Maven repository existence and hash checks."""

from __future__ import annotations

import hashlib
import importlib.util
import io
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path


sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location(
    "check_maven_repository", ROOT / "scripts/lib/check_maven_repository.py"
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
        self.request = None

    def open(self, request, timeout):
        self.request = request
        if isinstance(self.result, BaseException):
            raise self.result
        return self.result


class MavenRepositoryCheckTest(unittest.TestCase):
    def setUp(self) -> None:
        temporary = tempfile.NamedTemporaryFile(delete=False)
        temporary.write(b"expected immutable content")
        temporary.close()
        self.expected_file = Path(temporary.name)

    def tearDown(self) -> None:
        self.expected_file.unlink(missing_ok=True)

    def check(self, result) -> str:
        opener = Opener(result)
        self.last_opener = opener
        return CHECK.check_remote_file(
            "https://packages.example.test/maven",
            "org/example/component/1/component-1.jar",
            self.expected_file,
            "test-placeholder",
            opener=opener,
        )

    def http_error(self, code: int) -> urllib.error.HTTPError:
        return urllib.error.HTTPError(
            "https://packages.example.test/maven/file", code, "simulated", {}, None
        )

    def test_authenticated_404_is_confirmed_absent(self) -> None:
        self.assertEqual("ABSENT", self.check(self.http_error(404)))

    def test_every_non_404_http_error_fails_closed(self) -> None:
        for status in (302, 401, 403, 500, 503):
            with self.subTest(status=status):
                with self.assertRaisesRegex(CHECK.RepositoryCheckError, f"HTTP status {status}"):
                    self.check(self.http_error(status))

    def test_identical_remote_content_can_resume(self) -> None:
        content = self.expected_file.read_bytes()
        self.assertEqual("IDENTICAL", self.check(Response(content)))

    def test_authentication_header_is_fixed_to_gitlab_job_token(self) -> None:
        self.assertEqual("IDENTICAL", self.check(Response(self.expected_file.read_bytes())))
        self.assertIsNotNone(self.last_opener.request)
        self.assertEqual(
            "test-placeholder",
            self.last_opener.request.get_header("Job-token"),
        )
        self.assertIsNone(self.last_opener.request.get_header("Private-token"))

    def test_different_remote_content_fails_closed(self) -> None:
        with self.assertRaisesRegex(CHECK.RepositoryCheckError, "SHA-256 differs"):
            self.check(Response(b"conflicting content"))

    def test_network_failure_fails_closed(self) -> None:
        failure = urllib.error.URLError("simulated network failure")
        with self.assertRaisesRegex(CHECK.RepositoryCheckError, "publication state is unknown"):
            self.check(failure)

    def test_timeout_fails_closed(self) -> None:
        with self.assertRaisesRegex(CHECK.RepositoryCheckError, "publication state is unknown"):
            self.check(TimeoutError("simulated timeout"))

    def test_expected_hash_fixture_is_stable(self) -> None:
        self.assertEqual(
            hashlib.sha256(b"expected immutable content").hexdigest(),
            CHECK.sha256_file(self.expected_file),
        )


if __name__ == "__main__":
    unittest.main()
