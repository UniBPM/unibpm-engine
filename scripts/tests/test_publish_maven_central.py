import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "ci"))
import publish_maven_central as publisher  # noqa: E402


COMMIT = "a" * 40
DEPLOYMENT_ID = "42d95972-6e9d-4fc4-9b81-5b70bca0ac00"
DEPLOYMENT_NAME = f"unibpm-engine-{publisher.FORK_VERSION}-{COMMIT}"


class CentralPublicationTest(unittest.TestCase):
    def release_environment(self) -> dict[str, str]:
        return {
            "CI_SERVER_HOST": "scm.reunico.com",
            "CI_PROJECT_PATH": "reunico/unibpm-engine",
            "CI_COMMIT_REF_PROTECTED": "true",
            "CI_COMMIT_TAG": publisher.FORK_VERSION,
            "CI_COMMIT_SHA": COMMIT,
        }

    def test_release_requires_matching_protected_tag(self):
        release = self.release_environment()
        with patch.dict(os.environ, release, clear=True), patch.object(
            publisher.subprocess, "check_output", return_value=COMMIT + "\n",
        ) as git:
            self.assertEqual(COMMIT, publisher.verify_release_ref())
            self.assertEqual(f"refs/tags/{publisher.FORK_VERSION}^{{commit}}", git.call_args.args[0][-1])
            git.side_effect = [COMMIT, "b" * 40]
            with self.assertRaisesRegex(ValueError, "both match CI_COMMIT_SHA"):
                publisher.verify_release_ref()
        for name, value in (("CI_COMMIT_REF_PROTECTED", "false"), ("CI_COMMIT_TAG", ""),
                            ("CI_COMMIT_TAG", "7.25.0"), ("CI_PROJECT_PATH", "other/unibpm-engine")):
            with self.subTest(name=name, value=value), patch.dict(os.environ, {**release, name: value}, clear=True):
                with self.assertRaises(ValueError):
                    publisher.verify_release_ref()

    def test_upload_streams_zip_to_automatic_deployment(self):
        with tempfile.TemporaryDirectory() as directory:
            archive = Path(directory) / "bundle.zip"
            archive.write_bytes(b"synthetic archive bytes")

            def post(path, authorization, *, body, headers):
                request = urlsplit(path)
                self.assertEqual("upload", request.path)
                self.assertEqual({"name": [DEPLOYMENT_NAME], "publishingType": ["AUTOMATIC"]},
                                 parse_qs(request.query))
                self.assertEqual("Bearer example", authorization)
                data = b"".join(body)
                self.assertEqual(len(data), int(headers["Content-Length"]))
                self.assertIn(b'name="bundle"; filename="bundle.zip"', data)
                self.assertIn(b"Content-Type: application/octet-stream\r\n\r\nsynthetic archive bytes", data)
                return 201, DEPLOYMENT_ID.encode()

            with patch.object(publisher, "central_post", side_effect=post) as request:
                self.assertEqual(DEPLOYMENT_ID, publisher.upload_bundle(archive, DEPLOYMENT_NAME, "Bearer example"))
                request.assert_called_once()
            with patch.object(publisher, "central_post", side_effect=ConnectionResetError) as request:
                with self.assertRaisesRegex(RuntimeError, "Before retrying, look for"):
                    publisher.upload_bundle(archive, DEPLOYMENT_NAME, "Bearer example")
                request.assert_called_once()

    def test_poll_waits_for_published_and_records_receipt(self):
        states = ("VALIDATING", "PUBLISHING", "PUBLISHED")
        responses = [(200, json.dumps({
            "deploymentId": DEPLOYMENT_ID, "deploymentName": DEPLOYMENT_NAME, "deploymentState": state,
        }).encode()) for state in states]
        with tempfile.TemporaryDirectory() as directory, patch.object(
            publisher, "central_post", side_effect=[(503, b""), *responses],
        ), patch.object(publisher.time, "sleep"):
            report = Path(directory) / "reports/publication.json"
            publisher.wait_for_publication(DEPLOYMENT_ID, DEPLOYMENT_NAME, COMMIT, "Bearer example", report)
            self.assertEqual({
                "deploymentId": DEPLOYMENT_ID, "deploymentState": "PUBLISHED",
                "forkVersion": publisher.FORK_VERSION, "gitCommitSha": COMMIT,
            }, json.loads(report.read_text()))

    def test_poll_rejects_a_deployment_from_another_release(self):
        body = json.dumps({
            "deploymentId": DEPLOYMENT_ID, "deploymentName": "other-release", "deploymentState": "PUBLISHED",
        }).encode()
        with tempfile.TemporaryDirectory() as directory, patch.object(
            publisher, "central_post", return_value=(200, body),
        ):
            report = Path(directory) / "publication.json"
            with self.assertRaisesRegex(RuntimeError, "does not match"):
                publisher.wait_for_publication(DEPLOYMENT_ID, DEPLOYMENT_NAME, COMMIT, "Bearer example", report)
            self.assertFalse(report.exists())

    def test_resume_skips_build_signing_and_upload(self):
        with patch.dict(os.environ, {
            **self.release_environment(),
            "MAVEN_CENTRAL_USERNAME": "example-user",
            "MAVEN_CENTRAL_PASSWORD": "example-password",
            "MAVEN_CENTRAL_DEPLOYMENT_ID": DEPLOYMENT_ID,
        }, clear=True), patch.object(publisher, "verify_release_ref", return_value=COMMIT), patch.object(
            publisher, "build_and_sign",
        ) as build, patch.object(publisher, "upload_bundle") as upload, patch.object(
            publisher, "wait_for_publication",
        ) as wait:
            publisher.main()
            self.assertNotIn("MAVEN_CENTRAL_PASSWORD", os.environ)
            build.assert_not_called()
            upload.assert_not_called()
            self.assertEqual((DEPLOYMENT_ID, DEPLOYMENT_NAME, COMMIT), wait.call_args.args[:3])

    def test_signing_passphrase_is_sent_on_stdin_and_gpg_agent_is_closed(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(
            publisher, "ROOT", Path(directory),
        ), patch.object(publisher.subprocess, "run") as run, patch.object(
            publisher.shutil, "make_archive", return_value=str(Path(directory) / "bundle.zip"),
        ):
            publisher.build_and_sign(Path(directory) / "key.asc", "A" * 40, "synthetic-passphrase")
            sign = run.call_args_list[-2]
            import_key = run.call_args_list[-3]
            self.assertIn("--passphrase-fd", import_key.args[0])
            self.assertEqual("synthetic-passphrase\n", import_key.kwargs["input"])
            self.assertIn("--signing-passphrase-stdin", sign.args[0])
            self.assertNotIn("synthetic-passphrase", sign.args[0])
            self.assertEqual("synthetic-passphrase\n", sign.kwargs["input"])
            cleanup = run.call_args_list[-1]
            self.assertEqual(["gpgconf", "--kill", "gpg-agent"], cleanup.args[0])
            self.assertEqual(sign.kwargs["env"]["GNUPGHOME"], cleanup.kwargs["env"]["GNUPGHOME"])


if __name__ == "__main__":
    unittest.main()
